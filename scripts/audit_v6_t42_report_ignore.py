"""Statically audit Git ignore coverage for default T42 runtime reports."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
GITIGNORE = ROOT / ".gitignore"
HARNESS = ROOT / "scripts/smoke_commerce_checkout.py"
README = ROOT / "README.md"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t42-report-ignore-v1"

CONTRACTS: tuple[tuple[str, Path, tuple[str, ...]], ...] = (
    (
        "Default T42 runtime evidence directory is ignored by Git",
        GITIGNORE,
        ("artifacts/v6/commerce/t42-smoke-runs/",),
    ),
    (
        "Harness writes unique run-ID reports under the ignored default directory",
        HARNESS,
        (
            'default=smoke.ROOT / "artifacts/v6/commerce/t42-smoke-runs"',
            'report_path = self.report_dir / self.run_id / "test_report_v6.json"',
            "self.run_id = str(uuid4())",
        ),
    ),
    (
        "README identifies the default runtime report path",
        README,
        ("artifacts/v6/commerce/t42-smoke-runs/<run_id>/test_report_v6.json",),
    ),
    (
        "V6 specification links the output-ignore boundary",
        SPEC,
        (
            "Thư mục report mặc định `artifacts/v6/commerce/t42-smoke-runs/` được Git ignore",
            "g0-t42-report-ignore-v1/report.md",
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

    failures = [item for item in checks if item["status"] != "PASS"]
    if OUTPUT.exists():
        print(f"Output already exists; refusing to overwrite: {OUTPUT}", file=sys.stderr)
        return 2
    OUTPUT.mkdir(parents=True)
    sources = sorted({path for _, path, _ in CONTRACTS} | {Path(__file__)})
    audit = {
        "audit_id": "v6-t42-report-ignore-source-audit-v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "scope": "Static source review of the smoke report's default path and Git ignore rule. No Commerce smoke, service, test, build, or browser was run.",
        "checks_passed": len(checks) - len(failures),
        "checks_failed": len(failures),
        "checks": checks,
        "limitations": [
            "The ignore rule applies to the default report directory; an operator-supplied --report-dir may still modify the working tree.",
            "A future Git configuration or nested ignore file can alter effective ignore behavior; verify it in the run environment.",
            "This audit does not run or accept T42 runtime evidence.",
        ],
    }
    audit_path = OUTPUT / "t42_report_ignore_audit.json"
    report_path = OUTPUT / "report.md"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = [
        "# T42 runtime report ignore · source audit",
        "",
        f"**Status:** `{audit['status']}`",
        "",
        f"- Contracts passed: {audit['checks_passed']}/{len(checks)}",
        f"- Contracts failed: {audit['checks_failed']}",
        "",
        "The harness's default `artifacts/v6/commerce/t42-smoke-runs/<run_id>/test_report_v6.json` output directory is ignored by Git. This prevents a completed runtime report from making the next T42 run fail its clean-working-tree preflight. The ignore rule is limited to runtime output; source audit artifacts remain committed.",
        "",
        "This is a source-only review. No Commerce stack, smoke scenario, database, test, build, or browser was run.",
        "",
        "See [machine-readable checks](t42_report_ignore_audit.json).",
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
    print(f"{audit['status']}: {audit['checks_passed']} T42 output contracts, {audit['checks_failed']} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
