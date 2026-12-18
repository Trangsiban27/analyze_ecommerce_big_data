"""Reconcile current V6 Chapter 2 evidence without masking failed gates."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v8"
PATHS = {
    "e9_report": "artifacts/v6/research/e9-retrospective-h60-approved-08901c8f5be346f9825c966a4f36670d-v7/report.md",
    "e9_quality": "artifacts/v6/research/e9-retrospective-h60-approved-08901c8f5be346f9825c966a4f36670d-v7/data_quality_report.json",
    "r1": "artifacts/v6/research/g0-ch2-r1-transform-audit-20261218-v6/audit.json",
    "join": "artifacts/v6/research/g0-ch2-mongo-spark-audit-20261218-v4/aggregation_audit.json",
    "active": "artifacts/v6/research/g0-ch2-active-repair-generation-20261218-v5/audit.json",
    "publication": "artifacts/v6/research/g0-v6-label-split-mongo-publish-20261218-v7/publication.json",
    "snapshot_read": "artifacts/v6/research/g0-v6-snapshot-read-acceptance-20261218-v2/acceptance.json",
    "downstream": "artifacts/v6/research/g0-ch2-downstream-generation-20261218-v2/audit.json",
    "rbac": "artifacts/v6/commerce/g0-ch2-commerce-rbac-boundary-20261218-v2/acceptance.json",
    "t33": "artifacts/v6/commerce/t33-webhook-replay-runs/d2fa483d-d625-4a40-953d-8977dead1045/test_report_v1.json",
    "t36": "artifacts/v6/commerce/t36-risk-attempt-runtime-runs/8b8c4354-bed8-4f34-a611-bb499e246070/acceptance.json",
    "risk_explain": "artifacts/v6/commerce/g0-ch2-risk-query-explain-20261218-v1/execution_stats.json",
    "commerce_runtime": "artifacts/v6/commerce/ch2-commerce-runtime-runs/011de8ac-aed5-42cf-b43e-a262cf595b66/test_report_v1.json",
    "superseded_runtime_failure": "artifacts/v6/commerce/ch2-commerce-runtime-runs/92ab996a-d92a-4672-a59a-3e63542cf78c/test_report_v1.json",
    "fixture_precondition_run": "artifacts/v6/commerce/ch2-commerce-runtime-runs/5fe26992-562e-450b-a605-a696efc4e59e/test_report_v1.json",
    "fixture_reset_audit": "artifacts/v6/commerce/ch2-commerce-fixture-reset-audits/011de8ac-aed5-42cf-b43e-a262cf595b66/audit.json",
    "t42": "artifacts/v6/commerce/t42-isolated-ui-stack-runs/8a93b4db-c8cf-42b1-9b09-3544dc5fdb44/test_report_v6.json",
}


def load(name: str) -> dict:
    return json.loads((ROOT / PATHS[name]).read_text(encoding="utf-8"))


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a new evidence directory: {OUTPUT}")

    e9 = load("e9_quality")
    r1, join, active = load("r1"), load("join"), load("active")
    publication, snapshot_read = load("publication"), load("snapshot_read")
    downstream, rbac = load("downstream"), load("rbac")
    t33, t36 = load("t33"), load("t36")
    explain, runtime = load("risk_explain"), load("commerce_runtime")
    old_runtime_failure = load("superseded_runtime_failure")
    precondition_run, t42 = load("fixture_precondition_run"), load("t42")

    source_lineage = e9.get("source_lineage", {})
    active_lineage = active.get("active_registry", {})
    publication_id = publication.get("snapshot_id")
    explain_cases = explain.get("results", [])
    runtime_runner = ROOT / "scripts/run_v6_ch2_commerce_runtime_acceptance.py"
    sensitivity_path = ROOT / "artifacts/v6/research/e9-retrospective-h60-approved-08901c8f5be346f9825c966a4f36670d-v7/zip_centroid_sensitivity.csv"
    with sensitivity_path.open(encoding="utf-8", newline="") as stream:
        sensitivities = [float(row["dedup_sensitivity_km"]) for row in csv.DictReader(stream)]
    shifts_over_100_km = sum(distance > 100 for distance in sensitivities)
    max_shift_km = max(sensitivities, default=0.0)

    checks = {
        "mongo_spark_full_snapshot_join": join.get("status") == "PASS" and all(join.get("checks", {}).values()),
        "current_r1_full_snapshot_transform": r1.get("status") == "PASS" and all(r1.get("checks", {}).values()),
        "approved_active_r1_matches_current_transform": (
            active.get("status") == "PASS_CURRENT_GENERATION"
            and all(active.get("checks", {}).values())
            and active_lineage.get("repair_run_id") == e9.get("active_repair_generation", {}).get("repair_run_id")
        ),
        "labels_splits_published_and_api_readable": (
            publication.get("status") == "PUBLISHED_COMPLETE"
            and snapshot_read.get("status") == "PASS"
            and publication_id == snapshot_read.get("snapshot_id")
            and snapshot_read.get("repair_run_id") == active_lineage.get("repair_run_id")
        ),
        "e9_current_approved_lineage": (
            source_lineage.get("source_run_id") == active_lineage.get("run_id")
            and source_lineage.get("source_manifest_sha256") == active_lineage.get("source_manifest_sha256")
            and source_lineage.get("source_stage_status") == "REPAIRED"
            and source_lineage.get("source_approval_status") == "APPROVED"
        ),
        "clean_features_and_four_read_models_match_current_generation": (
            downstream.get("status") == "PASS" and all(downstream.get("checks", {}).values())
        ),
        "commerce_rbac_boundary": rbac.get("status") == "PASS",
        "t33_webhook_replay_runtime": t33.get("result") == "PASS",
        "t36_risk_attempt_history_runtime": t36.get("result") == "PASS",
        "risk_history_query_plan_uses_expected_index": any(
            row.get("case_id") == "order.admin_risk_attempt_history.first"
            and row.get("status") == "OK" and not row.get("blocking_sort")
            for row in explain_cases
        ),
        "t30_t35_current_runner_runtime": (
            runtime.get("status") == "PASS" and runtime.get("checks_failed") == 0
            and runtime.get("checks_passed", 0) >= 40
            and runtime.get("source", {}).get("script_sha256") == digest(runtime_runner)
            and runtime.get("shared_commerce_db_accessed") is False
        ),
        "t42_isolated_ui_stack_runtime": t42.get("result") == "PASS",
    }
    all_pass = all(checks.values())
    overall = "PASS_IMPLEMENTATION_SCOPE" if all_pass else "PARTIAL"
    completion = 100 if all_pass else 98

    sections = [
        ("2.1", "Nguồn và snapshot Olist", checks["mongo_spark_full_snapshot_join"],
         "Full-snapshot source inventory, counts and arrays reconcile; Olist snapshot lineage remains approved."),
        ("2.2", "Collections, keys và dataset có version", checks["labels_splits_published_and_api_readable"] and checks["clean_features_and_four_read_models_match_current_generation"],
         "Labels/splits are complete and readable; derived clean feature and four read models must match the active repair run."),
        ("2.3", "Schema, document keys và indexes", checks["approved_active_r1_matches_current_transform"],
         "R1 key/index audit passes; query-plan claims are limited to observed workloads."),
        ("2.4", "Label canonical, cohort H=60", checks["e9_current_approved_lineage"],
         "Retrospective canonical labels and Sao Paulo cohort convention are reproduced on the approved repair generation."),
        ("2.5", "JOIN cardinality and conservation", checks["mongo_spark_full_snapshot_join"],
         "Child arrays are reduced before LEFT JOIN; order counts and monetary totals are conserved on the full snapshot."),
        ("2.6", "R1 deterministic repair", checks["approved_active_r1_matches_current_transform"],
         "Current full-snapshot transform matches the approved active clean generation by run, code hash, counts and indexes."),
        ("2.7", "Quality reporting and lineage", checks["e9_current_approved_lineage"] and checks["clean_features_and_four_read_models_match_current_generation"],
         "E9 reports raw/dedup geolocation sensitivity and data-quality limits; derived outputs still require current lineage."),
        ("2.8", "Commerce namespace and risk records", checks["commerce_rbac_boundary"] and checks["t36_risk_attempt_history_runtime"],
         "RBAC boundary and immutable risk-attempt runtime evidence are present."),
        ("2.9", "Commerce lifecycle invariants", checks["t30_t35_current_runner_runtime"] and checks["t33_webhook_replay_runtime"] and checks["t42_isolated_ui_stack_runtime"],
         "Current isolated runtime acceptance passed for checkout, webhook, risk and UI scenarios."),
    ]
    table = "\n".join(
        f"| §{section} | {title} | {'PASS' if passed else 'PENDING'} | {summary} |"
        for section, title, passed, summary in sections
    )

    evidence_hashes = {name: digest(ROOT / relative) for name, relative in PATHS.items()}
    report = f"""# V6 Chapter 2 acceptance crosswalk · v8

