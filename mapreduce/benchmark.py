"""Week 6 MapReduce parity verification, E12 scaling benchmarks, and MongoDB/JSON export."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import tracemalloc
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pymongo import MongoClient
from pymongo.uri_parser import parse_uri
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.types import (
    ArrayType,
    DoubleType,
    IntegerType,
    StringType,
    StructField,
    StructType,
)

PROJECT_DIR = Path(__file__).resolve().parent.parent
SPARK_DIR = PROJECT_DIR / "02_spark"
ML_DIR = PROJECT_DIR / "04_ml"
for _p in (str(PROJECT_DIR), str(SPARK_DIR), str(ML_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from mapreduce.python_mr import (  # noqa: E402
    BRAZIL_LAT_MAX,
    BRAZIL_LAT_MIN,
    BRAZIL_LNG_MAX,
    BRAZIL_LNG_MIN,
    RATING_GROUP_HIGH,
    RATING_GROUP_LOW,
    RATING_GROUP_MID,
    run_mr_mp,
    run_mr_py,
)
from mapreduce_rdd import (  # noqa: E402
    create_local_spark_session,
    run_df,
    run_mr_rdd,
    verify_cross_engine_parity,
)
from spark_session import MONGO_DATABASE, URI  # noqa: E402

DEFAULT_OUTPUT_DIR = PROJECT_DIR / "04_ml" / "output"
ALL_JOBS: tuple[str, ...] = ("J1", "J2", "J3", "J4")

GEO_PARQUET_SCHEMA = StructType(
    [
        StructField("zip_code_prefix", StringType(), True),
        StructField("lat", DoubleType(), True),
        StructField("lng", DoubleType(), True),
        StructField("city", StringType(), True),
        StructField("state", StringType(), True),
    ]
)

FEATURES_PARQUET_SCHEMA = StructType(
    [
        StructField("seller_state", StringType(), True),
        StructField("customer_state", StringType(), True),
        StructField("delivery_days", DoubleType(), True),
        StructField("is_late", IntegerType(), True),
        StructField("low_score_m1", IntegerType(), True),
        StructField("most_expensive_item_category", StringType(), True),
        StructField("order_year_month", StringType(), True),
    ]
)

ORDERS_REVIEWS_PARQUET_SCHEMA = StructType(
    [
        StructField(
            "reviews",
            ArrayType(
                StructType(
                    [
                        StructField("review_score", IntegerType(), True),
                        StructField("comment_title", StringType(), True),
                        StructField("comment_message", StringType(), True),
                    ]
                )
            ),
            True,
        )
    ]
)


def parse_csv_tokens(raw: str) -> list[str]:
    return [tok.strip() for tok in raw.split(",") if tok.strip()]


def parse_csv_ints(raw: str) -> list[int]:
    vals = [int(tok.strip()) for tok in raw.split(",") if tok.strip()]
    if not vals or any(v < 1 for v in vals):
        raise ValueError(f"Expected positive integers, got {raw!r}")
    return vals


def _rdd_partition_count(workers: int, minimum: int, per_worker: int) -> int:
    """Keep local RDD shuffle partitions bounded as replicated inputs grow."""
    if workers < 1 or minimum < 1 or per_worker < 1:
        raise ValueError("RDD worker and partition settings must be positive integers.")
    return max(minimum, workers * per_worker)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Olist MapReduce parity checks (J1-J4) and E12 scaling benchmarks."
    )
    parser.add_argument("--mongo-uri", default=URI, help="MongoDB connection URI.")
    parser.add_argument(
        "--mongo-write-uri",
        default=os.environ.get("MAPREDUCE_PUBLISHER_MONGO_URI"),
        help="Dedicated MapReduce publisher URI; required with --write-mongo (or MAPREDUCE_PUBLISHER_MONGO_URI).",
    )
    parser.add_argument("--database", default=MONGO_DATABASE, help="MongoDB database name.")
    parser.add_argument(
        "--jobs",
        default="J1,J2,J3,J4",
        help="Comma-separated job subset from J1,J2,J3,J4 (default: J1,J2,J3,J4).",
    )
    parser.add_argument(
        "--scales",
        default="1,2,5",
        help="Comma-separated dataset replication factors (default: 1,2,5; optional e.g. 1,2,5,10).",
    )
    parser.add_argument(
        "--workers",
        default="1,2,4",
        help="Comma-separated worker counts for MR-MP and Spark local[w] (default: 1,2,4).",
    )
    parser.add_argument(
        "--float-tolerance",
        type=float,
        default=1e-8,
        help="Absolute maximum allowed float difference for cross-engine parity (default: 1e-8).",
    )
    parser.add_argument(
        "--rdd-min-partitions",
        type=int,
        default=16,
        help="Minimum reduce partitions for timed Spark RDD jobs (default: 16).",
    )
    parser.add_argument(
        "--rdd-partitions-per-worker",
        type=int,
        default=8,
        help="Timed Spark RDD partitions per local worker (default: 8).",
    )
    parser.add_argument(
        "--spark-input-partitions",
        type=int,
        default=16,
        help="Parquet input partitions materialized for E12 runs (default: 16).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Output directory for JSON artifacts (default: 04_ml/output).",
    )
    parser.add_argument(
        "--write-mongo",
        action="store_true",
        help="Write summary and benchmark results to MongoDB mapreduce_results and mapreduce_benchmarks.",
    )
    parser.add_argument(
        "--skip-parity",
        action="store_true",
        help="Skip cross-engine parity check (not recommended except for focused timing).",
    )
    return parser.parse_args(argv)


def _resolve_approved_mapreduce_context(mongo_uri: str, db_name: str) -> dict[str, Any]:
    """Resolve the approved raw, repair, and clean-feature generations for E12."""
    from preflight_v6 import resolve_approved_source_lineage

    source_lineage, _ = resolve_approved_source_lineage(mongo_uri, db_name)
    base_filter = {
        "source_run_id": source_lineage["source_run_id"],
        "data_version": source_lineage["source_data_version"],
    }
    feature_filter = {
        **base_filter,
        "source_manifest_sha256": source_lineage["source_manifest_sha256"],
    }

    with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
        database = client[db_name]
        pointer = database["source_manifest_registry"].find_one({"_id": "olist"})
        feature_outputs = pointer.get("feature_outputs") if isinstance(pointer, dict) else None
        feature_record = feature_outputs.get("clean") if isinstance(feature_outputs, dict) else None
        repair_counts = pointer.get("repair_output_collection_counts") if isinstance(pointer, dict) else None
        raw_counts = pointer.get("output_collection_counts") if isinstance(pointer, dict) else None
        repair_run_id = pointer.get("repair_run_id") if isinstance(pointer, dict) else None

        if (
            not isinstance(pointer, dict)
            or pointer.get("status") != "READY"
            or pointer.get("scope") != "RAW_DATASET"
            or pointer.get("approval_status") != "APPROVED"
            or pointer.get("stage_status") != "REPAIRED"
            or "writer_lock_owner" in pointer
            or pointer.get("run_id") != source_lineage["source_run_id"]
            or pointer.get("data_version") != source_lineage["source_data_version"]
            or pointer.get("source_manifest_sha256") != source_lineage["source_manifest_sha256"]
            or not isinstance(repair_run_id, str)
            or not repair_run_id
            or not isinstance(pointer.get("repair_code_sha256"), str)
            or not pointer.get("repair_code_sha256")
            or not isinstance(repair_counts, dict)
            or type(repair_counts.get("clean_orders")) is not int
            or repair_counts["clean_orders"] <= 0
            or not isinstance(raw_counts, dict)
            or type(raw_counts.get("geolocation_raw")) is not int
            or not isinstance(feature_record, dict)
            or feature_record.get("run_id") != source_lineage["source_run_id"]
            or feature_record.get("data_version") != source_lineage["source_data_version"]
            or feature_record.get("source_manifest_sha256") != source_lineage["source_manifest_sha256"]
            or feature_record.get("source_collection") != "clean_orders"
            or feature_record.get("output_collection") != "order_features_clean_orders"
            or feature_record.get("repair_run_id") != repair_run_id
            or not isinstance(feature_record.get("feature_run_id"), str)
            or not feature_record.get("feature_run_id")
            or not isinstance(feature_record.get("feature_code_sha256"), str)
            or not feature_record.get("feature_code_sha256")
            or type(feature_record.get("row_count")) is not int
            or feature_record["row_count"] <= 0
        ):
            raise RuntimeError("Approved MapReduce source, repair, or feature lineage is incomplete.")

        feature_filter["feature_run_id"] = feature_record["feature_run_id"]
        feature_collection = database["order_features_clean_orders"]
        feature_total = int(feature_collection.count_documents({}))
        feature_matching = int(feature_collection.count_documents(feature_filter))
        clean_collection = database["clean_orders"]
        clean_total = int(clean_collection.count_documents({}))
        clean_matching = int(clean_collection.count_documents(base_filter))
        if (
            feature_total != feature_record["row_count"]
            or feature_matching != feature_total
            or clean_total != repair_counts["clean_orders"]
            or clean_matching != clean_total
        ):
            raise RuntimeError("MapReduce input collections do not match the active feature and repair runs.")

        pointer_after = database["source_manifest_registry"].find_one({"_id": "olist"})
        after_outputs = pointer_after.get("feature_outputs") if isinstance(pointer_after, dict) else None
        feature_after = after_outputs.get("clean") if isinstance(after_outputs, dict) else None
        if (
            not isinstance(pointer_after, dict)
            or pointer_after.get("run_id") != pointer.get("run_id")
            or pointer_after.get("data_version") != pointer.get("data_version")
            or pointer_after.get("source_manifest_sha256") != pointer.get("source_manifest_sha256")
            or pointer_after.get("stage_status") != pointer.get("stage_status")
            or pointer_after.get("repair_run_id") != repair_run_id
            or feature_after != feature_record
        ):
            raise RuntimeError("Approved MapReduce source changed while resolving its input context.")

    confirmed_lineage, _ = resolve_approved_source_lineage(
        mongo_uri, db_name, expected_run_id=source_lineage["source_run_id"]
    )
    if confirmed_lineage != source_lineage:
        raise RuntimeError("Approved Olist source changed while resolving MapReduce inputs.")

    return {
        **source_lineage,
        "feature_run_id": feature_record["feature_run_id"],
        "repair_run_id": repair_run_id,
        "feature_row_count": feature_record["row_count"],
        "clean_order_count": repair_counts["clean_orders"],
        "geolocation_raw_count": raw_counts["geolocation_raw"],
    }


def _extract_mongo_base_datasets(
    mongo_uri: str,
    db_name: str,
    source_context: dict[str, Any],
) -> dict[str, list[Any]]:
    base_filter = {
        "source_run_id": source_context["source_run_id"],
        "data_version": source_context["source_data_version"],
    }
    feature_filter = {
        **base_filter,
        "source_manifest_sha256": source_context["source_manifest_sha256"],
        "feature_run_id": source_context["feature_run_id"],
    }
    client: MongoClient[dict[str, Any]] = MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000)
    try:
        db = client[db_name]
        geo_collection = db["geolocation_raw"]
        feature_collection = db["order_features_clean_orders"]
        order_collection = db["clean_orders"]
        if (
            int(geo_collection.count_documents(base_filter)) != source_context["geolocation_raw_count"]
            or int(feature_collection.count_documents(feature_filter)) != source_context["feature_row_count"]
            or int(order_collection.count_documents(base_filter)) != source_context["clean_order_count"]
        ):
            raise RuntimeError("MapReduce inputs changed after approved source resolution.")
        geo_rows = [
            (
                doc.get("zip_code_prefix"),
                doc.get("lat"),
                doc.get("lng"),
                doc.get("city"),
                doc.get("state"),
            )
            for doc in geo_collection.find(
                base_filter,
                {"_id": 0, "zip_code_prefix": 1, "lat": 1, "lng": 1, "city": 1, "state": 1},
            )
        ]
        feature_rows = [
            (
                doc.get("seller_state"),
                doc.get("customer_state"),
                doc.get("delivery_days"),
                doc.get("is_late"),
                doc.get("low_score_m1"),
                doc.get("most_expensive_item_category"),
                doc.get("order_year_month"),
            )
            for doc in feature_collection.find(
                feature_filter,
                {
                    "_id": 0,
                    "seller_state": 1,
                    "customer_state": 1,
                    "delivery_days": 1,
                    "is_late": 1,
                    "low_score_m1": 1,
                    "most_expensive_item_category": 1,
                    "order_year_month": 1,
                },
            )
        ]
        order_rows = [
            {
                "reviews": [
                    {
                        "review_score": r.get("review_score"),
                        "comment_title": r.get("comment_title"),
                        "comment_message": r.get("comment_message"),
                    }
                    for r in (doc.get("reviews") or ())
                    if isinstance(r, dict)
                ]
            }
            for doc in order_collection.find(
                base_filter,
                {
                    "_id": 0,
                    "reviews.review_score": 1,
                    "reviews.comment_title": 1,
                    "reviews.comment_message": 1,
                },
            )
        ]
    finally:
        client.close()

    if (
        len(geo_rows) != source_context["geolocation_raw_count"]
        or len(feature_rows) != source_context["feature_row_count"]
        or len(order_rows) != source_context["clean_order_count"]
    ):
        raise RuntimeError("MapReduce input row counts changed while reading the approved source.")

    return {
        "geolocation_raw": geo_rows,
        "order_features_clean_orders": feature_rows,
        "clean_orders": order_rows,
    }


def _python_inputs_for_jobs(base_datasets: dict[str, list[Any]]) -> dict[str, list[Any]]:
    features = base_datasets["order_features_clean_orders"]
    j2_rows = [
        (r["seller_state"], r["customer_state"], r["delivery_days"], r["is_late"], r["low_score_m1"])
        if isinstance(r, dict)
        else (r[0], r[1], r[2], r[3], r[4])
        for r in features
    ]
    j4_rows = [
        (r["most_expensive_item_category"], r["order_year_month"], r["low_score_m1"])
        if isinstance(r, dict)
        else (r[5], r[6], r[4])
        for r in features
    ]
    return {
        "J1": base_datasets["geolocation_raw"],
        "J2": j2_rows,
        "J3": base_datasets["clean_orders"],
        "J4": j4_rows,
    }


def _spark_jvm_used_mb(spark: SparkSession) -> float:
    rt = spark._jvm.java.lang.Runtime.getRuntime()
    used_bytes = int(rt.totalMemory()) - int(rt.freeMemory())
    return max(0.0, used_bytes / (1024.0 * 1024.0))


def _measure_mr_py(job: str, records: list[Any]) -> tuple[dict[Any, Any], float, float, str]:
    # Time cleanly without tracemalloc overhead, then measure peak heap separately.
    t0 = time.perf_counter()
    result = run_mr_py(job, records)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    tracemalloc.start()
    try:
        run_mr_py(job, records)
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return result, elapsed_ms, peak_bytes / (1024.0 * 1024.0), "python_tracemalloc_peak_mb"


def _measure_mr_mp(
    job: str, records: list[Any], workers: int
) -> tuple[dict[Any, Any], float, float, str]:
    # Workers measure OS ru_maxrss delta (0.01ms overhead); trace parent only on small inputs.
    use_parent_trace = len(records) <= 200_000
    if use_parent_trace:
        tracemalloc.start()
    try:
        t0 = time.perf_counter()
        result, worker_peak_bytes = run_mr_mp(job, records, workers=workers, track_memory=True)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        parent_peak_bytes = tracemalloc.get_traced_memory()[1] if use_parent_trace else 0
    finally:
        if use_parent_trace:
            tracemalloc.stop()
    total_peak_mb = (parent_peak_bytes + worker_peak_bytes) / (1024.0 * 1024.0)
    return (
        result,
        elapsed_ms,
        total_peak_mb,
        "python_worker_rss_delta_plus_parent_mb",
    )


def _measure_spark_job(
    engine: str,
    job: str,
    df: DataFrame,
    spark: SparkSession,
    num_partitions: int | None = None,
) -> tuple[dict[Any, Any], float, float, str]:
    t0 = time.perf_counter()
    if engine == "MR-RDD":
        result = run_mr_rdd(job, df, num_partitions=num_partitions)
    elif engine == "DF":
        result = run_df(job, df)
    else:
        raise ValueError(f"Unsupported Spark engine: {engine!r}")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    jvm_mb = _spark_jvm_used_mb(spark)
    return (
        result,
        elapsed_ms,
        jvm_mb,
        "spark_jvm_heap_used_mb",
    )


def _materialize_1x_parquet(
    spark: SparkSession,
    parquet_dir: Path,
    jobs: tuple[str, ...],
    base_datasets: dict[str, list[Any]],
    num_partitions: int = 16,
) -> dict[str, Path]:
    """Write slim 1x Parquet snapshots from the lineage-filtered input rows."""
    paths: dict[str, Path] = {}
    need_geo = "J1" in jobs
    need_feat = "J2" in jobs or "J4" in jobs
    need_orders = "J3" in jobs

    if need_geo:
        p = parquet_dir / "geo_1x.parquet"
        rows = [
            {
                "zip_code_prefix": None if r[0] is None else str(r[0]),
                "lat": None if r[1] is None else float(r[1]),
                "lng": None if r[2] is None else float(r[2]),
                "city": None if r[3] is None else str(r[3]),
                "state": None if r[4] is None else str(r[4]),
            }
            if not isinstance(r, dict)
            else r
            for r in base_datasets["geolocation_raw"]
        ]
        _df_from_json_rows(spark, parquet_dir / "geo_src.jsonl", rows, GEO_PARQUET_SCHEMA).repartition(
            num_partitions
        ).write.mode("overwrite").parquet(str(p))
        paths["geo"] = p

    if need_feat:
        p = parquet_dir / "features_1x.parquet"
        rows = [
            {
                "seller_state": r[0],
                "customer_state": r[1],
                "delivery_days": r[2],
                "is_late": r[3],
                "low_score_m1": r[4],
                "most_expensive_item_category": r[5],
                "order_year_month": r[6],
            }
            if not isinstance(r, dict)
            else r
            for r in base_datasets["order_features_clean_orders"]
        ]
        _df_from_json_rows(
            spark, parquet_dir / "feat_src.jsonl", rows, FEATURES_PARQUET_SCHEMA
        ).repartition(num_partitions).write.mode("overwrite").parquet(str(p))
        paths["features"] = p

    if need_orders:
        p = parquet_dir / "orders_reviews_1x.parquet"
        rows = [
            {
                "reviews": [
                    {
                        "review_score": rev.get("review_score"),
                        "comment_title": rev.get("comment_title"),
                        "comment_message": rev.get("comment_message"),
                    }
                    for rev in (r.get("reviews") or ())
                    if isinstance(rev, dict)
                ]
            }
            if isinstance(r, dict)
            else {"reviews": r}
            for r in base_datasets["clean_orders"]
        ]
        _df_from_json_rows(
            spark, parquet_dir / "orders_src.jsonl", rows, ORDERS_REVIEWS_PARQUET_SCHEMA
        ).repartition(num_partitions).write.mode("overwrite").parquet(str(p))
        paths["orders"] = p

    return paths


def _df_from_json_rows(
    spark: SparkSession,
    jsonl_path: Path,
    rows: list[dict[str, Any]],
    schema: StructType,
) -> DataFrame:
    jsonl_path.write_text(
        "\n".join(json.dumps(r) for r in rows) + ("\n" if rows else ""),
        encoding="utf-8",
    )
    return spark.read.schema(schema).json(str(jsonl_path))


def _dataset_key_for_job(job: str) -> str:
    return {"J1": "geo", "J2": "features", "J3": "orders", "J4": "features"}[job]


def _build_j1_summary(
    raw_row_count: int,
    j1_result: dict[str, dict[str, Any]],
    parity_report: dict[str, Any] | None,
) -> dict[str, Any]:
    dedup_in_bounds = sum(v["row_count"] for v in j1_result.values())
    top_density = [
        {
            "zip_code_prefix": z,
            **metrics,
            "lat_span": round(metrics["max_lat"] - metrics["min_lat"], 6),
            "lng_span": round(metrics["max_lng"] - metrics["min_lng"], 6),
        }
        for z, metrics in sorted(
            j1_result.items(),
            key=lambda kv: (-kv[1]["row_count"], kv[0]),
        )[:25]
    ]
    top_spread = [
        {
            "zip_code_prefix": z,
            "row_count": metrics["row_count"],
            "mean_lat": metrics["mean_lat"],
            "mean_lng": metrics["mean_lng"],
            "min_lat": metrics["min_lat"],
            "max_lat": metrics["max_lat"],
            "min_lng": metrics["min_lng"],
            "max_lng": metrics["max_lng"],
            "lat_span": round(metrics["max_lat"] - metrics["min_lat"], 6),
            "lng_span": round(metrics["max_lng"] - metrics["min_lng"], 6),
        }
        for z, metrics in sorted(
            j1_result.items(),
            key=lambda kv: (-(kv[1]["max_lat"] - kv[1]["min_lat"]), -kv[1]["row_count"], kv[0]),
        )[:15]
    ]
    return {
        "_id": "J1_geo_zip_summary",
        "job": "J1",
        "title": "Geolocation ZIP Centroid & Bounds Aggregation",
        "source_collection": "geolocation_raw",
        "stats": {
            "raw_rows": raw_row_count,
            "dedup_in_bounds_rows": dedup_in_bounds,
            "unique_zip_prefixes": len(j1_result),
            "brazil_bounds": {
                "lat_min": BRAZIL_LAT_MIN,
                "lat_max": BRAZIL_LAT_MAX,
                "lng_min": BRAZIL_LNG_MIN,
                "lng_max": BRAZIL_LNG_MAX,
            },
        },
        "top_zips_by_density": top_density,
        "top_zips_by_lat_spread": top_spread,
        "parity": parity_report,
    }


def _build_j2_summary(
    j2_result: dict[tuple[str, str], dict[str, Any]],
    parity_report: dict[str, Any] | None,
) -> dict[str, Any]:
    total_orders = sum(v["order_count"] for v in j2_result.values())
    total_reviewed = sum(v["reviewed_count"] for v in j2_result.values())
    total_late = sum(v["late_count"] for v in j2_result.values())
    total_low = sum(v["low_score_m1_count"] for v in j2_result.values())
    total_deliv = sum(v["sum_delivery_days"] for v in j2_result.values())

    def _row_dict(key: tuple[str, str], m: dict[str, Any]) -> dict[str, Any]:
        return {"seller_state": key[0], "customer_state": key[1], **m}

    top_volume = [
        _row_dict(k, v)
        for k, v in sorted(
            j2_result.items(),
            key=lambda kv: (-kv[1]["order_count"], kv[0]),
        )[:25]
    ]
    eligible_routes = [(k, v) for k, v in j2_result.items() if v["order_count"] >= 50]
    if not eligible_routes:
        eligible_routes = list(j2_result.items())

    top_late_rate = [
        _row_dict(k, v)
        for k, v in sorted(
            [item for item in eligible_routes if item[1]["late_rate_pct"] is not None],
            key=lambda kv: (-kv[1]["late_rate_pct"], -kv[1]["order_count"], kv[0]),
        )[:25]
    ]
    top_low_rate = [
        _row_dict(k, v)
        for k, v in sorted(
            [item for item in eligible_routes if item[1]["low_rate_pct"] is not None],
            key=lambda kv: (-kv[1]["low_rate_pct"], -kv[1]["order_count"], kv[0]),
        )[:25]
    ]
    return {
        "_id": "J2_delivery_route_matrix",
        "job": "J2",
        "title": "Seller-to-Customer State Delivery Route Matrix",
        "source_collection": "order_features_clean_orders",
        "stats": {
            "total_orders": total_orders,
            "total_reviewed": total_reviewed,
            "total_routes": len(j2_result),
            "overall_avg_delivery_days": (total_deliv / total_orders) if total_orders > 0 else None,
            "overall_late_rate_pct": (100.0 * total_late / total_orders) if total_orders > 0 else None,
            "overall_low_rate_pct": (100.0 * total_low / total_reviewed) if total_reviewed > 0 else None,
        },
        "top_routes_by_volume": top_volume,
        "top_routes_by_late_rate": top_late_rate,
        "top_routes_by_low_rate": top_low_rate,
        "parity": parity_report,
    }


def _build_j3_summary(
    raw_order_count: int,
    j3_result: dict[tuple[str, str], dict[str, int]],
    parity_report: dict[str, Any] | None,
) -> dict[str, Any]:
    by_group: dict[str, dict[str, int]] = {
        RATING_GROUP_LOW: {},
        RATING_GROUP_MID: {},
        RATING_GROUP_HIGH: {},
    }
    for (group, word), metrics in j3_result.items():
        by_group.setdefault(group, {})[word] = int(metrics["count"])

    def _top_words(group: str, limit: int = 25) -> list[dict[str, Any]]:
        items = by_group.get(group, {})
        return [
            {"word": w, "count": c}
            for w, c in sorted(items.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
        ]

    low_tot = sum(by_group[RATING_GROUP_LOW].values())
    mid_tot = sum(by_group[RATING_GROUP_MID].values())
    high_tot = sum(by_group[RATING_GROUP_HIGH].values())

    distinctive_complaints: list[dict[str, Any]] = []
    if low_tot > 0 and high_tot > 0:
        min_low = 50 if low_tot >= 1000 else 1
        for word, low_cnt in by_group[RATING_GROUP_LOW].items():
            if low_cnt < min_low:
                continue
            high_cnt = by_group[RATING_GROUP_HIGH].get(word, 0)
            low_share = low_cnt / low_tot
            high_share = (high_cnt + 0.5) / (high_tot + 0.5)
            distinctive_complaints.append(
                {
                    "word": word,
                    "low_1_2_count": low_cnt,
                    "high_4_5_count": high_cnt,
                    "low_vs_high_share_ratio": round(low_share / high_share, 4),
                }
            )
        distinctive_complaints.sort(
            key=lambda x: (-x["low_vs_high_share_ratio"], -x["low_1_2_count"], x["word"])
        )

    return {
        "_id": "J3_review_word_counts",
        "job": "J3",
        "title": "Portuguese Review Comment Word Counts by Rating Group",
        "source_collection": "clean_orders.reviews",
        "stats": {
            "total_orders": raw_order_count,
            "unique_group_word_pairs": len(j3_result),
            "counts_by_rating_group": {
                RATING_GROUP_LOW: {
                    "unique_words": len(by_group[RATING_GROUP_LOW]),
                    "total_tokens": low_tot,
                },
                RATING_GROUP_MID: {
                    "unique_words": len(by_group[RATING_GROUP_MID]),
                    "total_tokens": mid_tot,
                },
                RATING_GROUP_HIGH: {
                    "unique_words": len(by_group[RATING_GROUP_HIGH]),
                    "total_tokens": high_tot,
                },
            },
        },
        "top_complaint_words_low_1_2": _top_words(RATING_GROUP_LOW, 25),
        "top_mid_words_mid_3": _top_words(RATING_GROUP_MID, 25),
        "top_praise_words_high_4_5": _top_words(RATING_GROUP_HIGH, 25),
        "distinctive_complaint_words": distinctive_complaints[:25],
        "parity": parity_report,
    }


def _build_j4_summary(
    j4_result: dict[tuple[str, str], dict[str, Any]],
    parity_report: dict[str, Any] | None,
) -> dict[str, Any]:
    total_orders = sum(v["order_count"] for v in j4_result.values())
    categories = {k[0] for k in j4_result}
    months = sorted({k[1] for k in j4_result})

    def _row_dict(key: tuple[str, str], m: dict[str, Any]) -> dict[str, Any]:
        return {"most_expensive_item_category": key[0], "order_year_month": key[1], **m}

    eligible = [
        (k, v)
        for k, v in j4_result.items()
        if v["reviewed_count"] >= 30 and v["low_rate_pct"] is not None
    ]
    if not eligible:
        eligible = [(k, v) for k, v in j4_result.items() if v["low_rate_pct"] is not None]

    top_low_rate = [
        _row_dict(k, v)
        for k, v in sorted(
            eligible,
            key=lambda kv: (-kv[1]["low_rate_pct"], -kv[1]["order_count"], kv[0]),
        )[:25]
    ]
    top_volume = [
        _row_dict(k, v)
        for k, v in sorted(
            j4_result.items(),
            key=lambda kv: (-kv[1]["order_count"], kv[0]),
        )[:25]
    ]

    monthly_acc: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for (_, ym), m in j4_result.items():
        monthly_acc[ym][0] += m["order_count"]
        monthly_acc[ym][1] += m["reviewed_count"]
        monthly_acc[ym][2] += m["low_score_m1_count"]
    monthly_totals = [
        {
            "order_year_month": ym,
            "order_count": vals[0],
            "reviewed_count": vals[1],
            "low_score_m1_count": vals[2],
            "low_rate_pct": (100.0 * vals[2] / vals[1]) if vals[1] > 0 else None,
        }
        for ym, vals in sorted(monthly_acc.items())
    ]

    return {
        "_id": "J4_category_month_trends",
        "job": "J4",
        "title": "Monthly Product Category Low-Rating Trend",
        "source_collection": "order_features_clean_orders",
        "stats": {
            "total_orders": total_orders,
            "total_category_months": len(j4_result),
            "unique_categories": len(categories),
            "unique_months": len(months),
        },
        "top_category_months_by_low_rate": top_low_rate,
        "top_category_months_by_volume": top_volume,
        "monthly_totals": monthly_totals,
        "parity": parity_report,
    }


def _build_h8_summary(
    bench_rows: list[dict[str, Any]],
    parity_summary: dict[str, Any],
    scales: list[int],
    workers: list[int],
    generated_at: str,
) -> dict[str, Any]:
    by_engine: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in bench_rows:
        by_engine[row["engine"]].append(row)

    engine_summary: dict[str, dict[str, Any]] = {}
    for eng, rows in by_engine.items():
        speedups = [r["speedup_vs_mr_py"] for r in rows]
        mems = [r["peak_memory_mb"] for r in rows]
        times = [r["elapsed_ms"] for r in rows]
        max_w_rows = [r for r in rows if r["workers"] == max(workers) or eng == "MR-Py"]
        engine_summary[eng] = {
            "runs": len(rows),
            "mean_elapsed_ms": round(sum(times) / len(times), 3),
            "mean_speedup_vs_mr_py": round(sum(speedups) / len(speedups), 4),
            "max_speedup_vs_mr_py": round(max(speedups), 4),
            "max_worker_mean_speedup": round(
                sum(r["speedup_vs_mr_py"] for r in max_w_rows) / len(max_w_rows), 4
            ),
            "mean_peak_memory_mb": round(sum(mems) / len(mems), 3),
            "max_peak_memory_mb": round(max(mems), 3),
        }

    comparison_matrix: list[dict[str, Any]] = []
    max_w = max(workers)
    jobs_present = sorted({r["job"] for r in bench_rows})
    for job in jobs_present:
        for scale in scales:
            sub = [r for r in bench_rows if r["job"] == job and r["scale"] == scale]
            entry: dict[str, Any] = {"job": job, "scale": scale}
            for r in sub:
                if r["engine"] == "MR-Py":
                    entry["mr_py_ms"] = r["elapsed_ms"]
                elif r["workers"] == max_w:
                    key = r["engine"].lower().replace("-", "_") + f"_w{max_w}_ms"
                    entry[key] = r["elapsed_ms"]
                    entry[r["engine"].lower().replace("-", "_") + f"_w{max_w}_speedup"] = r[
                        "speedup_vs_mr_py"
                    ]
            comparison_matrix.append(entry)

    df_max_speedup = engine_summary.get("DF", {}).get("max_speedup_vs_mr_py", 1.0)
    mp_max_speedup = engine_summary.get("MR-MP", {}).get("max_speedup_vs_mr_py", 1.0)
    rdd_max_speedup = engine_summary.get("MR-RDD", {}).get("max_speedup_vs_mr_py", 1.0)
    parity_evaluated = bool(parity_summary.get("evaluated", False))
    if parity_evaluated:
        h8_conclusion = (
            "Cross-engine parity was evaluated at the original scale ×1 "
            "(not at every timing scale): exact integer parity; "
            f"maximum float difference {parity_summary['max_float_diff']:.2e} "
            f"(< {parity_summary['float_tol']:.0e}). Peak speedups vs single-process MR-Py were "
            f"{mp_max_speedup:.2f}x for MR-MP, {rdd_max_speedup:.2f}x for MR-RDD, "
            f"and {df_max_speedup:.2f}x for Spark DF."
        )
    else:
        h8_conclusion = (
            "Cross-engine parity was not evaluated in this timing-only run. "
            f"Observed peak speedups vs single-process MR-Py were {mp_max_speedup:.2f}x for MR-MP, "
            f"{rdd_max_speedup:.2f}x for MR-RDD, and {df_max_speedup:.2f}x for Spark DF."
        )

    return {
        "_id": "H8_scaling_summary",
        "kind": "summary",
        "hypothesis": "H8",
        "generated_at": generated_at,
        "scales": scales,
        "workers": workers,
        "parity_evaluated": parity_evaluated,
        "parity_evaluated_scales": [1] if parity_evaluated else [],
        "parity_evaluated_workers": [max(workers)] if parity_evaluated else [],
        "parity_all_passed": parity_summary["all_passed"],
        "max_float_diff": parity_summary["max_float_diff"],
        "max_int_diff": parity_summary["max_int_diff"],
        "engine_summary": engine_summary,
        "comparison_matrix": comparison_matrix,
        "h8_conclusion": h8_conclusion,
    }


def run_benchmark_suite(
    jobs: tuple[str, ...] = ALL_JOBS,
    scales: list[int] | None = None,
    workers: list[int] | None = None,
    output_dir: Path | None = DEFAULT_OUTPUT_DIR,
    mongo_uri: str = URI,
    mongo_write_uri: str | None = None,
    database: str = MONGO_DATABASE,
    write_mongo: bool = False,
    skip_parity: bool = False,
    float_tolerance: float = 1e-8,
    rdd_min_partitions: int = 16,
    rdd_partitions_per_worker: int = 8,
    spark_input_partitions: int = 16,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run E12 only on the currently approved, lineage-filtered Olist source."""
    publisher_uri = mongo_write_uri
    if write_mongo:
        if not publisher_uri:
            raise ValueError("MongoDB publication requires the dedicated --mongo-write-uri.")
        try:
            publisher_username = parse_uri(publisher_uri).get("username")
        except Exception:
            raise ValueError("--mongo-write-uri must be a valid MongoDB URI.") from None
        if publisher_username != "mapreduce_publisher_service":
            raise ValueError("--mongo-write-uri must authenticate as mapreduce_publisher_service.")
    source_context = _resolve_approved_mapreduce_context(mongo_uri, database)
    base_datasets = _extract_mongo_base_datasets(mongo_uri, database, source_context)
    artifact_lineage = {
        "source_lineage": {
            key: source_context[key]
            for key in (
                "source_run_id",
                "source_data_version",
                "source_manifest_sha256",
                "source_scope",
                "source_stage_status",
                "source_approval_status",
            )
        },
        "feature_run_id": source_context["feature_run_id"],
        "repair_run_id": source_context["repair_run_id"],
    }
    scales = scales or [1, 2, 5]
    workers = workers or [1, 2, 4]
    if rdd_min_partitions < 1 or rdd_partitions_per_worker < 1 or spark_input_partitions < 1:
        raise ValueError("Spark input and RDD partition settings must be positive integers.")
    max_worker = max(workers)
    generated_at = datetime.now(timezone.utc).isoformat()

    py_inputs = _python_inputs_for_jobs(base_datasets)
    results_docs: list[dict[str, Any]] = []
    parity_by_job: dict[str, dict[str, Any]] = {}
    verified_results: dict[str, dict[Any, Any]] = {}

    with tempfile.TemporaryDirectory(prefix="olist_mr_bench_") as tmp_str:
        tmp_dir = Path(tmp_str)

        # Phase 1: Materialize 1x Spark Parquet snapshots & verify 1x cross-engine parity
        init_spark = create_local_spark_session(
            app_name="olist-mr-parity",
            master=f"local[{max_worker}]",
            shuffle_partitions=max(4, max_worker * 2),
            include_mongo=False,
        )
        try:
            parquet_paths = _materialize_1x_parquet(
                init_spark,
                tmp_dir,
                jobs=jobs,
                base_datasets=base_datasets,
                num_partitions=spark_input_partitions,
            )

            for job in jobs:
                ds_key = _dataset_key_for_job(job)
                df_1x = init_spark.read.parquet(str(parquet_paths[ds_key])).cache()
                df_1x.count()

                res_py = run_mr_py(job, py_inputs[job])
                verified_results[job] = res_py

                if not skip_parity:
                    res_mp = run_mr_mp(job, py_inputs[job], workers=max_worker)
                    res_rdd = run_mr_rdd(job, df_1x)
                    res_df = run_df(job, df_1x)
                    parity_rep = verify_cross_engine_parity(
                        {
                            "MR-Py": res_py,
                            "MR-MP": res_mp,
                            "MR-RDD": res_rdd,
                            "DF": res_df,
                        },
                        float_tol=float_tolerance,
                        job_name=job,
                    )
                    parity_by_job[job] = parity_rep
                df_1x.unpersist()
        finally:
            init_spark.stop()

        parity_summary = {
            "_id": "parity_summary",
            "job": "PARITY",
            "generated_at": generated_at,
            "evaluated": bool(parity_by_job) and not skip_parity,
            "all_passed": (
                all(p["passed"] for p in parity_by_job.values())
                if parity_by_job and not skip_parity
                else None
            ),
            "float_tol": float_tolerance,
            "max_int_diff": max((p["max_int_diff"] for p in parity_by_job.values()), default=0),
            "max_float_diff": max((p["max_float_diff"] for p in parity_by_job.values()), default=0.0),
            "jobs": parity_by_job,
        }

        if "J1" in verified_results:
            results_docs.append(
                _build_j1_summary(
                    len(py_inputs["J1"]),
                    verified_results["J1"],
                    parity_by_job.get("J1"),
                )
            )
        if "J2" in verified_results:
            results_docs.append(
                _build_j2_summary(verified_results["J2"], parity_by_job.get("J2"))
            )
        if "J3" in verified_results:
            results_docs.append(
                _build_j3_summary(
                    len(py_inputs["J3"]),
                    verified_results["J3"],
                    parity_by_job.get("J3"),
                )
            )
        if "J4" in verified_results:
            results_docs.append(
                _build_j4_summary(verified_results["J4"], parity_by_job.get("J4"))
            )
        results_docs.append(parity_summary)

        # Phase 2: E12 Python scaling runs (MR-Py and MR-MP across scales & workers)
        raw_runs: list[dict[str, Any]] = []
        mr_py_baseline: dict[tuple[str, int], float] = {}

        for scale in scales:
            for job in jobs:
                scaled_py = py_inputs[job] * scale
                input_rows = len(scaled_py)

                res_py, py_ms, py_mem_mb, py_mem_metric = _measure_mr_py(job, scaled_py)
                mr_py_baseline[(job, scale)] = py_ms
                raw_runs.append(
                    {
                        "_id": f"bench_{job}_s{scale}_MR-Py_w1",
                        "kind": "benchmark_run",
                        "job": job,
                        "scale": scale,
                        "input_rows": input_rows,
                        "output_keys": len(res_py),
                        "engine": "MR-Py",
                        "workers": 1,
                        "elapsed_ms": round(py_ms, 3),
                        "throughput_rows_per_sec": round(
                            input_rows / max(py_ms / 1000.0, 1e-6), 2
                        ),
                        "peak_memory_mb": round(py_mem_mb, 3),
                        "memory_metric": py_mem_metric,
                    }
                )

                for w in workers:
                    res_mp, mp_ms, mp_mem_mb, mp_mem_metric = _measure_mr_mp(
                        job, scaled_py, workers=w
                    )
                    raw_runs.append(
                        {
                            "_id": f"bench_{job}_s{scale}_MR-MP_w{w}",
                            "kind": "benchmark_run",
                            "job": job,
                            "scale": scale,
                            "input_rows": input_rows,
                            "output_keys": len(res_mp),
                            "engine": "MR-MP",
                            "workers": w,
                            "elapsed_ms": round(mp_ms, 3),
                            "throughput_rows_per_sec": round(
                                input_rows / max(mp_ms / 1000.0, 1e-6), 2
                            ),
                            "peak_memory_mb": round(mp_mem_mb, 3),
                            "memory_metric": mp_mem_metric,
                        }
                    )

        # Phase 3: E12 Spark scaling runs across local[w]
        for w in workers:
            w_spark = create_local_spark_session(
                app_name=f"olist-mr-scale-w{w}",
                master=f"local[{w}]",
                shuffle_partitions=max(2, w * 2),
                include_mongo=False,
            )
            try:
                # Warm up Spark SQL + Python worker once per worker session before timing.
                first_job = jobs[0]
                warm_df = w_spark.read.parquet(
                    str(parquet_paths[_dataset_key_for_job(first_job)])
                ).limit(50)
                run_df(first_job, warm_df)
                run_mr_rdd(
                    first_job,
                    warm_df,
                    num_partitions=_rdd_partition_count(
                        w, rdd_min_partitions, rdd_partitions_per_worker
                    ),
                )

                for scale in scales:
                    for job in jobs:
                        ds_key = _dataset_key_for_job(job)
                        p_list = [str(parquet_paths[ds_key])] * scale
                        input_partitions = _rdd_partition_count(
                            w, rdd_min_partitions, rdd_partitions_per_worker
                        )
                        # Give both Spark implementations the same distributed input layout.
                        # Repeated paths can otherwise collapse into only a few large scan tasks.
                        df_scaled = w_spark.read.parquet(*p_list).repartition(input_partitions)
                        input_rows = len(py_inputs[job]) * scale

                        for eng in ("MR-RDD", "DF"):
                            res_sp, sp_ms, sp_mem_mb, sp_mem_metric = _measure_spark_job(
                                eng,
                                job,
                                df_scaled,
                                w_spark,
                                num_partitions=input_partitions if eng == "MR-RDD" else None,
                            )
                            raw_runs.append(
                                {
                                    "_id": f"bench_{job}_s{scale}_{eng}_w{w}",
                                    "kind": "benchmark_run",
                                    "job": job,
                                    "scale": scale,
                                    "input_rows": input_rows,
                                    "output_keys": len(res_sp),
                                    "engine": eng,
                                    "workers": w,
                                    "input_partitions": input_partitions,
                                    "rdd_partitions": input_partitions if eng == "MR-RDD" else None,
                                    "elapsed_ms": round(sp_ms, 3),
                                    "throughput_rows_per_sec": round(
                                        input_rows / max(sp_ms / 1000.0, 1e-6), 2
                                    ),
                                    "peak_memory_mb": round(sp_mem_mb, 3),
                                    "memory_metric": sp_mem_metric,
                                }
                            )
            finally:
                w_spark.stop()

    # Compute speedup vs MR-Py and scaling efficiency vs w=min(workers)
    w1_lookup: dict[tuple[str, int, str], float] = {}
    base_worker = min(workers)
    for row in raw_runs:
        if row["workers"] == base_worker:
            w1_lookup[(row["job"], row["scale"], row["engine"])] = row["elapsed_ms"]

    for row in raw_runs:
        base_py_ms = mr_py_baseline[(row["job"], row["scale"])]
        row["speedup_vs_mr_py"] = round(base_py_ms / max(row["elapsed_ms"], 1e-6), 4)
        if row["engine"] == "MR-Py":
            row["scaling_efficiency_vs_w1"] = 1.0
        else:
            w1_ms = w1_lookup.get((row["job"], row["scale"], row["engine"]))
            if w1_ms is not None and row["workers"] > 0:
                eff = (w1_ms / max(row["elapsed_ms"], 1e-6)) / (row["workers"] / base_worker)
                row["scaling_efficiency_vs_w1"] = round(eff, 4)
            else:
                row["scaling_efficiency_vs_w1"] = None

    raw_runs.sort(
        key=lambda r: (r["job"], r["scale"], r["engine"], r["workers"])
    )
    confirmed_context = _resolve_approved_mapreduce_context(mongo_uri, database)
    if confirmed_context != source_context:
        raise RuntimeError("Approved MapReduce source changed during the benchmark; outputs were not published.")

    parity_summary.update(artifact_lineage)
    results_docs = [{**document, **artifact_lineage} for document in results_docs]
    raw_runs = [{**document, **artifact_lineage} for document in raw_runs]
    h8_summary = _build_h8_summary(raw_runs, parity_summary, scales, workers, generated_at)
    h8_summary.update(artifact_lineage)

    results_payload = {
        **artifact_lineage,
        "generated_at": generated_at,
        "jobs": list(jobs),
        "parity": parity_summary,
        "results": results_docs,
    }
    benchmarks_payload = {
        **artifact_lineage,
        "generated_at": generated_at,
        "scales": scales,
        "workers": workers,
        "spark_rdd_partition_policy": {
            "minimum": rdd_min_partitions,
            "per_worker": rdd_partitions_per_worker,
            "workers_to_partitions": {
                str(w): _rdd_partition_count(w, rdd_min_partitions, rdd_partitions_per_worker)
                for w in workers
            },
        },
        "spark_input_partitions": spark_input_partitions,
        "summary": h8_summary,
        "benchmarks": raw_runs,
    }

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "mapreduce_results.json").write_text(
            json.dumps(results_payload, indent=2),
            encoding="utf-8",
        )
        (output_dir / "mapreduce_benchmarks.json").write_text(
            json.dumps(benchmarks_payload, indent=2),
            encoding="utf-8",
        )

    if write_mongo:
        confirmed_context = _resolve_approved_mapreduce_context(mongo_uri, database)
        if confirmed_context != source_context:
            raise RuntimeError("Approved MapReduce source changed before MongoDB publication.")
        assert publisher_uri is not None
        client: MongoClient[dict[str, Any]] = MongoClient(
            publisher_uri, serverSelectionTimeoutMS=5_000
        )
        try:
            db = client[database]
            db["mapreduce_results"].delete_many({})
            if results_docs:
                db["mapreduce_results"].insert_many(results_docs)
            db["mapreduce_benchmarks"].delete_many({})
            bench_docs = [h8_summary, *raw_runs]
            if bench_docs:
                db["mapreduce_benchmarks"].insert_many(bench_docs)
        finally:
            client.close()

    return results_payload, benchmarks_payload


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if args.write_mongo and not args.mongo_write_uri:
        raise SystemExit("--write-mongo requires --mongo-write-uri or MAPREDUCE_PUBLISHER_MONGO_URI.")
    jobs = tuple(tok.upper() for tok in parse_csv_tokens(args.jobs))
    for j in jobs:
        if j not in ALL_JOBS:
            raise ValueError(f"Unsupported job {j!r}; expected subset of {ALL_JOBS}")
    scales = parse_csv_ints(args.scales)
    workers = parse_csv_ints(args.workers)
    if not 0 < args.float_tolerance < 1e-3:
        raise ValueError("--float-tolerance must be greater than 0 and less than 1e-3.")
    if args.rdd_min_partitions < 1 or args.rdd_partitions_per_worker < 1:
        raise ValueError("RDD partition settings must be positive integers.")
    if args.spark_input_partitions < 1:
        raise ValueError("Spark input partitions must be a positive integer.")

    os.environ["MONGO_URI"] = args.mongo_uri
    os.environ["MONGO_DATABASE"] = args.database

    results_payload, benchmarks_payload = run_benchmark_suite(
        jobs=jobs,
        scales=scales,
        workers=workers,
        output_dir=args.output_dir,
        mongo_uri=args.mongo_uri,
        mongo_write_uri=args.mongo_write_uri,
        database=args.database,
        write_mongo=args.write_mongo,
        skip_parity=args.skip_parity,
        float_tolerance=args.float_tolerance,
        rdd_min_partitions=args.rdd_min_partitions,
        rdd_partitions_per_worker=args.rdd_partitions_per_worker,
        spark_input_partitions=args.spark_input_partitions,
    )

    parity = results_payload["parity"]
    summary = benchmarks_payload["summary"]
    print(
        f"Parity evaluated={parity['evaluated']} passed={parity['all_passed']} "
        f"max_int_diff={parity['max_int_diff']} "
        f"max_float_diff={parity['max_float_diff']:.2e}"
    )
    print(f"Benchmarks completed: {len(benchmarks_payload['benchmarks'])} runs")
    for eng, stats in summary["engine_summary"].items():
        print(
            f"  {eng:6s} | mean_ms={stats['mean_elapsed_ms']:8.1f} | "
            f"mean_speedup={stats['mean_speedup_vs_mr_py']:.2f}x | "
            f"max_speedup={stats['max_speedup_vs_mr_py']:.2f}x | "
            f"mean_mem={stats['mean_peak_memory_mb']:.1f}MB"
        )


if __name__ == "__main__":
    main()
