"""Unit tests for Week 7 Spark precomputed read models (`orders_view`, `route_matrix`, `agg_sellers`, `geo_grid`)."""

from __future__ import annotations

import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest
from pyspark.sql import SparkSession
from pyspark.sql.types import (
    ArrayType,
    DoubleType,
    IntegerType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

SPARK_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = SPARK_DIR.parent
for _p in (str(SPARK_DIR), str(PROJECT_DIR)):
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

from mapreduce_rdd import create_local_spark_session  # noqa: E402
from precompute_views import (  # noqa: E402
    ORDERS_VIEW_FIELDS,
    _df_to_clean_records,
    build_agg_sellers_df,
    build_geo_grid_df,
    build_orders_view_df,
    build_route_matrix_df,
    score_orders_batch,
)


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    session = create_local_spark_session("test-precompute-views", master="local[2]", shuffle_partitions=2)
    yield session


def _build_synthetic_frames(spark: SparkSession):
    features_schema = StructType(
        [
            StructField("order_id", StringType(), False),
            StructField("source_collection", StringType(), True),
            StructField("order_status", StringType(), True),
            StructField("customer_state", StringType(), True),
            StructField("customer_zip_code_prefix", StringType(), True),
            StructField("purchase_timestamp", TimestampType(), True),
            StructField("item_count", IntegerType(), True),
            StructField("seller_count", IntegerType(), True),
            StructField("total_price", DoubleType(), True),
            StructField("total_freight", DoubleType(), True),
            StructField("max_distance_km", DoubleType(), True),
            StructField("most_expensive_item_category", StringType(), True),
            StructField("seller_state", StringType(), True),
            StructField("same_state_flag", IntegerType(), True),
            StructField("est_days", DoubleType(), True),
            StructField("delivery_days", DoubleType(), True),
            StructField("delay_days", IntegerType(), True),
            StructField("is_late", IntegerType(), True),
            StructField("review_score", IntegerType(), True),
            StructField("low_score_m0", IntegerType(), True),
            StructField("low_score_m1", IntegerType(), True),
            StructField("main_payment_method", StringType(), True),
            StructField("max_installments", IntegerType(), True),
        ]
    )
    features_rows = [
        (
            "ord_1",
            "clean_orders",
            "delivered",
            "SP",
            "01001",
            datetime(2018, 5, 1, 10, 0, tzinfo=timezone.utc),
            1,
            1,
            100.0,
            15.0,
            12.0,
            "bed_bath_table",
            "SP",
            1,
            10.0,
            6.0,
            -4,
            0,
            5,
            0,
            0,
            "credit_card",
            2,
        ),
        (
            "ord_2",
            "clean_orders",
            "delivered",
            "RJ",
            "20010",
            datetime(2018, 5, 2, 12, 0, tzinfo=timezone.utc),
            2,
            1,
            200.0,
            30.0,
            420.0,
            "health_beauty",
            "SP",
            0,
            12.0,
            15.0,
            3,
            1,
            1,
            1,
            1,
            "boleto",
            1,
        ),
        (
            "ord_3",
            "clean_orders",
            "delivered",
            "SP",
            "01002",
            datetime(2018, 5, 3, 14, 0, tzinfo=timezone.utc),
            1,
            1,
            50.0,
            10.0,
            15.0,
            "bed_bath_table",
            "SP",
            1,
            8.0,
            7.0,
            -1,
            0,
            3,
            None,
            0,
            "credit_card",
            1,
        ),
    ]
    features_df = spark.createDataFrame(features_rows, schema=features_schema)

    orders_schema = StructType(
        [
            StructField("order_id", StringType(), False),
            StructField("order_status", StringType(), True),
            StructField(
                "customer",
                StructType([StructField("city", StringType(), True)]),
                True,
            ),
            StructField(
                "items",
                ArrayType(
                    StructType(
                        [
                            StructField("seller_id", StringType(), True),
                            StructField("price", DoubleType(), True),
                        ]
                    )
                ),
                True,
            ),
        ]
    )
    orders_rows = [
        ("ord_1", "delivered", ("sao paulo",), [("sel_a", 100.0)]),
        ("ord_2", "delivered", ("rio de janeiro",), [("sel_a", 120.0), ("sel_a", 80.0)]),
        ("ord_3", "delivered", ("sao paulo",), [("sel_b", 50.0)]),
    ]
    orders_df = spark.createDataFrame(orders_rows, schema=orders_schema)

    sellers_schema = StructType(
        [
            StructField("_id", StringType(), False),
            StructField("state", StringType(), True),
            StructField("city", StringType(), True),
        ]
    )
    sellers_df = spark.createDataFrame(
        [("sel_a", "SP", "sao paulo"), ("sel_b", "SP", "campinas")],
        schema=sellers_schema,
    )

    geo_schema = StructType(
        [
            StructField("zip_code_prefix", StringType(), False),
            StructField("state", StringType(), True),
            StructField(
                "location",
                StructType([StructField("coordinates", ArrayType(DoubleType()), True)]),
                True,
            ),
        ]
    )
    geo_zip_df = spark.createDataFrame(
        [
            ("01001", "SP", ([-46.63, -23.55],)),
            ("01002", "SP", ([-46.64, -23.56],)),
            ("20010", "RJ", ([-43.18, -22.90],)),
        ],
        schema=geo_schema,
    )
    return features_df, orders_df, sellers_df, geo_zip_df


def test_precompute_view_builders_and_schema(spark: SparkSession) -> None:
    features_df, orders_df, sellers_df, geo_zip_df = _build_synthetic_frames(spark)

    # 1. orders_view
    ov_pdf = build_orders_view_df(features_df, source_collection="clean_orders").toPandas()
    models_dir = PROJECT_DIR / "04_ml" / "models"
    risk_scores, alerts, scoring_info = score_orders_batch(ov_pdf, models_dir=models_dir)
    ov_pdf["risk_score"] = risk_scores
    ov_pdf["alert"] = alerts
    ov_pdf = ov_pdf[list(ORDERS_VIEW_FIELDS)]
    ov_records = _df_to_clean_records(
        ov_pdf,
        int_cols=(
            "item_count",
            "seller_count",
            "same_state_flag",
            "delay_days",
            "is_late",
            "review_score",
            "low_score_m0",
            "low_score_m1",
            "max_installments",
        ),
    )
    assert len(ov_records) == 3
    for rec in ov_records:
        assert set(rec.keys()) == set(ORDERS_VIEW_FIELDS)
        assert rec["_id"] == rec["order_id"]
        assert isinstance(rec["purchase_timestamp"], datetime)
        assert rec["purchase_timestamp"].tzinfo is not None
        for v in rec.values():
            if isinstance(v, float):
                assert not math.isnan(v)
    if (models_dir / "active.json").is_file():
        assert scoring_info["scored"] is True
        assert all(isinstance(r["risk_score"], float) and 0.0 <= r["risk_score"] <= 1.0 for r in ov_records)
        assert all(isinstance(r["alert"], bool) for r in ov_records)
    ord3 = next(r for r in ov_records if r["order_id"] == "ord_3")
    assert ord3["low_score_m0"] is None
    assert ord3["low_score_m1"] == 0

    # 2. route_matrix
    routes = build_route_matrix_df(features_df).toPandas().to_dict(orient="records")
    sp_sp = next(r for r in routes if r["seller_state"] == "SP" and r["customer_state"] == "SP")
    assert sp_sp["order_count"] == 2
    assert sp_sp["late_rate_pct"] == 0.0
    assert sp_sp["low_rating_rate_pct"] == 0.0
    sp_rj = next(r for r in routes if r["seller_state"] == "SP" and r["customer_state"] == "RJ")
    assert sp_rj["order_count"] == 1
    assert sp_rj["late_rate_pct"] == 100.0
    assert sp_rj["low_rating_rate_pct"] == 100.0

    # 3. agg_sellers
    sellers = build_agg_sellers_df(orders_df, features_df, sellers_df).toPandas().to_dict(orient="records")
    sel_a = next(s for s in sellers if s["seller_id"] == "sel_a")
    assert sel_a["order_count"] == 2
    assert sel_a["item_count"] == 3
    assert sel_a["gross_revenue"] == 300.0
    assert sel_a["late_rate_pct"] == 50.0
    assert sel_a["low_rating_rate_pct"] == 50.0

    # 4. geo_grid
    grid = build_geo_grid_df(features_df, orders_df, geo_zip_df).toPandas().to_dict(orient="records")
    sp_cell = next(g for g in grid if g["dominant_state"] == "SP")
    assert sp_cell["order_count"] == 2
    assert sp_cell["lat_bin"] == -24.0
    assert sp_cell["lng_bin"] == -47.0
    assert sp_cell["lat_center"] == -23.75
    assert sp_cell["lng_center"] == -46.75
    assert sp_cell["total_revenue"] == 175.0


def test_score_orders_batch_applies_platt_calibration(tmp_path: Path) -> None:
    import json
    from sklearn.ensemble import RandomForestClassifier
    import joblib

    ml_dir = PROJECT_DIR / "04_ml"
    if str(ml_dir) not in sys.path:
        sys.path.append(str(ml_dir))
    from common import fit_preprocess_artifacts
    from features.calibration import apply_platt_scalar
    from features.transform import FeatureTransformer

    sample_row = {
        "order_id": "ord_cal_1",
        "item_count": 1.0,
        "seller_count": 1.0,
        "total_price": 100.0,
        "total_freight": 15.0,
        "max_distance_km": 250.0,
        "est_days": 10.0,
        "same_state_flag": 1.0,
        "delivery_days": 8.0,
        "delay_days": -2.0,
        "is_late": 0.0,
        "customer_state": "SP",
        "seller_state": "SP",
        "most_expensive_item_category": "bed_bath_table",
        "main_payment_method": "credit_card",
        "max_installments": 2.0,
    }
    sample_row2 = {
        **sample_row,
        "order_id": "ord_cal_2",
        "item_count": 3.0,
        "max_distance_km": 900.0,
        "customer_state": "RJ",
    }
    df_synth = pd.DataFrame([sample_row, sample_row2])
    artifacts = fit_preprocess_artifacts(df_synth)
    ft = FeatureTransformer(artifacts, scenario="A")
    X = ft.transform_batch([sample_row, sample_row2])
    rf = RandomForestClassifier(n_estimators=5, random_state=42).fit(X, [0, 1])

    bundle_dir = tmp_path / "rf_test"
    bundle_dir.mkdir(parents=True)
    joblib.dump(rf, bundle_dir / "model.joblib")
    (bundle_dir / "preprocess.json").write_text(json.dumps(artifacts), encoding="utf-8")
    cal = {"method": "platt", "coef": 1.0, "intercept": -1.5, "eps": 1e-6}
    (bundle_dir / "threshold.json").write_text(
        json.dumps({"threshold": 0.25, "calibration": cal}), encoding="utf-8"
    )
    (bundle_dir / "metadata.json").write_text(json.dumps({"model_id": "rf_test"}), encoding="utf-8")
    (tmp_path / "active.json").write_text(json.dumps({"active_model": "rf_test"}), encoding="utf-8")

    raw_prob = float(rf.predict_proba(X[:1])[0, 1])
    expected_cal = apply_platt_scalar(raw_prob, cal)
    scores, alerts, info = score_orders_batch(pd.DataFrame([sample_row]), tmp_path)
    assert info["scored"] is True and info["calibrated"] is True
    assert abs(scores[0] - expected_cal) < 1e-5
    assert alerts[0] == (scores[0] >= 0.25)
