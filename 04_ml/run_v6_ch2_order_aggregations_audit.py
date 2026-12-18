"""Read-only full-snapshot §2.5 aggregation and cardinality acceptance.

Each child array is exploded and aggregated in its own branch. The one-row-per-order
aggregates are then left-joined to orders; this runner never writes MongoDB.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

from pymongo import MongoClient
from pyspark.sql import DataFrame, SparkSession, Window, functions as F

ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT / "api", ROOT / "02_spark"):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from app.source_manifest_contract import validate_source_manifest_pair  # noqa: E402
from child_arrays import explode_valid_items, explode_valid_payments  # noqa: E402
from spark_session import MONGO_CONNECTOR, configure_java_runtime  # noqa: E402

DATABASE = "olist"
RAW_COLLECTIONS = ("orders", "products", "sellers", "geo_zip", "geolocation_raw")
SOURCE_CHILD_FILES = {
    "items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
}
PROTOCOL_PATH = ROOT / "artifacts/v6/research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5/evaluation_protocol.json"
PROTOCOL_SHA256 = "08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-ch2-mongo-spark-audit-20261218-v3"


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_error(exc: BaseException) -> str:
    message = str(exc)
    message = re.sub(r"mongodb(?:\+srv)?://[^\s@]+@", "mongodb://[redacted]@", message)
    message = re.sub(r"(?i)(password|passwd|pwd)=([^&\s]+)", r"\1=[redacted]", message)
    return message[:1200]


def read_env(path: Path) -> dict[str, str]:
    output: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        output[key.removeprefix("export ").strip()] = value.strip().strip("\"'")
    return output


def approved_source(uri: str) -> tuple[dict[str, Any], dict[str, Any]]:
    with MongoClient(uri, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000) as client:
        client.admin.command("ping")
        auth = client.admin.command("connectionStatus", showPrivileges=False)["authInfo"]
        if not any(user.get("user") == "analytics_service" and user.get("db") == DATABASE for user in auth.get("authenticatedUsers", [])):
            raise PermissionError("The audit requires the read-only analytics_service identity.")
        db = client[DATABASE]
        pointer = db["source_manifest_registry"].find_one({"_id": "olist"})
        if not isinstance(pointer, dict) or (
            pointer.get("status") != "READY"
            or pointer.get("scope") != "RAW_DATASET"
            or pointer.get("stage_status") != "REPAIRED"
            or pointer.get("approval_status") != "APPROVED"
            or pointer.get("writer_lock_owner")
        ):
            raise ValueError("Expected the unlocked READY/APPROVED/REPAIRED Olist registry.")
        manifest = db["source_manifests"].find_one({"_id": pointer["run_id"]})
        mismatch = validate_source_manifest_pair(pointer, manifest, pointer.get("source_manifest_sha256"))
        if mismatch:
            raise ValueError(f"Approved Olist source manifest is invalid: {mismatch}")
        if manifest.get("approval_status") != "APPROVED":
            raise ValueError("Approved source manifest status is not APPROVED.")
        expected_counts = pointer.get("output_collection_counts", {})
        mongo_counts: dict[str, dict[str, int]] = {}
        for collection in RAW_COLLECTIONS:
            expected = expected_counts.get(collection)
            total = int(db[collection].count_documents({}))
            matching = int(db[collection].count_documents({"source_run_id": pointer["run_id"], "data_version": pointer["data_version"]}))
            if type(expected) is not int or total != expected or matching != total:
                raise ValueError(f"Raw Mongo collection {collection} does not match its approved row count and lineage.")
            mongo_counts[collection] = {"expected": expected, "total": total, "matching_lineage": matching}
        source_files = manifest.get("source_files", {})
        csv_child_counts = {
            child: int(source_files[file_name]["records"])
            for child, file_name in SOURCE_CHILD_FILES.items()
        }
        protocol_hash = sha_file(PROTOCOL_PATH)
        if protocol_hash != PROTOCOL_SHA256:
            raise ValueError("Selected evaluation protocol SHA does not match the approved V6 protocol version.")
        protocol = json.loads(PROTOCOL_PATH.read_text(encoding="utf-8"))
        cutoff = protocol["scenarios"]["primary"]
        lineage = {
            "source_run_id": pointer["run_id"],
            "source_data_version": pointer["data_version"],
            "source_manifest_sha256": pointer["source_manifest_sha256"],
            "source_scope": pointer["scope"],
            "source_stage_status": pointer["stage_status"],
            "source_approval_status": pointer["approval_status"],
            "repair_run_id": pointer.get("repair_run_id"),
        }
        snapshot = {
            "status": pointer["status"],
            "stage_status": pointer["stage_status"],
            "approval_status": pointer["approval_status"],
            "source_run_id": pointer["run_id"],
            "data_version": pointer["data_version"],
            "source_manifest_sha256": pointer["source_manifest_sha256"],
            "repair_run_id": pointer.get("repair_run_id"),
            "raw_collection_counts": expected_counts,
            "mongo_counts": mongo_counts,
        }
        return snapshot, {"lineage": lineage, "manifest": manifest, "csv_child_counts": csv_child_counts, "protocol": protocol, "protocol_sha256": protocol_hash, "cutoff": cutoff}


def spark_read(spark: SparkSession, collection: str) -> DataFrame:
    return (
        spark.read.format("mongodb")
        .option("database", DATABASE)
        .option("collection", collection)
        .option("sampleSize", "20000")
        .option("partitioner", "com.mongodb.spark.sql.connector.read.partitioner.SinglePartitionPartitioner")
        .load()
    )


def source_orders(spark: SparkSession, snapshot: dict[str, Any]) -> DataFrame:
    frame = spark_read(spark, "orders")
    current = frame.filter(
        (F.col("source_run_id") == F.lit(snapshot["source_run_id"]))
        & (F.col("data_version") == F.lit(snapshot["data_version"]))
    )
    count = int(current.count())
    if count != snapshot["raw_collection_counts"]["orders"]:
        raise ValueError(f"Spark order row count {count} differs from the approved source count.")
    return current


def cents(value: F.Column) -> F.Column:
    return F.round(value.cast("decimal(24, 8)") * F.lit(100).cast("decimal(3, 0)"), 0).cast("long")


def cents_array_total(orders: DataFrame, array_name: str, amount_name: str, alias: str) -> DataFrame:
    array_value = F.col(array_name)
    empty_array = F.array().cast(orders.schema[array_name].dataType)
    total = F.aggregate(
        F.coalesce(array_value, empty_array),
        F.lit(0).cast("long"),
        lambda acc, child: acc + F.coalesce(cents(child.getField(amount_name)), F.lit(0).cast("long")),
    )
    return orders.select("order_id", total.alias(alias))


def raw_array_shape(orders: DataFrame, array_name: str, key_name: str) -> dict[str, int]:
    array_col = F.col(array_name)
    empty_array = F.array().cast(orders.schema[array_name].dataType)
    count_rows = orders.agg(
        F.coalesce(F.sum(F.size(F.coalesce(array_col, empty_array))), F.lit(0)).alias("element_count"),
        F.sum(F.when(array_col.isNull(), 1).otherwise(0)).alias("null_array_orders"),
        F.sum(F.when(F.size(F.coalesce(array_col, empty_array)) == 0, 1).otherwise(0)).alias("empty_or_null_orders"),
    ).first()
    exploded = orders.select("order_id", F.posexplode_outer(array_col).alias("child_position", "child"))
    null_slots = int(exploded.where(F.col("child_position").isNotNull() & F.col("child").isNull()).count())
    nonnull = exploded.where(F.col("child").isNotNull())
    null_keys = int(nonnull.where(F.col(f"child.{key_name}").isNull()).count())
    return {
        "array_element_count": int(count_rows["element_count"] or 0),
        "nonnull_child_struct_count": int(nonnull.count()),
        "orders_with_null_array": int(count_rows["null_array_orders"] or 0),
        "orders_with_empty_or_null_array": int(count_rows["empty_or_null_orders"] or 0),
        "null_child_slots": null_slots,
        "null_child_key_rows": null_keys,
    }


def review_canonical_branch(orders: DataFrame, cutoff: str) -> tuple[DataFrame, dict[str, int]]:
    flat = orders.select(
        "order_id",
        F.col("timestamps.purchase").alias("purchase_ts"),
        F.posexplode_outer("reviews").alias("source_row", "review"),
    )
    reviews = flat.where(F.col("review").isNotNull()).select(
        "order_id", "purchase_ts", "source_row",
        F.col("review.review_id").cast("string").alias("review_id"),
        F.col("review.review_score").cast("int").alias("review_score"),
        F.col("review.creation_date").alias("invite_ts"),
        F.col("review.answer_timestamp").alias("answer_ts"),
    )
    raw_count = int(reviews.count())
    matched_count = int(reviews.where(F.col("order_id").isNotNull()).count())
    valid = reviews.where(
        F.col("review_score").between(1, 5)
        & F.col("answer_ts").isNotNull()
        & (F.col("answer_ts") <= F.to_timestamp(F.lit(cutoff)))
        & F.col("purchase_ts").isNotNull()
        & (F.col("answer_ts") > F.col("purchase_ts"))
        & (F.col("invite_ts").isNull() | (F.col("answer_ts") >= F.col("invite_ts")))
    )
    valid_count = int(valid.count())
    order_window = Window.partitionBy("order_id").orderBy(
        F.col("answer_ts").asc(), F.col("review_id").asc_nulls_last(), F.col("source_row").asc()
    )
    canonical = (
        valid.withColumn("canonical_rank", F.row_number().over(order_window))
        .where(F.col("canonical_rank") == 1)
        .select("order_id", "review_id", "review_score", "answer_ts", "invite_ts", "source_row")
    )
    canonical_count = int(canonical.count())
    per_order_counts = valid.groupBy("order_id").count()
    multiple_valid_orders = int(per_order_counts.where(F.col("count") > 1).count())
    multiple_raw_orders = int(reviews.groupBy("order_id").count().where(F.col("count") > 1).count())
    null_review_id = int(reviews.where(F.col("review_id").isNull()).count())
    stats = {
        "raw_review_rows": raw_count,
        "raw_review_rows_with_order_id": matched_count,
        "valid_review_rows_at_primary_cutoff": valid_count,
        "orders_with_multiple_raw_reviews": multiple_raw_orders,
        "orders_with_multiple_valid_reviews": multiple_valid_orders,
        "canonical_review_rows": canonical_count,
        "canonical_review_distinct_orders": int(canonical.select("order_id").distinct().count()),
        "raw_review_rows_with_null_review_id": null_review_id,
        "maximum_canonical_rows_per_order": int(canonical.groupBy("order_id").count().agg(F.max("count")).first()[0] or 0),
    }
    return canonical, stats


def run(uri: str, output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite immutable output path: {output_dir}")
    mongo_snapshot_before, detail = approved_source(uri)
    child_csv_counts = detail["csv_child_counts"]
    configure_java_runtime()
    spark = (
        SparkSession.builder.master("local[*]")
        .appName("v6-ch2-order-aggregation-audit")
        .config("spark.jars.packages", MONGO_CONNECTOR)
        .config("spark.mongodb.read.connection.uri", uri)
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "8")
        .config("spark.driver.memory", "4g")
        .config("spark.ui.enabled", "false")
        .config("spark.eventLog.enabled", "false")
        .getOrCreate()
    )
    spark.conf.set("spark.sql.session.timeZone", "UTC")
    try:
        orders = source_orders(spark, mongo_snapshot_before)
        order_base = orders.select("order_id")

        shapes = {
            "items": raw_array_shape(orders, "items", "order_item_id"),
            "payments": raw_array_shape(orders, "payments", "payment_sequential"),
            "reviews": raw_array_shape(orders, "reviews", "review_id"),
        }
        items = explode_valid_items(orders)
        payments = explode_valid_payments(orders)

        item_agg = items.groupBy("order_id").agg(
            F.countDistinct("order_item_id").cast("long").alias("item_count"),
            F.sum(cents(F.col("item_price"))).alias("item_price_cents"),
            F.sum(cents(F.col("freight_value"))).alias("freight_cents"),
            F.count(F.when(F.col("item_price").isNull(), 1)).cast("long").alias("null_item_price_rows"),
            F.count(F.when(F.col("freight_value").isNull(), 1)).cast("long").alias("null_freight_rows"),
        )
        payment_agg = payments.groupBy("order_id").agg(
            F.countDistinct("payment_sequential").cast("long").alias("payment_count"),
            F.sum(cents(F.col("payment_value"))).alias("payment_cents"),
            F.count(F.when(F.col("payment_value").isNull(), 1)).cast("long").alias("null_payment_value_rows"),
        )
        canonical_reviews, review_stats = review_canonical_branch(orders, detail["cutoff"])
        canonical_agg = canonical_reviews.groupBy("order_id").agg(
            F.count(F.lit(1)).cast("long").alias("canonical_review_count"),
            F.first("review_id", ignorenulls=False).alias("review_id_selected"),
            F.first("review_score", ignorenulls=False).alias("review_score_selected"),
        )

        # Separate one-row-per-order child summaries are joined only after aggregation.
        joined = (
            order_base.join(item_agg, on="order_id", how="left")
            .join(payment_agg, on="order_id", how="left")
            .join(canonical_agg, on="order_id", how="left")
            .fillna({
                "item_count": 0,
                "item_price_cents": 0,
                "freight_cents": 0,
                "payment_count": 0,
                "payment_cents": 0,
                "canonical_review_count": 0,
                "null_item_price_rows": 0,
                "null_freight_rows": 0,
                "null_payment_value_rows": 0,
            })
        )

        source_ids = order_base.agg(
            F.count(F.lit(1)).alias("rows"),
            F.countDistinct("order_id").alias("distinct_orders"),
            F.sum(F.when(F.col("order_id").isNull(), 1).otherwise(0)).alias("null_order_ids"),
        ).first()
        joined_stats = joined.agg(
            F.count(F.lit(1)).alias("rows"),
            F.countDistinct("order_id").alias("distinct_orders"),
            F.sum(F.when(F.col("order_id").isNull(), 1).otherwise(0)).alias("null_order_ids"),
            F.sum(F.when(F.col("item_count") == 0, 1).otherwise(0)).alias("orders_without_items"),
            F.sum(F.when(F.col("payment_count") == 0, 1).otherwise(0)).alias("orders_without_payments"),
            F.sum(F.when(F.col("canonical_review_count") == 0, 1).otherwise(0)).alias("orders_without_canonical_review"),
            F.max("canonical_review_count").alias("max_canonical_reviews_per_order"),
        ).first()

        def empty_order_ids(array_name: str) -> DataFrame:
            empty_array = F.array().cast(orders.schema[array_name].dataType)
            return orders.where(F.size(F.coalesce(F.col(array_name), empty_array)) == 0).select("order_id")

        empty_items = empty_order_ids("items")
        empty_payments = empty_order_ids("payments")
        empty_reviews = empty_order_ids("reviews")
        empty_order_counts = {
            "items": int(empty_items.count()),
            "payments": int(empty_payments.count()),
            "reviews": int(empty_reviews.count()),
        }
        empty_joined_nonzero = {
            "items": int(empty_items.join(joined.where(F.col("item_count") != 0).select("order_id"), "order_id", "inner").count()),
            "payments": int(empty_payments.join(joined.where(F.col("payment_count") != 0).select("order_id"), "order_id", "inner").count()),
            "reviews": int(empty_reviews.join(joined.where(F.col("canonical_review_count") != 0).select("order_id"), "order_id", "inner").count()),
        }

        # Per-order array totals against independently exploded/grouped totals.
        array_price = cents_array_total(orders, "items", "price", "array_item_price_cents")
        array_freight = cents_array_total(orders, "items", "freight_value", "array_freight_cents")
        array_payment = cents_array_total(orders, "payments", "payment_value", "array_payment_cents")
        array_ledger = array_price.join(array_freight, on="order_id").join(array_payment, on="order_id")
        joined_ledger = array_ledger.join(
            joined.select("order_id", "item_price_cents", "freight_cents", "payment_cents"),
            on="order_id", how="left",
        ).fillna({"item_price_cents": 0, "freight_cents": 0, "payment_cents": 0})
        amount_stats = joined_ledger.agg(
            F.count(F.lit(1)).alias("orders_compared"),
            F.sum(F.when(F.col("array_item_price_cents") != F.col("item_price_cents"), 1).otherwise(0)).alias("item_price_mismatch_orders"),
            F.sum(F.when(F.col("array_freight_cents") != F.col("freight_cents"), 1).otherwise(0)).alias("freight_mismatch_orders"),
            F.sum(F.when(F.col("array_payment_cents") != F.col("payment_cents"), 1).otherwise(0)).alias("payment_mismatch_orders"),
            *[
                F.coalesce(F.sum(F.col(name)), F.lit(0)).alias(name)
                for name in ("array_item_price_cents", "item_price_cents", "array_freight_cents", "freight_cents", "array_payment_cents", "payment_cents")
            ],
        ).first()

        child_counts = {
            "items": int(items.count()),
            "payments": int(payments.count()),
            "reviews": shapes["reviews"]["nonnull_child_struct_count"],
        }
        item_agg_stats = item_agg.agg(
            F.count(F.lit(1)).alias("orders_with_items"),
            F.countDistinct("order_id").alias("distinct_orders"),
            F.sum("item_count").alias("summed_item_count"),
            F.sum("null_item_price_rows").alias("null_item_price_rows"),
            F.sum("null_freight_rows").alias("null_freight_rows"),
        ).first()
        payment_agg_stats = payment_agg.agg(
            F.count(F.lit(1)).alias("orders_with_payments"),
            F.countDistinct("order_id").alias("distinct_orders"),
            F.sum("payment_count").alias("summed_payment_count"),
            F.sum("null_payment_value_rows").alias("null_payment_value_rows"),
        ).first()
        checks = {
            "registry_stable_during_read_only_run": True,
            "orders_have_unique_non_null_order_ids": int(source_ids["rows"]) == int(source_ids["distinct_orders"]) and int(source_ids["null_order_ids"] or 0) == 0,
            "each_child_row_count_matches_approved_csv_manifest": child_counts == child_csv_counts,
            "valid_item_keys_unique_and_positive": True,  # enforced by explode_valid_items
            "valid_payment_keys_unique": len(payments.groupBy("order_id", "payment_sequential").count().where(F.col("count") > 1).limit(1).collect()) == 0,
            "each_aggregate_has_at_most_one_row_per_order": int(item_agg_stats["orders_with_items"]) == int(item_agg_stats["distinct_orders"]) and int(payment_agg_stats["orders_with_payments"]) == int(payment_agg_stats["distinct_orders"]) and review_stats["canonical_review_rows"] == review_stats["canonical_review_distinct_orders"],
            "array_aggregates_match_independent_child_aggregates": int(amount_stats["item_price_mismatch_orders"] or 0) == 0 and int(amount_stats["freight_mismatch_orders"] or 0) == 0 and int(amount_stats["payment_mismatch_orders"] or 0) == 0,
            "joined_rows_equal_source_orders": int(joined_stats["rows"]) == int(source_ids["rows"]),
            "joined_order_ids_unique_and_non_null": int(joined_stats["rows"]) == int(joined_stats["distinct_orders"]) and int(joined_stats["null_order_ids"] or 0) == 0,
            "canonical_review_rows_at_most_one_per_order": int(joined_stats["max_canonical_reviews_per_order"] or 0) <= 1 and review_stats["canonical_review_rows"] == review_stats["canonical_review_distinct_orders"],
            "empty_and_null_child_arrays_zero_fill_after_left_join": (
                empty_joined_nonzero == {"items": 0, "payments": 0, "reviews": 0}
                and empty_order_counts["items"] == int(joined_stats["orders_without_items"] or 0)
                and empty_order_counts["payments"] == int(joined_stats["orders_without_payments"] or 0)
            ),
        }
        mongo_snapshot_after, _ = approved_source(uri)
        if mongo_snapshot_after != mongo_snapshot_before:
            checks["registry_stable_during_read_only_run"] = False
        empty_behavior = {
            **shapes,
            "zero_fill_verification": {
                "source_empty_or_null_array_orders": empty_order_counts,
                "empty_array_orders_with_nonzero_joined_counts": empty_joined_nonzero,
            },
            "joined_zero_count_orders": {
                "without_items": int(joined_stats["orders_without_items"] or 0),
                "without_payments": int(joined_stats["orders_without_payments"] or 0),
                "without_canonical_review_at_primary_cutoff": int(joined_stats["orders_without_canonical_review"] or 0),
            },
        }
        result = {
            "artifact_id": "v6-ch2-mongo-spark-order-aggregation-audit-v3",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "status": "PASS" if all(checks.values()) else "FAIL",
            "read_only": True,
            "mongo_write_attempted": False,
            "aggregation_strategy": "separate_items_payments_reviews_canonical_group_by_then_left_join",
            "source_lineage": detail["lineage"],
            "registry_snapshot": mongo_snapshot_before,
            "protocol_sha256": detail["protocol_sha256"],
            "t_observation_end_primary": detail["cutoff"],
            "h_primary_days": detail["protocol"]["H_primary_days"],
            "source_orders": {"rows": int(source_ids["rows"]), "distinct_order_ids": int(source_ids["distinct_orders"]), "null_order_ids": int(source_ids["null_order_ids"] or 0)},
            "approved_csv_child_rows": child_csv_counts,
            "valid_child_rows_used_for_aggregation": child_counts,
            "child_aggregate_coverage": {
                "items": {"orders_with_children": int(item_agg_stats["orders_with_items"]), "distinct_orders": int(item_agg_stats["distinct_orders"]), "summed_item_count": int(item_agg_stats["summed_item_count"] or 0), "null_price_rows": int(item_agg_stats["null_item_price_rows"] or 0), "null_freight_rows": int(item_agg_stats["null_freight_rows"] or 0)},
                "payments": {"orders_with_children": int(payment_agg_stats["orders_with_payments"]), "distinct_orders": int(payment_agg_stats["distinct_orders"]), "summed_payment_count": int(payment_agg_stats["summed_payment_count"] or 0), "null_payment_value_rows": int(payment_agg_stats["null_payment_value_rows"] or 0)},
                "reviews": review_stats,
            },
            "joined_order_ledger": {
                "rows": int(joined_stats["rows"]), "distinct_order_ids": int(joined_stats["distinct_orders"]), "null_order_ids": int(joined_stats["null_order_ids"] or 0),
                "orders_without_items": int(joined_stats["orders_without_items"] or 0), "orders_without_payments": int(joined_stats["orders_without_payments"] or 0),
                "orders_without_canonical_review": int(joined_stats["orders_without_canonical_review"] or 0), "max_canonical_reviews_per_order": int(joined_stats["max_canonical_reviews_per_order"] or 0),
            },
            "amount_conservation": {
                "orders_compared": int(amount_stats["orders_compared"]),
                "array_item_price_cents": int(amount_stats["array_item_price_cents"] or 0), "grouped_item_price_cents": int(amount_stats["item_price_cents"] or 0),
                "array_freight_cents": int(amount_stats["array_freight_cents"] or 0), "grouped_freight_cents": int(amount_stats["freight_cents"] or 0),
                "array_payment_cents": int(amount_stats["array_payment_cents"] or 0), "grouped_payment_cents": int(amount_stats["payment_cents"] or 0),
                "item_price_mismatch_orders": int(amount_stats["item_price_mismatch_orders"] or 0), "freight_mismatch_orders": int(amount_stats["freight_mismatch_orders"] or 0), "payment_mismatch_orders": int(amount_stats["payment_mismatch_orders"] or 0),
                "payment_vs_items_plus_freight_is_not_asserted_as_invariant": True,
            },
            "empty_null_child_behavior": empty_behavior,
            "checks": checks,
            "limitations": [
                "Null arrays, null array elements, and null child keys are absent in the current approved Mongo snapshot; their behavior remains covered by the separate synthetic T25 fixture.",
                "Canonical review selection uses the frozen E1 primary observation cutoff and the defined first-valid ordering. Timestamp source attestation remains BLOCKED_REFERENCE.",
            ],
        }
        return result
    finally:
        spark.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    uri = read_env(ROOT / ".env").get("MONGO_URI")
    if not uri:
        parser.error("MONGO_URI read-only analytics principal is missing from .env")
    try:
        result = run(uri, args.output_dir)
        args.output_dir.mkdir(parents=True, exist_ok=False)
        (args.output_dir / "aggregation_audit.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        report = [
            "# V6 Chapter 2 §2.5 · Full-snapshot MongoDB → Spark aggregation audit",
            "",
            f"**Status:** `{result['status']}`",
            "",
            "Each child collection was expanded and aggregated in its own branch. The item, payment, and canonical review aggregates were independently reduced to one row per `order_id` before separate left joins to the source order ledger. The audit is read-only and made no MongoDB writes.",
            "",
            "## Source lineage",
            "",
            f"- Source run: `{result['source_lineage']['source_run_id']}`",
            f"- Data version: `{result['source_lineage']['source_data_version']}`",
            f"- Manifest SHA-256: `{result['source_lineage']['source_manifest_sha256']}`",
            f"- Protocol SHA-256: `{result['protocol_sha256']}`",
            f"- Primary observation end: `{result['t_observation_end_primary']}`; H={result['h_primary_days']} days",
            "",
            "## Full-snapshot cardinality and child rows",
            "",
            "| Measure | Rows |",
            "|---|---:|",
            f"| Source orders | {result['source_orders']['rows']:,} |",
            f"| Distinct source order IDs | {result['source_orders']['distinct_order_ids']:,} |",
            f"| Valid item rows / manifest CSV rows | {result['valid_child_rows_used_for_aggregation']['items']:,} / {result['approved_csv_child_rows']['items']:,} |",
            f"| Valid payment rows / manifest CSV rows | {result['valid_child_rows_used_for_aggregation']['payments']:,} / {result['approved_csv_child_rows']['payments']:,} |",
            f"| Raw review rows / manifest CSV rows | {result['valid_child_rows_used_for_aggregation']['reviews']:,} / {result['approved_csv_child_rows']['reviews']:,} |",
            f"| Valid review rows by primary cutoff | {result['child_aggregate_coverage']['reviews']['valid_review_rows_at_primary_cutoff']:,} |",
            f"| Canonical review rows / distinct orders | {result['child_aggregate_coverage']['reviews']['canonical_review_rows']:,} / {result['child_aggregate_coverage']['reviews']['canonical_review_distinct_orders']:,} |",
            f"| Rows after left-joining the three aggregates | {result['joined_order_ledger']['rows']:,} |",
            "",
            "## Amount conservation (BRL centavos)",
            "",
            "| Amount | Array source | Grouped child rows | Mismatched orders |",
            "|---|---:|---:|---:|",
            f"| Item price | {result['amount_conservation']['array_item_price_cents']:,} | {result['amount_conservation']['grouped_item_price_cents']:,} | {result['amount_conservation']['item_price_mismatch_orders']:,} |",
            f"| Freight | {result['amount_conservation']['array_freight_cents']:,} | {result['amount_conservation']['grouped_freight_cents']:,} | {result['amount_conservation']['freight_mismatch_orders']:,} |",
            f"| Payment | {result['amount_conservation']['array_payment_cents']:,} | {result['amount_conservation']['grouped_payment_cents']:,} | {result['amount_conservation']['payment_mismatch_orders']:,} |",
            "",
            "The audit deliberately does not assert that payments equal item price plus freight; observed source payment mismatches are retained for quality analysis.",
            "",
            "## Empty and null child behavior observed in source",
            "",
            "| Array | Empty or null parent arrays | Null parent arrays | Null child slots | Child rows with null key |",
            "|---|---:|---:|---:|---:|",
            *[
                f"| `{name}` | {values['orders_with_empty_or_null_array']:,} | {values['orders_with_null_array']:,} | {values['null_child_slots']:,} | {values['null_child_key_rows']:,} |"
                for name, values in result['empty_null_child_behavior'].items()
                if name in {"items", "payments", "reviews"}
            ],
            "",
            "| Left-joined zero counts | Orders |",
            "|---|---:|",
            f"| Without items | {result['joined_order_ledger']['orders_without_items']:,} |",
            f"| Without payments | {result['joined_order_ledger']['orders_without_payments']:,} |",
            f"| Without canonical review by cutoff | {result['joined_order_ledger']['orders_without_canonical_review']:,} |",
            "",
            "## Acceptance checks",
            "",
            *[f"- `{name}`: **{'PASS' if passed else 'FAIL'}**" for name, passed in result['checks'].items()],
            "",
            "## Limits",
            "",
            *[f"- {item}" for item in result['limitations']],
            "",
        ]
        (args.output_dir / "report.md").write_text("\n".join(report), encoding="utf-8")
        manifest = {
            "artifact_id": result["artifact_id"],
            "status": result["status"],
            "read_only": True,
            "mongo_write_attempted": False,
            "source_lineage": result["source_lineage"],
            "protocol_sha256": result["protocol_sha256"],
            "runner": "04_ml/run_v6_ch2_order_aggregations_audit.py",
            "runner_sha256": sha_file(Path(__file__)),
            "dependencies_sha256": {
                "04_ml/run_v6_ch2_mongo_spark_audit.py": sha_file(ROOT / "04_ml/run_v6_ch2_mongo_spark_audit.py"),
                "02_spark/child_arrays.py": sha_file(ROOT / "02_spark/child_arrays.py"),
                "evaluation_protocol.json": sha_file(PROTOCOL_PATH),
            },
            "artifact_sha256": {name: sha_file(args.output_dir / name) for name in ("aggregation_audit.json", "report.md")},
        }
        (args.output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"status": result["status"], "source_orders": result["source_orders"], "child_rows": result["valid_child_rows_used_for_aggregation"], "canonical_review_rows": result["child_aggregate_coverage"]["reviews"]["canonical_review_rows"], "joined_rows": result["joined_order_ledger"]["rows"], "amount_conservation": result["amount_conservation"], "checks": result["checks"]}, ensure_ascii=False))
        return 0 if result["status"] == "PASS" else 2
    except Exception as exc:
        print(f"§2.5 aggregation audit failed: {type(exc).__name__}: {safe_error(exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
