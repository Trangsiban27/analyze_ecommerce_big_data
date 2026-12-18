"""Run isolated Chapter 2 Commerce runtime acceptance on olist-v6-demo only."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Barrier
from time import monotonic, sleep
from urllib.parse import urlencode
from uuid import uuid4
import hashlib
import json
import platform
import subprocess
import sys

import smoke_commerce as smoke


ROOT = Path(__file__).resolve().parents[1]
PORT = 8090
ORIGIN = f"http://127.0.0.1:{PORT}"
PRODUCT_ID = "b98992ea80b467987a7fbb88e7f2076a"
SKU = "b98992ea80b467987a7fbb88e7f2076a-25be943a321c8938947bdaabca979a90"
OUTPUT_ROOT = ROOT / "artifacts/v6/commerce/ch2-commerce-runtime-runs"
RUN_ID = str(uuid4())
STARTED = datetime.now(timezone.utc)
CHECKS: list[dict] = []


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_metadata() -> dict:
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.splitlines()
    return {"commit": commit, "working_tree_clean": not status, "dirty_entry_count": len(status)}


def api(session, checks, name, path, expected_status=200, *, method=None, payload=None, headers=None):
    body, response_headers = smoke.open_url(
        session, path, expected_status, method=method, payload=payload, headers=headers
    )
    correlation_id = response_headers.get("X-Correlation-Id")
    checks.append({
        "name": name,
        "status": "PASS",
        "http_status": expected_status,
        "correlation_id": correlation_id,
    })
    return (json.loads(body) if body else None), response_headers


def customer(checks, label: str):
    session = smoke.client()
    email = f"ch2-{label}-{uuid4().hex}@example.test"
    password = uuid4().hex + "!A2"
    api(session, checks, f"{label}_registration", "/api/auth/register", 201,
        method="POST", payload={"email": email, "password": password, "name": "Chapter 2 isolated audit"})
    api(session, checks, f"{label}_login", "/api/auth/login", 200,
        method="POST", payload={"email": email, "password": password, "portal": "shop"})
    address, _ = api(session, checks, f"{label}_address", "/api/user/me/addresses", 201,
        method="POST", payload={
            "label": "Chapter 2", "recipient_name": "Isolated audit", "recipient_phone": "+5511999990000",
            "street": "Rua Demo", "number": "1", "city": "São Paulo", "state": "SP",
            "zip_code": "01001-000",
        })
    return session, address["address_id"]


def quote_for(session, address_id, checks, name):
    api(session, checks, f"{name}_cart_one_unit", f"/api/user/cart/items/{SKU}", method="PUT", payload={"qty": 1})
    quote, _ = api(session, checks, f"{name}_quote", "/api/user/checkout/quote", 201,
                   method="POST", payload={"address_id": address_id})
    return quote


def current_stock(admin, checks):
    query = urlencode({"q": "Kitchen dining laundry garden furniture B98992", "limit": 100})
    page, _ = api(admin, checks, "admin_inventory_read", f"/api/admin/products?{query}")
    matches = [row for row in page["items"] if row["sku"] == SKU]
    if len(matches) != 1:
        raise AssertionError(f"Expected exactly one dedicated SKU in isolated Admin catalog; got {len(matches)}")
    row = matches[0]
    return {key: row[key] for key in ("sku", "on_hand", "reserved", "available")}


def await_terminal(session, order_id, checks, label):
    deadline = monotonic() + 25
    while monotonic() < deadline:
        order, _ = api(session, checks, f"{label}_poll", f"/api/user/orders/{order_id}")
        if order["status"] in {"CONFIRMED", "CANCELLED"}:
            return order
        sleep(0.25)
    raise AssertionError(f"Order {order_id} did not reach CONFIRMED or CANCELLED in 25 seconds")


def run() -> dict:
    # The shared smoke client reads credentials from .env.commerce but all requests
    # are explicitly pinned to the dedicated loopback gateway.
    smoke.ORIGIN = ORIGIN
    if smoke.ORIGIN != "http://127.0.0.1:8090":
        raise AssertionError("Refusing to run outside the isolated port-8090 gateway")
    run_id = RUN_ID
    checks = CHECKS
    started = STARTED
    anonymous = smoke.client()
    product, _ = api(anonymous, checks, "dedicated_product_available", f"/api/user/catalog/products/{PRODUCT_ID}")
    offer_rows = [row for row in product["offers"] if row["sku"] == SKU]
    if len(offer_rows) != 1 or offer_rows[0]["available"] != 1:
        raise AssertionError("The isolated dedicated fixture must have exactly one available unit at start")
    fixture = {"product_id": PRODUCT_ID, "sku": SKU, "price_minor": offer_rows[0]["price_minor"],
               "currency": offer_rows[0].get("currency", "BRL"), "initial_available": 1}

    first, first_address = customer(checks, "customer_a")
    second, second_address = customer(checks, "customer_b")

    # T30 negative HTTP cases; all use only the isolated demo database.
    api(anonymous, checks, "T30_nonexistent_product_rejected", "/api/user/catalog/products/no-such-ch2-product", 404)
    for quantity in (0, -1):
        api(first, checks, f"T30_invalid_quantity_{quantity}_rejected", f"/api/user/cart/items/{SKU}", 400,
            method="PUT", payload={"qty": quantity})
    api(first, checks, "T30_unknown_sku_rejected", "/api/user/cart/items/no-such-ch2-sku", 409,
        method="PUT", payload={"qty": 1})
    api(first, checks, "T30_quantity_above_fixture_stock_rejected", f"/api/user/cart/items/{SKU}", 409,
        method="PUT", payload={"qty": 2})

    quotes = [quote_for(first, first_address, checks, "customer_a"),
              quote_for(second, second_address, checks, "customer_b")]
    # T31 attempts to submit a client-authored price/total. The request schema must reject it.
    for index, session in enumerate((first, second)):
        quote = quotes[index]
        api(session, checks, f"T31_customer_{index+1}_client_reprice_rejected", "/api/user/orders", 400,
            method="POST", payload={
                "quote_id": quote["quote_id"], "payment_method": "SANDBOX_SUCCESS",
                "items": [{"sku": SKU, "qty": 1, "price_minor": 1}],
                "items_total_minor": 1, "shipping_minor": 0, "total_minor": 1,
            }, headers={"Idempotency-Key": f"tamper-{uuid4().hex}"})

    admin = smoke.client()
    smoke.login(admin, "admin", "admin.ops@olist.demo", "COMMERCE_ADMIN_PASSWORD")
    initial_stock = current_stock(admin, checks)
    if initial_stock != {"sku": SKU, "on_hand": 1, "reserved": 0, "available": 1}:
        raise AssertionError(f"Unexpected isolated stock before race: {initial_stock}")

    # T32 two-customer checkout race. A barrier aligns requests immediately before POST.
    barrier = Barrier(2)
    def place(index):
        session, quote = (first, quotes[0]) if index == 0 else (second, quotes[1])
        barrier.wait(timeout=5)
        return api(session, checks, f"T32_customer_{index+1}_checkout", "/api/user/orders", 202,
                   method="POST", payload={"quote_id": quote["quote_id"], "payment_method": "SANDBOX_SUCCESS"},
                   headers={"Idempotency-Key": quote["quote_id"]})[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        created = list(pool.map(place, (0, 1)))
    finals = [await_terminal(session, order["order_id"], checks, f"T32_customer_{index+1}")
              for index, (session, order) in enumerate(zip((first, second), created))]
    states = sorted(row["status"] for row in finals)
    if states != ["CANCELLED", "CONFIRMED"]:
        raise AssertionError(f"One-unit checkout race must yield one winner and one cancellation; got {states}")
    winner_index = next(index for index, row in enumerate(finals) if row["status"] == "CONFIRMED")
    loser_index = 1 - winner_index
    winner_session, winner_quote, winner_order = (first, quotes[0], finals[0]) if winner_index == 0 else (second, quotes[1], finals[1])
    loser_order = finals[loser_index]
    if loser_order.get("failure_reason") != "STOCK_UNAVAILABLE":
        raise AssertionError(f"Losing checkout must have STOCK_UNAVAILABLE; got {loser_order.get('failure_reason')}")

    retry, _ = api(winner_session, checks, "T32_exact_same_key_retry_returns_same_order", "/api/user/orders", 202,
                   method="POST", payload={"quote_id": winner_quote["quote_id"], "payment_method": "SANDBOX_SUCCESS"},
                   headers={"Idempotency-Key": winner_quote["quote_id"]})
    if retry["order_id"] != winner_order["order_id"]:
        raise AssertionError("An exact idempotency retry did not return the original order")
    api(winner_session, checks, "T32_changed_payment_same_key_conflict", "/api/user/orders", 409,
        method="POST", payload={"quote_id": winner_quote["quote_id"], "payment_method": "SANDBOX_FAILURE"},
        headers={"Idempotency-Key": winner_quote["quote_id"]})
    if (await_terminal(winner_session, winner_order["order_id"], checks, "T32_winner_after_retry"))["status"] != "CONFIRMED":
        raise AssertionError("Same-key retry changed the winning order's terminal state")
    if (await_terminal((first, second)[loser_index], loser_order["order_id"], checks, "T32_loser_after_retry"))["status"] != "CANCELLED":
        raise AssertionError("A losing checkout changed state after a winner retry")

    user_counts = []
    for index, session in enumerate((first, second)):
        page, _ = api(session, checks, f"T32_customer_{index+1}_order_count", "/api/user/orders?page=1&limit=100")
        user_counts.append(page["total_matching"])
    if user_counts != [1, 1]:
        raise AssertionError(f"Each customer should have one order record after race/retry; got {user_counts}")
    final_stock = current_stock(admin, checks)
    # The winning sandbox payment has completed by the time both orders reach
    # terminal state, so the one reserved unit is committed: on_hand 1→0 and
    # reserved returns to 0. Pending payment would instead retain 1/1.
    if final_stock != {"sku": SKU, "on_hand": 0, "reserved": 0, "available": 0}:
        raise AssertionError(f"One-unit race oversold or left a stale reservation: {final_stock}")
    checks.append({"name": "T32_exactly_one_confirmed_one_cancelled_stock_committed_once", "status": "PASS",
                   "actual": {"terminal_states": states, "per_customer_order_counts": user_counts,
                              "initial_stock": initial_stock, "final_stock": final_stock}})

    # T34/T35 negative cases are non-mutating rejection paths on the confirmed winner.
    api(admin, checks, "T34_direct_deliver_before_shipment_rejected", f"/api/admin/orders/{winner_order['order_id']}/deliver", 409,
        method="POST")
    api((first, second)[loser_index], checks, "T35_non_owner_review_rejected", f"/api/user/orders/{winner_order['order_id']}/reviews", 404,
        method="POST", payload={"score": 5, "comment": "isolated negative case"})
    api(winner_session, checks, "T35_review_before_delivery_rejected", f"/api/user/orders/{winner_order['order_id']}/reviews", 409,
        method="POST", payload={"score": 5, "comment": "isolated negative case"})
    for score in (0, 6, 1.5, "5"):
        api(winner_session, checks, f"T35_invalid_review_score_{score}_rejected", f"/api/user/orders/{winner_order['order_id']}/reviews", 400,
            method="POST", payload={"score": score, "comment": "isolated negative case"})

    finished = datetime.now(timezone.utc)
    git = git_metadata()
    report = {
        "artifact_id": "v6-ch2-commerce-runtime-acceptance-v1",
        "run_id": run_id,
        "test_ids": ["T30", "T31", "T32", "T34", "T35"],
        "status": "PASS",
        "result": "PASS",
        "scope": "Only isolated Compose project olist-v6-demo at http://127.0.0.1:8090; no shared olist-commerce service or database accessed.",
        "environment": {"compose_project": "olist-v6-demo", "gateway_origin": ORIGIN,
                        "python": sys.version.split()[0], "platform": platform.platform()},
        "source": {**git, "script_path": "scripts/run_v6_ch2_commerce_runtime_acceptance.py",
                   "script_sha256": sha256(Path(__file__))},
        "fixture": fixture,
        "started_at_utc": started.isoformat(),
        "completed_at_utc": finished.isoformat(),
        "winner_order_id": winner_order["order_id"],
        "loser_order_id": loser_order["order_id"],
        "checks_passed": len(checks),
        "checks_failed": 0,
        "checks": checks,
        "mutated_only_isolated_demo_db": True,
        "shared_commerce_db_accessed": False,
    }
    output = OUTPUT_ROOT / run_id
    output.mkdir(parents=True, exist_ok=False)
    report_path = output / "test_report_v1.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {
        "artifact_id": report["artifact_id"], "status": report["status"], "run_id": run_id,
        "repository_commit": git["commit"], "runner_sha256": report["source"]["script_sha256"],
        "report_sha256": sha256(report_path), "gateway_origin": ORIGIN,
        "compose_project": "olist-v6-demo", "database_mutations_by_test": "isolated_demo_only",
        "shared_commerce_db_accessed": False,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": "PASS", "run_id": run_id, "checks_passed": len(checks),
                      "winner_order_id": winner_order["order_id"], "loser_order_id": loser_order["order_id"],
                      "report": str(report_path)}, ensure_ascii=False))
    return report


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
        output = OUTPUT_ROOT / RUN_ID
        output.mkdir(parents=True, exist_ok=True)
        report_path = output / "test_report_v1.json"
        git = git_metadata()
        report = {
            "artifact_id": "v6-ch2-commerce-runtime-acceptance-v1",
            "run_id": RUN_ID,
            "test_ids": ["T30", "T31", "T32", "T34", "T35"],
            "status": "FAIL",
            "scope": "Only isolated Compose project olist-v6-demo at http://127.0.0.1:8090; no shared olist-commerce service or database accessed.",
            "source": {**git, "script_path": "scripts/run_v6_ch2_commerce_runtime_acceptance.py",
                       "script_sha256": sha256(Path(__file__))},
            "started_at_utc": STARTED.isoformat(),
            "completed_at_utc": datetime.now(timezone.utc).isoformat(),
            "checks_passed": sum(row.get("status") == "PASS" for row in CHECKS),
            "checks_failed": 1,
            "checks": CHECKS,
            "error": {"type": type(exc).__name__, "message": str(exc)[:500]},
            "mutated_only_isolated_demo_db": True,
            "shared_commerce_db_accessed": False,
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (output / "manifest.json").write_text(json.dumps({
            "artifact_id": report["artifact_id"], "status": "FAIL", "run_id": RUN_ID,
            "repository_commit": git["commit"], "runner_sha256": report["source"]["script_sha256"],
            "report_sha256": sha256(report_path), "gateway_origin": ORIGIN,
            "compose_project": "olist-v6-demo", "database_mutations_by_test": "isolated_demo_only",
            "shared_commerce_db_accessed": False,
        }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"status": "FAIL", "run_id": RUN_ID, "checks_passed": report["checks_passed"],
                          "error": report["error"], "report": str(report_path)}, ensure_ascii=False))
        raise
