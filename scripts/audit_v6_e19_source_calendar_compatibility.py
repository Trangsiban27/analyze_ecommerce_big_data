"""Audit whether the E19 Sao Paulo calendar matches the Olist training reference."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/v6/commerce/g0-e19-source-calendar-compatibility-v1"
CORE_DATA = ROOT / "04_ml/v6_core_data.py"
PARSER = ROOT / "04_ml/audit_v6.py"
G0_PROTOCOL = ROOT / "artifacts/v6/research/g0-development-probe/protocol_manifest.json"
G0_FEATURE_CONTRACT = ROOT / "artifacts/v6/research/g0-development-probe/feature_contract.json"
G1_PROTOCOL = ROOT / "artifacts/v6/research/g1-development-h60-v1/protocol_manifest.json"
E1_PROTOCOL = ROOT / "artifacts/v6/research/e1-retrospective-h60-v1/evaluation_protocol.json"
REFERENCE_BUILDER = ROOT / "04_ml/run_v6_commerce_reference_distribution.py"
COMMERCE_SCORER = ROOT / "api/app/ml/commerce_risk.py"
COMMERCE_BATCH = ROOT / "02_spark/commerce_batch.py"
E19_PROTOCOL = ROOT / "artifacts/v6/research/e19-commerce-drift-protocol-v3.md"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    core = CORE_DATA.read_text(encoding="utf-8")
    parser = PARSER.read_text(encoding="utf-8")
    g0 = json.loads(G0_PROTOCOL.read_text(encoding="utf-8"))
    feature_contract = json.loads(G0_FEATURE_CONTRACT.read_text(encoding="utf-8"))
    g1 = json.loads(G1_PROTOCOL.read_text(encoding="utf-8"))
    e1 = json.loads(E1_PROTOCOL.read_text(encoding="utf-8"))
    reference_builder = REFERENCE_BUILDER.read_text(encoding="utf-8")
    commerce_scorer = COMMERCE_SCORER.read_text(encoding="utf-8")
    commerce_batch = COMMERCE_BATCH.read_text(encoding="utf-8")
    e19 = E19_PROTOCOL.read_text(encoding="utf-8")

    checks = [
        {
            "check": "Olist training derives purchase_month from the source calendar without timezone conversion",
            "status": "CONFIRMED" if (
                'pd.to_datetime(frame[name], format="%Y-%m-%d %H:%M:%S", errors="coerce")' in parser
                and 'orders["purchase_month"] = orders[PURCHASE].dt.month.astype("Int8")' in core
                and '"Local calendar month, 1–12"' in core
            ) else "NOT_CONFIRMED",
        },
        {
            "check": "Current G0/G1/E1 evidence marks the source timezone unverified",
            "status": "CONFIRMED" if (
                g0.get("timezone_policy") is None
                and feature_contract.get("time_assumption") == "local calendar in source; timezone not verified"
                and g1.get("timestamp_coverage", {}).get("timestamp_policy") == "preserve_source_calendar_naive"
                and g1.get("timestamp_coverage", {}).get("source_timezone_verified") is False
                and e1.get("timestamp_policy") == "preserve_source_calendar_naive"
                and e1.get("source_timezone_verified") is False
            ) else "NOT_CONFIRMED",
        },
        {
            "check": "Commerce batch and online scoring derive months in America/Sao_Paulo",
            "status": "CONFIRMED" if (
                'F.from_utc_timestamp("placed_at", COHORT_MONTH_TIMEZONE)' in commerce_batch
                and '"purchase_month": purchase.month' in commerce_scorer
                and 'snapshot.placed_at.astimezone(ZoneInfo("America/Sao_Paulo"))' in commerce_scorer
                and 'America/Sao_Paulo' in e19
            ) else "NOT_CONFIRMED",
        },
        {
            "check": "Reference builder does not gate on verified source timezone",
            "status": "CONFIRMED" if (
                'source_timezone_verified' not in reference_builder
                and 'timezone_policy' not in reference_builder
                and 'reference = selected.merge(features, on="order_id", how="left", validate="one_to_one")' in reference_builder
            ) else "NOT_CONFIRMED",
        },
    ]
    all_confirmed = all(item["status"] == "CONFIRMED" for item in checks)
    status = "BLOCKED_SOURCE_COMPATIBILITY" if all_confirmed else "INCOMPLETE_SOURCE_AUDIT"
    sources = [
        CORE_DATA, PARSER, G0_PROTOCOL, G0_FEATURE_CONTRACT, G1_PROTOCOL, E1_PROTOCOL,
        REFERENCE_BUILDER, COMMERCE_SCORER, COMMERCE_BATCH, E19_PROTOCOL, Path(__file__),
    ]
    if OUTPUT.exists():
        print(f"Output already exists; refusing to overwrite: {OUTPUT}", file=sys.stderr)
        return 2
    OUTPUT.mkdir(parents=True)
    audit = {
        "audit_id": "v6-e19-source-calendar-compatibility-v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": status,
        "scope": "Static source and checked-in manifest review only. No source CSV, model run, Spark, R, API, MongoDB, or browser was accessed.",
        "cohort_month_timezone": "America/Sao_Paulo",
        "checks": checks,
        "finding": (
            "Commerce v3 cohort and serving months are internally aligned to America/Sao_Paulo, but the G0/G1 Olist reference purchase_month preserves a naive source calendar whose timezone is explicitly unverified. Matching feature names do not establish matching calendar semantics. The reference builder also does not currently require verified timezone metadata."
            if all_confirmed else "The static contracts did not all match the expected source shape; inspect individual checks before drawing a conclusion."
        ),
        "recommendation": (
            "Keep the approved Commerce cohort timezone. Before approving or publishing E19 comparison against G0, establish the Olist timestamp calendar from authoritative source provenance. If it differs, regenerate source-derived G0 features and affected research artifacts under a separately approved protocol; do not rewrite historical artifacts in place."
            if all_confirmed else None
        ),
        "limitations": [
            "No Olist CSV bytes were read, so this audit does not determine the actual timestamp timezone.",
            "This report does not change the E19 estimator, G0/G1 model artifacts, or historical results.",
            "E19 already remains NOT_EVALUABLE_YET because the approved reference, provenance record, and eligible cohort are unavailable.",
        ],
    }
    audit_path = OUTPUT / "source_calendar_compatibility_audit.json"
    report_path = OUTPUT / "report.md"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = [
        "# E19 Olist source-calendar compatibility · static audit",
        "",
        f"**Status:** `{status}`",
        "",
        "## Finding",
        "",
        audit["finding"],
        "",
        "The user's approved `America/Sao_Paulo` choice remains the Commerce cohort rule. It does not prove that the Olist timestamps used to train the reference model were recorded in that timezone. G0 currently derives `purchase_month` from the source-naive calendar; G1/E1 record `preserve_source_calendar_naive` and `source_timezone_verified=false`.",
        "",
        "The reference builder validates source lineage and the feature list, but it does not require a verified timezone policy. A future source approval alone would therefore not resolve this calendar-compatibility gap.",
        "",
        "## Checks",
        "",
        *[f"- `{item['status']}` — {item['check']}" for item in checks],
        "",
        "## Recommendation",
        "",
        audit["recommendation"] or "Review the failed source checks before approving a reference.",
        "",
        "## Limits",
        "",
        "This was a static code/manifest inspection. No dataset CSV was opened; the actual Olist timestamp timezone remains unknown. No training, batch, R, API, database, or browser process was run. E19 remains `NOT_EVALUABLE_YET`.",
        "",
        "See [machine-readable checks](source_calendar_compatibility_audit.json).",
        "",
    ]
    report_path.write_text("\n".join(report), encoding="utf-8")
    manifest = {
        "audit_id": audit["audit_id"],
        "status": status,
        "source_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in sources},
        "artifact_sha256": {
            audit_path.name: sha256(audit_path),
            report_path.name: sha256(report_path),
        },
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{status}: {len(checks)} source contracts → {OUTPUT}")
    return 0 if all_confirmed else 1


if __name__ == "__main__":
    raise SystemExit(main())
