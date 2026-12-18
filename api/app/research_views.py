"""Field allowlists for research artifacts exposed by the API."""

from __future__ import annotations

import math
from typing import Any


SOURCE_LINEAGE_FIELDS = (
    "source_run_id",
    "source_data_version",
    "source_manifest_sha256",
    "source_scope",
    "source_stage_status",
    "source_approval_status",
)

SHAP_ORDER_PROJECTION = {
    "_id": 0,
    "model_id": 1,
    "model_family": 1,
    "scenario": 1,
    "target": 1,
    "variant": 1,
    "shap_space": 1,
    "bundle_hash": 1,
    "feature_version": 1,
    "data_version": 1,
    "base_value": 1,
    "raw_output": 1,
    "risk_score": 1,
    "threshold": 1,
    "alert": 1,
    "contributions": 1,
}

V6_LINEAGE_PROJECTION = {
    **{f"source_lineage.{field}": 1 for field in SOURCE_LINEAGE_FIELDS},
    "snapshot_id": 1,
    "run_id": 1,
    "source_run_id": 1,
    "source_data_version": 1,
    "source_manifest_sha256": 1,
    "source_scope": 1,
    "source_stage_status": 1,
    "source_approval_status": 1,
    "data_version": 1,
    "protocol_id": 1,
    "protocol_version": 1,
    "label_version": 1,
    "split_version": 1,
    "feature_version": 1,
    "repair_run_id": 1,
    "pipeline_sha256": 1,
}

V6_CANONICAL_LABEL_FIELDS = (
    "review_id_selected",
    "review_creation_date",
    "review_answer_timestamp",
    "label_available_at",
    "review_score",
    "label_main",
    "label_sens",
)
V6_SPLIT_FIELDS = (
    "split",
    "scenario",
    "horizon_days",
    "t_eval",
    "followup_end",
    "matured",
    "disposition",
    "eligible_b",
    "late_review_observed",
)
V6_QC_SUMMARY_FIELDS = (
    "n_source_rows",
    "n_unique_orders",
    "n_orders_with_multiple_reviews",
    "n_shared_review_ids",
    "n_rows_filtered",
    "n_missing_review_creation_date",
    "n_missing_review_answer_timestamp",
    "n_invalid_review_timing",
    "n_payment_mismatch",
    "n_unmatched_zip",
    "valid_geolocation_order_pct",
    "n_eligible_a",
    "n_eligible_b",
    "n_candidate",
    "n_matured",
    "n_labeled",
    "n_positive",
    "n_negative",
    "n_right_censored",
    "n_delivery_unobserved_at_eval",
    "n_delivered_after_h",
    "n_missing_review_in_h",
    "coverage_of_matured",
)
V6_QC_DISPOSITION_FIELDS = (
    "RIGHT_CENSORED",
    "DELIVERY_UNOBSERVED_AT_EVAL",
    "DELIVERED_AFTER_H",
    "NOT_DELIVERED_IN_H",
    "MISSING_REVIEW_IN_H",
    "S_A",
    "S_B",
)
V6_QC_SPLITS = ("train", "val_tune", "val_calibrate", "test")
V6_QC_LABEL_COUNT_FIELDS = ("positive", "negative", "unlabeled", "total")
V6_QC_MISSING_RATE_FIELDS = (
    "review_creation_date",
    "review_answer_timestamp",
    "delivery_timestamp",
    "geolocation",
    "product_category",
)

V6_QC_SUMMARY_PROJECTION = {
    **{f"summary.{field}": 1 for field in V6_QC_SUMMARY_FIELDS},
    **{
        f"summary.disposition_counts.{field}": 1
        for field in V6_QC_DISPOSITION_FIELDS
    },
    **{
        f"summary.label_main_by_split.{split}.{field}": 1
        for split in V6_QC_SPLITS
        for field in V6_QC_LABEL_COUNT_FIELDS
    },
    **{
        f"summary.missing_rates.{field}": 1
        for field in V6_QC_MISSING_RATE_FIELDS
    },
}

EXPERIMENT_FIELDS = (
    "run_id", "model_name", "model_family", "scenario", "target", "variant",
    "split_mode", "ablation_drop", "seed", "data_version", "n_train", "n_val",
    "n_test", "feature_count", "threshold_metric", "threshold", "train_seconds",
    "ap_low", "f1_low", "precision_low", "recall_low", "roc_auc",
    "balanced_accuracy", "macro_f1", "brier", "prevalence", "executed_at",
)

