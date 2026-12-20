"""Reconcile E9 quality evidence with current Mongo→Spark and R1 audits."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import shutil
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "artifacts/v6/research/e9-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2"
R1 = ROOT / "artifacts/v6/research/g0-ch2-r1-transform-audit-20261218-v4"
JOIN = ROOT / "artifacts/v6/research/g0-ch2-mongo-spark-audit-20261218-v4"
ACTIVE = ROOT / "artifacts/v6/research/g0-ch2-active-repair-generation-20261218-v3"
T36 = ROOT / "artifacts/v6/commerce/t36-risk-attempt-runtime-runs/8b8c4354-bed8-4f34-a611-bb499e246070"
RISK_EXPLAIN = ROOT / "artifacts/v6/commerce/g0-ch2-risk-query-explain-20261218-v1"
OUTPUT = ROOT / "artifacts/v6/research/e9-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v6"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_artifact(directory: Path, manifest_name: str, entries: dict[str, str]) -> None:
    manifest = read_json(directory / manifest_name)
    for name, expected in entries.items():
        if sha256(directory / name) != expected:
            raise ValueError(f"Hash mismatch in {directory.name}/{name}.")
    if not manifest:
        raise ValueError(f"Missing evidence manifest in {directory}.")


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a new output directory: {OUTPUT}")
    baseline_manifest = read_json(BASELINE / "e9_manifest.json")
    for name, expected in baseline_manifest["artifact_sha256"].items():
        if sha256(BASELINE / name) != expected:
            raise ValueError(f"E9 v2 artifact hash mismatch: {name}")
    r1_manifest = read_json(R1 / "manifest.json")
    verify_artifact(R1, "manifest.json", r1_manifest["artifact_sha256"])
    join_manifest = read_json(JOIN / "manifest.json")
    verify_artifact(JOIN, "manifest.json", join_manifest["artifact_sha256"])
    active_manifest = read_json(ACTIVE / "manifest.json")
    for name, expected in (("audit.json", active_manifest["audit_sha256"]),
                           ("report.md", active_manifest["report_sha256"])):
        if sha256(ACTIVE / name) != expected:
            raise ValueError(f"Active-generation audit hash mismatch: {name}")
    t36_manifest = read_json(T36 / "manifest.json")
    if sha256(T36 / "acceptance.json") != t36_manifest["artifact_sha256"]:
        raise ValueError("T36 runtime evidence hash mismatch.")
    risk_manifest = read_json(RISK_EXPLAIN / "manifest.json")
    if sha256(RISK_EXPLAIN / "execution_stats.json") != risk_manifest["execution_stats_sha256"]:
        raise ValueError("Risk query explain hash mismatch.")

    r1 = read_json(R1 / "audit.json")
    join = read_json(JOIN / "aggregation_audit.json")
    active = read_json(ACTIVE / "audit.json")
    t36 = read_json(T36 / "acceptance.json")
    risk_stats = read_json(RISK_EXPLAIN / "execution_stats.json")
    baseline_quality = read_json(BASELINE / "data_quality_report.json")
    baseline_report = (BASELINE / "report.md").read_text(encoding="utf-8")
    lineage = r1["registry_snapshot"]
    if lineage["source_manifest_sha256"] != join["source_lineage"]["source_manifest_sha256"]:
        raise ValueError("R1 and Mongo→Spark audits do not share a source digest.")
    if r1["repair_code_sha256"] != active["workspace_repair_code_sha256"]:
        raise ValueError("R1 transform audit and active-generation comparison use different workspace code.")
    if not all(r1["checks"].values()) or not all(join["checks"].values()):
        raise ValueError("A source or transform acceptance check failed.")
    if t36.get("result") != "PASS" or risk_manifest.get("status") != "PASS_FOR_OBSERVED_WORKLOADS":
        raise ValueError("Commerce evidence has not passed.")

    shutil.copytree(BASELINE, OUTPUT)
    (OUTPUT / "e9_manifest.json").unlink()
    (OUTPUT / "source_csv_baseline_report.md").write_text(baseline_report, encoding="utf-8")
    shutil.move(OUTPUT / "repair_log.csv", OUTPUT / "repair_source_rule_hits_e9v2.csv")
    shutil.move(OUTPUT / "geography.json", OUTPUT / "geography_source_audit_e9v2.json")
    shutil.move(OUTPUT / "zip_geography.csv", OUTPUT / "zip_geography_source_audit_e9v2.csv")

    rule_fields = ["implementation_rule", "v6_spec_rule", "v6_action", "action",
                   "collection", "affected", "description", "details"]
    with (OUTPUT / "repair_log.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rule_fields, lineterminator="\n")
        writer.writeheader()
        for row in r1["rule_log"]:
            writer.writerow({key: row.get(key) for key in rule_fields})

    geography = {
        "customer_match_tiers": r1["customer_geography_match_tiers"],
        "seller_match_tiers": r1["seller_geography_match_tiers"],
        "missing_zip_fallback_summary": r1["missing_zip_fallback_summary"],
        "output_unique_key_checks": {
            key: r1["output_unique_key_checks"][key]
            for key in ("clean_geo_zip.zip_code_prefix", "clean_geo_city._id")
        },
        "normalization_counts": r1["normalization_counts"],
        "comparison_policy": {
            "latitude_longitude_estimator": "coordinate-wise median",
            "robust_dispersion": "median absolute deviation; 3.5 * 1.4826 * MAD outlier threshold",
            "exact_duplicate_sensitivity": "raw and exact-deduplicated coordinate profiles retained",
            "state_only_fallback": "not applied",
        },
    }
    (OUTPUT / "geography.json").write_text(json.dumps(geography, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    rule_divergences = [
        {"implementation_rule": "R1.5", "v6_spec_rule": "V6 R1.3",
         "status": "RESOLVED_IN_AUDITED_TRANSFORM_NOT_ACTIVE",
         "finding": "Current transform preserves all source reviews; canonical labels remain on the independent first-valid-review artifact."},
        {"implementation_rule": "R1.11/R1.13", "v6_spec_rule": "V6 R1.9",
         "status": "RESOLVED_IN_AUDITED_TRANSFORM_NOT_ACTIVE",
         "finding": "Current transform builds median/MAD ZIP summaries and records exact-dedup sensitivity; active collection is still the prior generation."},
        {"implementation_rule": "R1.15", "v6_spec_rule": "V6 R1.11",
         "status": "CONVENTION_DOCUMENTED_REFERENCE_BLOCKED",
         "finding": "America/Sao_Paulo calendar convention is applied; Olist timestamp source timezone attestation remains BLOCKED_REFERENCE."},
    ]
    data_quality = {
        **baseline_quality,
        "report_revision": "E9_V6_RECONCILED_WITH_FULL_MONGODB_SNAPSHOT_AND_CURRENT_R1",
        "baseline_e9_v2": {
            "path": "../e9-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2",
            "coverage_label_review_and_source_csv_checks_retained": True,
            "label_protocol_status": baseline_quality.get("formal_protocol_lock_status"),
            "test_independence_status": baseline_quality.get("test_independence_status"),
        },
        "repair_execution_claim": "Current R1 functions were applied and audited read-only on the entire approved Mongo raw snapshot; they have not been published or promoted.",
        "current_repair_transform": {
            "status": r1["status"],
            "read_only": r1["read_only"],
            "repair_code_sha256": r1["repair_code_sha256"],
            "output_counts": r1["counts"],
            "rule_log_entries": r1["rule_log"],
            "checks": r1["checks"],
        },
        "geography": geography,
        "active_repair_generation": {
            "status": active["status"],
            "checks": active["checks"],
            "repair_run_id": active["active_registry"]["repair_run_id"],
            "repair_code_sha256": active["active_registry"]["repair_code_sha256"],
            "clean_orders_rows": active["active_registry"]["repair_output_collection_counts"]["clean_orders"],
            "promotion_required_before_claiming_active_R1_conformance": True,
        },
        "full_snapshot_mongo_spark_join": {
            "status": join["status"],
            "checks": join["checks"],
            "source_orders": join["source_orders"],
            "joined_order_ledger": join["joined_order_ledger"],
            "child_rows": join["valid_child_rows_used_for_aggregation"],
            "amount_conservation": join["amount_conservation"],
            "empty_null_child_behavior": join["empty_null_child_behavior"],
        },
        "commerce_acceptance": {
            "t36_runtime_status": t36["result"],
            "t36_checks": t36["checks"],
            "risk_query_plan_status": risk_manifest["status"],
            "risk_query_cases": {
                row["case_id"]: {
                    "status": row["status"], "index_names": row.get("index_names", []),
                    "keys_examined": row.get("total_keys_examined"),
                    "documents_examined": row.get("total_docs_examined"),
                    "blocking_sort": row.get("blocking_sort"),
                }
                for row in risk_stats["results"]
                if row["case_id"] in {"order.admin_risk_attempt_history.first", "order.risk_latest_attempt"}
            },
        },
        "policy_divergences": rule_divergences,
        "time_rules": {
            "cohort_calendar_timezone": "America/Sao_Paulo",
            "source_timezone_attestation": "BLOCKED_REFERENCE",
        },
        "current_chapter2_status": "PARTIAL_GENERATION_NOT_PROMOTED",
    }
    (OUTPUT / "data_quality_report.json").write_text(json.dumps(data_quality, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    reconciliation_checks = {
        "baseline_e9_artifact_hashes_verified": True,
        "r1_full_snapshot_audit_passed": r1["status"] == "PASS" and all(r1["checks"].values()),
        "mongo_spark_full_snapshot_join_passed": join["status"] == "PASS" and all(join["checks"].values()),
        "risk_attempt_runtime_passed": t36["result"] == "PASS",
        "risk_query_explain_passed_for_observed_workload": risk_manifest["status"] == "PASS_FOR_OBSERVED_WORKLOADS",
        "active_r1_generation_matches_current_transform": all(active["checks"].values()),
    }
    with (OUTPUT / "chapter2_reconciliation_checks.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["check", "passed"])
        writer.writerows(reconciliation_checks.items())

    summary = join["amount_conservation"]
    report = f"""# E9 V6 · Chapter 2 source, repair, JOIN, and lifecycle evidence (reconciled v6)

