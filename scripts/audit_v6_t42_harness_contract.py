"""Statically audit the T42 smoke harness evidence and fixture contract."""

from __future__ import annotations

from datetime import UTC, datetime
import ast
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "scripts/smoke_commerce_checkout.py"
SEED = ROOT / "services/catalog/seed.py"
README = ROOT / "README.md"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
GITIGNORE = ROOT / ".gitignore"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t42-smoke-evidence-v5"


CONTRACTS: tuple[tuple[str, Path, tuple[str, ...]], ...] = (
    (
        "T42 requires an explicit dedicated product/SKU and exactly one available unit",
        HARNESS,
        (
            "T42 requires --sku and --product-id",
            '"initial_available": fixture_offer["available"]',
            "assert available() == 1",
            '"selected_product_count": 1',
            '"selected_sku_count": 1',
        ),
    ),
    (
        "Seed output exposes both identifiers for the one-unit smoke fixture",
        SEED,
        (
            '"smoke_sku": listings[0]["_id"] if listings else None',
            '"smoke_product_id": listings[0]["product_id"] if listings else None',
            '"on_hand": 1 if start == 0 and i == 0 else',
        ),
    ),
    (
        "Harness captures request correlation IDs for order, ship, deliver, and review",
        HARNESS,
        (
            'headers.get("X-Correlation-Id")',
            'evidence.capture(action or "place_order", headers)',
            'trace_name="shipment_ship"',
            'trace_name="shipment_deliver"',
            'evidence.capture("shipment_review", review_headers)',
        ),
    ),
    (
        "Final order timelines require expected event types and fulfillment transitions",
        HARNESS,
        (
            'f"/api/admin/orders/{shipment_id}/events"',
            'f"/api/admin/orders/{shipment_id}/audit"',
            '"OrderCreated", "OrderPlaced", "OrderConfirmed", "OrderShipped"',
            '"OrderDelivered", "ReviewSubmitted"',
            '("CONFIRMED", "SHIPPED"), ("SHIPPED", "DELIVERED")',
        ),
    ),
    (
        "All final-order event and audit correlations must match traced requests",
        HARNESS,
        (
            'expected_correlations = set(evidence.correlation_ids.values())',
            'unmatched_events = [row for row in evidence.events if row["correlation_id"] not in expected_correlations]',
            'unmatched_audit = [row for row in evidence.audit if row["correlation_id"] not in expected_correlations]',
            'assert not unmatched_events',
            'assert not unmatched_audit',
        ),
    ),
    (
        "Structured evidence report contains the V6 identity, expected/actual, and reconciliation fields",
        HARNESS,
        (
            '"test_id": "T42"',
            '"run_id": self.run_id',
            '"commit": commit',
            '"environment": {',
            '"started_at": self.started_at.isoformat()',
            '"fixture_sha256": self.fixture_sha256',
            '"error_count": 0 if self.result == "PASS" else 1',
            '"expected": {',
            '"actual": {',
            '"receipt_id": self.order_id',
            '"payment_id": self.payment_id',
        ),
    ),
    (
        "Reports are unique and written atomically, including after scenario failure",
        HARNESS,
        (
            'self.run_id = str(uuid4())',
            'report_path = self.report_dir / self.run_id / "test_report_v6.json"',
            'temporary_path = report_path.with_suffix(".json.tmp")',
            'temporary_path.replace(report_path)',
            'finally:\n        evidence.write(commit)',
            'self.result = "FAIL"',
            'evidence.result = "PASS"',
            'raise\n    finally:',
    ),
    ),
    (
        "README invokes the harness with the seed identifiers and explains its isolated-stack effects",
        README,
        (
            '"<smoke_sku>" --product-id "<smoke_product_id>"',
            'artifacts/v6/commerce/t42-smoke-runs/<run_id>/test_report_v6.json',
            "chỉ chạy với stack demo cô lập",
        ),
    ),
    (
        "Harness binds the run to a verified clean source commit before the first request",
        HARNESS,
        (
            '["git", "rev-parse", "HEAD"]',
            '["git", "status", "--porcelain"]',
            "commit = current_commit()\n        evidence.source_tree_clean_at_start = True\n        run_scenario(args, evidence)",
            '"source_tree_clean_at_start": self.source_tree_clean_at_start',
        ),
    ),
    (
        "Default T42 report output is ignored so it does not fail the next clean-tree preflight",
        GITIGNORE,
        ("artifacts/v6/commerce/t42-smoke-runs/",),
    ),
    (
        "V6 evidence contract keeps unrun T42 acceptance NOT_VERIFIED",
        SPEC,
        (
            "T42 runtime vẫn `NOT_VERIFIED`",
            "Các test chưa chạy đều có trạng thái `NOT_VERIFIED`.",
            "event/correlation ID/receipt cùng 1 đơn",
        ),
    ),
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    checks = []
    for name, path, required in CONTRACTS:
        source = path.read_text(encoding="utf-8")
        missing = [fragment for fragment in required if fragment not in source]
        checks.append({
            "check": name,
            "file": path.relative_to(ROOT).as_posix(),
            "status": "PASS" if not missing else "FAIL",
            "required_fragment_count": len(required),
            "missing_fragments": missing,
        })

    syntax_checks = []
    for path in (HARNESS, SEED):
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=path.as_posix())
            error = None
        except SyntaxError as exc:
            error = f"{exc.msg} at line {exc.lineno}"
        syntax_checks.append({
            "file": path.relative_to(ROOT).as_posix(),
            "status": "PASS" if error is None else "FAIL",
            "error": error,
        })

    failures = ([item for item in checks if item["status"] != "PASS"]
                + [item for item in syntax_checks if item["status"] != "PASS"])
    if OUTPUT.exists():
        print(f"Output already exists; refusing to overwrite: {OUTPUT}", file=sys.stderr)
        return 2
    OUTPUT.mkdir(parents=True)
    sources = sorted({path for _, path, _ in CONTRACTS} | {Path(__file__), GITIGNORE})
    audit = {
        "audit_id": "v6-t42-smoke-evidence-source-contract-v5",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "scope": "Static source-contract and Python AST syntax audit of the T42 smoke harness, its seeded fixture identifiers, README run instructions, and V6 acceptance wording. Does not execute the harness or contact Commerce services, MongoDB, Docker, or a browser.",
        "checks_passed": len(checks) + len(syntax_checks) - len(failures),
        "checks_failed": len(failures),
        "checks": checks,
        "syntax_checks": syntax_checks,
        "limitations": [
            "Source inspection does not prove the fixture exists, the APIs return the expected data, or correlation/event reconciliation succeeds at runtime.",
            "T42 remains NOT_VERIFIED until the harness runs against a dedicated isolated seeded Commerce stack and the persisted report is reconciled.",
            "The smoke harness mutates Commerce state and consumes the one-unit fixture; this audit did not run it.",
        ],
    }
    audit_path = OUTPUT / "t42_harness_contract_audit.json"
    report_path = OUTPUT / "report.md"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = [
        "# T42 smoke evidence · source contract audit",
        "",
        f"**Status:** `{audit['status']}`",
        "",
        f"- Contracts passed: {audit['checks_passed']}/{len(checks) + len(syntax_checks)}",
        f"- Contracts failed: {audit['checks_failed']}",
        "- T42 runtime acceptance: `NOT_VERIFIED`",
        "",
        "The source audit checks the dedicated one-unit fixture contract, seed output identifiers, required request correlation capture, event/audit reconciliation for the final order, structured report fields, atomic report writing on success or failure, clean-commit preflight, ignored default report output, and README instructions. Python AST parsing is applied to the harness and catalog seed source; no module is imported or executed.",
        "",
        "The README command now passes `smoke_sku` and `smoke_product_id` emitted by the isolated Compose seed. The harness consumes that one unit and changes payment, order, inventory, fulfillment, and review state, so runtime acceptance still requires a dedicated isolated stack and a reconciled run report.",
        "",
        "The harness records the HEAD commit and refuses to send a request when Git status is dirty or unverifiable. Its default report directory is ignored by Git so a completed run does not block the next clean-tree preflight.",
        "",
        "This is source-level evidence only. No test harness, service, Docker stack, MongoDB, or browser was run; T42 remains `NOT_VERIFIED`.",
        "",
        "See [machine-readable checks](t42_harness_contract_audit.json).",
        "",
    ]
    report_path.write_text("\n".join(report), encoding="utf-8")
    manifest = {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "source_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in sources},
        "artifact_sha256": {
            audit_path.name: sha256(audit_path),
            report_path.name: sha256(report_path),
        },
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
    print(f"{audit['status']}: {audit['checks_passed']} T42 source contracts, {audit['checks_failed']} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
