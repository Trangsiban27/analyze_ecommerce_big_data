"""Run E12 repeatedly and preserve per-cell raw timings plus medians."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/e12-repeated-20261219-v1"
sys.path.insert(0, str(ROOT))
from mapreduce.benchmark import ALL_JOBS, run_benchmark_suite  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if not line or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip("\"'")
    return env


def parse_ints(value: str, label: str) -> list[int]:
    try:
        values = [int(token.strip()) for token in value.split(",") if token.strip()]
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{label} must be comma-separated integers") from exc
    if not values or any(number < 1 for number in values):
        raise argparse.ArgumentTypeError(f"{label} must contain positive integers")
    return values


def physical_memory() -> tuple[int, str]:
    system = platform.system()
    if system == "Darwin":
        raw = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip()
        return int(raw), "sysctl hw.memsize (host physical memory)"
    if system == "Linux":
        with Path("/proc/meminfo").open(encoding="utf-8") as stream:
            for line in stream:
                if line.startswith("MemTotal:"):
                    kib = int(line.split()[1])
                    return kib * 1024, "/proc/meminfo MemTotal (runtime-visible memory)"
        raise RuntimeError("Could not read MemTotal from /proc/meminfo")
    raise RuntimeError(f"Physical RAM capture is unsupported on {system}; refusing an incomplete run.")


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--scales", default="1,2,5")
    parser.add_argument("--workers", default="1,2,4")
    parser.add_argument("--partitions", type=int, default=256)
    args = parser.parse_args()
    if args.repeats < 3:
        raise SystemExit("Use at least 3 repeats for this checklist benchmark.")
    if args.partitions < 1:
        raise SystemExit("--partitions must be positive")
    scales = parse_ints(args.scales, "--scales")
    workers = parse_ints(args.workers, "--workers")
    if scales != sorted(set(scales)) or workers != sorted(set(workers)):
        raise SystemExit("Scales and workers must be unique and ascending.")
    if 1 not in scales or 1 not in workers:
        raise SystemExit("Scales and workers must both include 1 for parity and speedup baselines.")

    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite repeated E12 artifact: {output}")
    env = load_env()
    mongo_uri = env.get("MONGO_URI")
    database = env.get("MONGO_DATABASE", "olist")
    if not mongo_uri or database != "olist":
        raise RuntimeError("Configure the scoped Olist analytics reader in .env before running.")
    os.environ["MONGO_URI"] = mongo_uri
    os.environ["MONGO_DATABASE"] = database

    ram_bytes, ram_source = physical_memory()
    hardware = {
        "system": platform.system(),
        "system_release": platform.release(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "physical_memory_bytes": ram_bytes,
        "physical_memory_gib": round(ram_bytes / (1024**3), 3),
        "physical_memory_source": ram_source,
        "host_scope": "single local host; local Spark workers share this machine",
    }
    if not hardware["cpu_count"]:
        raise RuntimeError("CPU count is unavailable; refusing an incomplete benchmark record.")

    output.mkdir(parents=True)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    write_json(output / "status.json", {
        "status": "RUNNING",
        "started_at_utc": started,
        "repeats": args.repeats,
        "scales": scales,
        "workers": workers,
        "partitions": args.partitions,
        "hardware": hardware,
    })
    work = output / "_work"
    work.mkdir()
    (output / "raw_runs").mkdir()

    repeat_results: list[dict[str, Any]] = []
    lineage: dict[str, Any] | None = None
    for repeat in range(1, args.repeats + 1):
        repeat_dir = work / f"repeat-{repeat:02d}"
        results, benchmarks = run_benchmark_suite(
            jobs=ALL_JOBS,
            scales=scales,
            workers=workers,
            output_dir=repeat_dir,
            mongo_uri=mongo_uri,
            database=database,
            write_mongo=False,
            skip_parity=False,
            float_tolerance=1e-8,
            rdd_min_partitions=args.partitions,
            rdd_partitions_per_worker=1,
            spark_input_partitions=args.partitions,
        )
        run_lineage = {
            **benchmarks.get("source_lineage", {}),
            "repair_run_id": benchmarks.get("repair_run_id"),
            "feature_run_id": benchmarks.get("feature_run_id"),
        }
        if lineage is None:
            lineage = run_lineage
        elif run_lineage != lineage:
            raise RuntimeError(f"Source lineage changed across repeat {repeat}; output remains partial.")
        parity = results["parity"]
        if not parity.get("all_passed") or not parity.get("evaluated"):
            raise RuntimeError(f"Cross-engine parity failed in repeat {repeat}.")
        raw_rows = [{**row, "repeat": repeat} for row in benchmarks["benchmarks"]]
        repeat_results.append({
            "repeat": repeat,
            "generated_at": benchmarks.get("generated_at"),
            "lineage": run_lineage,
            "parity": parity,
            "raw_rows": raw_rows,
        })
        write_json(output / "raw_runs" / f"repeat-{repeat:02d}.json", {
            "repeat": repeat,
            "generated_at": benchmarks.get("generated_at"),
            "lineage": run_lineage,
            "parity": parity,
            "benchmarks": raw_rows,
        })
        print(json.dumps({
            "repeat": repeat,
            "timing_rows": len(raw_rows),
            "parity_passed": parity["all_passed"],
            "source_run_id": run_lineage.get("source_run_id"),
        }, ensure_ascii=False), flush=True)

    all_rows = [row for result in repeat_results for row in result["raw_rows"]]
    grouped: dict[tuple[str, int, str, int], list[dict[str, Any]]] = {}
    for row in all_rows:
        grouped.setdefault((row["job"], int(row["scale"]), row["engine"], int(row["workers"])), []).append(row)

    expected_repeats = args.repeats
    median_rows: list[dict[str, Any]] = []
    for key, samples in sorted(grouped.items()):
        if len(samples) != expected_repeats or {sample["repeat"] for sample in samples} != set(range(1, expected_repeats + 1)):
            raise RuntimeError(f"Incomplete timing samples for cell {key}: {len(samples)}")
        if len({int(sample["input_rows"]) for sample in samples}) != 1 or len({int(sample["output_keys"]) for sample in samples}) != 1:
            raise RuntimeError(f"Input/output cardinality changed across repeats for {key}.")
        times = [float(sample["elapsed_ms"]) for sample in samples]
        memories = [float(sample["peak_memory_mb"]) for sample in samples]
        first = samples[0]
        median_rows.append({
            "job": key[0],
            "scale": key[1],
            "engine": key[2],
            "workers": key[3],
            "input_rows": int(first["input_rows"]),
            "output_keys": int(first["output_keys"]),
            "sample_count": len(samples),
            "median_elapsed_ms": round(statistics.median(times), 3),
            "min_elapsed_ms": round(min(times), 3),
            "max_elapsed_ms": round(max(times), 3),
            "median_peak_memory_mb": round(statistics.median(memories), 3),
            "memory_metric": first["memory_metric"],
            "input_partitions": first.get("input_partitions", ""),
            "rdd_partitions": first.get("rdd_partitions", ""),
        })

    measurement_fields = list(all_rows[0])
    write_csv(output / "runs.csv", all_rows, measurement_fields)
    median_fields = list(median_rows[0])
    write_csv(output / "cell_medians.csv", median_rows, median_fields)
    parity_records = [{"repeat": item["repeat"], **item["parity"]} for item in repeat_results]
    write_json(output / "parity_by_repeat.json", parity_records)

    # MR-Py is a single-process baseline and is measured only at worker=1.
    # MR-MP has each configured worker count; Spark RDD and DF each have all counts.
    expected_cells = len(ALL_JOBS) * len(scales) * (1 + 3 * len(workers))
    if len(median_rows) != expected_cells:
        raise RuntimeError(f"Expected {expected_cells} medians but produced {len(median_rows)}.")
    parity_max_float = max(item["parity"].get("max_float_diff", 0.0) for item in repeat_results)
    parity_max_int = max(item["parity"].get("max_int_diff", 0) for item in repeat_results)
    ended = datetime.now(timezone.utc).isoformat(timespec="seconds")
    checks = {
        "all_repeats_use_same_approved_lineage": True,
        "cross_engine_parity_passed_each_repeat_at_x1": all(item["parity"]["all_passed"] for item in repeat_results),
        "all_cells_have_complete_repeat_count": all(row["sample_count"] == args.repeats for row in median_rows),
        "input_and_output_key_counts_stable_across_repeats": True,
        "input_and_rdd_partitions_fixed_across_scales_and_repeats": all(
            int(row["input_partitions"] or 0) == args.partitions
            and (row["engine"] != "MR-RDD" or int(row["rdd_partitions"] or 0) == args.partitions)
            for row in median_rows
            if row["engine"] in {"MR-RDD", "DF"}
        ),
        "mongo_writes_disabled": True,
        "physical_memory_and_cpu_recorded": hardware["physical_memory_bytes"] > 0 and hardware["cpu_count"] > 0,
        "one_host_scope_recorded": True,
    }
    if not all(checks.values()):
        raise RuntimeError(f"Repeated E12 acceptance failed: {[key for key, value in checks.items() if not value]}")

    per_repeat_medians = output / "cell_medians.csv"
    report = f"""# E12 MapReduce — repeated current-lineage benchmark

