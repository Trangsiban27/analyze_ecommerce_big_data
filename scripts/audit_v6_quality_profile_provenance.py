"""Statically audit the provenance label on the legacy quality profile endpoint."""

from __future__ import annotations

from datetime import UTC, datetime
import ast
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "api/app/services/quality_service.py"
SCHEMA = ROOT / "api/app/schemas/models.py"
ROUTER = ROOT / "api/app/routers/quality.py"
UI = ROOT / "web/src/pages/QualityPage.tsx"
TS_TYPES = ROOT / "web/src/types/api.ts"
README = ROOT / "README.md"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-quality-profile-provenance-v1"

CONTRACTS: tuple[tuple[str, Path, tuple[str, ...]], ...] = (
    (
        "Profile service marks both available and missing legacy files unverified",
        SERVICE,
        (
            '"provenance_status": "LEGACY_UNVERIFIED"',
            '"available": False',
            '"available": True',
        ),
    ),
    (
        "API schema constrains the profile provenance status",
        SCHEMA,
        ('provenance_status: Literal["LEGACY_UNVERIFIED"]',),
    ),
    (
        "Profile endpoint remains protected by research.read",
        ROUTER,
        (
            '@router.get("/profile", response_model=QualityProfileResponse)',
            'dependencies=[Depends(require_permission("research.read"))]',
            'read_profile_report(settings.profile_report_path)',
        ),
    ),
    (
        "Quality page shows the legacy limitation from the API status",
        UI,
        (
            "profileQuery.data?.provenance_status === 'LEGACY_UNVERIFIED'",
            "chưa gắn manifest và lineage của nguồn Olist được duyệt",
            "không xem là bằng chứng nghiệm thu V6",
        ),
    ),
    (
        "TypeScript response type carries the server provenance label",
        TS_TYPES,
        ("provenance_status: 'LEGACY_UNVERIFIED';",),
    ),
    (
        "README labels the legacy profile and explains the permission boundary",
        README,
        (
            "`/stats/r` và `/quality/profile` đều `LEGACY_UNVERIFIED`",
            "`research.read` chỉ kiểm soát quyền truy cập, không xác minh lineage của CSV profiling",
        ),
    ),
    (
        "V6 specification records the same permission/provenance distinction",
        SPEC,
        (
            "`GET /quality/profile` đọc báo cáo CSV profiling legacy",
            "quyền `research.read` chỉ kiểm soát quyền truy cập, không nâng provenance",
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
    for path in (SERVICE, SCHEMA, ROUTER):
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
    sources = sorted({path for _, path, _ in CONTRACTS} | {Path(__file__)})
    audit = {
        "audit_id": "v6-quality-profile-provenance-source-audit-v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "scope": "Static source-contract and Python AST review of the legacy quality profile endpoint, schema, and UI label. No API, database, test, build, or browser was run.",
        "checks_passed": len(checks) + len(syntax_checks) - len(failures),
        "checks_failed": len(failures),
        "checks": checks,
        "syntax_checks": syntax_checks,
        "limitations": [
            "The profile CSV still has no source manifest, so its values remain LEGACY_UNVERIFIED.",
            "The shared Olist research permission grants access but does not prove artifact lineage.",
            "The frontend/API change has not been accepted through browser or runtime verification.",
        ],
    }
    audit_path = OUTPUT / "quality_profile_provenance_audit.json"
    report_path = OUTPUT / "report.md"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = [
        "# Quality profile provenance · source audit",
        "",
        f"**Status:** `{audit['status']}`",
        "",
        f"- Contracts passed: {audit['checks_passed']}/{len(checks) + len(syntax_checks)}",
        f"- Contracts failed: {audit['checks_failed']}",
        "- Profile provenance: `LEGACY_UNVERIFIED`",
        "",
        "`GET /quality/profile` reads the configured profiling CSV without a source manifest or current registry lineage. The API response now names this limitation, the Pydantic and TypeScript contracts carry the fixed status, and the Quality page explains that `research.read` access does not make the artifact V6 evidence.",
        "",
        "This audit covers source contracts only. No test, build, API, MongoDB, or browser was run; a profile report with approved Olist lineage remains unavailable.",
        "",
        "See [machine-readable checks](quality_profile_provenance_audit.json).",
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
    print(f"{audit['status']}: {audit['checks_passed']} quality profile contracts, {audit['checks_failed']} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