**Status:** `PARTIAL_GENERATION_NOT_PROMOTED`. This version reconciles E9 v2 with full-snapshot Mongo→Spark aggregation, current R1 transformation, and live Commerce attempt-history acceptance. E9 v2's canonical label/cohort calculations and per-order G0/E1 comparisons are retained because they are independent of the clean-geography estimator; its old repair/geography section is superseded here.

## Source, review labels, and H=60 coverage

The source inventory, review parsing steps, H=60 cohort splits, `S_A`/`S_B` counts, label distributions, and source-level integrity tables are carried forward from the validated [E9 v2 baseline](source_csv_baseline_report.md). The frozen label policy still selects the first valid response. The test analysis remains retrospective and partially exposed; this reconciliation does not call it an independent prospective evaluation.

## Full-snapshot MongoDB → Spark join

The independent child branches are grouped by `order_id` before left join. The full source has 99,441 orders and retains 99,441 unique rows after the join. Item/payment/review source rows are 112,650 / 103,886 / 99,224. Price, freight, and payment totals match their source arrays exactly in BRL centavos: {summary['array_item_price_cents']:,}, {summary['array_freight_cents']:,}, and {summary['array_payment_cents']:,}, with zero mismatched orders. Empty item/payment/review arrays zero-fill; this snapshot has no null arrays, child slots, or child keys. See [Mongo→Spark v4 audit](../g0-ch2-mongo-spark-audit-20261218-v4/report.md).

