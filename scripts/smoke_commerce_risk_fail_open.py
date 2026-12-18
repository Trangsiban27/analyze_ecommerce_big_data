"""Verify Commerce checkout continues when the risk scorer has no configured bundle."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic, sleep
from urllib.parse import urlsplit
from uuid import uuid4

import smoke_commerce as smoke

ROOT = Path(__file__).resolve().parents[1]
PROJECT_RE = re.compile(r"olist-mvp-acceptance-risk-unconfigured-[0-9]{8}")


def compose(project: str, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", "compose", "--env-file", str(ROOT / ".env.commerce"),
         "-f", str(ROOT / "compose.commerce.yml"), "-p", project, *args],
        cwd=ROOT, env=env, text=True, capture_output=True, timeout=45,
    )


def verify_project_gateway(project: str, origin: str) -> None:
    parsed = urlsplit(origin)
    env = {**os.environ, "COMMERCE_PORT": str(parsed.port), "COMMERCE_ORIGIN": origin.rstrip("/")}
    result = compose(project, "port", "gateway", "80", env=env)
    if result.returncode:
        raise RuntimeError("could not verify isolated Compose gateway binding")
    binding = urlsplit("http://" + result.stdout.strip())
    if binding.hostname not in {"127.0.0.1", "localhost"} or binding.port != parsed.port:
        raise RuntimeError("origin does not match the dedicated Compose gateway binding")


def read_effective_settings(project: str, service: str, names: tuple[str, ...]) -> dict[str, str]:
    code = "import json, os; print(json.dumps({k: os.getenv(k, '') for k in " + repr(names) + "}))"
    result = compose(project, "exec", "-T", service, "python", "-c", code)
    if result.returncode:
        raise RuntimeError(f"could not verify effective {service} fail-open settings")
    try:
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError) as exc:
        raise RuntimeError(f"could not parse effective {service} fail-open settings") from exc


def wait_for_order(session, order_id: str, timeout: int = 75) -> dict:
    deadline = monotonic() + timeout
    last = None
    while monotonic() < deadline:
        last, _ = smoke.api(session, f"/api/user/orders/{order_id}")
        if last.get("status") == "CONFIRMED":
            return last
        if last.get("status") in {"CANCELLED", "REJECTED"}:
            break
        sleep(0.35)
    raise AssertionError(
        f"order did not complete after risk became unavailable; last={last and last.get('status')}"
    )


def wait_for_risk(admin, order_id: str, timeout: int = 75) -> dict:
    deadline = monotonic() + timeout
    last = None
    while monotonic() < deadline:
        last, _ = smoke.api(admin, f"/api/admin/orders/{order_id}/risk")
        if last["status"] in {"NOT_APPLICABLE", "EXPERIMENTAL", "UNAVAILABLE"}:
            return last
        sleep(0.4)
    raise AssertionError(f"risk assessment did not reach a terminal status; last={last and last.get('status')}")


def wait_for_exhausted_risk_retry(admin, order_id: str, timeout: int = 120) -> dict:
    deadline = monotonic() + timeout
    last = None
    while monotonic() < deadline:
        last, _ = smoke.api(admin, f"/api/admin/orders/{order_id}/risk")
        if (last["status"] == "UNAVAILABLE" and last.get("reason_code") == "SCORER_UNAVAILABLE"
                and last.get("attempt_count") == 3 and last.get("next_retry_at") is None):
            return last
        sleep(0.5)
    raise AssertionError(
        "risk retries did not exhaust as SCORER_UNAVAILABLE; "
        f"last_status={last and last.get('status')}, "
        f"last_reason={last and last.get('reason_code')}, "
        f"last_attempt={last and last.get('attempt_count')}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True,
                        help="Dedicated isolated project: olist-mvp-acceptance-risk-unconfigured-YYYYMMDD")
    parser.add_argument("--origin", required=True, help="Loopback gateway origin for this project")
    parser.add_argument("--scenario", choices=("unconfigured-bundle", "scorer-outage"),
                        default="unconfigured-bundle",
                        help="Leave the scorer unconfigured, or stop its API after verifying configuration")
    parser.add_argument("--report-dir", help="Optional report parent directory")
    args = parser.parse_args()
    if not PROJECT_RE.fullmatch(args.project):
        parser.error("--project must use olist-mvp-acceptance-risk-unconfigured-YYYYMMDD")
    parts = urlsplit(args.origin)
    if parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "localhost"} or not parts.port:
        parser.error("--origin must be an explicit loopback http origin")

    smoke.ORIGIN = args.origin.rstrip("/")
    origin = smoke.ORIGIN
    run_id = str(uuid4())
    reports = Path(args.report_dir) if args.report_dir else ROOT / "artifacts/v6/commerce/t36-risk-fail-open-runs"
    run_dir = reports / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    source_commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                                   text=True, capture_output=True).stdout.strip()
    report = {
        "test_id": ("T36-commerce-risk-bundle-not-configured-fail-open"
                    if args.scenario == "unconfigured-bundle" else "T36-commerce-risk-scorer-outage-fail-open"),
        "run_id": run_id,
        "source_commit": source_commit,
        "project": args.project,
        "gateway_origin": origin,
        "scenario": args.scenario,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "result": "FAIL",
        "evidence_status": "NO_RELEASE_EVIDENCE",
        "harness_direct_database_writes": 0,
        "checkout_and_order_records_created_via_customer_apis": True,
        "checks": [],
    }
    try:
        verify_project_gateway(args.project, origin)
        report["checks"].append({"name": "dedicated_loopback_gateway_binding", "result": "PASS"})

        order_settings = read_effective_settings(
            args.project, "order", ("COMMERCE_RISK_SIMULATED_INPUT",))
        analytics_settings = read_effective_settings(
            args.project, "analytics-api", ("COMMERCE_RISK_BUNDLE_DIR", "COMMERCE_RISK_BUNDLE_SHA256"))
        payment_settings = read_effective_settings(
            args.project, "payment", ("COMMERCE_PAYMENT_SANDBOX_AUTO_CALLBACK",))
        if order_settings["COMMERCE_RISK_SIMULATED_INPUT"].lower() != "false":
            raise AssertionError("isolated Order service must use the real-order risk input kind")
        if analytics_settings["COMMERCE_RISK_BUNDLE_DIR"] or analytics_settings["COMMERCE_RISK_BUNDLE_SHA256"]:
            raise AssertionError("isolated Analytics API unexpectedly has a risk bundle configured")
        if payment_settings["COMMERCE_PAYMENT_SANDBOX_AUTO_CALLBACK"].lower() != "true":
            raise AssertionError("sandbox auto callback must be enabled to verify completed checkout")
        report["checks"].append({
            "name": "scorer_not_configured_and_checkout_callback_enabled",
            "result": "PASS",
            "risk_input_kind": "COMMERCE_DEMO",
        })
        if args.scenario == "scorer-outage":
            stopped = compose(args.project, "stop", "analytics-api")
            if stopped.returncode:
                raise RuntimeError("could not stop analytics-api in the exact isolated Compose project")
            report["isolated_services_stopped"] = ["analytics-api"]
            report["checks"].append({
                "name": "analytics_api_stopped_in_dedicated_project",
                "result": "PASS",
                "isolated_services_stopped": ["analytics-api"],
            })

        customer = smoke.client()
        email = f"risk-unconfigured-{uuid4().hex}@example.test"
        password = uuid4().hex + "A9!"
        smoke.api(customer, "/api/auth/register", 201, method="POST", origin=origin,
                  payload={"email": email, "password": password, "name": "Risk fail-open acceptance"})
        smoke.api(customer, "/api/auth/login", method="POST", origin=origin,
                  payload={"email": email, "password": password, "portal": "shop"})
        profile, _ = smoke.api(customer, "/api/user/me")
        address, _ = smoke.api(customer, "/api/user/me/addresses", 201, method="POST", origin=origin,
            payload={"label": "Risk fail-open", "recipient_name": "Cliente Demo",
                     "recipient_phone": "+5511999990000", "street": "Rua Demo", "number": "1",
                     "city": "São Paulo", "state": "SP", "zip_code": "01001-000"})

        products, _ = smoke.api(customer, "/api/user/catalog/products?limit=20")
        selected = next((item for item in products["items"] if item.get("available", 0) > 0), None)
        if not selected:
            raise AssertionError("isolated seeded catalog has no available product")
        product, _ = smoke.api(customer, f"/api/user/catalog/products/{selected['product_id']}")
        offer = next((row for row in product["offers"] if row["sku"] == selected["sku"]), None)
        if not offer or offer.get("available", 0) < 1:
            raise AssertionError("selected seeded SKU is not available in product detail")
        smoke.api(customer, f"/api/user/cart/items/{selected['sku']}", method="PUT", origin=origin,
                  payload={"qty": 1})
        quote, _ = smoke.api(customer, "/api/user/checkout/quote", 201, method="POST", origin=origin,
                             payload={"address_id": address["address_id"]})
        order, placed_headers = smoke.api(customer, "/api/user/orders", 202, method="POST", origin=origin,
            payload={"quote_id": quote["quote_id"], "payment_method": "SANDBOX_SUCCESS"},
            headers={"Idempotency-Key": quote["quote_id"]})
        order_id = order["order_id"]
        if order["total_minor"] != quote["total_minor"] or order["currency"] != "BRL":
            raise AssertionError("placed order does not reconcile with the server quote")
        report["fixture"] = {
            "customer_id": profile["customer_id"],
            "order_id": order_id,
            "product_id": selected["product_id"],
            "sku": selected["sku"],
            "quote_total_minor": quote["total_minor"],
            "place_correlation_id": placed_headers.get("X-Correlation-Id"),
        }
        report["checks"].append({"name": "normal_customer_checkout_accepted", "result": "PASS"})

        admin = smoke.client()
        smoke.api(admin, "/api/auth/login", method="POST", origin=origin,
                  payload={"email": "admin.ops@olist.demo",
                           "password": smoke.SETTINGS["COMMERCE_ADMIN_PASSWORD"], "portal": "admin"})

        assessment = (wait_for_exhausted_risk_retry(admin, order_id)
                      if args.scenario == "scorer-outage" else wait_for_risk(admin, order_id))
        assessment_fields = (
            "model_id", "bundle_hash", "data_version", "evidence", "raw_score", "raw_margin",
            "calibrated_score", "threshold", "shap_space", "shap_base_value", "shap_contributions",
        )
        expected_reason = "SCORER_UNAVAILABLE" if args.scenario == "scorer-outage" else "BUNDLE_NOT_CONFIGURED"
        expected_attempt_count = 3 if args.scenario == "scorer-outage" else 1
        if (assessment["status"] != "UNAVAILABLE" or assessment.get("reason_code") != expected_reason
                or assessment.get("order_id") != order_id
                or assessment.get("source_system") != "commerce_demo"
                or assessment.get("input_kind") != "COMMERCE_DEMO"
                or assessment.get("feature_version") != "A_CORE_CHECKOUT_V1"
                or not assessment.get("event_id") or assessment.get("attempt_count") != expected_attempt_count
                or assessment.get("next_retry_at") is not None
                or any(assessment.get(name) is not None for name in assessment_fields)):
            raise AssertionError("risk assessment does not match the score-free terminal fail-open result")
        report["checks"].append({
            "name": "unavailable_assessment_has_no_score_and_no_retry",
            "result": "PASS",
            "status": assessment["status"],
            "reason_code": assessment["reason_code"],
            "input_kind": assessment["input_kind"],
            "attempt_count": assessment["attempt_count"],
            "next_retry_at": assessment["next_retry_at"],
            "score_and_shap_fields_empty": True,
        })

        monitoring, _ = smoke.api(admin, "/api/admin/monitoring")
        allowed_monitoring_status = {"UNAVAILABLE"} if args.scenario == "scorer-outage" else {"NOT_CONFIGURED"}
        if (monitoring["scoring_bundle_status"] not in allowed_monitoring_status
                or monitoring["scoring_bundle_model_id"] is not None
                or monitoring["scoring_bundle_hash"] is not None
                or monitoring["scoring_bundle_evidence"] is not None):
            raise AssertionError("Admin monitoring incorrectly reports a configured scorer or release bundle")
        report["checks"].append({
            "name": "admin_monitoring_reports_no_configured_bundle",
            "result": "PASS",
            "scoring_bundle_status": monitoring["scoring_bundle_status"],
        })

        confirmed = wait_for_order(customer, order_id)
        if confirmed.get("payment_status") != "SUCCEEDED":
            raise AssertionError("sandbox payment did not complete while risk was unavailable")
        events, _ = smoke.api(admin, f"/api/admin/orders/{order_id}/events")
        by_type = {row["event_type"]: row for row in events}
        required = {"OrderPlaced", "PaymentSucceeded", "OrderConfirmed"}
        if not required <= set(by_type):
            raise AssertionError("order did not finish the normal payment lifecycle while risk was unavailable")
        if by_type["OrderPlaced"]["correlation_id"] != placed_headers.get("X-Correlation-Id"):
            raise AssertionError("OrderPlaced correlation does not match customer placement")
        report["checks"].append({
            "name": "fail_open_order_and_payment_lifecycle",
            "result": "PASS",
            "final_order_status": confirmed["status"],
            "payment_status": confirmed["payment_status"],
            "event_types": sorted(required),
        })

        report["result"] = "PASS"
        print(f"PASS: checkout completed while risk bundle was not configured ({run_id})")
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: acceptance assertion failed"
        print(f"FAIL: Commerce risk fail-open acceptance ({type(exc).__name__})", file=sys.stderr)
        raise
    finally:
        report["completed_at"] = datetime.now(timezone.utc).isoformat()
        (run_dir / "test_report_v1.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
