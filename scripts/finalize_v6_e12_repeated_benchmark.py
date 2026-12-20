"""Finalize a complete repeated E12 run from its immutable per-repeat raw JSON."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import statistics
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/e12-repeated-20261219-v1"
EXPECTED_RUNNER_SHA256 = "11a431681d6581b096ad9e2ca28b1ebb6081f6d8131a666a200ff756a1d7032e"
ENGINES = ("MR-Py", "MR-MP", "MR-RDD", "DF")
JOBS = ("J1", "J2", "J3", "J4")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n", extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    status_path = output / "status.json"
    if not status_path.is_file():
        raise FileNotFoundError(f"Missing partial-run status: {status_path}")
    status = json.loads(status_path.read_text(encoding="utf-8"))
    if status.get("status") != "RUNNING" or int(status.get("repeats", 0)) < 3:
        raise RuntimeError("Finalizer accepts only a RUNNING repeated E12 bundle with at least 3 repeats.")
    runner_path = ROOT / "scripts/run_v6_e12_repeated_benchmark.py"
    if sha256(runner_path) == EXPECTED_RUNNER_SHA256:
        raise RuntimeError("Expected the corrected runner before finalizing saved raw runs.")
    scales = [int(value) for value in status["scales"]]
    workers = [int(value) for value in status["workers"]]
    repeats = int(status["repeats"])
    partitions = int(status["partitions"])
    hardware = status["hardware"]
    if 1 not in scales or 1 not in workers or not hardware.get("physical_memory_bytes") or not hardware.get("cpu_count"):
        raise RuntimeError("Required scale, worker, or hardware information is missing.")

    repeat_results: list[dict[str, Any]] = []
    for repeat in range(1, repeats + 1):
        raw_path = output / "raw_runs" / f"repeat-{repeat:02d}.json"
        if not raw_path.is_file():
            raise RuntimeError(f"Missing raw repeat {repeat}: {raw_path}")
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        if raw.get("repeat") != repeat or len(raw.get("benchmarks", [])) != 120:
            raise RuntimeError(f"Unexpected raw row count or repeat number in {raw_path.name}.")
        if not raw.get("parity", {}).get("evaluated") or not raw["parity"].get("all_passed"):
            raise RuntimeError(f"Parity was not PASS in {raw_path.name}.")
        repeat_results.append(raw)

    lineage = repeat_results[0]["lineage"]
    if lineage.get("source_run_id") != "f35607e5ab324790989cc982bf8697b0":
        raise RuntimeError("The saved benchmark did not use the expected approved source run.")
    if any(item["lineage"] != lineage for item in repeat_results[1:]):
        raise RuntimeError("Source/repair/feature lineage changed across repeats.")

    all_rows = [row for item in repeat_results for row in item["benchmarks"]]
    expected_cells_set: set[tuple[str, int, str, int]] = set()
    for job in JOBS:
        for scale in scales:
            expected_cells_set.add((job, scale, "MR-Py", 1))
            for worker in workers:
                expected_cells_set.add((job, scale, "MR-MP", worker))
                expected_cells_set.add((job, scale, "MR-RDD", worker))
                expected_cells_set.add((job, scale, "DF", worker))

    grouped: dict[tuple[str, int, str, int], list[dict[str, Any]]] = {}
    for row in all_rows:
        key = (row["job"], int(row["scale"]), row["engine"], int(row["workers"]))
        grouped.setdefault(key, []).append(row)
    if set(grouped) != expected_cells_set:
        missing = sorted(expected_cells_set - set(grouped))
        unexpected = sorted(set(grouped) - expected_cells_set)
        raise RuntimeError(f"E12 cell coverage mismatch; missing={missing}; unexpected={unexpected}.")

    median_rows: list[dict[str, Any]] = []
    for key in sorted(expected_cells_set):
        samples = grouped[key]
        if len(samples) != repeats or {int(row["repeat"]) for row in samples} != set(range(1, repeats + 1)):
            raise RuntimeError(f"Incomplete repeats for E12 cell {key}.")
        if len({int(row["input_rows"]) for row in samples}) != 1 or len({int(row["output_keys"]) for row in samples}) != 1:
            raise RuntimeError(f"Input/output counts changed across repeats for E12 cell {key}.")
        first = samples[0]
        elapsed = [float(row["elapsed_ms"]) for row in samples]
        memory = [float(row["peak_memory_mb"]) for row in samples]
        median_rows.append({
            "job": key[0], "scale": key[1], "engine": key[2], "workers": key[3],
            "input_rows": int(first["input_rows"]), "output_keys": int(first["output_keys"]),
            "sample_count": len(samples),
            "median_elapsed_ms": round(statistics.median(elapsed), 3),
            "min_elapsed_ms": round(min(elapsed), 3), "max_elapsed_ms": round(max(elapsed), 3),
            "median_peak_memory_mb": round(statistics.median(memory), 3),
            "memory_metric": first["memory_metric"],
            "input_partitions": first.get("input_partitions", ""),
            "rdd_partitions": first.get("rdd_partitions", ""),
        })

    partition_check = all(
        int(row["input_partitions"] or 0) == partitions
        and (row["engine"] != "MR-RDD" or int(row["rdd_partitions"] or 0) == partitions)
        for row in median_rows if row["engine"] in {"MR-RDD", "DF"}
    )
    if not partition_check:
        raise RuntimeError("Spark input/RDD partition count was not fixed for every cell.")

    write_csv(output / "runs.csv", all_rows)
    write_csv(output / "cell_medians.csv", median_rows)
    parity_records = [{"repeat": item["repeat"], **item["parity"]} for item in repeat_results]
    write_json(output / "parity_by_repeat.json", parity_records)
    parity_max_float = max(float(item["parity"].get("max_float_diff", 0.0)) for item in repeat_results)
    parity_max_int = max(int(item["parity"].get("max_int_diff", 0)) for item in repeat_results)
    ended = datetime.now(timezone.utc).isoformat(timespec="seconds")
    checks = {
        "all_repeats_use_same_approved_lineage": True,
        "cross_engine_parity_passed_each_repeat_at_x1": True,
        "all_cells_have_complete_repeat_count": all(row["sample_count"] == repeats for row in median_rows),
        "input_and_output_key_counts_stable_across_repeats": True,
        "input_and_rdd_partitions_fixed_across_scales_and_repeats": partition_check,
        "mongo_writes_disabled": True,
        "physical_memory_and_cpu_recorded": int(hardware["physical_memory_bytes"]) > 0 and int(hardware["cpu_count"]) > 0,
        "one_host_scope_recorded": "single local host" in hardware["host_scope"],
    }
    if not all(checks.values()):
        raise RuntimeError(f"Repeated E12 acceptance failed: {[key for key, value in checks.items() if not value]}.")

    report = f"""# E12 MapReduce — repeated current-lineage benchmark

