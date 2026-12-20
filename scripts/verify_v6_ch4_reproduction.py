"""Compare a fresh Chapter 4 run with its hash-pinned reference bundle."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "artifacts/v6/research/ch4-r-analysis-current-lineage-v2"
DEFAULT_RUN = ROOT / "artifacts/v6/research/ch4-r-reproduction-20261219-v1"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/ch4-reproduction-acceptance-20261219-v1"
METRICS = (
    "prevalence", "roc_auc", "average_precision", "recall_at_5pct", "brier",
    "f1_at_locked_threshold", "threshold",
)
COUNT_COLUMNS = (
    "n_all", "n_matured", "n_eligible_b", "n_labeled", "n_low",
    "n_review_score_1", "n_review_score_2", "n_review_score_3",
    "n_review_score_4", "n_review_score_5",
)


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


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--metric-tolerance", type=float, default=0.0001)
    args = parser.parse_args()
    run_dir = args.run_dir if args.run_dir.is_absolute() else ROOT / args.run_dir
    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite Chapter 4 acceptance bundle: {output}")

    reference_manifest = read_json(REFERENCE / "manifest.json")
    run_manifest = read_json(run_dir / "manifest.json")
    exact_fields = (
        "source_lineage", "evaluation_run_id", "evaluation_protocol_sha256", "H_primary_days",
        "label_policy_version", "formal_protocol_lock_status", "test_independence_status",
    )
    for field in exact_fields:
        if run_manifest.get(field) != reference_manifest.get(field):
            raise RuntimeError(f"Fresh Chapter 4 run differs from reference in {field}.")
    if run_manifest.get("status") != "MEASURED_RETROSPECTIVE":
        raise RuntimeError("Fresh Chapter 4 run is not marked MEASURED_RETROSPECTIVE.")
    for section in ("input_sha256", "source_code_sha256"):
        if run_manifest.get(section) != reference_manifest.get(section):
            raise RuntimeError(f"Fresh Chapter 4 run has changed {section}.")

    reference_flow = read_csv(REFERENCE / "sample_flow.csv")
    run_flow = read_csv(run_dir / "sample_flow.csv")
    if len(reference_flow) != len(run_flow):
        raise RuntimeError("Sample flow row count differs from reference.")
    for expected, actual in zip(reference_flow, run_flow, strict=True):
        if expected["split"] != actual["split"]:
            raise RuntimeError("Sample flow split ordering differs from reference.")
        for column in COUNT_COLUMNS:
            if int(expected[column]) != int(actual[column]):
                raise RuntimeError(f"Sample count differs for {expected['split']} / {column}.")

    expected_metrics = {row["model_name"]: row for row in read_csv(REFERENCE / "model_metrics.csv")}
    actual_metrics = {row["model_name"]: row for row in read_csv(run_dir / "model_metrics.csv")}
    if set(expected_metrics) != set(actual_metrics) or len(actual_metrics) != 4:
        raise RuntimeError("Fresh run model IDs differ from the reference.")
    comparisons: list[dict[str, Any]] = []
    max_difference = 0.0
    for model_name in sorted(expected_metrics):
        expected = expected_metrics[model_name]
        actual = actual_metrics[model_name]
        if (int(expected["n"]) != int(actual["n"])
                or int(expected["n_positive"]) != int(actual["n_positive"])
                or expected["run_id"] != actual["run_id"]
                or expected["split"] != actual["split"]):
            raise RuntimeError(f"Fresh model sample metadata differs for {model_name}.")
        for metric in METRICS:
            difference = abs(float(actual[metric]) - float(expected[metric]))
            max_difference = max(max_difference, difference)
            comparisons.append({
                "model_name": model_name, "metric": metric,
                "reference": float(expected[metric]), "reproduced": float(actual[metric]),
                "absolute_difference": difference, "tolerance": args.metric_tolerance,
                "passed": difference <= args.metric_tolerance,
            })
    if max_difference > args.metric_tolerance:
        raise RuntimeError(f"Metric difference {max_difference} exceeds tolerance {args.metric_tolerance}.")

    output.mkdir(parents=True)
    with (output / "metric_comparison.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(comparisons[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(comparisons)
    flow_summary = [{"split": row["split"], **{column: int(row[column]) for column in COUNT_COLUMNS}}
                    for row in run_flow]
    acceptance = {
        "artifact_id": "v6-ch4-r-reproduction-acceptance-v1",
        "status": "PASS_REPRODUCIBILITY_CHECKS",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "reference_artifact_id": "v6-ch4-current-lineage-v2",
        "reproduction_run_dir": str(run_dir.relative_to(ROOT)),
        "reference_manifest_sha256": sha256(REFERENCE / "manifest.json"),
        "reproduction_manifest_sha256": sha256(run_dir / "manifest.json"),
        "source_lineage": run_manifest["source_lineage"],
        "evaluation_protocol_sha256": run_manifest["evaluation_protocol_sha256"],
        "formal_protocol_lock_status": run_manifest["formal_protocol_lock_status"],
        "test_independence_status": run_manifest["test_independence_status"],
        "exact_checks": {
            "lineage_protocol_and_status_match": True,
            "all_input_hashes_match": True,
            "all_source_code_hashes_match": True,
            "sample_flow_counts_match": True,
            "model_ids_and_sample_counts_match": True,
        },
        "model_metric_tolerance_absolute": args.metric_tolerance,
        "max_absolute_metric_difference": max_difference,
        "metric_comparison_count": len(comparisons),
        "all_numeric_metrics_within_tolerance": all(row["passed"] for row in comparisons),
        "sample_flow": flow_summary,
        "model_ids": sorted(actual_metrics),
        "limits": [
            "Reproduction uses the same historical snapshot and partially exposed test; it is not independent validation.",
            "Date-generated fields may differ; hash comparisons are applied to source/input/code, not generated timestamps.",
            "Protocol remains draft and online E19 quality remains NOT_EVALUABLE_YET.",
        ],
    }
    write_json(output / "acceptance.json", acceptance)
    report = f"""# Acceptance tái lập Chương 4

