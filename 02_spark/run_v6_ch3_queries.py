"""Run V6 Chapter 3 Q1–Q7 on the active Olist snapshot and reconcile with pandas.

This runner is read-only against MongoDB. It writes aggregate CSVs and audit
metadata to a new local evidence directory; no order-level output is published.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import tempfile
import time
from typing import Any

import numpy as np
import pandas as pd
from pymongo import MongoClient
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.storagelevel import StorageLevel

from child_arrays import explode_valid_items, explode_valid_payments
from spark_session import MONGO_DATABASE, URI, create_spark_session


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/ch3-spark-queries-20261218-v1"
PUBLICATION_PATH = ROOT / "artifacts/v6/research/g0-v6-label-split-mongo-publish-20261218-v7/publication.json"
E9_QUALITY_PATH = ROOT / "artifacts/v6/research/e9-retrospective-h60-approved-08901c8f5be346f9825c966a4f36670d-v7/data_quality_report.json"
QUERY_NAMES = {
    "q1": "agg_monthly_orders",
    "q2": "agg_review_distribution",
    "q3": "agg_state_risk",
    "q4": "agg_delay_score",
    "q5": "agg_distance_risk",
    "q6": "agg_category_risk",
    "q7": "agg_payment_mix",
}
VALID_SCORES = (1, 2, 3, 4, 5)
SINGLE_PARTITIONER = "com.mongodb.spark.sql.connector.read.partitioner.SinglePartitionPartitioner"


def read_scoped_collection(spark: SparkSession, collection: str) -> DataFrame:
    """Use one Mongo read partition so analytics_reader needs no collStats grant."""
    return (
        spark.read.format("mongodb")
        .option("database", MONGO_DATABASE)
        .option("collection", collection)
        .option("sampleSize", 20_000)
        .option("partitioner", SINGLE_PARTITIONER)
        .load()
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_directory(path: Path) -> str:
    """Hash a Spark directory output through its sorted file manifest."""
    entries: list[dict[str, Any]] = []
    for item in sorted(candidate for candidate in path.rglob("*") if candidate.is_file()):
        entries.append({
            "path": item.relative_to(path).as_posix(),
            "size_bytes": item.stat().st_size,
            "sha256": sha256_file(item),
        })
    if not entries:
        raise RuntimeError(f"Spark feature export is empty: {path}")
    payload = json.dumps(entries, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def money_minor(value: Any) -> int | None:
    if value is None or pd.isna(value):
        return None
    return int((Decimal(str(value)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def valid_review_mask(frame: pd.DataFrame) -> pd.Series:
    score = pd.to_numeric(frame["review_score"], errors="coerce")
    label = pd.to_numeric(frame["label_main"], errors="coerce")
    return (
        frame["label_status"].eq("VALID")
        & score.isin(VALID_SCORES)
        & label.isin((0, 1))
    )


def valid_review_expr() -> Any:
    return (
        (F.col("label_status") == F.lit("VALID"))
        & F.col("review_score").cast("int").isin(*VALID_SCORES)
        & F.col("label_main").cast("int").isin(0, 1)
    )


def pct_column(numerator: Any, denominator: Any, alias: str) -> Any:
    return F.round(
        F.when(denominator > F.lit(0), F.lit(100.0) * numerator / denominator)
        .otherwise(F.lit(None).cast("double")),
        6,
    ).alias(alias)


def python_pct(numerator: int, denominator: int) -> float | None:
    return round(100.0 * numerator / denominator, 6) if denominator else None


def spark_result_pdf(frame: DataFrame, sort_columns: list[str]) -> pd.DataFrame:
    # collect() avoids the PySpark Arrow/distutils path; these are grouped result tables.
    rows = [row.asDict(recursive=True) for row in frame.collect()]
    result = pd.DataFrame.from_records(rows, columns=frame.columns)
    if not result.empty:
        result = result.sort_values(sort_columns, kind="mergesort", na_position="last").reset_index(drop=True)
    return result


def compare_results(actual: pd.DataFrame, expected: pd.DataFrame, sort_columns: list[str]) -> dict[str, Any]:
    actual = actual.sort_values(sort_columns, kind="mergesort", na_position="last").reset_index(drop=True)
    expected = expected.sort_values(sort_columns, kind="mergesort", na_position="last").reset_index(drop=True)
    if list(actual.columns) != list(expected.columns):
        return {"passed": False, "reason": "column_schema_mismatch", "actual_columns": list(actual.columns),
                "expected_columns": list(expected.columns)}
    if len(actual) != len(expected):
        return {"passed": False, "reason": "row_count_mismatch", "actual_rows": len(actual),
                "expected_rows": len(expected)}
    compared = 0
    max_abs_diff = 0.0
    for column in actual.columns:
        left = actual[column]
        right = expected[column]
        if pd.api.types.is_numeric_dtype(left) or pd.api.types.is_numeric_dtype(right):
            left_num = pd.to_numeric(left, errors="coerce").to_numpy(dtype=float)
            right_num = pd.to_numeric(right, errors="coerce").to_numpy(dtype=float)
            if not np.array_equal(np.isnan(left_num), np.isnan(right_num)):
                return {"passed": False, "reason": "null_mask_mismatch", "column": column}
            non_null = ~np.isnan(left_num)
            if not non_null.any():
                continue
            diff = np.abs(left_num[non_null] - right_num[non_null])
            max_abs_diff = max(max_abs_diff, float(diff.max(initial=0.0)))
            all_integer = np.equal(left_num[non_null], np.floor(left_num[non_null])).all() and np.equal(
                right_num[non_null], np.floor(right_num[non_null])
            ).all()
            if all_integer:
                matched = np.array_equal(left_num[non_null].astype("int64"), right_num[non_null].astype("int64"))
            else:
                matched = bool(np.allclose(left_num[non_null], right_num[non_null], rtol=0, atol=1e-8))
            if not matched:
                return {"passed": False, "reason": "numeric_mismatch", "column": column,
                        "max_abs_difference": max_abs_diff}
            compared += int(non_null.sum())
        else:
            left_values = left.astype("string").fillna("<NULL>").tolist()
            right_values = right.astype("string").fillna("<NULL>").tolist()
            if left_values != right_values:
                return {"passed": False, "reason": "value_mismatch", "column": column}
            compared += len(left_values)
    return {"passed": True, "rows_compared": len(actual), "cells_compared": compared,
            "max_abs_numeric_difference": max_abs_diff}


def _query_q1(orders: DataFrame, items_by_order: DataFrame) -> DataFrame:
    amounts = orders.join(items_by_order, "order_id", "left").withColumn(
        "gross_order_value_minor",
        F.when(
            F.col("total_price_minor").isNotNull() & F.col("total_freight_minor").isNotNull(),
            F.col("total_price_minor") + F.col("total_freight_minor"),
        ).otherwise(F.lit(None).cast("long")),
    )
    incomplete = (
        F.col("item_count").isNull()
        | F.col("total_price_minor").isNull()
        | F.col("total_freight_minor").isNull()
    )
    return (
        amounts.filter(F.col("purchase_timestamp").isNotNull())
        .withColumn("purchase_year_month", F.date_format("purchase_timestamp", "yyyy-MM"))
        .groupBy("purchase_year_month")
        .agg(
            F.countDistinct("order_id").cast("long").alias("order_count"),
            F.countDistinct(F.when(F.col("item_count").isNotNull(), F.col("order_id")))
            .cast("long").alias("orders_with_items"),
            F.sum(F.when(incomplete, 1).otherwise(0)).cast("long").alias("incomplete_item_orders"),
            F.sum("total_price_minor").cast("long").alias("total_item_price_minor"),
            F.sum("total_freight_minor").cast("long").alias("total_freight_minor"),
            F.sum("gross_order_value_minor").cast("long").alias("gross_order_value_minor"),
        )
        .select("purchase_year_month", "order_count", "orders_with_items", "incomplete_item_orders",
                "total_item_price_minor", "total_freight_minor", "gross_order_value_minor")
    )


def _query_q2(joined: DataFrame) -> DataFrame:
    reviewed = joined.filter(valid_review_expr()).withColumn("review_score", F.col("review_score").cast("int"))
    counts = reviewed.groupBy("purchase_year_month", "customer_state", "review_score").agg(
        F.countDistinct("order_id").cast("long").alias("review_count")
    )
    totals = Window.partitionBy("purchase_year_month", "customer_state")
    return counts.withColumn("reviewed_order_count", F.sum("review_count").over(totals).cast("long")) \
        .withColumn("review_share_pct", pct_column(F.col("review_count"), F.col("reviewed_order_count"), "_share")) \
        .select("purchase_year_month", "customer_state", "review_score", "review_count",
                "reviewed_order_count", "review_share_pct")


def _query_q3(joined: DataFrame) -> DataFrame:
    is_reviewed = valid_review_expr()
    delivery_ok = F.col("is_late").cast("int").isin(0, 1)
    state = F.coalesce(F.trim(F.col("customer_state")), F.lit("unknown"))
    grouped = joined.withColumn("customer_state", state).groupBy("customer_state").agg(
        F.countDistinct("order_id").cast("long").alias("order_count"),
        F.countDistinct(F.when(delivery_ok, F.col("order_id"))).cast("long").alias("delivery_eligible_orders"),
        F.countDistinct(F.when(delivery_ok & (F.col("is_late") == 1), F.col("order_id")))
        .cast("long").alias("late_orders"),
        F.countDistinct(F.when(is_reviewed, F.col("order_id"))).cast("long").alias("reviewed_orders"),
        F.countDistinct(F.when(is_reviewed & (F.col("label_main") == 1), F.col("order_id")))
        .cast("long").alias("low_review_orders"),
    )
    return grouped.withColumn(
        "late_rate_pct", pct_column(F.col("late_orders"), F.col("delivery_eligible_orders"), "_late_rate")
    ).withColumn(
        "low_review_rate_pct", pct_column(F.col("low_review_orders"), F.col("reviewed_orders"), "_low_rate")
    ).select("customer_state", "order_count", "delivery_eligible_orders", "late_orders", "late_rate_pct",
             "reviewed_orders", "low_review_orders", "low_review_rate_pct")


def _delay_bucket(column: Any) -> Any:
    return (
        F.when(column.isNull(), "not_delivered_or_missing_delay")
        .when(column < 0, "early")
        .when(column == 0, "on_time")
        .when(column <= 7, "1-7_days_late")
        .when(column <= 14, "8-14_days_late")
        .otherwise("15+_days_late")
    )


def _query_q4(joined: DataFrame) -> DataFrame:
    is_reviewed = valid_review_expr()
    delivered = joined.filter(F.col("feature_present")) \
        .withColumn("delay_bucket", _delay_bucket(F.col("delay_days").cast("int")))
    grouped = delivered.groupBy("delay_bucket").agg(
        F.countDistinct("order_id").cast("long").alias("delivered_order_count"),
        F.countDistinct(F.when(is_reviewed, F.col("order_id"))).cast("long").alias("reviewed_orders"),
        F.countDistinct(F.when(is_reviewed & (F.col("label_main") == 1), F.col("order_id")))
        .cast("long").alias("low_review_orders"),
        F.round(F.avg(F.col("delay_days").cast("double")), 6).alias("average_delay_days"),
    )
    return grouped.withColumn(
        "low_review_rate_pct", pct_column(F.col("low_review_orders"), F.col("reviewed_orders"), "_low_rate")
    ).select("delay_bucket", "delivered_order_count", "reviewed_orders", "low_review_orders",
             "low_review_rate_pct", "average_delay_days")


def _distance_bucket(column: Any) -> Any:
    return (
        F.when(column.isNull() | (column < 0), "unknown_or_missing")
        .when(column < 100, "00-100_km")
        .when(column < 500, "100-500_km")
        .when(column < 1000, "500-1000_km")
        .when(column < 2000, "1000-2000_km")
        .otherwise("2000+_km")
    )


def _query_q5(joined: DataFrame) -> DataFrame:
    is_reviewed = valid_review_expr()
    distance = F.col("max_distance_km").cast("double")
    feature_rows = joined.filter(F.col("feature_present")).withColumn("distance_band", _distance_bucket(distance))
    grouped = feature_rows.groupBy("distance_band").agg(
        F.countDistinct("order_id").cast("long").alias("order_count"),
        F.round(F.avg(distance), 6).alias("average_max_distance_km"),
        F.round(F.avg(F.col("total_freight_minor")), 6).alias("average_freight_minor"),
        F.countDistinct(F.when(is_reviewed, F.col("order_id"))).cast("long").alias("reviewed_orders"),
        F.countDistinct(F.when(is_reviewed & (F.col("label_main") == 1), F.col("order_id")))
        .cast("long").alias("low_review_orders"),
    )
    return grouped.withColumn(
        "low_review_rate_pct", pct_column(F.col("low_review_orders"), F.col("reviewed_orders"), "_low_rate")
    ).select("distance_band", "order_count", "average_max_distance_km", "average_freight_minor",
             "reviewed_orders", "low_review_orders", "low_review_rate_pct")


def _query_q6(joined: DataFrame) -> DataFrame:
    is_reviewed = valid_review_expr()
    category_rows = joined.filter(
        F.col("feature_present") & F.col("most_expensive_item_category").isNotNull()
        & (F.length(F.trim(F.col("most_expensive_item_category"))) > 0)
    )
    grouped = category_rows.groupBy("most_expensive_item_category").agg(
        F.countDistinct("order_id").cast("long").alias("category_order_count"),
        F.countDistinct(F.when(is_reviewed, F.col("order_id"))).cast("long").alias("reviewed_orders"),
        F.countDistinct(F.when(is_reviewed & (F.col("label_main") == 1), F.col("order_id")))
        .cast("long").alias("low_review_orders"),
    ).filter(F.col("reviewed_orders") >= 100)
    return grouped.withColumn(
        "low_review_rate_pct", pct_column(F.col("low_review_orders"), F.col("reviewed_orders"), "_low_rate")
    ).select("most_expensive_item_category", "category_order_count", "reviewed_orders", "low_review_orders",
             "low_review_rate_pct")


def _query_q7(payment_rows: DataFrame) -> DataFrame:
    method = F.when(
        F.col("payment_type").isNull() | (F.length(F.trim(F.col("payment_type"))) == 0), "unknown"
    ).otherwise(F.trim(F.col("payment_type")))
    valid = payment_rows.filter(F.col("payment_value").isNotNull() & (F.col("payment_value") >= 0)) \
        .withColumn("payment_type", method) \
        .withColumn("payment_value_minor", F.round(F.col("payment_value") * 100).cast("long"))
    # Aggregate payment rows at order+method before the final method rollup.
    payments_agg = valid.groupBy("order_id", "payment_type").agg(
        F.count(F.lit(1)).cast("long").alias("payment_record_count"),
        F.sum("payment_value_minor").cast("long").alias("payment_value_minor"),
    )
    by_method = payments_agg.groupBy("payment_type").agg(
        F.sum("payment_record_count").cast("long").alias("payment_record_count"),
        F.countDistinct("order_id").cast("long").alias("order_count"),
        F.sum("payment_value_minor").cast("long").alias("payment_value_minor"),
    )
    totals = by_method.agg(
        F.sum("payment_record_count").cast("long").alias("_total_payment_records"),
        F.sum("payment_value_minor").cast("long").alias("_total_payment_value_minor"),
    )
    return by_method.crossJoin(totals).withColumn(
        "payment_record_share_pct", pct_column(
            F.col("payment_record_count"), F.col("_total_payment_records"), "_record_share"
        )
    ).withColumn(
        "payment_value_share_pct", pct_column(
            F.col("payment_value_minor"), F.col("_total_payment_value_minor"), "_value_share"
        )
    ).select("payment_type", "payment_record_count", "order_count", "payment_value_minor",
             "payment_record_share_pct", "payment_value_share_pct")


def _pandas_aggregates(
    database: Any, lineage: dict[str, str], snapshot_id: str, feature: dict[str, Any]
) -> tuple[dict[str, pd.DataFrame], dict[str, int]]:
    order_query = {"source_run_id": lineage["source_run_id"], "data_version": lineage["source_data_version"]}
    order_projection = {
        "_id": 0, "order_id": 1, "order_status": 1, "customer.state": 1,
        "timestamps.purchase": 1, "items": 1, "payments": 1,
    }
    base_rows: list[dict[str, Any]] = []
    item_rows: list[dict[str, Any]] = []
    payment_rows: list[dict[str, Any]] = []
    item_keys: set[tuple[str, int]] = set()
    payment_keys: set[tuple[str, int]] = set()
    for document in database["clean_orders"].find(order_query, order_projection).batch_size(2000):
        order_id = str(document["order_id"])
        timestamps = document.get("timestamps") or {}
        customer = document.get("customer") or {}
        base_rows.append({
            "order_id": order_id,
            "order_status": document.get("order_status"),
            "customer_state": (str(customer.get("state")).strip() if customer.get("state") is not None else None),
            "purchase_timestamp": timestamps.get("purchase"),
        })
        for item in document.get("items") or []:
            item_id = item.get("order_item_id")
            if item_id is None:
                continue
            item_id = int(item_id)
            if item_id <= 0:
                raise ValueError("Invalid non-positive order_item_id in current clean source.")
            key = (order_id, item_id)
            if key in item_keys:
                raise ValueError("Duplicate order_id/order_item_id in current clean source.")
            item_keys.add(key)
            item_rows.append({
                "order_id": order_id,
                "order_item_id": item_id,
                "item_price_minor": money_minor(item.get("price")),
                "freight_minor": money_minor(item.get("freight_value")),
            })
        for payment in document.get("payments") or []:
            sequential = payment.get("payment_sequential")
            if sequential is None:
                continue
            sequential = int(sequential)
            key = (order_id, sequential)
            if key in payment_keys:
                raise ValueError("Duplicate order_id/payment_sequential in current clean source.")
            payment_keys.add(key)
            payment_type = payment.get("payment_type")
            if payment_type is None or not str(payment_type).strip():
                payment_type = "unknown"
            payment_rows.append({
                "order_id": order_id,
                "payment_sequential": sequential,
                "payment_type": str(payment_type).strip(),
                "payment_value_minor": money_minor(payment.get("payment_value")),
            })

    orders = pd.DataFrame.from_records(base_rows)
    items = pd.DataFrame.from_records(item_rows)
    payments = pd.DataFrame.from_records(payment_rows)
    if orders["order_id"].duplicated().any():
        raise ValueError("Current clean_orders does not have one row per order.")

    items["item_price_minor"] = pd.to_numeric(items["item_price_minor"], errors="coerce")
    items["freight_minor"] = pd.to_numeric(items["freight_minor"], errors="coerce")
    item_agg = items.groupby("order_id", as_index=False).agg(
        item_count=("order_item_id", "nunique"),
        total_item_price_minor=("item_price_minor", lambda values: values.sum(min_count=1)),
        total_freight_minor=("freight_minor", lambda values: values.sum(min_count=1)),
    )
    payments["payment_value_minor"] = pd.to_numeric(payments["payment_value_minor"], errors="coerce")
    labels_query = {
        "snapshot_id": snapshot_id,
        "record_type": "CANONICAL_FIRST_VALID_REVIEW",
        "source_run_id": lineage["source_run_id"],
        "source_data_version": lineage["source_data_version"],
        "source_manifest_sha256": lineage["source_manifest_sha256"],
        "source_stage_status": "REPAIRED",
        "source_approval_status": "APPROVED",
        "repair_run_id": lineage["repair_run_id"],
    }
    labels = pd.DataFrame.from_records(database["v6_labels"].find(
        labels_query,
        {"_id": 0, "order_id": 1, "review_score": 1, "label_main": 1, "label_status": 1},
    ))
    features_query = {
        "source_run_id": lineage["source_run_id"],
        "data_version": lineage["source_data_version"],
        "source_manifest_sha256": lineage["source_manifest_sha256"],
        "feature_run_id": feature["feature_run_id"],
        "source_collection": "clean_orders",
    }
    features = pd.DataFrame.from_records(database[feature["output_collection"]].find(
        features_query,
        {"_id": 0, "order_id": 1, "feature_run_id": 1, "customer_state": 1, "is_late": 1,
         "delay_days": 1, "max_distance_km": 1, "most_expensive_item_category": 1},
    )).rename(columns={"customer_state": "feature_customer_state"})
    if labels["order_id"].duplicated().any() or features["order_id"].duplicated().any():
        raise ValueError("Canonical labels or feature snapshot has duplicate order_id rows.")
    joined = orders.merge(item_agg, on="order_id", how="left", validate="one_to_one")
    joined = joined.merge(labels, on="order_id", how="left", validate="one_to_one")
    joined = joined.merge(features, on="order_id", how="left", validate="one_to_one")
    joined["purchase_year_month"] = pd.to_datetime(joined["purchase_timestamp"], errors="coerce").dt.strftime("%Y-%m")
    joined["feature_present"] = joined["feature_run_id"].notna()

    # Q1: each source order remains represented; orders without item arrays remain in count and are flagged.
    q1_input = joined.dropna(subset=["purchase_year_month"]).copy()
    q1_input["gross_order_value_minor"] = q1_input["total_item_price_minor"] + q1_input["total_freight_minor"]
    q1_input["incomplete_item"] = (
        q1_input["item_count"].isna()
        | q1_input["total_item_price_minor"].isna()
        | q1_input["total_freight_minor"].isna()
    )
    q1 = q1_input.groupby("purchase_year_month", as_index=False, dropna=False).agg(
        order_count=("order_id", "nunique"),
        orders_with_items=("item_count", "count"),
        incomplete_item_orders=("incomplete_item", "sum"),
        total_item_price_minor=("total_item_price_minor", lambda values: values.sum(min_count=1)),
        total_freight_minor=("total_freight_minor", lambda values: values.sum(min_count=1)),
        gross_order_value_minor=("gross_order_value_minor", lambda values: values.sum(min_count=1)),
    )
    q1 = q1[["purchase_year_month", "order_count", "orders_with_items", "incomplete_item_orders",
             "total_item_price_minor", "total_freight_minor", "gross_order_value_minor"]]

    # Q2: monthly/state review distribution uses only valid canonical H=60 label records.
    valid_reviews = joined.loc[valid_review_mask(joined)].copy()
    valid_reviews["review_score"] = pd.to_numeric(valid_reviews["review_score"], errors="coerce").astype("int64")
    q2 = valid_reviews.groupby(["purchase_year_month", "customer_state", "review_score"], as_index=False, dropna=False) \
        .agg(review_count=("order_id", "nunique"))
    q2["reviewed_order_count"] = q2.groupby(["purchase_year_month", "customer_state"])["review_count"].transform("sum")
    q2["review_share_pct"] = (100.0 * q2["review_count"] / q2["reviewed_order_count"]).round(6)
    q2 = q2[["purchase_year_month", "customer_state", "review_score", "review_count", "reviewed_order_count", "review_share_pct"]]

    # Q3: late denominator is delivered orders with a known binary late flag; review denominator is valid labels.
    state_groups = []
    for state, group in joined.assign(customer_state=joined["customer_state"].fillna("unknown")).groupby("customer_state", dropna=False):
        reviewed = valid_review_mask(group)
        delivery_eligible = pd.to_numeric(group["is_late"], errors="coerce").isin((0, 1))
        late_orders = group.loc[delivery_eligible & pd.to_numeric(group["is_late"], errors="coerce").eq(1), "order_id"].nunique()
        reviewed_orders = group.loc[reviewed, "order_id"].nunique()
        low_orders = group.loc[reviewed & pd.to_numeric(group["label_main"], errors="coerce").eq(1), "order_id"].nunique()
        state_groups.append({
            "customer_state": state,
            "order_count": int(group["order_id"].nunique()),
            "delivery_eligible_orders": int(group.loc[delivery_eligible, "order_id"].nunique()),
            "late_orders": int(late_orders),
            "late_rate_pct": python_pct(int(late_orders), int(group.loc[delivery_eligible, "order_id"].nunique())),
            "reviewed_orders": int(reviewed_orders),
            "low_review_orders": int(low_orders),
            "low_review_rate_pct": python_pct(int(low_orders), int(reviewed_orders)),
        })
    q3 = pd.DataFrame.from_records(state_groups)

    # Q4: delay bucket applies only to feature rows for delivered orders.
    delivered = joined.loc[joined["feature_present"]].copy()
    delay = pd.to_numeric(delivered["delay_days"], errors="coerce")
    delivered["delay_bucket"] = np.select(
        [delay.isna(), delay < 0, delay == 0, delay.between(1, 7), delay.between(8, 14)],
        ["not_delivered_or_missing_delay", "early", "on_time", "1-7_days_late", "8-14_days_late"],
        default="15+_days_late",
    )
    q4_groups = []
    for bucket, group in delivered.groupby("delay_bucket", dropna=False):
        reviewed = valid_review_mask(group)
        reviewed_orders = int(group.loc[reviewed, "order_id"].nunique())
        low_orders = int(group.loc[reviewed & pd.to_numeric(group["label_main"], errors="coerce").eq(1), "order_id"].nunique())
        vals = pd.to_numeric(group["delay_days"], errors="coerce")
        q4_groups.append({
            "delay_bucket": bucket,
            "delivered_order_count": int(group["order_id"].nunique()),
            "reviewed_orders": reviewed_orders,
            "low_review_orders": low_orders,
            "low_review_rate_pct": python_pct(low_orders, reviewed_orders),
            "average_delay_days": round(float(vals.mean()), 6) if vals.notna().any() else None,
        })
    q4 = pd.DataFrame.from_records(q4_groups)

    # Q5: distance is a retrospective clean-geolocation feature, not a ground-truth route distance.
    feature_rows = joined.loc[joined["feature_present"]].copy()
    distance = pd.to_numeric(feature_rows["max_distance_km"], errors="coerce")
    feature_rows["distance_band"] = np.select(
        [distance.isna() | (distance < 0), distance < 100, distance < 500, distance < 1000, distance < 2000],
        ["unknown_or_missing", "00-100_km", "100-500_km", "500-1000_km", "1000-2000_km"],
        default="2000+_km",
    )
    freight = pd.to_numeric(feature_rows["total_freight_minor"], errors="coerce")
    q5_groups = []
    for band, group in feature_rows.groupby("distance_band", dropna=False):
        reviewed = valid_review_mask(group)
        reviewed_orders = int(group.loc[reviewed, "order_id"].nunique())
        low_orders = int(group.loc[reviewed & pd.to_numeric(group["label_main"], errors="coerce").eq(1), "order_id"].nunique())
        dist_values = pd.to_numeric(group["max_distance_km"], errors="coerce")
        freight_values = pd.to_numeric(group["total_freight_minor"], errors="coerce")
        q5_groups.append({
            "distance_band": band,
            "order_count": int(group["order_id"].nunique()),
            "average_max_distance_km": round(float(dist_values.mean()), 6) if dist_values.notna().any() else None,
            "average_freight_minor": round(float(freight_values.mean()), 6) if freight_values.notna().any() else None,
            "reviewed_orders": reviewed_orders,
            "low_review_orders": low_orders,
            "low_review_rate_pct": python_pct(low_orders, reviewed_orders),
        })
    q5 = pd.DataFrame.from_records(q5_groups)

    # Q6: one most-expensive-item category per delivered order; threshold is 100 distinct reviewed orders.
    category_rows = feature_rows.loc[
        feature_rows["most_expensive_item_category"].notna()
        & feature_rows["most_expensive_item_category"].astype("string").str.strip().ne("")
    ]
    q6_groups = []
    for category, group in category_rows.groupby("most_expensive_item_category", dropna=False):
        reviewed = valid_review_mask(group)
        reviewed_orders = int(group.loc[reviewed, "order_id"].nunique())
        if reviewed_orders < 100:
            continue
        low_orders = int(group.loc[reviewed & pd.to_numeric(group["label_main"], errors="coerce").eq(1), "order_id"].nunique())
        q6_groups.append({
            "most_expensive_item_category": category,
            "category_order_count": int(group["order_id"].nunique()),
            "reviewed_orders": reviewed_orders,
            "low_review_orders": low_orders,
            "low_review_rate_pct": python_pct(low_orders, reviewed_orders),
        })
    q6 = pd.DataFrame.from_records(q6_groups, columns=["most_expensive_item_category", "category_order_count",
                                                       "reviewed_orders", "low_review_orders", "low_review_rate_pct"])

    # Q7: flatten payment arrays independently from items, aggregate order+method before method rollup.
    payment_valid = payments.loc[payments["payment_value_minor"].notna() & (payments["payment_value_minor"] >= 0)].copy()
    payment_agg = payment_valid.groupby(["order_id", "payment_type"], as_index=False, dropna=False).agg(
        payment_record_count=("payment_sequential", "size"),
        payment_value_minor=("payment_value_minor", "sum"),
    )
    q7 = payment_agg.groupby("payment_type", as_index=False, dropna=False).agg(
        payment_record_count=("payment_record_count", "sum"),
        order_count=("order_id", "nunique"),
        payment_value_minor=("payment_value_minor", "sum"),
    )
    total_payment_records = int(q7["payment_record_count"].sum())
    total_payment_minor = int(q7["payment_value_minor"].sum())
    q7["payment_record_share_pct"] = (100.0 * q7["payment_record_count"] / total_payment_records).round(6)
    q7["payment_value_share_pct"] = (100.0 * q7["payment_value_minor"] / total_payment_minor).round(6)
    q7 = q7[["payment_type", "payment_record_count", "order_count", "payment_value_minor",
             "payment_record_share_pct", "payment_value_share_pct"]]

    return {
        "q1": q1, "q2": q2, "q3": q3, "q4": q4, "q5": q5, "q6": q6, "q7": q7,
    }, {
        "clean_orders": len(orders),
        "clean_order_item_rows": len(items),
        "clean_orders_with_items": int(items["order_id"].nunique()) if not items.empty else 0,
        "canonical_label_rows": len(labels),
        "valid_canonical_labels": int(valid_review_mask(labels).sum()) if not labels.empty else 0,
        "feature_rows": len(features),
        "feature_delivered_rows": int(features["order_id"].nunique()) if not features.empty else 0,
        "valid_payment_rows": len(payment_valid),
        "payment_orders": int(payment_valid["order_id"].nunique()) if not payment_valid.empty else 0,
    }


def _pandas_oracle_from_mongo(client: MongoClient, lineage: dict[str, str], snapshot_id: str,
                              feature: dict[str, Any]) -> tuple[dict[str, pd.DataFrame], dict[str, int]]:
    return _pandas_aggregates(client[MONGO_DATABASE], lineage, snapshot_id, feature)


def run(output: Path, *, export_model_features: bool = False) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite Chapter 3 evidence: {output}")
    if not URI or not os.getenv("MONGO_URI"):
        raise RuntimeError("Set MONGO_URI to the scoped read-only analytics principal before running.")

    publication = load_json(PUBLICATION_PATH)
    quality = load_json(E9_QUALITY_PATH)
    if publication.get("status") != "PUBLISHED_COMPLETE":
        raise RuntimeError("The current V6 labels/splits publication is not complete.")
    snapshot_id = publication["snapshot_id"]
    mongo = MongoClient(URI, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000)
    spark: SparkSession | None = None
    caches: list[DataFrame] = []
    try:
        mongo.admin.command("ping")
        database = mongo[MONGO_DATABASE]
        registry = database["source_manifest_registry"].find_one({"_id": "olist"})
        if not isinstance(registry, dict):
            raise RuntimeError("Approved Olist registry pointer is unavailable.")
        lineage = {
            "source_run_id": str(registry.get("run_id", "")),
            "source_data_version": str(registry.get("data_version", "")),
            "source_manifest_sha256": str(registry.get("source_manifest_sha256", "")),
            "source_scope": str(registry.get("scope", "")),
            "source_stage_status": str(registry.get("stage_status", "")),
            "source_approval_status": str(registry.get("approval_status", "")),
            "repair_run_id": str(registry.get("repair_run_id", "")),
        }
        if not (
            registry.get("status") == "READY" and registry.get("scope") == "RAW_DATASET"
            and registry.get("stage_status") == "REPAIRED" and registry.get("approval_status") == "APPROVED"
            and not registry.get("writer_lock_owner")
        ):
            raise RuntimeError("Current Olist registry is not unlocked READY/APPROVED/REPAIRED.")
        feature = registry.get("feature_outputs", {}).get("clean")
        if not isinstance(feature, dict) or not (
            feature.get("run_id") == lineage["source_run_id"]
            and str(feature.get("data_version")) == lineage["source_data_version"]
            and feature.get("source_manifest_sha256") == lineage["source_manifest_sha256"]
            and feature.get("repair_run_id") == lineage["repair_run_id"]
            and feature.get("source_collection") == "clean_orders"
            and feature.get("output_collection") == "order_features_clean_orders"
        ):
            raise RuntimeError("Clean feature pointer does not match the active approved generation.")
        if publication.get("source_lineage") != {
            "source_run_id": lineage["source_run_id"],
            "source_data_version": lineage["source_data_version"],
            "source_manifest_sha256": lineage["source_manifest_sha256"],
            "source_scope": lineage["source_scope"],
            "source_stage_status": lineage["source_stage_status"],
            "source_approval_status": lineage["source_approval_status"],
            "repair_run_id": lineage["repair_run_id"],
        }:
            raise RuntimeError("Published canonical labels are not on the current repaired lineage.")

        pandas_oracle, pandas_input_counts = _pandas_oracle_from_mongo(mongo, lineage, snapshot_id, feature)
        if pandas_input_counts["clean_orders"] != int(registry["repair_output_collection_counts"]["clean_orders"]):
            raise RuntimeError("Pandas source count does not match the active clean_orders registry count.")
        if pandas_input_counts["canonical_label_rows"] != publication["label_document_count"]:
            raise RuntimeError("Canonical snapshot row count differs from the approved publication marker.")
        if pandas_input_counts["feature_rows"] != feature["row_count"]:
            raise RuntimeError("Current feature row count differs from its ready pointer.")
        if pandas_input_counts["feature_delivered_rows"] != sum(
            1 for row in database["clean_orders"].find(
                {"source_run_id": lineage["source_run_id"], "data_version": lineage["source_data_version"],
                 "order_status": "delivered"}, {"_id": 1}
            )
        ):
            raise RuntimeError("Feature snapshot does not cover the current delivered-order population.")

        spark = create_spark_session("v6-ch3-queries-q1-q7")
        spark.conf.set("spark.sql.execution.arrow.pyspark.enabled", "false")
        raw_orders = read_scoped_collection(spark, "clean_orders").filter(
            (F.col("source_run_id") == lineage["source_run_id"])
            & (F.col("data_version").cast("string") == lineage["source_data_version"])
        ).select(
            "order_id", "source_run_id", "data_version", "order_status", "customer", "timestamps", "items", "payments"
        ).persist(StorageLevel.MEMORY_AND_DISK)
        caches.append(raw_orders)
        orders_count = raw_orders.count()
        order_ids = raw_orders.select("order_id").distinct().count()
        if orders_count != pandas_input_counts["clean_orders"] or order_ids != orders_count:
            raise RuntimeError("Spark clean_orders count or order_id uniqueness differs from the source audit.")

        orders = raw_orders.select(
            F.col("order_id").cast("string").alias("order_id"),
            F.lower(F.trim(F.col("order_status"))).alias("order_status"),
            F.trim(F.col("customer.state").cast("string")).alias("customer_state"),
            F.col("timestamps.purchase").cast("timestamp").alias("purchase_timestamp"),
        ).persist(StorageLevel.MEMORY_AND_DISK)
        caches.append(orders)
        orders.count()

        item_rows = explode_valid_items(raw_orders).withColumn(
            "item_price_minor", F.round(F.col("item_price") * 100).cast("long")
        ).withColumn("freight_minor", F.round(F.col("freight_value") * 100).cast("long"))
        item_rows = item_rows.withColumn(
            "gross_item_minor",
            F.when(
                F.col("item_price_minor").isNotNull() & F.col("freight_minor").isNotNull(),
                F.col("item_price_minor") + F.col("freight_minor"),
            ).otherwise(F.lit(None).cast("long")),
        ).persist(StorageLevel.MEMORY_AND_DISK)
        caches.append(item_rows)
        item_count = item_rows.count()
        duplicate_item_keys = item_rows.groupBy("order_id", "order_item_id").count().filter(F.col("count") > 1).limit(1).count()
        items_by_order = item_rows.groupBy("order_id").agg(
            F.countDistinct("order_item_id").cast("long").alias("item_count"),
            F.sum("item_price_minor").cast("long").alias("total_price_minor"),
            F.sum("freight_minor").cast("long").alias("total_freight_minor"),
        )
        item_order_count = items_by_order.count()

        current_labels = read_scoped_collection(spark, "v6_labels").filter(
            (F.col("snapshot_id") == snapshot_id)
            & (F.col("record_type") == "CANONICAL_FIRST_VALID_REVIEW")
            & (F.col("source_run_id") == lineage["source_run_id"])
            & (F.col("source_data_version") == lineage["source_data_version"])
            & (F.col("source_manifest_sha256") == lineage["source_manifest_sha256"])
            & (F.col("source_stage_status") == "REPAIRED")
            & (F.col("source_approval_status") == "APPROVED")
            & (F.col("repair_run_id") == lineage["repair_run_id"])
        ).select(
            F.col("order_id").cast("string").alias("order_id"),
            F.col("review_score").cast("int").alias("review_score"),
            F.col("label_main").cast("int").alias("label_main"),
            F.col("label_status").cast("string").alias("label_status"),
        ).persist(StorageLevel.MEMORY_AND_DISK)
        caches.append(current_labels)
        labels_count = current_labels.count()
        label_ids = current_labels.select("order_id").distinct().count()
        if labels_count != publication["label_document_count"] or labels_count != label_ids:
            raise RuntimeError("Current canonical label snapshot is not one row per source order.")

        current_features = read_scoped_collection(spark, feature["output_collection"]).filter(
            (F.col("source_run_id") == lineage["source_run_id"])
            & (F.col("data_version").cast("string") == lineage["source_data_version"])
            & (F.col("source_manifest_sha256") == lineage["source_manifest_sha256"])
            & (F.col("feature_run_id") == feature["feature_run_id"])
            & (F.col("source_collection") == "clean_orders")
        ).select(
            F.col("order_id").cast("string").alias("order_id"),
            F.col("feature_run_id").cast("string").alias("feature_run_id"),
            F.col("customer_state").cast("string").alias("feature_customer_state"),
            F.col("is_late").cast("int").alias("is_late"),
            F.col("delay_days").cast("int").alias("delay_days"),
            F.col("max_distance_km").cast("double").alias("max_distance_km"),
            F.col("most_expensive_item_category").cast("string").alias("most_expensive_item_category"),
        ).persist(StorageLevel.MEMORY_AND_DISK)
        caches.append(current_features)
        feature_count = current_features.count()
        feature_ids = current_features.select("order_id").distinct().count()
        if feature_count != feature["row_count"] or feature_count != feature_ids:
            raise RuntimeError("Current feature snapshot count or order uniqueness differs from its pointer.")

        model_feature_frame: DataFrame | None = None
        if export_model_features:
            model_feature_frame = read_scoped_collection(spark, feature["output_collection"]).filter(
                (F.col("source_run_id") == lineage["source_run_id"])
                & (F.col("data_version").cast("string") == lineage["source_data_version"])
                & (F.col("source_manifest_sha256") == lineage["source_manifest_sha256"])
                & (F.col("feature_run_id") == feature["feature_run_id"])
                & (F.col("source_collection") == "clean_orders")
            ).select(
                F.col("order_id").cast("string").alias("order_id"),
                F.col("customer_state").cast("string").alias("customer_state"),
                F.col("customer_zip_code_prefix").cast("string").alias("customer_zip_code_prefix"),
                F.col("order_month").cast("int").alias("order_month"),
                F.col("order_day_of_week").cast("int").alias("order_day_of_week"),
                F.col("item_count").cast("int").alias("item_count"),
                F.col("seller_count").cast("int").alias("seller_count"),
                F.col("total_price").cast("double").alias("total_price"),
                F.col("total_freight").cast("double").alias("total_freight"),
                F.col("source_collection").cast("string").alias("source_collection"),
                F.col("source_run_id").cast("string").alias("source_run_id"),
                F.col("data_version").cast("string").alias("data_version"),
                F.col("feature_run_id").cast("string").alias("feature_run_id"),
                F.col("source_manifest_sha256").cast("string").alias("source_manifest_sha256"),
            ).persist(StorageLevel.MEMORY_AND_DISK)
            caches.append(model_feature_frame)
            exported_rows = model_feature_frame.count()
            if exported_rows != feature_count or model_feature_frame.select("order_id").distinct().count() != exported_rows:
                raise RuntimeError("Model-feature export count or order uniqueness differs from the active feature pointer.")

        payment_rows = explode_valid_payments(raw_orders).persist(StorageLevel.MEMORY_AND_DISK)
        caches.append(payment_rows)
        payment_count = payment_rows.count()
        duplicate_payment_keys = payment_rows.groupBy("order_id", "payment_sequential").count() \
            .filter(F.col("count") > 1).limit(1).count()
        valid_payment_rows = payment_rows.filter(
            F.col("payment_value").isNotNull() & (F.col("payment_value") >= 0)
        )

        # Reduce each child array independently, then join order-level results exactly once.
        items_by_order = items_by_order.withColumnRenamed("item_count", "item_count")
        base = orders.withColumn("purchase_year_month", F.date_format("purchase_timestamp", "yyyy-MM"))
        labels_for_join = current_labels.select("order_id", "review_score", "label_main", "label_status")
        features_for_join = current_features.withColumn("feature_present", F.lit(True)).drop("feature_run_id")
        amount_for_join = items_by_order.select("order_id", "item_count", "total_price_minor", "total_freight_minor")
        joined = base.join(labels_for_join, "order_id", "left") \
            .join(features_for_join, "order_id", "left") \
            .join(amount_for_join, "order_id", "left") \
            .withColumn("feature_present", F.coalesce(F.col("feature_present"), F.lit(False))) \
            .persist(StorageLevel.MEMORY_AND_DISK)
        caches.append(joined)
        joined_count = joined.count()
        joined_ids = joined.select("order_id").distinct().count()
        if joined_count != orders_count or joined_ids != orders_count:
            raise RuntimeError("Left joins changed source order cardinality.")

        spark_queries = {
            "q1": (_query_q1(orders, amount_for_join), ["purchase_year_month"]),
            "q2": (_query_q2(joined), ["purchase_year_month", "customer_state", "review_score"]),
            "q3": (_query_q3(joined), ["customer_state"]),
            "q4": (_query_q4(joined), ["delay_bucket"]),
            "q5": (_query_q5(joined), ["distance_band"]),
            "q6": (_query_q6(joined), ["most_expensive_item_category"]),
            "q7": (_query_q7(valid_payment_rows), ["payment_type"]),
        }
        q_spark_results: dict[str, pd.DataFrame] = {}
        q_metrics: dict[str, dict[str, Any]] = {}
        eligible_counts = {
            "q1": orders.filter(F.col("purchase_timestamp").isNotNull()).count(),
            "q2": joined.filter(valid_review_expr()).count(),
            "q3": orders_count,
            "q4": joined.filter(F.col("feature_present")).count(),
            "q5": joined.filter(F.col("feature_present")).count(),
            "q6": joined.filter(
                F.col("feature_present") & F.col("most_expensive_item_category").isNotNull()
                & (F.length(F.trim(F.col("most_expensive_item_category"))) > 0)
            ).count(),
            "q7": valid_payment_rows.count(),
        }
        for query_id, (query_frame, sort_columns) in spark_queries.items():
            started = time.perf_counter()
            actual = spark_result_pdf(query_frame, sort_columns)
            execution_ms = round((time.perf_counter() - started) * 1000, 2)
            expected = pandas_oracle[query_id]
            parity = compare_results(actual, expected, sort_columns)
            if not parity.get("passed"):
                raise RuntimeError(f"{query_id.upper()} Spark/Pandas parity failed: {parity}")
            q_spark_results[query_id] = actual
            q_metrics[query_id] = {
                "output_collection": QUERY_NAMES[query_id],
                "source_rows_before": payment_count if query_id == "q7" else orders_count,
                "source_rows_after_eligibility": eligible_counts[query_id],
                "output_rows": len(actual),
                "execution_ms_spark_collect": execution_ms,
                "pandas_parity": parity,
            }

        joined_low_label_count = joined.filter(valid_review_expr() & (F.col("label_main") == 1)).count()
        q1_order_total = int(q_spark_results["q1"]["order_count"].sum())
        q2_review_total = int(q_spark_results["q2"]["review_count"].sum())
        q7_payment_rows_total = int(q_spark_results["q7"]["payment_record_count"].sum())
        q7_payment_value_total = int(q_spark_results["q7"]["payment_value_minor"].sum())
        join_audit = quality["join_audit"]
        expected_source_money = join_audit["source_join_money_totals_minor"]
        item_totals = item_rows.agg(
            F.count(F.lit(1)).alias("rows"),
            F.sum("item_price_minor").alias("item_price_minor"),
            F.sum("freight_minor").alias("freight_minor"),
        ).first().asDict()
        payment_totals = valid_payment_rows.withColumn(
            "payment_value_minor", F.round(F.col("payment_value") * 100).cast("long")
        ).agg(
            F.count(F.lit(1)).alias("rows"), F.sum("payment_value_minor").alias("payment_value_minor")
        ).first().asDict()
        delivered_count = orders.filter(F.col("order_status") == "delivered").count()
        valid_labels_count = current_labels.filter(valid_review_expr()).count()
        feature_state_mismatches = joined.filter(
            F.col("feature_present")
            & (F.trim(F.col("customer_state")) != F.trim(F.col("feature_customer_state")))
        ).count()
        checks = {
            "approved_registry_and_feature_pointer_current": True,
            "approved_label_snapshot_matches_active_lineage": True,
            "clean_orders_unique_and_count_matches_registry": orders_count == order_ids
            == int(registry["repair_output_collection_counts"]["clean_orders"]),
            "canonical_labels_unique_and_count_matches_publication": labels_count == label_ids
            == publication["label_document_count"],
            "feature_rows_unique_and_count_matches_pointer": feature_count == feature_ids == feature["row_count"],
            "feature_covers_delivered_population": feature_count == delivered_count,
            "order_level_joins_conserve_rows_and_unique_keys": joined_count == joined_ids == orders_count,
            "item_child_rows_match_full_snapshot_audit": item_count == join_audit["n_item_source_rows"]
            and item_order_count == join_audit["n_item_aggregated_order_rows"] and duplicate_item_keys == 0,
            "payment_child_rows_match_full_snapshot_audit": payment_count == join_audit["n_payment_source_rows"]
            and duplicate_payment_keys == 0,
            "item_and_freight_minor_units_conserved": int(item_totals["item_price_minor"])
            == expected_source_money["total_price_minor"]
            and int(item_totals["freight_minor"]) == expected_source_money["total_freight_minor"],
            "payment_minor_units_conserved": int(payment_totals["payment_value_minor"])
            == expected_source_money["payment_total_minor"],
            "feature_customer_state_matches_order_snapshot": feature_state_mismatches == 0,
            "q1_monthly_counts_conserve_all_orders": q1_order_total == orders_count,
            "q2_review_distribution_conserves_valid_canonical_labels": q2_review_total == valid_labels_count,
            "q7_payment_records_and_value_conserve_source": q7_payment_rows_total == int(payment_totals["rows"])
            and q7_payment_value_total == int(payment_totals["payment_value_minor"]),
            "q6_minimum_reviewed_orders_applied": all(
                int(row) >= 100 for row in q_spark_results["q6"].get("reviewed_orders", pd.Series(dtype=int))
            ),
            "all_seven_spark_results_match_independent_pandas": all(
                item["pandas_parity"]["passed"] for item in q_metrics.values()
            ),
        }
        if not all(checks.values()):
            raise RuntimeError(f"Chapter 3 Q1-Q7 acceptance checks failed: {[key for key, value in checks.items() if not value]}")

        # Confirm no source generation moved while the read-only queries were running.
        registry_after = database["source_manifest_registry"].find_one({"_id": "olist"})
        stable_keys = ("status", "scope", "stage_status", "approval_status", "run_id", "data_version",
                       "source_manifest_sha256", "repair_run_id", "writer_lock_owner")
        stable = all(registry_after.get(key) == registry.get(key) for key in stable_keys)
        feature_after = (registry_after or {}).get("feature_outputs", {}).get("clean", {})
        stable = stable and all(feature_after.get(key) == feature.get(key) for key in (
            "feature_run_id", "row_count", "repair_run_id", "source_manifest_sha256",
        ))
        if not stable:
            raise RuntimeError("Source registry or feature pointer changed during the query run.")
        checks["registry_and_feature_pointer_stable_for_entire_run"] = stable

        generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        lineage_out = {
            "source_run_id": lineage["source_run_id"],
            "source_data_version": lineage["source_data_version"],
            "source_manifest_sha256": lineage["source_manifest_sha256"],
            "source_scope": lineage["source_scope"],
            "source_stage_status": lineage["source_stage_status"],
            "source_approval_status": lineage["source_approval_status"],
            "repair_run_id": lineage["repair_run_id"],
            "feature_run_id": feature["feature_run_id"],
            "feature_code_sha256": feature["feature_code_sha256"],
            "label_snapshot_id": snapshot_id,
            "cohort_timezone": publication["timestamp_policy"].get("cohort_timezone"),
            "protocol_sha256": publication["protocol_sha256"],
        }
        source_counts = {
            "clean_orders": orders_count,
            "unique_order_ids": order_ids,
            "delivered_orders": delivered_count,
            "item_child_rows": item_count,
            "orders_with_items": item_order_count,
            "canonical_label_rows": labels_count,
            "valid_canonical_labels": valid_labels_count,
            "feature_rows": feature_count,
            "payment_child_rows": payment_count,
            "valid_payment_rows": int(payment_totals["rows"]),
            "orders_with_valid_payments": int(valid_payment_rows.select("order_id").distinct().count()),
            "joined_order_rows": joined_count,
            "joined_low_review_orders": joined_low_label_count,
        }
        money = {
            "item_price_minor": int(item_totals["item_price_minor"]),
            "freight_minor": int(item_totals["freight_minor"]),
            "payment_value_minor": int(payment_totals["payment_value_minor"]),
            "source_audit_expected_minor": expected_source_money,
        }
        query_definitions = {
            "q1": "All approved clean source orders by stored purchase month; item value and freight are summed in integer minor units. Empty item arrays remain in order counts and are flagged.",
            "q2": "Valid canonical first-review labels by purchase month, customer state and 1–5 score; shares use valid canonical labels in that month/state as denominator.",
            "q3": "Per-state late rate uses delivered orders with a binary late flag; low-review rate uses valid canonical H=60 labels. The two denominators are separately reported.",
            "q4": "Delivered feature rows by date-level delay (delivered date minus estimated date): early, on time, 1–7, 8–14, 15+ days late, or missing. Low-review denominator is valid canonical labels per bucket.",
            "q5": "Delivered feature rows by maximum cleaned ZIP-centroid distance band; reports average distance/freight and low-review rate among valid canonical labels.",
            "q6": "Most-expensive-item category among delivered feature rows; category is retained only with at least 100 distinct valid canonical reviewed orders.",
            "q7": "Payment child rows are aggregated at order+method before method rollup. Record/value shares use all valid payment records/value as denominator; distinct order counts by method can overlap.",
        }
        run_metadata = {
            "artifact_id": "v6-ch3-spark-queries-20261218-v1",
            "status": "PASS_QUERY_SCOPE",
            "generated_at_utc": generated_at,
            "read_only": True,
            "mongo_write_attempted": False,
            "query_scope": "Q1-Q7 full approved Olist clean snapshot; descriptive retrospective aggregates only",
            "source_lineage": lineage_out,
            "source_counts": source_counts,
            "money_conservation": money,
            "queries": q_metrics,
            "query_definitions": query_definitions,
            "checks": checks,
            "timestamp_policy": {
                "spark_sql_timezone": spark.conf.get("spark.sql.session.timeZone"),
                "monthly_bucket": "date_format of stored naive Olist timestamp in UTC Spark session; no source-local-time reinterpretation",
                "source_timezone_attestation": "BLOCKED_REFERENCE",
                "cohort_timezone": publication["timestamp_policy"].get("cohort_timezone"),
            },
            "study_limits": [
                "These grouped outcomes are retrospective descriptions, not predictors, causal estimates, or model validation.",
                "Delivery, review and cleaned geolocation fields are post-order outcomes/snapshot assumptions; do not feed them into A_core features.",
                "Feature distance uses cleaned ZIP centroids and is not a ground-truth route distance.",
                "Spark ran locally in a single Docker container with local[2]; this is not cluster-scale evidence.",
                "The source timestamp timezone attestation remains BLOCKED_REFERENCE (T41).",
            ],
            "runtime": {
                "spark_version": spark.version,
                "python_version": platform.python_version(),
                "spark_master": os.getenv("SPARK_MASTER", "local[*]"),
                "spark_driver_memory": os.getenv("SPARK_DRIVER_MEMORY", "4g"),
                "spark_shuffle_partitions": spark.conf.get("spark.sql.shuffle.partitions"),
                "mongo_read_partitioner": SINGLE_PARTITIONER,
                "host_cpu_count": os.cpu_count(),
                "hardware_scope": "single local Docker container; no distributed cluster",
            },
            "runner": str(Path(__file__).relative_to(ROOT)),
            "runner_sha256": sha256_file(Path(__file__)),
            "dependency_sha256": {
                "child_arrays.py": sha256_file(Path(__file__).with_name("child_arrays.py")),
                "spark_session.py": sha256_file(Path(__file__).with_name("spark_session.py")),
            },
            "evidence_input_sha256": {
                str(PUBLICATION_PATH.relative_to(ROOT)): sha256_file(PUBLICATION_PATH),
                str(E9_QUALITY_PATH.relative_to(ROOT)): sha256_file(E9_QUALITY_PATH),
            },
        }

        model_feature_export = None
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".ch3-q1-q7-", dir=output.parent) as temporary:
            stage = Path(temporary)
            if export_model_features:
                export_columns = [
                    "order_id", "customer_state", "customer_zip_code_prefix", "order_month",
                    "order_day_of_week", "item_count", "seller_count", "total_price", "total_freight",
                    "source_collection", "source_run_id", "data_version", "feature_run_id",
                    "source_manifest_sha256",
                ]
                export_path = Path("model_features") / "order_features_clean_orders.parquet"
                if model_feature_frame is None:
                    raise RuntimeError("Model feature export was requested but no source frame was read.")
                export_frame = model_feature_frame.orderBy("order_id")
                exported_rows = export_frame.count()
                if exported_rows != feature_count:
                    raise RuntimeError("Exported model feature count differs from the active feature pointer.")
                export_frame.write.mode("errorifexists").parquet(str(stage / export_path))
                model_feature_export = {
                    "path": (output / export_path).relative_to(ROOT).as_posix(),
                    "row_count": exported_rows,
                    "columns": export_columns,
                    "sha256": sha256_directory(stage / export_path),
                    "source_collection": "clean_orders",
                    "read_only_mongo_source": True,
                }
                run_metadata["model_feature_export"] = model_feature_export
            output_hashes: dict[str, str] = {}
            for query_id, result in q_spark_results.items():
                name = f"{query_id}_{QUERY_NAMES[query_id]}.csv"
                path = stage / name
                result.to_csv(path, index=False, encoding="utf-8")
                output_hashes[name] = sha256_file(path)
            run_metadata["output_sha256"] = output_hashes
            report_rows = "\n".join(
                f"| {query_id.upper()} | `{QUERY_NAMES[query_id]}` | PASS | {metric['source_rows_after_eligibility']:,} eligible rows | "
                f"{metric['output_rows']:,} groups | {metric['execution_ms_spark_collect']:.2f} |"
                for query_id, metric in q_metrics.items()
            )
            report = f"""# V6 Chapter 3 · PySpark queries Q1–Q7