**Status:** `PASS_REPEATED_CURRENT_LINEAGE_BENCHMARK`<br>
**Lineage:** source `{lineage['source_run_id']}`, repair `{lineage['repair_run_id']}`, feature `{lineage['feature_run_id']}`.<br>
**Measurements:** {len(all_rows):,} timing rows; {len(median_rows):,} job × engine × scale × worker cells; {args.repeats} repeats/cell; one Spark warm-up per repeat/worker session.<br>
**Hardware:** {hardware['system']} {hardware['machine']}; {hardware['cpu_count']} logical CPUs; {hardware['physical_memory_gib']:.2f} GiB physical/runtime-visible memory ({hardware['physical_memory_source']}); one host.

## Method

Each repeat runs the same J1–J4 jobs, scale factors {', '.join(f'×{scale}' for scale in scales)}, and local worker counts {', '.join(map(str, workers))}. Spark input and RDD reduce partitions are fixed at {args.partitions} for every cell, removing the earlier per-scale partition change. Every repeat performs cross-engine parity at ×1 with absolute float tolerance `1e-8`; no MongoDB writes are enabled. `runs.csv` stores all raw timing samples. [`cell_medians.csv`](cell_medians.csv) reports each cell's median and min/max.

## Parity and limits

- All {args.repeats} repeats passed J1–J4 cross-engine parity at ×1; maximum integer difference `{parity_max_int}`, maximum absolute float difference `{parity_max_float:.3e}`. ×2/×5 remain timing-only; parity was not rerun for those replicated scales.
- Median is calculated across repeated measurements of the same job/engine/scale/worker cell. Do not substitute the mean across different jobs for a repeated-run median.
- Memory values are engine-specific process/JVM proxies, not interchangeable physical RAM usage. Physical/runtime-visible memory and CPU count above describe the host observed for this run, not the historical E10/E12 artifacts.
- ×2/×5 duplicate synthetic inputs with unique keys; they are load replicas, not independent research observations. Local workers share one host. This is not cluster scale-out, fault-tolerance or production-SLA evidence.

