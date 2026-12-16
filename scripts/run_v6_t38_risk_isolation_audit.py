"""Run synthetic V6 T38 Commerce Admin isolation and ranking regressions."""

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
RISK = ROOT / "services/order/risk.py"
RISK_TEST = ROOT / "services/order/tests/test_risk_admin.py"
ORDER = ROOT / "services/order/main.py"
ADMIN_UI = ROOT / "web/src/pages/CommerceAdminPages.tsx"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t38-risk-isolation-v1"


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


def run(command: list[str], *, require_pytest_summary: bool) -> tuple[str, str]:
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    output = "\n".join(line.rstrip() for line in (result.stdout + result.stderr).splitlines()).strip() + "\n"
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}\n{output}")
    summary = next((line.strip() for line in output.splitlines() if re.search(r"\d+ passed", line)), None)
    if require_pytest_summary and summary is None:
        raise RuntimeError(f"Could not read pytest summary.\n{output}")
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
    focused_output, focused_summary = run(
        [interpreter, "-m", "pytest", "-q", str(RISK_TEST.relative_to(ROOT))],
        require_pytest_summary=True,
    )
    suite_output, suite_summary = run(
        [interpreter, "-m", "pytest", "-q", "services/order/tests", "services/payment/tests"],
        require_pytest_summary=True,
    )

    checks = [
        source_check("all_risk_routes_require_admin", RISK, (
            'router = APIRouter(prefix="/api/admin", dependencies=[Depends(admin)]',
            '@router.get("/risk-assessments", response_model=RiskPage)',
            '@router.get("/orders/{order_id}/risk", response_model=RiskAssessment)',
        )),
        source_check("risk_queue_filters_count_and_rows_to_commerce", RISK, (
            'query = {"source_system": COMMERCE_SOURCE}',
            'query["status"] = status',
            'collection.count_documents(query)',
            'collection.find(query)',
        )),
        source_check("risk_queue_has_deterministic_order_and_page_offset", RISK, (
            '[("calibrated_score", -1), ("_id", 1)]',
            '.skip(offset).limit(limit)',
        )),
        source_check("risk_detail_uses_commerce_source_guard", RISK, (
            'find_one({"_id": key, "source_system": COMMERCE_SOURCE})',
        )),
        source_check("focused_http_regression_covers_source_ties_null_pages_and_roles", RISK_TEST, (
            "test_admin_risk_queue_filters_source_ties_nulls_and_pages",
            "test_admin_risk_status_filter_uses_commerce_denominator",
            "test_order_risk_detail_never_returns_foreign_source_assessment",
            "test_admin_risk_endpoints_reject_anonymous_and_customer_roles",
            "assert page_ids == [[C1, C2], [C3, C4], [C5], []]",
            "assert anonymous.status_code == 401",
            "assert customer_response.status_code == 403",
        )),
        source_check("customer_and_admin_order_routes_have_distinct_scope", ORDER, (
            'def orders(limit: Limit = 24',
            'list_orders("user_orders", {"customer_id": claims["sub"]}',
            'def admin_orders(limit: Limit = 24',
            'dependencies=[Depends(admin)]',
        )),
        source_check("commerce_risk_ui_keeps_status_filter_and_page_state", ADMIN_UI, (
            "export function CommerceRiskPage()",
            "const pagination = usePagination(status)",
            "commerceApi.adminRisk(page, limit, status)",
            "<PageControls pagination={pagination} total={result.data?.total_matching} />",
        )),
    ]
    failed = [item["check"] for item in checks if item["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T38 source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    (OUTPUT / "test_output.txt").write_text(focused_output, encoding="utf-8")
    (OUTPUT / "order_payment_suite_output.txt").write_text(suite_output, encoding="utf-8")
    audit_output = "\n".join([f"{item['check']}: {item['status']}" for item in checks] + [
        f"focused_http_regression: PASS ({focused_summary})",
        f"order_payment_regression_suite: PASS ({suite_summary})",
        "fixture_size: 7 risk rows (5 commerce, 2 research)",
        f"fixture_sha256: {sha256(RISK_TEST)}",
        f"gateway_health_probe: {probe['status']}",
        "runtime_browser_and_mongo_reconciliation: NOT_RUN",
        "persistence: in-memory fake collections; no Commerce/Mongo records written",
    ]) + "\n"
    (OUTPUT / "audit_output.txt").write_text(audit_output, encoding="utf-8")

    audit = {
        "audit_id": "v6-t38-risk-isolation-audit-v1",
        "spec_test_id": "T38",
        "priority": "P0-C",
        "run_id": "v6-t38-synthetic-admin-risk-r1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "environment": {
            "interpreter": interpreter.removeprefix(str(ROOT) + "/"),
            "pytest": "HTTP route regression over in-memory fakes",
            "persistence": "no external database writes",
        },
        "fixture": {"size": 7, "commerce_rows": 5, "research_rows": 2},
        "fixture_sha256": sha256(RISK_TEST),
        "status": "PARTIAL_V6",
        "focused_http_regression": {
            "status": "PASS_SYNTHETIC",
            "summary": focused_summary,
            "test_output_sha256": sha256(OUTPUT / "test_output.txt"),
        },
        "order_payment_regression_suite": {
            "status": "PASS_SYNTHETIC",
            "summary": suite_summary,
            "test_output_sha256": sha256(OUTPUT / "order_payment_suite_output.txt"),
        },
        "implementation_review": {
            "status": "PASS",
            "checks_passed": len(checks),
            "checks_failed": 0,
            "checks": checks,
        },
        "covered_acceptance_conditions": {
            "commerce_only_source_filter_and_denominator": "PASS_SYNTHETIC",
            "status_filter": "PASS_SYNTHETIC",
            "risk_descending_tie_by_order_id_null_last": "PASS_SYNTHETIC",
            "multi_page_no_duplicate_or_missing_rows": "PASS_SYNTHETIC",
            "foreign_source_detail_not_disclosed": "PASS_SYNTHETIC",
            "anonymous_and_customer_denied_admin_risk_routes": "PASS_SYNTHETIC",
            "admin_can_access_commerce_risk_queue_and_detail": "PASS_SYNTHETIC",
            "runtime_browser_mongo_and_gateway_acceptance": "NOT_VERIFIED",
            "customer_cross_owner_smoke": "NOT_VERIFIED",
        },
        "runtime_acceptance": "NOT_VERIFIED",
        "runtime_smoke": {
            "status": "NOT_RUN",
            "gateway_health_probe": probe,
            "reason": "Synthetic HTTP tests use in-memory fakes; the local Commerce gateway is unavailable.",
        },
        "error_count": 0,
        "limitations": [
            "Ordering and pagination regressions exercise route behavior using an in-memory Mongo-like cursor, not a MongoDB server.",
            "Browser pagination and full Compose role/session behavior remain unverified.",
            "Customer ownership smoke remains pending under T29; this audit verifies that USER sessions cannot access Admin risk routes.",
        ],
    }
    write_json(OUTPUT / "t38_audit.json", audit)
    report = f"""# T38 · Admin risk isolation audit

**Result:** `PARTIAL_V6` — synthetic Admin API regressions pass; Browser/full Commerce runtime acceptance remains unverified.

The focused HTTP regression passed: {focused_summary}. The combined Order/Payment suite passed: {suite_summary}. The fixture has five Commerce risk rows and two Research rows, including tied scores and missing scores. The tests verify Commerce-only row selection and denominator, status filtering, descending score with ascending order-ID ties, null scores after scored rows, stable pages 1–4 with no duplicates or gaps, and that a foreign-source assessment is not returned from a Commerce order detail. Anonymous requests receive 401 and USER-role requests receive 403 on both Admin risk routes; ADMIN can read the Commerce queue and detail. The order and assessment fakes are in-memory; no persistent rows were changed.

Source review passed {len(checks)}/{len(checks)} checks. The endpoint enforces `source_system=commerce_demo` on both the list count and rows, and on order risk detail. The list uses deterministic sorting by score descending then `_id` ascending and page/limit controls. The UI exposes the Commerce status filter and page controls.

The local gateway health probe returned `{probe['status']}`. Browser pagination, MongoDB query behavior and deployed auth/session behavior remain unverified. T38 therefore stays `PARTIAL_V6` / runtime `NOT_VERIFIED`.

See [machine-readable audit](t38_audit.json), [audit output](audit_output.txt), [focused HTTP test output](test_output.txt), [combined Order/Payment output](order_payment_suite_output.txt), and [T38 regressions](../../../services/order/tests/test_risk_admin.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = ["t38_audit.json", "audit_output.txt", "test_output.txt", "order_payment_suite_output.txt", "report.md"]
    code_files = [RISK, RISK_TEST, ORDER, ADMIN_UI, SPEC, Path(__file__)]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T38 {audit['status']}: {focused_summary}; {len(checks)}/{len(checks)} source checks; runtime {probe['status']} → {OUTPUT}")


if __name__ == "__main__":
    main()
