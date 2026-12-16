"""Week 6 Experiment E11 XAI Validation Suite (Spec §5.2.8 & Table E11).

Validates model explanations on Scenario A M0 Clean along three axes:
1. Consistency with R explanatory logistic regression odds ratios (H6: Top-5 overlap >= 3/5, Spearman rho).
2. Cross-seed & cross-model SHAP stability across 5 XGBoost seeds [42, 1024, 2026, 7, 99]
   and RandomForest (seed=42) (H7: XGB pairwise rho > 0.9, RF vs XGB rho > 0.7).
3. Grouped test-set permutation importance (`average_precision`) aligned to the 12 logical features vs SHAP.

Writes `04_ml/output/xai_validation.json` and optionally upserts `doc_type: "validation_e11"`
into MongoDB `shap_summary`.
"""

from __future__ import annotations

import argparse
import importlib
import itertools
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))
if str(PROJECT_DIR / "04_ml") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "04_ml"))

from common import (  # noqa: E402
    DEFAULT_ML_OUTPUT_DIR,
    DEFAULT_MODELS_DIR,
    DEFAULT_SPARK_OUTPUT_DIR,
    DEFAULT_SPLITS_PATH,
    build_feature_group_map,
    compute_class_weight_ratio,
    fit_local_xgb_classifier,
    fit_variant_preprocess_artifacts,
    load_joined_dataset,
    resolve_feature_names,
    transform_dataframe,
)
from evaluate import compute_metrics, select_best_threshold  # noqa: E402

_shap_batch_mod = importlib.import_module("02_spark.shap_batch")
FEATURE_LABELS_VI: dict[str, str] = _shap_batch_mod.FEATURE_LABELS_VI

DEFAULT_R_TABLES_DIR = PROJECT_DIR / "03_r_analysis" / "tables"
DEFAULT_SHAP_SUMMARY_PATH = DEFAULT_ML_OUTPUT_DIR / "shap_summary.json"
DEFAULT_VALIDATION_OUT_PATH = DEFAULT_ML_OUTPUT_DIR / "xai_validation.json"
DEFAULT_XGB_SEEDS: tuple[int, ...] = (42, 1024, 2026, 7, 99)

R_TERM_TO_LOGICAL: dict[str, str] = {
    "item_count": "item_count",
    "seller_count": "seller_count",
    "log1p_total_price": "total_price",
    "log1p_total_freight": "total_freight",
    "freight_ratio": "freight_ratio",
    "log1p_max_distance_km": "max_distance_km",
    "est_days": "est_days",
    "same_state_flag": "same_state_flag",
    "max_installments": "max_installments",
    "delivery_days": "delivery_days",
    "delay_days": "delay_days",
    "is_late": "is_late",
}


def map_r_term_to_logical(term: str) -> str | None:
    """Map an R GLM coefficient term name back to its logical Olist feature, or None for Intercept."""
    cleaned = str(term).strip()
    if cleaned in {"(Intercept)", ""}:
        return None
    if cleaned in R_TERM_TO_LOGICAL:
        return R_TERM_TO_LOGICAL[cleaned]
    if cleaned.startswith("payment_grouped"):
        return "main_payment_method"
    if cleaned.startswith("state_grouped"):
        return "customer_state"
    if cleaned.startswith("category_grouped"):
        return "most_expensive_item_category"
    return cleaned