**Kết quả:** `{acceptance['status']}`. Runner mới tái tạo bundle Chương 4 từ cùng source lineage, evaluation protocol, inputs và code hashes.

- Cohort/split counts khớp tuyệt đối với reference; 4 model IDs và n/polarity mỗi model khớp.
- Toàn bộ input/code hashes khớp reference; tối đa chênh lệch metric là `{max_difference:.8f}` (ngưỡng absolute `{args.metric_tolerance:.4f}`).
- Xem [bảng metric diff](metric_comparison.csv), [acceptance JSON](acceptance.json), [gói tái lập mới](../ch4-r-reproduction-20261219-v1/report.md) và [hướng dẫn](../../../../docs/Reproduce_Chapter_4_R.md).

Đây là tái lập hồi cứu trên cùng snapshot; protocol vẫn `draft`, test `partially_exposed`. Acceptance này không phải xác nhận độc lập hoặc đánh giá live.
"""
    report_path = output / "report.md"
    report_path.write_text(report, encoding="utf-8")
    manifest = {
        "artifact_id": acceptance["artifact_id"], "status": acceptance["status"],
        "generated_at_utc": acceptance["generated_at_utc"],
        "acceptance_sha256": sha256(output / "acceptance.json"),
        "metric_comparison_sha256": sha256(output / "metric_comparison.csv"),
        "report_sha256": sha256(report_path),
        "verifier_sha256": sha256(Path(__file__)),
    }
    write_json(output / "manifest.json", manifest)
    print(json.dumps({"status": acceptance["status"], "models": len(actual_metrics), "metrics": len(comparisons), "max_abs_metric_difference": max_difference}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
