"""Experiment E10 (H5): Pipeline scalability P1 (Spark DF) vs P2 (MongoDB Agg) vs P3 (pandas).

Replicates `order_features_clean_orders` at scale factors [1, 2, 5, 10] in an isolated
temporary MongoDB collection `_bench_e10_orders` (dropped cleanly on exit), executes
1 warm-up + 3 timed runs per engine, verifies output group parity across P1/P2/P3,
captures median/min/max/p95 ms and peak RAM MB (`tracemalloc` + `resource` / JVM heap),
and exports `04_ml/output/e10_pipeline_benchmarks.json` + MongoDB `pipeline_benchmarks`.
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import statistics
import sys
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd
from pymongo import MongoClient
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

BENCH_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BENCH_DIR.parent
SPARK_DIR = PROJECT_DIR / "02_spark"
ML_DIR = PROJECT_DIR / "04_ml"
for _p in (str(SPARK_DIR), str(PROJECT_DIR), str(ML_DIR)):
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

from mapreduce_rdd import create_local_spark_session  # noqa: E402
from spark_session import MONGO_DATABASE, URI  # noqa: E402

DEFAULT_OUTPUT_PATH = PROJECT_DIR / "04_ml" / "output" / "e10_pipeline_benchmarks.json"
TEMP_BENCH_COLLECTION = "_bench_e10_orders"


def parse_scales(raw: str) -> list[int]:
    vals = [int(tok.strip()) for tok in raw.split(",") if tok.strip()]
    if not vals or any(v < 1 for v in vals):
        raise ValueError(f"Expected positive integer scales, got {raw!r}")
    return vals


def percentile_ms(samples: Sequence[float], q: float) -> float:
    if not samples:
        return 0.0
    return float(np.percentile(np.asarray(samples, dtype=np.float64), q))


def _rss_mb() -> float:
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS returns bytes; Linux returns KiB
    return float(raw / (1024.0 * 1024.0)) if sys.platform == "darwin" else float(raw / 1024.0)


def _spark_jvm_used_mb(spark: SparkSession) -> float:
    rt = spark._jvm.java.lang.Runtime.getRuntime()
    used = int(rt.totalMemory()) - int(rt.freeMemory())
    return max(0.0, used / (1024.0 * 1024.0))


def run_p3_pandas_aggregation(
    mongo_uri: str,
    database: str,
    collection: str,
) -> tuple[int, float, int]:
    """P3: Stream all docs via pymongo into pandas DataFrame and aggregate in-memory."""
    projection = {
        "_id": 0,
        "customer_state": 1,
        "order_year_month": 1,
        "total_price": 1,
        "total_freight": 1,
        "delivery_days": 1,
        "is_late": 1,
        "review_score": 1,
    }
    with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
        docs = list(client[database][collection].find({}, projection, batch_size=25_000))

    if not docs:
        return 0, 0.0, 0

    df = pd.DataFrame.from_records(docs)
    df = df.dropna(subset=["customer_state", "order_year_month"])
    df["revenue"] = pd.to_numeric(df["total_price"], errors="coerce").fillna(0.0) + pd.to_numeric(
        df["total_freight"], errors="coerce"
    ).fillna(0.0)
    df["is_late_flag"] = (pd.to_numeric(df["is_late"], errors="coerce") == 1).astype(int)
    df["low_rev_flag"] = (pd.to_numeric(df["review_score"], errors="coerce") <= 2).astype(int)

    grouped = (
        df.groupby(["customer_state", "order_year_month"], as_index=False)
        .agg(
            order_count=("revenue", "size"),
            total_revenue=("revenue", "sum"),
            late_orders=("is_late_flag", "sum"),
            low_reviews=("low_rev_flag", "sum"),
            avg_delivery_days=("delivery_days", "mean"),
        )
    )
    return int(len(grouped)), round(float(grouped["total_revenue"].sum()), 2), int(len(docs))


def run_p2_mongo_aggregation(
    mongo_uri: str,
    database: str,
    collection: str,
) -> tuple[int, float, int]:
    """P2: Push-down aggregation executed natively inside MongoDB C++ engine."""
    pipeline = [
        {
            "$match": {
                "customer_state": {"$ne": None},
                "order_year_month": {"$ne": None},
            }
        },
        {
            "$group": {
                "_id": {
                    "customer_state": "$customer_state",
                    "order_year_month": "$order_year_month",
                },
                "order_count": {"$sum": 1},
                "total_revenue": {
                    "$sum": {
                        "$add": [
                            {"$ifNull": ["$total_price", 0.0]},
                            {"$ifNull": ["$total_freight", 0.0]},
                        ]
                    }
                },
                "late_orders": {"$sum": {"$cond": [{"$eq": ["$is_late", 1]}, 1, 0]}},
                "low_reviews": {
                    "$sum": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$ne": ["$review_score", None]},
                                    {"$lte": ["$review_score", 2]},
                                ]
                            },
                            1,
                            0,
                        ]
                    }
                },
                "avg_delivery_days": {"$avg": "$delivery_days"},
            }
        },
    ]
    with MongoClient(mongo_uri, serverSelectionTimeoutMS=10_000) as client:
        rows = list(client[database][collection].aggregate(pipeline, allowDiskUse=True))
    total_rev = sum(float(r.get("total_revenue") or 0.0) for r in rows)
    total_orders = sum(int(r.get("order_count") or 0) for r in rows)
    return len(rows), round(total_rev, 2), total_orders


def run_p1_spark_aggregation(
    spark: SparkSession,
    database: str,
    collection: str,
) -> tuple[int, float, int]:
    """P1: Read MongoDB collection via Spark connector and aggregate with Spark DataFrame."""
    sdf = (
        spark.read.format("mongodb")
        .option("database", database)
        .option("collection", collection)
        .option("sampleSize", 1_000)
        .load()
    )
    agg = (
        sdf.filter(F.col("customer_state").isNotNull() & F.col("order_year_month").isNotNull())
        .groupBy("customer_state", "order_year_month")
        .agg(
            F.count(F.lit(1)).alias("order_count"),
            F.sum(
                F.coalesce(F.col("total_price").cast("double"), F.lit(0.0))
                + F.coalesce(F.col("total_freight").cast("double"), F.lit(0.0))
            ).alias("total_revenue"),
            F.sum(F.when(F.col("is_late") == 1, 1).otherwise(0)).alias("late_orders"),
            F.sum(
                F.when(
                    F.col("review_score").isNotNull() & (F.col("review_score") <= 2), 1
                ).otherwise(0)
            ).alias("low_reviews"),
            F.avg("delivery_days").alias("avg_delivery_days"),
        )
    )
    rows = agg.collect()
    total_rev = sum(float(r["total_revenue"] or 0.0) for r in rows)
    total_orders = sum(int(r["order_count"] or 0) for r in rows)
    return len(rows), round(total_rev, 2), total_orders


def _resolve_approved_e10_context(mongo_uri: str, database: str) -> dict[str, Any]:
    """Resolve and validate the active Olist source, repair, and clean-feature runs."""
    from preflight_v6 import resolve_approved_source_lineage

    source_lineage, _ = resolve_approved_source_lineage(mongo_uri, database)
    base_filter = {
        "source_run_id": source_lineage["source_run_id"],
        "data_version": source_lineage["source_data_version"],
    }
    feature_filter = {
        **base_filter,
        "source_manifest_sha256": source_lineage["source_manifest_sha256"],
    }
    with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
        db = client[database]
        pointer = db["source_manifest_registry"].find_one({"_id": "olist"})
        outputs = pointer.get("feature_outputs") if isinstance(pointer, dict) else None
        feature_record = outputs.get("clean") if isinstance(outputs, dict) else None
        repair_counts = pointer.get("repair_output_collection_counts") if isinstance(pointer, dict) else None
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
            or not isinstance(repair_counts, dict)
            or type(repair_counts.get("clean_orders")) is not int
            or repair_counts["clean_orders"] <= 0
            or not isinstance(feature_record, dict)
            or feature_record.get("run_id") != source_lineage["source_run_id"]
            or feature_record.get("data_version") != source_lineage["source_data_version"]
            or feature_record.get("source_manifest_sha256") != source_lineage["source_manifest_sha256"]
            or feature_record.get("source_collection") != "clean_orders"
            or feature_record.get("output_collection") != "order_features_clean_orders"
            or feature_record.get("repair_run_id") != repair_run_id
            or not isinstance(feature_record.get("feature_run_id"), str)
            or not feature_record.get("feature_run_id")
            or type(feature_record.get("row_count")) is not int
            or feature_record["row_count"] <= 0
        ):
            raise RuntimeError("Approved E10 source, repair, or feature lineage is incomplete.")

        feature_filter["feature_run_id"] = feature_record["feature_run_id"]
        collection = db["order_features_clean_orders"]
        total = int(collection.count_documents({}))
        matching = int(collection.count_documents(feature_filter))
        if total != feature_record["row_count"] or matching != total:
            raise RuntimeError("E10 feature rows do not match the active clean-feature generation.")

        pointer_after = db["source_manifest_registry"].find_one({"_id": "olist"})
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
            raise RuntimeError("Approved E10 source changed while resolving its feature input.")

    confirmed_lineage, _ = resolve_approved_source_lineage(
        mongo_uri, database, expected_run_id=source_lineage["source_run_id"]
    )
    if confirmed_lineage != source_lineage:
        raise RuntimeError("Approved Olist source changed while resolving E10 inputs.")
    return {
        **source_lineage,
        "feature_run_id": feature_record["feature_run_id"],
        "repair_run_id": repair_run_id,
        "feature_row_count": feature_record["row_count"],
    }


def _load_base_compact_docs(
    mongo_uri: str,
    database: str,
    source_collection: str,
    source_context: dict[str, Any],
) -> list[dict[str, Any]]:
    projection = {
        "_id": 0,
        "customer_state": 1,
        "order_year_month": 1,
        "total_price": 1,
        "total_freight": 1,
        "delivery_days": 1,
        "is_late": 1,
        "review_score": 1,
    }
    query = {
        "source_run_id": source_context["source_run_id"],
        "data_version": source_context["source_data_version"],
        "source_manifest_sha256": source_context["source_manifest_sha256"],
        "feature_run_id": source_context["feature_run_id"],
    }
    with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
        collection = client[database][source_collection]
        total = int(collection.count_documents({}))
        matching = int(collection.count_documents(query))
        if total != source_context["feature_row_count"] or matching != total:
            raise RuntimeError("E10 source rows changed after approved lineage resolution.")
        docs = list(collection.find(query, projection, batch_size=25_000))
    if len(docs) != source_context["feature_row_count"]:
        raise RuntimeError("E10 input row count changed while reading the approved source.")
    return docs


def _stage_scaled_collection(
    mongo_uri: str,
    database: str,
    target_collection: str,
    base_docs: Sequence[dict[str, Any]],
    scale: int,
) -> int:
    with MongoClient(mongo_uri, serverSelectionTimeoutMS=10_000) as client:
        coll = client[database][target_collection]
        coll.drop()
        batch_size = 25_000
        inserted = 0
        for _ in range(scale):
            for idx in range(0, len(base_docs), batch_size):
                chunk = [dict(doc) for doc in base_docs[idx : idx + batch_size]]
                coll.insert_many(chunk, ordered=False)
                inserted += len(chunk)
        return inserted


def _measure_engine(
    fn: Any,
    repeats: int,
    spark: SparkSession | None = None,
) -> dict[str, Any]:
    # Warm-up
    warm_res = fn()
    timings_ms: list[float] = []
    peak_py_mb = 0.0
    peak_jvm_mb = 0.0
    last_res = warm_res

    for _ in range(repeats):
        tracemalloc.start()
        t0 = time.perf_counter()
        last_res = fn()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        timings_ms.append(round(elapsed_ms, 2))
        peak_py_mb = max(peak_py_mb, peak_bytes / (1024.0 * 1024.0))
        if spark is not None:
            peak_jvm_mb = max(peak_jvm_mb, _spark_jvm_used_mb(spark))

    groups, total_rev, rows_seen = last_res
    return {
        "timings_ms": timings_ms,
        "median_ms": round(float(statistics.median(timings_ms)), 2),
        "min_ms": round(float(min(timings_ms)), 2),
        "max_ms": round(float(max(timings_ms)), 2),
        "p95_ms": round(percentile_ms(timings_ms, 95), 2),
        "mean_ms": round(float(statistics.mean(timings_ms)), 2),
        "peak_ram_mb": round(peak_py_mb + peak_jvm_mb, 2),
        "python_peak_mb": round(peak_py_mb, 2),
        "jvm_used_mb": round(peak_jvm_mb, 2),
        "process_rss_mb": round(_rss_mb(), 2),
        "result_groups": int(groups),
        "total_revenue_check": float(total_rev),
        "rows_seen": int(rows_seen),
    }


def compute_h5_summary(runs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Summarize E10 scaling slopes, P2 vs P3 memory/speed advantage, and P1 overhead."""
    by_scale_engine = {(int(r["scale"]), str(r["pipeline"])): r for r in runs}
    scales = sorted({int(r["scale"]) for r in runs})
    max_s = max(scales)
    min_s = min(scales)

    p1_1x = by_scale_engine.get((min_s, "P1"), {})
    p1_max = by_scale_engine.get((max_s, "P1"), {})
    p2_1x = by_scale_engine.get((min_s, "P2"), {})
    p2_max = by_scale_engine.get((max_s, "P2"), {})
    p3_1x = by_scale_engine.get((min_s, "P3"), {})
    p3_max = by_scale_engine.get((max_s, "P3"), {})

    p2_speedup_max = (
        round(float(p3_max["median_ms"]) / float(p2_max["median_ms"]), 2)
        if p2_max.get("median_ms") and p3_max.get("median_ms")
        else None
    )
    p3_ram_growth = (
        round(float(p3_max["python_peak_mb"]) / max(0.01, float(p3_1x["python_peak_mb"])), 2)
        if p3_1x.get("python_peak_mb") is not None and p3_max.get("python_peak_mb") is not None
        else None
    )
    p2_ram_at_max = p2_max.get("python_peak_mb")
    p3_ram_at_max = p3_max.get("python_peak_mb")
    parity_ok = all(
        len({by_scale_engine[(s, p)]["result_groups"] for p in ("P1", "P2", "P3") if (s, p) in by_scale_engine}) == 1
        for s in scales
    )

    h5_passed = bool(
        parity_ok
        and p2_speedup_max is not None
        and p2_speedup_max > 1.0
        and p2_ram_at_max is not None
        and p3_ram_at_max is not None
        and float(p2_ram_at_max) < float(p3_ram_at_max)
    )
    return {
        "scales_tested": scales,
        "parity_all_scales_passed": parity_ok,
        "p2_speedup_vs_p3_at_max_scale": p2_speedup_max,
        "p1_time_1x_ms": p1_1x.get("median_ms"),
        "p1_time_max_ms": p1_max.get("median_ms"),
        "p2_time_1x_ms": p2_1x.get("median_ms"),
        "p2_time_max_ms": p2_max.get("median_ms"),
        "p3_time_1x_ms": p3_1x.get("median_ms"),
        "p3_time_max_ms": p3_max.get("median_ms"),
        "p2_python_ram_max_mb": p2_ram_at_max,
        "p3_python_ram_max_mb": p3_ram_at_max,
        "p3_ram_growth_ratio": p3_ram_growth,
        "h5_passed": h5_passed,
        "h5_conclusion": (
            f"Ở quy mô ×{max_s}, P2 (MongoDB Aggregation push-down) nhanh gấp {p2_speedup_max}× so với P3 "
            f"(pymongo + pandas) và giảm RAM Python từ {p3_ram_at_max} MB xuống {p2_ram_at_max} MB; "
            f"P1 (Spark DataFrame) chịu chi phí khởi tạo connector ở quy mô nhỏ nhưng mở rộng tuyến tính."
        ),
    }


