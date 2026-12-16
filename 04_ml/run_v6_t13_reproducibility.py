"""Repeat the V6 development-only training pipeline and compare its outputs."""

from __future__ import annotations

import argparse
import csv
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "04_ml") not in sys.path:
    sys.path.insert(0, str(ROOT / "04_ml"))
from v6_development_protocol import validate_source_lineage

DEFAULT_G0 = ROOT / "artifacts/v6/research/g0-development-probe"
DEFAULT_SOURCE = ROOT / "dataset"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-t13-reproducibility-v2"
TOLERANCE = 1e-12
OUTPUT_FILES = (
    "protocol_manifest.json", "source_timestamp_coverage.csv", "development_metrics.csv",
    "development_predictions.parquet", "development_trials.json", "development_run.json",
    "xgb_bundle/metadata.json", "xgb_bundle/model.json", "xgb_bundle/preprocess.json",
    "xgb_bundle/threshold.json",
)
CODE_FILES = (
    "04_ml/run_v6_t13_reproducibility.py", "04_ml/run_v6_development.py",
    "04_ml/v6_spark_gbt_worker.py",
    "04_ml/v6_development_protocol.py", "04_ml/audit_v6.py", "04_ml/preflight_v6.py",
    "04_ml/evaluate.py", "04_ml/v6_exposure.py", "features/contract.py",
    "features/transform.py", "features/calibration.py",
)


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolve_image_id(image: str | None) -> str | None:
    if image is None:
        return None
    result = subprocess.run(
        ["docker", "image", "inspect", image, "--format", "{{.Id}}"],
        check=True, capture_output=True, text=True,
    )
    image_id = result.stdout.strip()
    if not image_id.startswith("sha256:"):
        raise ValueError("Docker did not return an immutable Spark image ID.")
    return image_id


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def invoke_development(
    *, preflight: Path, source: Path, output: Path, spark_image: str | None,
) -> None:
    runner = ROOT / "04_ml/run_v6_development.py"
    command = [
        sys.executable, str(runner), "--preflight-dir", str(preflight),
        "--data-dir", str(source), "--output-dir", str(output),
    ]
    env = os.environ.copy()
    if spark_image:
        env["V6_SPARK_GBT_DOCKER_IMAGE"] = spark_image
    else:
        env.pop("V6_SPARK_GBT_DOCKER_IMAGE", None)
    subprocess.run(command, check=True, text=True, env=env)


def compare_metric_tables(left: Path, right: Path) -> dict:
    a, b = pd.read_csv(left), pd.read_csv(right)
    if list(a.columns) != list(b.columns) or len(a) != len(b):
        raise ValueError("Development metric schemas or row counts differ.")
    numeric = [name for name in a if pd.api.types.is_numeric_dtype(a[name])]
    categorical = [name for name in a if name not in numeric]
    for name in categorical:
        if not a[name].fillna("<NULL>").equals(b[name].fillna("<NULL>")):
            raise ValueError(f"Development metric values differ in {name}.")
    max_diff = 0.0
    for name in numeric:
        av, bv = a[name].to_numpy(dtype=float), b[name].to_numpy(dtype=float)
        if not np.array_equal(np.isnan(av), np.isnan(bv)):
            raise ValueError(f"Null pattern differs in development metric {name}.")
        diff = float(np.nanmax(np.abs(av - bv))) if np.isfinite(av).any() else 0.0
        max_diff = max(max_diff, diff)
        if diff > TOLERANCE:
            raise ValueError(f"Development metric {name} differs by {diff:g}.")
    return {"rows": len(a), "columns": list(a.columns), "max_numeric_abs_diff": max_diff}


def compare_predictions(left: Path, right: Path) -> dict:
    key = ["model", "split", "order_id"]
    a = pd.read_parquet(left).sort_values(key, kind="mergesort").reset_index(drop=True)
    b = pd.read_parquet(right).sort_values(key, kind="mergesort").reset_index(drop=True)
    if list(a.columns) != list(b.columns) or len(a) != len(b):
        raise ValueError("Development prediction schemas or row counts differ.")
    for name in key + ["y_main"]:
        if not a[name].equals(b[name]):
            raise ValueError(f"Development prediction membership differs in {name}.")
    score_diffs: dict[str, float] = {}
    for name in ("raw_score", "calibrated_score"):
        av, bv = a[name].to_numpy(dtype=float), b[name].to_numpy(dtype=float)
        if not np.array_equal(np.isnan(av), np.isnan(bv)):
            raise ValueError(f"Null pattern differs in development prediction {name}.")
        diff = float(np.nanmax(np.abs(av - bv))) if np.isfinite(av).any() else 0.0
        score_diffs[name] = diff
        if diff > TOLERANCE:
            raise ValueError(f"Development prediction {name} differs by {diff:g}.")
    return {"rows": len(a), "scored_splits": sorted(a["split"].unique().tolist()),
            "models": sorted(a["model"].unique().tolist()), "max_abs_diff": score_diffs}