RESEARCH_MONGO_PROJECTIONS: dict[str, dict[str, int]] = {
    "v6_labels": {
        "_id": 0,
        **V6_LINEAGE_PROJECTION,
        "order_id": 1,
        **{field: 1 for field in V6_CANONICAL_LABEL_FIELDS},
        "horizon_days": 1,
        "t_eval": 1,
    },
    "v6_split_membership": {
        "_id": 0,
        **V6_LINEAGE_PROJECTION,
        "order_id": 1,
        **{field: 1 for field in V6_CANONICAL_LABEL_FIELDS},
        **{field: 1 for field in V6_SPLIT_FIELDS},
    },
    "v6_quality_reports": {
        "_id": 0,
        **V6_LINEAGE_PROJECTION,
        "report_id": 1,
        "report_type": 1,
        "generated_at": 1,
        "status": 1,
        "horizon_days": 1,
        "t_observation_end": 1,
        **V6_QC_SUMMARY_PROJECTION,
    },
    "experiment_results": {
        "_id": 0,
        **{field: 1 for field in EXPERIMENT_FIELDS},
        **{f"source_lineage.{field}": 1 for field in SOURCE_LINEAGE_FIELDS},
        "feature_run_id": 1,
        "repair_run_id": 1,
        "pr_curve.recall": 1,
        "pr_curve.precision": 1,
    },
    # `samples` is intentionally absent: beeswarm rows contain order IDs and
    # order-level values. Nested output is still passed through the sanitizer.
    "shap_summary": {
        "_id": 0,
        "doc_type": 1,
        "model_id": 1,
        "model_family": 1,
        "shap_space": 1,
        "scenario": 1,
        "target": 1,
        "variant": 1,
        "n_test": 1,
        "n_train": 1,
        "n_val": 1,
        "generated_at": 1,
        "threshold": 1,
        "base_value": 1,
        "additivity": 1,
        "features": 1,
        "feature_keys": 1,
        **{f"source_lineage.{field}": 1 for field in SOURCE_LINEAGE_FIELDS},
        "groups.TP.count": 1,
        "groups.TP.share": 1,
        "groups.TP.mean_risk_score": 1,
        "groups.TP.top_features": 1,
        "groups.FP.count": 1,
        "groups.FP.share": 1,
        "groups.FP.mean_risk_score": 1,
        "groups.FP.top_features": 1,
        "groups.FN.count": 1,
        "groups.FN.share": 1,
        "groups.FN.mean_risk_score": 1,
        "groups.FN.top_features": 1,
        "groups.TN.count": 1,
        "groups.TN.share": 1,
        "groups.TN.mean_risk_score": 1,
        "groups.TN.top_features": 1,
        "spark_elapsed_seconds": 1,
        "sequential_elapsed_seconds": 1,
        "speedup": 1,
        "spark_partitions": 1,
        "spark_rows_per_sec": 1,
        "sequential_estimated_full_seconds": 1,
        "additivity_verified": 1,
        "max_raw_error": 1,
        "max_prob_error": 1,
        "shap_source": 1,
        "shap_eval_sample_size": 1,
        "eval_seconds": 1,
        "h6_r_logit_alignment.per_feature": 1,
        "permutation_importance.rankings": 1,
        "e11_summary": 1,
    },
    "mapreduce_benchmarks": {
        "_id": 0,
        **{f"source_lineage.{field}": 1 for field in SOURCE_LINEAGE_FIELDS},
        "feature_run_id": 1,
        "repair_run_id": 1,
        "kind": 1,
        "job": 1,
        "engine": 1,
        "scale": 1,
        "workers": 1,
        "elapsed_ms": 1,
        "peak_memory_mb": 1,
        "speedup_vs_mr_py": 1,
        "memory_metric": 1,
        "hypothesis": 1,
        "generated_at": 1,
        "parity_all_passed": 1,
        "max_float_diff": 1,
        "max_int_diff": 1,
        "h8_conclusion": 1,
        "engine_summary": 1,
        "comparison_matrix": 1,
    },
    "mapreduce_results": {
        "_id": 0,
        **{f"source_lineage.{field}": 1 for field in SOURCE_LINEAGE_FIELDS},
        "feature_run_id": 1,
        "repair_run_id": 1,
        "job": 1,
        "title": 1,
        "stats": 1,
        "top_routes_by_volume": 1,
        "distinctive_complaint_words": 1,
        "top_category_months_by_low_rate": 1,
        "parity.passed": 1,
        "parity.float_tol": 1,
        "parity.max_int_diff": 1,
        "parity.max_float_diff": 1,
        "generated_at": 1,
        "all_passed": 1,
        "float_tol": 1,
        "max_int_diff": 1,
        "max_float_diff": 1,
    },
    "week7_experiments": {
        "_id": 0,
        **{f"source_lineage.{field}": 1 for field in SOURCE_LINEAGE_FIELDS},
        "feature_run_id": 1,
        "repair_run_id": 1,
        "generated_at": 1,
        "elapsed_seconds": 1,
        "scenario_reference": 1,
        "e3_ablation": 1,
        "e4_leakage_demo": 1,
        "e6_m1_and_literature": 1,
        "e7_threshold_calibration": 1,
    },
    "pipeline_benchmarks": {
        "_id": 0,
        **{f"source_lineage.{field}": 1 for field in SOURCE_LINEAGE_FIELDS},
        "feature_run_id": 1,
        "repair_run_id": 1,
        "experiment": 1,
        "hypothesis": 1,
        "generated_at": 1,
        "elapsed_seconds": 1,
        "base_rows": 1,
        "scales": 1,
        "repeats": 1,
        "summary": 1,
        "runs": 1,
    },
    "api_benchmarks": {
        "_id": 0,
        "experiment": 1,
        "hypothesis": 1,
        "generated_at": 1,
        "elapsed_seconds": 1,
        "user_levels": 1,
        "requests_multiplier": 1,
        "summary": 1,
        "runs": 1,
    },
    "agg_sellers": {
        "_id": 0,
        "seller_id": 1,
        "seller_state": 1,
        "seller_city": 1,
        "order_count": 1,
        "item_count": 1,
        "gross_revenue": 1,
        "avg_review_score": 1,
        "low_rating_rate_pct": 1,
        "late_rate_pct": 1,
        "avg_delivery_days": 1,
    },
    "route_matrix": {
        "_id": 0,
        "seller_state": 1,
        "customer_state": 1,
        "order_count": 1,
        "avg_delivery_days": 1,
        "late_rate_pct": 1,
        "low_rating_rate_pct": 1,
    },
    "geo_grid": {
        "_id": 0,
        "lat_bin": 1,
        "lng_bin": 1,
        "lat_center": 1,
        "lng_center": 1,
        "dominant_state": 1,
        "order_count": 1,
        "total_price": 1,
        "total_revenue": 1,
        "avg_review_score": 1,
        "low_rating_rate_pct": 1,
        "late_rate_pct": 1,
        "avg_delivery_days": 1,
    },
}


