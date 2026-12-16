"""Statically audit T42's Git commit and clean-working-tree evidence binding."""

from __future__ import annotations

from datetime import UTC, datetime
import ast
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "scripts/smoke_commerce_checkout.py"
README = ROOT / "README.md"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t42-commit-binding-v1"

CONTRACTS: tuple[tuple[str, Path, tuple[str, ...]], ...] = (
    (
        "Harness resolves the commit and checks porcelain status before any scenario request",
        HARNESS,
        (
            '["git", "rev-parse", "HEAD"]',
            '["git", "status", "--porcelain"]',
            'if not commit or status.stdout.strip():',
            'T42 requires a clean Git working tree',
            "commit = current_commit()\n        evidence.source_tree_clean_at_start = True\n        run_scenario(args, evidence)",
            'commit = "UNKNOWN"',
        ),
    ),
    (
        "Failure report preserves the clean-tree assertion and still writes in finally",
        HARNESS,
        (
            '"source_tree_clean_at_start": self.source_tree_clean_at_start',
            'self.source_tree_clean_at_start = False',
            'evidence.source_tree_clean_at_start = True',
            'finally:\n        evidence.write(commit)',
            'raise RuntimeError("T42 cannot verify the Git commit and working tree; smoke execution is blocked.")',
        ),
    ),
    (
        "README documents the no-request preflight failure behavior",
        README,
        (
            "working tree Git sạch",
            "dừng trước mọi request nếu không xác minh được commit",
        ),
    ),
    (
        "V6 specification records the commit-binding condition",
        SPEC,
        (
            "T42 harness kiểm tra Git working tree sạch trước request đầu tiên",
            "`source_tree_clean_at_start` được lưu cùng commit",
            "g0-t42-commit-binding-v1/report.md",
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

    try:
        ast.parse(HARNESS.read_text(encoding="utf-8"), filename=HARNESS.as_posix())
        syntax_error = None
    except SyntaxError as exc:
        syntax_error = f"{exc.msg} at line {exc.lineno}"
    syntax_check = {
        "file": HARNESS.relative_to(ROOT).as_posix(),
        "status": "PASS" if syntax_error is None else "FAIL",
        "error": syntax_error,
    }
    failures = [item for item in checks if item["status"] != "PASS"]
    if syntax_check["status"] != "PASS":
        failures.append(syntax_check)
    if OUTPUT.exists():
        print(f"Output already exists; refusing to overwrite: {OUTPUT}", file=sys.stderr)
        return 2
    OUTPUT.mkdir(parents=True)
    sources = sorted({path for _, path, _ in CONTRACTS} | {Path(__file__)})
    audit = {
        "audit_id": "v6-t42-commit-binding-source-audit-v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "scope": "Static source-contract and Python AST review of T42 commit resolution, clean-working-tree preflight ordering, and failure report. Does not execute the smoke harness or call Git status on behalf of a runtime run.",
        "checks_passed": len(checks) + 1 - len(failures),
        "checks_failed": len(failures),
        "checks": checks,
        "syntax_check": syntax_check,
        "limitations": [
            "The audit confirms source ordering only; it does not establish the state of a future operator checkout.",
            "The T42 harness remains state-changing and must run only against the documented isolated seeded stack.",
            "No Commerce runtime, database, browser, test suite, or build was run.",
        ],
    }
    audit_path = OUTPUT / "t42_commit_binding_audit.json"
    report_path = OUTPUT / "report.md"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = [
        "# T42 commit binding · source audit",
        "",
        f"**Status:** `{audit['status']}`",
        "",
        f"- Contracts passed: {audit['checks_passed']}/{len(checks) + 1}",
        f"- Contracts failed: {audit['checks_failed']}",
        "- T42 runtime acceptance: `NOT_VERIFIED`",
        "",
        "The smoke harness now resolves `HEAD` and checks `git status --porcelain` before `run_scenario`. A dirty tree or unverifiable Git state raises before the first API request; the `finally` block still records a `FAIL` report with commit `UNKNOWN` and `source_tree_clean_at_start=false`. A successful scenario can only begin after the source commit is recorded and the clean-tree flag is set.",
        "",
        "This source audit does not run the state-changing harness or verify a future checkout. No test, build, API, Commerce service, MongoDB, or browser was used.",
        "",
        "See [machine-readable checks](t42_commit_binding_audit.json).",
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
    print(f"{audit['status']}: {audit['checks_passed']} T42 commit contracts, {audit['checks_failed']} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
