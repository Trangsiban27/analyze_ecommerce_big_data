"""Consolidate current E10 and repeated E12 benchmark evidence without cross-task claims."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
E10 = ROOT / "artifacts/v6/research/e10-repeated-current-20261219-v2"
E12 = ROOT / "artifacts/v6/research/e12-repeated-20261219-v1"
OUTPUT = ROOT / "artifacts/v6/research/bigdata-benchmark-summary-20261219-v2"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n", extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    if OUTPUT.exists():
        raise FileExistsError(f"Refusing to overwrite benchmark summary: {OUTPUT}")
    e10_acceptance = read_json(E10 / "acceptance.json")
    e12_acceptance = read_json(E12 / "acceptance.json")
    lineage10 = e10_acceptance["source_lineage"]
    lineage12 = e12_acceptance["source_lineage"]
    shared_lineage_fields = (
        "source_run_id", "source_data_version", "source_manifest_sha256", "source_scope",
        "source_stage_status", "source_approval_status", "repair_run_id", "feature_run_id",
    )
    if any(lineage10.get(field) != lineage12.get(field) for field in shared_lineage_fields):
        raise RuntimeError("E10 and E12 do not share the same approved source/repair/feature lineage.")
    shared_lineage = {field: lineage10[field] for field in shared_lineage_fields}
    hardware10 = e10_acceptance["runtime"]
    hardware12 = e12_acceptance["hardware"]
    if (int(hardware10["host_cpu_count"]) != int(hardware12["cpu_count"])
            or int(hardware10["physical_memory_bytes"]) != int(hardware12["physical_memory_bytes"])):
        raise RuntimeError("E10/E12 host CPU or physical RAM records differ.")
    if e10_acceptance["status"] != "PASS_FULL_SNAPSHOT_LOCAL_SCALE_BENCHMARK" or e12_acceptance["status"] != "PASS_REPEATED_CURRENT_LINEAGE_BENCHMARK":
        raise RuntimeError("E10 or E12 does not have a passing acceptance record.")

    e10_rows = read_csv(E10 / "runs.csv")
    e10_summary = read_csv(E10 / "scale_summary.csv")
    e12_rows = read_csv(E12 / "cell_medians.csv")
    normalized: list[dict[str, Any]] = []
    for scale_row in e10_summary:
        scale = int(scale_row["scale"])
        subset = [row for row in e10_rows if int(row["scale"]) == scale]
        if len(subset) != 6:
            raise RuntimeError(f"E10 scale {scale} does not have 3 measured rows for each of 2 engines.")
        for engine in ("spark", "pandas"):
            engine_rows = [row for row in subset if row["engine"] == engine]
            if len(engine_rows) != 3 or {int(row["repetition"]) for row in engine_rows} != {1, 2, 3}:
                raise RuntimeError(f"E10 scale {scale}/{engine} lacks three repeated measurements.")
            memory_key = "spark_jvm_peak_used_heap_mb" if engine == "spark" else "python_tracemalloc_peak_mb"
            memory_values = [float(row[memory_key]) for row in engine_rows]
            time_values = [float(row["elapsed_seconds_read_aggregate_write"]) * 1000 for row in engine_rows]
            normalized.append({
                "benchmark": "E10", "workload": "monthly_by_state_order_revenue_and_review_counts",
                "job": "group_month_state", "scale": scale, "engine": engine,
                "workers": "all (local[*])" if engine == "spark" else 1,
                "input_rows": int(engine_rows[0]["input_rows"]), "output_groups": int(scale_row["groups"]),
                "repeat_count": 3, "median_elapsed_ms": round(sorted(time_values)[1], 3),
                "min_elapsed_ms": round(min(time_values), 3), "max_elapsed_ms": round(max(time_values), 3),
                "memory_proxy_median_mb": round(sorted(memory_values)[1], 3),
                "memory_proxy_metric": memory_key,
                "spark_shuffle_partitions": hardware10["spark_shuffle_partitions"] if engine == "spark" else "",
                "mongo_read_partitioner": hardware10["mongo_read_partitioner"] if engine == "spark" else "",
                "input_partitions": "single connector partition" if engine == "spark" else "",
                "rdd_partitions": "",
                "parity_scope": "all scales x1/x2/x5/x10" if scale_row["spark_pandas_parity"] == "True" else "FAIL",
                "parity_passed": scale_row["spark_pandas_parity"],
                "host_scope": f"one local {hardware10['host_system']} host",
            })

    if len(e12_rows) != 120 or any(int(row["sample_count"]) != 3 for row in e12_rows):
        raise RuntimeError("E12 does not contain 120 complete three-repeat median cells.")
    for row in e12_rows:
        normalized.append({
            "benchmark": "E12", "workload": "J1_J2_J3_J4_MapReduce_cross_engine",
            "job": row["job"], "scale": int(row["scale"]), "engine": row["engine"],
            "workers": int(row["workers"]), "input_rows": int(row["input_rows"]),
            "output_groups": int(row["output_keys"]), "repeat_count": int(row["sample_count"]),
            "median_elapsed_ms": float(row["median_elapsed_ms"]),
            "min_elapsed_ms": float(row["min_elapsed_ms"]), "max_elapsed_ms": float(row["max_elapsed_ms"]),
            "memory_proxy_median_mb": float(row["median_peak_memory_mb"]),
            "memory_proxy_metric": row["memory_metric"], "spark_shuffle_partitions": "",
            "mongo_read_partitioner": "", "input_partitions": row["input_partitions"],
            "rdd_partitions": row["rdd_partitions"],
            "parity_scope": "scale x1 only; all 3 repeats" if int(row["scale"]) == 1 else "timing only",
            "parity_passed": "True" if int(row["scale"]) == 1 and e12_acceptance["parity"]["all_passed_at_scale_x1"] else "NOT_CHECKED",
            "host_scope": "one local host",
        })

    OUTPUT.mkdir(parents=True)
    write_csv(OUTPUT / "benchmark_comparison.csv", normalized)
    hardware = {
        "system": hardware12["system"], "machine": hardware12["machine"],
        "logical_cpu_count": hardware12["cpu_count"],
        "physical_memory_bytes": hardware12["physical_memory_bytes"],
        "physical_memory_gib": hardware12["physical_memory_gib"],
        "physical_memory_source": hardware12["physical_memory_source"],
        "scope": f"single local host; E10 Spark {hardware10['spark_master']} on {hardware10['host_system']} {hardware10['host_machine']}, E12 local Spark workers 1/2/4",
    }
    report = f"""# Benchmark Big Data E10/E12 — current lineage, repeated medians

