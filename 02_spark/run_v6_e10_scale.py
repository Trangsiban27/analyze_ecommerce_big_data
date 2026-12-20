"""Read-only E10 scale benchmark for the approved Olist snapshot.

The runner expands an already approved, order-level Spark projection into local
synthetic benchmark inputs at x1/x2/x5/x10. It never writes to MongoDB. Timed
work is the same grouped Spark DataFrame and pandas aggregation over identical
Parquet inputs; synthetic rows are not independent research observations.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
import threading
import time
import tracemalloc
from tempfile import TemporaryDirectory
from typing import Any

import pandas as pd
from pymongo import MongoClient
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from child_arrays import explode_valid_items
from spark_session import MONGO_DATABASE, URI, create_spark_session


ROOT = Path(__file__).resolve().parents[1]
PUBLICATION_PATH = ROOT / "artifacts/v6/research/g0-v6-label-split-mongo-publish-20261218-v7/publication.json"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/e10-scale-20261218-v1"
SINGLE_PARTITIONER = "com.mongodb.spark.sql.connector.read.partitioner.SinglePartitionPartitioner"
SCALES = (1, 2, 5, 10)
REPEATS = 3
GROUP_KEYS = ["purchase_year_month", "customer_state"]
VALUE_COLUMNS = [
    "order_count",
    "complete_revenue_orders",
    "gross_revenue_minor",
    "delivered_orders",
    "labeled_orders",
    "low_review_orders",
    "incomplete_revenue_orders",
]
RESULT_COLUMNS = GROUP_KEYS + VALUE_COLUMNS


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def read_scoped_collection(spark: SparkSession, collection: str) -> DataFrame:
    return (
        spark.read.format("mongodb")
        .option("database", MONGO_DATABASE)
        .option("collection", collection)
        .option("sampleSize", 20_000)
        .option("partitioner", SINGLE_PARTITIONER)
        .load()
    )


def file_bytes(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(
        item.stat().st_size
        for item in path.rglob("*")
        if item.is_file() and not item.name.endswith(".crc") and item.name != "_SUCCESS"
    )


def process_peak_rss_mb() -> float:
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux containers report KiB.
    return float(raw / (1024.0 * 1024.0) if platform.system() == "Darwin" else raw / 1024.0)


def physical_memory_record() -> dict[str, Any]:
    system = platform.system()
    if system == "Darwin":
        total = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip())
        source = "sysctl hw.memsize (host physical memory)"
    elif system == "Linux":
        with Path("/proc/meminfo").open(encoding="utf-8") as stream:
            line = next((line for line in stream if line.startswith("MemTotal:")), None)
        if line is None:
            raise RuntimeError("Could not read MemTotal from /proc/meminfo")
        total = int(line.split()[1]) * 1024
        source = "/proc/meminfo MemTotal (runtime-visible memory)"
    else:
        raise RuntimeError(f"Physical RAM capture is unsupported on {system}.")
    return {
        "physical_memory_bytes": total,
        "physical_memory_gib": round(total / (1024 ** 3), 3),
        "physical_memory_source": source,
    }


class HeapSampler:
    """Sample JVM heap used during a Spark action; direct/off-heap memory is excluded."""

    def __init__(self, spark: SparkSession, interval_seconds: float = 0.05):
        self.spark = spark
        self.interval_seconds = interval_seconds
        self.peak_mb = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)

    def _sample(self) -> None:
        runtime = self.spark._jvm.java.lang.Runtime.getRuntime()
        while not self._stop.is_set():
            try:
                used = int(runtime.totalMemory()) - int(runtime.freeMemory())
                self.peak_mb = max(self.peak_mb, used / (1024 * 1024))
            except Exception:
                pass
            self._stop.wait(self.interval_seconds)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_args):
        self._stop.set()
        self._thread.join(timeout=1)


def canonical_frame(path: Path) -> tuple[pd.DataFrame, str]:
    frame = pd.read_parquet(path, columns=RESULT_COLUMNS)
    frame = frame.sort_values(GROUP_KEYS, kind="mergesort", na_position="last").reset_index(drop=True)
    for column in VALUE_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="raise").astype("Int64")
    csv_bytes = frame.to_csv(index=False, lineterminator="\n", na_rep="<NULL>").encode("utf-8")
    return frame, hashlib.sha256(csv_bytes).hexdigest()


def compare_frames(left: pd.DataFrame, right: pd.DataFrame) -> dict[str, Any]:
    if list(left.columns) != RESULT_COLUMNS or list(right.columns) != RESULT_COLUMNS:
        return {"passed": False, "reason": "schema_mismatch"}
    if len(left) != len(right):
        return {"passed": False, "reason": "group_count_mismatch", "left": len(left), "right": len(right)}
    for key in GROUP_KEYS:
        a = left[key].astype("string").fillna("<NULL>").tolist()
        b = right[key].astype("string").fillna("<NULL>").tolist()
        if a != b:
            return {"passed": False, "reason": "group_key_mismatch", "column": key}
    for column in VALUE_COLUMNS:
        a = left[column].isna().to_numpy()
        b = right[column].isna().to_numpy()
        if not (a == b).all():
            return {"passed": False, "reason": "null_mask_mismatch", "column": column}
        non_null = ~a
        if not (left.loc[non_null, column].astype("int64").to_numpy()
                == right.loc[non_null, column].astype("int64").to_numpy()).all():
            return {"passed": False, "reason": "integer_value_mismatch", "column": column}
    return {"passed": True, "groups_compared": len(left), "integer_cells_compared": len(left) * len(VALUE_COLUMNS),
            "max_absolute_difference": 0}


def spark_aggregate(spark: SparkSession, input_path: Path, output_path: Path) -> None:
    source = spark.read.parquet(str(input_path)).select(
        "purchase_year_month", "customer_state", "total_price_minor", "total_freight_minor",
        "delivered", "label_main",
    ).filter(F.col("purchase_year_month").isNotNull() & F.col("customer_state").isNotNull())
    complete = F.col("total_price_minor").isNotNull() & F.col("total_freight_minor").isNotNull()
    gross = F.when(complete, F.col("total_price_minor") + F.col("total_freight_minor"))
    result = source.groupBy(*GROUP_KEYS).agg(
        F.count(F.lit(1)).cast("long").alias("order_count"),
        F.sum(F.when(complete, 1).otherwise(0)).cast("long").alias("complete_revenue_orders"),
        F.sum(gross).cast("long").alias("gross_revenue_minor"),
        F.sum(F.col("delivered").cast("long")).cast("long").alias("delivered_orders"),
        F.sum(F.when(F.col("label_main").isNotNull(), 1).otherwise(0)).cast("long").alias("labeled_orders"),
        F.sum(F.when(F.col("label_main") == 1, 1).otherwise(0)).cast("long").alias("low_review_orders"),
        F.sum(F.when(~complete, 1).otherwise(0)).cast("long").alias("incomplete_revenue_orders"),
    ).select(*RESULT_COLUMNS)
    result.write.mode("errorifexists").parquet(str(output_path))


def pandas_aggregate(input_path: Path, output_path: Path) -> None:
    source = pd.read_parquet(input_path, columns=[
        "purchase_year_month", "customer_state", "total_price_minor", "total_freight_minor", "delivered", "label_main",
    ])
    source = source.dropna(subset=GROUP_KEYS).copy()
    complete = source["total_price_minor"].notna() & source["total_freight_minor"].notna()
    source["gross_revenue_minor"] = (source["total_price_minor"] + source["total_freight_minor"]).where(complete)
    source["complete_revenue_flag"] = complete.astype("int64")
    source["delivered"] = source["delivered"].astype("int64")
    source["labeled_flag"] = source["label_main"].notna().astype("int64")
    source["low_review_flag"] = source["label_main"].eq(1).astype("int64")
    source["incomplete_revenue_flag"] = (~complete).astype("int64")
    result = source.groupby(GROUP_KEYS, as_index=False, sort=True, dropna=False).agg(
        order_count=("delivered", "size"),
        complete_revenue_orders=("complete_revenue_flag", "sum"),
        gross_revenue_minor=("gross_revenue_minor", lambda values: values.sum(min_count=1)),
        delivered_orders=("delivered", "sum"),
        labeled_orders=("labeled_flag", "sum"),
        low_review_orders=("low_review_flag", "sum"),
        incomplete_revenue_orders=("incomplete_revenue_flag", "sum"),
    )
    for column in VALUE_COLUMNS:
        values = pd.to_numeric(result[column], errors="coerce")
        result[column] = values.astype("Int64") if column == "gross_revenue_minor" else values.fillna(0).astype("int64")
    result = result[RESULT_COLUMNS].sort_values(GROUP_KEYS, kind="mergesort", na_position="last").reset_index(drop=True)
    result.to_parquet(output_path, index=False)


def validate_current_source(database: Any, spark: SparkSession, publication: dict[str, Any]) -> tuple[dict[str, str], dict[str, Any], DataFrame]:
    registry = database["source_manifest_registry"].find_one({"_id": "olist"})
    if not isinstance(registry, dict) or not (
        registry.get("status") == "READY"
        and registry.get("scope") == "RAW_DATASET"
        and registry.get("stage_status") == "REPAIRED"
        and registry.get("approval_status") == "APPROVED"
        and not registry.get("writer_lock_owner")
    ):
        raise RuntimeError("Olist registry must be unlocked READY/APPROVED/REPAIRED.")
    feature = (registry.get("feature_outputs") or {}).get("clean")
    if not isinstance(feature, dict) or not (
        feature.get("run_id") == registry.get("run_id")
        and str(feature.get("data_version")) == str(registry.get("data_version"))
        and feature.get("source_manifest_sha256") == registry.get("source_manifest_sha256")
        and feature.get("repair_run_id") == registry.get("repair_run_id")
        and feature.get("source_collection") == "clean_orders"
        and feature.get("output_collection") == "order_features_clean_orders"
        and isinstance(feature.get("feature_run_id"), str)
        and type(feature.get("row_count")) is int
    ):
        raise RuntimeError("Active clean-feature pointer is missing or stale.")
    lineage = {
        "source_run_id": str(registry.get("run_id", "")),
        "source_data_version": str(registry.get("data_version", "")),
        "source_manifest_sha256": str(registry.get("source_manifest_sha256", "")),
        "source_scope": str(registry.get("scope", "")),
        "source_stage_status": str(registry.get("stage_status", "")),
        "source_approval_status": str(registry.get("approval_status", "")),
        "repair_run_id": str(registry.get("repair_run_id", "")),
        "feature_run_id": str(feature.get("feature_run_id", "")),
        "protocol_sha256": str(publication.get("protocol_sha256", "")),
        "label_snapshot_id": str(publication.get("snapshot_id", "")),
    }
    expected_publication_lineage = {key: lineage[key] for key in (
        "source_run_id", "source_data_version", "source_manifest_sha256", "source_scope",
        "source_stage_status", "source_approval_status", "repair_run_id",
    )}
    if publication.get("status") != "PUBLISHED_COMPLETE" or publication.get("source_lineage") != expected_publication_lineage:
        raise RuntimeError("Published canonical label snapshot does not match the active approved source.")

    raw = read_scoped_collection(spark, "clean_orders").filter(
        (F.col("source_run_id") == lineage["source_run_id"])
        & (F.col("data_version").cast("string") == lineage["source_data_version"])
    ).select("order_id", "order_status", "customer", "timestamps", "items")
    return lineage, feature, raw


def build_base_input(spark: SparkSession, database: Any, publication: dict[str, Any], stage: Path) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    lineage, feature, raw = validate_current_source(database, spark, publication)
    raw = raw.persist()
    try:
        order_count = raw.count()
        order_ids = raw.select("order_id").distinct().count()
        registry = database["source_manifest_registry"].find_one({"_id": "olist"})
        if order_count != order_ids or order_count != int(registry["repair_output_collection_counts"]["clean_orders"]):
            raise RuntimeError("Approved clean order count or uniqueness differs from registry.")

        orders = raw.select(
            F.col("order_id").cast("string").alias("order_id"),
            F.lower(F.trim(F.col("order_status").cast("string"))).alias("order_status"),
            F.trim(F.col("customer.state").cast("string")).alias("customer_state"),
            F.date_format(F.col("timestamps.purchase").cast("timestamp"), "yyyy-MM").alias("purchase_year_month"),
        )
        item_rows = explode_valid_items(raw).withColumn(
            "price_minor", F.round(F.col("item_price") * 100).cast("long")
        ).withColumn("freight_minor", F.round(F.col("freight_value") * 100).cast("long"))
        item_keys = item_rows.groupBy("order_id", "order_item_id").count().filter(F.col("count") > 1).limit(1).count()
        if item_keys:
            raise RuntimeError("Duplicate order_id/order_item_id found during E10 source preparation.")
        item_agg = item_rows.groupBy("order_id").agg(
            F.countDistinct("order_item_id").cast("long").alias("item_count"),
            F.sum("price_minor").cast("long").alias("total_price_minor"),
            F.sum("freight_minor").cast("long").alias("total_freight_minor"),
        )
        labels = read_scoped_collection(spark, "v6_labels").filter(
            (F.col("snapshot_id") == lineage["label_snapshot_id"])
            & (F.col("record_type") == "CANONICAL_FIRST_VALID_REVIEW")
            & (F.col("source_run_id") == lineage["source_run_id"])
            & (F.col("source_data_version") == lineage["source_data_version"])
            & (F.col("source_manifest_sha256") == lineage["source_manifest_sha256"])
            & (F.col("source_stage_status") == "REPAIRED")
            & (F.col("source_approval_status") == "APPROVED")
            & (F.col("repair_run_id") == lineage["repair_run_id"])
        ).select(
            F.col("order_id").cast("string").alias("order_id"),
            F.when(
                (F.col("label_status") == "VALID") & F.col("label_main").cast("int").isin(0, 1),
                F.col("label_main").cast("int"),
            ).alias("label_main"),
        )
        features = read_scoped_collection(spark, feature["output_collection"]).filter(
            (F.col("source_run_id") == lineage["source_run_id"])
            & (F.col("data_version").cast("string") == lineage["source_data_version"])
            & (F.col("source_manifest_sha256") == lineage["source_manifest_sha256"])
            & (F.col("feature_run_id") == feature["feature_run_id"])
            & (F.col("source_collection") == "clean_orders")
        ).select(
            F.col("order_id").cast("string").alias("order_id"),
            F.trim(F.col("customer_state").cast("string")).alias("feature_customer_state"),
            F.lit(True).alias("feature_present"),
        )

        for frame, name, expected in (
            (labels, "labels", int(publication["label_document_count"])),
            (features, "features", int(feature["row_count"])),
        ):
            count = frame.count()
            distinct = frame.select("order_id").distinct().count()
            if count != expected or distinct != count:
                raise RuntimeError(f"Current {name} are not unique or do not match their registered count.")

        joined = orders.join(item_agg, "order_id", "left").join(labels, "order_id", "left").join(
            features, "order_id", "left"
        )
        joined_count = joined.count()
        joined_ids = joined.select("order_id").distinct().count()
        if joined_count != order_count or joined_ids != order_count:
            raise RuntimeError("Order-level E10 joins did not preserve one row per approved source order.")
        state_mismatches = joined.filter(
            F.col("feature_present")
            & (F.coalesce(F.trim(F.col("customer_state")), F.lit("<NULL>"))
               != F.coalesce(F.trim(F.col("feature_customer_state")), F.lit("<NULL>")))
        ).count()
        if state_mismatches:
            raise RuntimeError("Unexpected state mismatch in E10 preparation.")
        delivered_membership_mismatches = joined.filter(
            F.coalesce(F.col("order_status") == "delivered", F.lit(False))
            != F.coalesce(F.col("feature_present"), F.lit(False))
        ).count()
        if delivered_membership_mismatches:
            raise RuntimeError("Feature snapshot does not match delivered-order membership.")

        eligible = joined.filter(F.col("purchase_year_month").isNotNull() & F.col("customer_state").isNotNull())
        base_rows = eligible.count()
        if base_rows <= 0:
            raise RuntimeError("No eligible order rows are available for E10.")
        base = eligible.withColumn(
            "source_row_id", F.monotonically_increasing_id().cast("long")
        ).select(
            "source_row_id", "purchase_year_month", "customer_state", "total_price_minor", "total_freight_minor",
            F.coalesce(F.col("feature_present"), F.lit(False)).alias("delivered"), "label_main",
        )
        base_path = stage / "approved_base.parquet"
        base.write.mode("errorifexists").parquet(str(base_path))
        base_audit = {
            "approved_clean_orders": order_count,
            "unique_order_ids": order_ids,
            "canonical_label_rows": int(publication["label_document_count"]),
            "feature_rows": int(feature["row_count"]),
            "joined_order_rows": joined_count,
            "joined_unique_orders": joined_ids,
            "delivered_orders": joined.filter(F.col("order_status") == "delivered").count(),
            "feature_delivered_membership_mismatches": delivered_membership_mismatches,
            "feature_customer_state_mismatches": state_mismatches,
            "benchmark_eligible_orders": base_rows,
            "benchmark_groups_at_x1": int(base.select(*GROUP_KEYS).distinct().count()),
            "synthetic_scale_generation": "Each eligible order row is copied exactly N times with synthetic numeric keys; no Mongo writes and no source IDs in outputs.",
        }
        return base_path, base_audit, lineage
    finally:
        raw.unpersist()


def generate_scale_input(spark: SparkSession, base_path: Path, scale: int, target: Path) -> tuple[int, int, int]:
    source = spark.read.parquet(str(base_path))
    expanded = source.withColumn("replica_index", F.explode(F.sequence(F.lit(0), F.lit(scale - 1))))
    scaled = expanded.withColumn(
        "benchmark_order_id", (F.col("source_row_id") * F.lit(scale) + F.col("replica_index")).cast("long")
    ).select(
        "benchmark_order_id", "purchase_year_month", "customer_state", "total_price_minor", "total_freight_minor",
        "delivered", "label_main",
    )
    scaled_count = scaled.count()
    unique_ids = scaled.select("benchmark_order_id").distinct().count()
    expected = int(source.count()) * scale
    if scaled_count != expected or unique_ids != expected:
        raise RuntimeError(f"Synthetic key/cardinality invariant failed at x{scale}.")
    eligible = scaled.filter(F.col("purchase_year_month").isNotNull() & F.col("customer_state").isNotNull())
    eligible_count = eligible.count()
    eligible.write.mode("errorifexists").parquet(str(target))
    return scaled_count, unique_ids, eligible_count


def run(output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite E10 evidence directory: {output}")
    if not URI or not os.getenv("MONGO_URI"):
        raise RuntimeError("Set MONGO_URI to the scoped read-only analytics principal.")
    publication = json.loads(PUBLICATION_PATH.read_text(encoding="utf-8"))
    mongo = MongoClient(URI, serverSelectionTimeoutMS=5_000, connectTimeoutMS=5_000)
    spark: SparkSession | None = None
    output.mkdir(parents=True, exist_ok=False)
    try:
        mongo.admin.command("ping")
        spark = create_spark_session("v6-e10-scale-approved-olist")
        spark.conf.set("spark.sql.execution.arrow.pyspark.enabled", "false")
        spark.conf.set("spark.sql.session.timeZone", "UTC")
        database = mongo[MONGO_DATABASE]
        registry_before = database["source_manifest_registry"].find_one({"_id": "olist"})
        with TemporaryDirectory(prefix=".e10-scale-", dir=output) as temp_name:
            stage = Path(temp_name)
            base_path, base_audit, lineage = build_base_input(spark, database, publication, stage)
            scale_rows: list[dict[str, Any]] = []
            run_rows: list[dict[str, Any]] = []
            parity_by_scale: dict[str, Any] = {}
            baseline_totals: dict[str, int] | None = None
            for scale in SCALES:
                input_path = stage / f"scale_x{scale}" / "input.parquet"
                input_path.parent.mkdir(parents=True, exist_ok=True)
                scaled_count, unique_ids, eligible_count = generate_scale_input(spark, base_path, scale, input_path)
                trial_paths: dict[str, list[Path]] = {"spark": [], "pandas": []}
                for engine in ("spark", "pandas"):
                    warm_output = stage / "warmups" / f"{engine}_x{scale}.parquet"
                    warm_output.parent.mkdir(parents=True, exist_ok=True)
                    if engine == "spark":
                        spark_aggregate(spark, input_path, warm_output)
                    else:
                        pandas_aggregate(input_path, warm_output)
                    # Warm-up result is deliberately excluded from the evidence rows.
                    if warm_output.is_dir():
                        import shutil
                        shutil.rmtree(warm_output)
                    else:
                        warm_output.unlink(missing_ok=True)

                engine_orders = [("spark", "pandas"), ("pandas", "spark"), ("spark", "pandas")]
                for repetition, order in enumerate(engine_orders, start=1):
                    for position, engine in enumerate(order, start=1):
                        trial_dir = stage / "trials" / f"x{scale}" / f"{engine}-{repetition}"
                        trial_dir.mkdir(parents=True, exist_ok=False)
                        target = trial_dir / "result.parquet"
                        if engine == "spark":
                            sampler = HeapSampler(spark)
                            started = time.perf_counter()
                            with sampler:
                                spark_aggregate(spark, input_path, target)
                            elapsed = time.perf_counter() - started
                            python_peak_mb = None
                            jvm_peak_mb = sampler.peak_mb
                        else:
                            tracemalloc.start()
                            started = time.perf_counter()
                            pandas_aggregate(input_path, target)
                            elapsed = time.perf_counter() - started
                            _, peak_bytes = tracemalloc.get_traced_memory()
                            tracemalloc.stop()
                            python_peak_mb = peak_bytes / (1024 * 1024)
                            jvm_peak_mb = None
                        trial_paths[engine].append(target)
                        run_rows.append({
                            "scale": scale,
                            "engine": engine,
                            "repetition": repetition,
                            "order_in_repetition": position,
                            "elapsed_seconds_read_aggregate_write": round(elapsed, 6),
                            "input_rows": scaled_count,
                            "eligible_input_rows": eligible_count,
                            "input_bytes": file_bytes(input_path),
                            "output_bytes": file_bytes(target),
                            "python_tracemalloc_peak_mb": round(python_peak_mb, 3) if python_peak_mb is not None else None,
                            "spark_jvm_peak_used_heap_mb": round(jvm_peak_mb, 3) if jvm_peak_mb is not None else None,
                            "process_peak_rss_mb_cumulative": round(process_peak_rss_mb(), 3),
                        })

                first_engine_frames: dict[str, pd.DataFrame] = {}
                engine_hashes: dict[str, list[str]] = {}
                all_frames: list[pd.DataFrame] = []
                for engine, paths in trial_paths.items():
                    engine_frames = []
                    engine_digests = []
                    for path in paths:
                        frame, digest = canonical_frame(path)
                        engine_frames.append(frame)
                        engine_digests.append(digest)
                    first_engine_frames[engine] = engine_frames[0]
                    engine_hashes[engine] = engine_digests
                    all_frames.extend(engine_frames)
                parity = compare_frames(first_engine_frames["spark"], first_engine_frames["pandas"])
                consistent = len(set(engine_hashes["spark"] + engine_hashes["pandas"])) == 1
                if not parity.get("passed") or not consistent:
                    raise RuntimeError(f"Spark/Pandas E10 parity or repeated-output consistency failed at x{scale}: {parity}")
                totals = {column: int(first_engine_frames["spark"][column].sum()) for column in VALUE_COLUMNS}
                if baseline_totals is None:
                    baseline_totals = totals
                expected_linear = {key: value * scale for key, value in baseline_totals.items()}
                linear_checks = {key: totals.get(key) == value for key, value in expected_linear.items()}
                if not all(linear_checks.values()):
                    raise RuntimeError(f"Scale x{scale} totals are not linear copies of x1: {linear_checks}")
                scale_rows.append({
                    "scale": scale,
                    "synthetic_order_rows": scaled_count,
                    "distinct_synthetic_order_keys": unique_ids,
                    "eligible_order_rows": eligible_count,
                    "groups": len(first_engine_frames["spark"]),
                    "gross_revenue_minor": totals["gross_revenue_minor"],
                    "labeled_orders": totals["labeled_orders"],
                    "low_review_orders": totals["low_review_orders"],
                    "spark_pandas_parity": True,
                    "repeat_output_hashes_consistent": consistent,
                    "aggregate_sha256": engine_hashes["spark"][0],
                    "linear_copy_totals_pass": all(linear_checks.values()),
                })
                parity_by_scale[str(scale)] = {
                    **parity,
                    "all_six_timed_outputs_same_sha256": consistent,
                    "spark_output_sha256_by_repeat": engine_hashes["spark"],
                    "pandas_output_sha256_by_repeat": engine_hashes["pandas"],
                    "linear_copy_checks": linear_checks,
                }

            # Re-resolve source and compare its relevant generation pointers after all reads.
            registry_after = database["source_manifest_registry"].find_one({"_id": "olist"})
            stable = all(
                registry_after.get(key) == registry_before.get(key)
                for key in ("status", "scope", "stage_status", "approval_status", "run_id", "data_version",
                            "source_manifest_sha256", "repair_run_id", "writer_lock_owner")
            )
            feature_after = (registry_after or {}).get("feature_outputs", {}).get("clean", {})
            feature_before = (registry_before or {}).get("feature_outputs", {}).get("clean", {})
            stable = stable and all(feature_after.get(key) == feature_before.get(key) for key in (
                "feature_run_id", "row_count", "repair_run_id", "source_manifest_sha256",
            ))
            if not stable:
                raise RuntimeError("Approved source/feature generation changed during E10 read run.")

            scale_frame = pd.DataFrame(scale_rows)
            run_frame = pd.DataFrame(run_rows)
            scale_frame.to_csv(output / "scale_summary.csv", index=False)
            run_frame.to_csv(output / "runs.csv", index=False)
            medians = {
                engine: {
                    str(scale): {
                        "median_seconds": round(float(run_frame.loc[
                            (run_frame["engine"] == engine) & (run_frame["scale"] == scale),
                            "elapsed_seconds_read_aggregate_write",
                        ].median()), 6),
                        "median_output_bytes": int(run_frame.loc[
                            (run_frame["engine"] == engine) & (run_frame["scale"] == scale), "output_bytes"
                        ].median()),
                        "median_python_tracemalloc_peak_mb": (
                            round(float(run_frame.loc[
                                (run_frame["engine"] == engine) & (run_frame["scale"] == scale),
                                "python_tracemalloc_peak_mb",
                            ].median()), 3) if engine == "pandas" else None
                        ),
                        "median_spark_jvm_peak_used_heap_mb": (
                            round(float(run_frame.loc[
                                (run_frame["engine"] == engine) & (run_frame["scale"] == scale),
                                "spark_jvm_peak_used_heap_mb",
                            ].median()), 3) if engine == "spark" else None
                        ),
                    }
                    for scale in SCALES
                }
                for engine in ("spark", "pandas")
            }
            checks = {
                "active_source_is_approved_repaired_and_unlocked": True,
                "published_label_snapshot_matches_current_source": True,
                "one_row_per_order_after_item_label_feature_joins": base_audit["joined_order_rows"] == base_audit["joined_unique_orders"],
                "feature_snapshot_matches_delivered_orders": base_audit["feature_delivered_membership_mismatches"] == 0,
                "feature_state_matches_order_snapshot": base_audit["feature_customer_state_mismatches"] == 0,
                "synthetic_cardinality_unique_at_every_scale": all(row["synthetic_order_rows"] == row["distinct_synthetic_order_keys"] for row in scale_rows),
                "linear_copy_aggregate_totals_at_every_scale": all(row["linear_copy_totals_pass"] for row in scale_rows),
                "spark_and_pandas_integer_parity_at_every_scale": all(row["spark_pandas_parity"] for row in scale_rows),
                "all_six_repeated_outputs_identical_at_every_scale": all(row["repeat_output_hashes_consistent"] for row in scale_rows),
                "source_pointer_stable_for_entire_read_run": stable,
                "mongo_no_writes_performed": True,
            }
            if not all(checks.values()):
                raise RuntimeError(f"E10 acceptance checks failed: {[key for key, value in checks.items() if not value]}")
            acceptance = {
                "artifact_id": "v6-e10-current-lineage-repeated-20261219-v2",
                "status": "PASS_FULL_SNAPSHOT_LOCAL_SCALE_BENCHMARK",
                "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "read_only": True,
                "mongo_write_attempted": False,
                "task": "Order count, complete-only gross revenue (integer minor units), delivered-feature row count, valid canonical review and low-review counts by purchase month and customer state.",
                "source_lineage": lineage,
                "source_audit": base_audit,
                "benchmark_scales": [1, 2, 5, 10],
                "timed_repeats_per_engine_scale": REPEATS,
                "warmups_per_engine_scale": 1,
                "runtime": {
                    "spark_version": spark.version,
                    "python_version": platform.python_version(),
                    "pandas_version": pd.__version__,
                    "host_system": platform.system(),
                    "host_machine": platform.machine(),
                    "spark_master": spark.sparkContext.master,
                    "spark_shuffle_partitions": spark.conf.get("spark.sql.shuffle.partitions"),
                    "mongo_read_partitioner": SINGLE_PARTITIONER,
                    "host_cpu_count": os.cpu_count(),
                    **physical_memory_record(),
                    "hardware_scope": f"one local {platform.system()} host ({platform.machine()}); no multi-node cluster",
                },
                "timing_scope": "Read the already-generated identical Parquet input, aggregate, write Parquet output; excludes Spark startup, Mongo extraction, and synthetic scale generation.",
                "memory_scope": "Pandas Python tracemalloc excludes native allocations; Spark JVM heap excludes off-heap/direct buffers; process RSS is cumulative high-water.",
                "medians": medians,
                "scale_summary": scale_rows,
                "parity": parity_by_scale,
                "checks": checks,
                "study_limits": [
                    "x2/x5/x10 inputs duplicate each approved source row with a unique synthetic key; they are load replicas, not independent customers/orders or additional research observations.",
                    f"Spark ran with master {spark.sparkContext.master} on one local {platform.system()} host; this does not establish cluster scale-out, fault tolerance, or production performance.",
                    "This retrospective grouped task includes outcome fields for benchmark parity only; they must not be used as A_core prediction features.",
                    "Review-derived metrics apply only to the approved canonical H=60 label snapshot; online E19 remains NOT_EVALUABLE_YET.",
                ],
                "runner": str(Path(__file__).relative_to(ROOT)),
                "runner_sha256": sha256_file(Path(__file__)),
                "publication_sha256": sha256_file(PUBLICATION_PATH),
            }
            acceptance["artifact_sha256"] = {
                "scale_summary.csv": sha256_file(output / "scale_summary.csv"),
                "runs.csv": sha256_file(output / "runs.csv"),
            }
            write_json(output / "acceptance.json", acceptance)
            report_rows = "\n".join(
                f"| ×{row['scale']} | {row['synthetic_order_rows']:,} | {row['groups']:,} | "
                f"{medians['spark'][str(row['scale'])]['median_seconds']:.4f} | "
                f"{medians['pandas'][str(row['scale'])]['median_seconds']:.4f} | PASS |"
                for row in scale_rows
            )
            report = f"""# V6 E10 · Spark DataFrame và pandas theo quy mô