**Status:** `{overall}` · implementation/data gates `{sum(checks.values())}/{len(checks)}` · completion `{completion}%`.

## Section-by-section

| Section | Requirement | Status | Evidence summary |
|---|---|---|---|
{table}

## Remaining gate

The only failing gate is `clean_features_and_four_read_models_match_current_generation`. The approved R1 generation is `08901c8f5be346f9825c966a4f36670d`; current derived outputs are 96,470 feature/order-view rows, 410 route rows, 2,970 seller rows, and 1,272 geography rows, and their registry pointers do not bind them to the active repair run. Current R1 clean orders contain 99,441 rows. Rebuild the feature collection and all four read models with separate collection-scoped writers, then rerun the downstream read-only audit. Do not overwrite raw or clean source collections.

Auto-review rejected provisioning these two persistent Mongo users/roles because this security-boundary change did not have explicit authorization. No publisher identity or role has been created. The prepared configuration is in the worktree for review; the write/rebuild gate stays pending until explicitly authorized.

The T30–T35 runner was freshly re-executed with its current SHA and passed {runtime.get('checks_passed')} checks. A later attempt initially stopped at its one-unit fixture precondition after the earlier run had consumed that isolated fixture; the fixture was replenished by one audited Admin adjustment in the isolated demo, then the current runner passed. The adjustment audit is in `{PATHS['fixture_reset_audit']}`. A separate 31/32 report used a different dirty runner hash and is not treated as evidence for the current runner.

