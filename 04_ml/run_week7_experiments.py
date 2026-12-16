"""Week 7 ML experiments: E3 Ablation, E4 Leakage Demo, E6 M1 + 3-Tier Comparison, E7 Calibration.

Preserves existing Weeks 1-6 collections (`experiment_results`, `predictions`, `shap_summary`)
and writes structured Week 7 experiment outputs to `04_ml/output/week7_ml_experiments.json`
and MongoDB `week7_experiments`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from scipy import stats
from scipy.special import logit
from sklearn.ensemble import RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))
if str(PROJECT_DIR / "04_ml") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "04_ml"))

from common import (  # noqa: E402
    ABLATION_GROUPS,
    DEFAULT_ML_OUTPUT_DIR,
    DEFAULT_MODELS_DIR,
    DEFAULT_SPARK_OUTPUT_DIR,
    DEFAULT_SPLITS_PATH,
    assert_no_leakage,
    compute_calibration_bins,
    compute_class_weight_ratio,
    evaluate_and_package_run,
    fit_variant_preprocess_artifacts,
    load_joined_dataset,
    resolve_feature_names,
    transform_dataframe,
)
from evaluate import compute_metrics, select_best_threshold  # noqa: E402
from features.calibration import apply_platt_array, fit_platt_calibration  # noqa: E402
from features.checkpoint import CHECKPOINT_FORMAT_VERSION, load_pt_checkpoint, save_pt_checkpoint  # noqa: E402
from features.transform import FeatureTransformer  # noqa: E402
from train_spark import _resolve_training_source_metadata  # noqa: E402


DEFAULT_WEEK7_OUT = DEFAULT_ML_OUTPUT_DIR / "week7_ml_experiments.json"
DEFAULT_SHAP_SUMMARY = DEFAULT_ML_OUTPUT_DIR / "shap_summary.json"
DEFAULT_EXPERIMENTS_JSON = DEFAULT_ML_OUTPUT_DIR / "experiment_results.json"
SOURCE_METADATA_FIELDS = (
    "source_lineage", "feature_run_ids", "feature_run_id", "repair_run_id",
    "splits_artifact_sha256",
)


def _matches_source_metadata(payload: Any, source_metadata: Mapping[str, Any] | None) -> bool:
    return (
        isinstance(payload, dict)
        and isinstance(source_metadata, Mapping)
        and all(payload.get(field) == source_metadata.get(field) for field in SOURCE_METADATA_FIELDS)
    )


def load_tuned_xgb_params(
    models_dir: Path = DEFAULT_MODELS_DIR,
    *,
    source_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Read tuned parameters only when their metadata matches the active source generation."""
    meta_path = models_dir / "xgb_scenario_a_m0_clean" / "metadata.json"
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if source_metadata is None or _matches_source_metadata(meta, source_metadata):
            hp = dict(meta.get("hyperparameters", {}))
            return {
                "learning_rate": float(hp.get("learning_rate", 0.03)),
                "max_depth": int(hp.get("max_depth", 6)),
                "min_child_weight": int(hp.get("min_child_weight", 5)),
                "subsample": float(hp.get("subsample", 0.9)),
                "colsample_bytree": float(hp.get("colsample_bytree", 0.9)),
                "reg_lambda": float(hp.get("reg_lambda", 1.5)),
                "reg_alpha": float(hp.get("reg_alpha", 1.0)),
            }
    return {
        "learning_rate": 0.05,
        "max_depth": 6,
        "min_child_weight": 5,
        "subsample": 0.85,
        "colsample_bytree": 0.85,
        "reg_lambda": 1.0,
        "reg_alpha": 0.5,
    }


def _fit_xgb_with_params(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    *,
    params: Mapping[str, Any],
    pos_weight: float,
    seed: int = 42,
    n_estimators: int = 1000,
    early_stopping_rounds: int = 50,
) -> tuple[XGBClassifier, np.ndarray, np.ndarray, float]:
    t0 = time.perf_counter()
    clf = XGBClassifier(
        n_estimators=n_estimators,
        early_stopping_rounds=early_stopping_rounds,
        eval_metric="aucpr",
        random_state=seed,
        n_jobs=-1,
        scale_pos_weight=float(pos_weight),
        learning_rate=float(params["learning_rate"]),
        max_depth=int(params["max_depth"]),
        min_child_weight=int(params["min_child_weight"]),
        subsample=float(params["subsample"]),
        colsample_bytree=float(params["colsample_bytree"]),
        reg_lambda=float(params["reg_lambda"]),
        reg_alpha=float(params["reg_alpha"]),
    )
    clf.fit(X_train, y_train, eval_set=[(X_val, y_val)], verbose=False)
    elapsed = time.perf_counter() - t0
    y_prob_val = np.clip(clf.predict_proba(X_val)[:, 1], 0.0, 1.0)
    return clf, y_prob_val, np.zeros(0), elapsed