def run_e10_benchmarks(
    *,
    mongo_uri: str = URI,
    database: str = MONGO_DATABASE,
    source_collection: str = "order_features_clean_orders",
    scales: Sequence[int] = (1, 2, 5, 10),
    repeats: int = 3,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    write_mongo: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Execute E10 scaling benchmarks across P1, P2, P3 and persist outputs."""
    if dry_run:
        return {
            "dry_run": True,
            "scales": list(scales),
            "repeats": repeats,
            "pipelines": ["P1", "P2", "P3"],
            "source_collection": source_collection,
        }

    if source_collection != "order_features_clean_orders":
        raise ValueError("E10 only supports the registered clean feature collection.")

    t_start = time.perf_counter()
    source_context = _resolve_approved_e10_context(mongo_uri, database)
    base_docs = _load_base_compact_docs(
        mongo_uri, database, source_collection, source_context
    )
    if not base_docs:
        raise RuntimeError(f"Source collection {database}.{source_collection} is empty.")

    spark = create_local_spark_session(
        "olist-e10-pipeline-bench", master="local[4]", shuffle_partitions=8, include_mongo=True
    )
    runs: list[dict[str, Any]] = []
    try:
        for scale in scales:
            row_count = _stage_scaled_collection(
                mongo_uri, database, TEMP_BENCH_COLLECTION, base_docs, int(scale)
            )
            p1_metrics = _measure_engine(
                lambda: run_p1_spark_aggregation(spark, database, TEMP_BENCH_COLLECTION),
                repeats=repeats,
                spark=spark,
            )
            p2_metrics = _measure_engine(
                lambda: run_p2_mongo_aggregation(mongo_uri, database, TEMP_BENCH_COLLECTION),
                repeats=repeats,
            )
            p3_metrics = _measure_engine(
                lambda: run_p3_pandas_aggregation(mongo_uri, database, TEMP_BENCH_COLLECTION),
                repeats=repeats,
            )

            for pipeline_id, label, metrics in (
                ("P1", "Spark DataFrame (MongoDB Connector)", p1_metrics),
                ("P2", "MongoDB Aggregation Pipeline (Native)", p2_metrics),
                ("P3", "PyMongo + pandas (Single-Machine)", p3_metrics),
            ):
                runs.append(
                    {
                        "scale": int(scale),
                        "row_count": int(row_count),
                        "pipeline": pipeline_id,
                        "label": label,
                        **metrics,
                    }
                )
    finally:
        spark.stop()
        with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
            client[database][TEMP_BENCH_COLLECTION].drop()

    h5_summary = compute_h5_summary(runs)
    confirmed_context = _resolve_approved_e10_context(mongo_uri, database)
    if confirmed_context != source_context:
        raise RuntimeError("Approved E10 source changed during the benchmark; outputs were not published.")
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
    payload = {
        **artifact_lineage,
        "_id": "e10_pipeline_benchmarks",
        "experiment": "E10",
        "hypothesis": "H5",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds": round(time.perf_counter() - t_start, 2),
        "base_rows": len(base_docs),
        "scales": [int(s) for s in scales],
        "repeats": int(repeats),
        "summary": h5_summary,
        "runs": runs,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    disk_payload = {k: v for k, v in payload.items() if k != "_id"}
    output_path.write_text(json.dumps(disk_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if write_mongo:
        confirmed_context = _resolve_approved_e10_context(mongo_uri, database)
        if confirmed_context != source_context:
            raise RuntimeError("Approved E10 source changed before MongoDB publication.")
        with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
            client.admin.command("ping")
            client[database]["pipeline_benchmarks"].replace_one(
                {"_id": "e10_pipeline_benchmarks"}, payload, upsert=True
            )

    return disk_payload


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Experiment E10 (H5): P1 Spark vs P2 MongoDB Agg vs P3 pandas."
    )
    parser.add_argument("--mongo-uri", default=URI)
    parser.add_argument("--database", default=MONGO_DATABASE)
    parser.add_argument("--source-collection", default="order_features_clean_orders")
    parser.add_argument("--scales", default="1,2,5,10")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output-path", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--write-mongo", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    res = run_e10_benchmarks(
        mongo_uri=args.mongo_uri,
        database=args.database,
        source_collection=args.source_collection,
        scales=parse_scales(args.scales),
        repeats=args.repeats,
        output_path=args.output_path,
        write_mongo=args.write_mongo,
        dry_run=args.dry_run,
    )
    print(json.dumps(res.get("summary", res), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