**Trạng thái:** `PASS_FULL_SNAPSHOT_LOCAL_SCALE_BENCHMARK`; bốn quy mô ×1/×2/×5/×10 đều có 3 lượt đo mỗi engine, parity số nguyên tuyệt đối và kiểm tra tính nhất quán giữa các lượt.

## Kết quả

| Scale | Dòng benchmark | Nhóm đầu ra | Spark median (giây) | pandas median (giây) | Parity |
|---:|---:|---:|---:|---:|---|
{report_rows}

Input gốc có {base_audit['benchmark_eligible_orders']:,} đơn đủ tháng và bang trong snapshot `clean_orders` được duyệt. Tổng đầu ra doanh thu chỉ cộng đơn có đủ cả giá hàng và phí vận chuyển, theo đơn vị tiền nhỏ nhất (minor units); đơn thiếu vẫn được giữ trong `order_count` và đếm riêng.

## Phương pháp và giới hạn

- Cùng input Parquet, cùng phép group theo tháng đặt hàng và bang khách hàng, cùng bảy chỉ số. Đo thời gian bao gồm đọc Parquet, tổng hợp và ghi Parquet; loại Spark startup, trích xuất Mongo và bước nhân bản tải khỏi thời gian.
- Mỗi engine chạy một warm-up và ba lần đo xen kẽ. Acceptance ghi số CPU/RAM vật lý host; memory của tác vụ vẫn tách Python traced memory, JVM heap và process RSS, kèm giới hạn của từng bộ đo.
- ×2/×5/×10 là bản sao tải có khóa số tổng hợp duy nhất, không phải đơn hay khách hàng độc lập; tuyệt đối không dùng bản sao làm tăng cỡ mẫu nghiên cứu.
- Spark master `{spark.sparkContext.master}` chạy trên một máy `{platform.system()} {platform.machine()}` cục bộ. Đây không phải bằng chứng scale-out cụm, fault tolerance hoặc SLA production. Các trường review/giao hàng chỉ phục vụ tác vụ benchmark hồi cứu, không phải feature A_core.