def _load_shap_feature_importance(
    shap_summary_path: Path,
    source_metadata: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    """Load SHAP importance only when the artifact matches the active source generation."""
    if not shap_summary_path.is_file():
        return {}
    raw = json.loads(shap_summary_path.read_text(encoding="utf-8"))
    if source_metadata is not None and not _matches_source_metadata(raw, source_metadata):
        return {}
    items = raw.get("global_importance", []) if isinstance(raw, dict) else []
    return {
        str(row["feature"]): float(row["mean_abs_shap"])
        for row in items
        if isinstance(row, dict) and "feature" in row and "mean_abs_shap" in row
    }


def _safe_spearman(x: Sequence[float], y: Sequence[float]) -> tuple[float, float]:
    xa = np.asarray(x, dtype=np.float64)
    ya = np.asarray(y, dtype=np.float64)
    if xa.size < 2 or np.std(xa) < 1e-12 or np.std(ya) < 1e-12:
        return 0.0, 1.0
    res = stats.spearmanr(xa, ya)
    rho = float(res.statistic) if np.isfinite(res.statistic) else 0.0
    pval = float(res.pvalue) if np.isfinite(res.pvalue) else 1.0
    return rho, pval


def run_e3_ablation(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    artifacts: dict[str, Any],
    xgb_params: Mapping[str, Any],
    *,
    shap_summary_path: Path = DEFAULT_SHAP_SUMMARY,
    source_metadata: Mapping[str, Any] | None = None,
    seed: int = 42,
    n_estimators: int = 1000,
    early_stopping_rounds: int = 50,
) -> dict[str, Any]:
    """E3: Leave-one-group-out ablation across the allowed prediction feature groups."""
    y_train = train_df["low_score_m0"].to_numpy(dtype=np.int64)
    y_val = val_df["low_score_m0"].to_numpy(dtype=np.int64)
    y_test = test_df["low_score_m0"].to_numpy(dtype=np.int64)
    pos_weight = compute_class_weight_ratio(y_train)

    X_train_full = transform_dataframe(train_df, artifacts, scenario="A", return_numpy=False)
    X_val_full = transform_dataframe(val_df, artifacts, scenario="A", return_numpy=False)
    X_test_full = transform_dataframe(test_df, artifacts, scenario="A", return_numpy=False)

    base_cols = resolve_feature_names(artifacts, "A", ablation_drop=None)
    clf_base, y_prob_val_base, _, base_sec = _fit_xgb_with_params(
        X_train_full[base_cols].to_numpy(dtype=np.float64),
        y_train,
        X_val_full[base_cols].to_numpy(dtype=np.float64),
        y_val,
        params=xgb_params,
        pos_weight=pos_weight,
        seed=seed,
        n_estimators=n_estimators,
        early_stopping_rounds=early_stopping_rounds,
    )
    y_prob_test_base = np.clip(
        clf_base.predict_proba(X_test_full[base_cols].to_numpy(dtype=np.float64))[:, 1], 0.0, 1.0
    )
    base_rec, base_thresh = evaluate_and_package_run(
        run_id="e3_baseline_full",
        model_name="xgb",
        model_family="xgboost",
        scenario="A",
        target="M0",
        variant="clean",
        split_mode="stratified",
        seed=seed,
        y_val=y_val,
        y_prob_val=y_prob_val_base,
        y_test=y_test,
        y_prob_test=y_prob_test_base,
        train_seconds=base_sec,
        hyperparameters=dict(xgb_params),
        feature_count=len(base_cols),
        n_train=len(y_train),
        pos_weight=pos_weight,
    )

    shap_map = _load_shap_feature_importance(shap_summary_path, source_metadata)
    shap_complete = bool(shap_map) and all(
        feature in shap_map
        for logical_features in ABLATION_GROUPS.values()
        for feature in logical_features
    )
    group_rows: list[dict[str, Any]] = []
    for group_name, logical_features in ABLATION_GROUPS.items():
        cols = resolve_feature_names(artifacts, "A", ablation_drop=group_name)
        clf_g, y_prob_val_g, _, sec_g = _fit_xgb_with_params(
            X_train_full[cols].to_numpy(dtype=np.float64),
            y_train,
            X_val_full[cols].to_numpy(dtype=np.float64),
            y_val,
            params=xgb_params,
            pos_weight=pos_weight,
            seed=seed,
            n_estimators=n_estimators,
            early_stopping_rounds=early_stopping_rounds,
        )
        y_prob_test_g = np.clip(
            clf_g.predict_proba(X_test_full[cols].to_numpy(dtype=np.float64))[:, 1], 0.0, 1.0
        )
        rec_g, thresh_g = evaluate_and_package_run(
            run_id=f"e3_drop_{group_name}",
            model_name="xgb",
            model_family="xgboost",
            scenario="A",
            target="M0",
            variant="clean",
            split_mode="stratified",
            seed=seed,
            y_val=y_val,
            y_prob_val=y_prob_val_g,
            y_test=y_test,
            y_prob_test=y_prob_test_g,
            train_seconds=sec_g,
            hyperparameters=dict(xgb_params),
            feature_count=len(cols),
            n_train=len(y_train),
            pos_weight=pos_weight,
            ablation_drop=group_name,
        )

        shap_group_sum = sum(shap_map[f] for f in logical_features) if shap_complete else None
        ap_drop = float(base_rec["ap_low"]) - float(rec_g["ap_low"])
        group_rows.append(
            {
                "group": group_name,
                "dropped_logical_features": list(logical_features),
                "dropped_column_count": len(base_cols) - len(cols),
                "remaining_feature_count": len(cols),
                "threshold": round(thresh_g, 6),
                "ap_low": rec_g["ap_low"],
                "roc_auc": rec_g["roc_auc"],
                "f1_low": rec_g["f1_low"],
                "brier": rec_g["brier"],
                "delta_ap_low": round(float(rec_g["ap_low"]) - float(base_rec["ap_low"]), 6),
                "delta_roc_auc": round(float(rec_g["roc_auc"]) - float(base_rec["roc_auc"]), 6),
                "delta_f1_low": round(float(rec_g["f1_low"]) - float(base_rec["f1_low"]), 6),
                "ap_drop": round(ap_drop, 6),
                "shap_group_mean_abs": round(shap_group_sum, 6) if shap_group_sum is not None else None,
                "train_seconds": round(sec_g, 4),
            }
        )

    # Rank groups by AP drop (1 = largest performance drop when omitted) and SHAP importance
    ablation_ranked = sorted(group_rows, key=lambda r: r["ap_drop"], reverse=True)
    shap_ranked = sorted(
        group_rows,
        key=lambda r: float(r["shap_group_mean_abs"] or 0.0),
        reverse=True,
    ) if shap_complete else []
    ab_rank_map = {r["group"]: idx + 1 for idx, r in enumerate(ablation_ranked)}
    sh_rank_map = {r["group"]: idx + 1 for idx, r in enumerate(shap_ranked)}
    for row in group_rows:
        row["ablation_rank"] = ab_rank_map[row["group"]]
        row["shap_rank"] = sh_rank_map[row["group"]] if shap_complete else None

    group_rows.sort(key=lambda r: r["ablation_rank"])
    if shap_complete:
        rho, p_val = _safe_spearman(
            [r["ap_drop"] for r in group_rows],
            [r["shap_group_mean_abs"] for r in group_rows],
        )
    else:
        rho, p_val = None, None

    return {
        "baseline": {
            "run_id": base_rec["run_id"],
            "feature_count": len(base_cols),
            "threshold": round(base_thresh, 6),
            "ap_low": base_rec["ap_low"],
            "roc_auc": base_rec["roc_auc"],
            "f1_low": base_rec["f1_low"],
            "brier": base_rec["brier"],
        },
        "groups": group_rows,
        "shap_reference_available": shap_complete,
        "shap_vs_ablation_spearman_rho": round(rho, 6) if rho is not None else None,
        "shap_vs_ablation_p_value": float(p_val) if p_val is not None else None,
        "most_critical_group": group_rows[0]["group"] if group_rows else None,
    }


def extract_leakage_signals_from_mongo(
    mongo_uri: str | None = None,
    mongo_db: str | None = None,
    orders_collection: str = "clean_orders",
    source_lineage: Mapping[str, Any] | None = None,
) -> pd.DataFrame:
    """Fetch leakage fields only from clean orders in the approved source run."""
    from pymongo import MongoClient

    if (
        not isinstance(source_lineage, Mapping)
        or not isinstance(source_lineage.get("source_run_id"), str)
        or not source_lineage.get("source_run_id")
        or not isinstance(source_lineage.get("source_data_version"), str)
        or not source_lineage.get("source_data_version")
    ):
        raise ValueError("Approved source lineage is required for Week 7 leakage reads.")

    uri = mongo_uri or os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
    db_name = mongo_db or os.getenv("MONGO_DATABASE", "olist")
    rows: list[dict[str, Any]] = []
    with MongoClient(uri, serverSelectionTimeoutMS=5_000) as client:
        coll = client[db_name][orders_collection]
        cursor = coll.find(
            {
                "order_status": "delivered",
                "source_run_id": source_lineage["source_run_id"],
                "data_version": source_lineage["source_data_version"],
            },
            {
                "_id": 0,
                "order_id": 1,
                "items.seller_id": 1,
                "reviews.review_id": 1,
                "reviews.answer_timestamp": 1,
                "reviews.comment_message": 1,
            },
        )
        for doc in cursor:
            oid = str(doc.get("order_id", ""))
            items = doc.get("items") or []
            seller_id = str(items[0].get("seller_id")) if items and items[0].get("seller_id") else "unknown"
            reviews = [r for r in (doc.get("reviews") or []) if isinstance(r, dict)]
            comment_len = 0.0
            if reviews:
                reviews.sort(
                    key=lambda r: (
                        r.get("answer_timestamp") or datetime.min.replace(tzinfo=timezone.utc),
                        str(r.get("review_id") or ""),
                    ),
                    reverse=True,
                )
                msg = reviews[0].get("comment_message")
                if isinstance(msg, str):
                    comment_len = float(len(msg.strip()))
            rows.append(
                {
                    "order_id": oid,
                    "seller_id": seller_id,
                    "review_comment_length": comment_len,
                }
            )
    return pd.DataFrame(rows)


def run_e4_leakage_demo(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    artifacts: dict[str, Any],
    xgb_params: Mapping[str, Any],
    *,
    leakage_lookup_df: pd.DataFrame | None = None,
    mongo_uri: str | None = None,
    mongo_db: str | None = None,
    source_lineage: Mapping[str, Any] | None = None,
    seed: int = 42,
    n_estimators: int = 1000,
    early_stopping_rounds: int = 50,
) -> dict[str, Any]:
    """E4: Demonstrate leakage inflation with `review_comment_length` and `seller_leaky_low_rate`."""
    # Verify normal leakage guard rejects leaked columns when allow_leakage_demo=False
    guard_blocked = False
    try:
        assert_no_leakage(["item_count", "review_comment_message"], "A", allow_leakage_demo=False)
    except ValueError:
        guard_blocked = True

    if leakage_lookup_df is None:
        leakage_lookup_df = extract_leakage_signals_from_mongo(
            mongo_uri=mongo_uri, mongo_db=mongo_db, source_lineage=source_lineage
        )
    if leakage_lookup_df.empty:
        raise RuntimeError("No approved clean-order rows were found for the Week 7 leakage experiment.")

    lk = leakage_lookup_df.copy()
    lk["order_id"] = lk["order_id"].astype(str)

    def _attach(df: pd.DataFrame) -> pd.DataFrame:
        merged = df.merge(lk, on="order_id", how="left")
        if "review_comment_length" not in merged.columns:
            merged["review_comment_length"] = 0.0
        merged["review_comment_length"] = (
            pd.to_numeric(merged["review_comment_length"], errors="coerce").fillna(0.0).astype(float)
        )
        if "seller_id" not in merged.columns:
            merged["seller_id"] = merged.get("seller_state", pd.Series("unknown", index=merged.index))
        merged["seller_id"] = merged["seller_id"].fillna("unknown").astype(str)
        return merged

    tr = _attach(train_df)
    va = _attach(val_df)
    te = _attach(test_df)

    # Compute intentional split-leaking seller low-rating rate across ALL splits (train + val + test)
    combined = pd.concat(
        [
            tr[["seller_id", "low_score_m0"]],
            va[["seller_id", "low_score_m0"]],
            te[["seller_id", "low_score_m0"]],
        ],
        ignore_index=True,
    )
    global_mean = float(combined["low_score_m0"].mean())
    seller_means = combined.groupby("seller_id")["low_score_m0"].mean().to_dict()
    for frame in (tr, va, te):
        frame["seller_leaky_low_rate"] = (
            frame["seller_id"].map(seller_means).fillna(global_mean).astype(float)
        )

    y_train = tr["low_score_m0"].to_numpy(dtype=np.int64)
    y_val = va["low_score_m0"].to_numpy(dtype=np.int64)
    y_test = te["low_score_m0"].to_numpy(dtype=np.int64)
    pos_weight = compute_class_weight_ratio(y_train)

    base_cols = resolve_feature_names(artifacts, "A")
    X_tr_base = transform_dataframe(tr, artifacts, scenario="A", return_numpy=False)[base_cols]
    X_va_base = transform_dataframe(va, artifacts, scenario="A", return_numpy=False)[base_cols]
    X_te_base = transform_dataframe(te, artifacts, scenario="A", return_numpy=False)[base_cols]

    variants_spec: list[tuple[str, str, list[str]]] = [
        ("clean_baseline", "Kịch bản A chuẩn (không rò rỉ)", []),
        (
            "leak_review_comment_length",
            "Rò rỉ hậu kiểm: + review_comment_length",
            ["review_comment_length"],
        ),
        (
            "leak_seller_leaky_low_rate",
            "Rò rỉ chia tập: + seller_leaky_low_rate (tính trên toàn bộ train+val+test)",
            ["seller_leaky_low_rate"],
        ),
        (
            "leak_combined",
            "Kết hợp cả 2 nguồn rò rỉ",
            ["review_comment_length", "seller_leaky_low_rate"],
        ),
    ]

    results: list[dict[str, Any]] = []
    baseline_metrics: dict[str, Any] | None = None

    for vid, label, extra_cols in variants_spec:
        feature_cols = [*base_cols, *extra_cols]
        assert_no_leakage(feature_cols, "A", allow_leakage_demo=bool(extra_cols))

        X_tr = X_tr_base.copy()
        X_va = X_va_base.copy()
        X_te = X_te_base.copy()
        for col in extra_cols:
            X_tr[col] = tr[col].to_numpy(dtype=np.float64)
            X_va[col] = va[col].to_numpy(dtype=np.float64)
            X_te[col] = te[col].to_numpy(dtype=np.float64)

        clf, y_prob_val, _, sec = _fit_xgb_with_params(
            X_tr.to_numpy(dtype=np.float64),
            y_train,
            X_va.to_numpy(dtype=np.float64),
            y_val,
            params=xgb_params,
            pos_weight=pos_weight,
            seed=seed,
            n_estimators=n_estimators,
            early_stopping_rounds=early_stopping_rounds,
        )
        y_prob_test = np.clip(
            clf.predict_proba(X_te.to_numpy(dtype=np.float64))[:, 1], 0.0, 1.0
        )
        rec, thresh = evaluate_and_package_run(
            run_id=f"e4_{vid}",
            model_name="xgb",
            model_family="xgboost",
            scenario="A",
            target="M0",
            variant="clean" if not extra_cols else "leaky_demo",
            split_mode="stratified",
            seed=seed,
            y_val=y_val,
            y_prob_val=y_prob_val,
            y_test=y_test,
            y_prob_test=y_prob_test,
            train_seconds=sec,
            hyperparameters=dict(xgb_params),
            feature_count=len(feature_cols),
            n_train=len(y_train),
            pos_weight=pos_weight,
        )
        if baseline_metrics is None:
            baseline_metrics = rec
        results.append(
            {
                "variant_id": vid,
                "label": label,
                "allow_leakage_demo": bool(extra_cols),
                "leaked_columns": extra_cols,
                "feature_count": len(feature_cols),
                "threshold": round(thresh, 6),
                "ap_low": rec["ap_low"],
                "roc_auc": rec["roc_auc"],
                "f1_low": rec["f1_low"],
                "precision_low": rec["precision_low"],
                "recall_low": rec["recall_low"],
                "brier": rec["brier"],
                "delta_ap_low": round(float(rec["ap_low"]) - float(baseline_metrics["ap_low"]), 6),
                "delta_roc_auc": round(float(rec["roc_auc"]) - float(baseline_metrics["roc_auc"]), 6),
                "delta_f1_low": round(float(rec["f1_low"]) - float(baseline_metrics["f1_low"]), 6),
            }
        )

    return {
        "leakage_guard_verified": guard_blocked,
        "n_unique_sellers_mapped": int(len(seller_means)),
        "variants": results,
    }


def _build_3tier_literature_table(
    m1_runs: Sequence[Mapping[str, Any]],
    experiments_json_path: Path = DEFAULT_EXPERIMENTS_JSON,
    source_metadata: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Package Spec §6.3 3-tier internal + external literature comparison table."""
    m0_runs: list[dict[str, Any]] = []
    if experiments_json_path.is_file() and source_metadata is not None:
        raw = json.loads(experiments_json_path.read_text(encoding="utf-8"))
        rows = raw.get("experiments") if isinstance(raw, dict) else None
        feature_run_ids = source_metadata.get("feature_run_ids")
        rows_match = isinstance(rows, list) and isinstance(feature_run_ids, Mapping) and all(
            isinstance(row, dict)
            and row.get("source_lineage") == source_metadata.get("source_lineage")
            and row.get("feature_run_id") == feature_run_ids.get(str(row.get("variant", "")).lower())
            and row.get("repair_run_id") == source_metadata.get("repair_run_id")
            for row in rows
        )
        if _matches_source_metadata(raw, source_metadata) and rows_match:
            m0_runs = [
                row for row in rows
                if row.get("variant") == "clean" and row.get("split_mode") == "stratified"
            ]

    def _find_m0(scen: str, model: str) -> dict[str, Any] | None:
        return next(
            (r for r in m0_runs if r.get("scenario") == scen and r.get("model_name") == model),
            None,
        )

    def _find_m1(scen: str, model: str) -> Mapping[str, Any] | None:
        return next(
            (r for r in m1_runs if r.get("scenario") == scen and r.get("model_name") == model),
            None,
        )

    m0_a_xgb = _find_m0("A", "xgb")
    m0_b_xgb = _find_m0("B", "xgb")
    m1_a_xgb = _find_m1("A", "xgb")
    m1_b_xgb = _find_m1("B", "xgb")

    rows: list[dict[str, Any]] = []
    if m0_a_xgb is not None:
        rows.append(
            {
                "tier": "Tier 1 — Internal (Controlled)",
                "benchmark": "Olist Scenario A · M0 (XGBoost Clean, pre-delivery)",
                "target": "M0 (1–2★ vs 4–5★)",
                "feature_scope": "Pre-delivery only (12 nhóm biến, 0 rò rỉ)",
                "ap_low": round(float(m0_a_xgb["ap_low"]), 4),
                "roc_auc": round(float(m0_a_xgb["roc_auc"]), 4),
                "f1_low": round(float(m0_a_xgb["f1_low"]), 4),
                "direct_apples_to_apples": True,
                "comparability_note": "Chuẩn nội bộ trước giao hàng; so sánh trực tiếp trên cùng tập kiểm thử.",
            }
        )
    if m0_b_xgb is not None:
        rows.append(
            {
                "tier": "Tier 1 — Internal (Controlled)",
                "benchmark": "Olist Scenario B · M0 (XGBoost Clean, post-delivery)",
                "target": "M0 (1–2★ vs 4–5★)",
                "feature_scope": "Pre-delivery + delivery_days, delay_days, is_late",
                "ap_low": round(float(m0_b_xgb["ap_low"]), 4),
                "roc_auc": round(float(m0_b_xgb["roc_auc"]), 4),
                "f1_low": round(float(m0_b_xgb["f1_low"]), 4),
                "direct_apples_to_apples": True,
                "comparability_note": "Cùng tập kiểm thử với Kịch bản A; cho thấy mức tăng do biến giao hàng thực tế.",
            }
        )
    if m1_a_xgb is not None:
        rows.append(
            {
                "tier": "Tier 1 — Internal (Controlled)",
                "benchmark": "Olist Scenario A · M1 (XGBoost Clean, pre-delivery)",
                "target": "M1 (1–2★ vs 3–5★)",
                "feature_scope": "Pre-delivery only (bao gồm đơn 3★ ở lớp 0)",
                "ap_low": round(float(m1_a_xgb["ap_low"]), 4),
                "roc_auc": round(float(m1_a_xgb["roc_auc"]), 4),
                "f1_low": round(float(m1_a_xgb["f1_low"]), 4),
                "direct_apples_to_apples": True,
                "comparability_note": "Đo độ nhạy nhãn khi giữ đánh giá 3★ (prevalence giảm từ ~14.0% xuống ~12.7%).",
            }
        )
    if m1_b_xgb is not None:
        rows.append(
            {
                "tier": "Tier 1 — Internal (Controlled)",
                "benchmark": "Olist Scenario B · M1 (XGBoost Clean, post-delivery)",
                "target": "M1 (1–2★ vs 3–5★)",
                "feature_scope": "Post-delivery (bao gồm đơn 3★ ở lớp 0)",
                "ap_low": round(float(m1_b_xgb["ap_low"]), 4),
                "roc_auc": round(float(m1_b_xgb["roc_auc"]), 4),
                "f1_low": round(float(m1_b_xgb["f1_low"]), 4),
                "direct_apples_to_apples": True,
                "comparability_note": "Đánh giá M1 sau giao hàng trên cùng split.",
            }
        )

    rows.append(
        {
            "tier": "Tier 2 — Conditional Literature",
            "benchmark": "Madane & Azeroual (2026) — Olist Ensemble Benchmarks",
            "target": "Low review / dissatisfaction (Olist)",
            "feature_scope": "Post-delivery & fulfillment features (tương đồng Kịch bản B)",
            "ap_low": None,
            "roc_auc": None,
            "f1_low": None,
            "reported_scope_summary": "Tree ensembles với biến thời gian giao thực tế thường đạt ROC-AUC ~0.76–0.85.",
            "direct_apples_to_apples": False,
            "comparability_note": (
                "So sánh có điều kiện: khác tỷ lệ chia tập, định nghĩa nhãn và đưa thông tin giao hàng sau đặt "
                "nên chỉ đối chiếu cấu trúc với Kịch bản B, không đối chiếu 1:1 với Kịch bản A."
            ),
        }
    )
    rows.append(
        {
            "tier": "Tier 3 — Methodological Contrast",
            "benchmark": "Zaghloul et al. (2024) — Olist Satisfaction Pipelines",
            "target": "Customer satisfaction classification",
            "feature_scope": "Phương pháp luận chọn đặc trưng, xử lý mất cân bằng & chống rò rỉ",
            "ap_low": None,
            "roc_auc": None,
            "f1_low": None,
            "reported_scope_summary": (
                "Các pipeline không tách rò rỉ hậu kiểm (comment text / thống kê seller toàn tập) có thể đẩy AUC > 0.85."
            ),
            "direct_apples_to_apples": False,
            "comparability_note": (
                "Khác biệt phương pháp: nghiên cứu này dùng PR-AUC (AP_low) làm thước đo chính cho lớp thiểu số ~13–14%, "
                "kiểm soát rò rỉ Tier R1/R2 (E4), holdout thời gian (E5) và hiệu chỉnh xác suất (E7)."
            ),
        }
    )
    return rows


def run_e6_m1_and_literature(
    *,
    xgb_params: Mapping[str, Any],
    spark_output_dir: Path = DEFAULT_SPARK_OUTPUT_DIR,
    splits_path: Path = DEFAULT_SPLITS_PATH,
    experiments_json_path: Path = DEFAULT_EXPERIMENTS_JSON,
    source_metadata: Mapping[str, Any] | None = None,
    feature_df_override: pd.DataFrame | None = None,
    splits_df_override: pd.DataFrame | None = None,
    seed: int = 42,
    rf_trees: int = 200,
    rf_max_depth: int = 14,
    xgb_estimators: int = 1000,
    xgb_early_stopping: int = 50,
) -> dict[str, Any]:
    """E6: Evaluate b0, b1, rf, xgb on M1 across Scenario A & B clean + 3-tier comparison."""
    m1_runs: list[dict[str, Any]] = []
    split_summary: dict[str, Any] = {}

    for scenario in ("A", "B"):
        train_df, val_df, test_df, ds_info = load_joined_dataset(
            variant="clean",
            target="M1",
            scenario=scenario,
            split_mode="stratified",
            spark_output_dir=spark_output_dir,
            splits_path=splits_path,
            feature_df=feature_df_override,
            splits_df=splits_df_override,
        )
        artifacts = fit_variant_preprocess_artifacts(train_df, "clean")
        feature_cols = resolve_feature_names(artifacts, scenario)
        X_train = transform_dataframe(train_df, artifacts, scenario=scenario, return_numpy=False)[feature_cols].to_numpy(dtype=np.float64)
        X_val = transform_dataframe(val_df, artifacts, scenario=scenario, return_numpy=False)[feature_cols].to_numpy(dtype=np.float64)
        X_test = transform_dataframe(test_df, artifacts, scenario=scenario, return_numpy=False)[feature_cols].to_numpy(dtype=np.float64)

        y_train = train_df["low_score_m1"].to_numpy(dtype=np.int64)
        y_val = val_df["low_score_m1"].to_numpy(dtype=np.int64)
        y_test = test_df["low_score_m1"].to_numpy(dtype=np.int64)
        pos_weight = compute_class_weight_ratio(y_train)

        if not split_summary:
            split_summary = {
                "n_train": len(y_train),
                "n_val": len(y_val),
                "n_test": len(y_test),
                "m1_prevalence_train": round(float(np.mean(y_train)), 6),
                "m1_prevalence_test": round(float(np.mean(y_test)), 6),
            }

        # b0
        t0 = time.perf_counter()
        pi_train = float(np.mean(y_train))
        prob_val_b0 = np.full(len(y_val), pi_train, dtype=np.float64)
        prob_test_b0 = np.full(len(y_test), pi_train, dtype=np.float64)
        rec_b0, _ = evaluate_and_package_run(
            run_id=f"b0_clean_m1_scen{scenario.lower()}_stratified_s{seed}",
            model_name="b0",
            model_family="baseline_majority",
            scenario=scenario,
            target="M1",
            variant="clean",
            split_mode="stratified",
            seed=seed,
            y_val=y_val,
            y_prob_val=prob_val_b0,
            y_test=y_test,
            y_prob_test=prob_test_b0,
            train_seconds=time.perf_counter() - t0,
            hyperparameters={"pi_train": round(pi_train, 6)},
            feature_count=len(feature_cols),
            n_train=len(y_train),
            pos_weight=pos_weight,
        )
        m1_runs.append(rec_b0)

        # b1: Logistic Regression
        t0 = time.perf_counter()
        lr_pipe = Pipeline(
            [
                ("scaler", StandardScaler()),
                ("lr", LogisticRegression(class_weight="balanced", max_iter=500, random_state=seed)),
            ]
        )
        lr_pipe.fit(X_train, y_train)
        prob_val_b1 = np.clip(lr_pipe.predict_proba(X_val)[:, 1], 0.0, 1.0)
        prob_test_b1 = np.clip(lr_pipe.predict_proba(X_test)[:, 1], 0.0, 1.0)
        rec_b1, _ = evaluate_and_package_run(
            run_id=f"b1_clean_m1_scen{scenario.lower()}_stratified_s{seed}",
            model_name="b1",
            model_family="logistic_regression",
            scenario=scenario,
            target="M1",
            variant="clean",
            split_mode="stratified",
            seed=seed,
            y_val=y_val,
            y_prob_val=prob_val_b1,
            y_test=y_test,
            y_prob_test=prob_test_b1,
            train_seconds=time.perf_counter() - t0,
            hyperparameters={"class_weight": "balanced", "max_iter": 500},
            feature_count=len(feature_cols),
            n_train=len(y_train),
            pos_weight=pos_weight,
        )
        m1_runs.append(rec_b1)

        # rf: Random Forest
        t0 = time.perf_counter()
        rf_clf = RandomForestClassifier(
            n_estimators=rf_trees,
            max_depth=rf_max_depth,
            max_features="sqrt",
            min_samples_leaf=5,
            class_weight="balanced",
            random_state=seed,
            n_jobs=-1,
        )
        rf_clf.fit(X_train, y_train)
        prob_val_rf = np.clip(rf_clf.predict_proba(X_val)[:, 1], 0.0, 1.0)
        prob_test_rf = np.clip(rf_clf.predict_proba(X_test)[:, 1], 0.0, 1.0)
        rec_rf, _ = evaluate_and_package_run(
            run_id=f"rf_clean_m1_scen{scenario.lower()}_stratified_s{seed}",
            model_name="rf",
            model_family="random_forest",
            scenario=scenario,
            target="M1",
            variant="clean",
            split_mode="stratified",
            seed=seed,
            y_val=y_val,
            y_prob_val=prob_val_rf,
            y_test=y_test,
            y_prob_test=prob_test_rf,
            train_seconds=time.perf_counter() - t0,
            hyperparameters={
                "n_estimators": rf_trees,
                "max_depth": rf_max_depth,
                "min_samples_leaf": 5,
                "class_weight": "balanced",
            },
            feature_count=len(feature_cols),
            n_train=len(y_train),
            pos_weight=pos_weight,
        )
        m1_runs.append(rec_rf)

        # xgb: XGBoost
        clf_xgb, prob_val_xgb, _, xgb_sec = _fit_xgb_with_params(
            X_train,
            y_train,
            X_val,
            y_val,
            params=xgb_params,
            pos_weight=pos_weight,
            seed=seed,
            n_estimators=xgb_estimators,
            early_stopping_rounds=xgb_early_stopping,
        )
        prob_test_xgb = np.clip(clf_xgb.predict_proba(X_test)[:, 1], 0.0, 1.0)
        rec_xgb, _ = evaluate_and_package_run(
            run_id=f"xgb_clean_m1_scen{scenario.lower()}_stratified_s{seed}",
            model_name="xgb",
            model_family="xgboost",
            scenario=scenario,
            target="M1",
            variant="clean",
            split_mode="stratified",
            seed=seed,
            y_val=y_val,
            y_prob_val=prob_val_xgb,
            y_test=y_test,
            y_prob_test=prob_test_xgb,
            train_seconds=xgb_sec,
            hyperparameters={**xgb_params, "scale_pos_weight": round(pos_weight, 4)},
            feature_count=len(feature_cols),
            n_train=len(y_train),
            pos_weight=pos_weight,
        )
        m1_runs.append(rec_xgb)

    if source_metadata is not None:
        for record in m1_runs:
            record.update({
                "source_lineage": source_metadata["source_lineage"],
                "feature_run_id": source_metadata["feature_run_ids"]["clean"],
                "repair_run_id": source_metadata["repair_run_id"],
                "data_version": source_metadata["source_lineage"]["source_data_version"],
            })

    # Compact summary without giant PR curves for Mongo/UI legibility
    compact_runs = [
        {k: v for k, v in rec.items() if k not in {"pr_curve", "calibration_bins"}}
        for rec in m1_runs
    ]
    return {
        "split_summary": split_summary,
        "m1_runs": compact_runs,
        "literature_3tier": _build_3tier_literature_table(
            compact_runs,
            experiments_json_path=experiments_json_path,
            source_metadata=source_metadata,
        ),
    }


def compute_ece(
    y_true: Sequence[int] | np.ndarray,
    y_prob: Sequence[float] | np.ndarray,
    n_bins: int = 10,
) -> float:
    """Compute 10-bin Expected Calibration Error (ECE)."""
    yt = np.asarray(y_true, dtype=np.int64)
    yp = np.clip(np.asarray(y_prob, dtype=np.float64), 0.0, 1.0)
    n = yt.size
    if n == 0:
        return 0.0
    bins = compute_calibration_bins(yt, yp, n_bins=n_bins)
    ece = 0.0
    for b in bins:
        ece += (int(b["count"]) / n) * abs(float(b["fraction_pos"]) - float(b["mean_pred"]))
    return float(ece)


def _predict_with_serving_or_fit(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    *,
    models_dir: Path,
    xgb_params: Mapping[str, Any],
    source_metadata: Mapping[str, Any] | None = None,
    seed: int = 42,
    n_estimators: int = 1000,
    early_stopping_rounds: int = 50,
) -> tuple[np.ndarray, np.ndarray, str]:
    """Predict val & test probabilities using active serving model (or fit Scenario A XGB)."""
    bundle_dir = models_dir / "xgb_scenario_a_m0_clean"
    if (bundle_dir / "model.json").is_file() and (bundle_dir / "preprocess.json").is_file():
        import xgboost as xgb

        preprocess = json.loads((bundle_dir / "preprocess.json").read_text(encoding="utf-8"))
        meta = json.loads((bundle_dir / "metadata.json").read_text(encoding="utf-8"))
        if source_metadata is not None and not _matches_source_metadata(meta, source_metadata):
            meta = {}
        if meta:
            transformer = FeatureTransformer(preprocess, scenario="A")
            booster = xgb.Booster()
            booster.load_model(str(bundle_dir / "model.json"))
            best_iter = meta.get("hyperparameters", {}).get("best_iteration")
            iter_range = (0, int(best_iter) + 1) if best_iter is not None else None
            kw = {"iteration_range": iter_range} if iter_range is not None else {}

            X_val = transformer.transform_batch(val_df.to_dict(orient="records"))
            X_test = transformer.transform_batch(test_df.to_dict(orient="records"))
            p_val = np.asarray(
                booster.predict(xgb.DMatrix(X_val, feature_names=transformer.feature_names), **kw),
                dtype=np.float64,
            )
            p_test = np.asarray(
                booster.predict(xgb.DMatrix(X_test, feature_names=transformer.feature_names), **kw),
                dtype=np.float64,
            )
            return np.clip(p_val, 0.0, 1.0), np.clip(p_test, 0.0, 1.0), "xgb_scenario_a_m0_clean"

    artifacts = fit_variant_preprocess_artifacts(train_df, "clean")
    cols = resolve_feature_names(artifacts, "A")
    X_tr = transform_dataframe(train_df, artifacts, scenario="A", return_numpy=False)[cols].to_numpy(dtype=np.float64)
    X_va = transform_dataframe(val_df, artifacts, scenario="A", return_numpy=False)[cols].to_numpy(dtype=np.float64)
    X_te = transform_dataframe(test_df, artifacts, scenario="A", return_numpy=False)[cols].to_numpy(dtype=np.float64)
    y_tr = train_df["low_score_m0"].to_numpy(dtype=np.int64)
    y_va = val_df["low_score_m0"].to_numpy(dtype=np.int64)
    clf, p_va, _, _ = _fit_xgb_with_params(
        X_tr,
        y_tr,
        X_va,
        y_va,
        params=xgb_params,
        pos_weight=compute_class_weight_ratio(y_tr),
        seed=seed,
        n_estimators=n_estimators,
        early_stopping_rounds=early_stopping_rounds,
    )
    p_te = np.clip(clf.predict_proba(X_te)[:, 1], 0.0, 1.0)
    return p_va, p_te, "xgb_scenario_a_m0_clean_fit"


def run_e7_threshold_and_calibration(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    *,
    models_dir: Path = DEFAULT_MODELS_DIR,
    xgb_params: Mapping[str, Any],
    source_metadata: Mapping[str, Any] | None = None,
    seed: int = 42,
    n_estimators: int = 1000,
    early_stopping_rounds: int = 50,
) -> dict[str, Any]:
    """E7: Threshold sweep on [0.05..0.95] + val-fitted Platt/Isotonic calibration."""
    y_val = val_df["low_score_m0"].to_numpy(dtype=np.int64)
    y_test = test_df["low_score_m0"].to_numpy(dtype=np.int64)

    p_val_raw, p_test_raw, model_source = _predict_with_serving_or_fit(
        train_df,
        val_df,
        test_df,
        models_dir=models_dir,
        xgb_params=xgb_params,
        source_metadata=source_metadata,
        seed=seed,
        n_estimators=n_estimators,
        early_stopping_rounds=early_stopping_rounds,
    )

    # 1. Threshold sweep on raw risk scores
    coarse_thresholds = np.round(np.linspace(0.05, 0.95, 19), 2)
    sweep_curve: list[dict[str, Any]] = []
    for t in coarse_thresholds:
        m_test = compute_metrics(y_test, p_test_raw, threshold=float(t))
        pos_rate = float(np.mean(p_test_raw >= float(t)))
        sweep_curve.append(
            {
                "threshold": float(t),
                "precision_low": round(float(m_test["precision_low"]), 6),
                "recall_low": round(float(m_test["recall_low"]), 6),
                "f1_low": round(float(m_test["f1_low"]), 6),
                "balanced_accuracy": round(float(m_test["balanced_accuracy"]), 6),
                "predicted_positive_rate": round(pos_rate, 6),
            }
        )

    fine_grid = np.round(np.linspace(0.05, 0.95, 181), 4)
    val_rows = []
    for t in fine_grid:
        mv = compute_metrics(y_val, p_val_raw, threshold=float(t))
        val_rows.append((float(t), mv))

    best_f1_t = select_best_threshold(y_val, p_val_raw, metric="f1_low", thresholds=fine_grid)["threshold"]

    rec_candidates = [(t, mv) for t, mv in val_rows if float(mv["recall_low"]) >= 0.70]
    if rec_candidates:
        rec_t, _ = max(
            rec_candidates,
            key=lambda item: (float(item[1]["precision_low"]), float(item[1]["f1_low"])),
        )
        rec_met = True
    else:
        rec_t, _ = max(val_rows, key=lambda item: (float(item[1]["recall_low"]), float(item[1]["f1_low"])))
        rec_met = False

    prec_candidates = [(t, mv) for t, mv in val_rows if float(mv["precision_low"]) >= 0.35]
    if prec_candidates:
        prec_t, _ = max(
            prec_candidates,
            key=lambda item: (float(item[1]["recall_low"]), float(item[1]["f1_low"])),
        )
        prec_met = True
    else:
        prec_t, _ = max(val_rows, key=lambda item: (float(item[1]["precision_low"]), float(item[1]["f1_low"])))
        prec_met = False

    operating_points = []
    for name, criterion, thr, met in (
        ("F1-optimal", "Tối đa hóa F1_low trên validation", float(best_f1_t), True),
        ("Recall >= 0.70", "Ưu tiên bắt đúng ca rủi ro (Recall ≥ 0.70)", float(rec_t), rec_met),
        ("Precision >= 0.35", "Ưu tiên độ chính xác cảnh báo (Precision ≥ 0.35)", float(prec_t), prec_met),
    ):
        mt = compute_metrics(y_test, p_test_raw, threshold=thr)
        operating_points.append(
            {
                "name": name,
                "criterion": criterion,
                "constraint_met_on_val": met,
                "threshold": round(thr, 4),
                "precision_low": round(float(mt["precision_low"]), 6),
                "recall_low": round(float(mt["recall_low"]), 6),
                "f1_low": round(float(mt["f1_low"]), 6),
                "balanced_accuracy": round(float(mt["balanced_accuracy"]), 6),
                "predicted_positive_rate": round(float(np.mean(p_test_raw >= thr)), 6),
            }
        )

    # 2. Calibration strictly fitted on val (zero test leakage)
    raw_f1_t = float(best_f1_t)
    platt_params = fit_platt_calibration(y_val, p_val_raw, raw_threshold=raw_f1_t)
    if platt_params is not None:
        p_test_platt = apply_platt_array(p_test_raw, platt_params)
    else:
        eps = 1e-6
        val_logits = logit(np.clip(p_val_raw, eps, 1.0 - eps)).reshape(-1, 1)
        test_logits = logit(np.clip(p_test_raw, eps, 1.0 - eps)).reshape(-1, 1)
        platt_lr = LogisticRegression(C=1e6, max_iter=500, solver="lbfgs")
        platt_lr.fit(val_logits, y_val)
        p_test_platt = np.clip(platt_lr.predict_proba(test_logits)[:, 1], 0.0, 1.0)

    iso_reg = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")
    iso_reg.fit(p_val_raw, y_val)
    p_test_iso = np.clip(iso_reg.predict(p_test_raw), 0.0, 1.0)

    calibration_methods = []
    for method_id, label, probs in (
        ("raw", "Raw XGBoost (chưa hiệu chỉnh)", p_test_raw),
        ("platt", "Platt Scaling (Sigmoid trên val)", p_test_platt),
        ("isotonic", "Isotonic Regression (trên val)", p_test_iso),
    ):
        m = compute_metrics(y_test, probs, threshold=0.5)
        ece = compute_ece(y_test, probs, n_bins=10)
        bins = compute_calibration_bins(y_test, probs, n_bins=10)
        calibration_methods.append(
            {
                "method": method_id,
                "label": label,
                "brier": round(float(m["brier"]), 6),
                "ece_10bin": round(ece, 6),
                "ap_low": round(float(m["ap_low"]), 6),
                "roc_auc": round(float(m["roc_auc"]), 6),
                "mean_pred_prob": round(float(np.mean(probs)), 6),
                "true_prevalence": round(float(np.mean(y_test)), 6),
                "calibration_bins": bins,
            }
        )

    return {
        "model_source": model_source,
        "n_val": int(len(y_val)),
        "n_test": int(len(y_test)),
        "sweep_curve": sweep_curve,
        "operating_points": operating_points,
        "calibration": {
            "fitted_strictly_on": "val",
            "evaluated_on": "test",
            "platt_params": platt_params,
            "methods": calibration_methods,
        },
    }


def apply_platt_to_serving_bundle(
    e7_result: Mapping[str, Any],
    *,
    models_dir: Path = DEFAULT_MODELS_DIR,
    source_metadata: Mapping[str, Any] | None = None,
    expected_model_id: str | None = None,
    extra_pt_paths: Sequence[Path] = (PROJECT_DIR / "04_ml" / "best.pt",),
) -> dict[str, Any]:
    """Persist val-fitted Platt calibration into the active serving bundle and `.pt` checkpoints."""
    cal_block = dict(e7_result.get("calibration", {}))
    platt_params = cal_block.get("platt_params")
    if not isinstance(platt_params, Mapping):
        return {"applied": False, "reason": "missing_platt_params"}

    methods = {str(m.get("method")): m for m in cal_block.get("methods", [])}
    raw_stats = methods.get("raw", {})
    platt_stats = methods.get("platt", {})

    cal_payload = {
        **dict(platt_params),
        "ece_before": raw_stats.get("ece_10bin"),
        "ece_after": platt_stats.get("ece_10bin"),
        "brier_before": raw_stats.get("brier"),
        "brier_after": platt_stats.get("brier"),
    }

    active_model_name = "xgb_scenario_a_m0_clean"
    active_file = models_dir / "active.json"
    if active_file.is_file():
        try:
            active_meta = json.loads(active_file.read_text(encoding="utf-8"))
            if active_meta.get("active_model"):
                active_model_name = str(active_meta["active_model"])
        except (OSError, ValueError):
            pass

    bundle_dir = models_dir / active_model_name
    if source_metadata is not None:
        bundle_metadata_path = bundle_dir / "metadata.json"
        bundle_metadata = (
            json.loads(bundle_metadata_path.read_text(encoding="utf-8"))
            if bundle_metadata_path.is_file() else None
        )
        if (
            (expected_model_id is not None and active_model_name != expected_model_id)
            or not _matches_source_metadata(bundle_metadata, source_metadata)
        ):
            raise RuntimeError("Refusing to apply Week 7 calibration to a serving bundle from another generation.")
    threshold_path = bundle_dir / "threshold.json"
    updated_files: list[str] = []

    raw_threshold_existing = 0.5
    if threshold_path.is_file():
        existing_thr = json.loads(threshold_path.read_text(encoding="utf-8"))
        raw_threshold_existing = float(
            existing_thr.get("raw_threshold", existing_thr.get("threshold", 0.5))
        )
        cal_thr = float(
            apply_platt_array([raw_threshold_existing], cal_payload)[0]
        )
        cal_payload["raw_threshold"] = round(raw_threshold_existing, 6)
        cal_payload["calibrated_threshold"] = round(cal_thr, 6)
        brier_after = platt_stats.get("brier")
        ece_after = platt_stats.get("ece_10bin")
        existing_thr.update(
            {
                "threshold": round(cal_thr, 6),
                "raw_threshold": round(raw_threshold_existing, 6),
                "brier_test": brier_after if brier_after is not None else existing_thr.get("brier_test"),
                "calibration": cal_payload,
                "calibration_note": (
                    f"Đã hiệu chỉnh xác suất bằng Platt Scaling trên tập val "
                    f"(ECE 10-bin = {ece_after:.4f}, Brier = {brier_after:.4f}; "
                    f"ngưỡng F1 gốc {raw_threshold_existing:.2f} → {cal_thr:.3f})."
                    if ece_after is not None and brier_after is not None
                    else "Đã hiệu chỉnh xác suất bằng Platt Scaling trên tập val."
                ),
            }
        )
        threshold_path.write_text(
            json.dumps(existing_thr, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        updated_files.append(str(threshold_path))

    pt_candidates = [models_dir / "best.pt", *list(extra_pt_paths)]
    seen_pt: set[Path] = set()
    for pt_path in pt_candidates:
        resolved = pt_path.resolve()
        if resolved in seen_pt or not pt_path.is_file():
            continue
        seen_pt.add(resolved)
        ckpt = load_pt_checkpoint(pt_path)
        if ckpt.get("format_version") != CHECKPOINT_FORMAT_VERSION:
            continue
        if source_metadata is not None and not _matches_source_metadata(ckpt, source_metadata):
            continue
        thr_block = dict(ckpt.get("threshold") or {})
        raw_t_pt = float(thr_block.get("raw_threshold", thr_block.get("threshold", raw_threshold_existing)))
        cal_t_pt = float(apply_platt_array([raw_t_pt], cal_payload)[0])
        brier_after = platt_stats.get("brier")
        ece_after = platt_stats.get("ece_10bin")
        thr_block.update(
            {
                "threshold": round(cal_t_pt, 6),
                "raw_threshold": round(raw_t_pt, 6),
                "brier_test": brier_after if brier_after is not None else thr_block.get("brier_test"),
                "calibration": {
                    **cal_payload,
                    "raw_threshold": round(raw_t_pt, 6),
                    "calibrated_threshold": round(cal_t_pt, 6),
                },
                "calibration_note": (
                    f"Đã hiệu chỉnh xác suất bằng Platt Scaling trên tập val "
                    f"(ECE 10-bin = {ece_after:.4f}, Brier = {brier_after:.4f}; "
                    f"ngưỡng F1 gốc {raw_t_pt:.2f} → {cal_t_pt:.3f})."
                    if ece_after is not None and brier_after is not None
                    else "Đã hiệu chỉnh xác suất bằng Platt Scaling trên tập val."
                ),
            }
        )
        ckpt["threshold"] = thr_block
        save_pt_checkpoint(ckpt, pt_path)
        updated_files.append(str(pt_path))

    return {
        "applied": bool(updated_files),
        "updated_files": updated_files,
        "calibration": cal_payload,
    }


def run_all_week7_experiments(
    *,
    spark_output_dir: Path = DEFAULT_SPARK_OUTPUT_DIR,
    splits_path: Path = DEFAULT_SPLITS_PATH,
    models_dir: Path = DEFAULT_MODELS_DIR,
    ml_output_dir: Path = DEFAULT_ML_OUTPUT_DIR,
    output_path: Path = DEFAULT_WEEK7_OUT,
    write_mongo: bool = False,
    mongo_uri: str | None = None,
    mongo_db: str | None = None,
    apply_platt_to_serving: bool = False,
    seed: int = 42,
) -> dict[str, Any]:
    """Execute E3, E4, E6, E7 end-to-end and persist JSON + optional MongoDB document."""
    t0 = time.perf_counter()
    active_mongo_uri = mongo_uri or os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
    active_database = mongo_db or os.getenv("MONGO_DATABASE", "olist")
    source_metadata = _resolve_training_source_metadata(
        active_mongo_uri,
        active_database,
        spark_output_dir,
        splits_path,
    )
    xgb_params = load_tuned_xgb_params(models_dir, source_metadata=source_metadata)

    train_df, val_df, test_df, _ = load_joined_dataset(
        variant="clean",
        target="M0",
        scenario="A",
        split_mode="stratified",
        spark_output_dir=spark_output_dir,
        splits_path=splits_path,
    )
    artifacts = fit_variant_preprocess_artifacts(train_df, "clean")

    e3 = run_e3_ablation(
        train_df,
        val_df,
        test_df,
        artifacts,
        xgb_params,
        shap_summary_path=ml_output_dir / "shap_summary.json",
        source_metadata=source_metadata,
        seed=seed,
    )
    e4 = run_e4_leakage_demo(
        train_df,
        val_df,
        test_df,
        artifacts,
        xgb_params,
        mongo_uri=mongo_uri,
        mongo_db=mongo_db,
        source_lineage=source_metadata["source_lineage"],
        seed=seed,
    )
    e6 = run_e6_m1_and_literature(
        xgb_params=xgb_params,
        spark_output_dir=spark_output_dir,
        splits_path=splits_path,
        experiments_json_path=ml_output_dir / "experiment_results.json",
        source_metadata=source_metadata,
        seed=seed,
    )
    e7 = run_e7_threshold_and_calibration(
        train_df,
        val_df,
        test_df,
        models_dir=models_dir,
        xgb_params=xgb_params,
        source_metadata=source_metadata,
        seed=seed,
    )

    if apply_platt_to_serving:
        if e7.get("model_source") != "xgb_scenario_a_m0_clean":
            raise RuntimeError("Week 7 calibration was fit on a temporary model; serving bundle update was skipped.")
        serving_update = apply_platt_to_serving_bundle(
            e7,
            models_dir=models_dir,
            source_metadata=source_metadata,
            expected_model_id=str(e7["model_source"]),
        )
    else:
        serving_update = {"applied": False}

    confirmed_metadata = _resolve_training_source_metadata(
        active_mongo_uri,
        active_database,
        spark_output_dir,
        splits_path,
    )
    if confirmed_metadata != source_metadata:
        raise RuntimeError("Approved source, feature, or split generation changed during Week 7; outputs were not published.")

    payload = {
        "_id": "week7_ml_experiments",
        **source_metadata,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "scenario_reference": "A_M0_clean",
        "e3_ablation": e3,
        "e4_leakage_demo": e4,
        "e6_m1_and_literature": e6,
        "e7_threshold_calibration": e7,
        "serving_calibration_update": serving_update,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    disk_payload = {k: v for k, v in payload.items() if k != "_id"}
    output_path.write_text(json.dumps(disk_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if write_mongo:
        from pymongo import MongoClient

        uri = mongo_uri or os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
        db_name = mongo_db or os.getenv("MONGO_DATABASE", "olist")
        with MongoClient(uri, serverSelectionTimeoutMS=5_000) as client:
            client.admin.command("ping")
            coll = client[db_name]["week7_experiments"]
            coll.replace_one({"_id": "week7_ml_experiments"}, payload, upsert=True)

    return disk_payload


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Week 7 ML experiments (E3, E4, E6, E7) without modifying Weeks 1-6 runs."
    )
    parser.add_argument("--spark-output-dir", type=Path, default=DEFAULT_SPARK_OUTPUT_DIR)
    parser.add_argument("--splits-path", type=Path, default=DEFAULT_SPLITS_PATH)
    parser.add_argument("--models-dir", type=Path, default=DEFAULT_MODELS_DIR)
    parser.add_argument("--ml-output-dir", type=Path, default=DEFAULT_ML_OUTPUT_DIR)
    parser.add_argument("--output-path", type=Path, default=DEFAULT_WEEK7_OUT)
    parser.add_argument("--mongo-uri", default=None)
    parser.add_argument("--database", default=None)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--write-mongo",
        action="store_true",
        help="Write structured output to MongoDB collection `week7_experiments`.",
    )
    parser.add_argument(
        "--apply-platt-to-serving",
        action="store_true",
        help="Persist val-fitted Platt calibration onto active serving `threshold.json` and `best.pt`.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    res = run_all_week7_experiments(
        spark_output_dir=args.spark_output_dir,
        splits_path=args.splits_path,
        models_dir=args.models_dir,
        ml_output_dir=args.ml_output_dir,
        output_path=args.output_path,
        write_mongo=args.write_mongo,
        mongo_uri=args.mongo_uri,
        mongo_db=args.database,
        apply_platt_to_serving=args.apply_platt_to_serving,
        seed=args.seed,
    )
    summary = {
        "elapsed_seconds": res["elapsed_seconds"],
        "e3_top_group": res["e3_ablation"]["most_critical_group"],
        "e3_spearman_rho": res["e3_ablation"]["shap_vs_ablation_spearman_rho"],
        "e4_variants": [
            (v["variant_id"], v["ap_low"], v["roc_auc"])
            for v in res["e4_leakage_demo"]["variants"]
        ],
        "e6_m1_runs": len(res["e6_m1_and_literature"]["m1_runs"]),
        "e7_calibration": [
            (c["method"], c["ece_10bin"], c["brier"])
            for c in res["e7_threshold_calibration"]["calibration"]["methods"]
        ],
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