def compare_json_exact(left: Path, right: Path, name: str) -> dict:
    a = json.loads(left.read_text(encoding="utf-8"))
    b = json.loads(right.read_text(encoding="utf-8"))
    if a != b:
        raise ValueError(f"JSON development output differs: {name}.")
    return {"exact": True, "sha256": sha_file(left)}


def audit_run(
    path: Path,
    *,
    source_lineage: dict[str, str],
    g0_protocol_sha256: str,
    g0_split_manifest_sha256: str,
) -> dict:
    run = json.loads((path / "development_run.json").read_text(encoding="utf-8"))
    protocol_path = path / "protocol_manifest.json"
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    metadata = json.loads((path / "xgb_bundle/metadata.json").read_text(encoding="utf-8"))
    for role, value in (
        ("T13 generated protocol", protocol.get("source_lineage")),
        ("T13 development run", run.get("source_lineage")),
        ("T13 bundle metadata", metadata.get("source_lineage")),
    ):
        if validate_source_lineage(value, role) != source_lineage:
            raise ValueError(f"{role} source lineage differs from the approved G0 lineage.")
    if (protocol.get("ref_g0_protocol_sha256") != g0_protocol_sha256 or
            protocol.get("g0_split_manifest_sha256") != g0_split_manifest_sha256):
        raise ValueError("T13 run does not reference the verified G0 protocol and split manifest.")
    if run.get("artifact_sha256", {}).get("protocol_manifest.json") != sha_file(protocol_path):
        raise ValueError("T13 run record does not bind its protocol manifest.")
    if metadata.get("protocol_manifest_sha256") != sha_file(protocol_path):
        raise ValueError("T13 bundle metadata does not bind its protocol manifest.")

    top_level_files = {name for name in OUTPUT_FILES if "/" not in name and name != "development_run.json"}
    if set(run.get("artifact_sha256", {})) != top_level_files:
        raise ValueError("T13 run record has an unexpected top-level artifact hash map.")
    for name, expected in run["artifact_sha256"].items():
        if sha_file(path / name) != expected:
            raise ValueError(f"T13 generated artifact hash mismatch: {name}.")

    bundle_files = run.get("bundle", {}).get("files_sha256")
    if not isinstance(bundle_files, dict) or set(bundle_files) != {
        "metadata.json", "model.json", "preprocess.json", "threshold.json",
    }:
        raise ValueError("T13 development run has an unexpected bundle hash map.")
    for name, expected in bundle_files.items():
        if sha_file(path / "xgb_bundle" / name) != expected:
            raise ValueError(f"T13 development bundle hash mismatch: {name}.")
    bundle_digest = hashlib.sha256(
        json.dumps(bundle_files, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if run["bundle"].get("bundle_sha256") != bundle_digest:
        raise ValueError("T13 bundle digest does not match its file hash map.")
    if run.get("scope") != "DEVELOPMENT_ONLY" or run.get("test_metrics_computed") is not False:
        raise ValueError("T13 run is not marked as development-only with no test metrics.")
    if protocol.get("scope") != "DEVELOPMENT_ONLY" or protocol.get("test_metrics_computed") is not False:
        raise ValueError("T13 protocol indicates test evaluation.")
    if "test" in run.get("n_orders_by_split", {}):
        raise ValueError("T13 development run unexpectedly includes a test split.")
    if set(run.get("n_orders_by_split", {})) != {"train", "val_tune", "val_calibrate"}:
        raise ValueError("T13 run has unexpected development split keys.")
    if protocol.get("seed") != 42:
        raise ValueError("T13 seed differs from the pinned G1 development seed.")
    if protocol.get("timestamp_coverage", {}).get("test_label_columns_read") is not False:
        raise ValueError("T13 preflight recorded reading test label columns.")
    for name in OUTPUT_FILES:
        if not (path / name).is_file():
            raise ValueError(f"T13 expected development output is missing: {name}")
    return {"protocol": protocol, "run": run, "files_sha256": {name: sha_file(path / name) for name in OUTPUT_FILES}}


def run(preflight: Path, source: Path, output: Path, spark_image: str | None) -> None:
    if output.exists():
        raise FileExistsError(f"Use a fresh output directory: {output}")
    g0_protocol_path = preflight / "protocol_manifest.json"
    g0_split_manifest_path = preflight / "split_manifest.json"
    g0_protocol = json.loads(g0_protocol_path.read_text(encoding="utf-8"))
    g0_split_manifest = json.loads(g0_split_manifest_path.read_text(encoding="utf-8"))
    source_lineage = validate_source_lineage(g0_protocol.get("source_lineage"), "G0 protocol")
    if validate_source_lineage(g0_split_manifest.get("source_lineage"), "G0 split manifest") != source_lineage:
        raise ValueError("G0 protocol and split manifest source lineage differ.")
    g0_protocol_sha256 = sha_file(g0_protocol_path)
    g0_split_manifest_sha256 = sha_file(g0_split_manifest_path)
    if (g0_protocol.get("split_manifest_hash") != g0_split_manifest_sha256 or
            g0_protocol.get("artifacts_sha256", {}).get("split_manifest.json") != g0_split_manifest_sha256):
        raise ValueError("G0 protocol does not bind the supplied split manifest.")
    if spark_image and shutil.which("docker") is None:
        raise RuntimeError("Docker was requested, but the docker CLI is unavailable.")
    spark_image_id = resolve_image_id(spark_image)

    with TemporaryDirectory(prefix="v6-t13-", dir="/private/tmp") as temp:
        work = Path(temp)
        run_a, run_b = work / "run-a", work / "run-b"
        invoke_development(preflight=preflight, source=source, output=run_a, spark_image=spark_image_id)
        invoke_development(preflight=preflight, source=source, output=run_b, spark_image=spark_image_id)
        a = audit_run(
            run_a, source_lineage=source_lineage, g0_protocol_sha256=g0_protocol_sha256,
            g0_split_manifest_sha256=g0_split_manifest_sha256,
        )
        b = audit_run(
            run_b, source_lineage=source_lineage, g0_protocol_sha256=g0_protocol_sha256,
            g0_split_manifest_sha256=g0_split_manifest_sha256,
        )
        if a["protocol"] != b["protocol"]:
            raise ValueError("T13 execution protocol differs between repeat runs.")
        for key in ("source_sha256", "ref_g0_protocol_sha256", "g0_split_manifest_sha256",
                    "source_lineage", "cohort_order_ids_sha256", "code_sha256", "seed", "predictors"):
            if a["protocol"].get(key) != b["protocol"].get(key):
                raise ValueError(f"T13 input lineage differs between runs: {key}.")

        metric_result = compare_metric_tables(run_a / "development_metrics.csv", run_b / "development_metrics.csv")
        prediction_result = compare_predictions(
            run_a / "development_predictions.parquet", run_b / "development_predictions.parquet",
        )
        trials_result = compare_json_exact(run_a / "development_trials.json", run_b / "development_trials.json", "trials")
        preprocess_result = compare_json_exact(run_a / "xgb_bundle/preprocess.json", run_b / "xgb_bundle/preprocess.json", "preprocess")
        threshold_result = compare_json_exact(run_a / "xgb_bundle/threshold.json", run_b / "xgb_bundle/threshold.json", "threshold")
        metadata_result = compare_json_exact(run_a / "xgb_bundle/metadata.json", run_b / "xgb_bundle/metadata.json", "metadata")
        trials = json.loads((run_a / "development_trials.json").read_text(encoding="utf-8"))
        spark_candidate = next(row for row in trials["candidates"] if row["model"] == "spark_gbt")
        spark_version = spark_candidate["parameters"]["spark_version"]
        file_hash_match = {name: a["files_sha256"][name] == b["files_sha256"][name] for name in OUTPUT_FILES}

        output.mkdir(parents=True, exist_ok=False)
        result = {
            "run_id": "v6-t13-reproducibility-r2",
            "status": "PASS_DEVELOPMENT_REPRODUCIBILITY",
            "scope": "DEVELOPMENT_ONLY",
            "test_metrics_computed": False,
            "test_label_columns_read": False,
            "source_lineage_status": "VALIDATED",
            "seed": a["protocol"]["seed"],
            "split_counts": a["run"]["n_orders_by_split"],
            "source_sha256": a["protocol"]["source_sha256"],
            "source_lineage": source_lineage,
            "g0_protocol_sha256": g0_protocol_sha256,
            "split_manifest_sha256": g0_split_manifest_sha256,
            "cohort_order_ids_sha256": a["protocol"]["cohort_order_ids_sha256"],
            "code_sha256": a["protocol"]["code_sha256"],
            "spark_runtime_image": spark_image,
            "spark_runtime_image_id": spark_image_id,
            "spark_gbt_version": spark_version,
            "host_package_versions": a["protocol"]["environment"],
            "tolerance": TOLERANCE,
            "metrics": metric_result,
            "predictions": prediction_result,
            "trials_exact": trials_result,
            "preprocessing_exact": preprocess_result,
            "calibration_threshold_exact": threshold_result,
            "model_metadata_exact": metadata_result,
            "all_output_file_hashes_exact": all(file_hash_match.values()),
            "output_file_hash_match": file_hash_match,
            "output_files_with_different_serialized_hash": [name for name, exact in file_hash_match.items() if not exact],
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "limitations": [
                "This confirms repeatability of the current development runner, not byte identity with the historical G1 runner.",
                "No test labels, test metrics, or test predictions were read or computed by either repeat run.",
                "T13 does not change the G1 bundle from DEVELOPMENT_ONLY or lock the formal protocol.",
            ],
        }
        write_json(output / "summary.json", result)
        report = f"""# T13 · Lặp lại pipeline V6 trên development

**Kết quả:** PASS trong tolerance cho hai lần chạy độc lập với cùng source, G0 split, code, seed `42` và cùng immutable Spark image. Membership/order, trials, preprocessing, calibration, metadata và các file model bundle giống hệt; bảng metric và prediction cùng giá trị trong sai số cho phép. `development_predictions.parquet` có byte hash khác do nhiễu số học ở mức dưới tolerance; `development_run.json` khác theo vì lưu hash parquet.

- Split development: `{json.dumps(result['split_counts'], ensure_ascii=False, sort_keys=True)}`.
- Sai khác metric số tối đa: `{metric_result['max_numeric_abs_diff']:.12g}`; sai khác score tối đa: raw `{prediction_result['max_abs_diff']['raw_score']:.12g}`, calibrated `{prediction_result['max_abs_diff']['calibrated_score']:.12g}`; ngưỡng cho phép `{TOLERANCE:g}`.
- Byte hash khớp: **{sum(file_hash_match.values())}/{len(file_hash_match)}**; các output có hash khác: `{', '.join(name for name, exact in file_hash_match.items() if not exact) or 'không có'}`. Hash model JSON, preprocessing, calibration/threshold và metadata vẫn giống hệt.
- Seed: `42`; Spark GBT `{spark_version}` trong image `{spark_image_id or 'host Spark'}`; host package versions: `{json.dumps(result['host_package_versions'], ensure_ascii=False, sort_keys=True)}`.
- Cả hai run đều `DEVELOPMENT_ONLY`, `test_metrics_computed=false`, chỉ gồm train/val_tune/val_calibrate. Preflight chỉ đọc timestamp và danh tính candidate split, không đọc cột nhãn test.

T13 xác nhận khả năng lặp lại của **runner hiện tại**, không chứng minh byte identity với G1 lịch sử có runner hash khác. Bundle vẫn `DEVELOPMENT_ONLY`; protocol `draft`, test independence `partially_exposed`. Kết quả này không phải đánh giá độc lập và không nâng release gate.
"""
        (output / "report.md").write_text(report, encoding="utf-8")
        input_manifest = json.loads((preflight / "protocol_manifest.json").read_text(encoding="utf-8"))
        code_hashes = {name: sha_file(ROOT / name) for name in CODE_FILES}
        output_hashes = {name: sha_file(output / name) for name in ("summary.json", "report.md")}
        write_json(output / "manifest.json", {
            "run_id": result["run_id"],
            "status": result["status"],
            "protocol_status": "draft",
            "test_independence_status": input_manifest.get("test_independence_status", "unknown"),
            "source_lineage_status": result["source_lineage_status"],
            "source_lineage": source_lineage,
            "source_g0_protocol_sha256": g0_protocol_sha256,
            "source_split_manifest_sha256": g0_split_manifest_sha256,
            "input_sha256": {
                "g0_protocol_manifest": sha_file(preflight / "protocol_manifest.json"),
                "g0_split_manifest": sha_file(preflight / "split_manifest.json"),
                "g0_development_membership": sha_file(preflight / "development_membership.parquet"),
                "g0_development_labels": sha_file(preflight / "development_labels.parquet"),
                "g0_development_features": sha_file(preflight / "development_a_core.parquet"),
                **{f"source:{name}": digest for name, digest in input_manifest["data_sha256"].items()},
            },
            "code_sha256": code_hashes,
            "spark_runtime_image_id": spark_image_id,
            "repeated_output_sha256": a["files_sha256"],
            "summary_sha256": output_hashes["summary.json"],
            "report_sha256": output_hashes["report.md"],
            "tolerance": TOLERANCE,
            "no_test_label_or_metric_use": True,
            "research_only": True,
        })


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight-dir", type=Path, default=DEFAULT_G0)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--spark-image", default=None,
                        help="Optional offline PySpark image used only for the Spark GBT estimator.")
    args = parser.parse_args()
    run(args.preflight_dir, args.data_dir, args.output_dir, args.spark_image)


if __name__ == "__main__":
    main()
