"""Unit and parity tests for Tier R2 preprocessing, feature transforms, splits, and metrics."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

PROJECT_DIR = Path(__file__).resolve().parents[2]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))
if str(PROJECT_DIR / "04_ml") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "04_ml"))

from evaluate import (  # noqa: E402
    bootstrap_diff_ci,
    compute_metrics,
    mcnemar_test,
    select_best_threshold,
)
from features.transform import (  # noqa: E402
    FeatureTransformer,
    transform_batch,
    transform_order,
)
from make_splits import build_splits, compute_split_summary  # noqa: E402

_transformers = importlib.import_module("02_spark.transformers")
QuantileCapper = _transformers.QuantileCapper
RareCategoryGrouper = _transformers.RareCategoryGrouper
fit_preprocess_artifacts = _transformers.fit_preprocess_artifacts
transform_dataframe = _transformers.transform_dataframe


def _make_synthetic_orders(n: int = 600, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    states = rng.choice(["SP", "RJ", "MG", "RS", "AC", "RR"], size=n, p=[0.45, 0.25, 0.15, 0.10, 0.03, 0.02])
    cats = rng.choice(
        ["bed_bath_table", "health_beauty", "watches_gifts", "rare_cat_1", "rare_cat_2"],
        size=n,
        p=[0.40, 0.30, 0.20, 0.06, 0.04],
    )
    payments = rng.choice(
        ["credit_card", "boleto", "voucher", "debit_card"],
        size=n,
        p=[0.70, 0.20, 0.07, 0.03],
    )
    scores = rng.choice([1, 2, 3, 4, 5], size=n, p=[0.10, 0.03, 0.08, 0.20, 0.59])
    dates = pd.to_datetime("2018-01-01", utc=True) + pd.to_timedelta(
        rng.integers(0, 240, size=n), unit="D"
    )

    df = pd.DataFrame(
        {
            "order_id": [f"ord_{i:05d}" for i in range(n)],
            "customer_state": states.astype(object),
            "most_expensive_item_category": cats.astype(object),
            "main_payment_method": payments.astype(object),
            "item_count": rng.integers(1, 5, size=n).astype(float),
            "seller_count": rng.integers(1, 3, size=n).astype(float),
            "total_price": np.round(rng.lognormal(mean=4.4, sigma=0.8, size=n), 2),
            "total_freight": np.round(rng.lognormal(mean=2.9, sigma=0.5, size=n), 2),
            "max_distance_km": np.round(rng.gamma(shape=2.0, scale=220.0, size=n), 2),
            "est_days": np.round(rng.uniform(7.0, 40.0, size=n), 2),
            "same_state_flag": rng.integers(0, 2, size=n).astype(float),
            "max_installments": rng.integers(1, 11, size=n).astype(float),
            "delivery_days": np.round(rng.uniform(3.0, 35.0, size=n), 2),
            "delay_days": rng.integers(-25, 15, size=n).astype(float),
            "is_late": rng.integers(0, 2, size=n).astype(float),
            "review_score": scores.astype(float),
            "purchase_timestamp": dates.tz_localize(None),
        }
    )
    # Inject realistic missing values
    df.loc[0, "max_distance_km"] = np.nan
    df.loc[1, "most_expensive_item_category"] = None
    df.loc[2, "main_payment_method"] = None
    df.loc[3, "max_installments"] = np.nan
    df.loc[4, "delivery_days"] = np.nan
    df.loc[5, "is_late"] = np.nan
    return df


# ---------------------------------------------------------------------------
# 1. QuantileCapper & RareCategoryGrouper tests
# ---------------------------------------------------------------------------
def test_quantile_capper_train_only_bounds_and_null_preservation() -> None:
    train_df = pd.DataFrame(
        {
            "x": list(range(1, 102)) + [np.nan],  # 1..101 -> P1=2.0, P99=100.0
            "y": np.linspace(10.0, 110.0, 101).tolist() + [np.nan],
        }
    )
    test_df = pd.DataFrame(
        {
            "x": [-9999.0, 50.0, 999999.0, np.nan],
            "y": [0.0, 60.0, 5000.0, np.nan],
        }
    )

    capper = QuantileCapper(columns=["x", "y"], lower_quantile=0.01, upper_quantile=0.99)
    with pytest.raises(RuntimeError):
        capper.transform(test_df)

    capper.fit(train_df)
    assert capper.bounds_ is not None
    assert np.isclose(capper.bounds_["x"]["lower"], 2.0, atol=1e-9)
    assert np.isclose(capper.bounds_["x"]["upper"], 100.0, atol=1e-9)

    transformed = capper.transform(test_df)
    # Extreme test values must be clamped to train bounds, never altering bounds.
    assert transformed["x"].iloc[0] == pytest.approx(2.0)
    assert transformed["x"].iloc[1] == pytest.approx(50.0)
    assert transformed["x"].iloc[2] == pytest.approx(100.0)
    assert pd.isna(transformed["x"].iloc[3])

    restored = QuantileCapper.from_dict(capper.to_dict())
    pd.testing.assert_frame_equal(transformed, restored.transform(test_df))


def test_rare_category_grouper_default_threshold_100_and_unseen_handling() -> None:
    train_df = pd.DataFrame(
        {
            "most_expensive_item_category": (
                ["bed_bath_table"] * 120
                + ["borderline_99"] * 99
                + ["tiny_cat"] * 5
                + [None, ""]
            ),
            "customer_state": (
                [" sp "] * 110 + ["rj"] * 100 + ["rr"] * 14 + [None, ""]
            ),
        }
    )
    grouper = RareCategoryGrouper(
        columns=["most_expensive_item_category", "customer_state"],
        min_count=100,
        other_label="other",
    ).fit(train_df)

    assert grouper.vocabularies_ == {
        "most_expensive_item_category": ["bed_bath_table", "other"],
        "customer_state": ["RJ", "SP", "other"],
    }

    test_df = pd.DataFrame(
        {
            "most_expensive_item_category": [
                "bed_bath_table",
                "borderline_99",
                "unseen_brand_new",
                None,
            ],
            "customer_state": ["sp", "RJ", "AC", ""],
        }
    )
    out = grouper.transform(test_df)
    assert out["most_expensive_item_category"].tolist() == [
        "bed_bath_table",
        "other",
        "other",
        "other",
    ]
    assert out["customer_state"].tolist() == ["SP", "RJ", "other", "other"]


# ---------------------------------------------------------------------------
# 2. preprocess.json & features/transform.py parity (< 1e-9)
# ---------------------------------------------------------------------------
def test_preprocess_and_feature_transform_parity_under_1e_9(tmp_path: Path) -> None:
    full_df = _make_synthetic_orders(n=600, seed=42)
    train_df = full_df.iloc[:450].copy()
    test_df = full_df.iloc[450:].copy()

    # Inject edge test cases: extreme outliers, zero total_price, missing values, unseen cats
    test_df.iloc[0, test_df.columns.get_loc("total_price")] = 0.0
    test_df.iloc[0, test_df.columns.get_loc("total_freight")] = 25.0
    test_df.iloc[1, test_df.columns.get_loc("total_price")] = 50000.0
    test_df.iloc[2, test_df.columns.get_loc("max_distance_km")] = np.nan
    test_df.iloc[3, test_df.columns.get_loc("most_expensive_item_category")] = "brand_new_cat"
    test_df.iloc[4, test_df.columns.get_loc("customer_state")] = "zz"
    test_df.iloc[5, test_df.columns.get_loc("main_payment_method")] = None

    preprocess_path = tmp_path / "preprocess.json"
    artifacts = fit_preprocess_artifacts(
        train_df,
        output_path=preprocess_path,
        min_category_count=40,
    )
    assert preprocess_path.exists()
    loaded_artifacts = json.loads(preprocess_path.read_text(encoding="utf-8"))

    # Scenario A must exclude post-delivery leakage features; Scenario B must include them.
    for b_col in ("delivery_days", "delay_days", "is_late"):
        assert b_col not in loaded_artifacts["scenario_a_features"]
        assert b_col in loaded_artifacts["scenario_b_features"]

    # Parity on Scenario A (Spark/pandas pipeline vs pure Python/NumPy FeatureTransformer)
    mat_spark_pandas_a = transform_dataframe(
        test_df, loaded_artifacts, scenario="A", return_numpy=True
    )
    transformer_a = FeatureTransformer.from_json(preprocess_path, scenario="A")
    mat_python_a = transformer_a.transform_batch(test_df.to_dict(orient="records"))

    assert mat_spark_pandas_a.shape == mat_python_a.shape
    max_diff_a = float(np.max(np.abs(mat_spark_pandas_a - mat_python_a)))
    assert max_diff_a < 1e-9

    # Parity on Scenario B as well
    mat_spark_pandas_b = transform_dataframe(
        test_df, loaded_artifacts, scenario="B", return_numpy=True
    )
    mat_python_b = transform_batch(
        test_df.to_dict(orient="records"), loaded_artifacts, scenario="B"
    )
    assert float(np.max(np.abs(mat_spark_pandas_b - mat_python_b))) < 1e-9

    # Verify PredictRequest-style alias mapping (`category` -> `most_expensive_item_category`)
    sample_row = test_df.iloc[10].to_dict()
    predict_payload = {
        "item_count": int(sample_row["item_count"]),
        "seller_count": int(sample_row["seller_count"]),
        "total_price": float(sample_row["total_price"]),
        "total_freight": float(sample_row["total_freight"]),
        "max_distance_km": float(sample_row["max_distance_km"]),
        "est_days": float(sample_row["est_days"]),
        "same_state_flag": int(sample_row["same_state_flag"]),
        "customer_state": str(sample_row["customer_state"]),
        "seller_state": "SP",
        "category": str(sample_row["most_expensive_item_category"]),
        "main_payment_method": str(sample_row["main_payment_method"]),
        "max_installments": int(sample_row["max_installments"]),
    }
    vec_from_row = transform_order(sample_row, loaded_artifacts, scenario="A")
    vec_from_api = transform_order(predict_payload, loaded_artifacts, scenario="A")
    assert float(np.max(np.abs(vec_from_row - vec_from_api))) < 1e-9

    # Verify seller_state fallback computes same_state_flag when omitted
    payload_no_flag = dict(predict_payload)
    del payload_no_flag["same_state_flag"]
    payload_no_flag["customer_state"] = "rj"
    payload_no_flag["seller_state"] = "RJ"
    vec_dict = transformer_a.transform_to_dict(payload_no_flag)
    assert vec_dict["same_state_flag"] == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# 3. make_splits.py stratification & temporal invariants
# ---------------------------------------------------------------------------
def test_make_splits_stratification_intersection_and_determinism() -> None:
    raw_df = _make_synthetic_orders(n=1000, seed=7)
    clean_df = raw_df.iloc[20:].copy()  # 20 rows absent in clean_df

    # Mark some review_score nulls in both
    raw_df.loc[raw_df.index[:10], "review_score"] = np.nan
    clean_df.loc[clean_df.index[:5], "review_score"] = np.nan

    splits_1 = build_splits(clean_df, companion_df=raw_df, source_label="clean_orders", seed=42)
    # Shuffle input order and confirm deterministic identical assignments
    splits_2 = build_splits(
        clean_df.sample(frac=1.0, random_state=99),
        companion_df=raw_df.sample(frac=1.0, random_state=11),
        source_label="clean_orders",
        seed=42,
    )
    pd.testing.assert_frame_equal(splits_1, splits_2)

    # Verify exact intersection & null exclusion
    expected_ids = set(clean_df[clean_df["review_score"].notna()]["order_id"]) & set(
        raw_df[raw_df["review_score"].notna()]["order_id"]
    )
    assert set(splits_1["order_id"]) == expected_ids
    assert len(splits_1) == len(expected_ids)

    # Disjointness & exact 70/15/15 proportions overall and per stratum
    summary = compute_split_summary(splits_1)
    assert abs(summary["split_proportions"]["train"] - 0.70) < 0.01
    assert abs(summary["split_proportions"]["val"] - 0.15) < 0.01
    assert abs(summary["split_proportions"]["test"] - 0.15) < 0.01

    for score_str, info in summary["stratification_by_review_score"].items():
        props = info["proportions"]
        assert abs(props["train"] - 0.70) < 0.03, f"Stratum {score_str} train={props['train']}"
        assert abs(props["val"] - 0.15) < 0.03, f"Stratum {score_str} val={props['val']}"
        assert abs(props["test"] - 0.15) < 0.03, f"Stratum {score_str} test={props['test']}"

    # Temporal split cutoff invariant (< 2018-08-01 vs >= 2018-08-01)
    cutoff = pd.Timestamp("2018-08-01")
    before_mask = splits_1["purchase_timestamp"] < cutoff
    assert (splits_1.loc[before_mask, "temporal_split"] == "train").all()
    assert (splits_1.loc[~before_mask, "temporal_split"] == "test").all()

    # Target label invariants
    assert splits_1.loc[splits_1["review_score"] == 3, "low_score_m0"].isna().all()
    assert (splits_1.loc[splits_1["review_score"].isin([1, 2]), "low_score_m0"] == 1).all()
    assert (splits_1.loc[splits_1["review_score"].isin([4, 5]), "low_score_m0"] == 0).all()
    assert (splits_1.loc[splits_1["review_score"].isin([1, 2]), "low_score_m1"] == 1).all()
    assert (splits_1.loc[splits_1["review_score"].isin([3, 4, 5]), "low_score_m1"] == 0).all()


# ---------------------------------------------------------------------------
# 4. evaluate.py canonical metrics, threshold tuning, bootstrap CI, McNemar
# ---------------------------------------------------------------------------
def test_evaluate_compute_metrics_matches_sklearn() -> None:
    rng = np.random.default_rng(123)
    y_true = rng.binomial(1, 0.18, size=500)
    y_prob = np.clip(0.1 + 0.55 * y_true + rng.normal(0.0, 0.2, size=500), 0.01, 0.99)
    thresh = 0.42
    y_pred = (y_prob >= thresh).astype(int)

    m = compute_metrics(y_true, y_prob, threshold=thresh)
    expected_keys = {
        "ap_low",
        "f1_low",
        "precision_low",
        "recall_low",
        "roc_auc",
        "balanced_accuracy",
        "macro_f1",
        "brier",
        "prevalence",
        "n_test",
    }
    assert set(m.keys()) == expected_keys
    assert m["ap_low"] == pytest.approx(average_precision_score(y_true, y_prob), abs=1e-12)
    assert m["f1_low"] == pytest.approx(f1_score(y_true, y_pred, pos_label=1), abs=1e-12)
    assert m["precision_low"] == pytest.approx(precision_score(y_true, y_pred, pos_label=1), abs=1e-12)
    assert m["recall_low"] == pytest.approx(recall_score(y_true, y_pred, pos_label=1), abs=1e-12)
    assert m["roc_auc"] == pytest.approx(roc_auc_score(y_true, y_prob), abs=1e-12)
    assert m["balanced_accuracy"] == pytest.approx(balanced_accuracy_score(y_true, y_pred), abs=1e-12)
    assert m["macro_f1"] == pytest.approx(f1_score(y_true, y_pred, average="macro"), abs=1e-12)
    assert m["brier"] == pytest.approx(brier_score_loss(y_true, y_prob), abs=1e-12)
    assert m["prevalence"] == pytest.approx(float(np.mean(y_true)), abs=1e-12)
    assert m["n_test"] == 500


def test_threshold_selection_bootstrap_ci_and_mcnemar() -> None:
    rng = np.random.default_rng(2026)
    n = 600
    y_true = rng.binomial(1, 0.15, size=n)
    # Weak model A vs stronger model B
    prob_a = np.clip(0.14 + 0.10 * y_true + rng.normal(0.0, 0.12, size=n), 0.01, 0.99)
    prob_b = np.clip(0.10 + 0.55 * y_true + rng.normal(0.0, 0.12, size=n), 0.01, 0.99)

    sel = select_best_threshold(y_true, prob_b, metric="f1_low")
    assert 0.05 <= sel["threshold"] <= 0.95
    default_m = compute_metrics(y_true, prob_b, threshold=0.5)
    assert sel["score"] >= default_m["f1_low"] - 1e-12

    ci = bootstrap_diff_ci(
        y_true,
        prob_a,
        prob_b,
        metric="ap_low",
        n_bootstrap=1000,
        seed=42,
    )
    assert ci["n_bootstrap"] == 1000
    assert ci["diff"] > 0.0
    assert ci["ci_lower"] > 0.0
    assert ci["ci_lower"] <= ci["diff"] <= ci["ci_upper"]
    assert ci["p_value"] < 0.01

    # McNemar exact (<25 discordant) and chi2_yates (>=25 discordant)
    y_t = np.array([1] * 20 + [0] * 20)
    pred_a = np.array([1] * 10 + [0] * 10 + [0] * 20)  # 10 mistakes
    pred_b = np.array([1] * 18 + [0] * 2 + [0] * 20)   # 2 mistakes (8 discordant)
    mc_exact = mcnemar_test(y_t, pred_a, pred_b)
    assert mc_exact["method"] == "exact_binomial"
    assert mc_exact["n10"] == 0
    assert mc_exact["n01"] == 8
    assert mc_exact["p_value"] == pytest.approx(2.0 * (0.5**8), abs=1e-12)

    pred_a_big = (prob_a >= 0.30).astype(int)
    pred_b_big = (prob_b >= sel["threshold"]).astype(int)
    mc_chi2 = mcnemar_test(y_true, pred_a_big, pred_b_big)
    assert mc_chi2["method"] == "chi2_yates"
    assert mc_chi2["discordant"] >= 25
    assert 0.0 <= mc_chi2["p_value"] <= 1.0

    mc_same = mcnemar_test(y_true, pred_b_big, pred_b_big)
    assert mc_same["discordant"] == 0
    assert mc_same["p_value"] == 1.0