## Current R1 transformation

The current deterministic rules were applied read-only to the approved full raw snapshot. Checks pass for source lineage/counts, retained order rows, unique output keys, repeatability, review preservation, and geography tier accounting. Output frames contain 99,441 orders, 32,951 products, 3,095 sellers, 19,011 robust ZIP summaries, and 6,343 city summaries. The updated [repair log](repair_log.csv) and [geography summary](geography.json) reflect that implementation; see [R1 full-snapshot audit](../g0-ch2-r1-transform-audit-20261218-v4/report.md).

## Active-generation difference

The active registry still points to repair run `{active['active_registry']['repair_run_id']}` with code hash `{active['active_registry']['repair_code_sha256']}` and 99,433 clean orders. The audited workspace R1 hash is `{r1['repair_code_sha256']}` and retains all 99,441 raw orders. Therefore the new R1 transformation passes as an audit, but the live approved clean generation does not yet match it. The [active-generation audit](../g0-ch2-active-repair-generation-20261218-v3/report.md) records this mismatch. The archive-safe refresh now retains the prior generation for rollback; do not report Ch2 as 100% active until the refreshed candidate is validated, Admin-reviewed, and downstream lineage is rebuilt.

## Commerce lifecycle and risk history

T36 runtime PASS in the isolated stack: checkout committed with the scorer stopped; Mongo persisted three idempotent `UNAVAILABLE` attempt records with no fabricated score/SHAP; outbox retry count reached the bounded terminal state; Admin detail returned the latest attempt and history listing returned all three rows. The read-only risk-query explain uses `risk_status_score_order` for the Admin history page and `risk_order_latest_attempt` for the order detail query; the tiny isolated collection does not support deep-page conclusions. See [T36 runtime acceptance](../../commerce/t36-risk-attempt-runtime-runs/8b8c4354-bed8-4f34-a611-bb499e246070/acceptance.json) and [risk query explain](../../commerce/g0-ch2-risk-query-explain-20261218-v1/report.md).