def aggregate_r_odds_ratios(or_rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Group R logistic regression OR entries into logical features with max/mean `|log(OR)|`."""
    grouped_terms: dict[str, list[Mapping[str, Any]]] = {}
    for row in or_rows:
        logical = map_r_term_to_logical(str(row.get("term", "")))
        if logical is None:
            continue
        grouped_terms.setdefault(logical, []).append(row)

    summary: dict[str, dict[str, Any]] = {}
    for logical, rows in grouped_terms.items():
        abs_logs: list[float] = []
        best_row: Mapping[str, Any] | None = None
        best_abs = -1.0
        sig_count = 0
        min_p = 1.0
        for row in rows:
            or_val = row.get("odds_ratio")
            est_val = row.get("estimate")
            if est_val is not None and np.isfinite(float(est_val)):
                abs_log = abs(float(est_val))
            elif or_val is not None and float(or_val) > 0.0:
                abs_log = abs(math.log(float(or_val)))
            else:
                abs_log = 0.0
            abs_logs.append(abs_log)
            if abs_log > best_abs:
                best_abs = abs_log
                best_row = row
            p_val = float(row.get("p_value", 1.0)) if row.get("p_value") is not None else 1.0
            if p_val < min_p:
                min_p = p_val
            if bool(row.get("significant_005", p_val < 0.05)):
                sig_count += 1

        summary[logical] = {
            "feature": logical,
            "label": FEATURE_LABELS_VI.get(logical, logical),
            "term_count": len(rows),
            "significant_term_count": sig_count,
            "max_abs_log_or": float(max(abs_logs)) if abs_logs else 0.0,
            "mean_abs_log_or": float(np.mean(abs_logs)) if abs_logs else 0.0,
            "strongest_term": str(best_row.get("term")) if best_row else logical,
            "strongest_odds_ratio": float(best_row.get("odds_ratio", 1.0)) if best_row else 1.0,
            "min_p_value": float(min_p),
        }
    return summary


def _safe_spearman(x: Sequence[float], y: Sequence[float]) -> tuple[float, float]:
    """Compute Spearman rank correlation safely, returning `(0.0, 1.0)` on constant vectors."""
    xa = np.asarray(x, dtype=np.float64)
    ya = np.asarray(y, dtype=np.float64)
    if xa.size < 2 or np.std(xa) < 1e-12 or np.std(ya) < 1e-12:
        return 0.0, 1.0
    res = stats.spearmanr(xa, ya)
    rho = float(res.statistic) if np.isfinite(res.statistic) else 0.0
    pval = float(res.pvalue) if np.isfinite(res.pvalue) else 1.0
    return rho, pval


def _bundle_artifact_filter(bundle: Mapping[str, Any]) -> dict[str, Any] | None:
    """Build the same exact identity predicate used by the research API for SHAP artifacts."""
    lineage_fields = _shap_batch_mod._shap_lineage_fields(bundle)
    if not lineage_fields:
        return None
    return {
        **lineage_fields,
        "model_id": bundle.get("model_id"),
        "model_family": bundle.get("model_family"),
    }


def _assert_bundle_source_current(
    bundle: Mapping[str, Any],
    bundle_filter: Mapping[str, Any],
    *,
    mongo_uri: str,
    mongo_db: str,
    spark_output_dir: Path,
    splits_path: Path,
) -> dict[str, Any]:
    """Verify a file-backed bundle against the current approved source and registered artifacts."""
    from train_spark import _resolve_training_source_metadata

    source_metadata = _resolve_training_source_metadata(
        mongo_uri, mongo_db, spark_output_dir, splits_path
    )
    if (
        source_metadata.get("source_lineage") != bundle_filter.get("source_lineage")
        or source_metadata.get("feature_run_ids") != bundle_filter.get("feature_run_ids")
        or source_metadata.get("feature_run_id") != bundle_filter.get("feature_run_id")
        or source_metadata.get("repair_run_id") != bundle_filter.get("repair_run_id")
        or source_metadata.get("splits_artifact_sha256") != bundle_filter.get("splits_artifact_sha256")
        or str(bundle.get("data_version", "")) != str(source_metadata["source_lineage"].get("source_data_version", ""))
    ):
        raise RuntimeError("E11 serving bundle does not match the current approved source/feature/repair/split generation.")
    return source_metadata


def _load_reference_bundle(models_dir: Path) -> dict[str, Any]:
    """Load the actually active bundle and require the E11 reference scope without overrides."""
    bundle = _shap_batch_mod.load_serializable_bundle_payload(models_dir)
    if (
        bundle.get("scenario") != "A"
        or bundle.get("target") != "M0"
        or bundle.get("variant") != "clean"
    ):
        raise RuntimeError("E11 requires the active serving bundle to be Scenario A / M0 / clean.")
    return bundle


def load_global_shap_ranking(
    shap_summary_path: Path,
    *,
    models_dir: Path | None = None,
    test_df: pd.DataFrame | None = None,
    scenario: str = "A",
    expected_bundle_filter: Mapping[str, Any] | None = None,
) -> tuple[dict[str, float], str]:
    """Load grouped `mean(|SHAP|)` from `shap_summary.json` (or fallback to active bundle)."""
    if shap_summary_path.is_file():
        raw = json.loads(shap_summary_path.read_text(encoding="utf-8"))
        items: list[dict[str, Any]] = []
        if isinstance(raw, dict) and isinstance(raw.get("global_importance"), list):
            items = raw["global_importance"]
        elif isinstance(raw, list):
            for doc in raw:
                if isinstance(doc, dict) and doc.get("doc_type") == "global_importance":
                    items = doc.get("features", [])
                    break
        artifact_metadata: Mapping[str, Any] | None = None
        if isinstance(raw, dict):
            artifact_metadata = raw
        elif isinstance(raw, list):
            artifact_metadata = next(
                (
                    doc for doc in raw
                    if isinstance(doc, dict) and doc.get("doc_type") == "global_importance"
                ),
                None,
            )
        if items and (
            expected_bundle_filter is None
            or (
                isinstance(artifact_metadata, Mapping)
                and all(artifact_metadata.get(key) == value for key, value in expected_bundle_filter.items())
            )
        ):
            ranking = {str(r["feature"]): float(r["mean_abs_shap"]) for r in items}
            return ranking, "shap_summary.json"

    if models_dir is not None and test_df is not None:
        import shap
        import xgboost as xgb
        import io
        import joblib

        bundle = _load_reference_bundle(models_dir)
        if expected_bundle_filter is not None and _bundle_artifact_filter(bundle) != dict(expected_bundle_filter):
            raise RuntimeError("Active serving bundle changed while computing E11 SHAP ranking.")
        preprocess = bundle["preprocess"]
        feature_names = resolve_feature_names(preprocess, scenario=scenario)
        group_map = build_feature_group_map(preprocess, scenario=scenario)
        X_df = transform_dataframe(test_df, preprocess, scenario=scenario, return_numpy=False)
        X = X_df[feature_names].to_numpy(dtype=np.float64)
        if bundle["model_file_name"].endswith(".json"):
            estimator: Any = xgb.Booster()
            estimator.load_model(bytearray(bundle["model_bytes"]))
            if bundle["best_iteration"] is not None and estimator.attr("best_iteration") is None:
                estimator.set_attr(best_iteration=str(bundle["best_iteration"]))
        else:
            estimator = joblib.load(io.BytesIO(bundle["model_bytes"]))
        explainer = shap.TreeExplainer(estimator)
        _, shap_mat = _shap_batch_mod._extract_batch_shap_matrix(explainer, X)
        ranking = compute_grouped_mean_abs_shap(shap_mat, feature_names, group_map)
        return ranking, "active_bundle_fallback"

    raise FileNotFoundError(
        f"Global SHAP summary not found at {shap_summary_path} and no fallback bundle/data provided."
    )


def evaluate_r_shap_alignment(
    shap_importance: Mapping[str, float],
    r_or_a: Sequence[Mapping[str, Any]],
    r_or_b: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compare Scenario A global SHAP importance against R logistic regression `|log(OR)|` (H6)."""
    agg_a = aggregate_r_odds_ratios(r_or_a)
    common_features = sorted(set(shap_importance.keys()) & set(agg_a.keys()))
    if len(common_features) < 5:
        raise ValueError(
            f"Expected >= 5 common logical features between SHAP and R logit, got {common_features}"
        )

    shap_ranked = sorted(common_features, key=lambda f: shap_importance[f], reverse=True)
    r_ranked_max = sorted(common_features, key=lambda f: agg_a[f]["max_abs_log_or"], reverse=True)
    r_ranked_mean = sorted(common_features, key=lambda f: agg_a[f]["mean_abs_log_or"], reverse=True)

    shap_top5 = shap_ranked[:5]
    r_top5_max = r_ranked_max[:5]
    r_top5_mean = r_ranked_mean[:5]
    overlap_max = len(set(shap_top5) & set(r_top5_max))
    overlap_mean = len(set(shap_top5) & set(r_top5_mean))

    shap_vec = [shap_importance[f] for f in common_features]
    r_max_vec = [agg_a[f]["max_abs_log_or"] for f in common_features]
    r_mean_vec = [agg_a[f]["mean_abs_log_or"] for f in common_features]
    rho_max, p_max = _safe_spearman(shap_vec, r_max_vec)
    rho_mean, p_mean = _safe_spearman(shap_vec, r_mean_vec)

    shap_rank_map = {f: idx + 1 for idx, f in enumerate(shap_ranked)}
    r_max_rank_map = {f: idx + 1 for idx, f in enumerate(r_ranked_max)}
    r_mean_rank_map = {f: idx + 1 for idx, f in enumerate(r_ranked_mean)}

    per_feature = [
        {
            "feature": f,
            "label": FEATURE_LABELS_VI.get(f, f),
            "mean_abs_shap": round(float(shap_importance[f]), 6),
            "shap_rank": shap_rank_map[f],
            "max_abs_log_or": round(float(agg_a[f]["max_abs_log_or"]), 6),
            "r_max_rank": r_max_rank_map[f],
            "mean_abs_log_or": round(float(agg_a[f]["mean_abs_log_or"]), 6),
            "r_mean_rank": r_mean_rank_map[f],
            "strongest_r_term": agg_a[f]["strongest_term"],
            "strongest_odds_ratio": round(float(agg_a[f]["strongest_odds_ratio"]), 6),
            "term_count": agg_a[f]["term_count"],
            "significant_term_count": agg_a[f]["significant_term_count"],
        }
        for f in shap_ranked
    ]

    result: dict[str, Any] = {
        "n_common_features": len(common_features),
        "shap_top5": shap_top5,
        "r_top5_max": r_top5_max,
        "r_top5_mean": r_top5_mean,
        "top5_overlap_max": int(overlap_max),
        "top5_overlap_mean": int(overlap_mean),
        "h6_passed_max": bool(overlap_max >= 3),
        "h6_passed_mean": bool(overlap_mean >= 3),
        "h6_passed": bool(max(overlap_max, overlap_mean) >= 3),
        "spearman_rho_max": round(rho_max, 6),
        "spearman_p_max": float(p_max),
        "spearman_rho_mean": round(rho_mean, 6),
        "spearman_p_mean": float(p_mean),
        "per_feature": per_feature,
    }

    if r_or_b is not None:
        agg_b = aggregate_r_odds_ratios(r_or_b)
        b_ranked = sorted(
            agg_b.values(), key=lambda row: row["max_abs_log_or"], reverse=True
        )
        result["scenario_b_top_r_features"] = [
            {
                "rank": idx + 1,
                "feature": row["feature"],
                "label": row["label"],
                "max_abs_log_or": round(float(row["max_abs_log_or"]), 6),
                "mean_abs_log_or": round(float(row["mean_abs_log_or"]), 6),
                "strongest_term": row["strongest_term"],
                "strongest_odds_ratio": round(float(row["strongest_odds_ratio"]), 6),
            }
            for idx, row in enumerate(b_ranked[:8])
        ]
    return result


def compute_grouped_mean_abs_shap(
    shap_matrix: np.ndarray,
    feature_names: Sequence[str],
    group_map: Mapping[str, Sequence[str]],
) -> dict[str, float]:
    """Sum one-hot SHAP columns per logical group per row, then compute `mean(|phi_group|)`."""
    col_to_idx = {name: idx for idx, name in enumerate(feature_names)}
    out: dict[str, float] = {}
    for logical, cols in group_map.items():
        idxs = [col_to_idx[c] for c in cols if c in col_to_idx]
        if not idxs:
            continue
        group_phi = np.sum(shap_matrix[:, idxs], axis=1) if len(idxs) > 1 else shap_matrix[:, idxs[0]]
        out[logical] = float(np.mean(np.abs(group_phi)))
    return out


def compute_grouped_permutation_importance(
    *,
    predict_proba_fn: Callable[[np.ndarray], np.ndarray],
    X_test: np.ndarray,
    y_test: np.ndarray,
    feature_names: Sequence[str],
    group_map: Mapping[str, Sequence[str]],
    n_repeats: int = 5,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute grouped test-set permutation importance using `average_precision` scorer."""
    yt = np.asarray(y_test, dtype=np.int64)
    baseline_prob = np.asarray(predict_proba_fn(X_test), dtype=np.float64)
    baseline_ap = float(average_precision_score(yt, baseline_prob))

    col_to_idx = {name: idx for idx, name in enumerate(feature_names)}
    rng = np.random.default_rng(seed)
    n_rows = X_test.shape[0]

    rows: list[dict[str, Any]] = []
    X_work = X_test.copy()
    for logical, cols in group_map.items():
        idxs = [col_to_idx[c] for c in cols if c in col_to_idx]
        if not idxs:
            continue
        drops = np.empty(n_repeats, dtype=np.float64)
        orig_block = X_test[:, idxs].copy()
        for rep in range(n_repeats):
            perm = rng.permutation(n_rows)
            X_work[:, idxs] = orig_block[perm]
            perm_prob = np.asarray(predict_proba_fn(X_work), dtype=np.float64)
            drops[rep] = baseline_ap - float(average_precision_score(yt, perm_prob))
        X_work[:, idxs] = orig_block

        rows.append(
            {
                "feature": logical,
                "label": FEATURE_LABELS_VI.get(logical, logical),
                "importance_mean": round(float(np.mean(drops)), 6),
                "importance_std": round(float(np.std(drops, ddof=1) if n_repeats > 1 else 0.0), 6),
                "column_count": len(idxs),
            }
        )

    rows.sort(key=lambda r: r["importance_mean"], reverse=True)
    for idx, r in enumerate(rows):
        r["perm_rank"] = idx + 1

    return {
        "scorer": "average_precision",
        "n_repeats": int(n_repeats),
        "n_test": int(n_rows),
        "baseline_ap_low": round(baseline_ap, 6),
        "rankings": rows,
    }


def run_xai_evaluation(
    *,
    shap_summary_path: Path = DEFAULT_SHAP_SUMMARY_PATH,
    r_tables_dir: Path = DEFAULT_R_TABLES_DIR,
    models_dir: Path = DEFAULT_MODELS_DIR,
    spark_output_dir: Path = DEFAULT_SPARK_OUTPUT_DIR,
    splits_path: Path = DEFAULT_SPLITS_PATH,
    output_path: Path = DEFAULT_VALIDATION_OUT_PATH,
    xgb_seeds: Sequence[int] = DEFAULT_XGB_SEEDS,
    xgb_estimators: int = 1000,
    xgb_early_stopping: int = 50,
    rf_trees: int = 150,
    rf_max_depth: int = 12,
    shap_sample_limit: int | None = None,
    perm_repeats: int = 5,
    write_mongo: bool = False,
    mongo_uri: str | None = None,
    mongo_db: str | None = None,
    feature_df_override: pd.DataFrame | None = None,
    splits_df_override: pd.DataFrame | None = None,
    r_or_a_override: Sequence[Mapping[str, Any]] | None = None,
    r_or_b_override: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute full E11 validation suite (H6 R-alignment, H7 5-seed + RF stability, grouped perm)."""
    import shap

    t_start = time.perf_counter()
    active_mongo_uri = mongo_uri or os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
    active_mongo_db = mongo_db or os.getenv("MONGO_DATABASE", "olist")
    has_data_overrides = feature_df_override is not None or splits_df_override is not None
    if write_mongo and has_data_overrides:
        raise ValueError("Refusing to publish E11 Mongo output from in-memory feature/split overrides.")

    try:
        reference_bundle = _load_reference_bundle(models_dir)
    except FileNotFoundError:
        if write_mongo:
            raise
        reference_bundle = {}
    bundle_filter = (
        None
        if has_data_overrides
        else _bundle_artifact_filter(reference_bundle)
    )
    if write_mongo and bundle_filter is None:
        raise ValueError("Refusing to publish E11 Mongo output without complete serving-bundle/source lineage.")
    if bundle_filter is not None:
        _assert_bundle_source_current(
            reference_bundle,
            bundle_filter,
            mongo_uri=active_mongo_uri,
            mongo_db=active_mongo_db,
            spark_output_dir=spark_output_dir,
            splits_path=splits_path,
        )

    # 1. Load Scenario A M0 clean dataset and apply train-fitted Tier R2 preprocessing
    train_df, val_df, test_df, ds_info = load_joined_dataset(
        variant="clean",
        target="M0",
        scenario="A",
        split_mode="stratified",
        spark_output_dir=spark_output_dir,
        splits_path=splits_path,
        feature_df=feature_df_override,
        splits_df=splits_df_override,
    )
    target_col = ds_info["target_col"]
    artifacts = fit_variant_preprocess_artifacts(train_df, variant="clean")
    feature_names = resolve_feature_names(artifacts, scenario="A")
    group_map = build_feature_group_map(artifacts, scenario="A")
    logical_features = list(group_map.keys())

    X_train = transform_dataframe(train_df, artifacts, scenario="A", return_numpy=False)[
        feature_names
    ].to_numpy(dtype=np.float64)
    X_val = transform_dataframe(val_df, artifacts, scenario="A", return_numpy=False)[
        feature_names
    ].to_numpy(dtype=np.float64)
    X_test = transform_dataframe(test_df, artifacts, scenario="A", return_numpy=False)[
        feature_names
    ].to_numpy(dtype=np.float64)

    y_train = train_df[target_col].to_numpy(dtype=np.int64)
    y_val = val_df[target_col].to_numpy(dtype=np.int64)
    y_test = test_df[target_col].to_numpy(dtype=np.int64)
    pos_weight = compute_class_weight_ratio(y_train)

    # Optional deterministic stratified subsample for SHAP evaluation across 5 seeds + RF
    if shap_sample_limit is not None and 0 < int(shap_sample_limit) < len(X_test):
        n_eval = int(shap_sample_limit)
        rng = np.random.default_rng(42)
        pos_idx = np.flatnonzero(y_test == 1)
        neg_idx = np.flatnonzero(y_test == 0)
        n_pos = max(1, min(len(pos_idx), int(round(n_eval * (len(pos_idx) / len(y_test))))))
        n_neg = max(1, min(len(neg_idx), n_eval - n_pos))
        chosen = np.sort(
            np.concatenate(
                [
                    rng.choice(pos_idx, size=n_pos, replace=False),
                    rng.choice(neg_idx, size=n_neg, replace=False),
                ]
            )
        )
        X_shap_eval = X_test[chosen]
    else:
        X_shap_eval = X_test

    # 2. H6: Global SHAP vs R logistic regression OR
    global_shap_map, shap_source = load_global_shap_ranking(
        shap_summary_path,
        models_dir=models_dir,
        test_df=test_df,
        scenario="A",
        expected_bundle_filter=bundle_filter,
    )

    if r_or_a_override is not None:
        r_or_a = list(r_or_a_override)
    else:
        r_a_path = r_tables_dir / "explanatory_logit_m1_scenario_a_or.json"
        r_or_a = json.loads(r_a_path.read_text(encoding="utf-8"))

    if r_or_b_override is not None:
        r_or_b: list[Mapping[str, Any]] | None = list(r_or_b_override)
    else:
        r_b_path = r_tables_dir / "explanatory_logit_m1_scenario_b_or.json"
        r_or_b = json.loads(r_b_path.read_text(encoding="utf-8")) if r_b_path.is_file() else None

    h6_report = evaluate_r_shap_alignment(global_shap_map, r_or_a, r_or_b)

    # 3. H7: 5-seed XGBoost + RandomForest stability
    seed_models: list[dict[str, Any]] = []
    xgb_shap_vectors: dict[int, dict[str, float]] = {}
    primary_xgb_clf: Any | None = None

    for seed in xgb_seeds:
        seed_int = int(seed)
        clf, hparams = fit_local_xgb_classifier(
            X_train,
            y_train,
            X_val,
            y_val,
            pos_weight=pos_weight,
            seed=seed_int,
            n_estimators=xgb_estimators,
            early_stopping_rounds=xgb_early_stopping,
        )
        if primary_xgb_clf is None:
            primary_xgb_clf = clf

        y_prob_val = clf.predict_proba(X_val)[:, 1]
        y_prob_test = clf.predict_proba(X_test)[:, 1]
        sel = select_best_threshold(y_val, y_prob_val, metric="f1_low")
        test_metrics = compute_metrics(y_test, y_prob_test, threshold=float(sel["threshold"]))

        booster = clf.get_booster()
        best_iter = getattr(clf, "best_iteration", None)
        if best_iter is not None and booster.attr("best_iteration") is None:
            booster.set_attr(best_iteration=str(int(best_iter)))

        explainer = shap.TreeExplainer(booster)
        _, shap_mat = _shap_batch_mod._extract_batch_shap_matrix(explainer, X_shap_eval)
        grouped = compute_grouped_mean_abs_shap(shap_mat, feature_names, group_map)
        xgb_shap_vectors[seed_int] = grouped
        seed_models.append(
            {
                "model": f"xgb_seed_{seed_int}",
                "model_family": "xgboost",
                "seed": seed_int,
                "best_iteration": hparams.get("best_iteration"),
                "ap_low": round(float(test_metrics["ap_low"]), 6),
                "roc_auc": round(float(test_metrics["roc_auc"]), 6),
                "f1_low": round(float(test_metrics["f1_low"]), 6),
                "mean_abs_shap": {k: round(grouped[k], 6) for k in logical_features},
            }
        )

    assert primary_xgb_clf is not None

    # RandomForest seed=42
    rf_seed = 42
    rf_clf = RandomForestClassifier(
        n_estimators=rf_trees,
        max_depth=rf_max_depth,
        max_features="sqrt",
        min_samples_leaf=5,
        class_weight="balanced",
        random_state=rf_seed,
        n_jobs=-1,
    )
    rf_clf.fit(X_train, y_train)
    rf_prob_val = rf_clf.predict_proba(X_val)[:, 1]
    rf_prob_test = rf_clf.predict_proba(X_test)[:, 1]
    rf_sel = select_best_threshold(y_val, rf_prob_val, metric="f1_low")
    rf_metrics = compute_metrics(y_test, rf_prob_test, threshold=float(rf_sel["threshold"]))
    rf_explainer = shap.TreeExplainer(rf_clf)
    _, rf_shap_mat = _shap_batch_mod._extract_batch_shap_matrix(rf_explainer, X_shap_eval)
    rf_grouped = compute_grouped_mean_abs_shap(rf_shap_mat, feature_names, group_map)
    seed_models.append(
        {
            "model": f"rf_seed_{rf_seed}",
            "model_family": "random_forest",
            "seed": rf_seed,
            "ap_low": round(float(rf_metrics["ap_low"]), 6),
            "roc_auc": round(float(rf_metrics["roc_auc"]), 6),
            "f1_low": round(float(rf_metrics["f1_low"]), 6),
            "mean_abs_shap": {k: round(rf_grouped[k], 6) for k in logical_features},
        }
    )

    # Pairwise Spearman across 5 XGBoost seeds
    pairwise_xgb: list[dict[str, Any]] = []
    for s_a, s_b in itertools.combinations([int(s) for s in xgb_seeds], 2):
        vec_a = [xgb_shap_vectors[s_a][f] for f in logical_features]
        vec_b = [xgb_shap_vectors[s_b][f] for f in logical_features]
        rho, pval = _safe_spearman(vec_a, vec_b)
        top5_a = sorted(logical_features, key=lambda f: xgb_shap_vectors[s_a][f], reverse=True)[:5]
        top5_b = sorted(logical_features, key=lambda f: xgb_shap_vectors[s_b][f], reverse=True)[:5]
        pairwise_xgb.append(
            {
                "seed_a": s_a,
                "seed_b": s_b,
                "spearman_rho": round(rho, 6),
                "p_value": float(pval),
                "top5_overlap": int(len(set(top5_a) & set(top5_b))),
            }
        )

    xgb_rhos = [p["spearman_rho"] for p in pairwise_xgb] if pairwise_xgb else [1.0]
    mean_xgb_shap = {
        f: float(np.mean([xgb_shap_vectors[int(s)][f] for s in xgb_seeds]))
        for f in logical_features
    }
    first_seed = int(xgb_seeds[0])
    rf_vec = [rf_grouped[f] for f in logical_features]
    xgb_first_vec = [xgb_shap_vectors[first_seed][f] for f in logical_features]
    xgb_mean_vec = [mean_xgb_shap[f] for f in logical_features]

    rf_vs_xgb_seed_rho, rf_vs_xgb_seed_p = _safe_spearman(rf_vec, xgb_first_vec)
    rf_vs_xgb_mean_rho, rf_vs_xgb_mean_p = _safe_spearman(rf_vec, xgb_mean_vec)

    rf_top5 = sorted(logical_features, key=lambda f: rf_grouped[f], reverse=True)[:5]
    xgb_top5 = sorted(logical_features, key=lambda f: xgb_shap_vectors[first_seed][f], reverse=True)[:5]
    rf_xgb_overlap = int(len(set(rf_top5) & set(xgb_top5)))

    h7_report = {
        "xgb_seeds": [int(s) for s in xgb_seeds],
        "xgb_pairwise_spearman": pairwise_xgb,
        "xgb_min_rho": round(float(min(xgb_rhos)), 6),
        "xgb_mean_rho": round(float(np.mean(xgb_rhos)), 6),
        "xgb_max_rho": round(float(max(xgb_rhos)), 6),
        "h7_xgb_passed": bool(min(xgb_rhos) > 0.9),
        "rf_vs_xgb": {
            "xgb_reference_seed": first_seed,
            "spearman_rho": round(rf_vs_xgb_seed_rho, 6),
            "p_value": float(rf_vs_xgb_seed_p),
            "spearman_rho_vs_xgb_mean": round(rf_vs_xgb_mean_rho, 6),
            "p_value_vs_xgb_mean": float(rf_vs_xgb_mean_p),
            "rf_top5": rf_top5,
            "xgb_top5": xgb_top5,
            "top5_overlap": rf_xgb_overlap,
            "h7_rf_xgb_passed": bool(rf_vs_xgb_seed_rho > 0.7),
        },
        "seed_models": seed_models,
    }

    # 4. Grouped permutation importance (`average_precision`) on primary XGBoost model vs SHAP
    perm_report = compute_grouped_permutation_importance(
        predict_proba_fn=lambda mat: primary_xgb_clf.predict_proba(mat)[:, 1],
        X_test=X_test,
        y_test=y_test,
        feature_names=feature_names,
        group_map=group_map,
        n_repeats=perm_repeats,
        seed=first_seed,
    )
    primary_shap = xgb_shap_vectors[first_seed]
    shap_sorted = sorted(logical_features, key=lambda f: primary_shap[f], reverse=True)
    shap_rank_map = {f: idx + 1 for idx, f in enumerate(shap_sorted)}
    perm_map = {row["feature"]: row["importance_mean"] for row in perm_report["rankings"]}
    perm_vs_shap_rho, perm_vs_shap_p = _safe_spearman(
        [perm_map[f] for f in logical_features],
        [primary_shap[f] for f in logical_features],
    )
    perm_top5 = [row["feature"] for row in perm_report["rankings"][:5]]
    perm_shap_overlap = int(len(set(perm_top5) & set(shap_sorted[:5])))

    for row in perm_report["rankings"]:
        feat = row["feature"]
        row["mean_abs_shap"] = round(float(primary_shap[feat]), 6)
        row["shap_rank"] = shap_rank_map[feat]
        row["global_bundle_mean_abs_shap"] = round(float(global_shap_map.get(feat, 0.0)), 6)

    perm_report["spearman_vs_shap_rho"] = round(perm_vs_shap_rho, 6)
    perm_report["spearman_vs_shap_p"] = float(perm_vs_shap_p)
    perm_report["perm_top5"] = perm_top5
    perm_report["shap_top5"] = shap_sorted[:5]
    perm_report["top5_overlap_vs_shap"] = perm_shap_overlap

    # Alignment of grouped permutation importance vs active bundle global SHAP as well
    bundle_common = [f for f in logical_features if f in global_shap_map]
    bundle_perm_rho, bundle_perm_p = _safe_spearman(
        [perm_map[f] for f in bundle_common],
        [global_shap_map[f] for f in bundle_common],
    )
    perm_report["spearman_vs_bundle_shap_rho"] = round(bundle_perm_rho, 6)
    perm_report["spearman_vs_bundle_shap_p"] = float(bundle_perm_p)

    elapsed_total = time.perf_counter() - t_start
    payload: dict[str, Any] = {
        "doc_type": "validation_e11",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scenario": "A",
        "target": "M0",
        "variant": "clean",
        "shap_source": shap_source,
        "lineage_status": "BOUND_TO_ACTIVE_BUNDLE" if bundle_filter is not None else "UNVERIFIED",
        **(dict(bundle_filter) if bundle_filter is not None else {}),
        "n_train": ds_info["n_train"],
        "n_val": ds_info["n_val"],
        "n_test": ds_info["n_test"],
        "shap_eval_sample_size": int(len(X_shap_eval)),
        "eval_seconds": round(float(elapsed_total), 3),
        "h6_r_logit_alignment": h6_report,
        "h7_stability": h7_report,
        "permutation_importance": perm_report,
        "e11_summary": {
            "h6_top5_overlap_max": h6_report["top5_overlap_max"],
            "h6_top5_overlap_mean": h6_report["top5_overlap_mean"],
            "h6_spearman_rho_max": h6_report["spearman_rho_max"],
            "h6_spearman_rho_mean": h6_report["spearman_rho_mean"],
            "h6_passed": h6_report["h6_passed"],
            "h7_xgb_min_spearman_rho": h7_report["xgb_min_rho"],
            "h7_xgb_mean_spearman_rho": h7_report["xgb_mean_rho"],
            "h7_xgb_passed": h7_report["h7_xgb_passed"],
            "h7_rf_vs_xgb_spearman_rho": h7_report["rf_vs_xgb"]["spearman_rho"],
            "h7_rf_vs_xgb_passed": h7_report["rf_vs_xgb"]["h7_rf_xgb_passed"],
            "perm_vs_shap_spearman_rho": perm_report["spearman_vs_shap_rho"],
            "perm_vs_shap_top5_overlap": perm_report["top5_overlap_vs_shap"],
        },
    }

    if bundle_filter is not None:
        # E11 can take hours; recheck source, features, repair, splits, and the active bundle
        # immediately before publishing the artifact so a generation switch cannot be stamped stale.
        current_bundle = _load_reference_bundle(models_dir)
        if _bundle_artifact_filter(current_bundle) != bundle_filter:
            raise RuntimeError("Active serving bundle changed during E11; refusing to publish stale validation.")
        _assert_bundle_source_current(
            current_bundle,
            bundle_filter,
            mongo_uri=active_mongo_uri,
            mongo_db=active_mongo_db,
            spark_output_dir=spark_output_dir,
            splits_path=splits_path,
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    mongo_written = False
    if write_mongo:
        from pymongo import MongoClient

        # Repeat lineage validation at the Mongo write boundary, after the local JSON write.
        current_bundle = _load_reference_bundle(models_dir)
        if _bundle_artifact_filter(current_bundle) != bundle_filter:
            raise RuntimeError("Active serving bundle changed before E11 Mongo publication.")
        _assert_bundle_source_current(
            current_bundle,
            bundle_filter,
            mongo_uri=active_mongo_uri,
            mongo_db=active_mongo_db,
            spark_output_dir=spark_output_dir,
            splits_path=splits_path,
        )
        with MongoClient(active_mongo_uri, serverSelectionTimeoutMS=5_000) as client:
            client.admin.command("ping")
            coll = client[active_mongo_db]["shap_summary"]
            coll.replace_one({"doc_type": "validation_e11"}, {**payload}, upsert=True)
            coll.create_index("doc_type", unique=True)
        mongo_written = True

    payload["output_path"] = str(output_path)
    payload["mongo_written"] = mongo_written
    return payload


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Week 6 E11 XAI validation (H6 R alignment, H7 5-seed + RF stability, grouped perm)."
    )
    parser.add_argument("--shap-summary", type=Path, default=DEFAULT_SHAP_SUMMARY_PATH)
    parser.add_argument("--r-tables-dir", type=Path, default=DEFAULT_R_TABLES_DIR)
    parser.add_argument("--models-dir", type=Path, default=DEFAULT_MODELS_DIR)
    parser.add_argument("--spark-output-dir", type=Path, default=DEFAULT_SPARK_OUTPUT_DIR)
    parser.add_argument("--splits-path", type=Path, default=DEFAULT_SPLITS_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_VALIDATION_OUT_PATH)
    parser.add_argument("--xgb-seeds", nargs="+", type=int, default=list(DEFAULT_XGB_SEEDS))
    parser.add_argument("--xgb-estimators", type=int, default=1000)
    parser.add_argument("--xgb-early-stopping", type=int, default=50)
    parser.add_argument("--rf-trees", type=int, default=150)
    parser.add_argument("--rf-max-depth", type=int, default=12)
    parser.add_argument("--shap-sample-limit", type=int, default=None)
    parser.add_argument("--perm-repeats", type=int, default=5)
    parser.add_argument("--write-mongo", action="store_true")
    parser.add_argument("--mongo-uri", default=None)
    parser.add_argument("--mongo-db", default=None)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    res = run_xai_evaluation(
        shap_summary_path=args.shap_summary,
        r_tables_dir=args.r_tables_dir,
        models_dir=args.models_dir,
        spark_output_dir=args.spark_output_dir,
        splits_path=args.splits_path,
        output_path=args.output,
        xgb_seeds=args.xgb_seeds,
        xgb_estimators=args.xgb_estimators,
        xgb_early_stopping=args.xgb_early_stopping,
        rf_trees=args.rf_trees,
        rf_max_depth=args.rf_max_depth,
        shap_sample_limit=args.shap_sample_limit,
        perm_repeats=args.perm_repeats,
        write_mongo=args.write_mongo,
        mongo_uri=args.mongo_uri,
        mongo_db=args.mongo_db,
    )
    print(json.dumps(res["e11_summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
