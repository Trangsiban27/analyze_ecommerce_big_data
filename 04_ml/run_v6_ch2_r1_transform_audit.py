"""Read-only full-snapshot audit of V6 R1 transformations on approved Olist raw data.

This runner invokes the current transformation functions from 02_spark/repair.py,
but never calls run_repair and never opens a MongoDB write path.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

from pymongo import MongoClient
from pyspark.sql import DataFrame, SparkSession, functions as F

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "api") not in sys.path:
    sys.path.insert(0, str(ROOT / "api"))
if str(ROOT / "02_spark") not in sys.path:
    sys.path.insert(0, str(ROOT / "02_spark"))

from app.source_manifest_contract import validate_source_manifest_pair  # noqa: E402
from repair import (  # noqa: E402
    annotate_geography_match,
    compute_missing_zip_fallback_stats,
    repair_geolocation,
    repair_orders,
    repair_products,
    repair_sellers,
)
from spark_session import MONGO_CONNECTOR, configure_java_runtime  # noqa: E402

DATABASE = "olist"
COLLECTIONS = ("orders", "products", "sellers", "geolocation_raw")
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-ch2-r1-transform-audit-20261218-v4"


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
    result: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.removeprefix("export ").strip()] = value.strip().strip("\"'")
    return result


def verify_source(uri: str) -> tuple[dict[str, Any], dict[str, Any]]:
    with MongoClient(uri, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000) as client:
        client.admin.command("ping")
        status = client.admin.command("connectionStatus", showPrivileges=False)["authInfo"]
        users = status.get("authenticatedUsers", [])
        if not any(user.get("user") == "analytics_service" and user.get("db") == DATABASE for user in users):
            raise PermissionError("Read-only audit requires the scoped analytics_service Mongo identity.")
        database = client[DATABASE]
        pointer = database["source_manifest_registry"].find_one({"_id": "olist"})
        if not isinstance(pointer, dict) or (
            pointer.get("status") != "READY"
            or pointer.get("scope") != "RAW_DATASET"
            or pointer.get("stage_status") != "REPAIRED"
            or pointer.get("approval_status") != "APPROVED"
            or pointer.get("writer_lock_owner")
        ):
            raise ValueError("Expected an unlocked, READY/APPROVED/REPAIRED Olist source.")
        manifest = database["source_manifests"].find_one({"_id": pointer["run_id"]})
        error = validate_source_manifest_pair(pointer, manifest, pointer.get("source_manifest_sha256"))
        if error:
            raise ValueError(f"Source manifest validation failed: {error}")
        if manifest.get("approval_status") != "APPROVED":
            raise ValueError("The approved source manifest is not approved.")
        counts = pointer.get("output_collection_counts", {})
        for name in COLLECTIONS:
            expected = counts.get(name)
            total = database[name].count_documents({})
            matching = database[name].count_documents({"source_run_id": pointer["run_id"], "data_version": pointer["data_version"]})
            if type(expected) is not int or total != expected or matching != total:
                raise ValueError(f"Raw collection {name} count/provenance does not match the registry.")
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
            "registry_status": pointer["status"],
            "registry_stage_status": pointer["stage_status"],
            "registry_approval_status": pointer["approval_status"],
            "writer_lock_present": bool(pointer.get("writer_lock_owner")),
            "run_id": pointer["run_id"],
            "data_version": pointer["data_version"],
            "source_manifest_sha256": pointer["source_manifest_sha256"],
            "repair_run_id": pointer.get("repair_run_id"),
            "raw_collection_counts": counts,
        }
        return snapshot, {"lineage": lineage, "manifest": manifest}


def read_collection(spark: SparkSession, name: str) -> DataFrame:
    return (
        spark.read.format("mongodb")
        .option("database", DATABASE)
        .option("collection", name)
        .option("sampleSize", "20000")
        .option("partitioner", "com.mongodb.spark.sql.connector.read.partitioner.SinglePartitionPartitioner")
        .load()
    )


def source_frame(spark: SparkSession, name: str, snapshot: dict[str, Any]) -> DataFrame:
    frame = read_collection(spark, name)
    if not {"source_run_id", "data_version"}.issubset(frame.columns):
        raise ValueError(f"Spark frame {name} is missing provenance columns.")
    current = frame.where(
        (F.col("source_run_id") == snapshot["run_id"])
        & (F.col("data_version") == snapshot["data_version"])
    )
    actual = current.count()
    expected = snapshot["raw_collection_counts"][name]
    if actual != expected:
        raise ValueError(f"Spark read count for {name} is {actual}, expected {expected}.")
    return current


def row_count(frame: DataFrame) -> int:
    return int(frame.count())


def unique_key(frame: DataFrame, key: str) -> dict[str, int]:
    stats = frame.agg(
        F.count(F.lit(1)).alias("rows"),
        F.countDistinct(key).alias("distinct"),
        F.sum(F.when(F.col(key).isNull(), 1).otherwise(0)).alias("nulls"),
    ).first()
    return {"rows": int(stats["rows"] or 0), "distinct": int(stats["distinct"] or 0), "nulls": int(stats["nulls"] or 0)}


def difference_count(left: DataFrame, right: DataFrame) -> int:
    if set(left.columns) != set(right.columns):
        raise ValueError("Cannot compare frames with different output columns.")
    columns = sorted(left.columns)
    return int(left.select(*columns).exceptAll(right.select(*columns)).count()) + int(
        right.select(*columns).exceptAll(left.select(*columns)).count()
    )


def order_quality(frame: DataFrame) -> dict[str, int]:
    row = frame.agg(
        F.sum(F.when(F.col("flags.delivered_customer_missing"), 1).otherwise(0)).alias("missing_delivery"),
        F.sum(F.when(F.col("flags.timestamp_order_issue"), 1).otherwise(0)).alias("timestamp_issue"),
        F.sum(F.when(F.col("flags.multiple_reviews"), 1).otherwise(0)).alias("multiple_reviews"),
        F.sum(F.when(F.col("flags.shared_review_id"), 1).otherwise(0)).alias("shared_review_id"),
        F.sum(F.when(F.col("flags.payment_mismatch"), 1).otherwise(0)).alias("payment_mismatch"),
        F.sum(F.when(F.col("delivery_calendar.source_timezone_attestation") == "BLOCKED_REFERENCE", 1).otherwise(0)).alias("timezone_blocked_rows"),
        F.sum(F.when(F.col("delivery_calendar.is_late") == F.lit(True), 1).otherwise(0)).alias("late_brazil_calendar"),
    ).first()
    return {key: int(row[key] or 0) for key in row.asDict()}


def geography_tiers(frame: DataFrame, field: str) -> dict[str, int]:
    return {
        row["tier"]: int(row["count"])
        for row in frame.groupBy(F.col(f"{field}.match_tier").alias("tier")).count().collect()
    }


def run(uri: str, output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite immutable evidence: {output_dir}")
    snapshot_before, detail = verify_source(uri)
    lineage = detail["lineage"]

    configure_java_runtime()
    spark = (
        SparkSession.builder.master("local[*]")
        .appName("v6-ch2-r1-readonly-transform-audit")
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
        orders_raw = source_frame(spark, "orders", snapshot_before)
        products_raw = source_frame(spark, "products", snapshot_before)
        sellers_raw = source_frame(spark, "sellers", snapshot_before)
        geo_raw = source_frame(spark, "geolocation_raw", snapshot_before)

        clean_orders, order_logs, order_city_changes = repair_orders(orders_raw)
        clean_products, product_logs = repair_products(products_raw)
        clean_sellers, seller_city_changes = repair_sellers(sellers_raw)
        clean_geo_zip, clean_geo_city, geo_logs, zip_city_changes, geo_rows_changed = repair_geolocation(geo_raw)

        orders_geo, customer_tiers = annotate_geography_match(
            clean_orders, clean_geo_zip, clean_geo_city,
            zip_prefix_col="customer.zip_code_prefix", city_col="customer.city",
            state_col="customer.state", output_col="customer_geography",
        )
        sellers_geo, seller_tiers = annotate_geography_match(
            clean_sellers, clean_geo_zip, clean_geo_city,
            zip_prefix_col="zip_code_prefix", city_col="city", state_col="state",
            output_col="seller_geography",
        )

        counts = {
            "clean_orders": row_count(orders_geo),
            "clean_products": row_count(clean_products),
            "clean_sellers": row_count(sellers_geo),
            "clean_geo_zip": row_count(clean_geo_zip),
            "clean_geo_city": row_count(clean_geo_city),
            "repair_log_entries": len(order_logs) + len(product_logs) + len(geo_logs) + 3,
        }
        keys = {
            "clean_orders.order_id": unique_key(orders_geo, "order_id"),
            "clean_products.product_id": unique_key(clean_products, "product_id"),
            "clean_sellers.seller_id": unique_key(sellers_geo, "seller_id"),
            "clean_geo_zip.zip_code_prefix": unique_key(clean_geo_zip, "zip_code_prefix"),
            "clean_geo_city._id": unique_key(clean_geo_city, "_id"),
        }
        quality = order_quality(orders_geo)
        fallback = compute_missing_zip_fallback_stats(orders_geo, sellers_geo, clean_geo_zip, clean_geo_city)

        # Verify the actual current implementation is stable on repeat application.
        orders_again, _, _ = repair_orders(orders_geo)
        products_again, _ = repair_products(clean_products)
        sellers_again, _ = repair_sellers(sellers_geo)
        orders_geo_again, _ = annotate_geography_match(
            orders_again, clean_geo_zip, clean_geo_city,
            zip_prefix_col="customer.zip_code_prefix", city_col="customer.city",
            state_col="customer.state", output_col="customer_geography",
        )
        sellers_geo_again, _ = annotate_geography_match(
            sellers_again, clean_geo_zip, clean_geo_city,
            zip_prefix_col="zip_code_prefix", city_col="city", state_col="state",
            output_col="seller_geography",
        )
        idempotency = {
            "clean_orders": difference_count(orders_geo, orders_geo_again),
            "clean_products": difference_count(clean_products, products_again),
            "clean_sellers": difference_count(sellers_geo, sellers_geo_again),
        }

        current_orders = orders_raw.count()
        source_review_count = orders_raw.agg(
            F.sum(F.size(F.coalesce(F.col("reviews"), F.array().cast(orders_raw.schema["reviews"].dataType)))).alias("n")
        ).first()["n"] or 0
        clean_review_count = orders_geo.agg(
            F.sum(F.size(F.coalesce(F.col("reviews"), F.array().cast(orders_geo.schema["reviews"].dataType)))).alias("n")
        ).first()["n"] or 0
        review_array_differences = difference_count(
            orders_raw.select("order_id", "reviews"), orders_geo.select("order_id", "reviews")
        )
        snapshot_after, _ = verify_source(uri)
        if snapshot_after != snapshot_before:
            raise ValueError("Registry/source lineage changed during the read-only transformation audit.")

        checks = {
            "approved_registry_stable": True,
            "mongo_and_spark_source_counts_match": True,
            "order_rows_preserved": counts["clean_orders"] == current_orders,
            "unique_non_null_output_keys": all(value["rows"] == value["distinct"] and value["nulls"] == 0 for value in keys.values()),
            "r1_repeat_application_identical": all(value == 0 for value in idempotency.values()),
            "all_customer_and_seller_geography_tiers_accounted": sum(customer_tiers.values()) == counts["clean_orders"] and sum(seller_tiers.values()) == counts["clean_sellers"],
            "review_arrays_retained": int(source_review_count) == int(clean_review_count) and review_array_differences == 0,
        }
        rule_log = [
            {key: (value.isoformat() if hasattr(value, "isoformat") else value) for key, value in entry.items()}
            for entry in [*order_logs, *product_logs, *geo_logs]
        ] + [
            {"rule_id": "R1.13", "v6_spec_rule": "V6 R1.9", "affected": fallback["total_missing"], "action": "robust_zip_median_mad_and_dedup_sensitivity"},
            {"rule_id": "R1.14", "v6_spec_rule": "V6 R1.12", "affected": order_city_changes + seller_city_changes + zip_city_changes + geo_rows_changed, "action": "normalize_city_names_with_fixed_rule"},
            {"rule_id": "R1.16", "v6_spec_rule": "V6 R1.10", "affected": sum(v for k, v in customer_tiers.items() if k != "ZIP_EXACT") + sum(v for k, v in seller_tiers.items() if k != "ZIP_EXACT"), "action": "attach_zip_city_match_tier_and_uncertainty"},
        ]
        result = {
            "artifact_id": "v6-ch2-r1-readonly-full-snapshot-transform-audit-v3",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "status": "PASS" if all(checks.values()) else "FAIL",
            "read_only": True,
            "mongo_write_attempted": False,
            "transformation_only": True,
            "not_a_deployable_generation": True,
            "source_lineage": lineage,
            "registry_snapshot": snapshot_before,
            "repair_code_sha256": sha_file(ROOT / "02_spark/repair.py"),
            "counts": counts,
            "output_unique_key_checks": keys,
            "rule_log": rule_log,
            "order_quality_summary": quality,
            "customer_geography_match_tiers": customer_tiers,
            "seller_geography_match_tiers": seller_tiers,
            "missing_zip_fallback_summary": fallback,
            "normalization_counts": {
                "customer_city_changed": order_city_changes,
                "seller_city_changed": seller_city_changes,
                "zip_mode_city_changed": zip_city_changes,
                "geolocation_city_rows_changed": geo_rows_changed,
            },
            "repeat_application_differences": idempotency,
            "checks": checks,
            "limitations": [
                "The output frames were not written to MongoDB or promoted to the approved registry.",
                "The approved clean collections remain the prior generation; this audit does not replace them.",
                "Olist source timezone attestation remains BLOCKED_REFERENCE; delivery timestamp interpretation is still an assumption.",
            ],
        }
        if not checks["review_arrays_retained"]:
            result["checks"]["review_arrays_retained"] = False
        return result
    finally:
        spark.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    env = read_env(ROOT / ".env")
    uri = env.get("MONGO_URI")
    if not uri:
        parser.error("MONGO_URI read-only analytics principal is missing from .env")
    try:
        result = run(uri, args.output_dir)
        args.output_dir.mkdir(parents=True)
        (args.output_dir / "audit.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        report = [
            "# V6 Chapter 2 · Read-only full-snapshot R1 transformation audit",
            "",
            f"**Status:** `{result['status']}`",
            "",
            "This run applied the current deterministic R1 transformation functions to the full approved Mongo raw snapshot through PySpark. It is transformation evidence only: it never calls the Mongo repair publisher, never writes MongoDB, and does not create a deployable or promoted generation.",
            "",
            "## Scope and lineage",
            "",
            f"- Source run: `{result['source_lineage']['source_run_id']}`",
            f"- Data version: `{result['source_lineage']['source_data_version']}`",
            f"- Manifest SHA-256: `{result['source_lineage']['source_manifest_sha256']}`",
            f"- Repair code SHA-256: `{result['repair_code_sha256']}`",
            "- Mongo writes attempted: `false`",
            "",
            "## Transformed row counts",
            "",
            "| Output frame | Rows |",
            "|---|---:|",
            *[f"| `{name}` | {count:,} |" for name, count in result["counts"].items()],
            "",
            "## Checks",
            "",
            *[f"- `{name}`: **{'PASS' if passed else 'FAIL'}**" for name, passed in result["checks"].items()],
            "",
            "## Crosswalk and affected rows",
            "",
            "| Implementation rule | V6 spec rule | Affected rows | Action |",
            "|---|---|---:|---|",
            *[f"| `{entry['rule_id']}` | `{entry.get('v6_spec_rule', 'UNMAPPED')}` | {int(entry.get('affected', 0)):,} | `{entry.get('action', '')}` |" for entry in result["rule_log"]],
            "",
            "## Quality and geography summary",
            "",
            f"- Timestamp-issue orders: {result['order_quality_summary']['timestamp_issue']:,}; multiple-review orders: {result['order_quality_summary']['multiple_reviews']:,}; shared-review orders: {result['order_quality_summary']['shared_review_id']:,}; payment-mismatch orders: {result['order_quality_summary']['payment_mismatch']:,}.",
            f"- Customer geography tiers: `{json.dumps(result['customer_geography_match_tiers'], sort_keys=True)}`.",
            f"- Seller geography tiers: `{json.dumps(result['seller_geography_match_tiers'], sort_keys=True)}`.",
            f"- ZIP fallback summary: `{json.dumps(result['missing_zip_fallback_summary'], sort_keys=True)}`.",
            "",
            "## Known limitation",
            "",
            *[f"- {line}" for line in result["limitations"]],
            "",
        ]
        (args.output_dir / "report.md").write_text("\n".join(report), encoding="utf-8")
        manifest = {
            "artifact_id": result["artifact_id"],
            "status": result["status"],
            "read_only": True,
            "source_lineage": result["source_lineage"],
            "runner": "04_ml/run_v6_ch2_r1_transform_audit.py",
            "runner_sha256": sha_file(Path(__file__)),
            "repair_code_sha256": result["repair_code_sha256"],
            "artifact_sha256": {name: sha_file(args.output_dir / name) for name in ("audit.json", "report.md")},
        }
        (args.output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"status": result["status"], "counts": result["counts"], "repeat_application_differences": result["repeat_application_differences"], "checks": result["checks"]}, ensure_ascii=False))
        return 0 if result["status"] == "PASS" else 2
    except Exception as exc:
        print(f"Read-only R1 audit failed: {type(exc).__name__}: {safe_error(exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
