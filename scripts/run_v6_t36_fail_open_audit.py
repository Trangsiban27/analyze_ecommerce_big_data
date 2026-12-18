"""Run synthetic V6 T36 fail-open regressions and inspect risk worker controls."""

from __future__ import annotations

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
ORDER = ROOT / "services/order/main.py"
WORKFLOW = ROOT / "services/order/workflow.py"
RISK = ROOT / "services/order/risk.py"
RISK_TEST = ROOT / "services/order/tests/test_risk_fail_open.py"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t36-fail-open-v4"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(name: str, path: Path, fragments: tuple[str, ...]) -> dict:
    source = path.read_text(encoding="utf-8")
    missing = [fragment for fragment in fragments if fragment not in source]
    return {
        "check": name,
        "status": "PASS" if not missing else "FAIL",
        "file": path.relative_to(ROOT).as_posix(),
        "required_fragments": len(fragments),
        "missing_fragments": missing,
    }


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
    command = [interpreter, "-m", "pytest", "-q", str(RISK_TEST.relative_to(ROOT))]
    test = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    test_output = (test.stdout + test.stderr).strip() + "\n"
    if test.returncode:
        raise RuntimeError(f"T36 synthetic fail-open regression failed:\n{test_output}")
    summary = next((line.strip() for line in test_output.splitlines() if re.search(r"\d+ passed", line)), None)
    if summary is None:
        raise RuntimeError("Could not find the T36 pytest summary.")
    suite_command = [interpreter, "-m", "pytest", "-q", "services/order/tests", "services/payment/tests"]
    suite = subprocess.run(suite_command, cwd=ROOT, text=True, capture_output=True)
    suite_output = (suite.stdout + suite.stderr).strip() + "\n"
    if suite.returncode:
        raise RuntimeError(f"Order/Payment regression suite failed:\n{suite_output}")
    suite_summary = next((line.strip() for line in suite_output.splitlines() if re.search(r"\d+ passed", line)), None)
    if suite_summary is None:
        raise RuntimeError("Could not find the Order/Payment regression summary.")

    place_order_source = ORDER.read_text(encoding="utf-8").split("def place_order(", 1)[1].split("\ndef list_orders(", 1)[0]
    if any(fragment in place_order_source for fragment in ("evaluate(", "service_request(", "risk.work_one")):
        raise RuntimeError("Checkout path now directly references risk inference; fail-open boundary changed.")

    checks = [
        check("checkout_persists_order_without_synchronous_scoring", ORDER, (
            "def place_order(",
            'db.orders.insert_one(doc, session=session)',
            'write_order_event(db, session, "OrderCreated"',
        )),
        check("risk_worker_is_separate_from_order_payment_worker", ORDER, (
            'worker = asyncio.create_task(run_worker(stop))',
            'risk_worker = asyncio.create_task(run_worker(stop, risk.work_one, "Risk"))',
        )),
        check("scorer_errors_map_to_unavailable_without_fake_scores", RISK, (
            'return ScoreResult(status="UNAVAILABLE", reason_code="INVALID_SNAPSHOT")',
            'return ScoreResult(status="UNAVAILABLE", reason_code=reason)',
            'return ScoreResult(status="UNAVAILABLE", reason_code="SCORER_UNAVAILABLE")',
            'except Exception as exc:',
        )),
        check("risk_retry_is_bounded_and_terminal_result_is_saved", RISK, (
            'MAX_ATTEMPTS = 3',
            'if result.reason_code in {"SCORER_UNAVAILABLE", "INFERENCE_FAILED"} and attempts < MAX_ATTEMPTS',
            'timedelta(seconds=2 ** attempts)',
            'assessed_at=now(), attempt_count=attempts, next_retry_at=next_attempt',
            '"risk_done_at": None if next_attempt else now()',
        )),
        check("each_risk_attempt_is_append_only_and_idempotent", RISK, (
            'db.risk_assessments.create_index(',
            'name="risk_attempt_unique"',
            'partialFilterExpression={"attempt_id": {"$exists": True}}',
            'attempt_id = f"{event[\'event_id\']}:{attempts}"',
            '"$setOnInsert": assessment',
            'db.risk_assessments.update_one(',
        )),
        check("monitoring_keeps_latest_assessment_per_order", RISK, (
            'def latest_attempt_per_order_pipeline(match: dict)',
            '*latest_attempt_per_order_pipeline({"source_system": COMMERCE_SOURCE})',
            '{"$match": {"status": "EXPERIMENTAL"}}',
        )),
        check("duplicate_placed_event_does_not_overwrite_assessment", RISK, (
            'existing["event_id"] != event["event_id"] or existing.get("next_retry_at") is None',
            '"risk_done_at": now()',
            'return True',
        )),
        check("focused_regression_covers_timeout_recovery_exhaustion_and_duplicate", RISK_TEST, (
            'test_checkout_commits_order_without_invoking_failing_scorer',
            'test_unavailable_assessment_retries_then_recovers',
            'test_repeated_inference_failure_stops_after_three_attempts',
            'test_duplicate_order_placed_event_does_not_replace_completed_assessment',
            'TimeoutError("inference timed out")',
            'RuntimeError("scorer crashed")',
        )),
    ]
    failed = [item["check"] for item in checks if item["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T36 source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    (OUTPUT / "test_output.txt").write_text(test_output, encoding="utf-8")
    (OUTPUT / "service_suite_output.txt").write_text(suite_output, encoding="utf-8")
    log = "\n".join([f"{item['check']}: {item['status']}" for item in checks] + [
        f"focused_regression: PASS ({summary})",
        f"order_payment_regression_suite: PASS ({suite_summary})",
        f"fixture_sha256: {sha256(RISK_TEST)}",
        f"gateway_health_probe: {probe['status']}",
        "runtime_commerce_e2e: NOT_RUN",
        "synthetic_fixture: one in-memory quote/order/outbox/assessment per case; no persistent DB rows",
    ]) + "\n"
    (OUTPUT / "audit_output.txt").write_text(log, encoding="utf-8")

    audit = {
        "audit_id": "v6-t36-fail-open-audit-v4",
        "spec_test_id": "T36",
        "priority": "P0-C",
        "run_id": "v6-t36-synthetic-fail-open-r1",
        "environment": {
            "interpreter": interpreter.removeprefix(str(ROOT) + "/"),
            "pytest": "isolated .venv regression",
            "persistence": "in-memory fakes; no external database or gateway",
        },
        "fixture_sha256": sha256(RISK_TEST),
        "status": "PARTIAL_V6",
        "focused_regression": {
            "status": "PASS_SYNTHETIC",
            "summary": summary,
            "test_output_sha256": sha256(OUTPUT / "test_output.txt"),
            "fixture_size": 1,
        },
        "order_payment_regression_suite": {
            "status": "PASS_SYNTHETIC",
            "summary": suite_summary,
            "test_output_sha256": sha256(OUTPUT / "service_suite_output.txt"),
        },
        "implementation_review": {
            "status": "PASS",
            "checks_passed": len(checks),
            "checks_failed": 0,
            "checks": checks,
        },
        "runtime_acceptance": "NOT_VERIFIED",
        "runtime_smoke": {
            "status": "NOT_RUN",
            "gateway_health_probe": probe,
            "reason": "The local Commerce gateway and MongoDB runtime are unavailable.",
        },
        "covered_acceptance_conditions": {
            "checkout_commits_when_inference_is_down": "PASS_SYNTHETIC",
            "timeout_crash_and_api_failure_become_unavailable": "PASS_SYNTHETIC",
            "unavailable_assessment_retries_then_recovers": "PASS_SYNTHETIC",
            "retry_exhaustion_saves_terminal_unavailable": "PASS_SYNTHETIC",
            "duplicate_order_placed_does_not_replace_assessment": "PASS_SYNTHETIC",
            "gateway_order_payment_flow_with_scorer_down": "NOT_VERIFIED",
        },
        "error_count": 0,
        "limitations": [
            "Worker tests use in-memory persistence; Mongo transactions, lease recovery, and gateway topology were not exercised.",
            "The active model remains TECHNICAL_FIXTURE/DEVELOPMENT_ONLY; this does not certify T37 parity, T38 isolation, or online quality.",
        ],
    }
    write_json(OUTPUT / "t36_audit.json", audit)
    report = f"""# T36 · AI fail-open and safe retry audit

**Result:** `PARTIAL_V6` — synthetic fail-open/retry regressions pass; Commerce runtime acceptance remains unverified.

The focused T36 regression passed: {summary}. The combined Order/Payment regression suite also passed: {suite_summary}. The T36 cases prove the checkout transaction persists an order and `OrderCreated` while a patched scorer would raise a timeout; scorer timeout, crash, and service errors become `UNAVAILABLE` without score/SHAP values; a transient failure can recover on retry; persistent failure terminates at three attempts with an `UNAVAILABLE` assessment; and duplicate `OrderPlaced` events do not replace a completed assessment. Source review passed {len(checks)}/{len(checks)} checks. The fixture hash is `{audit['fixture_sha256']}`.

The implementation keeps checkout/order/payment processing and the risk outbox consumer in separate workers. Transient inference failures retry after 2 and 4 seconds; attempt 3 is terminal. The local gateway health probe returned `{probe['status']}`, so the end-to-end Commerce test with the scorer unavailable was not run. Synthetic tests use in-memory fakes and create no persistent records.

T36 is `PASS_SYNTHETIC` for the tested failure/retry state machine, while overall T36 remains `PARTIAL_V6` / runtime `NOT_VERIFIED` until order, payment, risk assessment, and retry state are reconciled in a running Commerce stack. The current `TECHNICAL_FIXTURE` bundle also does not satisfy evaluated-model release acceptance.

See [machine-readable audit](t36_audit.json), [captured audit output](audit_output.txt), [T36 pytest output](test_output.txt), [combined Order/Payment test output](service_suite_output.txt), and [risk fail-open regressions](../../../services/order/tests/test_risk_fail_open.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = ["t36_audit.json", "audit_output.txt", "test_output.txt", "service_suite_output.txt", "report.md"]
    code_files = [ORDER, WORKFLOW, RISK, RISK_TEST, SPEC]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "audit_code_sha256": sha256(Path(__file__)),
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T36 {audit['status']}: {summary}; {len(checks)}/{len(checks)} source checks; runtime {probe['status']} → {OUTPUT}")


if __name__ == "__main__":
    main()