**Status:** `PASS_QUERY_SCOPE` · 7/7 Spark outputs match independent pandas aggregates on the active approved snapshot.

## Results

| Query | Output | Parity | Eligible source rows | Output rows | Spark collect (ms) |
|---|---|---|---:|---:|---:|
{report_rows}

## Source and conservation

- Repair run: `{lineage['repair_run_id']}`; feature run: `{feature['feature_run_id']}`; label snapshot: `{snapshot_id}`.
- Order rows: {orders_count:,}; distinct IDs: {order_ids:,}; feature rows: {feature_count:,}; valid canonical labels in H=60 snapshot: {valid_labels_count:,}.
- Child arrays were reduced independently: {item_count:,} item rows and {payment_count:,} payment rows. LEFT JOINs retain one row per source order.
- Integer minor-unit totals match the existing full-snapshot audit: item price {money['item_price_minor']:,}, freight {money['freight_minor']:,}, payments {money['payment_value_minor']:,}.
- All reads use the analytics reader. No Mongo collections were written; aggregate results are local CSV evidence.
{f'- This run also exports the approved clean-order feature rows to `{model_feature_export["path"]}` for the downstream frozen model/R bridge; the file hash and active feature lineage are recorded in `acceptance.json`.' if model_feature_export else ''}

## Definitions and limits

