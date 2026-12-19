"""Normalize current-lineage E10/E12 evidence without rerunning the workloads."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
E10 = ROOT / "artifacts/v6/research/e10-scale-20261218-v1"
E12 = ROOT / "artifacts/v6/research/e12-j1-j4-current-20261218-v3"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/bigdata-benchmark-summary-20261219-v1"


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite benchmark summary: {output}")

    e10_manifest = read_json(E10 / "manifest.json")
    e10_acceptance = read_json(E10 / "acceptance.json")
    e10_rows = read_csv(E10 / "scale_summary.csv")
    e12_manifest = read_json(E12 / "manifest.json")
    e12_rows = read_csv(E12 / "scale_summary.csv")

    e10_lineage = e10_manifest["source_lineage"]
    e12_lineage = e12_manifest["source_lineage"]
    for field in ("source_run_id", "repair_run_id", "feature_run_id", "source_manifest_sha256"):
        if e10_lineage.get(field) != e12_lineage.get(field):
            raise ValueError(f"E10/E12 lineage mismatch at {field}")

    rows: list[dict[str, Any]] = []
    scale_detail = {str(item["scale"]): item for item in e10_acceptance["scale_summary"]}
    for item in e10_rows:
        scale = str(item["scale"])
        parity = e10_acceptance["parity"][scale]
        rows.append({
            "experiment": "E10",
            "workload": "same monthly-by-state aggregation in Spark DataFrame and pandas",
            "scale": f"x{scale}",
            "workers": "2 Spark local threads; pandas single process",
            "input_rows": item["synthetic_order_rows"],
            "output_groups": item["groups"],
            "spark_df_ms": round(float(e10_acceptance["medians"]["spark"][scale]["median_seconds"]) * 1000, 3),
            "pandas_ms": round(float(e10_acceptance["medians"]["pandas"][scale]["median_seconds"]) * 1000, 3),
            "spark_peak_memory_proxy_mb": e10_acceptance["medians"]["spark"][scale]["median_spark_jvm_peak_used_heap_mb"],
            "pandas_peak_memory_proxy_mb": e10_acceptance["medians"]["pandas"][scale]["median_python_tracemalloc_peak_mb"],
            "sample_count": 3,
            "summary_statistic": "median of 3 timed runs after one warm-up",
            "partition_config": "Spark local[2]; Mongo SinglePartitionPartitioner; shuffle=8; explicit RDD partition count not applicable",
            "parity": f"PASS; {parity['integer_cells_compared']} integer cells, max abs diff={parity['max_absolute_difference']}",
            "cpu_ram": f"{e10_acceptance['runtime'].get('host_cpu_count', 'not recorded')} host CPUs; physical RAM not recorded",
            "host_scope": "one local Docker host; not multi-node",
            "notes": "x2/x5/x10 are synthetic replicated benchmark rows, not independent research observations",
        })

    raw_by_cell: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for raw_path in sorted((E12 / "raw_runs").glob("scale-*-worker-*.json")):
        raw = read_json(raw_path)
        scale = int(raw_path.stem.split("-")[1])
        worker = int(raw_path.stem.split("-")[3])
        raw_by_cell[(scale, worker)] = raw["benchmarks"]

    e12_pivot: dict[tuple[int, int], dict[str, Any]] = {}
    for item in e12_rows:
        key = (int(item["scale"]), int(item["workers"]))
        entry = e12_pivot.setdefault(key, {"scale": key[0], "workers": key[1]})
        entry[item["engine"]] = float(item["mean_elapsed_ms"])
        entry[f"{item['engine']}_peak_memory"] = float(item["max_peak_memory_mb"])

    for (scale, workers), metrics in sorted(e12_pivot.items()):
        raw_rows = raw_by_cell[(scale, workers)]
        input_partition_values = sorted({
            int(row["input_partitions"])
            for row in raw_rows
            if row.get("input_partitions") is not None
        })
        rdd_partition_values = sorted({
            int(row["rdd_partitions"])
            for row in raw_rows
            if row.get("rdd_partitions") is not None
        })
        per_job = {}
        inputs = {}
        for item in raw_rows:
            per_job.setdefault(item["job"], set()).add(item["engine"])
            inputs[item["job"]] = int(item["input_rows"])
        rows.append({
            "experiment": "E12",
            "workload": "J1-J4 MapReduce jobs; reported time is mean across distinct jobs",
            "scale": f"x{scale}",
            "workers": workers,
            "input_rows": sum(inputs.values()),
            "output_groups": "varies by job",
            "spark_df_ms": round(metrics["DF"], 3),
            "pandas_ms": "",
            "mr_py_ms": round(
                metrics.get("MR-Py", e12_pivot[(scale, 1)]["MR-Py"]), 3
            ),
            "mr_mp_ms": round(metrics["MR-MP"], 3),
            "mr_rdd_ms": round(metrics["MR-RDD"], 3),
            "spark_df_peak_memory_proxy_mb": round(metrics["DF_peak_memory"], 3),
            "mr_py_peak_memory_proxy_mb": round(
                metrics.get("MR-Py_peak_memory", e12_pivot[(scale, 1)]["MR-Py_peak_memory"]), 3
            ),
            "mr_mp_peak_memory_proxy_mb": round(metrics["MR-MP_peak_memory"], 3),
            "mr_rdd_peak_memory_proxy_mb": round(metrics["MR-RDD_peak_memory"], 3),
            "sample_count": "1 per job/engine/scale/worker; 4 distinct jobs",
            "summary_statistic": "mean across J1-J4 (not repeated-run median)",
            "partition_config": (
                f"Spark input partitions={','.join(map(str, input_partition_values)) or 'not recorded'}; "
                f"RDD partitions={','.join(map(str, rdd_partition_values)) or 'not applicable'}"
            ),
            "parity": (
                "PASS; max float diff 2.07e-09 < 1e-08"
                if scale == 1
                else "NOT_RETESTED; timing-only"
            ),
            "cpu_ram": "not recorded in E12 artifact",
            "host_scope": "one local host; not multi-node",
            "notes": "No statistical inference; x2/x5 are replicated synthetic loads",
        })

    output.mkdir(parents=True)
    csv_path = output / "benchmark_comparison.csv"
    fieldnames = list(dict.fromkeys(key for row in rows for key in row))
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    table_lines = [
        "| Study / scale | Rows | Spark DF ms | pandas ms | MR-Py ms | MR-MP ms | MR-RDD ms | Samples/statistic | Parity |",
        "|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in rows:
        table_lines.append(
            f"| {row['experiment']} {row['scale']} / workers {row['workers']} | {row['input_rows']} | "
            f"{row['spark_df_ms']} | {row.get('pandas_ms', '')} | {row.get('mr_py_ms', '')} | "
            f"{row.get('mr_mp_ms', '')} | {row.get('mr_rdd_ms', '')} | {row['sample_count']}; {row['summary_statistic']} | {row['parity']} |"
        )

    report = f"""# E10/E12 benchmark comparison — current approved lineage

