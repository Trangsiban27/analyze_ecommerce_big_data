"""Verify sandbox checkout through a local Commerce gateway using dedicated test accounts."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import secrets
from time import monotonic, sleep
from uuid import uuid4

import smoke_commerce as smoke


def create_customer():
    session = smoke.client()
    email = f"checkout-{uuid4().hex}@example.test"
    password = secrets.token_urlsafe(24)
    smoke.api(session, "/api/auth/register", 201, method="POST",
              payload={"email": email, "password": password, "name": "Checkout smoke"})
    smoke.api(session, "/api/auth/login", method="POST",
              payload={"email": email, "password": password, "portal": "shop"})
    address, _ = smoke.api(session, "/api/user/me/addresses", 201, method="POST", payload={
        "label": "Smoke", "street": "Rua Demo", "number": "1", "city": "São Paulo",
        "state": "SP", "zip_code": "01001-000",
    })
    return session, address["address_id"]


def prepare(session, address_id, sku):
    cart, _ = smoke.api(session, f"/api/user/cart/items/{sku}", method="PUT", payload={"qty": 1})
    assert cart["items"][0]["qty"] == 1
    assert cart["items"][0]["sku"] == sku
    assert cart["items"][0]["available"] >= 1
    assert cart["items"][0]["price_minor"] > 0
    quote, _ = smoke.api(session, "/api/user/checkout/quote", 201, method="POST", payload={"address_id": address_id})
    assert quote["currency"] == "BRL"
    assert quote["items_total_minor"] == sum(item["qty"] * item["price_minor"] for item in quote["items"])
    assert quote["total_minor"] == quote["items_total_minor"] + quote["shipping_minor"]
    return quote


def verify_catalog_cart_boundaries(guest, customer, product_id, sku):
    product, _ = smoke.api(guest, f"/api/user/catalog/products/{product_id}")
    offer = next(row for row in product["offers"] if row["sku"] == sku)
    assert offer["available"] == 1 and offer["price_minor"] > 0
    smoke.api(guest, "/api/user/catalog/products/nonexistent-product-for-smoke", 404)

    for qty in (0, -1):
        error, _ = smoke.api(customer, f"/api/user/cart/items/{sku}", 400, method="PUT", payload={"qty": qty})
        assert error["error"]["code"] == "VALIDATION_ERROR"

    missing, _ = smoke.api(customer, "/api/user/cart/items/nonexistent-sku-for-smoke", 409,
                           method="PUT", payload={"qty": 1})
    assert missing["error"]["code"] == "STOCK_UNAVAILABLE"
    insufficient, _ = smoke.api(customer, f"/api/user/cart/items/{sku}", 409,
                                method="PUT", payload={"qty": offer["available"] + 1})
    assert insufficient["error"]["code"] == "STOCK_UNAVAILABLE"


def verify_client_cannot_reprice_checkout(session, quote):
    error, _ = smoke.api(session, "/api/user/orders", 400, method="POST", payload={
        "quote_id": quote["quote_id"], "payment_method": "SANDBOX_SUCCESS",
        "items": [{"sku": quote["items"][0]["sku"], "qty": 1, "price_minor": 1}],
        "items_total_minor": 1, "shipping_minor": 0, "total_minor": 1,
    }, headers={"Idempotency-Key": f"tamper-{uuid4().hex}"})
    assert error["error"]["code"] == "VALIDATION_ERROR"
    cart, _ = smoke.api(session, "/api/user/cart")
    assert cart["items"] and cart["items"][0]["sku"] == quote["items"][0]["sku"]


def assert_order_matches_quote(order, quote):
    assert order["currency"] == quote["currency"] == "BRL"
    assert order["items_total_minor"] == quote["items_total_minor"]
    assert order["shipping_minor"] == quote["shipping_minor"]
    assert order["total_minor"] == quote["total_minor"]
    assert sum(item["qty"] * item["price_minor"] for item in order["items"]) == quote["items_total_minor"]


def customer_order_ids(session):
    page, _ = smoke.api(session, "/api/user/orders?page=1&limit=100")
    return page["total_matching"], [order["order_id"] for order in page["items"]]


def place(session, quote, method="SANDBOX_SUCCESS", status=202, *, key=None):
    order, _ = smoke.api(session, "/api/user/orders", status, method="POST",
                         payload={"quote_id": quote["quote_id"], "payment_method": method},
                         headers={"Idempotency-Key": key or quote["quote_id"]})
    return order


def await_state(session, order_id, *states):
    deadline = monotonic() + 22
    while monotonic() < deadline:
        order, _ = smoke.api(session, f"/api/user/orders/{order_id}")
        if order["status"] in states:
            return order
        sleep(0.25)
    raise AssertionError(f"Order {order_id} did not reach {states}. Last state: {order['status']}")


def admin_action(admin, order_id, action):
    return smoke.api(admin, f"/api/admin/orders/{order_id}/{action}", method="POST")[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8088)
    parser.add_argument("--sku", help="Use a dedicated fixture SKU with exactly one available unit.")
    args = parser.parse_args()
    smoke.ORIGIN = f"http://127.0.0.1:{args.port}"
    guest = smoke.client()
    catalog, _ = smoke.api(guest, "/api/user/catalog/products?limit=80")
    selected = next((row for row in catalog["items"] if row["available"] == 1), None)
    if not args.sku and selected is None:
        raise SystemExit("Seed a clean sandbox or specify a fixture SKU with exactly one available unit.")
    sku = args.sku or selected["sku"]
    if args.sku:
        product_id = sku.split("-", 1)[0]
    else:
        product_id = selected["product_id"]

    def available():
        product, _ = smoke.api(guest, f"/api/user/catalog/products/{product_id}")
        return next(offer["available"] for offer in product["offers"] if offer["sku"] == sku)

    assert available() == 1
    smoke.api(guest, "/api/user/cart", 401)
    first, first_address = create_customer()
    verify_catalog_cart_boundaries(guest, first, product_id, sku)
    second, second_address = create_customer()
    admin = smoke.client()
    smoke.login(admin, "admin", "admin.ops@olist.demo", "COMMERCE_ADMIN_PASSWORD")
    smoke.api(first, "/api/admin/orders", 403)

    carts = [(first, prepare(first, first_address, sku)), (second, prepare(second, second_address, sku))]
    verify_client_cannot_reprice_checkout(first, carts[0][1])
    with ThreadPoolExecutor(max_workers=2) as pool:
        orders = list(pool.map(lambda pair: place(*pair), carts))
    for (_, quote), order in zip(carts, orders):
        assert_order_matches_quote(order, quote)
    finals = [await_state(session, order["order_id"], "CONFIRMED", "CANCELLED")
              for (session, _), order in zip(carts, orders)]
    assert sorted(order["status"] for order in finals) == ["CANCELLED", "CONFIRMED"]
    winner = next(index for index, order in enumerate(finals) if order["status"] == "CONFIRMED")
    account, quote = carts[winner]
    winning_order = finals[winner]
    order_id = winning_order["order_id"]
    assert customer_order_ids(account) == (1, [order_id])
    assert available() == 0
    assert finals[1 - winner]["failure_reason"] == "STOCK_UNAVAILABLE"
    assert place(account, quote)["order_id"] == order_id
    alias_key = uuid4().hex
    assert place(account, quote, key=alias_key)["order_id"] == order_id
    assert customer_order_ids(account) == (1, [order_id])
    place(account, quote, "SANDBOX_FAILURE", status=409)
    smoke.api(carts[1 - winner][0], f"/api/user/orders/{order_id}", 404)
    smoke.api(account, f"/api/user/orders/{order_id}/reviews", 409, method="POST", payload={"score": 1})
    admin_action(admin, order_id, "cancel")
    cancelled = await_state(account, order_id, "CANCELLED")
    assert cancelled["payment_status"] == "REFUNDED" and available() == 1
    assert admin_action(admin, order_id, "cancel")["status"] == "CANCELLED"
    cancel_audit, _ = smoke.api(admin, f"/api/admin/orders/{order_id}/audit")
    assert any(row["from_status"] == "CONFIRMED" and row["to_status"] == "CANCELLATION_PENDING"
               and row["actor_role"] == "ADMIN" for row in cancel_audit)

    winning_address = first_address if winner == 0 else second_address
    new_quote = prepare(account, winning_address, sku)
    place(account, new_quote, key=alias_key, status=409)

    failed_quote = prepare(first, first_address, sku)
    failed = place(first, failed_quote, "SANDBOX_FAILURE")
    await_state(first, failed["order_id"], "PAYMENT_FAILED")
    assert available() == 1
    smoke.api(admin, f"/api/admin/orders/{failed['order_id']}/ship", 409, method="POST")

    # The replay returns the same order while processing can continue in the worker.
    final_quote = prepare(first, first_address, sku)
    final_order = place(first, final_quote)
    assert place(first, final_quote)["order_id"] == final_order["order_id"]
    shipment_id = final_order["order_id"]
    await_state(first, shipment_id, "CONFIRMED")
    smoke.api(admin, f"/api/admin/orders/{shipment_id}/deliver", 409, method="POST")
    assert admin_action(admin, shipment_id, "ship")["status"] == "SHIPPED"
    assert admin_action(admin, shipment_id, "ship")["status"] == "SHIPPED"
    delivered = admin_action(admin, shipment_id, "deliver")
    assert delivered["status"] == "DELIVERED" and delivered["delivered_at"]
    smoke.api(admin, f"/api/admin/orders/{shipment_id}/ship", 409, method="POST")
    smoke.api(admin, f"/api/admin/orders/{shipment_id}/cancel", 409, method="POST")
    fulfillment_audit, _ = smoke.api(admin, f"/api/admin/orders/{shipment_id}/audit")
    transitions = {(row["from_status"], row["to_status"]) for row in fulfillment_audit}
    assert {("CONFIRMED", "SHIPPED"), ("SHIPPED", "DELIVERED")} <= transitions
    review_path = f"/api/user/orders/{shipment_id}/reviews"
    payload = {"score": 5, "comment": "Smoke test"}
    review, _ = smoke.api(first, review_path, method="POST", payload=payload)
    replay, _ = smoke.api(first, review_path, method="POST", payload=payload)
    assert review == replay
    smoke.api(first, review_path, 409, method="POST", payload={**payload, "score": 1})
    assert available() == 0
    print("PASS: checkout, last-SKU race, replay, payment failure, refund, ownership, fulfillment and review")


if __name__ == "__main__":
    main()
