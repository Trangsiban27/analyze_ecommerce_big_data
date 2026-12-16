"""Check that the E19 cohort-month timezone contract agrees across Spark, R, and API."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "artifacts/v6/research/e19-commerce-drift-protocol-v3.md"
SPARK = ROOT / "02_spark/commerce_batch.py"
R_PIPELINE = ROOT / "03_r_analysis/commerce_monitoring.R"
API = ROOT / "api/app/services/analytics_service.py"
SERVING_FEATURES = ROOT / "api/app/ml/commerce_risk.py"
T41_AUDIT = ROOT / "scripts/run_v6_t41_monitoring_audit.py"
README = ROOT / "README.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-e19-v3-contract-audit-v1"


CONTRACTS: tuple[tuple[str, Path, tuple[str, ...]], ...] = (
    (
        "Protocol fixes the cohort timezone and preserves elapsed-time instants",
        PROTOCOL,
        (
            "in **`America/Sao_Paulo`**",
            "Convert the UTC `placed_at` instant to that IANA timezone before deriving `placed_month`",
            "use the same converted instant for the A_core `purchase_month` feature",
            "Keep durations, ordering, and H-window calculations on the original instants",
            "A v1/v2 approval record is not accepted by this protocol.",
        ),
    ),
    (
        "Spark derives cohort and purchase month from the same São Paulo timestamp",
        SPARK,
        (
            'DRIFT_PROTOCOL_VERSION = "E19_COMMERCE_DRIFT_V3"',
            'COHORT_MONTH_TIMEZONE = "America/Sao_Paulo"',
            '.config("spark.sql.session.timeZone", "UTC")',
            'spark.conf.set("spark.sql.session.timeZone", "UTC")',
            'F.from_utc_timestamp("placed_at", COHORT_MONTH_TIMEZONE)',
            '.withColumn("placed_month", F.date_format("local_placed_at", "yyyy-MM"))',
            '.withColumn("purchase_month", F.month("local_placed_at"))',
            '"cohort_month_timezone": COHORT_MONTH_TIMEZONE',
            '"version": DRIFT_PROTOCOL_VERSION',
        ),
    ),
    (
        "Spark requires the approved record to match protocol and timezone",
        SPARK,
        (
            'approval.get("protocol_version") != DRIFT_PROTOCOL_VERSION',
            'approval.get("cohort_month_timezone") != COHORT_MONTH_TIMEZONE',
            '"protocol_version": DRIFT_PROTOCOL_VERSION',
            '"cohort_month_timezone": COHORT_MONTH_TIMEZONE',
        ),
    ),
    (
        "R rejects mismatched manifest/drift rows and binds protocol/timezone in its marker",
        R_PIPELINE,
        (
            '!identical(protocol_version, "E19_COMMERCE_DRIFT_V3")',
            '!identical(cohort_month_timezone, "America/Sao_Paulo")',
            'run_manifest$cohort_month_timezone, cohort_month_timezone',
            'feature_drift$cohort_month_timezone != cohort_month_timezone',
            'feature_drift$protocol_version != protocol_version',
            'paste0("protocol_version=", protocol_version)',
            'paste0("cohort_month_timezone=", cohort_month_timezone)',
            'paste0("manifest_sha256=", manifest_sha256)',
            'file.rename(completion_marker_tmp, completion_marker)',
        ),
    ),
    (
        "API publishes R output only when manifest and completion marker match v3/timezone",
        API,
        (
            'COMMERCE_BATCH_DRIFT_PROTOCOL_VERSION = "E19_COMMERCE_DRIFT_V3"',
            'COMMERCE_BATCH_COHORT_MONTH_TIMEZONE = "America/Sao_Paulo"',
            'drift.get("cohort_month_timezone") == COMMERCE_BATCH_COHORT_MONTH_TIMEZONE',
            'cohort_month_timezone == COMMERCE_BATCH_COHORT_MONTH_TIMEZONE',
            'marker_values.get("protocol_version") == COMMERCE_BATCH_DRIFT_PROTOCOL_VERSION',
            'marker_values.get("cohort_month_timezone") == COMMERCE_BATCH_COHORT_MONTH_TIMEZONE',
            'marker_values.get("manifest_sha256")',
            '"LEGACY_TIMEZONE_UNSPECIFIED"',
        ),
    ),
    (
        "Online A_core scoring derives purchase month in the same São Paulo zone",
        SERVING_FEATURES,
        (
            "from zoneinfo import ZoneInfo",
            'snapshot.placed_at.astimezone(ZoneInfo("America/Sao_Paulo"))',
            '"purchase_month": purchase.month',
        ),
    ),
    (
        "T41 runner skips historical batches before sending them to the v3 R consumer",
        T41_AUDIT,
        (
            'DRIFT_PROTOCOL_VERSION = "E19_COMMERCE_DRIFT_V3"',
            'COHORT_MONTH_TIMEZONE = "America/Sao_Paulo"',
            'if not isinstance(manifest, dict):',
            'skip_reason = legacy_batch_reason(LATEST_BATCH)',
            '"summary": "SKIPPED_LEGACY_PROTOCOL"',
            '"audit_id": "v6-t41-monitoring-maturity-v3"',
        ),
    ),
    (
        "README names the timezone and default-closed E19 v3 provenance contract",
        README,
        (
            "`America/Sao_Paulo`",
            "protocol_version=E19_COMMERCE_DRIFT_V3",
            "[E19 Commerce drift protocol v3]",
            "cả hai cấu hình để trống mặc định",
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
        "audit_id": "v6-e19-v3-cohort-timezone-source-audit-v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "protocol_version": "E19_COMMERCE_DRIFT_V3",
        "cohort_month_timezone": "America/Sao_Paulo",
        "scope": "Static source-contract comparison across protocol, Spark batch, R consumer, Analytics API, T41 audit generator, and README. No batch, R, API, database, or browser was run.",
        "checks_passed": len(checks) - len(failures),
        "checks_failed": len(failures),
        "checks": checks,
        "limitations": [
            "Source-string contracts do not prove Spark timezone runtime semantics or boundary behavior.",
            "No current approved E19 reference/provenance record or fresh v3 batch is available.",
            "Historical v1/v2 outputs remain unchanged and are not promoted to v3 evidence.",
            "R/API runtime, Mongo reconciliation, and Admin browser acceptance remain NOT_VERIFIED.",
        ],
    }
    audit_path = OUTPUT / "e19_v3_timezone_audit.json"
    report_path = OUTPUT / "report.md"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = [
        "# E19 v3 cohort-month timezone · static contract audit",
        "",
        f"**Status:** `{audit['status']}`",
        "",
        "- Protocol: `E19_COMMERCE_DRIFT_V3`",
        "- Cohort timezone: `America/Sao_Paulo`",
        f"- Cross-component contracts passed: {audit['checks_passed']}/{len(checks)}",
        f"- Contracts failed: {len(failures)}",
        "",
        "The static review checks the registered decision from the protocol through Spark month derivation, online scoring feature month, R validation/completion marker, Analytics API publication gate, the T41 audit generator, and README. Spark pins its session to UTC before converting instants; Spark and online scoring then derive the month in the same São Paulo timezone. The review also confirms the existing T41 generator will skip the archived E19 v1 fixture rather than send it to the v3 R consumer.",
        "",
        "This audit does not execute Spark, R, API, MongoDB, or a browser. No fresh approved source/reference is available, so no E19 v3 cohort result is being claimed. Historical UTC/v1/v2 outputs remain unchanged.",
        "",
        "See [machine-readable checks](e19_v3_timezone_audit.json).",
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
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{audit['status']}: {len(checks)} E19 v3 contracts, {len(failures)} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