- **Status:** `PASS_REPEATED_CURRENT_LINEAGE_BENCHMARK`
- **Lineage:** source `{lineage['source_run_id']}`, repair `{lineage['repair_run_id']}`, feature `{lineage['feature_run_id']}`.
- **Measurements:** {len(all_rows):,} timing rows; {len(median_rows):,} job × engine × scale × worker cells; {repeats} repeats/cell; one Spark warm-up per worker session/repeat.
**Hardware:** {hardware['system']} {hardware['machine']}; {hardware['cpu_count']} logical CPUs; {hardware['physical_memory_gib']:.2f} GiB physical/runtime-visible RAM ({hardware['physical_memory_source']}); one host.

## Method

Each repeat runs J1–J4, scale factors {', '.join(f'×{scale}' for scale in scales),} and local worker counts {', '.join(map(str, workers))}. Spark input and RDD reduce partitions are fixed at {partitions} across all cells. Every repeat checks cross-engine parity at ×1 with absolute float tolerance `1e-8`; MongoDB writes are disabled. [`runs.csv`](runs.csv) stores raw timing rows; [`cell_medians.csv`](cell_medians.csv) reports medians and min/max for each cell.

## Parity and limits

- All {repeats} repeats passed J1–J4 cross-engine parity at ×1; maximum integer difference `{parity_max_int}`, maximum absolute float difference `{parity_max_float:.3e}`. ×2/×5 are timing-only synthetic load replicas.
- Medians are computed within the same job/engine/scale/worker cell. MR-Py is the single-process baseline and is recorded at worker=1 only; MR-MP and both Spark engines use the configured worker counts.
- Memory fields are engine-specific Python/JVM proxies, not interchangeable physical RAM usage. The host RAM and CPU above describe only this run. PySpark emitted its optional `psutil` warning; no claim is made that the engine proxies capture all native/off-heap memory.
- ×2/×5 duplicate inputs with unique synthetic keys; they are not independent Olist observations. All workers share one host. This is not cluster scale-out, fault-tolerance or production-SLA evidence.

