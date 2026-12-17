"""Verify sandbox checkout through a local Commerce gateway using test accounts and a one-unit fixture."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
import platform
import secrets
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import smoke_commerce as smoke


class RunEvidence:
    def __init__(self, report_dir):
        self.run_id = str(uuid4())
        self.started_at = datetime.now(timezone.utc)
        self.started_monotonic = monotonic()
        self.report_dir = Path(report_dir)
        self.result = "FAIL"
        self.error = None
        self.source_tree_clean_at_start = False
        self.fixture_sha256 = None
        self.fixture_metadata = None
        self.order_id = None
        self.payment_id = None
        self.final_order_status = None
        self.payment_status = None
        self.order_currency = None
        self.order_total_minor = None
        self.quote_total_minor = None
        self.order_matches_quote = False
        self.final_available = None
        self.review_id = None
        self.correlation_ids = {}
        self.events = []
        self.audit = []
        self.reconciliation = None
        self.staff_role_lifecycle = None
        self.staff_assignment_verified = False
        self.staff_scope_verified = False
        self.staff_projection_verified = False
        self.staff_risk_summary_redacted = False
        self.admin_delivered_queue_contains_order = False
        self.non_owner_review_denied = False
        self.fulfillment_actor_roles = {}
        self.staff_cleanup_context = None

    def capture(self, action, headers):
        correlation_id = headers.get("X-Correlation-Id")
        if not correlation_id:
            raise AssertionError(f"{action} response is missing X-Correlation-Id")
        self.correlation_ids[action] = correlation_id
        return correlation_id

    def write(self, commit):
        finished_at = datetime.now(timezone.utc)
        fixture_size = None
        if self.fixture_metadata is not None:
            fixture_size = {
                "selected_product_count": 1,
                "selected_sku_count": 1,
                "initial_available_units": self.fixture_metadata.get("initial_available"),
                "basis": "dedicated product/SKU supplied to this smoke run",
            }
        expected_transitions = [["CONFIRMED", "SHIPPED"], ["SHIPPED", "DELIVERED"]]
        actual_transitions = {
            (row.get("from_status"), row.get("to_status"))
            for row in self.audit
            if row.get("from_status") is not None or row.get("to_status") is not None
        }
        actual_transitions = sorted(actual_transitions, key=lambda item: (item[0] or "", item[1] or ""))
        report = {
            "test_id": "T42",
            "run_id": self.run_id,
            "commit": commit,
            "source_tree_clean_at_start": self.source_tree_clean_at_start,
            "environment": {
                "gateway_origin": smoke.ORIGIN,
                "platform": platform.platform(),
                "python": sys.version.split()[0],
            },
            "started_at": self.started_at.isoformat(),
            "finished_at": finished_at.isoformat(),
            "duration_seconds": round(monotonic() - self.started_monotonic, 3),
            "fixture_sha256": self.fixture_sha256,
            "fixture_metadata": self.fixture_metadata,
            "fixture_size": fixture_size,
            "result": self.result,
            "status": self.result,
            "error_count": 0 if self.result == "PASS" else 1,
            "error_count_semantics": "one count per top-level scenario failure; expected denial/conflict checks are not errors",
            "evidence_sources_expected": [
                "storefront quote and order detail",
                "catalog offer availability",
                "Admin order event timeline",
                "Admin order audit timeline",
                "Staff assignment-scoped list/detail endpoints",
                "Staff role lifecycle audit and session revocation",
            ],
            "expected": {
                "required_event_types": [
                    "OrderCreated", "OrderPlaced", "OrderConfirmed", "OrderShipped",
                    "OrderFulfillmentAssigned", "OrderDelivered", "ReviewSubmitted",
                ],
                "audit_transitions": expected_transitions,
                "fulfillment_transition_actor_roles": {"SHIPPED": "STAFF", "DELIVERED": "STAFF"},
                "staff_order_scope": "only the actively assigned order is visible",
                "staff_response_excludes": [
                    "customer_id", "customer_name", "customer_email", "price_minor", "total_minor",
                    "payment_id", "history", "risk_score", "explanation",
                ],
                "staff_role_grant_and_revoke_audited": True,
                "all_event_and_audit_correlations_match_traced_requests": True,
                "final_order_status": "DELIVERED",
                "currency": "BRL",
                "order_amount_matches_server_quote": True,
                "payment_status": "SUCCEEDED",
                "review_present": True,
                "inventory_available_after_flow": 0,
            },
            "actual": {
                "order_id": self.order_id,
                "receipt_id": self.order_id,
                "payment_id": self.payment_id,
                "final_order_status": self.final_order_status,
                "payment_status": self.payment_status,
                "currency": self.order_currency,
                "total_minor": self.order_total_minor,
                "quote_total_minor": self.quote_total_minor,
                "order_amount_matches_server_quote": self.order_matches_quote,
                "inventory_available_after_flow": self.final_available,
                "review_id": self.review_id,
                "event_types": sorted({row.get("event_type") for row in self.events}),
                "audit_transitions": [list(item) for item in actual_transitions],
                "fulfillment_transition_actor_roles": self.fulfillment_actor_roles,
                "staff_role_lifecycle": self.staff_role_lifecycle,
                "staff_assignment_verified": self.staff_assignment_verified,
                "staff_scope_verified": self.staff_scope_verified,
                "staff_projection_verified": self.staff_projection_verified,
                "staff_risk_summary_redacted": self.staff_risk_summary_redacted,
                "admin_delivered_queue_contains_order": self.admin_delivered_queue_contains_order,
                "non_owner_review_denied": self.non_owner_review_denied,
                "correlation_ids": self.correlation_ids,
                "reconciliation": self.reconciliation,
            },
            "order_id": self.order_id,
            "receipt_id": self.order_id,
            "payment_id": self.payment_id,
            "correlation_ids": self.correlation_ids,
            "events": self.events,
            "audit": self.audit,
            "reconciliation": self.reconciliation,
            "error": self.error,
        }
        report_path = self.report_dir / self.run_id / "test_report_v6.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = report_path.with_suffix(".json.tmp")
        temporary_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary_path.replace(report_path)
        print(f"T42 {self.result}: {report_path}")


def current_commit():
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=smoke.ROOT, check=True,
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain"], cwd=smoke.ROOT, check=True,
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("T42 cannot verify the Git commit and working tree; smoke execution is blocked.")
    if not commit or status.stdout.strip():
        raise RuntimeError("T42 requires a clean Git working tree so the report identifies the executed source commit.")
    return commit


def create_customer():
    session = smoke.client()
    email = f"checkout-{uuid4().hex}@example.test"
    password = secrets.token_urlsafe(24)
    smoke.api(session, "/api/auth/register", 201, method="POST",
              payload={"email": email, "password": password, "name": "Checkout smoke"})
    smoke.api(session, "/api/auth/login", method="POST",
              payload={"email": email, "password": password, "portal": "shop"})
    address, _ = smoke.api(session, "/api/user/me/addresses", 201, method="POST", payload={
        "label": "Smoke", "recipient_name": "Cliente de demonstração",
        "recipient_phone": "+5511999990000", "street": "Rua Demo", "number": "1", "city": "São Paulo",
        "state": "SP", "zip_code": "01001-000",
    })
    return session, address["address_id"]


def create_staff_candidate(guest, admin, evidence):
    email = f"staff-smoke-{uuid4().hex}@example.test"
    password = secrets.token_urlsafe(24)
    profile, _ = smoke.api(guest, "/api/auth/register", 201, method="POST",
                           payload={"email": email, "password": password, "name": "Staff smoke"})
    staff_id = profile["customer_id"]
    evidence.staff_cleanup_context = (admin, staff_id, None)
    grant, grant_headers = smoke.api(admin, f"/api/admin/accounts/{staff_id}/roles", method="POST", payload={
        "role": "STAFF", "action": "grant", "reason": "T42 isolated Staff fulfillment smoke",
    })
    assert grant["account_id"] == staff_id and {"USER", "STAFF"} <= set(grant["roles"])
    staff = smoke.client()
    evidence.staff_cleanup_context = (admin, staff_id, staff)
    login_result, login_headers = smoke.api(staff, "/api/auth/login", method="POST", payload={
        "email": email, "password": password, "portal": "shop",
    })
    assert login_result["portal"] == "shop" and "STAFF" in login_result["user"]["roles"]
    assert "access_token" not in login_result and "HttpOnly" in login_headers["Set-Cookie"]
    role_audit, _ = smoke.api(admin, f"/api/admin/accounts/{staff_id}/roles/audit")
    grant_audit = next((row for row in role_audit["items"]
                        if row["role"] == "STAFF" and row["action"] == "identity.role.grant"), None)
    assert grant_audit and grant_audit["correlation_id"] == grant_headers["X-Correlation-Id"]
    assert grant_audit["subject_id"] == staff_id and "STAFF" in grant_audit["roles_after"]
    smoke.api(staff, "/api/admin/orders", 403)
    smoke.api(staff, f"/api/admin/accounts/{staff_id}/roles/audit", 403)
    empty_staff_orders, _ = smoke.api(staff, "/api/staff/orders")
    assert not empty_staff_orders["items"]
    evidence.staff_role_lifecycle = {
        "role": "STAFF",
        "grant_audit_present": True,
        "grant_audit_correlation_matches": True,
        "grant_correlation_id": grant_headers["X-Correlation-Id"],
        "admin_routes_denied": True,
        "initial_assignment_count": 0,
    }
    return staff, staff_id


def revoke_staff_candidate(admin, staff_id, staff, evidence):
    lifecycle = evidence.staff_role_lifecycle
    if lifecycle is None:
        lifecycle = {}
        evidence.staff_role_lifecycle = lifecycle
    result, headers = smoke.api(admin, f"/api/admin/accounts/{staff_id}/roles", method="POST", payload={
        "role": "STAFF", "action": "revoke", "reason": "T42 isolated Staff role cleanup",
    })
    if result.get("account_id") != staff_id or "STAFF" in result.get("roles", []):
        raise AssertionError("The ephemeral T42 account still has STAFF after role cleanup.")
    if result.get("changed"):
        lifecycle["revoke_request_correlation_id"] = headers.get("X-Correlation-Id")
        lifecycle["revoke_action_changed_role"] = True
    else:
        lifecycle.setdefault("revoke_action_changed_role", None)
        lifecycle.setdefault("revoke_retry_correlation_ids", []).append(headers.get("X-Correlation-Id"))
    if staff is not None:
        smoke.api(staff, "/api/auth/me", 401)
        smoke.api(staff, "/api/staff/orders", 401)
    role_audit, _ = smoke.api(admin, f"/api/admin/accounts/{staff_id}/roles/audit")
    grant_audit = next((row for row in role_audit["items"]
                        if row["role"] == "STAFF" and row["action"] == "identity.role.grant"), None)
    revoke_audit = next((row for row in role_audit["items"]
                         if row["role"] == "STAFF" and row["action"] == "identity.role.revoke"), None)
    if grant_audit and (
        not revoke_audit or revoke_audit.get("subject_id") != staff_id
        or "STAFF" in revoke_audit.get("roles_after", [])
    ):
        raise AssertionError("The T42 STAFF revocation audit is missing or inconsistent.")
    expected_revoke_correlation = lifecycle.get("revoke_request_correlation_id")
    if result.get("changed") and (
        not revoke_audit or revoke_audit.get("correlation_id") != headers.get("X-Correlation-Id")
    ):
        raise AssertionError("The T42 STAFF revocation correlation does not match its audited request.")
    if expected_revoke_correlation and revoke_audit and revoke_audit.get("correlation_id") != expected_revoke_correlation:
        raise AssertionError("The T42 STAFF revocation correlation does not match its audited request.")
    lifecycle.update({
        "revoke_audit_present": bool(revoke_audit),
        "revoke_audit_correlation_matches": (
            revoke_audit.get("correlation_id") == expected_revoke_correlation
            if expected_revoke_correlation and revoke_audit else None
        ),
        "session_revoked": True,
        "cleanup_left_no_staff_role": True,
    })
    evidence.staff_cleanup_context = None
    if evidence.reconciliation is not None:
        evidence.reconciliation["staff_role_lifecycle_audited"] = all(
            lifecycle.get(field) is True
            for field in ("grant_audit_present", "revoke_audit_present", "session_revoked", "cleanup_left_no_staff_role")
        )
        revoke_correlation_status = lifecycle.get("revoke_audit_correlation_matches")
        evidence.reconciliation["staff_role_audit_correlations_match"] = (
            False if lifecycle.get("grant_audit_correlation_matches") is not True
            else revoke_correlation_status if isinstance(revoke_correlation_status, bool)
            else None
        )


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
    return True


def customer_order_ids(session):
    page, _ = smoke.api(session, "/api/user/orders?page=1&limit=100")
    return page["total_matching"], [order["order_id"] for order in page["items"]]


def place(session, quote, method="SANDBOX_SUCCESS", status=202, *, key=None, evidence=None, action=None):
    order, headers = smoke.api(session, "/api/user/orders", status, method="POST",
                               payload={"quote_id": quote["quote_id"], "payment_method": method},
                               headers={"Idempotency-Key": key or quote["quote_id"]})
    if evidence is not None:
        evidence.capture(action or "place_order", headers)
    return order


def await_state(session, order_id, *states):
    deadline = monotonic() + 22
    while monotonic() < deadline:
        order, _ = smoke.api(session, f"/api/user/orders/{order_id}")
        if order["status"] in states:
            return order
        sleep(0.25)
    raise AssertionError(f"Order {order_id} did not reach {states}. Last state: {order['status']}")


def admin_action(admin, order_id, action, *, evidence=None, trace_name=None):
    result, headers = smoke.api(admin, f"/api/admin/orders/{order_id}/{action}", method="POST")
    if evidence is not None:
        evidence.capture(trace_name or f"admin_{action}", headers)
    return result


def run_scenario(args, evidence):
    smoke.ORIGIN = f"http://127.0.0.1:{args.port}"
    guest = smoke.client()
    if not args.sku or not args.product_id:
        raise RuntimeError("T42 requires --sku and --product-id for a dedicated one-unit fixture; it will consume that unit.")
    sku = args.sku
    product_id = args.product_id

    fixture_product, _ = smoke.api(guest, f"/api/user/catalog/products/{product_id}")
    fixture_offer = next(offer for offer in fixture_product["offers"] if offer["sku"] == sku)
    fixture_metadata = {
        "product_id": product_id,
        "sku": sku,
        "currency": fixture_offer.get("currency", "BRL"),
        "price_minor": fixture_offer["price_minor"],
        "initial_available": fixture_offer["available"],
    }
    evidence.fixture_metadata = fixture_metadata
    evidence.fixture_sha256 = hashlib.sha256(
        json.dumps(fixture_metadata, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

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
    staff, staff_id = create_staff_candidate(guest, admin, evidence)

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
    final_order = place(first, final_quote, evidence=evidence, action="shipment_order_create")
    evidence.order_matches_quote = assert_order_matches_quote(final_order, final_quote)
    assert place(first, final_quote)["order_id"] == final_order["order_id"]
    shipment_id = final_order["order_id"]
    evidence.order_id = shipment_id
    evidence.order_currency = final_order["currency"]
    evidence.order_total_minor = final_order["total_minor"]
    evidence.quote_total_minor = final_quote["total_minor"]
    await_state(first, shipment_id, "CONFIRMED")
    shipment_detail, _ = smoke.api(first, f"/api/user/orders/{shipment_id}")
    evidence.payment_id = shipment_detail.get("payment_id")
    evidence.payment_status = shipment_detail.get("payment_status")
    assert evidence.payment_id and evidence.payment_status == "SUCCEEDED"
    smoke.api(admin, f"/api/admin/orders/{shipment_id}/deliver", 409, method="POST")
    assignment, assignment_headers = smoke.api(
        admin, f"/api/admin/orders/{shipment_id}/assignment", method="POST", payload={
            "action": "assign", "staff_id": staff_id,
            "expires_at": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
            "reason": "T42 isolated Staff fulfillment assignment",
        },
    )
    evidence.capture("shipment_assign_staff", assignment_headers)
    assert assignment["changed"] and assignment["assignment"]["staff_id"] == staff_id
    assert not assignment["assignment"].get("revoked_at")
    evidence.staff_assignment_verified = True
    smoke.api(staff, f"/api/admin/orders/{shipment_id}/assignment", 403, method="POST", payload={
        "action": "revoke", "reason": "Staff cannot manage fulfillment assignments",
    })
    unassigned_order_id = finals[1 - winner]["order_id"]
    smoke.api(staff, f"/api/staff/orders/{unassigned_order_id}", 404)
    staff_page, _ = smoke.api(staff, "/api/staff/orders")
    assert [row["order_id"] for row in staff_page["items"]] == [shipment_id]
    evidence.staff_scope_verified = True
    staff_order, _ = smoke.api(staff, f"/api/staff/orders/{shipment_id}")
    forbidden_staff_fields = {
        "customer_id", "customer_name", "customer_email", "price_minor", "total_minor",
        "payment_id", "history", "risk_score", "explanation",
    }
    assert not (forbidden_staff_fields & set(staff_order))
    assert all(not (forbidden_staff_fields & set(item)) for item in staff_order["items"])
    assert staff_order["order_id"] == shipment_id
    evidence.staff_projection_verified = True
    risk_summary, _ = smoke.api(staff, f"/api/staff/orders/{shipment_id}/risk-summary")
    safe_risk_summary_fields = {"order_id", "risk_status", "reason_code", "assessed_at"}
    unsafe_risk_fields = {
        "raw_score", "calibrated_score", "threshold", "risk_score", "raw_margin",
        "shap_base_value", "shap_contributions", "shap_values", "explanation",
    }
    if (risk_summary.get("order_id") != shipment_id or "risk_status" not in risk_summary
            or not set(risk_summary).issubset(safe_risk_summary_fields)
            or unsafe_risk_fields.intersection(risk_summary)):
        raise AssertionError("Staff risk summary contains missing identity or non-redacted score/SHAP fields.")
    evidence.staff_risk_summary_redacted = True
    shipped, ship_headers = smoke.api(
        staff, f"/api/staff/orders/{shipment_id}/ship", method="POST",
    )
    evidence.capture("shipment_ship", ship_headers)
    assert shipped["status"] == "SHIPPED"
    replayed_ship, _ = smoke.api(staff, f"/api/staff/orders/{shipment_id}/ship", method="POST")
    assert replayed_ship == shipped
    delivered, deliver_headers = smoke.api(
        staff, f"/api/staff/orders/{shipment_id}/deliver", method="POST",
    )
    evidence.capture("shipment_deliver", deliver_headers)
    assert delivered["status"] == "DELIVERED"
    delivered_admin_queue, _ = smoke.api(admin, "/api/admin/orders?status=DELIVERED")
    if not any(row["order_id"] == shipment_id and row["status"] == "DELIVERED"
               for row in delivered_admin_queue["items"]):
        raise AssertionError("Admin DELIVERED order queue is missing the delivered shipment.")
    evidence.admin_delivered_queue_contains_order = True
    smoke.api(staff, f"/api/staff/orders/{shipment_id}", 404)
    admin_order, _ = smoke.api(admin, f"/api/admin/orders/{shipment_id}")
    assert admin_order["status"] == "DELIVERED" and admin_order["delivered_at"]
    evidence.final_order_status = admin_order["status"]
    assert admin_order["fulfillment_assignment"]["revoked_at"]
    smoke.api(admin, f"/api/admin/orders/{shipment_id}/ship", 409, method="POST")
    smoke.api(admin, f"/api/admin/orders/{shipment_id}/cancel", 409, method="POST")
    fulfillment_audit, _ = smoke.api(admin, f"/api/admin/orders/{shipment_id}/audit")
    transitions = {(row["from_status"], row["to_status"]) for row in fulfillment_audit}
    assert {("CONFIRMED", "SHIPPED"), ("SHIPPED", "DELIVERED")} <= transitions
    review_path = f"/api/user/orders/{shipment_id}/reviews"
    payload = {"score": 5, "comment": "Smoke test"}
    non_owner = carts[1 - winner][0]
    smoke.api(non_owner, review_path, 404, method="POST", payload=payload)
    evidence.non_owner_review_denied = True
    review, review_headers = smoke.api(first, review_path, method="POST", payload=payload)
    evidence.capture("shipment_review", review_headers)
    assert review.get("review_id")
    evidence.review_id = review["review_id"]
    replay, _ = smoke.api(first, review_path, method="POST", payload=payload)
    assert review == replay
    smoke.api(first, review_path, 409, method="POST", payload={**payload, "score": 1})
    evidence.final_available = available()
    assert evidence.final_available == 0
    raw_events, _ = smoke.api(admin, f"/api/admin/orders/{shipment_id}/events")
    raw_audit, _ = smoke.api(admin, f"/api/admin/orders/{shipment_id}/audit")
    evidence.events = [{
        key: row[key]
        for key in ("event_id", "event_type", "aggregate_version", "occurred_at", "correlation_id")
    } for row in raw_events]
    evidence.audit = [{
        key: row[key]
        for key in ("audit_id", "occurred_at", "correlation_id", "actor_role", "action", "from_status", "to_status")
        if key in row
    } for row in raw_audit]
    required_events = {
        "OrderCreated", "OrderPlaced", "OrderConfirmed", "OrderFulfillmentAssigned",
        "OrderShipped", "OrderDelivered", "ReviewSubmitted",
    }
    event_types = {row["event_type"] for row in evidence.events}
    assert required_events <= event_types, f"Missing order events: {sorted(required_events - event_types)}"
    expected_audit_transitions = {("CONFIRMED", "SHIPPED"), ("SHIPPED", "DELIVERED")}
    audit_transitions = {
        (row["from_status"], row["to_status"])
        for row in evidence.audit
        if row.get("from_status") is not None and row.get("to_status") is not None
    }
    assert expected_audit_transitions <= audit_transitions
    evidence.fulfillment_actor_roles = {
        row["to_status"]: row["actor_role"]
        for row in evidence.audit
        if row.get("action") == "order.status_transition"
        and row.get("to_status") in {"SHIPPED", "DELIVERED"}
    }
    assert evidence.fulfillment_actor_roles == {"SHIPPED": "STAFF", "DELIVERED": "STAFF"}
    expected_correlations = set(evidence.correlation_ids.values())
    unmatched_events = [row for row in evidence.events if row["correlation_id"] not in expected_correlations]
    unmatched_audit = [row for row in evidence.audit if row["correlation_id"] not in expected_correlations]
    assert not unmatched_events, "Order/payment event correlation IDs do not reconcile with traced requests"
    assert not unmatched_audit, "Audit correlation IDs do not reconcile with traced requests"
    evidence.reconciliation = {
        "order_id_matches_receipt_id": evidence.order_id == shipment_id,
        "order_amount_matches_server_quote": evidence.order_matches_quote,
        "payment_id_present": bool(evidence.payment_id),
        "payment_succeeded": evidence.payment_status == "SUCCEEDED",
        "review_id_present": bool(evidence.review_id),
        "initial_inventory_one_and_final_inventory_zero": (
            fixture_metadata["initial_available"] == 1 and evidence.final_available == 0
        ),
        "required_events_present": sorted(required_events & event_types),
        "audit_transitions_present": [list(item) for item in sorted(audit_transitions)],
        "fulfillment_transition_actor_roles": evidence.fulfillment_actor_roles,
        "staff_role_lifecycle_audited": False,
        "staff_assignment_verified": evidence.staff_assignment_verified,
        "staff_scope_verified": evidence.staff_scope_verified,
        "staff_projection_verified": evidence.staff_projection_verified,
        "event_correlations_match_traced_requests": True,
        "audit_correlations_match_traced_requests": True,
    }

    revoke_staff_candidate(admin, staff_id, staff, evidence)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8088)
    parser.add_argument("--sku", help="Required dedicated fixture SKU with one available unit; the flow consumes it.")
    parser.add_argument("--product-id", help="Required product ID belonging to the dedicated fixture SKU.")
    parser.add_argument("--report-dir", type=Path,
                        default=smoke.ROOT / "artifacts/v6/commerce/t42-smoke-runs",
                        help="Directory for structured T42 run reports.")
    args = parser.parse_args()
    evidence = RunEvidence(args.report_dir)
    commit = "UNKNOWN"
    try:
        commit = current_commit()
        evidence.source_tree_clean_at_start = True
        run_scenario(args, evidence)
        evidence.result = "PASS"
    except SystemExit as exc:
        evidence.error = {"type": "SystemExit", "message": str(exc)[:500]}
        raise
    except Exception as exc:
        evidence.error = {"type": type(exc).__name__, "message": str(exc)[:500]}
        raise
    finally:
        if evidence.staff_cleanup_context:
            admin, staff_id, staff = evidence.staff_cleanup_context
            try:
                revoke_staff_candidate(admin, staff_id, staff, evidence)
            except Exception as cleanup_exc:
                evidence.result = "FAIL"
                if evidence.staff_role_lifecycle is None:
                    evidence.staff_role_lifecycle = {}
                evidence.staff_role_lifecycle["cleanup_error"] = {
                    "type": type(cleanup_exc).__name__, "message": str(cleanup_exc)[:300],
                }
                if evidence.error is None:
                    evidence.error = {"type": "STAFF_ROLE_CLEANUP_FAILED", "message": str(cleanup_exc)[:500]}
        evidence.write(commit)


if __name__ == "__main__":
    main()
