"""Statically audit cache invalidation inputs for the quality profile CSV."""

from __future__ import annotations

from datetime import UTC, datetime
import ast
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
ROUTER = ROOT / "api/app/routers/quality.py"
SERVICE = ROOT / "api/app/services/quality_service.py"
README = ROOT / "README.md"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-quality-profile-cache-freshness-v1"

CONTRACTS: tuple[tuple[str, Path, tuple[str, ...]], ...] = (
    (
        "Cache identity changes when the configured profiling file is replaced or updated",
        ROUTER,
        (
            "report_stat = settings.profile_report_path.stat()",
            '"mtime_ns": report_stat.st_mtime_ns',
            '"ctime_ns": report_stat.st_ctime_ns',
            '"size_bytes": report_stat.st_size',
            '"inode": report_stat.st_ino',
            'except OSError:\n        report_revision = None',
            '{"path": str(settings.profile_report_path), "report_revision": report_revision}',
            'ttl_seconds=86_400',
        ),
    ),
    (
        "Cache refresh does not promote the legacy profile to source-verified evidence",
        SERVICE,
        (
            '"provenance_status": "LEGACY_UNVERIFIED"',
            "def read_profile_report(report_path: Path)",
        ),
    ),
    (
        "README describes same-path profile refresh behavior",
        README,
        (
            "Cache profiling thay đổi theo metadata file",
            "bản ghi mới ghi đè cùng đường dẫn được nạp ngay",
        ),
    ),
    (
        "V6 specification records the cache revision fields and provenance limit",
        SPEC,
        (
            "Cache key gắn mtime/ctime/kích thước/inode của file",
            "không bị che bởi cache TTL 24 giờ",
            "không nâng provenance",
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
        ast.parse(ROUTER.read_text(encoding="utf-8"), filename=ROUTER.as_posix())
        syntax_error = None
    except SyntaxError as exc:
        syntax_error = f"{exc.msg} at line {exc.lineno}"
    syntax_check = {
        "file": ROUTER.relative_to(ROOT).as_posix(),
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
        "audit_id": "v6-quality-profile-cache-freshness-source-audit-v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "scope": "Static source-contract and Python AST review of the quality profile cache key. No profile generator, API, test, build, database, or browser was run.",
        "checks_passed": len(checks) + 1 - len(failures),
        "checks_failed": len(failures),
        "checks": checks,
        "syntax_check": syntax_check,
        "limitations": [
            "File stat metadata invalidates cached values for ordinary writes and replacements; it is not a cryptographic content digest.",
            "The profile CSV remains LEGACY_UNVERIFIED because it carries no approved Olist source manifest.",
            "The changed cache key was not observed against a running Redis or API process.",
        ],
    }
    audit_path = OUTPUT / "quality_profile_cache_audit.json"
    report_path = OUTPUT / "report.md"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = [
        "# Quality profile cache freshness · source audit",
        "",
        f"**Status:** `{audit['status']}`",
        "",
        f"- Contracts passed: {audit['checks_passed']}/{len(checks) + 1}",
        f"- Contracts failed: {audit['checks_failed']}",
        "- Profile provenance: `LEGACY_UNVERIFIED`",
        "",
        "The cache key now includes the configured report's nanosecond mtime/ctime, size, and inode. Replacing or rewriting a profile CSV at the same path produces a new key instead of serving the prior cached result for up to 24 hours.",
        "",
        "This does not add source lineage or promote the report. The audit did not run the profile generator, API, Redis, test suite, build, database, or browser.",
        "",
        "See [machine-readable checks](quality_profile_cache_audit.json).",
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
    print(f"{audit['status']}: {audit['checks_passed']} profile cache contracts, {audit['checks_failed']} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