## Nguồn và lineage

Source run `{lineage['source_run_id']}`, repair `{lineage['repair_run_id']}`, feature `{lineage['feature_run_id']}`, snapshot nhãn `{lineage['label_snapshot_id']}`. Chỉ đọc collections đã duyệt; MongoDB không được ghi. Artifact không chứa order ID hoặc input dòng đơn.

Chi tiết từng lượt và hash đầu ra ở [runs.csv](runs.csv), [scale_summary.csv](scale_summary.csv) và [acceptance.json](acceptance.json).
"""
            (output / "report.md").write_text(report, encoding="utf-8")
            acceptance["artifact_sha256"]["report.md"] = sha256_file(output / "report.md")
            write_json(output / "acceptance.json", acceptance)
            write_json(output / "manifest.json", {
                "artifact_id": acceptance["artifact_id"],
                "status": acceptance["status"],
                "generated_at_utc": acceptance["generated_at_utc"],
                "source_lineage": lineage,
                "runner_sha256": acceptance["runner_sha256"],
                "artifacts_sha256": {
                    **acceptance["artifact_sha256"],
                    "acceptance.json": sha256_file(output / "acceptance.json"),
                },
            })
        return acceptance
    finally:
        if spark is not None:
            spark.stop()
        mongo.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = run(args.output.resolve())
    print(json.dumps({
        "artifact_id": result["artifact_id"],
        "status": result["status"],
        "source_audit": result["source_audit"],
        "scale_summary": result["scale_summary"],
        "medians": result["medians"],
        "checks": result["checks"],
    }, indent=2))


if __name__ == "__main__":
    main()