## Remaining declared limits

- The R1 generation is audited but not promoted. The repair runner now archives and verifies the prior approved clean generation before refresh, restores it on build failure, and Admin approval records the repair run/code hash. This rollback-safe path is unit-tested but has not been run against the active registry; downstream lineage still needs refresh after approval.
- Cohort month/time convention is `America/Sao_Paulo`; Olist's source timestamp timezone remains `BLOCKED_REFERENCE`.
- The retrospective protocol is still `draft` and test exposure `partially_exposed`, per the existing protocol metadata. This reconciliation does not alter that status.
- T25 synthetic tests cover null arrays/child slots/keys, which do not occur in the current raw snapshot.

Machine-readable consolidated checks and lineage are in [data_quality_report.json](data_quality_report.json), [reconciliation checks](chapter2_reconciliation_checks.csv), and [manifest](e9_manifest.json). The prior repair-rule and geography source reports remain alongside this revision with `_e9v2` names for traceability.
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    code_files = [ROOT / "04_ml/reconcile_v6_ch2_quality_report.py",
                  ROOT / "02_spark/repair.py", ROOT / "04_ml/run_v6_ch2_r1_transform_audit.py",
                  ROOT / "04_ml/run_v6_ch2_order_aggregations_audit.py",
                  ROOT / "scripts/run_v6_ch2_t36_runtime_acceptance.py",
                  ROOT / "scripts/audit_commerce_explain.py"]
    file_hashes = {str(path.relative_to(ROOT)): sha256(path) for path in code_files}
    artifact_hashes = {path.name: sha256(path) for path in sorted(OUTPUT.iterdir()) if path.is_file()}
    manifest = {
        "artifact_id": "v6-e9-chapter2-quality-reconciliation-v6",
        "status": data_quality["current_chapter2_status"],
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_lineage": r1["registry_snapshot"],
        "protocol_sha256": join["protocol_sha256"],
        "inputs": {
            "e9_v2_manifest_sha256": sha256(BASELINE / "e9_manifest.json"),
            "r1_v4_audit_sha256": sha256(R1 / "audit.json"),
            "mongo_spark_v4_manifest_sha256": sha256(JOIN / "manifest.json"),
            "active_repair_generation_audit_sha256": sha256(ACTIVE / "audit.json"),
            "t36_runtime_acceptance_sha256": sha256(T36 / "acceptance.json"),
            "risk_query_explain_manifest_sha256": sha256(RISK_EXPLAIN / "manifest.json"),
        },
        "checks": reconciliation_checks,
        "code_sha256": file_hashes,
        "artifact_sha256": artifact_hashes,
    }
    (OUTPUT / "e9_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": manifest["status"], "checks": manifest["checks"], "output": str(OUTPUT.relative_to(ROOT))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
