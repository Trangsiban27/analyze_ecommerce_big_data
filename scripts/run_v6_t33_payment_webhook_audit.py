"""Run synthetic V6 T33 webhook regressions and inspect Commerce payment guards."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
PAYMENT = ROOT / "services/payment/main.py"
PAYMENT_TEST = ROOT / "services/payment/tests/test_webhook.py"
ORDER_WORKFLOW = ROOT / "services/order/workflow.py"
ORDER_SMOKE = ROOT / "scripts/smoke_commerce_checkout.py"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t33-payment-webhook-v1"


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
    interpreter = str(python if python.is_file() else Path(__import__("sys").executable))
    command = [interpreter, "-m", "pytest", "-q", str(PAYMENT_TEST.relative_to(ROOT))]
    test = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    test_output = (test.stdout + test.stderr).strip() + "\n"
    if test.returncode:
        raise RuntimeError(f"T33 synthetic webhook regression failed:\n{test_output}")
    summary = next((line.strip() for line in test_output.splitlines() if re.search(r"\d+ passed", line)), None)
    if summary is None:
        raise RuntimeError("Could not find the T33 pytest summary.")

    checks = [
        check("timestamp_hmac_and_constant_time_signature_check", PAYMENT, (
            'WEBHOOK_TOLERANCE_SECONDS = 300',
            'signed = str(timestamp).encode() + b"." + raw',
            'abs(int(time.time()) - timestamp) > WEBHOOK_TOLERANCE_SECONDS',
            'hmac.compare_digest(expected, supplied)',
        )),
        check("provider_event_dedup_and_payload_conflict", PAYMENT, (
            'create_index("provider_event_id", unique=True, name="provider_event_unique")',
            'hashlib.sha256(canonical_webhook(event)).hexdigest()',
            'if prior["payload_hash"] != body_hash:',
            '"WEBHOOK_EVENT_CONFLICT"',
            'WebhookReceipt(duplicate=True, order_id=order, status=payment["status"])',
        )),
        check("payment_amount_currency_and_provider_transaction_match", PAYMENT, (
            'payment["total_minor"] != event.total_minor or payment["currency"] != event.currency',
            'expected_status = "SUCCEEDED" if payment["method"] == "SANDBOX_SUCCESS" else "FAILED"',
            'event.provider_transaction_id != payment["provider_transaction_id"]',
            '"PAYMENT_AMOUNT_CONFLICT"',
            '"PAYMENT_PROVIDER_CONFLICT"',
        )),
        check("failed_payment_releases_stock_and_successful_cancel_restores_it", ORDER_WORKFLOW, (
            'action = "consume" if succeeded else "release"',
            '"CONFIRMED" if succeeded else "PAYMENT_FAILED"',
            'f"/internal/reservations/{order_id}/restore"',
        )),
        check("commerce_smoke_covers_failure_and_stock_recovery", ORDER_SMOKE, (
            'place(first, failed_quote, "SANDBOX_FAILURE")',
            'await_state(first, failed["order_id"], "PAYMENT_FAILED")',
            'assert available() == 1',
            'cancelled["payment_status"] == "REFUNDED" and available() == 1',
        )),
    ]
    failed = [item["check"] for item in checks if item["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T33 source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    (OUTPUT / "test_output.txt").write_text(test_output, encoding="utf-8")
    log = "\n".join([f"{item['check']}: {item['status']}" for item in checks] + [
        f"focused_regression: PASS ({summary})",
        f"gateway_health_probe: {probe['status']}",
        "runtime_checkout_smoke: NOT_RUN",
        "synthetic_fixture: one in-memory payment per isolated case; no persistent DB rows",
    ]) + "\n"
    (OUTPUT / "audit_output.txt").write_text(log, encoding="utf-8")

    audit = {
        "audit_id": "v6-t33-payment-webhook-audit-v1",
        "spec_test_id": "T33",
        "priority": "P0-C",
        "status": "PARTIAL_V6",
        "focused_regression": {
            "status": "PASS_SYNTHETIC",
            "summary": summary,
            "test_output_sha256": sha256(OUTPUT / "test_output.txt"),
            "fixture": "in-memory payment and event collections",
            "persistent_fixture_size": 0,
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
            "reason": "The local Commerce gateway and payment database are unavailable.",
        },
        "covered_acceptance_conditions": {
            "valid_and_invalid_hmac": "PASS_SYNTHETIC",
            "timestamp_window": "PASS_SYNTHETIC",
            "duplicate_delivery_is_idempotent": "PASS_SYNTHETIC",
            "event_id_reuse_with_changed_payload_rejected": "PASS_SYNTHETIC",
            "amount_and_provider_transaction_mismatch_rejected": "PASS_SYNTHETIC",
            "payment_failure_releases_inventory": "IMPLEMENTED_SOURCE_REVIEWED_SMOKE_PRESENT_NOT_RUN",
            "provider_webhook_runtime_replay": "NOT_VERIFIED",
        },
        "fixture_size": 1,
        "error_count": 0,
        "limitations": [
            "Focused tests use in-memory persistence and do not verify MongoDB transaction/index behavior.",
            "Gateway-level callback, replay, amount-mismatch, and stock recovery scenarios remain unverified at runtime.",
        ],
    }
    write_json(OUTPUT / "t33_audit.json", audit)
    report = f"""# T33 · Sandbox payment and webhook audit

**Result:** `PARTIAL_V6` — focused synthetic webhook regressions pass; gateway/database acceptance remains unverified.

The focused regression passed: {summary}. Seven cases cover valid and invalid HMAC, an expired timestamp, successful and failed event application, duplicate delivery, reuse of an event ID with changed payload, amount mismatch, and provider transaction/status mismatch. In-memory fixtures leave no database rows. Source review passed {len(checks)}/{len(checks)} checks.

The implementation uses a 300-second timestamp window and HMAC-SHA256 over timestamp plus raw JSON, constant-time signature comparison, a unique provider-event index, canonical payload hashes for duplicate detection, and exact amount/currency/transaction/outcome matching. The order worker consumes reserved stock on payment success and releases it on failure; the existing commerce smoke script checks failure recovery. The local gateway health probe returned `{probe['status']}`, so the gateway-level smoke test was not run.

The synthetic logic regression is `PASS_SYNTHETIC`; T33 overall remains `PARTIAL_V6` until callback replay and stock/payment state are verified against the running Commerce stack and MongoDB.

See [machine-readable audit](t33_audit.json), [captured audit output](audit_output.txt), [pytest output](test_output.txt), and [webhook regression tests](../../../services/payment/tests/test_webhook.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = ["t33_audit.json", "audit_output.txt", "test_output.txt", "report.md"]
    code_files = [PAYMENT, PAYMENT_TEST, ORDER_WORKFLOW, ORDER_SMOKE, SPEC]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "audit_code_sha256": sha256(Path(__file__)),
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T33 {audit['status']}: {summary}; {len(checks)}/{len(checks)} source checks; runtime {probe['status']} → {OUTPUT}")


if __name__ == "__main__":
    main()
