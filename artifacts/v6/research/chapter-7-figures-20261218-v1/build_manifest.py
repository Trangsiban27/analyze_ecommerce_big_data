#!/usr/bin/env python3
"""Build a hash-pinned manifest for Chapter 7 figures and audits."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow
import xgboost

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def add_path(paths: set[str], path: str) -> None:
    candidate = (ROOT / path).resolve()
    if not candidate.is_file():
        raise SystemExit(f"Manifest input does not exist: {path}")
    paths.add(candidate.relative_to(ROOT).as_posix())


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


input_paths: set[str] = set()
r_inputs = [
    "artifacts/v6/research/ch4-r-analysis-current-lineage-v2/test_predictions.csv.gz",
    "artifacts/v6/research/e1-retrospective-h60-v1/results/test_metrics.csv",
    "artifacts/v6/research/e1-retrospective-h60-v1/results/top_k.csv",
    "artifacts/v6/research/e1-retrospective-h60-v1/results/reliability.csv",
    "artifacts/v6/research/e1-retrospective-h60-v1/results/cohort_coverage.csv",
    "artifacts/v6/research/e3-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/e3_development_grouped_shap_reference.csv",
    "artifacts/v6/research/e3-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v1/e3_retrospective_group_metrics.csv",
    "artifacts/v6/research/e10-scale-20261218-v1/runs.csv",
    "artifacts/v6/research/e12-j1-j4-current-20261218-v3/scale_summary.csv",
    "artifacts/v6/research/e14-retrospective-h60-v1/paired_cluster_bootstrap.csv",
    "artifacts/v6/research/e15-horizon-audit-h60-v1/test_horizons.csv",
    "artifacts/v6/research/ch4-r-analysis-current-lineage-v2/e8_r/glm_associations.csv",
]
for path in r_inputs:
    add_path(input_paths, path)

lineage_audit_path = OUT / "lineage_parity_audit.json"
shap_summary_path = OUT / "single_order_shap_summary.json"
exposure_summary_path = (ROOT / "artifacts/v6/research/g0-t18-test-exposure-v1/summary.json").resolve()
if not lineage_audit_path.is_file() or not shap_summary_path.is_file():
    raise SystemExit("Run lineage and SHAP audit scripts before building the manifest.")
lineage_audit = read_json(lineage_audit_path)
shap_summary = read_json(shap_summary_path)
for item in lineage_audit["inputs"]:
    add_path(input_paths, item["path"])
for path in shap_summary["input_sha256"]:
    add_path(input_paths, path)
add_path(input_paths, "artifacts/v6/research/g0-t18-test-exposure-v1/summary.json")
add_path(input_paths, "artifacts/v6/research/g0-t18-test-exposure-v1/test_exposure_audit.csv")

pred_path = ROOT / r_inputs[0]
pred = pd.read_csv(pred_path, compression="gzip")
pred = pred.loc[
    pred["split"].eq("test")
    & pred["target"].eq("Y_main")
    & pred["variant"].eq("A_core")
    & pred["model_name"].isin(["logistic", "random_forest", "spark_gbt", "xgboost"])
]
canonical = pd.read_csv(ROOT / r_inputs[1])
canonical = canonical.loc[canonical["scenario"].eq("primary")]
ap_by_model = {}
for model, frame in pred.groupby("model_name", sort=False):
    frame = frame.sort_values("calibrated_score", ascending=False, kind="stable")
    score = frame["calibrated_score"].to_numpy()
    label = frame["y_true"].to_numpy(dtype="int64")
    group_end = pd.Series(score).groupby(pd.Series(score), sort=False).indices
    # Stable descending order already puts equal-score rows together; retain each tie block end.
    ends = [max(index) for index in group_end.values()]
    ends.sort()
    tp = label.cumsum()[ends]
    fp = (1 - label).cumsum()[ends]
    recall = tp / label.sum()
    precision = tp / (tp + fp)
    ap = float((pd.Series(recall).diff().fillna(recall[0]).to_numpy() * precision).sum())
    reference = float(canonical.loc[canonical["model"].eq(model), "ap_calibrated"].iloc[0])
    ap_by_model[model] = {"computed": ap, "canonical": reference, "abs_difference": abs(ap - reference)}
    if len(frame) != 13_558 or int(label.sum()) != 1_377 or abs(ap - reference) > 1e-10:
        raise SystemExit(f"E1 AP check failed for {model}.")

r_version = subprocess.run(["Rscript", "--version"], capture_output=True, text=True, check=True)
r_line = (r_version.stdout + r_version.stderr).strip()
figure_paths = sorted(OUT.glob("fig7_*.png"), key=lambda p: int(p.stem.split("_")[1]))
if len(figure_paths) != 15:
    raise SystemExit(f"Expected 15 Chapter 7 figures; found {len(figure_paths)}.")
outputs = [
    *figure_paths,
    OUT / "lineage_parity_audit.json",
    OUT / "lineage_parity_report.md",
    OUT / "test_exposure_overlap_summary.csv",
    OUT / "single_order_shap_features.csv",
    OUT / "single_order_shap_grouped.csv",
    OUT / "single_order_shap_summary.json",
    OUT / "single_order_shap_report.md",
    OUT / "report.md",
]
for path in outputs:
    if not path.is_file():
        raise SystemExit(f"Expected output missing: {path.name}")

scripts = [
    OUT / "generate_figures.R",
    OUT / "verify_lineage_parity.py",
    OUT / "generate_single_order_shap.py",
    OUT / "build_manifest.py",
]
manifest = {
    "artifact_id": "chapter-7-figures-20261218-v1",
    "generated_at": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(timespec="seconds"),
    "status": "FIGURES_AND_AUDITS_GENERATED_WITH_SOURCE_PARITY",
    "generation_commands": [
        "./.venv/bin/python artifacts/v6/research/chapter-7-figures-20261218-v1/verify_lineage_parity.py",
        "./.venv/bin/python artifacts/v6/research/chapter-7-figures-20261218-v1/generate_single_order_shap.py",
        "Rscript artifacts/v6/research/chapter-7-figures-20261218-v1/generate_figures.R",
        "./.venv/bin/python artifacts/v6/research/chapter-7-figures-20261218-v1/build_manifest.py",
    ],
    "runtime": {
        "R": r_line,
        "python": __import__("sys").version.split()[0],
        "pandas": pd.__version__,
        "pyarrow": pyarrow.__version__,
        "xgboost": xgboost.__version__,
        "R_graphics": "base R Quartz PNG",
    },
    "scope": {
        "model_retrained": False,
        "test_suite_run": False,
        "test_rows_read_for_single_order_shap": False,
        "single_order_shap_split": "val_tune",
        "test_independence_status": "partially_exposed",
        "protocol_lock_status": "draft",
        "e19": "NOT_EVALUABLE_YET",
    },
    "e1_pr_curve_check": {
        "n_labeled": 13_558,
        "n_positive": 1_377,
        "models": ap_by_model,
        "max_abs_ap_difference_vs_canonical": max(x["abs_difference"] for x in ap_by_model.values()),
    },
    "lineage_parity_audit": {
        "status": lineage_audit["status"],
        "matched_prediction_rows": lineage_audit["evaluation_runs"]["prediction_comparison"]["matched_rows"],
        "max_abs_score_difference": lineage_audit["evaluation_runs"]["prediction_comparison"]["max_abs_score_difference"],
        "active_chapter_2_generation": lineage_audit["active_chapter_2_generation"],
    },
    "single_order_shap": {
        "status": shap_summary["status"],
        "example": shap_summary["example"],
        "scope": shap_summary["scope"],
    },
    "test_exposure": lineage_audit["test_exposure_audit"],
    "scripts": [
        {"path": p.relative_to(ROOT).as_posix(), "sha256": sha256(p), "size_bytes": p.stat().st_size}
        for p in scripts
    ],
    "inputs": [
        {"path": p, "sha256": sha256(ROOT / p), "size_bytes": (ROOT / p).stat().st_size}
        for p in sorted(input_paths)
    ],
    "outputs": [
        {"path": p.relative_to(ROOT).as_posix(), "sha256": sha256(p), "size_bytes": p.stat().st_size}
        for p in outputs
    ],
}
(OUT / "manifest.json").write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(f"Built manifest for {len(figure_paths)} figures and {len(outputs)} outputs.")
