"""Read-only MongoDB-to-Spark audit for V6 Chapter 2 raw Olist data."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from typing import Any

from pymongo import MongoClient
from pymongo.errors import PyMongoError
from pyspark.sql import DataFrame, SparkSession, functions as F

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "api") not in sys.path:
    sys.path.insert(0, str(ROOT / "api"))
if str(ROOT / "02_spark") not in sys.path:
    sys.path.insert(0, str(ROOT / "02_spark"))

from app.source_manifest_contract import validate_source_manifest_pair  # noqa: E402
from spark_session import MONGO_CONNECTOR, configure_java_runtime  # noqa: E402

DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-ch2-mongo-spark-audit-20261218-v1"
RAW_COLLECTIONS = ("orders", "products", "sellers", "geo_zip", "geolocation_raw")
SOURCE_FILE_BY_CHILD = {
    "items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
}


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_error(exc: BaseException) -> str:
    """Keep actionable network errors while ensuring credentials never enter artifacts."""
    message = str(exc)
    message = re.sub(r"mongodb(?:\+srv)?://[^\s@]+@", "mongodb://[redacted]@", message)
    message = re.sub(r"(?i)(password|passwd|pwd)=([^&\s]+)", r"\1=[redacted]", message)
    return message[:1200]


def registry_snapshot(database, expected_run_id: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    pointer = database["source_manifest_registry"].find_one({"_id": "olist"})
    if not isinstance(pointer, dict):
        raise ValueError("The active Olist registry pointer is missing.")
    if expected_run_id and pointer.get("run_id") != expected_run_id:
        raise ValueError("The active Olist run differs from --source-run-id.")
    if (
        pointer.get("status") != "READY"
        or pointer.get("scope") != "RAW_DATASET"
        or pointer.get("approval_status") != "APPROVED"
        or pointer.get("stage_status") not in {"RAW_READY", "REPAIRED"}
        or "writer_lock_owner" in pointer
    ):
        raise ValueError("The Olist source is not READY/APPROVED, has an unsupported stage, or is locked.")
    run_id = pointer.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("The active Olist source run ID is missing.")
    manifest = database["source_manifests"].find_one({"_id": run_id})
    if not isinstance(manifest, dict):
        raise ValueError("The active Olist source manifest is missing.")
    error = validate_source_manifest_pair(pointer, manifest, pointer.get("source_manifest_sha256"))
    if error:
        raise ValueError(f"Olist source manifest validation failed: {error}")
    if manifest.get("approval_status") != "APPROVED":
        raise ValueError("The active Olist manifest is not approved.")
    return pointer, manifest


def source_lineage(pointer: dict[str, Any]) -> dict[str, str]:
    lineage = {
        "source_run_id": pointer["run_id"],
        "source_data_version": pointer["data_version"],
        "source_manifest_sha256": pointer["source_manifest_sha256"],
        "source_scope": pointer["scope"],
        "source_stage_status": pointer["stage_status"],
        "source_approval_status": pointer["approval_status"],
    }
    if pointer.get("repair_run_id"):
        lineage["repair_run_id"] = pointer["repair_run_id"]
    return lineage


def pointer_state(pointer: dict[str, Any]) -> dict[str, Any]:
    return {
        key: pointer.get(key)
        for key in (
            "status", "scope", "approval_status", "stage_status", "run_id", "data_version",
            "source_manifest_sha256", "repair_run_id", "output_collection_counts",
            "repair_output_collection_counts",
        )
    } | {"writer_lock_present": "writer_lock_owner" in pointer}


def read_collection(spark: SparkSession, database: str, collection: str) -> DataFrame:
    return (
        spark.read.format("mongodb")
        .option("database", database)
        .option("collection", collection)
        .option("sampleSize", "20000")
        .option(
            "partitioner",
            "com.mongodb.spark.sql.connector.read.partitioner.SinglePartitionPartitioner",
        )
        .load()
    )


def count_value(frame: DataFrame) -> int:
    row = frame.first()
    return int(row[0] or 0) if row else 0


def array_size(field: str) -> F.Column:
    value = F.col(field)
    return F.when(value.isNull(), F.lit(0)).otherwise(F.size(value))


def cents_expr(element: F.Column, amount_field: str) -> F.Column:
    amount = element.getField(amount_field).cast("decimal(24, 8)")
    return F.round(amount * F.lit(100).cast("decimal(3, 0)"), 0).cast("long")


def array_cents_total(field: str, amount_field: str) -> F.Column:
    array = F.col(field)
    total = F.aggregate(
        array,
        F.lit(0).cast("long"),
        lambda acc, element: acc + F.coalesce(cents_expr(element, amount_field), F.lit(0).cast("long")),
    )
    return F.coalesce(total, F.lit(0).cast("long"))


def child_rows(orders: DataFrame, field: str, alias: str) -> DataFrame:
    return (
        orders.select("order_id", F.posexplode_outer(F.col(field)).alias("child_position", alias))
        .where(F.col(alias).isNotNull())
    )


def duplicate_key_summary(frame: DataFrame, key_column: str) -> dict[str, int]:
    keyed = frame.where(F.col(key_column).isNotNull())
    duplicate_groups = keyed.groupBy("order_id", key_column).count().where(F.col("count") > 1)
    summary = duplicate_groups.agg(
        F.count(F.lit(1)).alias("duplicate_groups"),
        F.coalesce(F.sum(F.col("count") - F.lit(1)), F.lit(0)).alias("duplicate_rows_excess"),
    ).first()
    nulls = frame.where(F.col(key_column).isNull()).count()
    return {
        "duplicate_groups": int(summary["duplicate_groups"] or 0),
        "duplicate_rows_excess": int(summary["duplicate_rows_excess"] or 0),
        "null_key_rows": int(nulls),
    }


def audit_children_and_amounts(orders: DataFrame, manifest: dict[str, Any]) -> dict[str, Any]:
    expected_files = manifest.get("source_files", {})
    expected_children = {
        child: int(expected_files[source_file]["records"])
        for child, source_file in SOURCE_FILE_BY_CHILD.items()
    }

    order_ids = orders.select("order_id").agg(
        F.count(F.lit(1)).alias("rows"), F.countDistinct("order_id").alias("distinct_order_ids"),
        F.sum(F.when(F.col("order_id").isNull(), 1).otherwise(0)).alias("null_order_ids"),
    ).first()

    child_reports: dict[str, dict[str, Any]] = {}
    flats: dict[str, DataFrame] = {}
    for child_name, field, key in (
        ("items", "items", "item.order_item_id"),
        ("payments", "payments", "payment.payment_sequential"),
        ("reviews", "reviews", "review.review_id"),
    ):
        raw_arrays = orders.select(
            array_size(field).alias("array_size"),
            F.col(field).isNull().alias("array_is_null"),
        )
        array_stats = raw_arrays.agg(
            F.coalesce(F.sum("array_size"), F.lit(0)).alias("array_elements"),
            F.sum(F.when(F.col("array_size") == 0, 1).otherwise(0)).alias("orders_empty_or_null"),
            F.sum(F.when(F.col("array_is_null"), 1).otherwise(0)).alias("orders_null_array"),
        ).first()
        alias = child_name[:-1] if child_name.endswith("s") else child_name
        flat = child_rows(orders, field, alias)
        flats[child_name] = flat
        null_element_count = orders.select(
            F.posexplode_outer(F.col(field)).alias("child_position", "child"),
        ).where(F.col("child_position").isNotNull() & F.col("child").isNull()).count()
        duplicate_report = duplicate_key_summary(flat, key)
        child_reports[child_name] = {
            "expected_source_csv_rows": expected_children[child_name],
            "array_element_count": int(array_stats["array_elements"] or 0),
            "non_null_child_struct_count": int(flat.count()),
            "orders_with_null_or_empty_array": int(array_stats["orders_empty_or_null"] or 0),
            "orders_with_null_array": int(array_stats["orders_null_array"] or 0),
            "null_child_slots": int(null_element_count),
            **duplicate_report,
        }

    items = flats["items"]
    payments = flats["payments"]
    item_amount_fields = ("price", "freight_value")
    item_nulls = items.agg(*[
        F.sum(F.when(F.col(f"item.{name}").isNull(), 1).otherwise(0)).alias(name)
        for name in item_amount_fields
    ]).first().asDict()
    payment_nulls = payments.where(F.col("payment.payment_value").isNull()).count()

    array_ledger = orders.select(
        "order_id",
        array_cents_total("items", "price").alias("array_item_price_cents"),
        array_cents_total("items", "freight_value").alias("array_freight_cents"),
        array_cents_total("payments", "payment_value").alias("array_payment_cents"),
    )
    item_ledger = items.groupBy("order_id").agg(
        F.sum(cents_expr(F.col("item"), "price")).alias("flat_item_price_cents"),
        F.sum(cents_expr(F.col("item"), "freight_value")).alias("flat_freight_cents"),
    )
    payment_ledger = payments.groupBy("order_id").agg(
        F.sum(cents_expr(F.col("payment"), "payment_value")).alias("flat_payment_cents"),
    )
    joined = (
        array_ledger.join(item_ledger, on="order_id", how="left")
        .join(payment_ledger, on="order_id", how="left")
        .select(
            "order_id", "array_item_price_cents", "array_freight_cents", "array_payment_cents",
            F.coalesce("flat_item_price_cents", F.lit(0)).alias("flat_item_price_cents"),
            F.coalesce("flat_freight_cents", F.lit(0)).alias("flat_freight_cents"),
            F.coalesce("flat_payment_cents", F.lit(0)).alias("flat_payment_cents"),
        )
    )
    comparison = joined.agg(
        F.count(F.lit(1)).alias("joined_rows"), F.countDistinct("order_id").alias("distinct_order_ids"),
        F.sum(F.when(F.col("array_item_price_cents") != F.col("flat_item_price_cents"), 1).otherwise(0)).alias("price_mismatch_orders"),
        F.sum(F.when(F.col("array_freight_cents") != F.col("flat_freight_cents"), 1).otherwise(0)).alias("freight_mismatch_orders"),
        F.sum(F.when(F.col("array_payment_cents") != F.col("flat_payment_cents"), 1).otherwise(0)).alias("payment_mismatch_orders"),
        *[
            F.coalesce(F.sum(F.col(name)), F.lit(0)).alias(name)
            for name in (
                "array_item_price_cents", "flat_item_price_cents", "array_freight_cents",
                "flat_freight_cents", "array_payment_cents", "flat_payment_cents",
            )
        ],
    ).first().asDict()

    item_key_report = child_reports["items"]
    payment_key_report = child_reports["payments"]
    conservation = {
        "orders_left_join_count_equals_source": int(comparison["joined_rows"] or 0) == int(order_ids["rows"] or 0),
        "joined_order_ids_unique": int(comparison["joined_rows"] or 0) == int(comparison["distinct_order_ids"] or 0),
        "item_price_per_order_conserved": int(comparison["price_mismatch_orders"] or 0) == 0,
        "item_freight_per_order_conserved": int(comparison["freight_mismatch_orders"] or 0) == 0,
        "payment_per_order_conserved": int(comparison["payment_mismatch_orders"] or 0) == 0,
        "item_price_total_conserved": int(comparison["array_item_price_cents"] or 0) == int(comparison["flat_item_price_cents"] or 0),
        "item_freight_total_conserved": int(comparison["array_freight_cents"] or 0) == int(comparison["flat_freight_cents"] or 0),
        "payment_total_conserved": int(comparison["array_payment_cents"] or 0) == int(comparison["flat_payment_cents"] or 0),
    }
    conservation_detail = {
        key: int(value or 0)
        for key, value in comparison.items()
    }
    conservation_detail.update({
        "item_price_null_values": int(item_nulls["price"] or 0),
        "item_freight_null_values": int(item_nulls["freight_value"] or 0),
        "payment_value_null_rows": int(payment_nulls),
        "item_key_integrity_pass": item_key_report["duplicate_groups"] == 0 and item_key_report["null_key_rows"] == 0,
        "payment_key_integrity_pass": payment_key_report["duplicate_groups"] == 0 and payment_key_report["null_key_rows"] == 0,
    })
    return {
        "order_id_rows": int(order_ids["rows"] or 0),
        "distinct_order_ids": int(order_ids["distinct_order_ids"] or 0),
        "null_order_ids": int(order_ids["null_order_ids"] or 0),
        "child_arrays": child_reports,
        "amounts_and_cardinality": conservation_detail,
        "conservation_checks": conservation,
    }


def audit_database(mongo_uri: str, database_name: str, expected_run_id: str | None) -> dict[str, Any]:
    from pymongo.errors import ServerSelectionTimeoutError

    with MongoClient(mongo_uri, serverSelectionTimeoutMS=4_000, connectTimeoutMS=4_000) as client:
        client.admin.command("ping")
        database = client[database_name]
        pointer, manifest = registry_snapshot(database, expected_run_id)
        lineage = source_lineage(pointer)
        expected_counts = pointer["output_collection_counts"]

        pymongo_counts: dict[str, Any] = {}
        for collection in RAW_COLLECTIONS:
            total = int(database[collection].count_documents({}))
            matching = int(database[collection].count_documents({
                "source_run_id": pointer["run_id"], "data_version": pointer["data_version"],
            }))
            pymongo_counts[collection] = {
                "expected_registry_count": int(expected_counts[collection]),
                "total_documents": total,
                "documents_matching_active_run_version": matching,
                "pass": total == matching == int(expected_counts[collection]),
            }

        # Do not enable Spark event logging or configure a Spark Mongo write URI.
        os.environ["SPARK_EVENTLOG_ENABLED"] = "false"
        configure_java_runtime()
        spark = (
            SparkSession.builder.master("local[2]")
            .appName("v6-ch2-read-only-mongo-spark-audit")
            .config("spark.jars.packages", MONGO_CONNECTOR)
            .config("spark.mongodb.read.connection.uri", mongo_uri)
            .config("spark.sql.session.timeZone", "UTC")
            .config("spark.sql.shuffle.partitions", "4")
            .config("spark.driver.memory", "4g")
            .config("spark.ui.enabled", "false")
            .getOrCreate()
        )
        try:
            spark.sparkContext.setLogLevel("ERROR")
            spark_version = spark.version
            spark_counts: dict[str, Any] = {}
            frames: dict[str, DataFrame] = {}
            for collection in RAW_COLLECTIONS:
                frame = read_collection(spark, database_name, collection).cache()
                frames[collection] = frame
                required = {"source_run_id", "data_version"}
                if collection == "orders":
                    required |= {"order_id", "items", "payments", "reviews"}
                elif collection == "products":
                    required.add("product_id")
                elif collection == "sellers":
                    required.add("seller_id")
                elif collection == "geo_zip":
                    required.add("zip_code_prefix")
                absent = sorted(required - set(frame.columns))
                if absent:
                    raise ValueError(f"Spark schema for {collection} is missing columns: {absent}")
                total = int(frame.count())
                matching = int(frame.where(
                    (F.col("source_run_id") == F.lit(pointer["run_id"]))
                    & (F.col("data_version") == F.lit(pointer["data_version"]))
                ).count())
                spark_counts[collection] = {
                    "expected_registry_count": int(expected_counts[collection]),
                    "total_documents": total,
                    "documents_matching_active_run_version": matching,
                    "pass": total == matching == int(expected_counts[collection]),
                }

            order_ids = frames["orders"].where(
                (F.col("source_run_id") == F.lit(pointer["run_id"]))
                & (F.col("data_version") == F.lit(pointer["data_version"]))
            )
            child_audit = audit_children_and_amounts(order_ids, manifest)

            key_uniqueness: dict[str, Any] = {}
            for collection, key in (("products", "product_id"), ("sellers", "seller_id"), ("geo_zip", "zip_code_prefix")):
                frame = frames[collection].where(
                    (F.col("source_run_id") == F.lit(pointer["run_id"]))
                    & (F.col("data_version") == F.lit(pointer["data_version"]))
                )
                stats = frame.agg(
                    F.count(F.lit(1)).alias("rows"),
                    F.countDistinct(key).alias("distinct_keys"),
                    F.sum(F.when(F.col(key).isNull(), 1).otherwise(0)).alias("null_keys"),
                ).first()
                key_uniqueness[collection] = {
                    "key": key,
                    "rows": int(stats["rows"] or 0),
                    "distinct_keys": int(stats["distinct_keys"] or 0),
                    "null_keys": int(stats["null_keys"] or 0),
                    "pass": int(stats["rows"] or 0) == int(stats["distinct_keys"] or 0) and int(stats["null_keys"] or 0) == 0,
                }

            pointer_after, manifest_after = registry_snapshot(database, expected_run_id)
            stable = (
                pointer_state(pointer_after) == pointer_state(pointer)
                and manifest_after.get("source_manifest_sha256") == manifest.get("source_manifest_sha256")
                and manifest_after.get("approval_status") == manifest.get("approval_status")
            )
            checks = {
                "source_manifest_pair_valid": True,
                "approved_ready_source_and_no_writer_lock": True,
                "registry_unchanged_during_audit": stable,
                "pymongo_raw_collection_counts_and_lineage": all(item["pass"] for item in pymongo_counts.values()),
                "spark_raw_collection_counts_and_lineage": all(item["pass"] for item in spark_counts.values()),
                "orders_have_unique_non_null_ids": (
                    child_audit["order_id_rows"] == child_audit["distinct_order_ids"]
                    and child_audit["null_order_ids"] == 0
                ),
                "source_child_array_cardinality_matches_csv_manifest": all(
                    child_audit["child_arrays"][child]["array_element_count"] == child_audit["child_arrays"][child]["expected_source_csv_rows"]
                    and child_audit["child_arrays"][child]["non_null_child_struct_count"] == child_audit["child_arrays"][child]["expected_source_csv_rows"]
                    and child_audit["child_arrays"][child]["null_child_slots"] == 0
                    for child in SOURCE_FILE_BY_CHILD
                ),
                "child_structs_and_keys_valid": all(
                    child_audit["child_arrays"][child]["null_child_slots"] == 0
                    and child_audit["child_arrays"][child]["duplicate_groups"] == 0
                    and child_audit["child_arrays"][child]["null_key_rows"] == 0
                    for child in ("items", "payments")
                ),
                "separate_catalog_keys_unique": all(item["pass"] for item in key_uniqueness.values()),
                "amount_conservation": all(child_audit["conservation_checks"].values()),
                "non_null_item_payment_amounts": (
                    child_audit["amounts_and_cardinality"]["item_price_null_values"] == 0
                    and child_audit["amounts_and_cardinality"]["item_freight_null_values"] == 0
                    and child_audit["amounts_and_cardinality"]["payment_value_null_rows"] == 0
                ),
            }
            passed = all(checks.values())
            return {
                "status": "PASS" if passed else "FAIL",
                "source_lineage": lineage,
                "source_manifest_sha256": pointer["source_manifest_sha256"],
                "source_manifest_file_counts": {
                    name: int(value["records"]) for name, value in manifest["source_files"].items()
                },
                "registry": pointer_state(pointer),
                "pymongo_collection_counts": pymongo_counts,
                "spark_collection_counts": spark_counts,
                "child_array_audit": child_audit,
                "catalog_key_uniqueness": key_uniqueness,
                "checks": checks,
                "runtime": {
                    "spark_version": spark_version,
                    "pyspark_version": importlib.metadata.version("pyspark"),
                    "pymongo_version": importlib.metadata.version("pymongo"),
                    "connector_coordinate": MONGO_CONNECTOR,
                    "spark_sql_timezone": spark.conf.get("spark.sql.session.timeZone"),
                },
            }
        finally:
            spark.stop()


def report_markdown(payload: dict[str, Any]) -> str:
    lineage = payload.get("source_lineage") or {}
    lines = [
        "# V6 Chapter 2 · Read-only MongoDB → Spark audit",
        "",
        f"**Status:** `{payload['status']}`",
        "",
        "## Scope and safety",
        "",
        "Read-only audit of the approved Olist registry/manifest and the five raw Mongo collections using PyMongo and the MongoDB Spark Connector. The runner issues no MongoDB insert, update, delete, DDL, or publish operation. Spark event logging is disabled.",
        "",
        "## Source lineage",
        "",
        f"- Source run: `{lineage.get('source_run_id', 'unavailable')}`",
        f"- Data version: `{lineage.get('source_data_version', 'unavailable')}`",
        f"- Manifest SHA-256: `{lineage.get('source_manifest_sha256', 'unavailable')}`",
        f"- Scope/stage/approval: `{lineage.get('source_scope', 'unavailable')}` / `{lineage.get('source_stage_status', 'unavailable')}` / `{lineage.get('source_approval_status', 'unavailable')}`",
        f"- Repair run: `{lineage.get('repair_run_id', 'not present')}`",
        "",
    ]
    if payload.get("blocker"):
        lines += ["## Blocker", "", f"`{payload['blocker']['type']}: {payload['blocker']['message']}`", ""]
    if payload.get("checks"):
        lines += ["## Gate results", "", "| Check | Result |", "|---|---:|"]
        lines.extend(f"| `{name}` | {'PASS' if passed else 'FAIL'} |" for name, passed in payload["checks"].items())
        lines += ["", "## Raw collection counts", "", "| Collection | Expected | PyMongo total/current | Spark total/current | Result |", "|---|---:|---:|---:|---:|"]
        for collection in RAW_COLLECTIONS:
            mongo = payload["pymongo_collection_counts"][collection]
            spark = payload["spark_collection_counts"][collection]
            lines.append(
                f"| `{collection}` | {mongo['expected_registry_count']:,} | "
                f"{mongo['total_documents']:,}/{mongo['documents_matching_active_run_version']:,} | "
                f"{spark['total_documents']:,}/{spark['documents_matching_active_run_version']:,} | "
                f"{'PASS' if mongo['pass'] and spark['pass'] else 'FAIL'} |"
            )
        lines += ["", "## Child-array checks", "", "| Array | CSV rows | Array elements | Non-null structs | Duplicate key groups | Null keys | Result |", "|---|---:|---:|---:|---:|---:|---:|"]
        for child in ("items", "payments", "reviews"):
            item = payload["child_array_audit"]["child_arrays"][child]
            lines.append(
                f"| `{child}` | {item['expected_source_csv_rows']:,} | {item['array_element_count']:,} | "
                f"{item['non_null_child_struct_count']:,} | {item['duplicate_groups']:,} | {item['null_key_rows']:,} | "
                f"{'PASS' if item['array_element_count'] == item['expected_source_csv_rows'] else 'FAIL'} |"
            )
        amounts = payload["child_array_audit"]["amounts_and_cardinality"]
        lines += [
            "", "## Amount conservation (BRL centavos)", "",
            f"- Item price: array `{amounts.get('array_item_price_cents', '—')}` vs exploded/grouped `{amounts.get('flat_item_price_cents', '—')}`.",
            f"- Freight: array `{amounts.get('array_freight_cents', '—')}` vs exploded/grouped `{amounts.get('flat_freight_cents', '—')}`.",
            f"- Payment: array `{amounts.get('array_payment_cents', '—')}` vs exploded/grouped `{amounts.get('flat_payment_cents', '—')}`.",
            "- Item price + freight is compared with payment only as an anomaly; it is not a conservation invariant because source payment mismatches are retained.",
            "",
        ]
    lines += [
        "## Interpretation",
        "",
        "This audit validates raw Mongo→Spark read fidelity, registered provenance/counts, child-array shape, child keys, and order-level amount conservation. It does not mutate or repair source data and does not claim that payment totals must equal item price plus freight.",
        "",
    ]
    return "\n".join(lines)


def write_artifacts(output: Path, payload: dict[str, Any], started_at: str) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError(f"Use a fresh audit output directory: {output}")
    script_path = Path(__file__).resolve()
    payload["audit_id"] = "v6-ch2-mongo-spark-readonly-v1"
    payload["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload["started_at_utc"] = started_at
    payload["runner"] = str(script_path.relative_to(ROOT))
    payload["runner_sha256"] = sha_file(script_path)
    report = report_markdown(payload)
    with TemporaryDirectory(prefix=f".{output.name}-", dir=output.parent) as temporary:
        stage = Path(temporary) / "artifact"
        stage.mkdir()
        json_path = stage / "audit.json"
        report_path = stage / "report.md"
        json_path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
        report_path.write_text(report, encoding="utf-8")
        manifest = {
            "artifact_id": payload["audit_id"],
            "status": payload["status"],
            "source_lineage": payload.get("source_lineage"),
            "source_manifest_sha256": payload.get("source_manifest_sha256"),
            "generated_at_utc": payload["generated_at_utc"],
            "runner": payload["runner"],
            "runner_sha256": payload["runner_sha256"],
            "artifact_sha256": {"audit.json": sha_file(json_path), "report.md": sha_file(report_path)},
            "read_only": True,
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        stage.rename(output)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mongo-uri", default=os.getenv("MONGO_URI"), help="Read-only Olist MONGO_URI; never use the publisher/admin URI.")
    parser.add_argument("--database", default=os.getenv("MONGO_DATABASE", "olist"))
    parser.add_argument("--source-run-id", default=None, help="Optionally pin the exact active source run.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    if not args.mongo_uri:
        parser.error("Set MONGO_URI to the read-only analytics principal before running.")
    if args.output_dir.exists():
        parser.error(f"Output path already exists; choose a new versioned path: {args.output_dir}")

    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        payload = audit_database(args.mongo_uri, args.database, args.source_run_id)
        exit_code = 0 if payload["status"] == "PASS" else 1
    except (PyMongoError, OSError) as exc:
        payload = {
            "status": "BLOCKED_RUNTIME_ACCESS",
            "checks": {},
            "blocker": {"type": type(exc).__name__, "message": safe_error(exc)},
            "scope": "Mongo connection was attempted with MONGO_URI; no Mongo write or Spark read was completed.",
        }
        exit_code = 2
    except Exception as exc:  # Capture validation/Spark failures in the versioned artifact.
        payload = {
            "status": "BLOCKED_OR_FAILED",
            "checks": {},
            "blocker": {"type": type(exc).__name__, "message": safe_error(exc)},
            "scope": "Audit stopped at the reported read-only validation stage; no Mongo write operation is defined by this runner.",
        }
        exit_code = 2
    write_artifacts(args.output_dir, payload, started_at)
    print(f"Chapter 2 Mongo→Spark audit: {payload['status']} → {args.output_dir}")
    if payload.get("blocker"):
        print(f"Blocker: {payload['blocker']['type']}: {payload['blocker']['message']}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
