"""Verify isolated order-to-risk scoring with the non-release technical fixture."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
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
PROJECT_RE = re.compile(r"olist-mvp-acceptance-risk-[0-9]{8}")
FIXTURE_HASH = "1787bc7400ba4cb2ece0377b1cf651693f0b97dc6cb25d1839d6e2d5a5796af7"
FIXTURE_MODEL = "v6_a_core_dev_4a498bda7d57_g2_parity_fixture"
FIXTURE_DATA_VERSION = "v6_g1_development_technical_fixture"
FIXTURE_FEATURE_VERSION = "A_CORE_CHECKOUT_V1"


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
        raise RuntimeError(f"could not verify effective {service} fixture settings")
    try:
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError) as exc:
        raise RuntimeError(f"could not parse effective {service} fixture settings") from exc


def wait_for_risk(admin, order_id: str, timeout: int = 75) -> dict:
    deadline = monotonic() + timeout
    last = None
    while monotonic() < deadline:
        last, _ = smoke.api(admin, f"/api/admin/orders/{order_id}/risk")
        if last["status"] in {"NOT_APPLICABLE", "EXPERIMENTAL", "UNAVAILABLE"}:
            return last
        sleep(0.4)
    raise AssertionError(f"risk assessment did not reach a terminal status; last={last and last.get('status')}")


def wait_for_confirmed_order(admin, order_id: str, timeout: int = 30) -> dict:
    deadline = monotonic() + timeout
    last = None
    while monotonic() < deadline:
        last, _ = smoke.api(admin, f"/api/admin/orders/{order_id}")
        if last["status"] == "CONFIRMED":
            return last
        if last["status"] in {"CANCELLED", "PAYMENT_FAILED"}:
            break
        sleep(0.4)
    raise AssertionError(f"order did not reach CONFIRMED before Staff assignment; last={last and last.get('status')}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="Dedicated risk project: olist-mvp-acceptance-risk-YYYYMMDD")
    parser.add_argument("--origin", required=True, help="Loopback gateway origin for this project")
    parser.add_argument("--report-dir", help="Optional report parent directory")
    args = parser.parse_args()
    if not PROJECT_RE.fullmatch(args.project):
        parser.error("--project must use olist-mvp-acceptance-risk-YYYYMMDD")
    parts = urlsplit(args.origin)
    if parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "localhost"} or not parts.port:
        parser.error("--origin must be an explicit loopback http origin")

    smoke.ORIGIN = args.origin.rstrip("/")
    origin = smoke.ORIGIN
    run_id = str(uuid4())
    reports = Path(args.report_dir) if args.report_dir else ROOT / "artifacts/v6/commerce/t43-risk-fixture-runs"
    run_dir = reports / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    source_commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                                   text=True, capture_output=True).stdout.strip()
    report = {
        "test_id": "T43-commerce-order-to-risk-technical-fixture",
        "run_id": run_id,
        "source_commit": source_commit,
        "project": args.project,
        "gateway_origin": origin,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "result": "FAIL",
        "evidence": "TECHNICAL_FIXTURE",
        "direct_database_writes": 0,
        "checks": [],
    }
    admin = None
    staff_id = None
    order_id = None
    staff_assignment_created = False
    try:
        verify_project_gateway(args.project, origin)
        report["checks"].append({"name": "dedicated_loopback_gateway_binding", "result": "PASS"})

        order_settings = read_effective_settings(args.project, "order", ("COMMERCE_RISK_SIMULATED_INPUT",))
        analytics_settings = read_effective_settings(
            args.project, "analytics-api", ("COMMERCE_RISK_BUNDLE_DIR", "COMMERCE_RISK_BUNDLE_SHA256"))
        if order_settings["COMMERCE_RISK_SIMULATED_INPUT"].lower() != "true":
            raise AssertionError("isolated order service is not tagging the risk request as simulated input")
        if (analytics_settings["COMMERCE_RISK_BUNDLE_DIR"] != "/app/technical_fixture_bundle"
                or analytics_settings["COMMERCE_RISK_BUNDLE_SHA256"] != FIXTURE_HASH):
            raise AssertionError("isolated analytics service is not configured for the pinned fixture bundle")
        report["checks"].append({
            "name": "simulated_input_and_pinned_read_only_fixture_configuration",
            "result": "PASS",
            "bundle_hash": FIXTURE_HASH,
            "evidence": "TECHNICAL_FIXTURE",
        })

        customer = smoke.client()
        email = f"risk-fixture-{uuid4().hex}@example.test"
        password = uuid4().hex + "A9!"
        smoke.api(customer, "/api/auth/register", 201, method="POST", origin=origin,
                  payload={"email": email, "password": password, "name": "Risk fixture acceptance"})
        smoke.api(customer, "/api/auth/login", method="POST", origin=origin,
                  payload={"email": email, "password": password, "portal": "shop"})
        profile, _ = smoke.api(customer, "/api/user/me")
        address, _ = smoke.api(customer, "/api/user/me/addresses", 201, method="POST", origin=origin,
            payload={"label": "Risk fixture", "recipient_name": "Cliente Demo",
                     "recipient_phone": "+5511999990000", "street": "Rua Demo", "number": "1",
                     "city": "São Paulo", "state": "SP", "zip_code": "01001-000"})

        selected_pair = None
        for page_number in range(1, 6):
            products, _ = smoke.api(
                customer, f"/api/user/catalog/products?page={page_number}&limit=100")
            available = [item for item in products["items"] if item.get("available", 0) > 0]
            selected_pair = next((
                (first, second)
                for index, first in enumerate(available)
                for second in available[index + 1:]
                if first["product_id"] != second["product_id"]
                and first["seller_id"] != second["seller_id"]
            ), None)
            if selected_pair:
                break
        if not selected_pair:
            raise AssertionError("isolated seeded catalog has no available two-seller product pair")

        selected, second_selected = selected_pair
        for listing in selected_pair:
            product, _ = smoke.api(customer, f"/api/user/catalog/products/{listing['product_id']}")
            offer = next((row for row in product["offers"] if row["sku"] == listing["sku"]), None)
            if not offer or offer.get("available", 0) < 1:
                raise AssertionError("selected seeded SKU is not available in product detail")
            smoke.api(customer, f"/api/user/cart/items/{listing['sku']}", method="PUT", origin=origin,
                      payload={"qty": 1})
        quote, _ = smoke.api(customer, "/api/user/checkout/quote", 201, method="POST", origin=origin,
                             payload={"address_id": address["address_id"]})
        order, placed_headers = smoke.api(customer, "/api/user/orders", 202, method="POST", origin=origin,
            payload={"quote_id": quote["quote_id"], "payment_method": "SANDBOX_SUCCESS"},
            headers={"Idempotency-Key": quote["quote_id"]})
        order_id = order["order_id"]
        if order["total_minor"] != quote["total_minor"] or order["currency"] != "BRL":
            raise AssertionError("placed order does not reconcile with the server quote")
        order_items = order.get("items", [])
        item_count = len(order_items)
        seller_count = len({item["seller_id"] for item in order_items})
        if item_count != 2 or seller_count != 2:
            raise AssertionError("live checkout did not preserve the two-item/two-seller fixture")
        report["fixture"] = {
            "customer_id": profile["customer_id"],
            "order_id": order_id,
            "product_id": selected["product_id"],
            "sku": selected["sku"],
            "product_ids": [selected["product_id"], second_selected["product_id"]],
            "skus": [selected["sku"], second_selected["sku"]],
            "item_count": item_count,
            "seller_count": seller_count,
            "quote_total_minor": quote["total_minor"],
            "place_correlation_id": placed_headers.get("X-Correlation-Id"),
        }
        report["checks"].append({
            "name": "normal_two_line_two_seller_customer_checkout",
            "result": "PASS",
            "item_count": item_count,
            "seller_count": seller_count,
        })

        admin = smoke.client()
        smoke.api(admin, "/api/auth/login", method="POST", origin=origin,
                  payload={"email": "admin.ops@olist.demo",
                           "password": smoke.SETTINGS["COMMERCE_ADMIN_PASSWORD"], "portal": "admin"})
        assessment = wait_for_risk(admin, order_id)
        if assessment["status"] != "EXPERIMENTAL":
            raise AssertionError(f"technical fixture scoring did not return EXPERIMENTAL ({assessment['status']})")
        if (assessment["order_id"] != order_id or assessment["source_system"] != "commerce_demo"
                or assessment["input_kind"] != "SIMULATED_INPUT"):
            raise AssertionError("assessment order/source/input lineage is incorrect")
        if (assessment["evidence"] != "TECHNICAL_FIXTURE" or assessment["model_id"] != FIXTURE_MODEL
                or assessment["bundle_hash"] != FIXTURE_HASH or assessment["data_version"] != FIXTURE_DATA_VERSION
                or assessment["feature_version"] != FIXTURE_FEATURE_VERSION):
            raise AssertionError("assessment does not carry the pinned technical fixture lineage")
        for name in ("raw_score", "calibrated_score", "threshold"):
            if not isinstance(assessment.get(name), (float, int)) or not 0 <= assessment[name] <= 1:
                raise AssertionError(f"assessment {name} is outside [0, 1]")
        contributions = assessment.get("shap_contributions") or []
        if assessment.get("shap_space") != "log_odds" or not contributions:
            raise AssertionError("assessment is missing SHAP explanation data")
        contribution_values = {row.get("feature"): row.get("display_value") for row in contributions}
        if (float(contribution_values.get("item_count", -1)) != item_count
                or float(contribution_values.get("seller_count", -1)) != seller_count):
            raise AssertionError("live scorer SHAP values do not reflect the two-line/two-seller A_core snapshot")
        contribution_sum = sum(float(row["shap_value"]) for row in contributions)
        reconstructed_margin = float(assessment["shap_base_value"]) + contribution_sum
        if abs(reconstructed_margin - float(assessment["raw_margin"])) > 1e-5:
            raise AssertionError("SHAP contributions do not reconcile with the raw margin")
        report["checks"].append({
            "name": "orderplaced_worker_scored_and_admin_readback_reconciled",
            "result": "PASS",
            "status": assessment["status"],
            "input_kind": assessment["input_kind"],
            "evidence": assessment["evidence"],
            "model_id": assessment["model_id"],
            "bundle_hash": assessment["bundle_hash"],
            "raw_score": assessment["raw_score"],
            "calibrated_score": assessment["calibrated_score"],
            "threshold": assessment["threshold"],
            "snapshot_item_count": item_count,
            "snapshot_seller_count": seller_count,
            "shap_contribution_count": len(contributions),
            "shap_margin_reconciled": True,
            "shap_displays_a_core_counts": True,
        })

        risk_page, _ = smoke.api(
            admin, "/api/admin/risk-assessments?status=EXPERIMENTAL&page=1&limit=10")
        listed_assessments = [row for row in risk_page["items"] if row["order_id"] == order_id]
        if risk_page["total_matching"] != 1 or len(listed_assessments) != 1:
            raise AssertionError("fresh isolated risk queue must contain exactly this order once")
        listed = listed_assessments[0]
        if (listed["source_system"] != "commerce_demo"
                or listed["input_kind"] != "SIMULATED_INPUT"
                or listed["evidence"] != "TECHNICAL_FIXTURE"
                or listed["bundle_hash"] != FIXTURE_HASH
                or listed["model_id"] != FIXTURE_MODEL):
            raise AssertionError("risk assessment list does not preserve this order's fixture lineage")
        report["checks"].append({
            "name": "admin_risk_assessment_list_lineage",
            "result": "PASS",
            "total_matching": risk_page["total_matching"],
            "page_item_count": len(risk_page["items"]),
            "order_found": True,
            "source_system": listed["source_system"],
            "input_kind": listed["input_kind"],
            "evidence": listed["evidence"],
            "model_id": listed["model_id"],
            "bundle_hash": listed["bundle_hash"],
        })

        detail, _ = smoke.api(admin, f"/api/admin/orders/{order_id}/risk")
        if (detail.get("order_id") != order_id
                or detail.get("status") != "EXPERIMENTAL"
                or detail.get("source_system") != "commerce_demo"
                or detail.get("input_kind") != "SIMULATED_INPUT"
                or detail.get("evidence") != "TECHNICAL_FIXTURE"
                or detail.get("model_id") != FIXTURE_MODEL
                or detail.get("bundle_hash") != FIXTURE_HASH
                or detail.get("feature_version") != FIXTURE_FEATURE_VERSION
                or detail.get("raw_score") != assessment.get("raw_score")
                or detail.get("calibrated_score") != assessment.get("calibrated_score")
                or detail.get("threshold") != assessment.get("threshold")
                or detail.get("shap_contributions") != assessment.get("shap_contributions")):
            raise AssertionError("Admin risk detail does not match the scored order and fixture lineage")
        report["checks"].append({
            "name": "admin_risk_detail_matches_assessment",
            "result": "PASS",
            "status": detail["status"],
            "input_kind": detail["input_kind"],
            "evidence": detail["evidence"],
            "model_id": detail["model_id"],
            "bundle_hash": detail["bundle_hash"],
            "shap_contribution_count": len(detail["shap_contributions"]),
        })

        staff_guest = smoke.client()
        staff_email = f"risk-staff-{uuid4().hex}@example.test"
        staff_password = uuid4().hex + "A9!"
        staff_profile, _ = smoke.api(
            staff_guest, "/api/auth/register", 201, method="POST", origin=origin,
            payload={"email": staff_email, "password": staff_password, "name": "Risk staff acceptance"},
        )
        staff_id = staff_profile["customer_id"]
        role_result, _ = smoke.api(admin, f"/api/admin/accounts/{staff_id}/roles", method="POST", payload={
            "role": "STAFF", "action": "grant", "reason": "T43 isolated risk access verification",
        })
        if role_result.get("account_id") != staff_id or "STAFF" not in role_result.get("roles", []):
            raise AssertionError("Admin could not grant the isolated risk acceptance account STAFF")

        staff = smoke.client()
        staff_login, _ = smoke.api(staff, "/api/auth/login", method="POST", origin=origin, payload={
            "email": staff_email, "password": staff_password, "portal": "shop",
        })
        if "STAFF" not in staff_login.get("user", {}).get("roles", []):
            raise AssertionError("isolated risk acceptance account did not receive an active STAFF session")

        wait_for_confirmed_order(admin, order_id)
        assignment, _ = smoke.api(
            admin, f"/api/admin/orders/{order_id}/assignment", method="POST", payload={
                "action": "assign", "staff_id": staff_id,
                "expires_at": (datetime.now(timezone.utc).replace(microsecond=0)
                               + timedelta(hours=2)).isoformat(),
                "reason": "T43 isolated risk access assignment",
            },
        )
        staff_assignment_created = bool(assignment.get("changed"))
        if (not staff_assignment_created
                or assignment.get("assignment", {}).get("staff_id") != staff_id):
            raise AssertionError("isolated order was not assigned to the test Staff account")

        staff_page, _ = smoke.api(staff, "/api/staff/orders?limit=10")
        if [row.get("order_id") for row in staff_page.get("items", [])] != [order_id]:
            raise AssertionError("Staff order list does not contain only the assigned risk order")
        staff_summary, _ = smoke.api(staff, f"/api/staff/orders/{order_id}/risk-summary")
        safe_staff_fields = {"order_id", "risk_status", "reason_code", "assessed_at"}
        privileged_risk_fields = {
            "raw_score", "calibrated_score", "threshold", "raw_margin", "shap_base_value",
            "shap_contributions", "shap_values", "explanation", "risk_score",
        }
        if (staff_summary.get("order_id") != order_id
                or staff_summary.get("risk_status") != "EXPERIMENTAL"
                or not set(staff_summary).issubset(safe_staff_fields)
                or privileged_risk_fields.intersection(staff_summary)):
            raise AssertionError("Staff risk summary is missing its status or exposes privileged score/SHAP fields")
        smoke.api(staff, "/api/admin/risk-assessments?status=EXPERIMENTAL&page=1&limit=10", 403)
        smoke.api(staff, f"/api/admin/orders/{order_id}/risk", 403)
        report["checks"].append({
            "name": "assigned_staff_scope_and_risk_detail_redaction",
            "result": "PASS",
            "assigned_order_count": len(staff_page["items"]),
            "staff_risk_status": staff_summary["risk_status"],
            "staff_projection_safe": True,
            "admin_risk_list_denied": True,
            "admin_risk_detail_denied": True,
        })

        monitoring, _ = smoke.api(admin, "/api/admin/monitoring")
        if (monitoring["scoring_bundle_status"] != "CONFIGURED"
                or monitoring["scoring_bundle_hash"] != FIXTURE_HASH
                or monitoring["scoring_bundle_evidence"] != "TECHNICAL_FIXTURE"
                or monitoring["scoring_bundle_model_id"] != FIXTURE_MODEL
                or monitoring["scoring_bundle_feature_version"] != FIXTURE_FEATURE_VERSION):
            raise AssertionError("Admin monitoring does not report the same configured technical fixture")

        placed_input_counts = monitoring["placed_input_kind_counts"]
        risk_status_counts = monitoring["risk_status_counts"]
        risk_input_counts = monitoring["risk_input_kind_counts"]
        risk_evidence_counts = monitoring["risk_evidence_counts"]
        if (monitoring["placed_orders"] < 1
                or placed_input_counts.get("SIMULATED_INPUT", 0) < 1
                or risk_status_counts.get("EXPERIMENTAL", 0) < 1
                or risk_input_counts.get("SIMULATED_INPUT", 0) < 1
                or risk_evidence_counts.get("TECHNICAL_FIXTURE", 0) < 1):
            raise AssertionError("Admin monitoring counts do not include the fixture-scored simulated order")
        if any(monitoring[key] != 0 for key in (
                "pending_risk_events", "retrying_risk_events", "stuck_risk_events")):
            raise AssertionError("Admin monitoring reports unfinished risk work after assessment")
        if (monitoring["matured_commerce_orders"] != 0
                or monitoring["review_labels_eligible_in_horizon"] != 0):
            raise AssertionError("simulated fixture order changed Commerce online-quality denominators")
        if monitoring["online_quality_status"] != "NOT_EVALUABLE_YET":
            raise AssertionError("technical fixture acceptance must not claim online quality evaluation")
        if monitoring["payment_webhook_monitoring_status"] != "AVAILABLE":
            raise AssertionError("payment webhook monitoring is not available")

        report["checks"].append({
            "name": "admin_monitoring_fixture_lineage_and_scope_counts",
            "result": "PASS",
            "bundle_status": monitoring["scoring_bundle_status"],
            "bundle_model_id": monitoring["scoring_bundle_model_id"],
            "bundle_hash": monitoring["scoring_bundle_hash"],
            "bundle_evidence": monitoring["scoring_bundle_evidence"],
            "placed_orders": monitoring["placed_orders"],
            "placed_simulated_input_count": placed_input_counts.get("SIMULATED_INPUT", 0),
            "risk_experimental_count": risk_status_counts.get("EXPERIMENTAL", 0),
            "risk_simulated_input_count": risk_input_counts.get("SIMULATED_INPUT", 0),
            "risk_technical_fixture_count": risk_evidence_counts.get("TECHNICAL_FIXTURE", 0),
            "pending_risk_events": monitoring["pending_risk_events"],
            "retrying_risk_events": monitoring["retrying_risk_events"],
            "stuck_risk_events": monitoring["stuck_risk_events"],
            "matured_commerce_orders": monitoring["matured_commerce_orders"],
            "review_labels_eligible_in_horizon": monitoring["review_labels_eligible_in_horizon"],
            "online_quality_status": monitoring["online_quality_status"],
            "payment_webhook_monitoring_status": monitoring["payment_webhook_monitoring_status"],
            "rejected_payment_webhooks_24h": monitoring["rejected_payment_webhooks_24h"],
        })

        report["result"] = "PASS"
        print(f"PASS: isolated Commerce order received technical fixture risk assessment ({run_id})")
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: acceptance assertion failed"
        print(f"FAIL: Commerce risk fixture acceptance ({type(exc).__name__})", file=sys.stderr)
        raise
    finally:
        cleanup = {"assignment_revoked": None, "staff_role_revoked": None}
        cleanup_failed = False
        if admin is not None and order_id is not None and staff_assignment_created:
            try:
                revoked, _ = smoke.api(
                    admin, f"/api/admin/orders/{order_id}/assignment", method="POST", payload={
                        "action": "revoke", "reason": "T43 isolated risk assignment cleanup",
                    },
                )
                cleanup["assignment_revoked"] = bool(revoked.get("assignment", {}).get("revoked_at"))
                if not cleanup["assignment_revoked"]:
                    cleanup_failed = True
            except Exception:
                cleanup["assignment_revoked"] = False
                cleanup_failed = True
        if admin is not None and staff_id is not None:
            try:
                revoked_role, _ = smoke.api(
                    admin, f"/api/admin/accounts/{staff_id}/roles", method="POST", payload={
                        "role": "STAFF", "action": "revoke", "reason": "T43 isolated risk role cleanup",
                    },
                )
                cleanup["staff_role_revoked"] = "STAFF" not in revoked_role.get("roles", [])
                if not cleanup["staff_role_revoked"]:
                    cleanup_failed = True
            except Exception:
                cleanup["staff_role_revoked"] = False
                cleanup_failed = True
        report["cleanup"] = cleanup
        if cleanup_failed:
            report["result"] = "FAIL"
            if "error" not in report:
                report["error"] = "RuntimeError: cleanup assertion failed"
            print("FAIL: Commerce risk fixture cleanup assertion", file=sys.stderr)
        report["completed_at"] = datetime.now(timezone.utc).isoformat()
        (run_dir / "test_report_v1.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
