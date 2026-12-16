"""Tests for Tier R1 repair rules, idempotency, clean features, and clean Parquet output."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest
from pyspark.sql import DataFrame, SparkSession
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
if str(SPARK_DIR) not in sys.path:
    sys.path.append(str(SPARK_DIR))


def _load_spark_module(module_name: str, file_name: str):
    spec = importlib.util.spec_from_file_location(module_name, SPARK_DIR / file_name)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


_spark_features = _load_spark_module("spark_features_under_test", "features.py")
_spark_repair = _load_spark_module("spark_repair_under_test", "repair.py")
_spark_session_mod = _load_spark_module("spark_session_under_test", "spark_session.py")

build_order_features_from_frames = _spark_features.build_order_features_from_frames
resolve_variant_and_orders_collection = _spark_features.resolve_variant_and_orders_collection
compute_missing_zip_fallback_stats = _spark_repair.compute_missing_zip_fallback_stats
normalize_city_text = _spark_repair.normalize_city_text
normalize_clean_geo_zip = _spark_repair.normalize_clean_geo_zip
repair_geolocation = _spark_repair.repair_geolocation
repair_orders = _spark_repair.repair_orders
repair_products = _spark_repair.repair_products
repair_sellers = _spark_repair.repair_sellers
SPARK_SQL_TIMEZONE = _spark_session_mod.SPARK_SQL_TIMEZONE
configure_java_runtime = _spark_session_mod.configure_java_runtime

CLEAN_PARQUET_PATH = SPARK_DIR / "output" / "order_features_clean_orders.parquet"

ORDER_SCHEMA = StructType(
    [
        StructField("_id", StringType(), False),
        StructField("order_id", StringType(), False),
        StructField("customer_id", StringType(), True),
        StructField(
            "customer",
            StructType(
                [
                    StructField("customer_id", StringType(), True),
                    StructField("customer_unique_id", StringType(), True),
                    StructField("zip_code_prefix", StringType(), True),
                    StructField("city", StringType(), True),
                    StructField("state", StringType(), True),
                ]
            ),
            True,
        ),
        StructField("order_status", StringType(), True),
        StructField(
            "items",
            ArrayType(
                StructType(
                    [
                        StructField("order_item_id", IntegerType(), True),
                        StructField("product_id", StringType(), True),
                        StructField("seller_id", StringType(), True),
                        StructField("shipping_limit_date", TimestampType(), True),
                        StructField("price", DoubleType(), True),
                        StructField("freight_value", DoubleType(), True),
                    ]
                )
            ),
            True,
        ),
        StructField(
            "payments",
            ArrayType(
                StructType(
                    [
                        StructField("payment_sequential", IntegerType(), True),
                        StructField("payment_type", StringType(), True),
                        StructField("payment_installments", IntegerType(), True),
                        StructField("payment_value", DoubleType(), True),
                    ]
                )
            ),
            True,
        ),
        StructField(
            "reviews",
            ArrayType(
                StructType(
                    [
                        StructField("review_id", StringType(), True),
                        StructField("review_score", IntegerType(), True),
                        StructField("comment_title", StringType(), True),
                        StructField("comment_message", StringType(), True),
                        StructField("creation_date", TimestampType(), True),
                        StructField("answer_timestamp", TimestampType(), True),
                    ]
                )
            ),
            True,
        ),
        StructField(
            "timestamps",
            StructType(
                [
                    StructField("purchase", TimestampType(), True),
                    StructField("approved", TimestampType(), True),
                    StructField("delivered_carrier", TimestampType(), True),
                    StructField("delivered_customer", TimestampType(), True),
                    StructField("estimated_delivery", TimestampType(), True),
                ]
            ),
            True,
        ),
    ]
)

PRODUCT_SCHEMA = StructType(
    [
        StructField("_id", StringType(), False),
        StructField("product_id", StringType(), False),
        StructField(
            "category",
            StructType(
                [
                    StructField("name_pt", StringType(), True),
                    StructField("name_en", StringType(), True),
                ]
            ),
            True,
        ),
        StructField("photos_qty", IntegerType(), True),
        StructField("weight_g", IntegerType(), True),
        StructField("length_cm", IntegerType(), True),
        StructField("height_cm", IntegerType(), True),
        StructField("width_cm", IntegerType(), True),
    ]
)

SELLER_SCHEMA = StructType(
    [
        StructField("_id", StringType(), False),
        StructField("seller_id", StringType(), False),
        StructField("zip_code_prefix", StringType(), True),
        StructField("city", StringType(), True),
        StructField("state", StringType(), True),
    ]
)

GEO_RAW_SCHEMA = StructType(
    [
        StructField("zip_code_prefix", StringType(), True),
        StructField("lat", DoubleType(), True),
        StructField("lng", DoubleType(), True),
        StructField("city", StringType(), True),
        StructField("state", StringType(), True),
    ]
)


def _utc(year: int, month: int, day: int, hour: int = 12) -> datetime:
    return datetime(year, month, day, hour, 0, tzinfo=timezone.utc)


def _item(order_item_id: int, product_id: str, seller_id: str, price: float, freight: float) -> dict:
    return {
        "order_item_id": order_item_id,
        "product_id": product_id,
        "seller_id": seller_id,
        "shipping_limit_date": _utc(2018, 5, 5),
        "price": price,
        "freight_value": freight,
    }


def _payment(seq: int, ptype: str, inst: int, val: float) -> dict:
    return {
        "payment_sequential": seq,
        "payment_type": ptype,
        "payment_installments": inst,
        "payment_value": val,
    }


def _review(review_id: str, score: int, answer_ts: datetime) -> dict:
    return {
        "review_id": review_id,
        "review_score": score,
        "comment_title": None,
        "comment_message": None,
        "creation_date": _utc(2018, 5, 10),
        "answer_timestamp": answer_ts,
    }


def _df_from_rows(
    spark: SparkSession,
    tmp_path: Path,
    name: str,
    rows: list[dict],
    schema: StructType,
) -> DataFrame:
    """Create a Spark DataFrame via JVM JSON reader (avoids Python 3.14 cloudpickle bug)."""
    json_path = tmp_path / f"{name}.jsonl"
    json_path.write_text(
        "\n".join(
            json.dumps(row, default=lambda v: v.isoformat() if isinstance(v, datetime) else v)
            for row in rows
        )
        + "\n",
        encoding="utf-8",
    )
    return spark.read.schema(schema).json(str(json_path))


@pytest.fixture(scope="module")
def spark() -> SparkSession:
    configure_java_runtime()
    session = (
        SparkSession.builder.master("local[2]")
        .appName("olist-repair-tests")
        .config("spark.sql.session.timeZone", SPARK_SQL_TIMEZONE)
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )
    session.conf.set("spark.sql.session.timeZone", SPARK_SQL_TIMEZONE)
    session.conf.set("spark.sql.shuffle.partitions", "2")
    yield session
    session.stop()


def test_normalize_city_text() -> None:
    assert normalize_city_text("  São Paulo ") == "sao paulo"
    assert normalize_city_text("sa\u0303o paulo") == "sao paulo"
    assert normalize_city_text("Santa Barbara d´Oeste") == "santa barbara d oeste"
    assert normalize_city_text("   ") is None
    assert normalize_city_text(None) is None


def test_resolve_variant_and_orders_collection() -> None:
    assert resolve_variant_and_orders_collection(None, None) == ("orders", "raw")
    assert resolve_variant_and_orders_collection("orders", None) == ("orders", "raw")
    assert resolve_variant_and_orders_collection("clean_orders", None) == ("clean_orders", "clean")
    assert resolve_variant_and_orders_collection(None, "clean") == ("clean_orders", "clean")
    assert resolve_variant_and_orders_collection("clean_orders", "raw") == ("clean_orders", "raw")
    with pytest.raises(ValueError):
        resolve_variant_and_orders_collection("orders", "invalid")
    for commerce_collection in ("commerce_orders", "risk_assessments", "outbox_events"):
        with pytest.raises(ValueError, match="Olist"):
            resolve_variant_and_orders_collection(commerce_collection)
    with pytest.raises(ValueError, match="olist database"):
        resolve_variant_and_orders_collection("orders", database="commerce_orders")


def test_repair_orders_all_rules_and_idempotency(spark: SparkSession, tmp_path: Path) -> None:
    rows = [
        # R1.1: delivered missing delivered_customer -> dropped
        {
            "_id": "ord_r1_1",
            "order_id": "ord_r1_1",
            "customer_id": "c1",
            "customer": {"customer_id": "c1", "customer_unique_id": "u1", "zip_code_prefix": "01001", "city": "sao paulo", "state": "SP"},
            "order_status": "delivered",
            "items": [_item(1, "p1", "s1", 100.0, 10.0)],
            "payments": [_payment(1, "credit_card", 1, 110.0)],
            "reviews": [],
            "timestamps": {
                "purchase": _utc(2018, 5, 1),
                "approved": _utc(2018, 5, 1, 13),
                "delivered_carrier": _utc(2018, 5, 2),
                "delivered_customer": None,
                "estimated_delivery": _utc(2018, 5, 10),
            },
        },
        # R1.2: delivered_customer < purchase -> dropped
        {
            "_id": "ord_r1_2",
            "order_id": "ord_r1_2",
            "customer_id": "c2",
            "customer": {"customer_id": "c2", "customer_unique_id": "u2", "zip_code_prefix": "01001", "city": "sao paulo", "state": "SP"},
            "order_status": "delivered",
            "items": [_item(1, "p1", "s1", 100.0, 10.0)],
            "payments": [_payment(1, "credit_card", 1, 110.0)],
            "reviews": [],
            "timestamps": {
                "purchase": _utc(2018, 5, 5),
                "approved": _utc(2018, 5, 5, 13),
                "delivered_carrier": _utc(2018, 5, 6),
                "delivered_customer": _utc(2018, 5, 4),
                "estimated_delivery": _utc(2018, 5, 15),
            },
        },
        # R1.3: approved < purchase -> approved = null, timestamp_order_issue = true
        {
            "_id": "ord_r1_3",
            "order_id": "ord_r1_3",
            "customer_id": "c3",
            "customer": {"customer_id": "c3", "customer_unique_id": "u3", "zip_code_prefix": "01001", "city": "  São Paulo ", "state": "SP"},
            "order_status": "delivered",
            "items": [_item(1, "p1", "s1", 100.0, 10.0)],
            "payments": [_payment(1, "credit_card", 1, 110.0)],
            "reviews": [],
            "timestamps": {
                "purchase": _utc(2018, 5, 5),
                "approved": _utc(2018, 5, 4),
                "delivered_carrier": _utc(2018, 5, 6),
                "delivered_customer": _utc(2018, 5, 8),
                "estimated_delivery": _utc(2018, 5, 15),
            },
        },
        # R1.4: delivered_carrier < approved -> delivered_carrier = null, timestamp_order_issue = true
        {
            "_id": "ord_r1_4",
            "order_id": "ord_r1_4",
            "customer_id": "c4",
            "customer": {"customer_id": "c4", "customer_unique_id": "u4", "zip_code_prefix": "01001", "city": "sao paulo", "state": "SP"},
            "order_status": "delivered",
            "items": [_item(1, "p1", "s1", 100.0, 10.0)],
            "payments": [_payment(1, "credit_card", 1, 110.0)],
            "reviews": [],
            "timestamps": {
                "purchase": _utc(2018, 5, 1),
                "approved": _utc(2018, 5, 3),
                "delivered_carrier": _utc(2018, 5, 2),
                "delivered_customer": _utc(2018, 5, 8),
                "estimated_delivery": _utc(2018, 5, 15),
            },
        },
        # R1.5 + R1.6: >1 review (tie-break review_id desc) and shared review_id across 2 orders
        {
            "_id": "ord_r1_5_6a",
            "order_id": "ord_r1_5_6a",
            "customer_id": "c5",
            "customer": {"customer_id": "c5", "customer_unique_id": "u5", "zip_code_prefix": "01001", "city": "sao paulo", "state": "SP"},
            "order_status": "delivered",
            "items": [_item(1, "p1", "s1", 100.0, 10.0)],
            "payments": [_payment(1, "credit_card", 1, 110.0)],
            "reviews": [
                _review("rev_old", 1, _utc(2018, 5, 11)),
                _review("rev_shared", 5, _utc(2018, 5, 12)),
            ],
            "timestamps": {
                "purchase": _utc(2018, 5, 1),
                "approved": _utc(2018, 5, 1, 13),
                "delivered_carrier": _utc(2018, 5, 2),
                "delivered_customer": _utc(2018, 5, 8),
                "estimated_delivery": _utc(2018, 5, 15),
            },
        },
        # R1.6 partner + R1.7 payment mismatch
        {
            "_id": "ord_r1_6b_7",
            "order_id": "ord_r1_6b_7",
            "customer_id": "c6",
            "customer": {"customer_id": "c6", "customer_unique_id": "u6", "zip_code_prefix": "01001", "city": "sao paulo", "state": "SP"},
            "order_status": "delivered",
            "items": [_item(1, "p1", "s1", 100.0, 20.0)],
            "payments": [_payment(1, "credit_card", 1, 150.0)],
            "reviews": [_review("rev_shared", 4, _utc(2018, 5, 12))],
            "timestamps": {
                "purchase": _utc(2018, 5, 1),
                "approved": _utc(2018, 5, 1, 13),
                "delivered_carrier": _utc(2018, 5, 2),
                "delivered_customer": _utc(2018, 5, 8),
                "estimated_delivery": _utc(2018, 5, 15),
            },
        },
        # R1.8: payment_type == "not_defined" and small tolerance mismatch (<1.0, not flagged R1.7)
        {
            "_id": "ord_r1_8a",
            "order_id": "ord_r1_8a",
            "customer_id": "c7",
            "customer": {"customer_id": "c7", "customer_unique_id": "u7", "zip_code_prefix": "01001", "city": "sao paulo", "state": "SP"},
            "order_status": "delivered",
            "items": [_item(1, "p1", "s1", 10.0, 0.0)],
            "payments": [
                _payment(1, "credit_card", 1, 10.5),
                _payment(2, "not_defined", 1, 0.0),
            ],
            "reviews": [],
            "timestamps": {
                "purchase": _utc(2018, 5, 1),
                "approved": _utc(2018, 5, 1, 13),
                "delivered_carrier": _utc(2018, 5, 2),
                "delivered_customer": _utc(2018, 5, 8),
                "estimated_delivery": _utc(2018, 5, 15),
            },
        },
        # R1.8: payment_value == 0 on voucher
        {
            "_id": "ord_r1_8b",
            "order_id": "ord_r1_8b",
            "customer_id": "c8",
            "customer": {"customer_id": "c8", "customer_unique_id": "u8", "zip_code_prefix": "01001", "city": "sao paulo", "state": "SP"},
            "order_status": "delivered",
            "items": [_item(1, "p1", "s1", 50.0, 10.0)],
            "payments": [
                _payment(1, "credit_card", 1, 60.0),
                _payment(2, "voucher", 1, 0.0),
            ],
            "reviews": [],
            "timestamps": {
                "purchase": _utc(2018, 5, 1),
                "approved": _utc(2018, 5, 1, 13),
                "delivered_carrier": _utc(2018, 5, 2),
                "delivered_customer": _utc(2018, 5, 8),
                "estimated_delivery": _utc(2018, 5, 15),
            },
        },
    ]

    df = _df_from_rows(spark, tmp_path, "orders_r1", rows, ORDER_SCHEMA)
    clean_1, logs_1, cust_city_changed_1 = repair_orders(df)
    log_map_1 = {entry["rule_id"]: entry["affected"] for entry in logs_1}

    assert log_map_1 == {
        "R1.1": 1,
        "R1.2": 1,
        "R1.3": 1,
        "R1.4": 1,
        "R1.5": 1,
        "R1.6": 2,
        "R1.7": 1,
        "R1.8": 2,
    }
    assert cust_city_changed_1 == 1

    by_id = {row["order_id"]: row.asDict(recursive=True) for row in clean_1.collect()}
    assert set(by_id.keys()) == {
        "ord_r1_3",
        "ord_r1_4",
        "ord_r1_5_6a",
        "ord_r1_6b_7",
        "ord_r1_8a",
        "ord_r1_8b",
    }
    assert by_id["ord_r1_3"]["timestamps"]["approved"] is None
    assert by_id["ord_r1_3"]["flags"]["timestamp_order_issue"] is True
    assert by_id["ord_r1_3"]["customer"]["city"] == "sao paulo"

    assert by_id["ord_r1_4"]["timestamps"]["delivered_carrier"] is None
    assert by_id["ord_r1_4"]["flags"]["timestamp_order_issue"] is True

    assert [r["review_id"] for r in by_id["ord_r1_5_6a"]["reviews"]] == ["rev_shared"]
    assert by_id["ord_r1_5_6a"]["flags"]["shared_review_id"] is True
    assert by_id["ord_r1_6b_7"]["flags"]["shared_review_id"] is True
    assert by_id["ord_r1_6b_7"]["flags"]["payment_mismatch"] is True

    assert by_id["ord_r1_8a"]["flags"]["payment_mismatch"] is False
    assert by_id["ord_r1_8a"]["flags"]["payment_anomaly"] is True
    assert by_id["ord_r1_8b"]["flags"]["payment_anomaly"] is True

    # Idempotency check: second repair pass produces zero changes and identical rows.
    clean_2, logs_2, cust_city_changed_2 = repair_orders(clean_1)
    assert all(entry["affected"] == 0 for entry in logs_2)
    assert cust_city_changed_2 == 0
    by_id_2 = {row["order_id"]: row.asDict(recursive=True) for row in clean_2.collect()}
    assert by_id_2 == by_id


def test_repair_products_r1_9_r1_10_and_idempotency(spark: SparkSession, tmp_path: Path) -> None:
    rows = [
        {
            "_id": "prod_missing",
            "product_id": "prod_missing",
            "category": None,
            "photos_qty": None,
            "weight_g": 200,
            "length_cm": 10,
            "height_cm": 5,
            "width_cm": 8,
        },
        {
            "_id": "prod_pc_gamer",
            "product_id": "prod_pc_gamer",
            "category": {"name_pt": "pc_gamer", "name_en": None},
            "photos_qty": 2,
            "weight_g": 5000,
            "length_cm": 40,
            "height_cm": 30,
            "width_cm": 20,
        },
        {
            "_id": "prod_portateis",
            "product_id": "prod_portateis",
            "category": {
                "name_pt": "portateis_cozinha_e_preparadores_de_alimentos",
                "name_en": None,
            },
            "photos_qty": 3,
            "weight_g": 1500,
            "length_cm": 25,
            "height_cm": 20,
            "width_cm": 15,
        },
        {
            "_id": "prod_ok",
            "product_id": "prod_ok",
            "category": {"name_pt": "beleza_saude", "name_en": "health_beauty"},
            "photos_qty": 1,
            "weight_g": 100,
            "length_cm": 10,
            "height_cm": 10,
            "width_cm": 10,
        },
    ]
    df = _df_from_rows(spark, tmp_path, "products_r1", rows, PRODUCT_SCHEMA)
    clean_1, logs_1 = repair_products(df)
    log_map_1 = {entry["rule_id"]: entry["affected"] for entry in logs_1}
    assert log_map_1 == {"R1.9": 1, "R1.10": 2}

    by_id = {row["product_id"]: row.asDict(recursive=True) for row in clean_1.collect()}
    assert by_id["prod_missing"]["category"] == {"name_pt": "unknown", "name_en": "unknown"}
    assert by_id["prod_pc_gamer"]["category"] == {"name_pt": "pc_gamer", "name_en": "pc_gamer"}
    assert by_id["prod_portateis"]["category"] == {
        "name_pt": "portateis_cozinha_e_preparadores_de_alimentos",
        "name_en": "kitchen_portables_and_food_preparers",
    }
    assert by_id["prod_ok"]["category"] == {"name_pt": "beleza_saude", "name_en": "health_beauty"}

    clean_2, logs_2 = repair_products(clean_1)
    assert all(entry["affected"] == 0 for entry in logs_2)
    by_id_2 = {row["product_id"]: row.asDict(recursive=True) for row in clean_2.collect()}
    assert by_id_2 == by_id


def test_repair_geo_sellers_r1_11_to_r1_14_and_idempotency(spark: SparkSession, tmp_path: Path) -> None:
    geo_rows = [
        # Exact duplicate pair -> R1.11 removes 1
        {"zip_code_prefix": "1001", "lat": -23.55, "lng": -46.63, "city": "São Paulo", "state": "SP"},
        {"zip_code_prefix": "01001", "lat": -23.55, "lng": -46.63, "city": "São Paulo", "state": "SP"},
        # Second valid coordinate in same zip with decomposed tilde
        {"zip_code_prefix": "01001", "lat": -23.56, "lng": -46.64, "city": "sa\u0303o paulo", "state": "SP"},
        # Out-of-bounds coordinate -> R1.12 drops 1
        {"zip_code_prefix": "01001", "lat": 41.15, "lng": -8.61, "city": "porto", "state": "SP"},
    ]
    geo_df = _df_from_rows(spark, tmp_path, "geo_raw_r1", geo_rows, GEO_RAW_SCHEMA)
    clean_geo_zip, clean_geo_city, geo_logs, zip_city_changed, geo_rows_changed = (
        repair_geolocation(geo_df)
    )
    log_map = {entry["rule_id"]: entry["affected"] for entry in geo_logs}
    assert log_map == {"R1.11": 1, "R1.12": 1}
    assert zip_city_changed == 1
    assert geo_rows_changed == 2

    zips = {row["zip_code_prefix"]: row.asDict(recursive=True) for row in clean_geo_zip.collect()}
    assert set(zips.keys()) == {"01001"}
    assert zips["01001"]["city"] == "sao paulo"
    assert zips["01001"]["state"] == "SP"
    assert zips["01001"]["coordinate_count"] == 2
    assert zips["01001"]["location"]["type"] == "Point"
    assert zips["01001"]["location"]["coordinates"] == pytest.approx([-46.635, -23.555])

    cities = {row["_id"]: row.asDict(recursive=True) for row in clean_geo_city.collect()}
    assert "SP|sao paulo" in cities
    assert cities["SP|sao paulo"]["coordinate_count"] == 2

    # Idempotency on clean_geo_zip and clean_sellers
    clean_geo_zip_2, zip_changed_2 = normalize_clean_geo_zip(clean_geo_zip)
    assert zip_changed_2 == 0
    assert {r["zip_code_prefix"]: r.asDict(recursive=True) for r in clean_geo_zip_2.collect()} == zips

    sellers_df = _df_from_rows(
        spark,
        tmp_path,
        "sellers_r1",
        [
            {"_id": "s1", "seller_id": "s1", "zip_code_prefix": "1001", "city": "Santa Barbara d´Oeste", "state": "SP"},
        ],
        SELLER_SCHEMA,
    )
    clean_sellers_1, sell_changed_1 = repair_sellers(sellers_df)
    assert sell_changed_1 == 1
    sell_1_dict = clean_sellers_1.collect()[0].asDict(recursive=True)
    assert sell_1_dict["city"] == "santa barbara d oeste"
    assert sell_1_dict["zip_code_prefix"] == "01001"

    clean_sellers_2, sell_changed_2 = repair_sellers(clean_sellers_1)
    assert sell_changed_2 == 0
    assert clean_sellers_2.collect()[0].asDict(recursive=True) == sell_1_dict


def test_clean_features_r1_13_fallback_and_new_columns(spark: SparkSession, tmp_path: Path) -> None:
    geo_rows = [
        {"zip_code_prefix": "01001", "lat": -23.55, "lng": -46.63, "city": "sao paulo", "state": "SP"},
        {"zip_code_prefix": "20010", "lat": -22.90, "lng": -43.17, "city": "rio de janeiro", "state": "RJ"},
    ]
    geo_df = _df_from_rows(spark, tmp_path, "geo_raw_feat", geo_rows, GEO_RAW_SCHEMA)
    clean_geo_zip, clean_geo_city, _, _, _ = repair_geolocation(geo_df)

    products_df = _df_from_rows(
        spark,
        tmp_path,
        "products_feat",
        [
            {
                "_id": "p_cheap",
                "product_id": "p_cheap",
                "category": {"name_pt": "cat_a", "name_en": "cat_a_en"},
                "photos_qty": 1,
                "weight_g": 100,
                "length_cm": 10,
                "height_cm": 2,
                "width_cm": 5,
            },
            {
                "_id": "p_exp",
                "product_id": "p_exp",
                "category": {"name_pt": "pc_gamer", "name_en": "pc_gamer"},
                "photos_qty": 4,
                "weight_g": 3200,
                "length_cm": 30,
                "height_cm": 20,
                "width_cm": 10,
            },
        ],
        PRODUCT_SCHEMA,
    )
    sellers_df = _df_from_rows(
        spark,
        tmp_path,
        "sellers_feat",
        [
            {"_id": "s_sp", "seller_id": "s_sp", "zip_code_prefix": "01001", "city": "sao paulo", "state": "SP"},
            # Missing ZIP 99999, falls back to (RJ, rio de janeiro) in clean_geo_city
            {"_id": "s_rj_miss", "seller_id": "s_rj_miss", "zip_code_prefix": "99999", "city": "Rio de Janeiro", "state": "RJ"},
        ],
        SELLER_SCHEMA,
    )
    orders_df = _df_from_rows(
        spark,
        tmp_path,
        "orders_feat",
        [
            # Buyer missing ZIP & unknown city -> falls back to SP state centroid; multi-item picks p_exp & s_rj_miss
            {
                "_id": "o_fallback",
                "order_id": "o_fallback",
                "customer_id": "c1",
                "customer": {"customer_id": "c1", "customer_unique_id": "u1", "zip_code_prefix": "88888", "city": "cidade_desconhecida", "state": "SP"},
                "order_status": "delivered",
                "items": [
                    _item(1, "p_cheap", "s_sp", 20.0, 5.0),
                    _item(2, "p_exp", "s_rj_miss", 200.0, 45.0),
                ],
                "payments": [_payment(1, "credit_card", 3, 270.0)],
                "reviews": [_review("r1", 5, _utc(2018, 5, 12))],
                "timestamps": {
                    "purchase": _utc(2018, 5, 1),
                    "approved": _utc(2018, 5, 1, 13),
                    "delivered_carrier": _utc(2018, 5, 2),
                    "delivered_customer": _utc(2018, 5, 6),
                    "estimated_delivery": _utc(2018, 5, 10),
                },
            },
            # Zero-price order -> freight_ratio must be None
            {
                "_id": "o_zero_price",
                "order_id": "o_zero_price",
                "customer_id": "c2",
                "customer": {"customer_id": "c2", "customer_unique_id": "u2", "zip_code_prefix": "01001", "city": "sao paulo", "state": "SP"},
                "order_status": "delivered",
                "items": [_item(1, "p_cheap", "s_sp", 0.0, 10.0)],
                "payments": [_payment(1, "voucher", 1, 10.0)],
                "reviews": [],
                "timestamps": {
                    "purchase": _utc(2018, 5, 1),
                    "approved": _utc(2018, 5, 1, 13),
                    "delivered_carrier": _utc(2018, 5, 2),
                    "delivered_customer": _utc(2018, 5, 6),
                    "estimated_delivery": _utc(2018, 5, 10),
                },
            },
            {
                "_id": "o_null_children",
                "order_id": "o_null_children",
                "customer_id": "c3",
                "customer": {"customer_id": "c3", "customer_unique_id": "u3", "zip_code_prefix": "01001", "city": "sao paulo", "state": "SP"},
                "order_status": "delivered",
                "items": None,
                "payments": None,
                "reviews": [],
                "timestamps": {
                    "purchase": _utc(2018, 5, 1),
                    "approved": _utc(2018, 5, 1, 13),
                    "delivered_carrier": _utc(2018, 5, 2),
                    "delivered_customer": _utc(2018, 5, 6),
                    "estimated_delivery": _utc(2018, 5, 10),
                },
            },
            {
                "_id": "o_placeholder_children",
                "order_id": "o_placeholder_children",
                "customer_id": "c4",
                "customer": {"customer_id": "c4", "customer_unique_id": "u4", "zip_code_prefix": "01001", "city": "sao paulo", "state": "SP"},
                "order_status": "delivered",
                "items": [None, {"order_item_id": None}, _item(1, "p_cheap", "s_sp", 7.0, 2.0)],
                "payments": [None, {"payment_sequential": None}, _payment(1, "credit_card", 1, 9.0)],
                "reviews": [],
                "timestamps": {
                    "purchase": _utc(2018, 5, 1),
                    "approved": _utc(2018, 5, 1, 13),
                    "delivered_carrier": _utc(2018, 5, 2),
                    "delivered_customer": _utc(2018, 5, 6),
                    "estimated_delivery": _utc(2018, 5, 10),
                },
            },
        ],
        ORDER_SCHEMA,
    )

    fallback_stats = compute_missing_zip_fallback_stats(
        orders_df, sellers_df, clean_geo_zip, clean_geo_city
    )
    assert fallback_stats["orders_missing"] == 1
    assert fallback_stats["orders_state_fallback"] == 1
    assert fallback_stats["sellers_missing"] == 1
    assert fallback_stats["sellers_city_fallback"] == 1

    feat_df = build_order_features_from_frames(
        orders_df,
        products_df,
        sellers_df,
        clean_geo_zip,
        source_collection="clean_orders",
        variant="clean",
        geo_city_df=clean_geo_city,
    )
    by_id = {row["order_id"]: row.asDict() for row in feat_df.collect()}

    row1 = by_id["o_fallback"]
    assert row1["seller_state"] == "RJ"
    assert row1["most_expensive_item_category"] == "pc_gamer"
    assert row1["product_weight_g"] == 3200.0
    assert row1["product_volume_cm3"] == 6000.0
    assert row1["product_photos_qty"] == 4
    assert row1["freight_ratio"] == pytest.approx(50.0 / 220.0)
    assert row1["max_distance_km"] is not None and row1["max_distance_km"] > 300.0
    assert row1["same_state_flag"] == 0

    row2 = by_id["o_zero_price"]
    assert row2["freight_ratio"] is None
    assert row2["max_distance_km"] == pytest.approx(0.0)

    row3 = by_id["o_null_children"]
    assert row3["item_count"] == 0
    assert row3["total_price"] == 0.0 and row3["total_freight"] == 0.0
    assert row3["main_payment_method"] is None and row3["max_installments"] is None

    row4 = by_id["o_placeholder_children"]
    assert row4["item_count"] == 1
    assert row4["total_price"] == pytest.approx(7.0)
    assert row4["total_freight"] == pytest.approx(2.0)
    assert row4["main_payment_method"] == "credit_card" and row4["max_installments"] == 1


def test_clean_orders_parquet_schema_uniqueness_no_leakage() -> None:
    assert CLEAN_PARQUET_PATH.is_dir(), f"Missing Parquet output: {CLEAN_PARQUET_PATH}"
    df = pd.read_parquet(CLEAN_PARQUET_PATH)

    expected_columns = {
        "_id",
        "order_id",
        "source_collection",
        "order_status",
        "customer_state",
        "customer_zip_code_prefix",
        "purchase_timestamp",
        "estimated_delivery_timestamp",
        "delivered_customer_timestamp",
        "item_count",
        "seller_count",
        "total_price",
        "total_freight",
        "freight_ratio",
        "max_distance_km",
        "most_expensive_item_category",
        "seller_state",
        "product_weight_g",
        "product_volume_cm3",
        "product_photos_qty",
        "same_state_flag",
        "est_days",
        "delivery_days",
        "delay_days",
        "is_late",
        "order_month",
        "order_year_month",
        "order_day_of_week",
        "review_score",
        "low_score_m0",
        "low_score_m1",
        "main_payment_method",
        "max_installments",
    }
    assert expected_columns.issubset(set(df.columns))

    # Row count & uniqueness (96,478 delivered orders - 8 dropped by R1.1 = 96,470)
    assert len(df) == 96_470
    assert df["order_id"].is_unique
    assert (df["_id"] == df["order_id"]).all()
    assert (df["source_collection"] == "clean_orders").all()
    assert (df["order_status"] == "delivered").all()

    # R1 completeness & repair assertions
    assert df["delivered_customer_timestamp"].notna().all()
    assert (df["delivery_days"] >= 0).all()
    assert df["max_distance_km"].notna().all()
    assert df["most_expensive_item_category"].notna().all()
    assert df["seller_state"].notna().all()

    # No-leakage / invariant checks
    leakage_columns = {
        "delivered_carrier_timestamp",
        "answer_timestamp",
        "review_comment_title",
        "review_comment_message",
    }
    assert leakage_columns.isdisjoint(set(df.columns))

    positive_price = df["total_price"] > 0
    assert pd.Series(
        (df.loc[positive_price, "freight_ratio"] - df.loc[positive_price, "total_freight"] / df.loc[positive_price, "total_price"]).abs()
        < 1e-9
    ).all()
    assert df.loc[~positive_price, "freight_ratio"].isna().all()

    has_delay = df["delay_days"].notna()
    assert df.loc[has_delay, "is_late"].notna().all()
    assert ((df.loc[has_delay, "delay_days"] > 0).astype(int) == df.loc[has_delay, "is_late"].astype(int)).all()

    score_3 = df["review_score"] == 3
    assert df.loc[score_3, "low_score_m0"].isna().all()
    assert (df.loc[score_3, "low_score_m1"] == 0).all()
    score_low = df["review_score"].isin([1, 2])
    assert (df.loc[score_low, "low_score_m0"] == 1).all()
    assert (df.loc[score_low, "low_score_m1"] == 1).all()
    score_high = df["review_score"].isin([4, 5])
    assert (df.loc[score_high, "low_score_m0"] == 0).all()
    assert (df.loc[score_high, "low_score_m1"] == 0).all()
