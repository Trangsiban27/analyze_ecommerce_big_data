"""Build privacy-minimized Commerce operations and label-maturity aggregates."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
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
COMMERCE_INPUT_KINDS = ("COMMERCE_DEMO", "SIMULATED_INPUT")
REFERENCE_FEATURES = {
    "purchase_month", "purchase_weekday", "item_count", "seller_count", "total_price", "total_freight",
}
DEFAULT_REFERENCE_BASELINE = "artifacts/v6/research/commerce-reference/g0-h60-train-sa-distribution-v3.json"
DRIFT_PROTOCOL_VERSION = "E19_COMMERCE_DRIFT_V3"
DRIFT_PROTOCOL_STATUS = "PRE_REGISTERED_DESCRIPTIVE_ONLY"
COHORT_MONTH_TIMEZONE = "America/Sao_Paulo"
DRIFT_MINIMUM_COHORT_N = 500
DRIFT_PSI_ALPHA = 0.5
REFERENCE_CALENDAR_TIMEZONE = "America/Sao_Paulo"
REFERENCE_CALENDAR_POLICY = "PRESERVE_SOURCE_CALENDAR"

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
ORDER_PLACED_SNAPSHOT_FIELDS = (
    "source_system", "occurred_at", "placed_at", "currency", "items_total_minor", "shipping_minor",
    "item_count", "seller_count", "customer_state", "has_valid_zip_prefix",
    "estimated_delivery_at",
)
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
    is_order_placed = F.col("event_type") == "OrderPlaced"
    summary = timed.groupBy("order_id").agg(
        F.max(F.when(F.col("event_type") == "OrderPlaced", F.col("source_system"))).alias("source_system"),
        F.countDistinct(F.when(is_order_placed, F.col("input_kind"))).alias("_placed_input_kind_count"),
        F.sum(F.when(is_order_placed & F.col("input_kind").isNull(), 1).otherwise(0)).alias("_placed_input_kind_missing_count"),
        F.max(F.when(is_order_placed, F.col("input_kind"))).alias("_placed_input_kind_candidate"),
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
    summary = summary.withColumn(
        "input_kind",
        F.when(
            (F.col("_placed_input_kind_count") == 1)
            & (F.col("_placed_input_kind_missing_count") == 0)
            & F.col("_placed_input_kind_candidate").isin(*COMMERCE_INPUT_KINDS),
            F.col("_placed_input_kind_candidate"),
        ).otherwise(F.lit("UNKNOWN")),
    ).drop(
        "_placed_input_kind_count", "_placed_input_kind_missing_count", "_placed_input_kind_candidate"
    )
    snapshot = summary.filter(
        (F.col("source_system") == COMMERCE_SOURCE) & F.col("placed_at").isNotNull()
    ).withColumn(
        "local_placed_at", F.from_utc_timestamp("placed_at", COHORT_MONTH_TIMEZONE)
    ).withColumn("placed_month", F.date_format("local_placed_at", "yyyy-MM"))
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


def label_maturity_by_input_kind(
    orders: DataFrame,
    risk_assessments: DataFrame,
    horizon_days: int,
    as_of: datetime,
) -> list[dict]:
    """Summarize H maturity by source; only non-fixture COMMERCE_DEMO labels are eligible."""
    cutoff = as_of - timedelta(days=horizon_days)
    placed = F.col("placed_at")
    delivered = F.col("delivered_at")
    answered = F.col("review_answer_ts")
    mature = placed <= F.lit(cutoff.replace(tzinfo=None))
    within_horizon = F.expr(f"INTERVAL {horizon_days} DAYS")
    valid_review = (
        F.col("review_score").isNotNull()
        & F.col("review_score").between(1, 5)
        & delivered.isNotNull()
        & answered.isNotNull()
        & (delivered >= placed)
        & (delivered <= placed + within_horizon)
        & (answered >= delivered)
        & (answered <= placed + within_horizon)
    )
    technical_fixture_orders = (
        risk_assessments.filter(F.col("evidence") == "TECHNICAL_FIXTURE")
        .select("order_id").distinct().withColumn("_technical_fixture", F.lit(True))
    )
    maturity_orders = (
        orders.join(technical_fixture_orders, "order_id", "left")
        .withColumn("_technical_fixture", F.coalesce(F.col("_technical_fixture"), F.lit(False)))
    )
    eligible_review = (
        mature
        & valid_review
        & (F.col("input_kind") == "COMMERCE_DEMO")
        & ~F.col("_technical_fixture")
    )
    rows = (
        maturity_orders.groupBy("input_kind")
        .agg(
            F.countDistinct("order_id").alias("commerce_placed_orders"),
            F.countDistinct(F.when(mature, F.col("order_id"))).alias("matured_orders"),
            F.countDistinct(F.when(eligible_review, F.col("order_id"))).alias("eligible_review_labels"),
            F.countDistinct(F.when(
                mature & valid_review & F.col("_technical_fixture"), F.col("order_id")
            )).alias("excluded_technical_fixture_labels"),
        )
        .collect()
    )
    result = []
    for row in rows:
        placed_count = int(row["commerce_placed_orders"] or 0)
        matured_count = int(row["matured_orders"] or 0)
        eligible_count = int(row["eligible_review_labels"] or 0)
        result.append({
            "input_kind": str(row["input_kind"] or "UNKNOWN"),
            "commerce_placed_orders": placed_count,
            "matured_orders": matured_count,
            "eligible_review_labels": eligible_count,
            "matured_without_eligible_review": matured_count - eligible_count,
            "not_yet_matured_orders": placed_count - matured_count,
            "excluded_technical_fixture_labels": int(row["excluded_technical_fixture_labels"] or 0),
        })
    return sorted(result, key=lambda row: row["input_kind"])


def write_csv(dataframe: DataFrame, path: Path) -> None:
    dataframe.coalesce(1).write.mode("overwrite").option("header", True).csv(str(path))


SOURCE_LINEAGE_FIELDS = (
    "source_run_id", "source_data_version", "source_manifest_sha256",
    "source_scope", "source_stage_status", "source_approval_status",
)


def validate_reference_source_lineage(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or not set(SOURCE_LINEAGE_FIELDS).issubset(value):
        raise ValueError("Commerce reference baseline has no complete Olist source lineage")
    lineage = {field: value[field] for field in SOURCE_LINEAGE_FIELDS}
    if any(not isinstance(item, str) or not item.strip() for item in lineage.values()):
        raise ValueError("Commerce reference baseline source lineage contains invalid fields")
    digest = lineage["source_manifest_sha256"]
    if (
        lineage["source_scope"] != "RAW_DATASET"
        or lineage["source_stage_status"] not in {"RAW_READY", "REPAIRED"}
        or lineage["source_approval_status"] != "APPROVED"
        or re.fullmatch(r"[0-9a-fA-F]{64}", digest) is None
    ):
        raise ValueError("Commerce reference baseline is not bound to an approved raw Olist source")
    return lineage


def validate_reference_source_calendar(value: object) -> dict[str, str]:
    """Fail closed unless the reference month feature is verified for the E19 calendar."""
    if not isinstance(value, dict):
        raise ValueError("Commerce reference baseline has no verified source calendar compatibility")
    if (
        value.get("status") != "VERIFIED"
        or value.get("source_timezone") != REFERENCE_CALENDAR_TIMEZONE
        or value.get("purchase_month_timezone") != REFERENCE_CALENDAR_TIMEZONE
        or value.get("timestamp_policy") != REFERENCE_CALENDAR_POLICY
        or not isinstance(value.get("evidence_ref"), str)
        or not value["evidence_ref"].strip()
        or not isinstance(value.get("evidence_artifact"), str)
        or not value["evidence_artifact"].strip()
        or Path(value["evidence_artifact"]).name != value["evidence_artifact"]
        or "/" in value["evidence_artifact"]
        or "\\" in value["evidence_artifact"]
        or not isinstance(value.get("evidence_sha256"), str)
        or re.fullmatch(r"[0-9a-fA-F]{64}", value["evidence_sha256"]) is None
    ):
        raise ValueError("Commerce reference baseline source calendar is not verified for America/Sao_Paulo")
    return {
        "status": "VERIFIED",
        "source_timezone": REFERENCE_CALENDAR_TIMEZONE,
        "purchase_month_timezone": REFERENCE_CALENDAR_TIMEZONE,
        "timestamp_policy": REFERENCE_CALENDAR_POLICY,
        "evidence_ref": value["evidence_ref"].strip(),
        "evidence_artifact": value["evidence_artifact"],
        "evidence_sha256": value["evidence_sha256"].lower(),
    }


def load_reference_baseline() -> tuple[dict, Path, str]:
    path = Path(os.environ.get("COMMERCE_REFERENCE_BASELINE_PATH", DEFAULT_REFERENCE_BASELINE))
    baseline_bytes = path.read_bytes()
    baseline = json.loads(baseline_bytes.decode("utf-8"))
    source_lineage = validate_reference_source_lineage(baseline.get("source_lineage"))
    source_calendar_compatibility = validate_reference_source_calendar(
        baseline.get("source_calendar_compatibility"),
    )
    ranges = baseline.get("numeric_min_max")
    distributions = baseline.get("numeric_distributions")
    if (
        baseline.get("reference_id") != "G0_H60_TRAIN_S_A_DISTRIBUTION_V3"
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
    baseline["source_lineage"] = source_lineage
    baseline["source_calendar_compatibility"] = source_calendar_compatibility
    return baseline, path, hashlib.sha256(baseline_bytes).hexdigest()


def numeric_bin_index(feature: str, cut_points: list[float]):
    value = F.col(feature)
    expression = F.lit(len(cut_points))
    for index in range(len(cut_points) - 1, -1, -1):
        expression = F.when(value <= F.lit(float(cut_points[index])), F.lit(index)).otherwise(expression)
    return expression


def load_drift_approval(reference_id: str, reference_sha256: str) -> dict:
    approved = {
        item.strip()
        for item in os.environ.get("COMMERCE_DRIFT_APPROVED_INPUT_KINDS", "").split(",")
        if item.strip()
    }
    if "SIMULATED_INPUT" in approved:
        raise ValueError("SIMULATED_INPUT cannot be approved for Commerce drift reporting")
    unsupported = approved - {"COMMERCE_DEMO"}
    if unsupported:
        raise ValueError(f"Unsupported Commerce drift input kinds: {sorted(unsupported)}")
    approval_reference = os.environ.get("COMMERCE_DRIFT_APPROVAL_REFERENCE", "").strip()
    if not approved:
        if approval_reference:
            raise ValueError("A drift approval record cannot be set without an approved input kind")
        return {
            "input_kinds": [], "record_id": None, "reviewed_at": None,
            "sha256": None, "reference_sha256": None,
            "protocol_version": DRIFT_PROTOCOL_VERSION,
            "cohort_month_timezone": COHORT_MONTH_TIMEZONE,
        }
    if not approval_reference:
        raise ValueError("COMMERCE_DRIFT_APPROVAL_REFERENCE must point to a reviewed approval JSON record")

    approval_path = Path(approval_reference)
    try:
        approval_bytes = approval_path.read_bytes()
        approval = json.loads(approval_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("The configured Commerce drift approval record is missing or invalid JSON") from exc
    approval_kinds = approval.get("input_kinds") if isinstance(approval, dict) else None
    if (
        not isinstance(approval, dict)
        or approval.get("status") != "APPROVED"
        or not isinstance(approval.get("approval_id"), str)
        or not approval["approval_id"].strip()
        or not isinstance(approval.get("reviewer"), str)
        or not approval["reviewer"].strip()
        or not isinstance(approval.get("source_provenance"), str)
        or not approval["source_provenance"].strip()
        or approval.get("protocol_version") != DRIFT_PROTOCOL_VERSION
        or approval.get("cohort_month_timezone") != COHORT_MONTH_TIMEZONE
        or approval.get("reference_id") != reference_id
        or approval.get("reference_sha256") != reference_sha256
        or not isinstance(approval.get("reviewed_at"), str)
        or not isinstance(approval_kinds, list)
        or any(not isinstance(item, str) for item in approval_kinds)
        or len(approval_kinds) != len(set(approval_kinds))
        or set(approval_kinds) != approved
    ):
        raise ValueError("Commerce drift approval JSON must identify reviewer, provenance, reference, date, and exact input kinds")
    try:
        reviewed_at = datetime.fromisoformat(approval["reviewed_at"].replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Commerce drift approval reviewed_at must be an ISO-8601 timestamp") from exc
    if reviewed_at.utcoffset() is None:
        raise ValueError("Commerce drift approval reviewed_at must include a timezone")
    return {
        "input_kinds": sorted(approved),
        "record_id": approval["approval_id"],
        "reviewed_at": approval["reviewed_at"],
        "sha256": hashlib.sha256(approval_bytes).hexdigest(),
        "reference_sha256": reference_sha256,
        "protocol_version": DRIFT_PROTOCOL_VERSION,
        "cohort_month_timezone": COHORT_MONTH_TIMEZONE,
    }


def feature_drift_records(
    spark: SparkSession,
    feature_orders: DataFrame,
    feature_complete,
    baseline: dict,
    risk_assessments: DataFrame,
    approved_input_kinds: set[str],
) -> list[dict]:
    categorical = baseline["categorical_distributions"]["customer_state"]
    state_grouping = categorical["psi_grouping"]
    state_to_group = state_grouping["category_to_group"]
    state_groups = [item["value"] for item in state_grouping["groups"]] + ["UNSEEN"]
    map_args = []
    for value, group in sorted(state_to_group.items()):
        map_args.extend((F.lit(value), F.lit(group)))
    state_map = F.create_map(*map_args)

    numeric_specs = baseline["numeric_distributions"]
    technical_fixture_orders = (
        risk_assessments
        .filter(F.col("evidence") == "TECHNICAL_FIXTURE")
        .select("order_id")
        .distinct()
        .withColumn("_is_technical_fixture", F.lit(True))
    )
    enriched = (
        feature_orders
        .join(technical_fixture_orders, "order_id", "left")
        .withColumn("_is_technical_fixture", F.coalesce(F.col("_is_technical_fixture"), F.lit(False)))
        .withColumn("_feature_complete", feature_complete)
        .withColumn("_drift_complete", F.col("_feature_complete") & ~F.col("_is_technical_fixture"))
        .withColumn("_state_psi_group", F.coalesce(
            F.element_at(state_map, F.col("customer_state")), F.lit("UNSEEN")
        ))
    )
    aggregations = [
        F.countDistinct("order_id").alias("placed_orders"),
        F.countDistinct(F.when(F.col("_drift_complete"), F.col("order_id")))
        .alias("complete_core_snapshots"),
        F.countDistinct(F.when(F.col("_is_technical_fixture"), F.col("order_id")))
        .alias("excluded_technical_fixture_orders"),
    ]
    for feature, distribution in numeric_specs.items():
        value = F.col(feature).cast("double")
        aggregations.extend((
            F.sum(F.when(F.col("_drift_complete"), value).otherwise(F.lit(0.0))).alias(f"sum_{feature}"),
            F.sum(F.when(F.col("_drift_complete"), value * value).otherwise(F.lit(0.0)))
            .alias(f"sum_sq_{feature}"),
        ))
        bucket = numeric_bin_index(feature, distribution["cut_points"])
        for index in range(len(distribution["bins"])):
            aggregations.append(
                F.sum(F.when(
                    F.col("_drift_complete") & (bucket == F.lit(index)), F.lit(1)
                ).otherwise(F.lit(0))).cast("long").alias(f"bin_{feature}_{index}")
            )
    for index, group in enumerate(state_groups):
        aggregations.append(
            F.sum(F.when(
                F.col("_drift_complete") & (F.col("_state_psi_group") == F.lit(group)), F.lit(1)
            ).otherwise(F.lit(0))).cast("long").alias(f"bin_customer_state_{index}")
        )

    aggregated_rows = (
        enriched.groupBy("placed_month", "input_kind")
        .agg(*aggregations)
        .collect()
    )
    records = []
    reference_status = baseline["status"]
    for row in aggregated_rows:
        placed_month = str(row["placed_month"] or "")
        input_kind = str(row["input_kind"] or "UNKNOWN")
        cohort_n = int(row["complete_core_snapshots"] or 0)
        placed_n = int(row["placed_orders"] or 0)
        excluded_fixture_n = int(row["excluded_technical_fixture_orders"] or 0)
        reasons = []
        if input_kind == "SIMULATED_INPUT":
            status = "EXCLUDED_SIMULATED"
            reasons.append("SIMULATED_INPUT_EXCLUDED")
        else:
            if cohort_n < DRIFT_MINIMUM_COHORT_N:
                reasons.append("INSUFFICIENT_N")
            if input_kind not in approved_input_kinds:
                reasons.append("PROVENANCE_NOT_APPROVED")
            if "INSUFFICIENT_N" in reasons:
                status = "INSUFFICIENT_N"
            elif reasons:
                status = "PROVENANCE_NOT_APPROVED"
            else:
                status = "DESCRIPTIVE_ONLY"

        base_reason = ";".join(reasons) if reasons else "ELIGIBLE_APPROVED_NONFIXTURE_COHORT"
        if excluded_fixture_n:
            base_reason += f";TECHNICAL_FIXTURE_EXCLUDED:{excluded_fixture_n}"
        if reference_status != "APPROVED_REFERENCE":
            base_reason += ";REFERENCE_IS_DRAFT"

        feature_specs = [
            (feature, "NUMERIC", distribution, None)
            for feature, distribution in numeric_specs.items()
        ]
        state_reference_counts = [int(item["count"]) for item in state_grouping["groups"]] + [0]
        feature_specs.append(("customer_state", "CATEGORICAL", categorical, state_reference_counts))
        for feature, feature_type, distribution, supplied_reference_counts in feature_specs:
            if feature == "customer_state":
                reference_counts = supplied_reference_counts
                cohort_counts = [
                    int(row[f"bin_customer_state_{index}"] or 0)
                    for index in range(len(state_groups))
                ]
            else:
                reference_counts = [int(item["count"]) for item in distribution["bins"]]
                cohort_counts = [
                    int(row[f"bin_{feature}_{index}"] or 0)
                    for index in range(len(distribution["bins"]))
                ]

            bin_count = 0
            alpha = None
            reference_counts_encoded = None
            cohort_counts_encoded = None
            reference_mean = None
            reference_sample_stddev = None
            cohort_sum = None
            cohort_sum_sq = None
            if status == "DESCRIPTIVE_ONLY":
                bin_count = len(reference_counts)
                alpha = DRIFT_PSI_ALPHA
                reference_counts_encoded = "|".join(str(count) for count in reference_counts)
                cohort_counts_encoded = "|".join(str(count) for count in cohort_counts)
                if feature_type == "NUMERIC":
                    reference_mean = float(distribution["mean"])
                    reference_sample_stddev = float(distribution["sample_stddev"])
                    cohort_sum = float(row[f"sum_{feature}"] or 0.0)
                    cohort_sum_sq = float(row[f"sum_sq_{feature}"] or 0.0)

            records.append({
                "placed_month": placed_month,
                "input_kind": input_kind,
                "cohort_month_timezone": COHORT_MONTH_TIMEZONE,
                "reference_baseline": baseline["reference_id"],
                "reference_status": reference_status,
                "protocol_version": DRIFT_PROTOCOL_VERSION,
                "feature": feature,
                "feature_type": feature_type,
                "metric_status": "ELIGIBLE_FOR_CALCULATION" if status == "DESCRIPTIVE_ONLY" else status,
                "eligibility_reason": base_reason,
                "n_cohort": cohort_n,
                "n_reference": int(distribution["n"] if feature != "customer_state" else categorical["n"]),
                "excluded_technical_fixture_orders": excluded_fixture_n,
                "bin_count": bin_count,
                "smoothing_alpha": alpha,
                "reference_bin_counts": reference_counts_encoded,
                "cohort_bin_counts": cohort_counts_encoded,
                "reference_mean": reference_mean,
                "reference_sample_stddev": reference_sample_stddev,
                "cohort_sum": cohort_sum,
                "cohort_sum_sq": cohort_sum_sq,
                "placed_orders": placed_n,
            })
    return records


def write_feature_drift(spark: SparkSession, records: list[dict], output_path: Path) -> None:
    schema = StructType([
        StructField("placed_month", StringType(), True),
        StructField("input_kind", StringType(), True),
        StructField("cohort_month_timezone", StringType(), True),
        StructField("reference_baseline", StringType(), True),
        StructField("reference_status", StringType(), True),
        StructField("protocol_version", StringType(), True),
        StructField("feature", StringType(), True),
        StructField("feature_type", StringType(), True),
        StructField("metric_status", StringType(), True),
        StructField("eligibility_reason", StringType(), True),
        StructField("n_cohort", LongType(), True),
        StructField("n_reference", LongType(), True),
        StructField("excluded_technical_fixture_orders", LongType(), True),
        StructField("bin_count", IntegerType(), True),
        StructField("smoothing_alpha", DoubleType(), True),
        StructField("reference_bin_counts", StringType(), True),
        StructField("cohort_bin_counts", StringType(), True),
        StructField("reference_mean", DoubleType(), True),
        StructField("reference_sample_stddev", DoubleType(), True),
        StructField("cohort_sum", DoubleType(), True),
        StructField("cohort_sum_sq", DoubleType(), True),
        StructField("placed_orders", LongType(), True),
    ])
    write_csv(spark.createDataFrame(records, schema=schema), output_path)


def run(output_dir: Path, horizon_days: int) -> Path:
    orders_uri = os.environ.get("COMMERCE_ORDERS_MONGO_URI", "").strip()
    payments_uri = os.environ.get("COMMERCE_PAYMENTS_MONGO_URI", "").strip()
    if not orders_uri or not payments_uri:
        raise RuntimeError("COMMERCE_ORDERS_MONGO_URI and COMMERCE_PAYMENTS_MONGO_URI are required")
    if horizon_days < 1:
        raise ValueError("horizon_days must be positive")
    reference_baseline, reference_path, reference_sha256 = load_reference_baseline()
    drift_approval = load_drift_approval(reference_baseline["reference_id"], reference_sha256)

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
        # Materialize one input snapshot before validating IDs; subsequent actions
        # must use the exact rows that passed these checks.
        raw_events = order_events.unionByName(payment_events).cache()
        raw_events.count()
        if raw_events.filter(
            F.col("event_id").isNull() | (F.length(F.trim(F.col("event_id"))) == 0)
        ).limit(1).count():
            raise ValueError("Commerce outbox events must have a non-empty event_id")
        if raw_events.filter(
            (F.col("event_type") == "OrderPlaced")
            & (F.col("order_id").isNull() | (F.length(F.trim(F.col("order_id"))) == 0))
        ).limit(1).count():
            raise ValueError("OrderPlaced events must have a non-empty order_id")
        event_fingerprint = F.to_json(F.struct(*[F.col(name) for name in EVENT_SCHEMA.fieldNames()]))
        conflicting_event_ids = (
            raw_events.withColumn("_event_fingerprint", event_fingerprint)
            .groupBy("event_id")
            .agg(F.countDistinct("_event_fingerprint").alias("_event_variants"))
            .filter(F.col("_event_variants") > 1)
            .limit(1)
            .count()
        )
        if conflicting_event_ids:
            raise ValueError("Conflicting Commerce outbox rows share an event_id")
        events = raw_events.dropDuplicates(["event_id"]).cache()
        input_event_count = events.count()

        placed_rows = events.filter(F.col("event_type") == "OrderPlaced").withColumn(
            "_placed_snapshot_fingerprint",
            F.to_json(F.struct(*[F.col(name) for name in ORDER_PLACED_SNAPSHOT_FIELDS])),
        )
        placed_identity = placed_rows.groupBy("order_id").agg(
            F.countDistinct(F.when(
                F.length(F.trim(F.col("source_system"))) > 0,
                F.col("source_system"),
            )).alias("_source_system_count"),
            F.sum(F.when(
                F.col("source_system").isNull() | (F.length(F.trim(F.col("source_system"))) == 0), 1
            ).otherwise(0)).alias("_source_system_missing_count"),
            F.max(F.when(
                F.length(F.trim(F.col("source_system"))) > 0, F.col("source_system")
            )).alias("_source_system_candidate"),
            F.countDistinct("_placed_snapshot_fingerprint").alias("_placed_snapshot_variant_count"),
            F.max(F.when(
                F.coalesce(F.to_timestamp("placed_at"), F.to_timestamp("occurred_at")).isNotNull(), 1
            ).otherwise(0)).alias("_has_usable_placed_at"),
        )
        source_identity_valid = (
            (F.col("_source_system_count") == 1)
            & (F.col("_source_system_missing_count") == 0)
            & (F.col("_source_system_candidate") == COMMERCE_SOURCE)
        )
        invalid_source_system_placed_orders = placed_identity.filter(~source_identity_valid).count()
        ambiguous_commerce_order_snapshot_count = placed_identity.filter(
            source_identity_valid & (F.col("_placed_snapshot_variant_count") > 1)
        ).count()
        invalid_placed_timestamp_order_count = placed_identity.filter(
            source_identity_valid & (F.col("_has_usable_placed_at") == 0)
        ).count()
        placed_order_ids = placed_identity.filter(
            source_identity_valid & (F.col("_placed_snapshot_variant_count") == 1)
            & (F.col("_has_usable_placed_at") == 1)
        ).select("order_id")
        commerce_events = events.join(placed_order_ids, "order_id", "inner").withColumn(
            "event_time", F.to_timestamp("occurred_at")
        )
        eligible_order_id_count = placed_order_ids.count()
        orders = order_snapshot(commerce_events, horizon_days)
        order_count = orders.count()
        if order_count != eligible_order_id_count:
            raise ValueError("Validated OrderPlaced IDs do not match Commerce order snapshots")
        unknown_input_kind_orders = orders.filter(F.col("input_kind") == "UNKNOWN").count()

        risk_assessments = (
            read_risk_assessments(spark, orders_uri)
            .join(placed_order_ids, "order_id", "inner")
            .dropDuplicates(["order_id"])
        )
        order_kinds = orders.select("order_id", "input_kind").dropDuplicates(["order_id"])
        risk_by_order = risk_assessments.drop("input_kind").join(order_kinds, "order_id", "inner")
        risk_assessment_counts = (
            risk_by_order.groupBy("input_kind", "status", "evidence")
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
        risk_source_rows = (
            risk_by_order.groupBy("input_kind")
            .agg(
                F.countDistinct("order_id").alias("assessed_orders"),
                F.countDistinct(F.when(
                    (F.col("status") == "EXPERIMENTAL") & F.col("calibrated_score").isNotNull(),
                    F.col("order_id"),
                )).alias("experimental_scored_orders"),
                F.countDistinct(F.when(F.col("status") == "UNAVAILABLE", F.col("order_id"))).alias("unavailable_orders"),
            )
            .collect()
        )
        evidence_rows = (
            risk_by_order.groupBy("input_kind", "evidence")
            .agg(F.countDistinct("order_id").alias("assessed_orders"))
            .collect()
        )
        evidence_by_kind: dict[str, dict[str, int]] = {}
        for row in evidence_rows:
            evidence_by_kind.setdefault(str(row["input_kind"] or "UNKNOWN"), {})[
                str(row["evidence"] or "NONE")
            ] = int(row["assessed_orders"] or 0)
        risk_by_kind = {
            str(row["input_kind"] or "UNKNOWN"): row.asDict()
            for row in risk_source_rows
        }
        placed_by_kind = {
            str(row["input_kind"] or "UNKNOWN"): int(row["commerce_placed_orders"] or 0)
            for row in orders.groupBy("input_kind").agg(
                F.countDistinct("order_id").alias("commerce_placed_orders")
            ).collect()
        }
        risk_coverage_by_kind = []
        for input_kind, source_order_count in sorted(placed_by_kind.items()):
            source_risk = risk_by_kind.get(input_kind, {})
            assessed_count = int(source_risk.get("assessed_orders") or 0)
            scored_count = int(source_risk.get("experimental_scored_orders") or 0)
            unavailable_count = int(source_risk.get("unavailable_orders") or 0)
            risk_coverage_by_kind.append({
                "input_kind": input_kind,
                "commerce_placed_orders": source_order_count,
                "assessed_orders": assessed_count,
                "unassessed_orders": max(0, source_order_count - assessed_count),
                "experimental_scored_orders": scored_count,
                "unavailable_orders": unavailable_count,
                "score_coverage": scored_count / source_order_count if source_order_count else None,
                "evidence_counts": evidence_by_kind.get(input_kind, {}),
            })
        commerce_demo_coverage = next(
            (row for row in risk_coverage_by_kind if row["input_kind"] == "COMMERCE_DEMO"),
            {"commerce_placed_orders": 0, "assessed_orders": 0, "unassessed_orders": 0,
             "experimental_scored_orders": 0, "unavailable_orders": 0, "score_coverage": None,
             "evidence_counts": {}},
        )
        risk_coverage_report = {
            **commerce_demo_coverage,
            "scope_input_kind": "COMMERCE_DEMO",
            "by_input_kind": risk_coverage_by_kind,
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

        brazil_states = "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split()
        feature_orders = (
            orders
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
        drift_records = feature_drift_records(
            spark, feature_orders, feature_complete, reference_baseline, risk_assessments,
            approved_input_kinds=set(drift_approval["input_kinds"]),
        )
        write_feature_drift(spark, drift_records, run_dir / "feature_drift_by_month")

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
            risk_by_order.join(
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
        maturity_by_kind = label_maturity_by_input_kind(orders, risk_assessments, horizon_days, now_utc)
        commerce_demo_maturity = next(
            (row for row in maturity_by_kind if row["input_kind"] == "COMMERCE_DEMO"),
            {"commerce_placed_orders": 0, "matured_orders": 0, "eligible_review_labels": 0,
             "matured_without_eligible_review": 0, "not_yet_matured_orders": 0,
             "excluded_technical_fixture_labels": 0},
        )
        maturity_report = {
            "as_of": now_utc.isoformat(),
            "horizon_days": horizon_days,
            **commerce_demo_maturity,
            "scope_input_kind": "COMMERCE_DEMO",
            "by_input_kind": maturity_by_kind,
            "online_quality_status": "NOT_EVALUABLE_YET",
            "note": "Counts are separated by input_kind; TECHNICAL_FIXTURE reviews are excluded from eligible labels. No online AP, Brier, or model-quality claim is produced.",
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
            "source_integrity": {
                "invalid_source_system_placed_orders": invalid_source_system_placed_orders,
                "ambiguous_order_snapshot_placed_orders": ambiguous_commerce_order_snapshot_count,
                "invalid_placed_timestamp_orders": invalid_placed_timestamp_order_count,
                "unknown_input_kind_placed_orders": unknown_input_kind_orders,
                "unknown_input_kind_bucket": "UNKNOWN",
                "unknown_input_kind_eligible_for_e19": False,
                "event_id_policy": "Reject blank IDs and conflicting contents; collapse exact projected duplicates",
            },
            "horizon_days": horizon_days,
            "cohort_month_timezone": COHORT_MONTH_TIMEZONE,
            "reference_baseline": {
                "reference_id": reference_baseline["reference_id"],
                "status": reference_baseline["status"],
                "n_reference": reference_baseline["n_reference"],
                "feature_contract_status": reference_baseline["feature_contract_status"],
                "source_lineage": reference_baseline["source_lineage"],
                "source_calendar_compatibility": reference_baseline["source_calendar_compatibility"],
                "file": reference_path.name,
                "sha256": reference_sha256,
            },
            "drift_protocol": {
                "version": DRIFT_PROTOCOL_VERSION,
                "status": DRIFT_PROTOCOL_STATUS,
                "cohort_month_timezone": COHORT_MONTH_TIMEZONE,
                "minimum_complete_cohort_n": DRIFT_MINIMUM_COHORT_N,
                "psi_alpha": DRIFT_PSI_ALPHA,
                "state_min_reference_share": reference_baseline[
                    "categorical_distributions"]["customer_state"]["psi_grouping"]["minimum_reference_share"],
                "approved_input_kinds": drift_approval["input_kinds"],
                "approval_record": {
                    "approval_id": drift_approval["record_id"],
                    "reviewed_at": drift_approval["reviewed_at"],
                    "sha256": drift_approval["sha256"],
                    "reference_sha256": drift_approval["reference_sha256"],
                    "protocol_version": drift_approval["protocol_version"],
                    "cohort_month_timezone": drift_approval["cohort_month_timezone"],
                } if drift_approval["record_id"] else None,
                "technical_fixture_evidence_excluded": True,
            },
            "outputs": [
                "event_counts_by_day", "monthly_order_funnel", "risk_assessments_by_status",
                "risk_coverage.json", "score_operations_by_month", "review_delay_by_month", "label_maturity.json",
                "feature_coverage_by_month", "feature_drift_by_month",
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
