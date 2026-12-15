"""Build privacy-minimized Commerce operations and label-maturity aggregates."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from functools import reduce
from pathlib import Path
from uuid import uuid4

from pyspark.sql import DataFrame, SparkSession, functions as F
from pyspark.sql.types import BooleanType, DoubleType, IntegerType, LongType, StringType, StructField, StructType

MONGO_CONNECTOR = "org.mongodb.spark:mongo-spark-connector_2.12:10.4.0"
ORDER_EVENT_TYPES = (
    "OrderCreated",
    "OrderPlaced",
    "OrderConfirmed",
    "OrderPaymentFailed",
    "OrderShipped",
    "OrderDelivered",
    "OrderCancelled",
    "ReviewSubmitted",
)
PAYMENT_EVENT_TYPES = ("PaymentSucceeded", "PaymentFailed", "PaymentRefunded")
COMMERCE_SOURCE = "commerce_demo"
REFERENCE_FEATURES = {
    "purchase_month", "purchase_weekday", "item_count", "seller_count", "total_price", "total_freight",
}
DEFAULT_REFERENCE_BASELINE = "artifacts/v6/research/commerce-reference/g0-h60-train-sa-distribution-v1.json"

EVENT_SCHEMA = StructType([
    StructField("event_id", StringType(), True),
    StructField("order_id", StringType(), True),
    StructField("event_type", StringType(), True),
    StructField("occurred_at", StringType(), True),
    StructField("source_system", StringType(), True),
    StructField("input_kind", StringType(), True),
    StructField("placed_at", StringType(), True),
    StructField("review_score", IntegerType(), True),
    StructField("review_answer_ts", StringType(), True),
    StructField("currency", StringType(), True),
    StructField("items_total_minor", LongType(), True),
    StructField("shipping_minor", LongType(), True),
    StructField("item_count", IntegerType(), True),
    StructField("seller_count", IntegerType(), True),
    StructField("customer_state", StringType(), True),
    StructField("has_valid_zip_prefix", BooleanType(), True),
    StructField("estimated_delivery_at", StringType(), True),
])
RISK_SCHEMA = StructType([
    StructField("order_id", StringType(), True),
    StructField("status", StringType(), True),
    StructField("input_kind", StringType(), True),
    StructField("evidence", StringType(), True),
    StructField("calibrated_score", DoubleType(), True),
    StructField("assessed_at", StringType(), True),
])


def read_outbox(spark: SparkSession, uri: str, database: str, event_types: tuple[str, ...]) -> DataFrame:
    """Read only event metadata and allowlisted payload fields from an outbox."""
    pipeline = [
        {"$match": {"event_type": {"$in": list(event_types)}}},
        {"$project": {
            "_id": 0,
            "event_id": 1,
            "order_id": 1,
            "event_type": 1,
            "occurred_at": 1,
            "source_system": {"$ifNull": ["$payload.source_system", None]},
            "input_kind": {"$ifNull": ["$payload.input_kind", None]},
            "placed_at": {"$ifNull": ["$payload.placed_at", None]},
            "review_score": {"$ifNull": ["$payload.review_score", None]},
            "review_answer_ts": {"$ifNull": ["$payload.review_answer_ts", None]},
            "currency": {"$ifNull": ["$payload.currency", None]},
            "items_total_minor": {"$ifNull": ["$payload.items_total_minor", None]},
            "shipping_minor": {"$ifNull": ["$payload.shipping_minor", None]},
            "item_count": {"$ifNull": ["$payload.item_count", None]},
            "seller_count": {"$ifNull": ["$payload.seller_count", None]},
            "customer_state": {"$ifNull": ["$payload.customer_state", None]},
            "has_valid_zip_prefix": {
                "$regexMatch": {
                    "input": {"$ifNull": ["$payload.customer_zip_prefix", ""]},
                    "regex": "^[0-9]{5}$",
                }
            },
            "estimated_delivery_at": {"$ifNull": ["$payload.estimated_delivery_at", None]},
        }},
    ]
    return (
        spark.read.schema(EVENT_SCHEMA)
        .format("mongodb")
        .option("connection.uri", uri)
        .option("database", database)
        .option("collection", "outbox_events")
        .option(
            "partitioner",
            "com.mongodb.spark.sql.connector.read.partitioner.SinglePartitionPartitioner",
        )
        .option("aggregation.pipeline", json.dumps(pipeline, separators=(",", ":")))
        .load()
    )


def read_risk_assessments(spark: SparkSession, uri: str) -> DataFrame:
    """Read only score status and evidence fields needed for coverage monitoring."""
    pipeline = [
        {"$match": {"source_system": COMMERCE_SOURCE}},
        {"$project": {
            "_id": 0,
            "order_id": 1,
            "status": 1,
            "input_kind": 1,
            "evidence": {"$ifNull": ["$evidence", "NONE"]},
            "calibrated_score": 1,
            "assessed_at": 1,
        }},
    ]
    return (
        spark.read.schema(RISK_SCHEMA)
        .format("mongodb")
        .option("connection.uri", uri)
        .option("database", "commerce_orders")
        .option("collection", "risk_assessments")
        .option(
            "partitioner",
            "com.mongodb.spark.sql.connector.read.partitioner.SinglePartitionPartitioner",
        )
        .option("aggregation.pipeline", json.dumps(pipeline, separators=(",", ":")))
        .load()
    )


def order_snapshot(events: DataFrame, horizon_days: int) -> DataFrame:
    """Collapse events to one temporary row per placed Commerce order."""
    timed = events.withColumn("event_time", F.to_timestamp("occurred_at"))
    summary = timed.groupBy("order_id").agg(
        F.max(F.when(F.col("event_type") == "OrderPlaced", F.col("source_system"))).alias("source_system"),
        F.max(F.when(F.col("event_type") == "OrderPlaced", F.col("input_kind"))).alias("input_kind"),
        F.min(F.when(F.col("event_type") == "OrderCreated", F.col("event_time"))).alias("created_at"),
        F.min(F.when(F.col("event_type") == "OrderPlaced",
                      F.coalesce(F.to_timestamp("placed_at"), F.col("event_time")))).alias("placed_at"),
        F.max(F.when(F.col("event_type") == "OrderConfirmed", 1).otherwise(0)).alias("confirmed"),
        F.max(F.when(F.col("event_type") == "OrderPaymentFailed", 1).otherwise(0)).alias("order_payment_failed"),
        F.max(F.when(F.col("event_type") == "PaymentSucceeded", 1).otherwise(0)).alias("payment_succeeded"),
        F.max(F.when(F.col("event_type") == "PaymentFailed", 1).otherwise(0)).alias("payment_failed"),
        F.max(F.when(F.col("event_type") == "PaymentRefunded", 1).otherwise(0)).alias("payment_refunded"),
        F.max(F.when(F.col("event_type") == "OrderShipped", 1).otherwise(0)).alias("shipped"),
        F.min(F.when(F.col("event_type") == "OrderDelivered", F.col("event_time"))).alias("delivered_at"),
        F.max(F.when(F.col("event_type") == "OrderCancelled", 1).otherwise(0)).alias("cancelled"),
        F.max(F.when(F.col("event_type") == "ReviewSubmitted", F.col("review_score"))).alias("review_score"),
        F.min(F.when(F.col("event_type") == "ReviewSubmitted",
                      F.to_timestamp("review_answer_ts"))).alias("review_answer_ts"),
        F.max(F.when(F.col("event_type") == "OrderPlaced", F.col("currency"))).alias("currency"),
        F.max(F.when(F.col("event_type") == "OrderPlaced", F.col("items_total_minor"))).alias("items_total_minor"),
        F.max(F.when(F.col("event_type") == "OrderPlaced", F.col("shipping_minor"))).alias("shipping_minor"),
        F.max(F.when(F.col("event_type") == "OrderPlaced", F.col("item_count"))).alias("item_count"),
        F.max(F.when(F.col("event_type") == "OrderPlaced", F.col("seller_count"))).alias("seller_count"),
        F.max(F.when(F.col("event_type") == "OrderPlaced", F.col("customer_state"))).alias("customer_state"),
        F.max(F.when(F.col("event_type") == "OrderPlaced", F.col("has_valid_zip_prefix").cast("int"))).alias("has_valid_zip_prefix"),
        F.max(F.when(F.col("event_type") == "OrderPlaced",
                      F.to_timestamp("estimated_delivery_at"))).alias("estimated_delivery_at"),
    )
    snapshot = summary.filter(
        (F.col("source_system") == COMMERCE_SOURCE) & F.col("placed_at").isNotNull()
    ).withColumn("placed_month", F.date_format("placed_at", "yyyy-MM"))
    snapshot = snapshot.withColumn("has_valid_zip_prefix", F.col("has_valid_zip_prefix") == 1)
    valid_review_delay = (
        F.col("delivered_at").isNotNull() & F.col("review_answer_ts").isNotNull()
        & (F.col("delivered_at") >= F.col("placed_at"))
        & (F.col("review_answer_ts") >= F.col("delivered_at"))
    )
    return snapshot.withColumn(
        "review_delay_days",
        F.when(valid_review_delay,
               (F.col("review_answer_ts").cast("long") - F.col("delivered_at").cast("long")) / 86400.0),
    ).withColumn(
        "review_within_horizon",
        F.when(
            valid_review_delay
            & (F.col("review_answer_ts") <= F.col("placed_at") + F.expr(f"INTERVAL {horizon_days} DAYS")),
            1,
        ).otherwise(0),
    )


def write_csv(dataframe: DataFrame, path: Path) -> None:
    dataframe.coalesce(1).write.mode("overwrite").option("header", True).csv(str(path))


def load_reference_baseline() -> tuple[dict, Path]:
    path = Path(os.environ.get("COMMERCE_REFERENCE_BASELINE_PATH", DEFAULT_REFERENCE_BASELINE))
    baseline = json.loads(path.read_text(encoding="utf-8"))
    ranges = baseline.get("numeric_min_max")
    distributions = baseline.get("numeric_distributions")
    if (
        baseline.get("reference_id") != "G0_H60_TRAIN_S_A_DISTRIBUTION_V1"
        or baseline.get("status") != "DRAFT_REFERENCE"
        or not isinstance(ranges, dict)
        or set(ranges) != REFERENCE_FEATURES
        or not isinstance(distributions, dict)
        or set(distributions) != REFERENCE_FEATURES
    ):
        raise ValueError("Commerce range reference is missing, invalid, or has an unexpected feature contract")
    for feature, bounds in ranges.items():
        if not isinstance(bounds, dict) or set(bounds) != {"min", "max"}:
            raise ValueError(f"Invalid min/max reference bounds for {feature}")
        if not all(isinstance(bounds[key], (int, float)) for key in ("min", "max")):
            raise ValueError(f"Non-numeric min/max reference bounds for {feature}")
        if bounds["min"] > bounds["max"]:
            raise ValueError(f"Invalid min/max reference order for {feature}")
        distribution = distributions[feature]
        if not isinstance(distribution, dict):
            raise ValueError(f"Invalid reference distribution for {feature}")
        bins = distribution.get("bins")
        if (
            distribution.get("n") != baseline.get("n_reference")
            or not isinstance(bins, list)
            or not bins
            or sum(int(item.get("count", 0)) for item in bins) != baseline["n_reference"]
        ):
            raise ValueError(f"Invalid reference distribution counts for {feature}")
    return baseline, path


def run(output_dir: Path, horizon_days: int) -> Path:
    orders_uri = os.environ.get("COMMERCE_ORDERS_MONGO_URI", "").strip()
    payments_uri = os.environ.get("COMMERCE_PAYMENTS_MONGO_URI", "").strip()
    if not orders_uri or not payments_uri:
        raise RuntimeError("COMMERCE_ORDERS_MONGO_URI and COMMERCE_PAYMENTS_MONGO_URI are required")
    if horizon_days < 1:
        raise ValueError("horizon_days must be positive")
    reference_baseline, reference_path = load_reference_baseline()

    spark = (
        SparkSession.builder.master("local[*]")
        .appName("commerce-operations-batch")
        .config("spark.jars.packages", MONGO_CONNECTOR)
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "8")
        .getOrCreate()
    )
    spark.conf.set("spark.sql.session.timeZone", "UTC")

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    run_dir = output_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    try:
        order_events = read_outbox(spark, orders_uri, "commerce_orders", ORDER_EVENT_TYPES)
        payment_events = read_outbox(spark, payments_uri, "commerce_payments", PAYMENT_EVENT_TYPES)
        events = order_events.unionByName(payment_events).dropDuplicates(["event_id"]).cache()
        input_event_count = events.count()

        placed_order_ids = events.filter(
            (F.col("event_type") == "OrderPlaced") & (F.col("source_system") == COMMERCE_SOURCE)
        ).select("order_id").distinct()
        commerce_events = events.join(placed_order_ids, "order_id", "inner").withColumn(
            "event_time", F.to_timestamp("occurred_at")
        )
        order_count = placed_order_ids.count()

        risk_assessments = (
            read_risk_assessments(spark, orders_uri)
            .join(placed_order_ids, "order_id", "inner")
            .dropDuplicates(["order_id"])
        )
        risk_assessment_counts = (
            risk_assessments.groupBy("input_kind", "status", "evidence")
            .agg(
                F.countDistinct("order_id").alias("assessed_orders"),
                F.countDistinct(F.when(
                    (F.col("status") == "EXPERIMENTAL") & F.col("calibrated_score").isNotNull(),
                    F.col("order_id"),
                )).alias("scored_orders"),
            )
            .orderBy("input_kind", "status", "evidence")
        )
        write_csv(risk_assessment_counts, run_dir / "risk_assessments_by_status")
        risk_totals = risk_assessments.agg(
            F.countDistinct("order_id").alias("assessed_orders"),
            F.countDistinct(F.when(
                (F.col("status") == "EXPERIMENTAL") & F.col("calibrated_score").isNotNull(),
                F.col("order_id"),
            )).alias("scored_orders"),
            F.countDistinct(F.when(F.col("status") == "UNAVAILABLE", F.col("order_id"))).alias("unavailable_orders"),
        ).first().asDict()
        assessed_count = int(risk_totals.get("assessed_orders") or 0)
        scored_count = int(risk_totals.get("scored_orders") or 0)
        unavailable_count = int(risk_totals.get("unavailable_orders") or 0)
        evidence_rows = (
            risk_assessments.groupBy("evidence")
            .agg(F.countDistinct("order_id").alias("assessed_orders"))
            .collect()
        )
        risk_coverage_report = {
            "commerce_placed_orders": order_count,
            "assessed_orders": assessed_count,
            "unassessed_orders": max(0, order_count - assessed_count),
            "experimental_scored_orders": scored_count,
            "unavailable_orders": unavailable_count,
            "score_coverage": scored_count / order_count if order_count else None,
            "evidence_counts": {
                row["evidence"] or "NONE": row["assessed_orders"] for row in evidence_rows
            },
            "online_quality_status": "NOT_EVALUABLE_YET",
        }
        (run_dir / "risk_coverage.json").write_text(
            json.dumps(risk_coverage_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        event_counts = (
            commerce_events
            .withColumn("event_date", F.to_date("event_time"))
            .groupBy("event_date", "event_type")
            .agg(F.countDistinct("event_id").alias("events"))
            .orderBy("event_date", "event_type")
        )
        write_csv(event_counts, run_dir / "event_counts_by_day")

        orders = order_snapshot(commerce_events, horizon_days)
        brazil_states = "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split()
        feature_orders = (
            orders
            .withColumn("local_placed_at", F.from_utc_timestamp("placed_at", "America/Sao_Paulo"))
            .withColumn("purchase_month", F.month("local_placed_at"))
            .withColumn("purchase_weekday", F.pmod(F.dayofweek("local_placed_at") + F.lit(5), F.lit(7)))
            .withColumn("total_price", F.col("items_total_minor").cast("double") / F.lit(100.0))
            .withColumn("total_freight", F.col("shipping_minor").cast("double") / F.lit(100.0))
        )
        feature_complete = (
            F.col("currency").isNotNull() & (F.col("currency") == "BRL")
            & F.col("items_total_minor").isNotNull() & (F.col("items_total_minor") >= 0)
            & F.col("shipping_minor").isNotNull() & (F.col("shipping_minor") >= 0)
            & F.col("item_count").isNotNull() & (F.col("item_count") >= 1)
            & F.col("seller_count").isNotNull() & (F.col("seller_count") >= 1)
            & F.col("customer_state").isin(*brazil_states)
            & F.col("has_valid_zip_prefix")
            & F.col("estimated_delivery_at").isNotNull()
            & (F.col("estimated_delivery_at") > F.col("placed_at"))
        )
        outside_reference_conditions = [
            (F.col(feature) < F.lit(bounds["min"])) | (F.col(feature) > F.lit(bounds["max"]))
            for feature, bounds in reference_baseline["numeric_min_max"].items()
        ]
        outside_any_reference_range = reduce(lambda left, right: left | right, outside_reference_conditions)
        feature_coverage_by_month = (
            feature_orders.withColumn("feature_snapshot_complete", feature_complete)
            .groupBy("placed_month", "input_kind")
            .agg(
                F.countDistinct("order_id").alias("placed_orders"),
                F.countDistinct(F.when(F.col("feature_snapshot_complete"), F.col("order_id"))).alias("complete_core_snapshots"),
                F.countDistinct(F.when(~F.col("has_valid_zip_prefix"), F.col("order_id"))).alias("missing_or_invalid_zip_prefix"),
                F.countDistinct(F.when(
                    F.col("customer_state").isNull() | ~F.col("customer_state").isin(*brazil_states),
                    F.col("order_id"),
                )).alias("unsupported_customer_state"),
                F.countDistinct(F.when(F.col("currency").isNull() | (F.col("currency") != "BRL"), F.col("order_id"))).alias("unsupported_currency"),
                F.countDistinct(F.when(
                    F.col("estimated_delivery_at").isNull() | (F.col("estimated_delivery_at") <= F.col("placed_at")),
                    F.col("order_id"),
                )).alias("invalid_delivery_estimate"),
                *[
                    F.countDistinct(F.when(
                        (F.col(feature) < F.lit(bounds["min"])) | (F.col(feature) > F.lit(bounds["max"])),
                        F.col("order_id"),
                    )).alias(f"outside_reference_{feature}")
                    for feature, bounds in reference_baseline["numeric_min_max"].items()
                ],
                F.countDistinct(F.when(
                    outside_any_reference_range,
                    F.col("order_id"),
                )).alias("outside_reference_range_orders"),
            )
            .withColumn("reference_baseline", F.lit(reference_baseline["reference_id"]))
            .withColumn("drift_status", F.lit("REFERENCE_READY_PSI_GATED_BY_PROTOCOL"))
            .orderBy("placed_month", "input_kind")
        )
        write_csv(feature_coverage_by_month, run_dir / "feature_coverage_by_month")

        funnel = (
            orders.groupBy("placed_month", "input_kind")
            .agg(
                F.count("*").alias("placed_orders"),
                F.sum("confirmed").alias("confirmed_orders"),
                F.sum("payment_succeeded").alias("payments_succeeded"),
                F.sum("payment_failed").alias("payments_failed"),
                F.sum("payment_refunded").alias("payments_refunded"),
                F.sum("shipped").alias("shipped_orders"),
                F.sum(F.when(F.col("delivered_at").isNotNull(), 1).otherwise(0)).alias("delivered_orders"),
                F.sum("cancelled").alias("cancelled_orders"),
                F.sum(F.when(F.col("review_score").isNotNull(), 1).otherwise(0)).alias("reviewed_orders"),
            )
            .orderBy("placed_month", "input_kind")
        )
        write_csv(funnel, run_dir / "monthly_order_funnel")

        score_months = orders.groupBy("placed_month", "input_kind").agg(
            F.countDistinct("order_id").alias("placed_orders")
        )
        risk_by_month = (
            risk_assessments.join(
                orders.select("order_id", "placed_month", "input_kind", "placed_at"),
                ["order_id", "input_kind"],
                "inner",
            )
            .withColumn("assessed_at_ts", F.to_timestamp("assessed_at"))
            .withColumn(
                "order_to_assessment_seconds",
                F.when(
                    F.col("assessed_at_ts").isNotNull()
                    & (F.col("assessed_at_ts") >= F.col("placed_at")),
                    F.col("assessed_at_ts").cast("double") - F.col("placed_at").cast("double"),
                ),
            )
            .groupBy("placed_month", "input_kind")
            .agg(
                F.countDistinct("order_id").alias("assessed_orders"),
                F.countDistinct(F.when(
                    (F.col("status") == "EXPERIMENTAL") & F.col("calibrated_score").isNotNull(),
                    F.col("order_id"),
                )).alias("scored_orders"),
                F.countDistinct(F.when(F.col("status") == "UNAVAILABLE", F.col("order_id"))).alias("unavailable_orders"),
                F.countDistinct(F.when(F.col("order_to_assessment_seconds").isNotNull(), F.col("order_id"))).alias("latency_observed_orders"),
                F.avg("order_to_assessment_seconds").alias("mean_order_to_assessment_seconds"),
                F.percentile_approx("order_to_assessment_seconds", 0.5, 10000).alias("median_order_to_assessment_seconds"),
                F.percentile_approx("order_to_assessment_seconds", 0.9, 10000).alias("p90_order_to_assessment_seconds"),
            )
        )
        score_operations_by_month = (
            score_months.join(risk_by_month, ["placed_month", "input_kind"], "left")
            .fillna({"assessed_orders": 0, "scored_orders": 0, "unavailable_orders": 0, "latency_observed_orders": 0})
            .orderBy("placed_month", "input_kind")
        )
        write_csv(score_operations_by_month, run_dir / "score_operations_by_month")

        review_months = orders.select("placed_month", "input_kind").distinct()
        review_delays = (
            orders.filter(F.col("review_delay_days").isNotNull())
            .groupBy("placed_month", "input_kind")
            .agg(
                F.countDistinct("order_id").alias("valid_review_delay_orders"),
                F.sum("review_within_horizon").alias("reviews_within_horizon"),
                F.avg("review_delay_days").alias("mean_review_delay_days"),
                F.percentile_approx("review_delay_days", 0.5, 10000).alias("median_review_delay_days"),
                F.percentile_approx("review_delay_days", 0.9, 10000).alias("p90_review_delay_days"),
            )
        )
        review_delay_by_month = (
            review_months.join(review_delays, ["placed_month", "input_kind"], "left")
            .fillna({"valid_review_delay_orders": 0, "reviews_within_horizon": 0})
            .orderBy("placed_month", "input_kind")
        )
        write_csv(review_delay_by_month, run_dir / "review_delay_by_month")

        now_utc = datetime.now(timezone.utc)
        cutoff = now_utc - timedelta(days=horizon_days)
        delivered = F.col("delivered_at")
        answered = F.col("review_answer_ts")
        placed = F.col("placed_at")
        mature = placed <= F.lit(cutoff.replace(tzinfo=None))
        eligible_review = (
            mature & delivered.isNotNull() & answered.isNotNull()
            & (delivered >= placed)
            & (answered >= delivered)
            & (answered <= placed + F.expr(f"INTERVAL {horizon_days} DAYS"))
        )
        maturity = orders.agg(
            F.count("*").alias("commerce_placed_orders"),
            F.sum(F.when(mature, 1).otherwise(0)).alias("matured_orders"),
            F.sum(F.when(eligible_review, 1).otherwise(0)).alias("eligible_review_labels"),
        ).first().asDict()
        matured = int(maturity.get("matured_orders") or 0)
        eligible = int(maturity.get("eligible_review_labels") or 0)
        maturity_report = {
            "as_of": now_utc.isoformat(),
            "horizon_days": horizon_days,
            "commerce_placed_orders": int(maturity.get("commerce_placed_orders") or 0),
            "matured_orders": matured,
            "eligible_review_labels": eligible,
            "matured_without_eligible_review": matured - eligible,
            "not_yet_matured_orders": int(maturity.get("commerce_placed_orders") or 0) - matured,
            "online_quality_status": "NOT_EVALUABLE_YET",
            "note": "Operational maturity counts only; no online AP, Brier, or model-quality claim is produced.",
        }
        (run_dir / "label_maturity.json").write_text(
            json.dumps(maturity_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        manifest = {
            "run_id": run_id,
            "generated_at": now_utc.isoformat(),
            "source_collections": [
                "commerce_orders.outbox_events",
                "commerce_orders.risk_assessments",
                "commerce_payments.outbox_events",
            ],
            "read_access": "find on commerce_orders.outbox_events, commerce_orders.risk_assessments, commerce_payments.outbox_events",
            "source_partitioner": "SinglePartitionPartitioner; scale-out not measured",
            "projected_fields": {
                "events": list(EVENT_SCHEMA.fieldNames()),
                "risk_assessments": list(RISK_SCHEMA.fieldNames()),
            },
            "input_event_count_after_deduplication": input_event_count,
            "commerce_placed_order_count": order_count,
            "horizon_days": horizon_days,
            "reference_baseline": {
                "reference_id": reference_baseline["reference_id"],
                "status": reference_baseline["status"],
                "n_reference": reference_baseline["n_reference"],
                "feature_contract_status": reference_baseline["feature_contract_status"],
                "file": reference_path.name,
                "sha256": hashlib.sha256(reference_path.read_bytes()).hexdigest(),
            },
            "outputs": [
                "event_counts_by_day", "monthly_order_funnel", "risk_assessments_by_status",
                "risk_coverage.json", "score_operations_by_month", "review_delay_by_month", "label_maturity.json",
                "feature_coverage_by_month",
            ],
            "privacy": "No customer identifiers, address, ZIP, payment credentials, event payloads, or order IDs are written to outputs.",
            "online_quality_status": "NOT_EVALUABLE_YET",
        }
        (run_dir / "run_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"Commerce batch completed: {run_dir}")
        return run_dir
    finally:
        spark.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("/output"))
    parser.add_argument(
        "--horizon-days",
        type=int,
        default=int(os.environ.get("COMMERCE_ANALYTICS_HORIZON_DAYS", "60")),
    )
    args = parser.parse_args()
    run(args.output_dir, args.horizon_days)


if __name__ == "__main__":
    main()