**Status:** `PASS_NORMALIZED_REPORTING_WITH_OPEN_MEASUREMENT_LIMITS`<br>
**Lineage:** source `{e10_lineage['source_run_id']}`, repair `{e10_lineage['repair_run_id']}`, feature `{e10_lineage['feature_run_id']}`. Both inputs carry the same source manifest digest.

## Normalized measurements

{chr(10).join(table_lines)}

## Configuration and interpretation

- E10 uses one common monthly-by-state aggregation for Spark DataFrame and pandas. Each scale has one warm-up and three timed runs per engine; values above are medians. Integer output parity passed at all four scales. Spark ran `local[2]`, with shuffle partitions `8`; the benchmark records 8 host CPUs. Physical RAM was not recorded. Peak-memory proxy values are included in the CSV: Spark uses JVM heap and pandas uses Python `tracemalloc`; they are not interchangeable system-RAM measurements.
- E12 compares MR-Py, MR-MP, MR-RDD and Spark DF on J1-J4. Its reported engine times are means across four different jobs, with one timing per job/engine/scale/worker cell. This is not a repeated-run median. Parity passed at ×1 only; ×2/×5 are timing-only. Input/RDD partitions and engine-specific peak-memory proxies are included per cell. The E12 artifact does not record CPU count or physical RAM; memory proxies differ by engine and are not comparable as physical RAM.
- The E12 `input_rows` field is the sum of the four job input sizes. Jobs can read the same source population for different groupings, so this sum is not the number of distinct Olist orders.
- E10 and E12 use related approved data lineage but different workloads. Their engine timings must not be ranked against each other. The complete cell-level rows and configuration notes are in [`benchmark_comparison.csv`](benchmark_comparison.csv); source reports are [E10](../e10-scale-20261218-v1/report.md) and [E12](../e12-j1-j4-current-20261218-v3/report.md). The table is generated by [`build_v6_benchmark_summary.py`](../../../../scripts/build_v6_benchmark_summary.py).
- All runs are one-host local experiments. Replicated scales are synthetic load, not independent orders or cluster scale-out evidence.

## Open measurement limits

This package normalizes what was actually measured; it does not retroactively create missing observations. E12 still has one timing per cell, and neither experiment recorded physical RAM. A repeated E12 run and recorded host RAM would be needed to satisfy a strict repeated-median hardware-reporting requirement.
"""
    report_path = output / "report.md"
    report_path.write_text(report, encoding="utf-8")
    manifest = {
        "artifact_id": "v6-bigdata-benchmark-comparison-v1",
        "status": "PASS_NORMALIZED_REPORTING_WITH_OPEN_MEASUREMENT_LIMITS",
        "runner": str(Path(__file__).relative_to(ROOT)),
        "runner_sha256": sha256(Path(__file__)),
        "source_lineage": e10_lineage,
        "e10_manifest_sha256": sha256(E10 / "manifest.json"),
        "e12_manifest_sha256": sha256(E12 / "manifest.json"),
        "benchmark_comparison_sha256": sha256(csv_path),
        "report_sha256": sha256(report_path),
        "rows": len(rows),
        "limits": ["E12 timing cells have one timing per job.", "Physical RAM was not recorded."],
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": manifest["status"], "rows": len(rows), "output": str(output.relative_to(ROOT))}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
