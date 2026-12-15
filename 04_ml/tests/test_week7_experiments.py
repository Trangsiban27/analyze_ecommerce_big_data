"""Unit tests for Week 7 ML experiments (E3, E4, E6, E7) on synthetic Olist splits."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parents[2]
ML_DIR = PROJECT_DIR / "04_ml"
for _p in (str(PROJECT_DIR), str(ML_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from common import (  # noqa: E402
    ABLATION_GROUPS,
    fit_variant_preprocess_artifacts,
    load_joined_dataset,
)
from make_splits import build_splits  # noqa: E402
from run_week7_experiments import (  # noqa: E402
    compute_ece,
    load_tuned_xgb_params,
    run_e3_ablation,
    run_e4_leakage_demo,
    run_e6_m1_and_literature,
    run_e7_threshold_and_calibration,
)


def _make_synthetic_dataset(n: int = 240, seed: int = 17) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    scores = rng.choice([1, 2, 3, 4, 5], size=n, p=[0.12, 0.08, 0.12, 0.25, 0.43])
    is_late = np.where(scores <= 2, rng.choice([0, 1], size=n, p=[0.4, 0.6]), rng.choice([0, 1], size=n, p=[0.92, 0.08]))
    est_days = np.round(rng.uniform(5, 30, size=n), 2)
    delay_days = np.where(is_late == 1, rng.integers(1, 10, size=n), rng.integers(-12, 1, size=n))
    delivery_days = np.maximum(1.0, est_days + delay_days)

    feat_df = pd.DataFrame(
        {
            "order_id": [f"w7_ord_{i:04d}" for i in range(n)],
            "customer_state": rng.choice(["SP", "RJ", "MG", "BA"], size=n).astype(object),
            "seller_state": rng.choice(["SP", "RJ", "PR"], size=n).astype(object),
            "most_expensive_item_category": rng.choice(
                ["bed_bath_table", "health_beauty", "watches_gifts", "electronics"], size=n
            ).astype(object),
            "main_payment_method": rng.choice(["credit_card", "boleto", "voucher"], size=n).astype(object),
            "item_count": rng.integers(1, 4, size=n).astype(float),
            "seller_count": rng.choice([1, 2], size=n, p=[0.85, 0.15]).astype(float),
            "total_price": np.round(rng.uniform(30, 350, size=n), 2),
            "total_freight": np.round(rng.uniform(10, 50, size=n), 2),
            "max_distance_km": np.round(rng.uniform(15, 1800, size=n), 2),
            "est_days": est_days,
            "same_state_flag": rng.integers(0, 2, size=n).astype(float),
            "max_installments": rng.integers(1, 10, size=n).astype(float),
            "delivery_days": delivery_days,
            "delay_days": delay_days.astype(float),
            "is_late": is_late.astype(float),
            "review_score": scores.astype(float),
            "low_score_m0": np.where(scores <= 2, 1.0, np.where(scores >= 4, 0.0, np.nan)),
            "low_score_m1": np.where(scores <= 2, 1.0, 0.0),
            "purchase_timestamp": pd.date_range("2018-01-01", periods=n, freq="D"),
        }
    )
    splits_df = build_splits(feat_df, source_label="clean_orders", seed=seed)
    leak_lookup = pd.DataFrame(
        {
            "order_id": feat_df["order_id"],
            "seller_id": [f"sel_{i % 15:02d}" for i in range(n)],
            "review_comment_length": np.where(scores <= 2, 95.0, 4.0),
        }
    )
    return feat_df, splits_df, leak_lookup


def test_e3_e4_e6_e7_week7_pipeline(tmp_path: Path) -> None:
    feat_df, splits_df, leak_lookup = _make_synthetic_dataset()
    shap_path = tmp_path / "shap_summary.json"
    shap_path.write_text(
        json.dumps(
            {
                "global_importance": [
                    {"feature": "item_count", "mean_abs_shap": 0.20},
                    {"feature": "customer_state", "mean_abs_shap": 0.14},
                    {"feature": "max_distance_km", "mean_abs_shap": 0.11},
                    {"feature": "est_days", "mean_abs_shap": 0.08},
                    {"feature": "most_expensive_item_category", "mean_abs_shap": 0.12},
                    {"feature": "main_payment_method", "mean_abs_shap": 0.02},
                    {"feature": "max_installments", "mean_abs_shap": 0.03},
                    {"feature": "same_state_flag", "mean_abs_shap": 0.03},
                    {"feature": "seller_count", "mean_abs_shap": 0.04},
                ]
            }
        ),
        encoding="utf-8",
    )

    train_df, val_df, test_df, _ = load_joined_dataset(
        variant="clean",
        target="M0",
        scenario="A",
        split_mode="stratified",
        feature_df=feat_df,
        splits_df=splits_df,
    )
    artifacts = fit_variant_preprocess_artifacts(train_df, "clean")
    params = load_tuned_xgb_params(tmp_path / "missing_models")

    # E3: Ablation across the allowed prediction feature groups.
    e3 = run_e3_ablation(
        train_df,
        val_df,
        test_df,
        artifacts,
        params,
        shap_summary_path=shap_path,
        n_estimators=20,
        early_stopping_rounds=5,
    )
    assert len(e3["groups"]) == len(ABLATION_GROUPS)
    assert {g["group"] for g in e3["groups"]} == set(ABLATION_GROUPS)
    assert "delta_ap_low" in e3["groups"][0]
    assert -1.0 <= e3["shap_vs_ablation_spearman_rho"] <= 1.0

    # E4: Leakage demo shows clear metric inflation vs clean baseline
    e4 = run_e4_leakage_demo(
        train_df,
        val_df,
        test_df,
        artifacts,
        params,
        leakage_lookup_df=leak_lookup,
        n_estimators=20,
        early_stopping_rounds=5,
    )
    assert e4["leakage_guard_verified"] is True
    by_id = {v["variant_id"]: v for v in e4["variants"]}
    assert by_id["leak_review_comment_length"]["ap_low"] > by_id["clean_baseline"]["ap_low"]
    assert by_id["leak_combined"]["roc_auc"] > by_id["clean_baseline"]["roc_auc"]

    # E6: M1 target across Scenario A & B + 3-tier table
    e6 = run_e6_m1_and_literature(
        xgb_params=params,
        experiments_json_path=tmp_path / "no_exp.json",
        feature_df_override=feat_df,
        splits_df_override=splits_df,
        rf_trees=15,
        rf_max_depth=6,
        xgb_estimators=20,
        xgb_early_stopping=5,
    )
    assert len(e6["m1_runs"]) == 8
    assert {(r["scenario"], r["model_name"]) for r in e6["m1_runs"]} == {
        ("A", "b0"),
        ("A", "b1"),
        ("A", "rf"),
        ("A", "xgb"),
        ("B", "b0"),
        ("B", "b1"),
        ("B", "rf"),
        ("B", "xgb"),
    }
    assert len(e6["literature_3tier"]) >= 4

    # E7: Threshold sweep + val-fitted Platt / Isotonic calibration
    e7 = run_e7_threshold_and_calibration(
        train_df,
        val_df,
        test_df,
        models_dir=tmp_path / "missing_models",
        xgb_params=params,
        n_estimators=20,
        early_stopping_rounds=5,
    )
    assert len(e7["sweep_curve"]) == 19
    assert [op["name"] for op in e7["operating_points"]] == [
        "F1-optimal",
        "Recall >= 0.70",
        "Precision >= 0.35",
    ]
    methods = {m["method"]: m for m in e7["calibration"]["methods"]}
    assert set(methods) == {"raw", "platt", "isotonic"}
    assert methods["platt"]["ece_10bin"] <= methods["raw"]["ece_10bin"] + 0.05
    assert 0.0 <= compute_ece([0, 1, 0, 1], [0.1, 0.9, 0.2, 0.8]) <= 1.0

    # Platt calibration params exported & compatible with runtime ServingBundle + /predict
    platt_params = e7["calibration"]["platt_params"]
    assert platt_params is not None and platt_params["method"] == "platt" and platt_params["coef"] > 0

    from features.calibration import apply_platt_scalar
    from run_week7_experiments import apply_platt_to_serving_bundle
    from train_serving import train_and_export_serving_bundle

    models_dir = tmp_path / "models_cal"
    export_res = train_and_export_serving_bundle(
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
    thr_json = json.loads((Path(export_res["bundle_dir"]) / "threshold.json").read_text(encoding="utf-8"))
    assert "calibration" in thr_json and thr_json["calibration"]["method"] == "platt"

    # Also test attaching E7 Platt params onto an uncalibrated bundle + Predictor
    sys.path.insert(0, str(PROJECT_DIR / "api"))
    from app.ml.predictor import load_serving_bundle, predict_record_with_shap

    bundle = load_serving_bundle(models_dir)
    assert bundle is not None and bundle.calibration is not None
    pred = predict_record_with_shap(
        bundle,
        {
            "item_count": 2,
            "seller_count": 1,
            "total_price": 120.0,
            "total_freight": 20.0,
            "max_distance_km": 400.0,
            "est_days": 12.0,
            "same_state_flag": 0,
            "customer_state": "RJ",
            "seller_state": "SP",
            "category": "bed_bath_table",
            "main_payment_method": "credit_card",
            "max_installments": 2,
        },
    )
    assert pred["raw_risk_score"] is not None
    assert abs(pred["risk_score"] - apply_platt_scalar(pred["raw_risk_score"], bundle.calibration)) < 1e-5

    apply_res = apply_platt_to_serving_bundle(e7, models_dir=models_dir, extra_pt_paths=())
    assert apply_res["applied"] is True
