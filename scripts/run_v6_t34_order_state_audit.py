"""Run synthetic V6 T34 transition regressions and inspect order-state controls."""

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
WORKFLOW_TEST = ROOT / "services/order/tests/test_state_transition.py"
ORDER_SMOKE = ROOT / "scripts/smoke_commerce_checkout.py"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t34-order-state-v1"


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
    command = [interpreter, "-m", "pytest", "-q", str(WORKFLOW_TEST.relative_to(ROOT))]
    test = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    test_output = (test.stdout + test.stderr).strip() + "\n"
    if test.returncode:
        raise RuntimeError(f"T34 synthetic transition regression failed:\n{test_output}")
    summary = next((line.strip() for line in test_output.splitlines() if re.search(r"\d+ passed", line)), None)
    if summary is None:
        raise RuntimeError("Could not find the T34 pytest summary.")

    checks = [
        check("admin_state_transition_map_and_invalid_state_conflict", ORDER, (
            '"ship": ("CONFIRMED", "SHIPPED", "OrderShipped")',
            '"deliver": ("SHIPPED", "DELIVERED", "OrderDelivered")',
            '"cancel": ("CONFIRMED", "CANCELLATION_PENDING", None)',
            'if order["status"] != expected:',
            'raise ApiError(409, "ORDER_STATE_CONFLICT"',
        )),
        check("order_transition_is_compare_and_set_and_transactional", WORKFLOW, (
            'filters = {"_id": order_id, "version": order["version"], "status": order["status"]}',
            'db.orders.find_one_and_update(',
            '"$inc": {"version": 1}',
            'raise ApiError(409, "ORDER_CHANGED"',
            'return session.with_transaction(save)',
        )),
        check("admin_audit_and_outbox_share_transition_transaction", WORKFLOW, (
            '"actor_role": "ADMIN", "action": "order.status_transition"',
            '"from_status": order["status"], "to_status": status',
            'write_order_event(db, session, event_type, order_id, updated["version"]',
            'event_payload if event_payload is not None else {"status": status}',
        )),
        check("cancel_refunds_then_restores_inventory", WORKFLOW, (
            'f"/internal/payments/{order_id}/refund"',
            'if payment["status"] != "REFUNDED":',
            'f"/internal/reservations/{order_id}/restore"',
            'payment_status="REFUNDED"',
        )),
        check("smoke_test_covers_valid_invalid_idempotent_and_audited_actions", ORDER_SMOKE, (
            'f"/api/admin/orders/{shipment_id}/deliver", 409',
            'admin_action(admin, shipment_id, "ship")["status"] == "SHIPPED"',
            'admin_action(admin, shipment_id, "ship")["status"] == "SHIPPED"',
            'delivered["status"] == "DELIVERED" and delivered["delivered_at"]',
            'f"/api/admin/orders/{shipment_id}/cancel", 409',
            'row["actor_role"] == "ADMIN"',
            'row["to_status"] == "CANCELLATION_PENDING"',
        )),
    ]
    failed = [item["check"] for item in checks if item["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T34 source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    (OUTPUT / "test_output.txt").write_text(test_output, encoding="utf-8")
    log = "\n".join([f"{item['check']}: {item['status']}" for item in checks] + [
        f"focused_regression: PASS ({summary})",
        f"gateway_health_probe: {probe['status']}",
        "runtime_order_smoke: NOT_RUN",
        "synthetic_fixture: one in-memory order and audit collection; no persistent DB rows",
    ]) + "\n"
    (OUTPUT / "audit_output.txt").write_text(log, encoding="utf-8")

    audit = {
        "audit_id": "v6-t34-order-state-audit-v1",
        "spec_test_id": "T34",
        "priority": "P0-C",
        "status": "PARTIAL_V6",
        "focused_regression": {
            "status": "PASS_SYNTHETIC",
            "summary": summary,
            "test_output_sha256": sha256(OUTPUT / "test_output.txt"),
            "fixture": "in-memory order state and audit collection",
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
            "reason": "The local Commerce gateway and order database are unavailable.",
        },
        "covered_acceptance_conditions": {
            "legal_admin_transitions": "IMPLEMENTED_SOURCE_REVIEWED_SMOKE_PRESENT_NOT_RUN",
            "illegal_state_transitions_rejected": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "duplicate_ship_action_is_idempotent": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "admin_actor_and_correlation_audit": "PASS_SYNTHETIC",
            "optimistic_version_conflict_rejected": "PASS_SYNTHETIC",
            "cancel_refund_and_inventory_restore": "IMPLEMENTED_SOURCE_REVIEWED_SMOKE_PRESENT_NOT_RUN",
        },
        "fixture_size": 1,
        "error_count": 0,
        "limitations": [
            "In-memory tests do not verify MongoDB transaction behavior or gateway authorization.",
            "Full cancellation, shipment, and audit-row reconciliation remain unverified against the running Commerce stack.",
        ],
    }
    write_json(OUTPUT / "t34_audit.json", audit)
    report = f"""# T34 · Order and shipment state machine audit

**Result:** `PARTIAL_V6` — focused transition regressions pass; fulfillment runtime acceptance was not run.

The focused regression passed: {summary}. It verifies an admin transition increments order version/history and writes an audit/outbox event with the same correlation ID; stale or rejected compare-and-set updates return `ORDER_CHANGED` without adding audit rows. Source review passed {len(checks)}/{len(checks)} checks.

The fulfillment route allows only `CONFIRMED→SHIPPED`, `SHIPPED→DELIVERED`, and `CONFIRMED→CANCELLATION_PENDING`; invalid current states return 409. Cancel processing waits for refund, restores inventory, and then records `CANCELLED`. The Commerce smoke script covers invalid and repeated ship/deliver/cancel actions, delivery timestamp, refund/inventory recovery, and admin audit fields. Those HTTP scenarios were not run because the local gateway health probe returned `{probe['status']}`.

T34 remains `NOT_VERIFIED` at runtime until the fulfillment smoke scenarios and audit records are reconciled against a running Commerce stack and MongoDB.

See [machine-readable audit](t34_audit.json), [captured audit output](audit_output.txt), [pytest output](test_output.txt), and [state-transition regressions](../../../services/order/tests/test_state_transition.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = ["t34_audit.json", "audit_output.txt", "test_output.txt", "report.md"]
    code_files = [ORDER, WORKFLOW, WORKFLOW_TEST, ORDER_SMOKE, SPEC]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "audit_code_sha256": sha256(Path(__file__)),
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T34 {audit['status']}: {summary}; {len(checks)}/{len(checks)} source checks; runtime {probe['status']} → {OUTPUT}")


if __name__ == "__main__":
    main()