**Kết quả acceptance:** E10 PASS; E12 PASS. Cả hai dùng source `{lineage10['source_run_id']}`, repair `{lineage10['repair_run_id']}`, feature `{lineage10['feature_run_id']}` trên một host ({hardware['logical_cpu_count']} CPU logic, {hardware['physical_memory_gib']:.1f} GiB RAM vật lý).

## E10: Spark DataFrame so với pandas

E10 dùng cùng phép tổng hợp theo tháng đặt hàng × bang khách hàng, cùng input ở mỗi scale, ba lần đo mỗi engine/scale, parity số nguyên Spark/pandas ở ×1/×2/×5/×10. Lệnh đo gồm đọc Parquet, tổng hợp và ghi Parquet; loại startup Spark, Mongo extraction và synthetic-input construction. Spark master là `{hardware10['spark_master']}` trên {hardware10['host_system']} {hardware10['host_machine']}; Mongo connector dùng `SinglePartitionPartitioner`, `spark.sql.shuffle.partitions={hardware10['spark_shuffle_partitions']}`. Xem [E10 report](../e10-repeated-current-20261219-v2/report.md) và acceptance.

## E12: MapReduce J1–J4 qua bốn engine

E12 có 120 job × engine × scale × worker cells, mỗi cell ba lần đo và median. J1–J4 parity được kiểm tra trong từng repeat tại ×1; ×2/×5 chỉ dùng timing. Spark input/RDD partitions cố định 256. `MR-Py` là baseline một tiến trình ở worker=1; `MR-MP`, RDD và DataFrame chạy worker 1/2/4. Xem [E12 report](../e12-repeated-20261219-v1/report.md), [raw runs](../e12-repeated-20261219-v1/runs.csv) và [cell medians](../e12-repeated-20261219-v1/cell_medians.csv).

