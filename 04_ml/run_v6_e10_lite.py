"""Run the V6 E10-lite parity benchmark with local Spark DataFrame and pandas."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import resource
import threading
import time
import tracemalloc
from tempfile import TemporaryDirectory

import pandas as pd
from pyspark.sql import SparkSession, functions as F

from preflight_v6 import write_json
from v6_development_protocol import validate_source_lineage
from v6_exposure import sha_file


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_G0 = ROOT / "artifacts/v6/research/g0-development-probe"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/e10-lite-v1"
TASK_COLUMNS = ["order_id", "purchase_year_month", "customer_state", "total_price_minor",
                "total_freight_minor", "matured", "label_main"]


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_hashes(root: Path, expected: dict[str, str]) -> None:
    for name, digest in expected.items():
        if sha_file(root / name) != digest:
            raise ValueError(f"Input artifact hash mismatch: {root / name}.")


def prepare_input(g0: Path, output: Path) -> tuple[pd.DataFrame, dict]:
    protocol = load_json(g0 / "protocol_manifest.json")
    verify_hashes(g0, protocol["artifacts_sha256"])
    source_lineage = validate_source_lineage(protocol.get("source_lineage"), "G0 protocol")
    split_manifest = load_json(g0 / "split_manifest.json")
    if validate_source_lineage(split_manifest.get("source_lineage"), "G0 split manifest") != source_lineage:
        raise ValueError("G0 split manifest source lineage differs from its protocol.")
    features = pd.read_parquet(g0 / "development_a_core.parquet")
    labels = pd.read_parquet(g0 / "development_labels.parquet")
    memberships = pd.read_parquet(g0 / "development_membership.parquet",
                                  filters=[("horizon_days", "=", 60)])
    memberships = memberships.loc[memberships["split"].isin(["train", "val_tune", "val_calibrate"])].copy()
    for frame, keys, name in ((features, ["order_id"], "A_core"), (labels, ["order_id"], "labels"),
                              (memberships, ["order_id"], "H60 membership")):
        if frame.duplicated(keys).any() or frame[keys].isna().any().any():
            raise ValueError(f"{name} is not one row per order.")
    if set(features["order_id"]) != set(labels["order_id"]) or set(features["order_id"]) != set(memberships["order_id"]):
        raise ValueError("G0 feature, label and H60 membership order IDs differ.")
    feature_frame = features[["order_id", "customer_state", "total_price", "total_freight"]]
    label_dates = labels[["order_id", "order_purchase_timestamp"]].copy()
    label_dates["purchase_year_month"] = pd.to_datetime(label_dates["order_purchase_timestamp"]).dt.strftime("%Y-%m")
    label_frame = memberships[["order_id", "matured", "label_main"]].merge(label_dates[["order_id", "purchase_year_month"]],
                                                                             on="order_id", validate="one_to_one")
    task = feature_frame.merge(label_frame, on="order_id", validate="one_to_one")
    task["total_price_minor"] = (pd.to_numeric(task.pop("total_price"), errors="coerce") * 100).round().astype("Int64")
    task["total_freight_minor"] = (pd.to_numeric(task.pop("total_freight"), errors="coerce") * 100).round().astype("Int64")
    task["matured"] = task["matured"].astype(bool)
    task["label_main"] = task["label_main"].astype("Int8")
    task = task[TASK_COLUMNS].sort_values("order_id", ignore_index=True)
    if len(task) != len(features) or task["order_id"].duplicated().any():
        raise ValueError("E10-lite input changed order cardinality.")
    qa = {"n_orders": len(task), "n_groups_expected": int(task.dropna(subset=["customer_state"])[["purchase_year_month", "customer_state"]].drop_duplicates().shape[0]),
          "n_missing_state": int(task["customer_state"].isna().sum()),
          "n_missing_label": int(task["label_main"].isna().sum()),
          "n_incomplete_revenue_orders": int((task["total_price_minor"].isna() | task["total_freight_minor"].isna()).sum()),
          "source_price_freight_minor": {"price": int(task["total_price_minor"].sum()),
                                          "freight": int(task["total_freight_minor"].sum())},
          "H_primary_days": 60, "split_scope": "G0 development only; train + val_tune + val_calibrate",
          "source_lineage": source_lineage}
    task.to_parquet(output, index=False)
    return task, {**qa, "input_sha256": sha_file(output), "input_bytes": output.stat().st_size}


def pandas_aggregate(input_path: Path, output_path: Path) -> tuple[int, float]:
    source = pd.read_parquet(input_path, columns=TASK_COLUMNS)
    source = source.dropna(subset=["purchase_year_month", "customer_state"])
    source["gross_revenue_minor"] = source["total_price_minor"] + source["total_freight_minor"]
    source["labeled_flag"] = source["label_main"].notna().astype("int64")
    source["low_review_flag"] = source["label_main"].fillna(0).astype("int64")
    source["incomplete_revenue_flag"] = source["gross_revenue_minor"].isna().astype("int64")
    result = (source.groupby(["purchase_year_month", "customer_state"], as_index=False, sort=True)
              .agg(order_count=("order_id", "size"),
                   gross_revenue_minor=("gross_revenue_minor", lambda values: values.sum(min_count=1)),
                   matured_orders=("matured", "sum"), labeled_orders=("labeled_flag", "sum"),
                   low_review_orders=("low_review_flag", "sum"),
                   incomplete_revenue_orders=("incomplete_revenue_flag", "sum")))
    result["order_count"] = result["order_count"].astype("int64")
    result["gross_revenue_minor"] = result["gross_revenue_minor"].astype("int64")
    result["matured_orders"] = result["matured_orders"].astype("int64")
    result["labeled_orders"] = result["labeled_orders"].astype("int64")
    result["low_review_orders"] = result["low_review_orders"].astype("int64")
    result["incomplete_revenue_orders"] = result["incomplete_revenue_orders"].astype("int64")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_parquet(output_path, index=False)
    return len(result), float(result["gross_revenue_minor"].sum())


def spark_aggregate(spark: SparkSession, input_path: Path, output_path: Path) -> tuple[int, float]:
    source = spark.read.parquet(str(input_path)).select(*TASK_COLUMNS)
    source = source.filter(F.col("purchase_year_month").isNotNull() & F.col("customer_state").isNotNull())
    gross = F.col("total_price_minor") + F.col("total_freight_minor")
    result = source.groupBy("purchase_year_month", "customer_state").agg(
        F.count(F.lit(1)).cast("long").alias("order_count"),
        F.sum(gross).cast("long").alias("gross_revenue_minor"),
        F.sum(F.col("matured").cast("long")).alias("matured_orders"),
        F.sum(F.when(F.col("label_main").isNotNull(), 1).otherwise(0)).cast("long").alias("labeled_orders"),
        F.sum(F.when(F.col("label_main") == 1, 1).otherwise(0)).cast("long").alias("low_review_orders"),
        F.sum(F.when(gross.isNull(), 1).otherwise(0)).cast("long").alias("incomplete_revenue_orders"),
    ).select("purchase_year_month", "customer_state", "order_count", "gross_revenue_minor",
             "matured_orders", "labeled_orders", "low_review_orders", "incomplete_revenue_orders")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.persist()
    try:
        totals = result.agg(F.count(F.lit(1)).alias("groups"), F.sum("gross_revenue_minor").alias("total")).first()
        result.coalesce(1).write.mode("overwrite").parquet(str(output_path))
        return int(totals["groups"]), float(totals["total"] or 0)
    finally:
        result.unpersist()


class HeapSampler:
    """Sample JVM heap usage while a Spark action runs; excludes native/direct buffers."""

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


def process_peak_rss_mb() -> float:
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return float(raw / (1024 * 1024)) if platform.system() == "Darwin" else float(raw / 1024)


def file_bytes(path: Path) -> int:
    if not path.is_dir():
        return path.stat().st_size
    return sum(file.stat().st_size for file in path.rglob("*") if file.is_file() and
               not file.name.endswith(".crc") and file.name != "_SUCCESS")


def run(g0: Path, output: Path, repeats: int = 3) -> None:
    if output.exists():
        raise FileExistsError(f"E10-lite output already exists: {output}")
    if repeats < 3:
        raise ValueError("E10-lite requires at least three timed repetitions.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="olist-v6-e10-lite-", dir=output.parent) as temporary:
        stage = Path(temporary)
        input_path = stage / "benchmark_input.parquet"
        task, input_audit = prepare_input(g0, input_path)
        spark_start = time.perf_counter()
        spark = (SparkSession.builder.master("local[2]").appName("olist-v6-e10-lite")
                 .config("spark.ui.enabled", "false").config("spark.sql.shuffle.partitions", "2")
                 .config("spark.driver.host", "127.0.0.1").config("spark.sql.session.timeZone", "UTC")
                 .getOrCreate())
        spark_start_seconds = time.perf_counter() - spark_start
        spark_version = spark.version
        runs = []
        latest_outputs = {}
        try:
            # One warm-up per engine is excluded from the timed sample.
            warm = stage / "warmup"
            spark_aggregate(spark, input_path, warm / "spark")
            tracemalloc.start()
            pandas_aggregate(input_path, warm / "pandas.parquet")
            tracemalloc.stop()
            for repetition in range(1, repeats + 1):
                engine_order = ("spark", "pandas") if repetition % 2 else ("pandas", "spark")
                for engine in engine_order:
                    trial_dir = stage / "trials" / f"{engine}-{repetition}"
                    target = trial_dir / "result.parquet" if engine == "pandas" else trial_dir / "result"
                    tracemalloc.start()
                    sampler = HeapSampler(spark) if engine == "spark" else None
                    started = time.perf_counter()
                    if sampler:
                        with sampler:
                            groups, total_revenue = spark_aggregate(spark, input_path, target)
                    else:
                        groups, total_revenue = pandas_aggregate(input_path, target)
                    elapsed = time.perf_counter() - started
                    _, peak_python = tracemalloc.get_traced_memory()
                    tracemalloc.stop()
                    runs.append({"engine": engine, "repetition": repetition, "order_in_repetition": engine_order.index(engine) + 1,
                                 "elapsed_seconds_read_compute_write": elapsed, "output_groups": groups,
                                 "gross_revenue_minor": int(total_revenue), "input_bytes": input_path.stat().st_size,
                                 "output_bytes": file_bytes(target), "python_tracemalloc_peak_mb": peak_python / (1024 * 1024),
                                 "process_peak_rss_mb_cumulative": process_peak_rss_mb(),
                                 "spark_jvm_peak_used_heap_mb": sampler.peak_mb if sampler else None})
                    latest_outputs[engine] = target
        finally:
            spark.stop()

        pandas_result = pd.read_parquet(latest_outputs["pandas"])
        spark_result = pd.read_parquet(latest_outputs["spark"])
        group_keys = ["purchase_year_month", "customer_state"]
        sort_cols = group_keys
        pandas_result = pandas_result.sort_values(sort_cols, ignore_index=True)
        spark_result = spark_result.sort_values(sort_cols, ignore_index=True)
        numeric_columns = ["order_count", "gross_revenue_minor", "matured_orders", "labeled_orders",
                           "low_review_orders", "incomplete_revenue_orders"]
        pandas_keys = pandas_result[group_keys].astype("string")
        spark_keys = spark_result[group_keys].astype("string")
        if not pandas_keys.equals(spark_keys):
            raise ValueError("Spark and pandas group keys differ.")
        spark_values = spark_result[numeric_columns].astype("Int64")
        pandas_values = pandas_result[numeric_columns].astype("Int64")
        nulls_match = spark_values.isna().equals(pandas_values.isna())
        diff = spark_values.fillna(0).astype("int64") - pandas_values.fillna(0).astype("int64")
        parity = {"passed": bool(nulls_match and diff.eq(0).all().all()), "n_groups": len(diff),
                  "n_numeric_cells_compared": int(diff.size), "max_abs_numeric_difference": int(diff.abs().to_numpy().max()) if diff.size else 0,
                  "matching_null_cells": int(pandas_values.isna().to_numpy().sum()) if nulls_match else None}
        if not parity["passed"]:
            raise ValueError(f"E10-lite aggregation output parity failed: {parity}.")
        summaries = {}
        for engine, values in pd.DataFrame(runs).groupby("engine"):
            summaries[engine] = {"runs": len(values), "median_seconds": float(values["elapsed_seconds_read_compute_write"].median()),
                                 "min_seconds": float(values["elapsed_seconds_read_compute_write"].min()),
                                 "max_seconds": float(values["elapsed_seconds_read_compute_write"].max()),
                                 "median_output_bytes": int(values["output_bytes"].median()),
                                 "median_python_tracemalloc_peak_mb": float(values["python_tracemalloc_peak_mb"].median()),
                                 "median_jvm_peak_used_heap_mb": float(values["spark_jvm_peak_used_heap_mb"].dropna().median()) if values["spark_jvm_peak_used_heap_mb"].notna().any() else None}
        g0_manifest = load_json(g0 / "protocol_manifest.json")
        summary = {"run_id": "v6-e10-lite-spark-pandas-g0-h60-r1", "status": "MEASURED_V6_DEVELOPMENT",
                   "scope": "P0 E10-lite; same monthly-by-state aggregation; local single machine",
                   "task": "order count, gross revenue for rows with both price and freight observed, matured orders, labeled orders and low-review orders by purchase year-month and customer state",
                   "data_scope": "G0 development only; H=60 membership; no test records",
                   "source_lineage": input_audit["source_lineage"],
                   "n_input_orders": input_audit["n_orders"], "n_output_groups": parity["n_groups"],
                   "input_audit": input_audit, "output_parity": parity, "engine_summary": summaries,
                   "spark_startup_seconds_excluded_from_timed_runs": spark_start_seconds,
                   "repeats": repeats, "warmups_per_engine": 1,
                   "timing_scope": "read Parquet + aggregate + write Parquet; excludes SparkSession startup and source preparation",
                   "memory_scope": "Python tracemalloc excludes native PyArrow; JVM heap sampler excludes off-heap/direct memory; process RSS is cumulative run-level high-water, not engine-isolated",
                   "environment": {"os": platform.platform(), "python": platform.python_version(), "pandas": pd.__version__,
                                   "spark": spark_version, "java_home": os.environ.get("JAVA_HOME"),
                                   "spark_master": "local[2]", "shuffle_partitions": 2,
                                   "spark_session_timezone": spark.conf.get("spark.sql.session.timeZone")},
                   "g0_protocol_sha256": sha_file(g0 / "protocol_manifest.json"),
                   "g0_source_data_sha256": g0_manifest["data_sha256"],
                   "input_parquet_sha256": input_audit["input_sha256"]}

        artifact = stage / "artifact"
        artifact.mkdir(parents=True, exist_ok=False)
        pd.DataFrame(runs).to_csv(artifact / "runs.csv", index=False)
        pandas_result.to_csv(artifact / "pandas_aggregate.csv", index=False)
        spark_result.to_csv(artifact / "spark_aggregate.csv", index=False)
        pd.DataFrame([{**{key: pandas_result.iloc[index][key] for key in group_keys},
                       **{f"{name}_difference": int(diff.iloc[index][name]) for name in numeric_columns}}
                      for index in range(len(diff))]).to_csv(artifact / "parity_detail.csv", index=False)
        write_json(artifact / "e10_summary.json", summary)
        (artifact / "report.md").write_text(report_text(summary, pd.DataFrame(runs)), encoding="utf-8")
        code_files = [Path(__file__), ROOT / "04_ml/preflight_v6.py",
                      ROOT / "04_ml/v6_development_protocol.py", ROOT / "04_ml/v6_exposure.py"]
        manifest = {**summary,
                    "v6_spec_sha256": sha_file(ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"),
                    "code_sha256": {str(path.relative_to(ROOT)): sha_file(path) for path in code_files},
                    "artifact_sha256": {path.name: sha_file(path) for path in sorted(artifact.iterdir()) if path.is_file()}}
        write_json(artifact / "e10_manifest.json", manifest)
        artifact.rename(output)
    print(json.dumps({"engine_summary": summaries, "output_parity": parity, "artifact": str(output)}, indent=2))


def report_text(summary: dict, runs: pd.DataFrame) -> str:
    lines = [
        "# E10-lite V6 · Spark DataFrame so với pandas",
        "",
        f"Tác vụ: {summary['task']}. Chạy trên {summary['n_input_orders']:,} đơn development H=60 và {summary['n_output_groups']:,} nhóm. Hai engine đọc cùng Parquet đã kiểm tra one-row-per-order; đầu ra parity: **{summary['output_parity']['passed']}**, {summary['output_parity']['n_numeric_cells_compared']:,} ô số khớp, sai số tuyệt đối lớn nhất {summary['output_parity']['max_abs_numeric_difference']}.",
        "",
        "## Runtime",
        "",
        "Thời gian bao gồm đọc Parquet, tổng hợp và ghi Parquet; không gồm tạo SparkSession và chuẩn bị bảng đầu vào. Có một warm-up mỗi engine và ba lần đo luân phiên thứ tự chạy.",
        "",
        "| Engine | Lần đo | Median giây | Min | Max | Median output bytes | Median Python traced peak MB | Median JVM heap used MB |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for engine, group in runs.groupby("engine"):
        summary_engine = summary["engine_summary"][engine]
        jvm = summary_engine["median_jvm_peak_used_heap_mb"]
        jvm_text = f"{jvm:.2f}" if jvm is not None else "—"
        lines.append(f"| {engine} | {len(group)} | {summary_engine['median_seconds']:.4f} | {summary_engine['min_seconds']:.4f} | {summary_engine['max_seconds']:.4f} | {summary_engine['median_output_bytes']:,} | {summary_engine['median_python_tracemalloc_peak_mb']:.2f} | {jvm_text} |")
    lines += [
        "",
        "## Cấu hình và giới hạn đo",
        "",
        f"Spark `{summary['environment']['spark']}` / Java 17, `{summary['environment']['spark_master']}`, {summary['environment']['shuffle_partitions']} shuffle partitions; pandas {summary['environment']['pandas']}. SparkSession khởi động trong {summary['spark_startup_seconds_excluded_from_timed_runs']:.2f}s và không tính vào runtime. I/O báo bằng kích thước input/output Parquet.",
        summary["memory_scope"],
        f"{summary['input_audit']['n_incomplete_revenue_orders']:,} đơn thiếu giá hoặc cước. Tổng doanh thu chỉ cộng đơn có cả hai thành phần, không thay thiếu bằng 0; các đơn thiếu vẫn nằm trong số đếm đơn và được ghi trong `incomplete_revenue_orders`.",
        "",
        "Đây là phép đo local một máy trên development data, không chứng minh scale-out, fault tolerance hay tốc độ ở quy mô ×2/×5/×10. Không đọc/ghi MongoDB trong E10-lite này.",
        "",
        "[Summary](e10_summary.json) · [Manifest](e10_manifest.json) · [Runs](runs.csv) · [Parity detail](parity_detail.csv)",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g0-dir", type=Path, default=DEFAULT_G0)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    run(args.g0_dir, args.output_dir, args.repeats)


if __name__ == "__main__":
    main()
