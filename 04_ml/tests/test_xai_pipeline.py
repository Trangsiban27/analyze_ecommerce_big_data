"""Automated unit and integration tests for Week 6 XAI & DeLong deliverables.

Covers:
1. `02_spark/shap_batch.py`: bundle loading (dir & `best.pt`), Spark `mapInPandas`
   end-to-end TreeExplainer SHAP computation, additivity (< 1e-4), grouped
   Vietnamese `contributions` parity, compact `shap_summary` + `shap_values` schemas.
2. `04_ml/explain_eval.py`: E11 R odds-ratio alignment (H6), 5-seed XGBoost +
   RandomForest Spearman stability (H7), and grouped `average_precision` permutation importance.
3. `03_r_analysis/model_comparison.R`: CLI Parquet/CSV ingestion, exact base-R
   DeLong (1988) calculation verified against an independent Python reference,
   and `.csv`/`.json` outputs.
"""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from scipy import stats

PROJECT_DIR = Path(__file__).resolve().parents[2]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))
if str(PROJECT_DIR / "04_ml") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "04_ml"))
if str(PROJECT_DIR / "api") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "api"))

from app.ml.explainers import FEATURE_LABELS_VI as API_FEATURE_LABELS_VI  # noqa: E402
from explain_eval import (  # noqa: E402
    aggregate_r_odds_ratios,
    compute_grouped_permutation_importance,
    evaluate_r_shap_alignment,
    run_xai_evaluation,
)
from features.checkpoint import CHECKPOINT_FORMAT_VERSION, save_pt_checkpoint  # noqa: E402
from make_splits import build_splits  # noqa: E402
from train_serving import train_and_export_serving_bundle  # noqa: E402

_shap_batch_mod = importlib.import_module("02_spark.shap_batch")
_spark_session_mod = importlib.import_module("02_spark.spark_session")


