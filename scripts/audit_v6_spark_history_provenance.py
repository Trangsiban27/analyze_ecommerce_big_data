"""Statically audit the provenance label on operational Spark History telemetry."""

from __future__ import annotations

from datetime import UTC, datetime
import ast
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "api/app/services/spark_history_service.py"
SCHEMA = ROOT / "api/app/schemas/models.py"
ROUTER = ROOT / "api/app/routers/spark_history.py"
UI = ROOT / "web/src/pages/SparkHistoryPage.tsx"
TS_TYPES = ROOT / "web/src/types/api.ts"
README = ROOT / "README.md"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-spark-history-provenance-v1"

CONTRACTS: tuple[tuple[str, Path, tuple[str, ...]], ...] = (
    (
        "List and detail responses identify shared Event Log telemetry as unscoped",
        SERVICE,
        (
            '"provenance_status": "OPERATIONAL_UNSCOPED"',
            '"available": len(summaries) > 0',
            '"application": match',
        ),
    ),
    (
        "Pydantic response schemas require the unscoped provenance label",
        SCHEMA,
        (
            'class SparkHistoryListResponse(BaseModel):\n    available: bool\n    provenance_status: Literal["OPERATIONAL_UNSCOPED"]',
            'class SparkHistoryDetailResponse(BaseModel):\n    provenance_status: Literal["OPERATIONAL_UNSCOPED"]',
        ),
    ),
    (
        "Both Spark routes remain protected by the Researcher read permission",
        ROUTER,
        (
            'router = APIRouter(prefix="/spark", tags=["spark-history"], dependencies=[Depends(require_permission("research.read"))])',
            '@router.get("/history", response_model=SparkHistoryListResponse)',
            '@router.get("/history/{app_id}", response_model=SparkHistoryDetailResponse)',
        ),
    ),
    (
        "Spark History page displays the scope and cohort-evidence limitation",
        UI,
        (
            "listQuery.data?.provenance_status === 'OPERATIONAL_UNSCOPED'",
            "thư mục Event Log dùng chung",
            "không gắn lineage hay namespace của nguồn Olist được duyệt",
            "Không dùng số liệu này làm bằng chứng cohort nghiên cứu",
            "SQL và physical plan chi tiết đã bị lược bỏ",
        ),
    ),
    (
        "TypeScript list/detail response types carry the provenance status",
        TS_TYPES,
        (
            "export interface SparkHistoryListResponse {\n  available: boolean;\n  provenance_status: 'OPERATIONAL_UNSCOPED';",
            "export interface SparkHistoryDetailResponse {\n  provenance_status: 'OPERATIONAL_UNSCOPED';",
        ),
    ),
    (
        "README and V6 specification distinguish operational telemetry from approved research data",
        README,
        (
            "Spark History cũng được gắn nhãn `OPERATIONAL_UNSCOPED`",
            "metadata này không phải bằng chứng cohort",
        ),
    ),
    (
        "V6 spec records the same operational telemetry limitation",
        SPEC,
        (
            "Spark History là telemetry `OPERATIONAL_UNSCOPED`",
            "không phải bằng chứng cohort",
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
        "audit_id": "v6-spark-history-provenance-source-audit-v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "scope": "Static source-contract and Python AST review of Spark History list/detail responses and UI disclosure. No API, Event Log, History Server, database, test, build, or browser was run.",
        "checks_passed": len(checks) + len(syntax_checks) - len(failures),
        "checks_failed": len(failures),
        "checks": checks,
        "syntax_checks": syntax_checks,
        "limitations": [
            "The shared event-log directory is not bound to the approved Olist manifest or a per-project namespace.",
            "Field filtering and the OPERATIONAL_UNSCOPED label do not prove that all app/stage names are free of sensitive text.",
            "Gateway identity, event-log contents, History Server configuration, and browser display remain runtime-unverified.",
        ],
    }
    audit_path = OUTPUT / "spark_history_provenance_audit.json"
    report_path = OUTPUT / "report.md"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = [
        "# Spark History provenance · source audit",
        "",
        f"**Status:** `{audit['status']}`",
        "",
        f"- Contracts passed: {audit['checks_passed']}/{len(checks) + len(syntax_checks)}",
        f"- Contracts failed: {audit['checks_failed']}",
        "- Provenance: `OPERATIONAL_UNSCOPED`",
        "",
        "The API now returns an explicit status for both Spark History list and detail responses. The page explains that its sanitized counts come from a shared Event Log directory, have no approved Olist lineage/namespace, and are not cohort evidence. SQL text and physical-plan details remain omitted.",
        "",
        "This is a source audit only. No test, build, API, Event Log, History Server, database, or browser was run; runtime isolation remains unverified.",
        "",
        "See [machine-readable checks](spark_history_provenance_audit.json).",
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
    print(f"{audit['status']}: {audit['checks_passed']} Spark History contracts, {audit['checks_failed']} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