See [`runs.csv`](runs.csv), [`cell_medians.csv`](cell_medians.csv), [`parity_by_repeat.json`](parity_by_repeat.json), and the acceptance/manifest for machine-readable evidence. This run was generated from `{started}` to `{ended}` UTC.
"""
    report_path = output / "report.md"
    report_path.write_text("\n".join(line.rstrip() for line in report.splitlines()) + "\n", encoding="utf-8")
    acceptance = {
        "artifact_id": "v6-e12-repeated-current-lineage-v1",
        "status": "PASS_REPEATED_CURRENT_LINEAGE_BENCHMARK",
        "generated_at_utc": ended,
        "started_at_utc": started,
        "read_only": True,
        "mongo_write_attempted": False,
        "source_lineage": lineage,
        "scales": scales,
        "workers": workers,
        "jobs": list(ALL_JOBS),
        "repeats_per_cell": args.repeats,
        "spark_warmups_per_worker_session_and_repeat": 1,
        "spark_input_partitions": args.partitions,
        "rdd_partitions": args.partitions,
        "hardware": hardware,
        "timing_rows": len(all_rows),
        "median_cells": len(median_rows),
        "parity": {
            "repeat_count": args.repeats,
            "all_passed_at_scale_x1": True,
            "scales_checked": [1],
            "max_integer_difference": parity_max_int,
            "max_absolute_float_difference": parity_max_float,
            "float_tolerance": 1e-8,
        },
        "checks": checks,
        "limits": [
            "Parity is checked at scale x1 only; x2/x5 are timing-only synthetic load replicas.",
            "All Spark workers run on one host; no cluster scale-out is evaluated.",
            "Memory metrics are engine-specific proxies; physical RAM is recorded separately from those proxies.",
        ],
        "runner": str(Path(__file__).relative_to(ROOT)),
        "runner_sha256": sha256(Path(__file__)),
    }
    write_json(output / "acceptance.json", acceptance)
    artifacts = {name: sha256(output / name) for name in (
        "runs.csv", "cell_medians.csv", "parity_by_repeat.json", "report.md", "acceptance.json",
    )}
    manifest = {
        "artifact_id": acceptance["artifact_id"],
        "status": acceptance["status"],
        "generated_at_utc": ended,
        "source_lineage": lineage,
        "runner_sha256": acceptance["runner_sha256"],
        "hardware": hardware,
        "artifacts_sha256": artifacts,
    }
    write_json(output / "manifest.json", manifest)
    write_json(output / "status.json", {"status": "COMPLETE", "completed_at_utc": ended, "manifest_sha256": sha256(output / "manifest.json")})
    import shutil
    shutil.rmtree(work)
    print(json.dumps({"status": acceptance["status"], "timing_rows": len(all_rows), "median_cells": len(median_rows), "output": str(output.relative_to(ROOT))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
