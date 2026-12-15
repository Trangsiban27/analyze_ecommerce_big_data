"""Synthetic unit and smoke tests for Week 5 ML training, serving export, and SHAP additivity."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PROJECT_DIR = Path(__file__).resolve().parents[2]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))
if str(PROJECT_DIR / "04_ml") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "04_ml"))
if str(PROJECT_DIR / "api") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "api"))

from common import (  # noqa: E402
    assert_no_leakage,
    compute_class_weight_ratio,
    fit_variant_preprocess_artifacts,
    load_joined_dataset,
)
from evaluate import compute_metrics  # noqa: E402
from make_splits import build_splits  # noqa: E402
from train_serving import train_and_export_serving_bundle  # noqa: E402
from train_spark import run_experiments_spark  # noqa: E402
from app.ml.predictor import load_serving_bundle, predict_record_with_shap  # noqa: E402

_spark_session_mod = importlib.import_module("02_spark.spark_session")


def _make_synthetic_dataset(n: int = 180, seed: int = 42) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    dates = pd.to_datetime("2018-01-01", utc=True) + pd.to_timedelta(
        np.linspace(0, 240, n).astype(int), unit="D"
    )
    seller_cnt = rng.choice([1, 2], size=n, p=[0.75, 0.25]).astype(float)
    distance = np.round(rng.gamma(shape=2.0, scale=220.0, size=n), 2)
    est_days = np.round(rng.uniform(7.0, 35.0, size=n), 2)
    is_late = (rng.random(n) < np.where(seller_cnt > 1, 0.45, 0.15)).astype(float)
    delay_days = np.where(is_late == 1.0, rng.integers(1, 15, size=n), -rng.integers(1, 15, size=n)).astype(float)
    delivery_days = np.maximum(1.0, est_days + delay_days)

    risk_logit = -1.7 + 1.4 * (seller_cnt - 1.0) + 0.002 * distance + 1.8 * is_late
    probs = 1.0 / (1.0 + np.exp(-risk_logit))
    is_low = (rng.random(n) < probs).astype(int)
    scores = np.where(is_low == 1, rng.choice([1, 2], size=n), rng.choice([4, 5], size=n))
    # Guarantee enough class-3 and class-2 rows for 70/15/15 stratified splits
    scores[:14] = 3
    scores[14:26] = 2

    states = rng.choice(["SP", "RJ", "MG", "RS"], size=n, p=[0.45, 0.25, 0.20, 0.10])
    cats = rng.choice(["bed_bath_table", "health_beauty", "watches_gifts"], size=n)
    payments = rng.choice(["credit_card", "boleto", "voucher"], size=n, p=[0.70, 0.20, 0.10])

    feat_df = pd.DataFrame(
        {
            "order_id": [f"syn_{i:04d}" for i in range(n)],
            "customer_state": states.astype(object),
            "seller_state": rng.choice(["SP", "RJ"], size=n).astype(object),
            "most_expensive_item_category": cats.astype(object),
            "main_payment_method": payments.astype(object),
            "item_count": rng.integers(1, 5, size=n).astype(float),
            "seller_count": seller_cnt,
            "total_price": np.round(rng.lognormal(mean=4.4, sigma=0.6, size=n), 2),
            "total_freight": np.round(rng.lognormal(mean=2.8, sigma=0.4, size=n), 2),
            "max_distance_km": distance,
            "est_days": est_days,
            "same_state_flag": rng.integers(0, 2, size=n).astype(float),
            "max_installments": rng.integers(1, 10, size=n).astype(float),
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


def test_train_spark_dry_run_and_leakage_guard(tmp_path: Path) -> None:
    plan = run_experiments_spark(
        models=("b0", "b1", "b2", "b3", "rf", "xgb"),
        scenarios=("A", "B"),
        targets=("M0",),
        variants=("clean",),
        seeds=(42, 43),
        dry_run=True,
        output_dir=tmp_path,
    )
    assert plan["dry_run"] is True
    # Each scenario: b0(1) + b1(1) + b2(1) + b3(2) + rf(2) + xgb(2) = 9 runs -> 18 total
    assert plan["planned_run_count"] == 18

    assert_no_leakage(["max_distance_km", "customer_state__SP"], scenario="A")
    for bad_col in ["delivery_days", "delay_days", "is_late", "review_score", "low_score_m0"]:
        with pytest.raises(ValueError, match="Leakage detected"):
            assert_no_leakage(["max_distance_km", bad_col], scenario="A")

    assert_no_leakage(
        ["max_distance_km", "est_days", "delivery_days", "delay_days", "is_late"],
        scenario="B",
    )
    with pytest.raises(ValueError, match="Leakage detected"):
        assert_no_leakage(["review_score"], scenario="B")


def test_temporal_val_split_and_class_weight() -> None:
    feat_df, splits_df = _make_synthetic_dataset(n=180, seed=7)
    train_df, val_df, test_df, info = load_joined_dataset(
        variant="clean",
        target="M0",
        scenario="A",
        split_mode="temporal",
        feature_df=feat_df,
        splits_df=splits_df,
    )
    assert info["split_mode"] == "temporal"
    assert len(train_df) + len(val_df) + len(test_df) <= len(feat_df)
    assert train_df["purchase_timestamp"].max() <= val_df["purchase_timestamp"].min()
    assert val_df["purchase_timestamp"].max() < pd.Timestamp("2018-08-01")
    assert set(train_df["order_id"]).isdisjoint(set(val_df["order_id"]))
    assert set(val_df["order_id"]).isdisjoint(set(test_df["order_id"]))

    ratio = compute_class_weight_ratio(np.array([0, 0, 0, 1]))
    assert ratio == pytest.approx(3.0)


@pytest.mark.parametrize("model_type", ["xgb", "rf"])
def test_train_serving_bundle_export_and_shap_parity(tmp_path: Path, model_type: str) -> None:
    feat_df, splits_df = _make_synthetic_dataset(n=180, seed=42)
    models_dir = tmp_path / "models"
    res = train_and_export_serving_bundle(
        model_type=model_type,
        scenario="A",
        target="M0",
        variant="clean",
        seed=42,
        rf_trees=12,
        rf_max_depth=5,
        xgb_estimators=20,
        xgb_early_stopping=5,
        models_dir=models_dir,
        feature_df_override=feat_df,
        splits_df_override=splits_df,
    )
    assert res["dry_run"] is False
    assert res["shap_check"]["verified"] is True

    bundle_dir = Path(res["bundle_dir"])
    assert (bundle_dir / "preprocess.json").is_file()
    assert (bundle_dir / "threshold.json").is_file()
    assert (bundle_dir / "metadata.json").is_file()
    assert (models_dir / "active.json").is_file()

    loaded = load_serving_bundle(models_dir)
    assert loaded is not None
    assert loaded.model_id == res["model_id"]

    sample_payload = {
        "item_count": 2,
        "seller_count": 2,
        "total_price": 180.0,
        "total_freight": 24.0,
        "max_distance_km": 620.0,
        "est_days": 14.0,
        "same_state_flag": 0,
        "customer_state": "RJ",
        "seller_state": "SP",
        "category": "bed_bath_table",
        "main_payment_method": "credit_card",
        "max_installments": 3,
    }
    pred = predict_record_with_shap(loaded, sample_payload)
    assert pred["model_loaded"] is True
    assert 0.0 <= pred["risk_score"] <= 1.0
    assert isinstance(pred["alert"], bool)

    sum_shap = sum(float(item["shap_value"]) for item in pred["shap_contributions"])
    assert abs((pred["base_value"] + sum_shap) - pred["raw_output"]) < 1e-4


def test_xgb_booster_without_best_iteration_and_raw_no_r2(tmp_path: Path) -> None:
    import xgboost as xgb
    from features.transform import FeatureTransformer

    feat_df, splits_df = _make_synthetic_dataset(n=180, seed=19)
    # Inject a rare category and NaN distance on non-3-star rows (`low_score_m0` valid)
    m0_valid_idx = feat_df.index[feat_df["low_score_m0"].notna()]
    feat_df.loc[m0_valid_idx[:10], "most_expensive_item_category"] = "super_rare_cat"
    feat_df.loc[m0_valid_idx[10], "max_distance_km"] = np.nan

    train_raw, _, _, raw_info = load_joined_dataset(
        variant="raw",
        target="M0",
        scenario="A",
        feature_df=feat_df,
        splits_df=splits_df,
    )
    assert raw_info["raw_dropped"] == 1
    raw_arts = fit_variant_preprocess_artifacts(train_raw, variant="raw")
    assert raw_arts["preprocess_tier"] == "raw_no_r2"
    assert raw_arts["quantile_bounds"] == {}
    assert "super_rare_cat" in raw_arts["categorical_vocabularies"]["most_expensive_item_category"]

    # Build an XGBoost booster trained WITHOUT early stopping (`best_iteration` is None)
    clean_train, _, _, _ = load_joined_dataset(
        variant="clean",
        target="M0",
        scenario="A",
        feature_df=feat_df,
        splits_df=splits_df,
    )
    clean_arts = fit_variant_preprocess_artifacts(clean_train, variant="clean")
    ft = FeatureTransformer(clean_arts, scenario="A")
    X = ft.transform_batch(clean_train.to_dict(orient="records"))
    y = clean_train["low_score_m0"].to_numpy(dtype=int)

    clf = xgb.XGBClassifier(n_estimators=8, max_depth=3, learning_rate=0.1, random_state=42)
    clf.fit(X, y)
    assert clf.get_booster().attr("best_iteration") is None

    bundle_dir = tmp_path / "models" / "xgb_no_es"
    bundle_dir.mkdir(parents=True)
    clf.get_booster().save_model(str(bundle_dir / "model.json"))
    (bundle_dir / "preprocess.json").write_text(json.dumps(clean_arts), encoding="utf-8")
    (bundle_dir / "threshold.json").write_text(json.dumps({"threshold": 0.4}), encoding="utf-8")
    (bundle_dir / "metadata.json").write_text(
        json.dumps({"model_id": "xgb_no_es", "model_family": "xgboost", "hyperparameters": {}}),
        encoding="utf-8",
    )

    loaded = load_serving_bundle(bundle_dir)
    assert loaded is not None
    pred = predict_record_with_shap(
        loaded,
        {
            "item_count": 1,
            "seller_count": 1,
            "total_price": 120.0,
            "total_freight": 18.0,
            "max_distance_km": 300.0,
            "est_days": 10.0,
            "customer_state": "SP",
            "seller_state": "SP",
            "category": "bed_bath_table",
            "main_payment_method": "credit_card",
            "max_installments": 2,
        },
    )
    assert pred["model_loaded"] is True
    assert 0.0 <= pred["risk_score"] <= 1.0
    sum_shap = sum(float(item["shap_value"]) for item in pred["shap_contributions"])
    assert abs((pred["base_value"] + sum_shap) - pred["raw_output"]) < 1e-4


def test_train_spark_synthetic_end_to_end_models(tmp_path: Path) -> None:
    _spark_session_mod.configure_java_runtime()
    from pyspark.sql import SparkSession

    spark = (
        SparkSession.builder.master("local[2]")
        .appName("olist-ml-smoke-tests")
        .config("spark.sql.session.timeZone", _spark_session_mod.SPARK_SQL_TIMEZONE)
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )
    feat_df, splits_df = _make_synthetic_dataset(n=180, seed=42)
    try:
        res = run_experiments_spark(
            models=("b0", "b1", "b2", "b3", "rf", "xgb"),
            scenarios=("A",),
            targets=("M0",),
            variants=("clean",),
            split_mode="stratified",
            seeds=(42,),
            rf_trees=6,
            rf_max_depth=4,
            rf_max_bins=16,
            xgb_estimators=15,
            xgb_early_stopping=5,
            output_dir=tmp_path / "ml_out",
            feature_df_override=feat_df,
            splits_df_override=splits_df,
            spark_session_override=spark,
            xgb_workers=1,
        )
    finally:
        spark.stop()

    assert res["run_count"] == 6
    assert Path(res["paths"]["experiment_results_json"]).is_file()
    assert Path(res["paths"]["experiment_results_parquet"]).is_file()
    assert Path(res["paths"]["predictions_parquet"]).is_file()
    assert len(res["pairwise_comparisons"]) == 3

    payload = json.loads(Path(res["paths"]["experiment_results_json"]).read_text(encoding="utf-8"))
    by_model = {item["model_name"]: item for item in payload["experiments"]}
    assert set(by_model.keys()) == {"b0", "b1", "b2", "b3", "rf", "xgb"}
    assert by_model["b0"]["ap_low"] == pytest.approx(by_model["b0"]["prevalence"], abs=1e-5)

    pred_df = pd.read_parquet(res["paths"]["predictions_parquet"])
    xgb_rows = pred_df[pred_df["run_id"] == by_model["xgb"]["run_id"]]
    recomputed = compute_metrics(
        xgb_rows["y_true"].to_numpy(),
        xgb_rows["risk_score"].to_numpy(),
        threshold=float(by_model["xgb"]["threshold"]),
    )
    assert recomputed["ap_low"] == pytest.approx(by_model["xgb"]["ap_low"], abs=1e-4)