def _pick(value: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return {field: value[field] for field in fields if field in value}


def _pick_rows(value: Any, fields: tuple[str, ...]) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [row for item in value if (row := _pick(item, fields))]


def _safe_lineage(value: Any) -> dict[str, Any]:
    return _pick(value, SOURCE_LINEAGE_FIELDS)


def _safe_v6_metadata(document: dict[str, Any]) -> dict[str, Any]:
    metadata_fields = (
        "snapshot_id", "run_id", "source_run_id", "source_data_version", "source_manifest_sha256",
        "source_scope", "source_stage_status", "source_approval_status", "data_version",
        "protocol_id", "protocol_version", "protocol_sha256", "evaluation_run_id",
        "label_version", "label_policy_version", "split_version", "H_primary_days",
        "feature_version", "repair_run_id", "pipeline_sha256",
    )
    result = {
        field: document[field]
        for field in metadata_fields
        if field in document and isinstance(document[field], str)
    }
    lineage = document.get("source_lineage")
    if isinstance(lineage, dict):
        safe_lineage = {
            field: lineage[field]
            for field in SOURCE_LINEAGE_FIELDS
            if field in lineage and isinstance(lineage[field], str)
        }
        if safe_lineage:
            result["source_lineage"] = safe_lineage
    return result


def _safe_numeric_fields(value: Any, fields: tuple[str, ...]) -> dict[str, int | float]:
    if not isinstance(value, dict):
        return {}
    return {
        field: value[field]
        for field in fields
        if isinstance(value.get(field), (int, float))
        and not isinstance(value[field], bool)
        and (type(value[field]) is int or math.isfinite(value[field]))
    }


def _safe_v6_fields(document: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    string_fields = {
        "review_id_selected", "review_creation_date", "review_answer_timestamp",
        "label_available_at", "split", "scenario", "t_eval", "followup_end", "disposition",
    }
    bool_fields = {"matured", "eligible_b", "late_review_observed"}
    result: dict[str, Any] = {}
    for field in fields:
        if field not in document:
            continue
        value = document[field]
        if field in string_fields and isinstance(value, str):
            result[field] = value
        elif field in bool_fields and isinstance(value, bool):
            result[field] = value
        elif field == "review_score" and type(value) is int and 1 <= value <= 5:
            result[field] = value
        elif field in {"label_main", "label_sens"} and (value is None or (type(value) is int and value in (0, 1))):
            result[field] = value
        elif field == "horizon_days" and type(value) is int and value > 0:
            result[field] = value
    return result


def sanitize_v6_label(document: Any) -> dict[str, Any] | None:
    if not isinstance(document, dict) or not isinstance(document.get("order_id"), str):
        return None
    result = {"order_id": document["order_id"], **_safe_v6_metadata(document)}
    result.update(_safe_v6_fields(document, V6_CANONICAL_LABEL_FIELDS + ("horizon_days", "t_eval")))
    return result


def sanitize_v6_split_membership(document: Any) -> dict[str, Any] | None:
    if not isinstance(document, dict) or not isinstance(document.get("order_id"), str):
        return None
    result = {"order_id": document["order_id"], **_safe_v6_metadata(document)}
    result.update(_safe_v6_fields(document, V6_CANONICAL_LABEL_FIELDS + V6_SPLIT_FIELDS))
    return result


def sanitize_v6_quality_report(document: Any) -> dict[str, Any] | None:
    if not isinstance(document, dict):
        return None
    fields = (
        "report_id", "report_type", "generated_at", "status", "horizon_days",
        "t_observation_end",
    )
    result = {**_safe_v6_metadata(document)}
    result.update({
        field: document[field]
        for field in fields
        if field in document and isinstance(document[field], (str, int, float, bool))
    })
    raw_summary = document.get("summary")
    summary = _safe_numeric_fields(raw_summary, V6_QC_SUMMARY_FIELDS)
    if isinstance(raw_summary, dict):
        disposition_counts = _safe_numeric_fields(
            raw_summary.get("disposition_counts"), V6_QC_DISPOSITION_FIELDS
        )
        if disposition_counts:
            summary["disposition_counts"] = disposition_counts
        raw_labels = raw_summary.get("label_main_by_split")
        if isinstance(raw_labels, dict):
            label_counts = {
                split: safe_counts
                for split in V6_QC_SPLITS
                if (safe_counts := _safe_numeric_fields(
                    raw_labels.get(split), V6_QC_LABEL_COUNT_FIELDS
                ))
            }
            if label_counts:
                summary["label_main_by_split"] = label_counts
        missing_rates = _safe_numeric_fields(
            raw_summary.get("missing_rates"), V6_QC_MISSING_RATE_FIELDS
        )
        if missing_rates:
            summary["missing_rates"] = missing_rates
    if summary:
        result["summary"] = summary
    return result or None


def sanitize_experiment(document: Any) -> dict[str, Any] | None:
    if not isinstance(document, dict):
        return None
    if document.get("kind") == "pairwise_comparisons":
        comparisons = []
        raw_comparisons = document.get("comparisons")
        if not isinstance(raw_comparisons, list):
            raw_comparisons = []
        for comparison in raw_comparisons:
            if not isinstance(comparison, dict):
                continue
            row = _pick(comparison, ("context", "model_a", "model_b", "n_common_test"))
            for field in ("bootstrap_ap_low", "bootstrap_f1_low"):
                stats = _pick(
                    comparison.get(field),
                    ("metric", "metric_a", "metric_b", "diff", "ci_lower", "ci_upper",
                     "std_error", "p_value", "n_bootstrap", "confidence", "n_test"),
                )
                if stats:
                    row[field] = stats
            mcnemar = _pick(
                comparison.get("mcnemar"),
                ("statistic", "p_value", "method", "n11", "n10", "n01", "n00", "discordant"),
            )
            if mcnemar:
                row["mcnemar"] = mcnemar
            comparisons.append(row)
        return {"kind": "pairwise_comparisons", "comparisons": comparisons}

    result = _pick(document, EXPERIMENT_FIELDS)
    lineage = _safe_lineage(document.get("source_lineage"))
    if lineage:
        result["source_lineage"] = lineage
    if isinstance(document.get("pr_curve"), list):
        result["pr_curve"] = _pick_rows(document["pr_curve"], ("recall", "precision"))
    return result or None


XAI_META_FIELDS = (
    "doc_type", "model_id", "model_family", "shap_space", "scenario", "target",
    "variant", "n_test", "generated_at",
)
FEATURE_FIELDS = ("rank", "feature", "label", "mean_abs_shap", "mean_shap")
E11_SUMMARY_FIELDS = (
    "h6_top5_overlap_max", "h6_top5_overlap_mean", "h6_spearman_rho_max",
    "h6_spearman_rho_mean", "h6_passed", "h7_xgb_min_spearman_rho",
    "h7_xgb_mean_spearman_rho", "h7_xgb_passed", "h7_rf_vs_xgb_spearman_rho",
    "h7_rf_vs_xgb_passed", "perm_vs_shap_spearman_rho", "perm_vs_shap_top5_overlap",
)
SHAP_DEPENDENCE_MIN_GROUP_SIZE = 20
SHAP_DEPENDENCE_MAX_GROUPS = 20
SHAP_DEPENDENCE_FEATURE_LABELS = {
    "item_count": "Số mặt hàng",
    "seller_count": "Số người bán",
    "total_price": "Tổng tiền hàng (BRL)",
    "total_freight": "Tổng phí vận chuyển (BRL)",
    "freight_ratio": "Tỷ lệ phí ship / giá hàng",
    "max_distance_km": "Khoảng cách vận chuyển (km)",
    "est_days": "Số ngày giao dự kiến",
    "same_state_flag": "Giao cùng bang",
    "max_installments": "Số kỳ trả góp tối đa",
    "delivery_days": "Số ngày giao thực tế",
    "delay_days": "Số ngày trễ hạn",
    "is_late": "Cờ giao trễ",
}


def _aggregate_shap_dependence_points(value: Any) -> list[dict[str, float]]:
    if not isinstance(value, list):
        return []
    numeric_rows: list[tuple[float, float]] = []
    for row in value[:2_000]:
        if not isinstance(row, dict):
            continue
        try:
            x_value = float(row["x"])
            shap_value = float(row["shap"])
        except (KeyError, TypeError, ValueError):
            continue
        if math.isfinite(x_value) and math.isfinite(shap_value):
            numeric_rows.append((x_value, shap_value))

    if len(numeric_rows) < SHAP_DEPENDENCE_MIN_GROUP_SIZE:
        return []
    numeric_rows.sort(key=lambda row: row[0])
    group_size = max(
        SHAP_DEPENDENCE_MIN_GROUP_SIZE,
        math.ceil(len(numeric_rows) / SHAP_DEPENDENCE_MAX_GROUPS),
    )
    aggregated: list[dict[str, float]] = []
    for start in range(0, len(numeric_rows), group_size):
        group = numeric_rows[start : start + group_size]
        if len(group) < SHAP_DEPENDENCE_MIN_GROUP_SIZE:
            continue
        aggregated.append(
            {
                "x": round(sum(row[0] for row in group) / len(group), 2),
                "shap": round(sum(row[1] for row in group) / len(group), 4),
            }
        )
    return aggregated


def sanitize_xai_document(document: Any) -> dict[str, Any] | None:
    if not isinstance(document, dict):
        return None
    doc_type = document.get("doc_type")
    if doc_type == "beeswarm_sample":
        return None

    result = _pick(document, XAI_META_FIELDS)
    lineage = _safe_lineage(document.get("source_lineage"))
    if lineage:
        result["source_lineage"] = lineage
    if doc_type == "global_importance":
        result.update(_pick(document, ("threshold", "base_value")))
        result["additivity"] = _pick(document.get("additivity"), ("verified", "max_raw_error"))
        result["features"] = _pick_rows(document.get("features"), FEATURE_FIELDS)
    elif doc_type == "dependence":
        result["minimum_group_size"] = SHAP_DEPENDENCE_MIN_GROUP_SIZE
        features: dict[str, Any] = {}
        raw_features = document.get("features")
        if isinstance(raw_features, dict):
            for key, value in raw_features.items():
                if key not in SHAP_DEPENDENCE_FEATURE_LABELS or not isinstance(value, dict):
                    continue
                points = _aggregate_shap_dependence_points(value.get("points"))
                if points:
                    features[key] = {
                        "feature": key,
                        "label": SHAP_DEPENDENCE_FEATURE_LABELS[key],
                        "group_count": len(points),
                        "points": points,
                    }
        raw_feature_keys = document.get("feature_keys")
        feature_order = raw_feature_keys if isinstance(raw_feature_keys, list) else list(features)
        feature_keys = [key for key in feature_order if isinstance(key, str) and key in features]
        result["feature_keys"] = feature_keys
        result["max_groups_per_feature"] = SHAP_DEPENDENCE_MAX_GROUPS
        result["features"] = features
    elif doc_type == "outcome_groups":
        result["threshold"] = document.get("threshold")
        groups: dict[str, Any] = {}
        raw_groups = document.get("groups")
        if isinstance(raw_groups, dict):
            for key in ("TP", "FP", "FN", "TN"):
                group = raw_groups.get(key)
                if not isinstance(group, dict):
                    continue
                groups[key] = _pick(group, ("count", "share", "mean_risk_score"))
                groups[key]["top_features"] = _pick_rows(group.get("top_features"), FEATURE_FIELDS)
        result["groups"] = groups
    elif doc_type == "timing_benchmark":
        result.update(
            _pick(
                document,
                ("speedup", "spark_elapsed_seconds", "sequential_elapsed_seconds", "n_test"),
            )
        )
    elif doc_type == "validation_e11":
        result.update(_pick(document, ("n_train", "n_val", "shap_eval_sample_size", "eval_seconds")))
        result["e11_summary"] = _pick(document.get("e11_summary"), E11_SUMMARY_FIELDS)
        h6 = document.get("h6_r_logit_alignment")
        per_feature = h6.get("per_feature") if isinstance(h6, dict) else None
        result["h6_r_logit_alignment"] = {
            "per_feature": _pick_rows(
                per_feature,
                ("feature", "label", "shap_rank", "mean_abs_shap", "r_max_rank",
                 "strongest_odds_ratio", "strongest_r_term"),
            )
        }
        permutation = document.get("permutation_importance")
        rankings = permutation.get("rankings") if isinstance(permutation, dict) else None
        result["permutation_importance"] = {
            "rankings": _pick_rows(rankings, ("feature", "label", "perm_rank", "importance_mean"))
        }
    else:
        return None
    return result


MR_ENGINE_FIELDS = (
    "runs", "mean_elapsed_ms", "mean_speedup_vs_mr_py", "max_speedup_vs_mr_py",
    "max_worker_mean_speedup", "mean_peak_memory_mb", "max_peak_memory_mb",
)
MR_MATRIX_FIELDS = (
    "job", "scale", "mr_py_ms", "mr_mp_w4_ms", "mr_mp_w4_speedup",
    "mr_rdd_w4_ms", "mr_rdd_w4_speedup", "df_w4_ms", "df_w4_speedup",
)
MR_PARITY_FIELDS = ("passed", "float_tol", "max_int_diff", "max_float_diff")


def _sanitize_mapreduce_parity(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    result = _pick(value, MR_PARITY_FIELDS)
    if value.get("job") == "PARITY":
        result.update(_pick(value, ("all_passed", "generated_at")))
    jobs = value.get("jobs")
    if isinstance(jobs, dict):
        result["jobs"] = {str(key): _pick(item, MR_PARITY_FIELDS) for key, item in jobs.items() if isinstance(item, dict)}
    return result or None


def _sanitize_mapreduce_job(document: dict[str, Any]) -> dict[str, Any] | None:
    job = document.get("job")
    if job == "PARITY":
        return {"job": "PARITY", **(_sanitize_mapreduce_parity(document) or {})}
    if job not in {"J1", "J2", "J3", "J4"}:
        return None

    result = _pick(document, ("job", "title"))
    stats = document.get("stats")
    if job == "J1":
        result["stats"] = _pick(stats, ("raw_rows", "dedup_in_bounds_rows", "unique_zip_prefixes"))
    elif job == "J2":
        result["stats"] = _pick(
            stats,
            ("total_orders", "total_reviewed", "total_routes", "overall_avg_delivery_days",
             "overall_late_rate_pct", "overall_low_rate_pct"),
        )
        result["top_routes_by_volume"] = _pick_rows(
            document.get("top_routes_by_volume"),
            ("seller_state", "customer_state", "order_count", "avg_delivery_days", "late_rate_pct", "low_rate_pct"),
        )
    elif job == "J3":
        safe_stats = _pick(stats, ("total_orders", "unique_group_word_pairs"))
        groups = stats.get("counts_by_rating_group") if isinstance(stats, dict) else None
        if isinstance(groups, dict):
            safe_stats["counts_by_rating_group"] = {
                key: _pick(groups.get(key), ("unique_words", "total_tokens"))
                for key in ("low_1_2", "mid_3", "high_4_5")
                if isinstance(groups.get(key), dict)
            }
        result["stats"] = safe_stats
        result["distinctive_complaint_words"] = _pick_rows(
            document.get("distinctive_complaint_words"),
            ("word", "low_1_2_count", "high_4_5_count", "low_vs_high_share_ratio"),
        )
    else:
        result["stats"] = _pick(
            stats, ("total_orders", "total_category_months", "unique_categories", "unique_months")
        )
        result["top_category_months_by_low_rate"] = _pick_rows(
            document.get("top_category_months_by_low_rate"),
            ("most_expensive_item_category", "order_year_month", "order_count", "reviewed_count", "low_rate_pct"),
        )
    parity = _sanitize_mapreduce_parity(document.get("parity"))
    if parity:
        result["parity"] = parity
    return result


def sanitize_mapreduce_document(collection_name: str, document: Any) -> dict[str, Any] | None:
    if not isinstance(document, dict):
        return None
    if collection_name == "mapreduce_results":
        return _sanitize_mapreduce_job(document)
    if collection_name != "mapreduce_benchmarks":
        return None

    kind = document.get("kind")
    if kind == "summary":
        result = _pick(
            document,
            ("kind", "hypothesis", "generated_at", "parity_all_passed", "max_float_diff",
             "max_int_diff", "h8_conclusion"),
        )
        raw_engine = document.get("engine_summary")
        if isinstance(raw_engine, dict):
            result["engine_summary"] = {
                str(engine): _pick(raw, MR_ENGINE_FIELDS)
                for engine, raw in raw_engine.items()
                if engine in {"DF", "MR-Py", "MR-MP", "MR-RDD"} and isinstance(raw, dict)
            }
        result["comparison_matrix"] = _pick_rows(document.get("comparison_matrix"), MR_MATRIX_FIELDS)
        return result
    if kind in {"benchmark_run", "benchmark"}:
        result = _pick(
            document,
            ("kind", "job", "engine", "scale", "workers", "elapsed_ms", "peak_memory_mb",
             "speedup_vs_mr_py", "memory_metric"),
        )
        return result or None
    return None


def sanitize_week7_artifact(document: Any) -> dict[str, Any] | None:
    if not isinstance(document, dict):
        return None
    result = _pick(document, ("generated_at", "elapsed_seconds", "scenario_reference"))

    e3 = document.get("e3_ablation")
    if isinstance(e3, dict):
        result["e3_ablation"] = {
            "baseline": _pick(e3.get("baseline"), ("run_id", "feature_count", "threshold", "ap_low", "roc_auc", "f1_low", "brier")),
            "groups": _pick_rows(
                e3.get("groups"),
                ("group", "remaining_feature_count", "ap_low", "delta_ap_low", "delta_roc_auc", "shap_group_mean_abs", "ablation_rank", "shap_rank"),
            ),
            **_pick(e3, ("shap_reference_available", "shap_vs_ablation_spearman_rho", "most_critical_group")),
        }

    e4 = document.get("e4_leakage_demo")
    if isinstance(e4, dict):
        result["e4_leakage_demo"] = {
            "leakage_guard_verified": e4.get("leakage_guard_verified"),
            "variants": _pick_rows(
                e4.get("variants"),
                ("variant_id", "label", "ap_low", "roc_auc", "f1_low", "precision_low", "recall_low", "brier", "delta_ap_low", "delta_roc_auc"),
            ),
        }

    e6 = document.get("e6_m1_and_literature")
    if isinstance(e6, dict):
        result["e6_m1_and_literature"] = {
            "m1_runs": _pick_rows(
                e6.get("m1_runs"),
                ("run_id", "model_name", "model_family", "scenario", "ap_low", "f1_low", "precision_low", "recall_low", "roc_auc", "brier"),
            ),
            "literature_3tier": _pick_rows(
                e6.get("literature_3tier"),
                ("tier", "benchmark", "target", "ap_low", "roc_auc", "direct_apples_to_apples", "reported_scope_summary", "comparability_note"),
            ),
        }

    e7 = document.get("e7_threshold_calibration")
    if isinstance(e7, dict):
        calibration = e7.get("calibration")
        methods = calibration.get("methods") if isinstance(calibration, dict) else None
        result["e7_threshold_calibration"] = {
            "n_val": e7.get("n_val"),
            "n_test": e7.get("n_test"),
            "sweep_curve": _pick_rows(
                e7.get("sweep_curve"),
                ("threshold", "precision_low", "recall_low", "f1_low", "predicted_positive_rate"),
            ),
            "operating_points": _pick_rows(
                e7.get("operating_points"),
                ("name", "threshold", "precision_low", "recall_low", "f1_low", "predicted_positive_rate"),
            ),
            "calibration": {
                "methods": [
                    {
                        **_pick(method, ("method", "label", "brier", "ece_10bin", "ap_low", "roc_auc", "mean_pred_prob", "true_prevalence")),
                        "calibration_bins": _pick_rows(method.get("calibration_bins"), ("mean_pred", "fraction_pos")),
                    }
                    for method in methods
                    if isinstance(method, dict)
                ] if isinstance(methods, list) else [],
            },
        }
    return result or None


def sanitize_pipeline_benchmark(document: Any) -> dict[str, Any] | None:
    if not isinstance(document, dict):
        return None
    summary = _pick(
        document.get("summary"),
        ("scales_tested", "parity_all_scales_passed", "p2_speedup_vs_p3_at_max_scale",
         "p1_time_1x_ms", "p1_time_max_ms", "p2_time_1x_ms", "p2_time_max_ms",
         "p3_time_1x_ms", "p3_time_max_ms", "p2_python_ram_max_mb", "p3_python_ram_max_mb",
         "p3_ram_growth_ratio", "h5_passed", "h5_conclusion"),
    )
    result = {
        **_pick(document, ("experiment", "hypothesis", "generated_at", "elapsed_seconds", "base_rows", "scales", "repeats")),
        "summary": summary,
        "runs": _pick_rows(
            document.get("runs"),
            ("scale", "pipeline", "label", "row_count", "median_ms", "p95_ms", "min_ms", "max_ms", "python_peak_mb", "jvm_used_mb", "result_groups"),
        ),
    }
    return result


def sanitize_api_benchmark(document: Any) -> dict[str, Any] | None:
    if not isinstance(document, dict):
        return None
    summary = _pick(
        document.get("summary"),
        ("user_levels", "max_concurrency", "c0_rps_at_max", "c1_rps_at_max",
         "c2_cold_rps_at_max", "c2_warm_rps_at_max", "c0_p95_ms_at_max",
         "c1_p95_ms_at_max", "c2_warm_p95_ms_at_max", "speedup_c2_warm_vs_c0_rps",
         "speedup_c1_vs_c0_rps", "p95_latency_reduction_c2_vs_c0_pct", "h9_passed", "h9_conclusion"),
    )
    return {
        **_pick(document, ("experiment", "hypothesis", "generated_at", "elapsed_seconds", "user_levels", "requests_multiplier")),
        "summary": summary,
        "runs": _pick_rows(
            document.get("runs"),
            ("regime", "concurrent_users", "rps", "p50_ms", "p95_ms", "p99_ms", "cache_hit_rate", "error_rate_pct", "speedup_vs_c0_rps"),
        ),
    }


SELLER_SUMMARY_FIELDS = (
    "seller_id", "seller_state", "seller_city", "order_count", "item_count",
    "gross_revenue", "avg_review_score", "low_rating_rate_pct", "late_rate_pct",
    "avg_delivery_days",
)
GEO_ROUTE_FIELDS = (
    "seller_state", "customer_state", "order_count", "avg_delivery_days",
    "late_rate_pct", "low_rating_rate_pct",
)
GEO_GRID_FIELDS = (
    "lat_bin", "lng_bin", "lat_center", "lng_center", "dominant_state", "order_count",
    "total_price", "total_revenue", "avg_review_score", "low_rating_rate_pct",
    "late_rate_pct", "avg_delivery_days",
)


def sanitize_seller_summary(document: Any) -> dict[str, Any]:
    return _pick(document, SELLER_SUMMARY_FIELDS)


def sanitize_geo_route(document: Any) -> dict[str, Any]:
    return _pick(document, GEO_ROUTE_FIELDS)


def sanitize_geo_grid_cell(document: Any) -> dict[str, Any]:
    return _pick(document, GEO_GRID_FIELDS)


def sanitize_research_document(collection_name: str, document: Any) -> dict[str, Any] | None:
    if collection_name == "v6_labels":
        return sanitize_v6_label(document)
    if collection_name == "v6_split_membership":
        return sanitize_v6_split_membership(document)
    if collection_name == "v6_quality_reports":
        return sanitize_v6_quality_report(document)
    if collection_name == "experiment_results":
        return sanitize_experiment(document)
    if collection_name == "shap_summary":
        return sanitize_xai_document(document)
    if collection_name in {"mapreduce_benchmarks", "mapreduce_results"}:
        return sanitize_mapreduce_document(collection_name, document)
    if collection_name == "week7_experiments":
        return sanitize_week7_artifact(document)
    if collection_name == "pipeline_benchmarks":
        return sanitize_pipeline_benchmark(document)
    if collection_name == "api_benchmarks":
        return sanitize_api_benchmark(document)
    return None
