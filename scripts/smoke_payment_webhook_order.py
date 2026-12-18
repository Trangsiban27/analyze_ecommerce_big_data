"""Verify a public signed callback against a real order on a dedicated Compose project."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep, time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

import smoke_commerce as smoke

ROOT = Path(__file__).resolve().parents[1]


def compose(project: str, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", "compose", "--env-file", str(ROOT / ".env.commerce"),
         "-f", str(ROOT / "compose.commerce.yml"), "-p", project, *args],
        cwd=ROOT, env=env, text=True, capture_output=True, timeout=30,
    )


def verify_project_gateway(project: str, origin: str) -> None:
    parsed = urlsplit(origin)
    env = {**os.environ, "COMMERCE_PORT": str(parsed.port),
           "COMMERCE_ORIGIN": origin.rstrip("/")}
    result = compose(project, "port", "gateway", "80", env=env)
    if result.returncode:
        raise RuntimeError("could not verify the isolated Compose gateway binding")
    binding = urlsplit("http://" + result.stdout.strip())
    if binding.hostname not in {"127.0.0.1", "localhost"} or binding.port != parsed.port:
        raise RuntimeError("origin does not match the dedicated Compose gateway binding")


def verify_deferred_callback_mode(project: str) -> None:
    result = compose(project, "exec", "-T", "payment", "python", "-c",
                     "import os; print(os.getenv('COMMERCE_PAYMENT_SANDBOX_AUTO_CALLBACK', 'true').lower())")
    if result.returncode or result.stdout.strip() != "false":
        raise RuntimeError("isolated payment service must have deferred sandbox callbacks enabled")


def payment_read(project: str, order_id: str) -> dict:
    script = (
        "import json, os\nfrom pymongo import MongoClient\n"
        f"order_id={order_id!r}\n"
        "client=MongoClient(os.environ['MONGO_URI'], serverSelectionTimeoutMS=10000)\n"
        "payment=client.get_default_database().payments.find_one({'_id':order_id}, {'_id':1,'payment_id':1,'total_minor':1,'currency':1,'method':1,'status':1,'provider_event_id':1,'provider_transaction_id':1})\n"
        "print('ORDER_WEBHOOK_PAYMENT:'+json.dumps(payment))\n"
    )
    command = ["docker", "compose", "--env-file", str(ROOT / ".env.commerce"),
               "-f", str(ROOT / "compose.commerce.yml"), "-p", project,
               "exec", "-T", "payment", "python", "-"]
    result = subprocess.run(command, cwd=ROOT, input=script, text=True, capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError("read-only payment lookup failed in isolated project")
    marker = "ORDER_WEBHOOK_PAYMENT:"
    for line in result.stdout.splitlines():
        if line.startswith(marker):
            return json.loads(line[len(marker):])
    raise RuntimeError("payment service returned no payment fixture")


def public_webhook(
    origin: str,
    secret: bytes,
    payment: dict,
    order_id: str,
    *,
    total_minor: int | None = None,
    signing_secret: bytes | None = None,
) -> tuple[int, dict, str]:
    event = {
        "provider_event_id": payment["provider_event_id"],
        "order_id": order_id,
        "status": "SUCCEEDED",
        "total_minor": payment["total_minor"] if total_minor is None else total_minor,
        "currency": payment["currency"],
        "provider_transaction_id": payment["provider_transaction_id"],
    }
    body = json.dumps(event, sort_keys=True, separators=(",", ":")).encode()
    timestamp = int(time())
    signature = hmac.new(signing_secret or secret, str(timestamp).encode() + b"." + body,
                         hashlib.sha256).hexdigest()
    correlation_id = str(uuid4())
    request = Request(origin + "/payments/webhooks/provider", data=body, method="POST", headers={
        "Content-Type": "application/json", "X-Sandbox-Signature": f"t={timestamp},v1={signature}",
        "X-Correlation-Id": correlation_id,
    })
    try:
        response = build_opener(ProxyHandler({})).open(request, timeout=15)
    except HTTPError as exc:
        response = exc
    with response:
        return response.status, json.loads(response.read()), correlation_id


def wait_for_order(session, order_id: str, expected_status: str, timeout: int = 30) -> dict:
    deadline = monotonic() + timeout
    last = None
    while monotonic() < deadline:
        last, _ = smoke.api(session, f"/api/user/orders/{order_id}")
        if last["status"] == expected_status:
            return last
        sleep(0.35)
    raise AssertionError(f"order did not reach {expected_status}; last status={last and last.get('status')}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="Dedicated project: olist-mvp-acceptance-order-webhook-YYYYMMDD")
    parser.add_argument("--origin", required=True, help="Loopback gateway origin for that project")
    parser.add_argument("--sku", required=True, help="Available SKU from this isolated project's seed")
    parser.add_argument("--product-id", required=True, help="Product ID for the seeded SKU")
    parser.add_argument("--report-dir", help="Optional report parent directory")
    args = parser.parse_args()
    if not re.fullmatch(r"olist-mvp-acceptance-order-webhook-[0-9]{8}", args.project):
        parser.error("--project must use the dedicated olist-mvp-acceptance-order-webhook-YYYYMMDD name")
    parts = urlsplit(args.origin)
    if parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "localhost"} or not parts.port:
        parser.error("--origin must be an explicit loopback http origin")
    secret_text = smoke.SETTINGS.get("COMMERCE_PAYMENT_WEBHOOK_SECRET", "")
    if len(secret_text) < 32:
        parser.error("configured webhook key is unavailable")
    smoke.ORIGIN = args.origin.rstrip("/")
    origin = smoke.ORIGIN
    run_id = str(uuid4())
    reports = Path(args.report_dir) if args.report_dir else ROOT / "artifacts/v6/commerce/t33-real-order-webhook-runs"
    run_dir = reports / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, text=True,
                            capture_output=True).stdout.strip()
    report = {"test_id": "T33-public-webhook-real-order", "run_id": run_id,
              "source_commit": commit, "project": args.project, "gateway_origin": origin,
              "started_at": datetime.now(timezone.utc).isoformat(), "result": "FAIL", "checks": []}
    try:
        verify_project_gateway(args.project, origin)
        verify_deferred_callback_mode(args.project)
        # Normal customer and checkout HTTP APIs create all business records.
        customer = smoke.client()
        email = f"public-webhook-{uuid4().hex}@example.test"
        password = secrets.token_urlsafe(24)
        smoke.api(customer, "/api/auth/register", 201, method="POST", origin=origin,
                  payload={"email": email, "password": password, "name": "Webhook route acceptance"})
        smoke.api(customer, "/api/auth/login", method="POST", origin=origin,
                  payload={"email": email, "password": password, "portal": "shop"})
        profile, _ = smoke.api(customer, "/api/user/me")
        address, _ = smoke.api(customer, "/api/user/me/addresses", 201, method="POST", origin=origin,
            payload={"label": "Webhook acceptance", "recipient_name": "Cliente Demo",
                     "recipient_phone": "+5511999990000", "street": "Rua Demo", "number": "1",
                     "city": "São Paulo", "state": "SP", "zip_code": "01001-000"})
        product, _ = smoke.api(customer, f"/api/user/catalog/products/{args.product_id}")
        offer = next((item for item in product["offers"] if item["sku"] == args.sku), None)
        if not offer or offer["available"] < 1:
            raise AssertionError("seeded SKU is missing or has no available unit")
        smoke.api(customer, f"/api/user/cart/items/{args.sku}", method="PUT", origin=origin, payload={"qty": 1})
        quote, _ = smoke.api(customer, "/api/user/checkout/quote", 201, method="POST", origin=origin,
                             payload={"address_id": address["address_id"]})
        placed, placed_headers = smoke.api(customer, "/api/user/orders", 202, method="POST", origin=origin,
            payload={"quote_id": quote["quote_id"], "payment_method": "SANDBOX_SUCCESS"},
            headers={"Idempotency-Key": quote["quote_id"]})
        order_id = placed["order_id"]
        if placed["total_minor"] != quote["total_minor"] or placed["currency"] != "BRL":
            raise AssertionError("placed order does not match the checkout quote")
        report["checks"].append({"name": "real_customer_order_placed", "result": "PASS",
                                 "order_id": order_id, "customer_id": profile["customer_id"],
                                 "place_correlation_id": placed_headers.get("X-Correlation-Id")})

        pending = wait_for_order(customer, order_id, "PENDING_PAYMENT")
        if pending.get("payment_status") != "PENDING":
            raise AssertionError("test-only deferred sandbox callback did not leave payment pending")
        payment = payment_read(args.project, order_id)
        required_fields = {"payment_id", "total_minor", "currency", "method", "status",
                           "provider_event_id", "provider_transaction_id"}
        if (not payment or payment.get("status") != "PENDING" or payment.get("method") != "SANDBOX_SUCCESS"
                or payment.get("total_minor") != quote["total_minor"] or payment.get("currency") != "BRL"
                or not required_fields <= set(payment)):
            raise AssertionError("service-created pending payment does not reconcile with placed order")
        report["checks"].append({"name": "service_created_pending_payment_read_only", "result": "PASS",
                                 "payment_id": payment["payment_id"], "direct_database_writes": 0})

        admin = smoke.client()
        smoke.api(admin, "/api/auth/login", method="POST", origin=origin,
                  payload={"email": "admin.ops@olist.demo", "password": smoke.SETTINGS["COMMERCE_ADMIN_PASSWORD"], "portal": "admin"})

        def assert_rejection_left_order_pending(name: str, correlation_id: str, http_status: int) -> None:
            still_pending = wait_for_order(customer, order_id, "PENDING_PAYMENT")
            if still_pending.get("payment_status") != "PENDING":
                raise AssertionError(f"{name} changed the order payment status")
            current_payment = payment_read(args.project, order_id)
            if any(current_payment.get(key) != payment.get(key) for key in required_fields):
                raise AssertionError(f"{name} changed the service-created payment")
            events, _ = smoke.api(admin, f"/api/admin/orders/{order_id}/events")
            event_types = {row["event_type"] for row in events}
            if {"PaymentSucceeded", "OrderConfirmed"} & event_types:
                raise AssertionError(f"{name} emitted a payment success or order confirmation event")
            report["checks"].append({
                "name": name,
                "result": "PASS",
                "http_status": http_status,
                "correlation_id": correlation_id,
                "order_status": still_pending["status"],
                "payment_status": still_pending["payment_status"],
                "payment_unchanged": True,
                "success_events_absent": True,
            })

        invalid_status, _, invalid_correlation = public_webhook(
            origin, secret_text.encode(), payment, order_id,
            signing_secret=secret_text.encode() + b"invalid-test-signature",
        )
        if invalid_status != 401:
            raise AssertionError("public webhook must reject an invalid HMAC")
        assert_rejection_left_order_pending("invalid_hmac_order_payment_unchanged", invalid_correlation, invalid_status)

        wrong_amount = payment["total_minor"] + 1
        amount_status, _, amount_correlation = public_webhook(
            origin, secret_text.encode(), payment, order_id, total_minor=wrong_amount,
        )
        if amount_status != 409:
            raise AssertionError("public webhook must reject a correctly signed amount conflict")
        assert_rejection_left_order_pending("wrong_amount_order_payment_unchanged", amount_correlation, amount_status)

        monitoring, _ = smoke.api(admin, "/api/admin/monitoring")
        expected_reasons = {"INVALID_WEBHOOK_SIGNATURE", "PAYMENT_AMOUNT_CONFLICT"}
        safe_fields = {"occurred_at", "correlation_id", "reason_code", "body_size_bytes"}
        recent_rejections = monitoring["recent_payment_webhook_rejections"]
        observed_reasons = {row["reason_code"] for row in recent_rejections}
        if monitoring["payment_webhook_monitoring_status"] != "AVAILABLE":
            raise AssertionError("Admin monitoring could not read payment webhook rejection telemetry")
        if monitoring["rejected_payment_webhooks_24h"] < 2 or not expected_reasons <= observed_reasons:
            raise AssertionError("Admin monitoring is missing one or more rejected callback reasons")
        if any(set(row) != safe_fields for row in recent_rejections):
            raise AssertionError("Admin monitoring rejection rows contain fields outside the safe projection")
        report["checks"].append({
            "name": "admin_webhook_rejection_monitoring_safe_projection",
            "result": "PASS",
            "rejected_attempts_24h": monitoring["rejected_payment_webhooks_24h"],
            "reason_codes": sorted(expected_reasons),
            "safe_fields": sorted(safe_fields),
        })

        status, receipt, callback_correlation = public_webhook(origin, secret_text.encode(), payment, order_id)
        if status != 200 or receipt.get("duplicate") is not False or receipt.get("status") != "SUCCEEDED":
            raise AssertionError("public webhook did not accept a new signed callback")
        report["checks"].append({"name": "fresh_signed_public_callback", "result": "PASS",
                                 "http_status": status, "callback_correlation_id": callback_correlation})

        confirmed = wait_for_order(customer, order_id, "CONFIRMED")
        if confirmed.get("payment_status") != "SUCCEEDED":
            raise AssertionError("order worker did not reconcile the accepted callback")
        settled_payment = payment_read(args.project, order_id)
        if not settled_payment or settled_payment.get("status") != "SUCCEEDED":
            raise AssertionError("payment record did not reconcile with the accepted callback")
        events, _ = smoke.api(admin, f"/api/admin/orders/{order_id}/events")
        by_type = {row["event_type"]: row for row in events}
        if not {"OrderPlaced", "PaymentSucceeded", "OrderConfirmed"} <= set(by_type):
            raise AssertionError("order, payment, and confirmation events are not all visible")
        if by_type["PaymentSucceeded"]["correlation_id"] != callback_correlation:
            raise AssertionError("PaymentSucceeded event correlation does not match public callback")
        if by_type["OrderPlaced"]["correlation_id"] != placed_headers.get("X-Correlation-Id"):
            raise AssertionError("OrderPlaced event correlation does not match customer placement")
        report["checks"].append({"name": "order_payment_event_reconciliation", "result": "PASS",
                                 "final_order_status": confirmed["status"],
                                 "payment_status": confirmed["payment_status"],
                                 "event_types": sorted({"OrderPlaced", "PaymentSucceeded", "OrderConfirmed"})})

        duplicate_status, duplicate_receipt, duplicate_correlation = public_webhook(
            origin, secret_text.encode(), payment, order_id,
        )
        if (duplicate_status != 200 or duplicate_receipt.get("duplicate") is not True
                or duplicate_receipt.get("status") != "SUCCEEDED"):
            raise AssertionError("identical provider-event replay must return the original successful receipt")
        duplicate_payment = payment_read(args.project, order_id)
        if any(duplicate_payment.get(key) != settled_payment.get(key) for key in required_fields):
            raise AssertionError("identical provider-event replay changed the persisted payment")
        duplicate_events, _ = smoke.api(admin, f"/api/admin/orders/{order_id}/events")
        duplicate_success_count = sum(row["event_type"] == "PaymentSucceeded" for row in duplicate_events)
        if duplicate_success_count != 1:
            raise AssertionError("identical webhook replay emitted more than one PaymentSucceeded event")
        report["checks"].append({
            "name": "identical_provider_event_replay_is_idempotent",
            "result": "PASS",
            "http_status": duplicate_status,
            "duplicate": True,
            "payment_succeeded_event_count": duplicate_success_count,
            "correlation_id": duplicate_correlation,
        })

        changed_status, _, changed_correlation = public_webhook(
            origin, secret_text.encode(), payment, order_id,
            total_minor=payment["total_minor"] + 1,
        )
        if changed_status != 409:
            raise AssertionError("reusing a provider event ID with a changed payload must return conflict")
        unchanged = payment_read(args.project, order_id)
        still_confirmed = wait_for_order(customer, order_id, "CONFIRMED")
        changed_events, _ = smoke.api(admin, f"/api/admin/orders/{order_id}/events")
        changed_success_count = sum(row["event_type"] == "PaymentSucceeded" for row in changed_events)
        if (any(unchanged.get(key) != settled_payment.get(key) for key in required_fields)
                or still_confirmed.get("payment_status") != "SUCCEEDED"
                or changed_success_count != 1):
            raise AssertionError("changed-payload event-ID reuse mutated payment/order state or duplicated success")
        report["checks"].append({
            "name": "provider_event_id_changed_payload_rejected_without_mutation",
            "result": "PASS",
            "http_status": changed_status,
            "order_status": still_confirmed["status"],
            "payment_status": still_confirmed["payment_status"],
            "payment_unchanged": True,
            "payment_succeeded_event_count": changed_success_count,
            "correlation_id": changed_correlation,
        })

        shipped, _ = smoke.api(
            admin, f"/api/admin/orders/{order_id}/ship", method="POST", origin=origin,
        )
        delivered, _ = smoke.api(
            admin, f"/api/admin/orders/{order_id}/deliver", method="POST", origin=origin,
        )
        if shipped.get("status") != "SHIPPED" or delivered.get("status") != "DELIVERED" or not delivered.get("delivered_at"):
            raise AssertionError("valid admin fulfillment transitions did not produce a timestamped delivery")
        review_path = f"/api/user/orders/{order_id}/reviews"
        review_payload = {"score": 5, "comment": "Webhook replay acceptance review"}
        created_review, _ = smoke.api(
            customer, review_path, method="POST", origin=origin, payload=review_payload,
        )
        replayed_review, _ = smoke.api(
            customer, review_path, method="POST", origin=origin, payload=review_payload,
        )
        if not created_review.get("review_id") or created_review != replayed_review:
            raise AssertionError("identical delivered-order review retry was not idempotent")
        conflict_review, _ = smoke.api(
            customer, review_path, 409, method="POST", origin=origin,
            payload={**review_payload, "score": 4},
        )
        if conflict_review.get("error", {}).get("code") != "REVIEW_EXISTS":
            raise AssertionError("changed review payload must be rejected for the already-reviewed order")
        review_events, _ = smoke.api(admin, f"/api/admin/orders/{order_id}/events")
        review_event_count = sum(row["event_type"] == "ReviewSubmitted" for row in review_events)
        if review_event_count != 1:
            raise AssertionError("review creation or replay emitted duplicate ReviewSubmitted events")
        report["checks"].append({
            "name": "delivered_review_is_singleton_and_identical_retry_is_idempotent",
            "result": "PASS",
            "final_order_status": delivered["status"],
            "delivered_at_present": True,
            "identical_retry_same_review_id": True,
            "changed_payload_conflict": True,
            "review_submitted_event_count": review_event_count,
        })
        report["result"] = "PASS"
        report["fixture"] = {"order_id": order_id, "payment_id": payment["payment_id"],
                             "product_id": args.product_id, "sku": args.sku,
                             "review_id": created_review["review_id"],
                             "callback_correlation_id": callback_correlation}
        print(f"PASS: public webhook reconciled with real order ({run_id})")
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: acceptance assertion failed"
        print(f"FAIL: public webhook real-order acceptance ({type(exc).__name__})", file=sys.stderr)
        raise
    finally:
        report["completed_at"] = datetime.now(timezone.utc).isoformat()
        (run_dir / "test_report_v1.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        report_path = run_dir / "test_report_v1.json"
        manifest = {
            "artifact_id": "v6-t33-webhook-runtime-replay-v1",
            "run_id": run_id,
            "result": report["result"],
            "runner": str(Path(__file__).relative_to(ROOT)),
            "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "report_sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(),
            "isolated_project": args.project,
            "shared_commerce_db_accessed": False,
        }
        (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