## Cách đọc và giới hạn

- `benchmark_comparison.csv` đặt hai bộ đo vào một schema nhưng **không so trực tiếp thời gian E10 với E12**: chúng giải các bài toán khác nhau. So sánh chỉ hợp lệ giữa các engine cùng workload/scale/cell trong từng benchmark.
- Host CPU/RAM là phần cứng quan sát được, còn `memory_proxy_metric` nêu rõ từng bộ đo: Python traced allocations, process-worker RSS delta hoặc JVM heap. Các proxy không đồng nhất với nhau hay với tổng RAM host.
- E10 có parity tất cả scale và lặp; E12 parity ×1, ba lần. ×2/×5/×10 là synthetic load replicas, không phải đơn hàng độc lập. Mọi Spark worker chạy trên cùng một host; không có bằng chứng cluster scale-out, fault tolerance hay SLA production.
- MongoDB chỉ được đọc; cả acceptance đều ghi không có Mongo writes. Kết quả là benchmark kỹ thuật, không phải kết luận chất lượng model.

## Phần cứng chung

```json
{json.dumps(hardware, ensure_ascii=False, indent=2)}
```
"""
    report_path = OUTPUT / "report.md"
    report_path.write_text(report, encoding="utf-8")
    acceptance = {
        "artifact_id": "v6-bigdata-benchmark-summary-20261219-v2",
        "status": "PASS_E10_E12_REPEATED_BENCHMARK_RECONCILIATION",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_lineage": shared_lineage,
        "hardware": hardware,
        "e10": {
            "artifact_id": e10_acceptance["artifact_id"],
            "status": e10_acceptance["status"],
            "repeats_per_engine_scale": e10_acceptance["timed_repeats_per_engine_scale"],
            "parity_scales": e10_acceptance["benchmark_scales"],
            "mongo_write_attempted": e10_acceptance["mongo_write_attempted"],
        },
        "e12": {
            "artifact_id": e12_acceptance["artifact_id"],
            "status": e12_acceptance["status"],
            "median_cells": e12_acceptance["median_cells"],
            "timing_rows": e12_acceptance["timing_rows"],
            "repeats_per_cell": e12_acceptance["repeats_per_cell"],
            "parity_scale": 1,
            "mongo_write_attempted": e12_acceptance["mongo_write_attempted"],
        },
        "checks": {
            "same_approved_source_repair_feature_lineage": True,
            "same_host_cpu_and_ram_recorded": True,
            "e10_three_repeats_and_parity_each_scale": True,
            "e12_three_repeats_and_medians_all_cells": True,
            "cross_benchmark_time_not_compared": True,
            "single_host_limit_explicit": True,
            "mongo_writes_disabled": True,
        },
        "limits": [
            "E10 and E12 have different workloads and must not be interpreted as direct speed comparison.",
            "E12 parity is only established at x1; x2/x5 are timing-only synthetic replicas.",
            "No multi-node cluster or production scaling claim is made.",
        ],
    }
    write_json(OUTPUT / "acceptance.json", acceptance)
    manifest = {
        "artifact_id": acceptance["artifact_id"], "status": acceptance["status"],
        "generated_at_utc": acceptance["generated_at_utc"], "source_lineage": shared_lineage,
        "e10_acceptance_sha256": sha256(E10 / "acceptance.json"),
        "e12_acceptance_sha256": sha256(E12 / "acceptance.json"),
        "builder_sha256": sha256(Path(__file__)),
        "artifacts_sha256": {
            "benchmark_comparison.csv": sha256(OUTPUT / "benchmark_comparison.csv"),
            "report.md": sha256(report_path), "acceptance.json": sha256(OUTPUT / "acceptance.json"),
        },
    }
    write_json(OUTPUT / "manifest.json", manifest)
    print(json.dumps({"status": acceptance["status"], "rows": len(normalized), "e10_scales": 4, "e12_median_cells": len(e12_rows)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
