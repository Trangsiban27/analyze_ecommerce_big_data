"""Run synthetic V6 T37 producer-to-serving parity regressions and record evidence."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "services/order/workflow.py"
RISK = ROOT / "services/order/risk.py"
SCORER = ROOT / "api/app/ml/commerce_risk.py"
SCORER_ROUTE = ROOT / "api/app/routers/commerce_risk.py"
SCORER_TEST = ROOT / "api/tests/test_commerce_risk.py"
RISK_TEST = ROOT / "services/order/tests/test_risk_fail_open.py"
ADMIN_UI = ROOT / "web/src/pages/CommerceAdminPages.tsx"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t37-feature-parity-v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_check(name: str, path: Path, fragments: tuple[str, ...]) -> dict:
    source = path.read_text(encoding="utf-8")
    missing = [fragment for fragment in fragments if fragment not in source]
    return {
        "check": name,
        "status": "PASS" if not missing else "FAIL",
        "file": path.relative_to(ROOT).as_posix(),
        "required_fragments": len(fragments),
        "missing_fragments": missing,
    }


def run(command: list[str], output_name: str) -> tuple[str, str]:
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    output = "\n".join(line.rstrip() for line in (result.stdout + result.stderr).splitlines()).strip() + "\n"
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}\n{output}")
    summary = next((line.strip() for line in output.splitlines() if re.search(r"\d+ passed", line)), None)
    if output_name.endswith("test_output.txt") and summary is None:
        raise RuntimeError(f"Could not read pytest summary from {output_name}.\n{output}")
    return output, summary or "PASS"


def gateway_probe() -> dict:
    settings = ROOT / ".env.commerce"
    origin = "http://127.0.0.1:8088"
    if settings.is_file():
        for line in settings.read_text(encoding="utf-8").splitlines():
            if line.startswith("COMMERCE_ORIGIN="):
                origin = line.split("=", 1)[1].strip()
                break
    parsed = urlsplit(origin)
    try:
        with urlopen(f"{parsed.scheme}://{parsed.netloc}/health", timeout=2) as response:
            status = "AVAILABLE" if response.status == 200 else f"HTTP_{response.status}"
    except HTTPError as exc:
        status = f"HTTP_{exc.code}"
    except (URLError, TimeoutError, OSError, ValueError):
        status = "NOT_AVAILABLE"
    return {"status": status, "scheme": parsed.scheme, "host": parsed.hostname, "port": parsed.port}


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a fresh output directory: {OUTPUT}")

    python = ROOT / ".venv/bin/python"
    interpreter = str(python if python.is_file() else Path(sys.executable))
    focused_cmd = [interpreter, "-m", "pytest", "-q", str(SCORER_TEST.relative_to(ROOT)),
                   str(RISK_TEST.relative_to(ROOT))]
    focused_output, focused_summary = run(focused_cmd, "test_output.txt")
    regression_cmd = [interpreter, "-m", "pytest", "-q", "services/order/tests", "services/payment/tests"]
    regression_output, regression_summary = run(regression_cmd, "order_payment_suite_output.txt")
    frontend_cmd = ["npm", "run", "build", "--prefix", "web"]
    frontend_output, frontend_summary = run(frontend_cmd, "frontend_build_output.txt")

    checks = [
        source_check("orderplaced_snapshot_helper_is_used_by_reserved_checkout", WORKFLOW, (
            "def order_placed_snapshot(order, placed, input_kind=None):",
            '"snapshot_version": "A_CORE_CHECKOUT_V1"',
            '"item_count": len(order["items"])',
            '"seller_count": len({item["seller_id"] for item in order["items"]})',
            "event_payload=order_placed_snapshot(order, placed)",
        )),
        source_check("snapshot_mapper_and_bundle_feature_order_are_explicit", SCORER, (
            "def snapshot_to_feature_record(snapshot: CheckoutSnapshot)",
            '"purchase_month": purchase.month',
            '"total_price": snapshot.items_total_minor / 100',
            '"freight_ratio": snapshot.shipping_minor / snapshot.items_total_minor if snapshot.items_total_minor else 0.0',
            '"est_days": (snapshot.estimated_delivery_at - snapshot.placed_at).total_seconds() / 86400',
            "bundle.estimator.feature_names != features",
        )),
        source_check("bundle_feature_version_flows_through_score_and_status", SCORER_ROUTE, (
            "feature_version: Literal[\"A_CORE_CHECKOUT_V1\"]",
            '"feature_version": release.feature_version',
        )),
        source_check("order_rejects_bundle_snapshot_version_mismatch", RISK, (
            'result.feature_version != event["payload"].get("snapshot_version")',
            'reason_code="MODEL_VERSION_MISMATCH"',
        )),
        source_check("ood_and_fitted_other_fallback_have_regressions", SCORER_TEST, (
            '"OOD_CURRENCY"', '"OOD_GEO"', '"OOD_FEATURE_RANGE"',
            '"customer_state": "BA", "customer_zip_prefix": "99999"',
            '"shap_base_value"',
        )),
        source_check("admin_exposes_assessment_and_bundle_feature_version", ADMIN_UI, (
            "assessment.feature_version", "data.scoring_bundle_feature_version",
        )),
    ]
    failed = [item["check"] for item in checks if item["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T37 source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    (OUTPUT / "test_output.txt").write_text(focused_output, encoding="utf-8")
    (OUTPUT / "order_payment_suite_output.txt").write_text(regression_output, encoding="utf-8")
    (OUTPUT / "frontend_build_output.txt").write_text(frontend_output, encoding="utf-8")
    audit_output = "\n".join([f"{item['check']}: {item['status']}" for item in checks] + [
        f"focused_regression: PASS ({focused_summary})",
        f"order_payment_regression_suite: PASS ({regression_summary})",
        f"frontend_build: PASS ({frontend_summary})",
        f"fixture_sha256: {sha256(SCORER_TEST)}",
        f"gateway_health_probe: {probe['status']}",
        "runtime_commerce_order_reconciliation: NOT_RUN",
        "fixture: synthetic XGBoost bundle; checkout producer helper; two item rows and two sellers",
        "persistence: temporary model files and in-memory worker tests; no Commerce/Mongo records written",
    ]) + "\n"
    (OUTPUT / "audit_output.txt").write_text(audit_output, encoding="utf-8")

    audit = {
        "audit_id": "v6-t37-feature-parity-audit-v1",
        "spec_test_id": "T37",
        "priority": "P0-C",
        "run_id": "v6-t37-synthetic-feature-parity-r1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "environment": {
            "interpreter": interpreter.removeprefix(str(ROOT) + "/"),
            "pytest": "isolated synthetic regression",
            "persistence": "temporary bundle and in-memory fakes; no external database writes",
        },
        "fixture_sha256": sha256(SCORER_TEST),
        "status": "PARTIAL_V6",
        "focused_regression": {
            "status": "PASS_SYNTHETIC",
            "summary": focused_summary,
            "test_output_sha256": sha256(OUTPUT / "test_output.txt"),
        },
        "order_payment_regression_suite": {
            "status": "PASS_SYNTHETIC",
            "summary": regression_summary,
            "test_output_sha256": sha256(OUTPUT / "order_payment_suite_output.txt"),
        },
        "frontend_build": {
            "status": "PASS",
            "command": "npm run build --prefix web",
            "output_sha256": sha256(OUTPUT / "frontend_build_output.txt"),
            "warning": "Vite reports the ECharts chunk exceeds 500 kB after minification.",
        },
        "implementation_review": {
            "status": "PASS",
            "checks_passed": len(checks),
            "checks_failed": 0,
            "checks": checks,
        },
        "covered_acceptance_conditions": {
            "OrderPlaced_producer_snapshot_to_checkout_schema": "PASS_SYNTHETIC",
            "multi_line_count_and_distinct_seller_count": "PASS_SYNTHETIC",
            "A_core_mapping_timezone_currency_and_eta": "PASS_SYNTHETIC",
            "bundle_model_feature_order_and_feature_version": "PASS_SYNTHETIC",
            "raw_calibrated_score_and_shap_additivity": "PASS_SYNTHETIC",
            "currency_geo_numeric_ood_and_other_fallback": "PASS_SYNTHETIC",
            "worker_rejects_feature_version_mismatch": "PASS_SYNTHETIC",
            "runtime_order_assessment_reconciliation": "NOT_VERIFIED",
            "evaluated_v6_release_bundle_parity": "NOT_VERIFIED",
        },
        "runtime_acceptance": "NOT_VERIFIED",
        "runtime_smoke": {
            "status": "NOT_RUN",
            "gateway_health_probe": probe,
            "reason": "Synthetic tests do not reconcile a persisted Commerce order and assessment; the configured release is not EVALUATED_V6.",
        },
        "error_count": 0,
        "limitations": [
            "The scorer fixture is synthetic and uses TECHNICAL_FIXTURE evidence; it does not establish model quality or an evaluated release.",
            "The parity test exercises the current transformer and feature order, not a live gateway, Mongo transaction, or persisted Commerce assessment.",
            "The current 10-order Commerce fixture is narrow and does not establish Olist-to-Commerce distribution compatibility.",
        ],
    }
    write_json(OUTPUT / "t37_audit.json", audit)
    report = f"""# T37 · Feature and serving parity audit

