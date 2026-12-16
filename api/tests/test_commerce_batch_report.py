from __future__ import annotations

import json
from pathlib import Path
import sys

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.services.analytics_service import list_commerce_batch_report


R_OUTPUTS = (
    "commerce_kpi_by_month.csv",
    "commerce_feature_coverage_by_month.csv",
    "commerce_feature_drift_by_month.csv",
    "commerce_score_operations_by_month.csv",
    "commerce_review_delay_by_month.csv",
    "commerce_kpi_by_input_kind.csv",
    "r_report_status.txt",
    "r_sessionInfo.txt",
)


def make_run(root: Path) -> Path:
    run_dir = root / "20261216T000000Z-t41fixture"
    run_dir.mkdir()
    (run_dir / "run_manifest.json").write_text(json.dumps({
        "run_id": run_dir.name,
        "generated_at": "2026-12-16T00:00:00+00:00",
        "cohort_month_timezone": "America/Sao_Paulo",
        "reference_baseline": {
            "reference_id": "G0_H60_TRAIN_S_A_DISTRIBUTION_V3",
            "status": "DRAFT_REFERENCE",
            "sha256": "a" * 64,
            "source_lineage": {
                "source_run_id": "olist-run-001",
                "source_data_version": "olist-2016-2018-v1",
                "source_manifest_sha256": "c" * 64,
                "source_scope": "RAW_DATASET",
                "source_stage_status": "RAW_READY",
                "source_approval_status": "APPROVED",
            },
        },
        "drift_protocol": {
            "version": "E19_COMMERCE_DRIFT_V3",
            "status": "PRE_REGISTERED_DESCRIPTIVE_ONLY",
            "cohort_month_timezone": "America/Sao_Paulo",
            "minimum_complete_cohort_n": 500,
            "approved_input_kinds": ["COMMERCE_DEMO"],
            "approval_record": {
                "approval_id": "review-1",
                "reviewed_at": "2026-12-16T08:00:00+07:00",
                "sha256": "b" * 64,
                "reference_sha256": "a" * 64,
                "protocol_version": "E19_COMMERCE_DRIFT_V3",
                "cohort_month_timezone": "America/Sao_Paulo",
                "internal_note": "must not be exposed",
            },
        },
    }), encoding="utf-8")
    (run_dir / "risk_coverage.json").write_text(json.dumps({
        "commerce_placed_orders": 0,
        "assessed_orders": 0,
        "unassessed_orders": 0,
        "experimental_scored_orders": 0,
        "unavailable_orders": 0,
        "score_coverage": None,
        "evidence_counts": {},
        "scope_input_kind": "COMMERCE_DEMO",
        "by_input_kind": [{
            "input_kind": "SIMULATED_INPUT",
            "commerce_placed_orders": 10,
            "assessed_orders": 10,
            "experimental_scored_orders": 10,
            "evidence_counts": {"TECHNICAL_FIXTURE": 10},
        }],
    }), encoding="utf-8")
    (run_dir / "label_maturity.json").write_text(json.dumps({
        "as_of": "2026-12-16T00:00:00+00:00",
        "horizon_days": 60,
        "scope_input_kind": "COMMERCE_DEMO",
        "commerce_placed_orders": 0,
        "matured_orders": 0,
        "eligible_review_labels": 0,
        "matured_without_eligible_review": 0,
        "not_yet_matured_orders": 0,
        "excluded_technical_fixture_labels": 0,
        "by_input_kind": [{
            "input_kind": "SIMULATED_INPUT",
            "commerce_placed_orders": 10,
            "matured_orders": 10,
            "eligible_review_labels": 0,
            "excluded_technical_fixture_labels": 10,
        }],
    }), encoding="utf-8")
    (run_dir / R_OUTPUTS[0]).write_text(
        "period,input_kind,metric,numerator,denominator,rate,interpretation\n"
        "2026-12,SIMULATED_INPUT,reviewed_per_placed,0,10,0,DESCRIPTIVE_PER_ORDER\n",
        encoding="utf-8",
    )
    return run_dir


def test_incomplete_r_run_does_not_expose_partial_r_tables(tmp_path):
    run_dir = make_run(tmp_path)
    (run_dir / "r_complete.txt").write_text(
        "status=COMPLETE\nrun_id=stale-run\n"
        + "".join(f"output={filename}\n" for filename in R_OUTPUTS),
        encoding="utf-8",
    )

    report = list_commerce_batch_report(tmp_path)

    assert report["available"] is True
    assert report["r_report_available"] is False
    assert report["monthly_kpis"] == []
    assert report["feature_drift_by_month"] == []
    assert report["online_quality_status"] == "NOT_EVALUABLE_YET"
    assert report["drift_protocol"]["reference_status"] == "DRAFT_REFERENCE"
    assert report["drift_protocol"]["reference_sha256"] == "a" * 64
    assert report["drift_protocol"]["reference_provenance_status"] == "APPROVED"
    assert report["drift_protocol"]["approved_input_kinds"] == ["COMMERCE_DEMO"]
    assert report["drift_protocol"]["approval_record"] == {
        "approval_id": "review-1",
        "reviewed_at": "2026-12-16T08:00:00+07:00",
        "sha256": "b" * 64,
        "reference_sha256": "a" * 64,
        "protocol_version": "E19_COMMERCE_DRIFT_V3",
        "cohort_month_timezone": "America/Sao_Paulo",
    }
    assert report["drift_protocol"]["reference_source_lineage"]["source_approval_status"] == "APPROVED"
    assert report["risk_coverage"]["by_input_kind"][0]["input_kind"] == "SIMULATED_INPUT"
    assert report["label_maturity"]["by_input_kind"][0]["eligible_review_labels"] == 0
    assert "order_id" not in json.dumps(report)
    assert "internal_note" not in json.dumps(report)
    assert (run_dir / "r_complete.txt").is_file()


def test_complete_r_marker_exposes_allowlisted_aggregates_and_source_scope(tmp_path):
    run_dir = make_run(tmp_path)
    for filename in R_OUTPUTS[1:]:
        (run_dir / filename).write_text("header\n", encoding="utf-8")
    (run_dir / "r_complete.txt").write_text(
        "status=COMPLETE\n"
        f"run_id={run_dir.name}\n"
        "protocol_version=E19_COMMERCE_DRIFT_V3\n"
        "cohort_month_timezone=America/Sao_Paulo\n"
        + "".join(f"output={filename}\n" for filename in R_OUTPUTS),
        encoding="utf-8",
    )

    report = list_commerce_batch_report(tmp_path)

    assert report["r_report_available"] is True
    assert report["monthly_kpis"] == [{
        "period": "2026-12",
        "input_kind": "SIMULATED_INPUT",
        "metric": "reviewed_per_placed",
        "numerator": 0,
        "denominator": 10,
        "rate": 0.0,
        "interpretation": "DESCRIPTIVE_PER_ORDER",
    }]
    assert report["risk_coverage"]["scope_input_kind"] == "COMMERCE_DEMO"
    assert report["label_maturity"]["by_input_kind"][0]["input_kind"] == "SIMULATED_INPUT"
    assert report["online_quality_status"] == "NOT_EVALUABLE_YET"
    assert report["drift_protocol"]["minimum_complete_cohort_n"] == 500
    assert "AP" not in json.dumps(report)
    assert "Brier" not in json.dumps(report)