{chr(10).join(f'- **{query_id.upper()} — {QUERY_NAMES[query_id]}:** {query_definitions[query_id]}' for query_id in q_metrics)}

- Monthly buckets use the stored Olist timestamps in the fixed UTC Spark session, without asserting the source timezone. T41 remains `BLOCKED_REFERENCE`.
- Q3–Q6 describe post-order outcomes. They are not feature-as-of inputs or causal claims. Q5 uses cleaned ZIP centroids, not verified route distance.
- Execution used local `local[2]` on one Docker host; runtimes do not establish multi-node scaling or production guarantees.

See `acceptance.json`, `manifest.json` and the seven aggregate CSV files for machine-readable results and hashes.
"""
            report_path = stage / "report.md"
            report_path.write_text(report, encoding="utf-8")
            run_metadata["artifact_sha256"] = {
                "report.md": sha256_file(report_path),
                **output_hashes,
            }
            acceptance_path = stage / "acceptance.json"
            acceptance_path.write_text(
                json.dumps(run_metadata, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n",
                encoding="utf-8",
            )
            manifest = {
                "artifact_id": run_metadata["artifact_id"],
                "status": run_metadata["status"],
                "generated_at_utc": generated_at,
                "runner": run_metadata["runner"],
                "runner_sha256": run_metadata["runner_sha256"],
                "source_lineage": lineage_out,
                "model_feature_export": model_feature_export,
                "artifact_sha256": {
                    **run_metadata["artifact_sha256"],
                    "acceptance.json": sha256_file(acceptance_path),
                },
            }
            (stage / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n",
                encoding="utf-8",
            )
            shutil.move(str(stage), str(output))
        return run_metadata
    finally:
        for cached in reversed(caches):
            try:
                cached.unpersist()
            except Exception:
                pass
        if spark is not None:
            spark.stop()
        mongo.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--export-model-features",
        action="store_true",
        help="write the verified active feature snapshot into this run for the frozen ML/R bridge",
    )
    args = parser.parse_args()
    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    result = run(output, export_model_features=args.export_model_features)
    print(json.dumps({
        "status": result["status"],
        "queries": len(result["queries"]),
        "checks_passed": sum(result["checks"].values()),
        "check_count": len(result["checks"]),
        "source_counts": result["source_counts"],
        "output": str(output.relative_to(ROOT)),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