**Result:** `PARTIAL_V6` — synthetic producer-to-serving parity and feature-version fail-closed regressions pass; live Commerce reconciliation and evaluated-release parity remain unverified.

The focused regression passed: {focused_summary}. The Order/Payment regression suite passed: {regression_summary}. The web production build passed (`{frontend_summary}`); Vite emitted its advisory that the ECharts chunk exceeds 500 kB after minification. The synthetic parity fixture calls the same `OrderPlaced` snapshot helper used by the checkout worker, with two item rows, five units, and two sellers. It then sends the event payload and envelope timestamp through the private scoring API, checks Sao Paulo month/weekday, minor-unit conversion, line/seller counts, freight ratio, ETA, categorical fallback, the exact model/preprocessor feature order, raw and calibrated score against XGBoost, and SHAP additivity. OOD currency, geography, numeric bounds, missing fields, and post-purchase leakage are rejected without returning scores or SHAP. A mismatched response feature version becomes `UNAVAILABLE/MODEL_VERSION_MISMATCH`.

Source review passed {len(checks)}/{len(checks)} checks. `feature_version` now travels from the pinned bundle through score/status responses into the worker contract; Admin exposes it for the configured bundle and each assessment. The test bundle and order-worker fakes are synthetic; they do not write to Commerce or Mongo.

The local gateway health probe returned `{probe['status']}`. No live order-to-assessment reconciliation was run, and the configured G1 model is `DEVELOPMENT_ONLY`, not an `EVALUATED_V6` release. T37 therefore remains `PARTIAL_V6` / runtime `NOT_VERIFIED` despite the synthetic parity pass.

See [machine-readable audit](t37_audit.json), [audit output](audit_output.txt), [focused pytest output](test_output.txt), [Order/Payment regression output](order_payment_suite_output.txt), and [web build output](frontend_build_output.txt).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = ["t37_audit.json", "audit_output.txt", "test_output.txt", "order_payment_suite_output.txt",
                "frontend_build_output.txt", "report.md"]
    code_files = [WORKFLOW, RISK, SCORER, SCORER_ROUTE, SCORER_TEST, RISK_TEST, ADMIN_UI, SPEC, Path(__file__)]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T37 {audit['status']}: {focused_summary}; {len(checks)}/{len(checks)} source checks; runtime {probe['status']} → {OUTPUT}")


if __name__ == "__main__":
    main()