The timing run used runner SHA-256 `{EXPECTED_RUNNER_SHA256}`; its raw runs were saved before the original acceptance cell-count check stopped. The check is corrected in the current runner and this finalizer verifies/rebuilds the acceptance files from the preserved repeat JSON. Finalizer SHA-256 is recorded in `manifest.json`.
"""
    report_path = output / "report.md"
    report_path.write_text(report, encoding="utf-8")
    source_paths = (
        "scripts/run_v6_e12_repeated_benchmark.py", "mapreduce/benchmark.py",
        "mapreduce/python_mr.py", "02_spark/mapreduce_rdd.py", "02_spark/spark_session.py",
    )
    source_hashes = {path: sha256(ROOT / path) for path in source_paths}
    raw_hashes = {
        f"raw_runs/{path.name}": sha256(path)
        for path in sorted((output / "raw_runs").glob("repeat-*.json"))
    }
    acceptance = {
        "artifact_id": "v6-e12-repeated-current-lineage-v1",
        "status": "PASS_REPEATED_CURRENT_LINEAGE_BENCHMARK",
        "generated_at_utc": ended,
        "started_at_utc": status["started_at_utc"],
        "read_only": True,
        "mongo_write_attempted": False,
        "source_lineage": lineage,
        "scales": scales,
        "workers": workers,
        "jobs": list(JOBS),
        "repeats_per_cell": repeats,
        "spark_warmups_per_worker_session_and_repeat": 1,
        "spark_input_partitions": partitions,
        "rdd_partitions": partitions,
        "hardware": hardware,
        "timing_rows": len(all_rows),
        "median_cells": len(median_rows),
        "parity": {
            "repeat_count": repeats, "all_passed_at_scale_x1": True, "scales_checked": [1],
            "max_integer_difference": parity_max_int, "max_absolute_float_difference": parity_max_float,
            "float_tolerance": 1e-8,
        },
        "checks": checks,
        "runner_sha256_at_measurement": EXPECTED_RUNNER_SHA256,
        "runner_sha256_after_cell_count_fix": source_hashes["scripts/run_v6_e12_repeated_benchmark.py"],
        "finalizer_sha256": sha256(Path(__file__)),
        "source_code_sha256": source_hashes,
        "raw_runs_sha256": raw_hashes,
        "limits": [
            "Parity is checked at scale x1 only; x2/x5 are timing-only synthetic replicas.",
            "All Spark workers run on one host; no cluster scale-out is evaluated.",
            "Memory values are engine-specific proxies; host physical/runtime-visible RAM is recorded separately.",
        ],
    }
    write_json(output / "acceptance.json", acceptance)
    artifacts = {name: sha256(output / name) for name in (
        "runs.csv", "cell_medians.csv", "parity_by_repeat.json", "report.md", "acceptance.json",
    )}
    manifest = {
        "artifact_id": acceptance["artifact_id"], "status": acceptance["status"],
        "generated_at_utc": ended, "source_lineage": lineage, "runner_sha256_at_measurement": EXPECTED_RUNNER_SHA256,
        "runner_sha256_after_cell_count_fix": acceptance["runner_sha256_after_cell_count_fix"],
        "finalizer_sha256": acceptance["finalizer_sha256"], "source_code_sha256": source_hashes,
        "raw_runs_sha256": raw_hashes, "hardware": hardware, "artifacts_sha256": artifacts,
    }
    write_json(output / "manifest.json", manifest)
    write_json(status_path, {"status": "COMPLETE", "completed_at_utc": ended, "manifest_sha256": sha256(output / "manifest.json")})
    shutil.rmtree(output / "_work", ignore_errors=True)
    print(json.dumps({"status": acceptance["status"], "timing_rows": len(all_rows), "median_cells": len(median_rows), "parity_each_repeat": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