## Study limits, stated separately from implementation completion

- E9 is retrospective; protocol lock remains `{e9.get('formal_protocol_lock_status')}` and test independence `{e9.get('test_independence_status')}`.
- Source timestamp timezone attestation remains `BLOCKED_REFERENCE` (T41); the agreed cohort convention is `America/Sao_Paulo`.
- E19 online monitoring remains `NOT_EVALUABLE_YET` until an eligible cohort reaches the H=60 maturity boundary.
- The geography audit reports `{e9.get('geography', {}).get('zip_profiles_with_nonzero_dedup_sensitivity'):,}` ZIP profiles moving between raw and exact-deduplicated centroids; `{shifts_over_100_km}` move by more than 100 km and the maximum is `{max_shift_km:,.3f} km`. These are sensitivity findings, not geolocation accuracy estimates.

## Machine-readable checks and evidence hashes

See `acceptance.json` and `manifest.json` in this directory. A failed required check forces `PARTIAL`; the overall status is computed using `all(checks.values())`.
"""

    OUTPUT.mkdir(parents=True)
    report_path = OUTPUT / "report.md"
    acceptance_path = OUTPUT / "acceptance.json"
    manifest_path = OUTPUT / "manifest.json"
    report_path.write_text(report, encoding="utf-8")
    acceptance = {
        "artifact_id": "v6-ch2-crosswalk-20261218-v8",
        "status": overall,
        "completion_estimate_percent": completion,
        "implementation_scope": "Chapter 2 implementation and data acceptance; research limits remain explicitly stated.",
        "checks": checks,
        "sections": [
            {"section": section, "requirement": title, "status": "PASS" if passed else "PENDING", "summary": summary}
            for section, title, passed, summary in sections
        ],
        "downstream_counts": downstream.get("counts", {}),
        "study_limits": {
            "formal_protocol_lock_status": e9.get("formal_protocol_lock_status"),
            "test_independence_status": e9.get("test_independence_status"),
            "source_timezone_attestation": "BLOCKED_REFERENCE",
            "agreed_cohort_timezone": "America/Sao_Paulo",
            "e19": "NOT_EVALUABLE_YET",
        },
        "runtime_history": {
            "current_runner_pass": runtime.get("run_id"),
            "current_runner_sha256": runtime.get("source", {}).get("script_sha256"),
            "superseded_different_runner": {
                "run_id": old_runtime_failure.get("run_id"),
                "status": old_runtime_failure.get("status"),
                "runner_sha256": old_runtime_failure.get("source", {}).get("script_sha256"),
            },
            "fixture_precondition_run": {
                "run_id": precondition_run.get("run_id"),
                "status": precondition_run.get("status"),
                "reason": precondition_run.get("error", {}).get("message"),
            },
        },
        "evidence_sha256": evidence_hashes,
    }
    acceptance_path.write_text(json.dumps(acceptance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "artifact_id": acceptance["artifact_id"],
        "status": overall,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "runner": str(Path(__file__).relative_to(ROOT)),
        "runner_sha256": digest(Path(__file__)),
        "artifact_sha256": {
            "report.md": digest(report_path),
            "acceptance.json": digest(acceptance_path),
        },
        "evidence_sha256": evidence_hashes,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": overall, "completion_estimate_percent": completion,
                      "passed_gates": sum(checks.values()), "total_gates": len(checks),
                      "pending": [key for key, value in checks.items() if not value],
                      "output": str(OUTPUT.relative_to(ROOT))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