def _make_synthetic_xai_dataset(n: int = 260, seed: int = 42) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    dates = pd.to_datetime("2018-01-01", utc=True) + pd.to_timedelta(
        np.linspace(0, 220, n).astype(int), unit="D"
    )
    seller_cnt = rng.choice([1, 2, 3], size=n, p=[0.65, 0.25, 0.10]).astype(float)
    item_cnt = rng.choice([1, 2, 3], size=n, p=[0.70, 0.20, 0.10]).astype(float)
    distance = np.round(rng.gamma(shape=2.0, scale=280.0, size=n), 2)
    est_days = np.round(rng.uniform(7.0, 38.0, size=n), 2)
    total_price = np.round(rng.lognormal(mean=4.4, sigma=0.6, size=n), 2)
    total_freight = np.round(rng.lognormal(mean=2.8, sigma=0.45, size=n), 2)
    same_state = (rng.random(n) < 0.38).astype(float)
    max_installments = rng.integers(1, 11, size=n).astype(float)
    is_late = (rng.random(n) < np.where(seller_cnt > 1, 0.45, 0.14)).astype(float)
    delay_days = np.where(
        is_late == 1.0,
        rng.integers(1, 15, size=n),
        -rng.integers(1, 15, size=n),
    ).astype(float)
    delivery_days = np.maximum(1.0, est_days + delay_days)

    states = rng.choice(["SP", "RJ", "MG", "BA"], size=n, p=[0.45, 0.25, 0.20, 0.10])
    cats = rng.choice(["bed_bath_table", "health_beauty", "watches_gifts"], size=n)
    payments = rng.choice(["credit_card", "boleto", "voucher"], size=n, p=[0.70, 0.20, 0.10])

    def _z(arr: np.ndarray) -> np.ndarray:
        return (arr - np.mean(arr)) / (np.std(arr) + 1e-9)

    # Zero-mean graded contributions across features -> clear, non-saturated ranks
    risk_logit = (
        -0.8
        + 1.40 * _z(distance)
        + 1.10 * _z(est_days)
        + 0.85 * _z(seller_cnt)
        + 0.65 * _z(total_freight)
        - 0.50 * _z(same_state)
        + 0.35 * _z(item_cnt)
        + 0.25 * _z(total_price)
        + 0.15 * _z(max_installments)
        + 0.10 * np.where(states == "RJ", 1.0, 0.0)
    )
    probs = 1.0 / (1.0 + np.exp(-risk_logit))
    is_low = (rng.random(n) < probs).astype(int)
    scores = np.where(is_low == 1, rng.choice([1, 2], size=n), rng.choice([4, 5], size=n))
    n_three = max(12, n // 20)
    scores[:n_three] = 3
    scores[n_three : 2 * n_three] = 2

    feat_df = pd.DataFrame(
        {
            "order_id": [f"syn_xai_{i:04d}" for i in range(n)],
            "customer_state": states.astype(object),
            "seller_state": rng.choice(["SP", "RJ"], size=n).astype(object),
            "most_expensive_item_category": cats.astype(object),
            "main_payment_method": payments.astype(object),
            "item_count": item_cnt,
            "seller_count": seller_cnt,
            "total_price": total_price,
            "total_freight": total_freight,
            "max_distance_km": distance,
            "est_days": est_days,
            "same_state_flag": same_state,
            "max_installments": max_installments,
            "delivery_days": delivery_days,
            "delay_days": delay_days,
            "is_late": is_late,
            "review_score": scores.astype(float),
            "low_score_m0": np.where(scores == 3, np.nan, np.where(scores <= 2, 1.0, 0.0)),
            "low_score_m1": np.where(scores <= 2, 1.0, 0.0),
            "purchase_timestamp": dates.tz_localize(None),
        }
    )
    splits_df = build_splits(feat_df, source_label="clean_orders", seed=seed)
    return feat_df, splits_df


def _delong_reference_python(
    y_true: np.ndarray,
    score_a: np.ndarray,
    score_b: np.ndarray,
) -> dict[str, float]:
    """Independent Python DeLong (1988) paired ROC-AUC test reference."""
    y = np.asarray(y_true, dtype=np.int64)
    sa = np.asarray(score_a, dtype=np.float64)
    sb = np.asarray(score_b, dtype=np.float64)

    def _comp(scores: np.ndarray) -> tuple[float, np.ndarray, np.ndarray, int, int]:
        pos = scores[y == 1]
        neg = scores[y == 0]
        m, n = len(pos), len(neg)
        tz = stats.rankdata(np.concatenate([pos, neg]), method="average")
        tx = stats.rankdata(pos, method="average")
        ty = stats.rankdata(neg, method="average")
        v10 = (tz[:m] - tx) / n
        v01 = 1.0 - (tz[m:] - ty) / m
        return float(np.mean(v10)), v10, v01, m, n

    auc_a, v10_a, v01_a, m, n = _comp(sa)
    auc_b, v10_b, v01_b, _, _ = _comp(sb)
    s10 = np.cov(np.vstack([v10_a, v10_b]), ddof=1)
    s01 = np.cov(np.vstack([v01_a, v01_b]), ddof=1)
    s = s10 / m + s01 / n
    var_diff = float(s[0, 0] + s[1, 1] - 2.0 * s[0, 1])
    se = float(np.sqrt(max(0.0, var_diff)))
    diff = auc_b - auc_a
    z = diff / se if se > 1e-15 else 0.0
    p = float(2.0 * stats.norm.sf(abs(z)))
    return {
        "auc_a": auc_a,
        "auc_b": auc_b,
        "auc_diff": diff,
        "se_diff": se,
        "z_stat": z,
        "p_value": p,
    }


def test_shap_batch_labels_and_pt_bundle_loader(tmp_path: Path) -> None:
    assert _shap_batch_mod.FEATURE_LABELS_VI == API_FEATURE_LABELS_VI

    feat_df, splits_df = _make_synthetic_xai_dataset(n=200, seed=11)
    models_dir = tmp_path / "models"
    res = train_and_export_serving_bundle(
        model_type="xgb",
        scenario="A",
        target="M0",
        variant="clean",
        seed=42,
        xgb_estimators=20,
        xgb_early_stopping=5,
        models_dir=models_dir,
        feature_df_override=feat_df,
        splits_df_override=splits_df,
    )
    bundle_dir = Path(res["bundle_dir"])
    pt_path = tmp_path / "only_pt" / "best.pt"
    save_pt_checkpoint(
        {
            "format_version": CHECKPOINT_FORMAT_VERSION,
            "model_id": res["model_id"],
            "model_family": "xgboost",
            "model_file": "model.json",
            "model_bytes": (bundle_dir / "model.json").read_bytes(),
            "preprocess": json.loads((bundle_dir / "preprocess.json").read_text(encoding="utf-8")),
            "threshold": json.loads((bundle_dir / "threshold.json").read_text(encoding="utf-8")),
            "metadata": json.loads((bundle_dir / "metadata.json").read_text(encoding="utf-8")),
        },
        pt_path,
    )

    dir_payload = _shap_batch_mod.load_serializable_bundle_payload(models_dir)
    pt_payload = _shap_batch_mod.load_serializable_bundle_payload(pt_path)
    assert dir_payload["model_id"] == pt_payload["model_id"] == res["model_id"]
    assert isinstance(pt_payload["model_bytes"], bytes)
    assert isinstance(pt_payload["preprocess_json"], str)
    assert dir_payload["threshold"] == pytest.approx(pt_payload["threshold"])


@pytest.mark.parametrize("model_type", ["xgb", "rf"])
def test_shap_batch_spark_map_in_pandas_end_to_end(tmp_path: Path, model_type: str) -> None:
    import os
    from pyspark.sql import SparkSession

    os.environ["PYSPARK_PYTHON"] = sys.executable
    os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable
    _spark_session_mod.configure_java_runtime()

    feat_df, splits_df = _make_synthetic_xai_dataset(n=220, seed=42)
    # Also verify compatibility with `split_stratified` column name
    splits_renamed = splits_df.rename(columns={"split": "split_stratified"})

    models_dir = tmp_path / "models"
    train_and_export_serving_bundle(
        model_type=model_type,
        scenario="A",
        target="M0",
        variant="clean",
        seed=42,
        rf_trees=16,
        rf_max_depth=5,
        xgb_estimators=24,
        xgb_early_stopping=6,
        models_dir=models_dir,
        feature_df_override=feat_df,
        splits_df_override=splits_df,
    )

    spark = (
        SparkSession.builder.master("local[2]")
        .appName(f"olist-shap-test-{model_type}")
        .config("spark.pyspark.python", sys.executable)
        .config("spark.pyspark.driver.python", sys.executable)
        .config("spark.sql.session.timeZone", _spark_session_mod.SPARK_SQL_TIMEZONE)
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.sql.execution.arrow.pyspark.enabled", "true")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )
    out_dir = tmp_path / "out"
    try:
        res = _shap_batch_mod.run_shap_batch(
            models_dir=models_dir,
            output_dir=out_dir,
            partitions=2,
            seq_benchmark_limit=None,
            write_parquet=True,
            write_mongo=False,
            feature_df_override=feat_df,
            splits_df_override=splits_renamed,
            spark_session_override=spark,
        )
    finally:
        spark.stop()

    assert res["additivity"]["verified"] is True
    assert res["additivity"]["max_raw_error"] < 1e-4
    assert res["timing_benchmark"]["sequential_is_full_test"] is True
    assert res["timing_benchmark"]["spark_elapsed_seconds"] > 0.0
    assert res["timing_benchmark"]["sequential_elapsed_seconds"] > 0.0

    summary_path = Path(res["paths"]["shap_summary_json"])
    pq_path = Path(res["paths"]["shap_values_parquet"])
    assert summary_path.is_file()
    assert pq_path.is_file()

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert len(summary["global_importance"]) == 12
    assert summary["beeswarm_sample"]["sample_size"] <= 2000
    assert summary["dependence"]["points_per_feature"] <= 400
    assert set(summary["outcome_groups"].keys()) == {"TP", "FP", "FN", "TN"}

    sv_df = pd.read_parquet(pq_path)
    assert len(sv_df) == res["n_test"]
    assert set(sv_df["outcome_group"].unique()).issubset({"TP", "FP", "FN", "TN"})

    # Verify grouped contributions schema & exact per-order additivity
    for row in sv_df.head(10).itertuples(index=False):
        contribs = json.loads(row.contributions_json)
        assert len(contribs) == 12
        abs_vals = [c["abs_shap"] for c in contribs]
        assert abs_vals == sorted(abs_vals, reverse=True)
        for item in contribs:
            assert {"feature", "label", "display_value", "shap_value", "abs_shap", "direction"}.issubset(
                item.keys()
            )
            assert item["label"] == API_FEATURE_LABELS_VI[item["feature"]]
            assert "__" not in item["feature"]
        sum_phi = sum(float(c["shap_value"]) for c in contribs)
        assert abs((float(row.base_value) + sum_phi) - float(row.raw_output)) < 1e-4


def test_explain_eval_e11_synthetic(tmp_path: Path) -> None:
    feat_df, splits_df = _make_synthetic_xai_dataset(n=1200, seed=42)

    # Synthetic R odds ratios matching `explanatory_logit_m1_scenario_a_or.json` structure
    r_or_a = [
        {"term": "(Intercept)", "estimate": -2.2, "odds_ratio": float(np.exp(-2.2)), "p_value": 1e-10, "significant_005": True},
        {"term": "seller_count", "estimate": 1.35, "odds_ratio": float(np.exp(1.35)), "p_value": 1e-12, "significant_005": True},
        {"term": "log1p_max_distance_km", "estimate": 0.48, "odds_ratio": float(np.exp(0.48)), "p_value": 1e-8, "significant_005": True},
        {"term": "same_state_flag", "estimate": -0.65, "odds_ratio": float(np.exp(-0.65)), "p_value": 1e-6, "significant_005": True},
        {"term": "log1p_total_freight", "estimate": 0.35, "odds_ratio": float(np.exp(0.35)), "p_value": 1e-4, "significant_005": True},
        {"term": "est_days", "estimate": 0.055, "odds_ratio": float(np.exp(0.055)), "p_value": 1e-5, "significant_005": True},
        {"term": "item_count", "estimate": 0.25, "odds_ratio": float(np.exp(0.25)), "p_value": 0.01, "significant_005": True},
        {"term": "log1p_total_price", "estimate": 0.02, "odds_ratio": float(np.exp(0.02)), "p_value": 0.4, "significant_005": False},
        {"term": "freight_ratio", "estimate": 0.03, "odds_ratio": float(np.exp(0.03)), "p_value": 0.5, "significant_005": False},
        {"term": "max_installments", "estimate": 0.01, "odds_ratio": float(np.exp(0.01)), "p_value": 0.6, "significant_005": False},
        {"term": "state_groupedRJ", "estimate": 0.08, "odds_ratio": float(np.exp(0.08)), "p_value": 0.3, "significant_005": False},
        {"term": "category_groupedhealth_beauty", "estimate": -0.05, "odds_ratio": float(np.exp(-0.05)), "p_value": 0.4, "significant_005": False},
        {"term": "payment_groupedboleto", "estimate": 0.02, "odds_ratio": float(np.exp(0.02)), "p_value": 0.7, "significant_005": False},
    ]
    r_or_b = list(r_or_a) + [
        {"term": "is_late", "estimate": 2.1, "odds_ratio": float(np.exp(2.1)), "p_value": 1e-20, "significant_005": True},
        {"term": "delay_days", "estimate": 0.04, "odds_ratio": float(np.exp(0.04)), "p_value": 1e-10, "significant_005": True},
    ]

    # Provide matching synthetic global shap_summary.json
    shap_summary_path = tmp_path / "shap_summary.json"
    shap_summary_path.write_text(
        json.dumps(
            {
                "global_importance": [
                    {"feature": "max_distance_km", "mean_abs_shap": 0.45},
                    {"feature": "est_days", "mean_abs_shap": 0.38},
                    {"feature": "seller_count", "mean_abs_shap": 0.34},
                    {"feature": "same_state_flag", "mean_abs_shap": 0.25},
                    {"feature": "total_freight", "mean_abs_shap": 0.21},
                    {"feature": "item_count", "mean_abs_shap": 0.14},
                    {"feature": "total_price", "mean_abs_shap": 0.08},
                    {"feature": "freight_ratio", "mean_abs_shap": 0.06},
                    {"feature": "max_installments", "mean_abs_shap": 0.04},
                    {"feature": "customer_state", "mean_abs_shap": 0.03},
                    {"feature": "most_expensive_item_category", "mean_abs_shap": 0.02},
                    {"feature": "main_payment_method", "mean_abs_shap": 0.01},
                ]
            }
        ),
        encoding="utf-8",
    )

    # Sanity-check standalone helpers first
    agg = aggregate_r_odds_ratios(r_or_a)
    assert len(agg) == 12
    assert agg["seller_count"]["max_abs_log_or"] == pytest.approx(1.35)
    h6_direct = evaluate_r_shap_alignment(
        {r["feature"]: r["mean_abs_shap"] for r in json.loads(shap_summary_path.read_text())["global_importance"]},
        r_or_a,
        r_or_b,
    )
    assert h6_direct["top5_overlap_max"] >= 4
    assert h6_direct["h6_passed"] is True

    out_path = tmp_path / "xai_validation.json"
    res = run_xai_evaluation(
        shap_summary_path=shap_summary_path,
        output_path=out_path,
        xgb_seeds=(42, 1024, 2026, 7, 99),
        xgb_estimators=80,
        xgb_early_stopping=15,
        rf_trees=32,
        rf_max_depth=6,
        perm_repeats=5,
        write_mongo=False,
        feature_df_override=feat_df,
        splits_df_override=splits_df,
        r_or_a_override=r_or_a,
        r_or_b_override=r_or_b,
    )

    assert out_path.is_file()
    assert res["doc_type"] == "validation_e11"
    assert len(res["h7_stability"]["xgb_pairwise_spearman"]) == 10
    assert res["h7_stability"]["xgb_min_rho"] > 0.9
    assert res["h7_stability"]["h7_xgb_passed"] is True
    assert res["h7_stability"]["rf_vs_xgb"]["spearman_rho"] > 0.7
    assert res["h7_stability"]["rf_vs_xgb"]["h7_rf_xgb_passed"] is True
    assert res["permutation_importance"]["scorer"] == "average_precision"
    assert len(res["permutation_importance"]["rankings"]) == 12
    assert res["permutation_importance"]["spearman_vs_shap_rho"] > 0.5

    # Verify grouped permutation importance helper directly on linear scorer
    rng = np.random.default_rng(0)
    X_syn = rng.normal(size=(120, 4))
    y_syn = (2.5 * X_syn[:, 0] + 0.1 * X_syn[:, 1] > 0).astype(int)
    perm_res = compute_grouped_permutation_importance(
        predict_proba_fn=lambda mat: 1.0 / (1.0 + np.exp(-3.0 * mat[:, 0])),
        X_test=X_syn,
        y_test=y_syn,
        feature_names=["sig", "cat__a", "cat__b", "noise"],
        group_map={"sig": ["sig"], "cat": ["cat__a", "cat__b"], "noise": ["noise"]},
        n_repeats=3,
        seed=42,
    )
    assert perm_res["rankings"][0]["feature"] == "sig"
    assert perm_res["rankings"][0]["importance_mean"] > 0.1


def test_model_comparison_r_delong_and_outputs(tmp_path: Path) -> None:
    rng = np.random.default_rng(123)
    n_clean = 300
    n_raw = 280
    order_ids = [f"ord_{i:05d}" for i in range(n_clean)]
    y = rng.integers(0, 2, size=n_clean)

    # Construct correlated scores with distinct ROC-AUCs
    base_sig = y * 1.1 + rng.normal(0, 1.0, size=n_clean)
    b_extra = y * 1.3 + rng.normal(0, 0.4, size=n_clean)
    scores_map = {
        ("b1", "A", "clean"): 1.0 / (1.0 + np.exp(-(0.55 * base_sig + rng.normal(0, 0.55, n_clean)))),
        ("b3", "A", "clean"): 1.0 / (1.0 + np.exp(-(0.85 * base_sig + rng.normal(0, 0.35, n_clean)))),
        ("rf", "A", "clean"): 1.0 / (1.0 + np.exp(-(0.90 * base_sig + rng.normal(0, 0.30, n_clean)))),
        ("xgb", "A", "clean"): 1.0 / (1.0 + np.exp(-(1.05 * base_sig + rng.normal(0, 0.25, n_clean)))),
        ("mlp", "A", "clean"): 1.0 / (1.0 + np.exp(-(0.70 * base_sig + rng.normal(0, 0.40, n_clean)))),
        ("xgb", "B", "clean"): 1.0 / (1.0 + np.exp(-(1.10 * base_sig + 1.15 * b_extra))),
        ("xgb", "A", "raw"): 1.0 / (1.0 + np.exp(-(0.95 * base_sig + rng.normal(0, 0.28, n_clean)))),
    }

    frames = []
    for (m, scen, var), sc in scores_map.items():
        limit = n_raw if var == "raw" else n_clean
        frames.append(
            pd.DataFrame(
                {
                    "order_id": order_ids[:limit],
                    "run_id": f"{m}_{var}_m0_scen{scen.lower()}_stratified_s42",
                    "model_name": m,
                    "split": "test",
                    "target": "M0",
                    "scenario": scen,
                    "variant": var,
                    "y_true": y[:limit],
                    "risk_score": sc[:limit],
                }
            )
        )
    pred_df = pd.concat(frames, ignore_index=True)

    # Test Parquet input (exercising Python Parquet->CSV fallback in model_comparison.R!)
    pq_path = tmp_path / "predictions.parquet"
    pred_df.to_parquet(pq_path, index=False)

    out_dir = tmp_path / "r_out"
    cmd = [
        "Rscript",
        str(PROJECT_DIR / "03_r_analysis" / "model_comparison.R"),
        "--predictions-parquet",
        str(pq_path),
        "--out-dir",
        str(out_dir),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Rscript failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

    csv_out = out_dir / "tables" / "r_model_comparison_delong.csv"
    json_out = out_dir / "tables" / "r_model_comparison_delong.json"
    assert csv_out.is_file()
    assert json_out.is_file()

    rows = json.loads(json_out.read_text(encoding="utf-8"))
    assert len(rows) == 7
    by_id = {r["comparison_id"]: r for r in rows}
    assert set(by_id.keys()) == {
        "scenA_rf_vs_xgb",
        "scenA_b1_vs_xgb",
        "scenA_b1_vs_rf",
        "scenA_b3_vs_xgb",
        "scenA_mlp_vs_xgb",
        "scenA_vs_scenB_xgb",
        "e2_clean_vs_raw_xgb",
    }

    # Verify R's DeLong values against independent Python DeLong reference
    checks = [
        ("scenA_b1_vs_xgb", ("b1", "A", "clean"), ("xgb", "A", "clean"), n_clean),
        ("scenA_vs_scenB_xgb", ("xgb", "A", "clean"), ("xgb", "B", "clean"), n_clean),
        ("e2_clean_vs_raw_xgb", ("xgb", "A", "clean"), ("xgb", "A", "raw"), n_raw),
    ]
    for cid, key_a, key_b, expected_n in checks:
        ref = _delong_reference_python(
            y[:expected_n],
            scores_map[key_a][:expected_n],
            scores_map[key_b][:expected_n],
        )
        got = by_id[cid]
        assert got["n_common"] == expected_n
        assert got["auc_a"] == pytest.approx(ref["auc_a"], abs=1e-5)
        assert got["auc_b"] == pytest.approx(ref["auc_b"], abs=1e-5)
        assert got["auc_diff"] == pytest.approx(ref["auc_diff"], abs=1e-5)
        assert got["z_stat"] == pytest.approx(ref["z_stat"], abs=1e-4)
        assert got["p_value"] == pytest.approx(ref["p_value"], abs=1e-6)

    assert by_id["scenA_vs_scenB_xgb"]["p_value"] < 0.01
    assert by_id["scenA_b1_vs_xgb"]["p_value"] < 0.05
