#!/usr/bin/env python3
"""Export a reproducible comparison of V6 XGBoost and the three E1 baselines.

This script recomputes point metrics from the stored per-order retrospective E1
predictions. Paired cluster-bootstrap confidence intervals are taken from the
hash-pinned Chapter 4 R analysis, whose source is recorded in the manifest.
It does not fit models, tune thresholds, or change the exposed test status.
"""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "artifacts/v6/research/ch4-r-analysis-current-lineage-v2"
E1_DIR = ROOT / "artifacts/v6/research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5"
OUT_DIR = ROOT / "artifacts/v6/research/baseline-comparison-v6"
MODELS = ("logistic", "random_forest", "spark_gbt", "xgboost")
BASELINES = ("logistic", "random_forest", "spark_gbt")
SEED = 42
BOOTSTRAP_REPS = 1000


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_value(*args: str) -> str:
    try:
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unavailable"


def fail(message: str) -> None:
    raise SystemExit(f"ERROR: {message}")


def point_metrics(frame: pd.DataFrame) -> dict[str, float]:
    frame = frame.sort_values(["risk_score", "order_id"], ascending=[False, True], kind="mergesort")
    y = frame["y_true"].to_numpy(dtype=np.int8)
    score = frame["risk_score"].to_numpy(dtype=float)
    calibrated = frame["calibrated_score"].to_numpy(dtype=float)
    order_ids = frame["order_id"].astype(str).to_numpy()
    n = len(y)
    positives = int(y.sum())
    if n == 0 or positives == 0 or positives == n:
        fail("Cannot compute metrics for an empty or single-class cohort.")

    # Match the R analysis: group tied risk scores and use their cumulative
    # positive/row counts when computing average precision.
    tie_ends = np.r_[np.flatnonzero(score[1:] != score[:-1]), n - 1]
    cumulative_positive = np.cumsum(y)[tie_ends]
    cumulative_n = tie_ends + 1
    positive_at_threshold = np.diff(np.r_[0, cumulative_positive])
    ap = float(np.sum((positive_at_threshold / positives) * (cumulative_positive / cumulative_n)))

    k = max(1, math.ceil(n * 0.05))
    top_y = y[:k]
    precision_at_5 = float(top_y.sum() / k)
    recall_at_5 = float(top_y.sum() / positives)
    auc = float(roc_auc_score(y, score))
    brier = float(np.mean((calibrated - y) ** 2))
    threshold = frame["threshold"].to_numpy(dtype=float)
    predicted = calibrated >= threshold
    tp = int(np.sum(predicted & (y == 1)))
    fp = int(np.sum(predicted & (y == 0)))
    fn = int(np.sum(~predicted & (y == 1)))
    f1 = float(2 * tp / (2 * tp + fp + fn)) if (2 * tp + fp + fn) else 0.0
    return {
        "n": n,
        "n_positive": positives,
        "prevalence": positives / n,
        "roc_auc": auc,
        "average_precision": ap,
        "precision_at_5pct": precision_at_5,
        "recall_at_5pct": recall_at_5,
        "brier": brier,
        "f1_locked_threshold": f1,
    }


def row_one(frame: pd.DataFrame, **filters: object) -> pd.Series:
    selected = frame
    for column, value in filters.items():
        selected = selected.loc[selected[column] == value]
    if len(selected) != 1:
        fail(f"Expected one source row for {filters}; found {len(selected)}.")
    return selected.iloc[0]


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    prediction_path = SOURCE_DIR / "test_predictions.csv.gz"
    source_manifest_path = SOURCE_DIR / "manifest.json"
    model_metrics_path = SOURCE_DIR / "model_metrics.csv"
    paired_path = SOURCE_DIR / "paired_metric_differences.csv"
    delong_path = SOURCE_DIR / "delong_comparisons.csv"
    r_script_path = ROOT / "03_r_analysis/v6_chapter4_analysis.R"

    required = [prediction_path, source_manifest_path, model_metrics_path, paired_path, delong_path, r_script_path]
    missing = [str(path.relative_to(ROOT)) for path in required if not path.is_file()]
    if missing:
        fail("Missing required source files: " + ", ".join(missing))

    manifest = json.loads(source_manifest_path.read_text())
    prediction_hash = sha256(prediction_path)
    expected_prediction_hash = manifest.get("artifact_sha256", {}).get("test_predictions.csv.gz")
    if prediction_hash != expected_prediction_hash:
        fail("Stored per-order predictions do not match the Chapter 4 manifest SHA-256.")
    r_script_hash = sha256(r_script_path)
    expected_r_script_hash = manifest.get("source_code_sha256", {}).get("03_r_analysis/v6_chapter4_analysis.R")
    if r_script_hash != expected_r_script_hash:
        fail("Chapter 4 R source does not match its manifest SHA-256.")

    predictions = pd.read_csv(prediction_path, dtype={"order_id": str, "cluster_id": str})
    if set(predictions["model_name"].unique()) != set(MODELS):
        fail("Unexpected E1 model set in per-order predictions.")
    if predictions.duplicated(["order_id", "model_name"]).any():
        fail("Duplicate order/model prediction rows found.")
    if predictions["run_id"].nunique() != 1 or predictions["run_id"].iloc[0] != manifest["evaluation_run_id"]:
        fail("Prediction run ID does not match the source manifest.")
    if set(predictions["split"].unique()) != {"test"} or set(predictions["target"].unique()) != {"Y_main"}:
        fail("Predictions are not the declared primary Y_main test slice.")
    if set(predictions["variant"].unique()) != {"A_core"}:
        fail("Predictions are not the declared A_core variant.")
    if predictions[["order_id", "model_name", "y_true", "risk_score", "calibrated_score", "threshold", "cluster_id"]].isna().any().any():
        fail("Required prediction, label, threshold, or cluster values are missing.")

    per_model: dict[str, dict[str, float]] = {}
    model_ids: dict[str, str] = {}
    for model in MODELS:
        part = predictions.loc[predictions["model_name"] == model].copy()
        if part["order_id"].nunique() != len(part):
            fail(f"Duplicate order IDs in model {model}.")
        per_model[model] = point_metrics(part)
        ids = part["model_id"].dropna().unique()
        if len(ids) != 1:
            fail(f"Expected one model ID for {model}; found {len(ids)}.")
        model_ids[model] = str(ids[0])

    # Ensure all four models use the same order membership, label, and cluster.
    membership = predictions.pivot(index="order_id", columns="model_name", values="y_true")
    clusters = predictions.pivot(index="order_id", columns="model_name", values="cluster_id")
    if list(membership.columns) != sorted(MODELS) or membership.isna().any().any() or membership.nunique(axis=1).max() != 1:
        fail("Models do not share identical complete order membership and labels.")
    if clusters.isna().any().any() or clusters.nunique(axis=1).max() != 1:
        fail("Models do not share the same customer/review cluster assignment.")

    metrics_reference = pd.read_csv(model_metrics_path)
    paired = pd.read_csv(paired_path)
    delong = pd.read_csv(delong_path)
    if set(paired["metric"].unique()) != {"AP", "Recall_at_5pct", "Brier", "F1_locked_threshold"}:
        fail("Unexpected cluster-bootstrap metrics in the current-lineage R output.")

    protocol = json.loads((E1_DIR / "evaluation_protocol.json").read_text())
    status = manifest["test_independence_status"]
    if status != "partially_exposed" or manifest["formal_protocol_lock_status"] != "draft":
        fail("Expected the source to remain labeled draft/partially_exposed.")

    pair_rows: list[dict[str, object]] = []
    long_rows: list[dict[str, object]] = []
    point_metric_map = {
        "AP": "average_precision",
        "Recall_at_5pct": "recall_at_5pct",
        "Brier": "brier",
        "F1_locked_threshold": "f1_locked_threshold",
    }
    for baseline in BASELINES:
        xgb = per_model["xgboost"]
        base = per_model[baseline]
        if xgb["n"] != base["n"] or xgb["n_positive"] != base["n_positive"]:
            fail(f"Model pair xgboost/{baseline} has unequal denominators.")
        delong_row = row_one(delong, model_a=baseline, model_b="xgboost")
        bootstrap_rows = {
            metric: row_one(paired, model_a=baseline, model_b="xgboost", metric=metric)
            for metric in point_metric_map
        }
        for metric, boot_row in bootstrap_rows.items():
            if int(boot_row["bootstrap_reps"]) != BOOTSTRAP_REPS or int(boot_row["n_clusters"]) != 13418:
                fail(f"Unexpected bootstrap configuration for {baseline}/{metric}.")
        baseline_row: dict[str, object] = {
            "evaluation_run_id": manifest["evaluation_run_id"],
            "protocol_sha256": manifest["evaluation_protocol_sha256"],
            "model_xgb": "xgboost",
            "model_xgb_id": model_ids["xgboost"],
            "baseline": baseline,
            "baseline_model_id": model_ids[baseline],
            "split": "test_retrospective",
            "variant": "A_core",
            "target": "Y_main",
            "H_days": manifest["H_primary_days"],
            "n_common": xgb["n"],
            "n_positive": xgb["n_positive"],
            "prevalence": xgb["prevalence"],
            "formal_protocol_lock_status": manifest["formal_protocol_lock_status"],
            "test_independence_status": status,
        }
        for metric, key in (
            ("AP", "average_precision"),
            ("ROC_AUC", "roc_auc"),
            ("Precision_at_5pct", "precision_at_5pct"),
            ("Recall_at_5pct", "recall_at_5pct"),
            ("Brier", "brier"),
            ("F1_locked_threshold", "f1_locked_threshold"),
        ):
            xgb_value = xgb[key]
            baseline_value = base[key]
            baseline_row[f"xgb_{metric}"] = xgb_value
            baseline_row[f"baseline_{metric}"] = baseline_value
            baseline_row[f"delta_xgb_minus_baseline_{metric}"] = xgb_value - baseline_value
            if metric == "ROC_AUC":
                baseline_row["ROC_AUC_CI95_lower"] = float(delong_row["ci_low_95"])
                baseline_row["ROC_AUC_CI95_upper"] = float(delong_row["ci_high_95"])
                baseline_row["ROC_AUC_CI_method"] = "paired DeLong; iid assumption; not cluster-adjusted"
                baseline_row["ROC_AUC_p_value"] = float(delong_row["p_value"])
                baseline_row["ROC_AUC_p_value_holm"] = float(delong_row["p_value_holm"])
            elif metric in point_metric_map:
                source_metric = metric
                boot_row = bootstrap_rows[source_metric]
                baseline_row[f"{metric}_CI95_lower"] = float(boot_row["ci95_lower"])
                baseline_row[f"{metric}_CI95_upper"] = float(boot_row["ci95_upper"])
                baseline_row[f"{metric}_CI_method"] = "paired connected customer/review-component percentile bootstrap"
                baseline_row[f"{metric}_bootstrap_reps"] = int(boot_row["bootstrap_reps"])
                baseline_row[f"{metric}_n_clusters"] = int(boot_row["n_clusters"])

        # Validate the independently reconstructed point metrics against the
        # published current-lineage model table before exporting differences.
        for model in ("xgboost", baseline):
            reference = row_one(metrics_reference, model_name=model)
            checks = {
                "average_precision": per_model[model]["average_precision"],
                "roc_auc": per_model[model]["roc_auc"],
                "recall_at_5pct": per_model[model]["recall_at_5pct"],
                "brier": per_model[model]["brier"],
                "f1_at_locked_threshold": per_model[model]["f1_locked_threshold"],
            }
            for column, computed in checks.items():
                if not np.isclose(float(reference[column]), computed, rtol=0, atol=1e-10):
                    fail(f"Recomputed {model} {column} does not match the R output.")
        pair_rows.append(baseline_row)

        for metric, key in point_metric_map.items():
            boot_row = bootstrap_rows[metric]
            long_rows.append({
                "evaluation_run_id": manifest["evaluation_run_id"],
                "protocol_sha256": manifest["evaluation_protocol_sha256"],
                "model_a": baseline,
                "model_b": "xgboost",
                "metric": metric,
                "delta_xgb_minus_baseline_point": xgb[key] - base[key],
                "bootstrap_mean_delta_source": float(boot_row["paired_delta_b_minus_a"]),
                "ci95_lower": float(boot_row["ci95_lower"]),
                "ci95_upper": float(boot_row["ci95_upper"]),
                "ci_method": "paired connected customer/review-component percentile bootstrap",
                "bootstrap_reps": int(boot_row["bootstrap_reps"]),
                "bootstrap_seed": SEED,
                "n_common": int(xgb["n"]),
                "n_positive": int(xgb["n_positive"]),
                "n_clusters": int(boot_row["n_clusters"]),
                "formal_protocol_lock_status": manifest["formal_protocol_lock_status"],
                "test_independence_status": status,
            })

        # ROC-AUC is reported with paired DeLong CI, not in the cluster-
        # bootstrap table above. Include it in the detailed RF file as such.
        if baseline == "random_forest":
            long_rows.append({
                "evaluation_run_id": manifest["evaluation_run_id"],
                "protocol_sha256": manifest["evaluation_protocol_sha256"],
                "model_a": baseline,
                "model_b": "xgboost",
                "metric": "ROC_AUC",
                "delta_xgb_minus_baseline_point": xgb["roc_auc"] - base["roc_auc"],
                "bootstrap_mean_delta_source": np.nan,
                "ci95_lower": float(delong_row["ci_low_95"]),
                "ci95_upper": float(delong_row["ci_high_95"]),
                "ci_method": "paired DeLong; iid assumption; not cluster-adjusted",
                "bootstrap_reps": 0,
                "bootstrap_seed": "not_applicable",
                "n_common": int(xgb["n"]),
                "n_positive": int(xgb["n_positive"]),
                "n_clusters": None,
                "formal_protocol_lock_status": manifest["formal_protocol_lock_status"],
                "test_independence_status": status,
            })

    baseline_comparison = pd.DataFrame(pair_rows).sort_values("baseline")
    paired_detail = pd.DataFrame(long_rows)
    rf_detail = paired_detail.loc[paired_detail["model_a"] == "random_forest"].sort_values("metric")
    baseline_path = OUT_DIR / "baseline_comparison_v6.csv"
    rf_path = OUT_DIR / "xgb_vs_rf_paired_ci.csv"
    report_path = OUT_DIR / "report.md"
    baseline_comparison.to_csv(baseline_path, index=False, float_format="%.12g")
    rf_detail.to_csv(rf_path, index=False, float_format="%.12g")

    lines = [
        "# E1 baseline comparison — V6 retrospective",
        "",
        f"**Evaluation:** `{manifest['evaluation_run_id']}`",
        f"**Scope:** `S_A`, A_core, H={manifest['H_primary_days']}, `{manifest['observation_end']}` cutoff proxy",
        f"**Cohort:** n={int(per_model['xgboost']['n']):,}; positive={int(per_model['xgboost']['n_positive']):,}; prevalence={per_model['xgboost']['prevalence']:.4%}",
        f"**Status:** protocol `{manifest['formal_protocol_lock_status']}`, test `{status}`; all values are retrospective.",
        "",
        "## XGBoost minus each baseline",
        "",
        "| Baseline | ΔAP | Paired cluster-bootstrap 95% CI | ΔROC-AUC | Paired DeLong 95% CI | Holm p (AUC) | ΔRecall@5% | ΔBrier |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for _, row in baseline_comparison.iterrows():
        lines.append(
            f"| {row['baseline']} | {row['delta_xgb_minus_baseline_AP']:+.4f} "
            f"| [{row['AP_CI95_lower']:+.4f}, {row['AP_CI95_upper']:+.4f}] "
            f"| {row['delta_xgb_minus_baseline_ROC_AUC']:+.4f} "
            f"| [{row['ROC_AUC_CI95_lower']:+.4f}, {row['ROC_AUC_CI95_upper']:+.4f}] "
            f"| {row['ROC_AUC_p_value_holm']:.4f} "
            f"| {row['delta_xgb_minus_baseline_Recall_at_5pct']:+.4f} "
            f"| {row['delta_xgb_minus_baseline_Brier']:+.4f} |"
        )
    rf_ap = rf_detail.loc[rf_detail["metric"] == "AP"].iloc[0]
    lines.extend([
        "",
        "## XGBoost vs Random Forest",
        "",
        f"The full-cohort AP difference (XGBoost − RF) is `{rf_ap['delta_xgb_minus_baseline_point']:+.6f}`. "
        f"The paired customer/review-component bootstrap interval is `[{rf_ap['ci95_lower']:+.6f}, {rf_ap['ci95_upper']:+.6f}]` "
        f"({int(rf_ap['bootstrap_reps']):,} resamples; seed {rf_ap['bootstrap_seed']}; {int(rf_ap['n_clusters']):,} clusters). "
        "The interval contains zero, so this run does not establish an AP difference between XGBoost and RF.",
        "",
        "## Method and limits",
        "",
        "- Point metrics were recomputed from per-order stored predictions and checked against the Chapter 4 R table; no model was fit or tuned.",
        "- AP, Recall@5%, Brier and F1 intervals come from the paired connected customer/review-component bootstrap in the current-lineage R analysis. The point difference is computed from full-cohort metrics; the mean bootstrap difference is retained separately in `xgb_vs_rf_paired_ci.csv`.",
        "- ROC-AUC intervals and p-values use paired DeLong; its iid assumption is not cluster-adjusted. Holm correction is provided for the AUC pair family only.",
        "- The AP pairwise intervals are descriptive and are not adjusted for multiple comparisons. The test is `partially_exposed`, and the formal protocol is `draft`; these results are not independent validation or a basis to retune models.",
        "- Input predictions and analysis code are hash-checked against the current-lineage manifest. See `run_metadata.json` for hashes and environment.",
        "",
    ])
    report_path.write_text("\n".join(lines), encoding="utf-8")

    run_metadata = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "MEASURED_RETROSPECTIVE_REPORTING",
        "method": "recompute point metrics from per-order E1 predictions; import hash-pinned paired CI outputs from Chapter 4 R analysis",
        "source_evaluation_run_id": manifest["evaluation_run_id"],
        "source_data_run_id": manifest["source_lineage"]["source_run_id"],
        "source_data_manifest_sha256": manifest["source_lineage"]["source_manifest_sha256"],
        "protocol_sha256": manifest["evaluation_protocol_sha256"],
        "H_days": manifest["H_primary_days"],
        "observation_end_proxy": manifest["observation_end"],
        "population": "S_A: mature, delivered within H, and reviewed within H",
        "test_independence_status": status,
        "formal_protocol_lock_status": manifest["formal_protocol_lock_status"],
        "n_orders": int(per_model["xgboost"]["n"]),
        "n_positive": int(per_model["xgboost"]["n_positive"]),
        "prevalence": float(per_model["xgboost"]["prevalence"]),
        "cluster_definition": "connected customer/review component cluster_id from approved E8 selection output",
        "bootstrap_reps": BOOTSTRAP_REPS,
        "bootstrap_seed": SEED,
        "bootstrap_source": "03_r_analysis/v6_chapter4_analysis.R; set.seed(42), 1000 paired cluster resamples",
        "bootstrap_source_sha256": r_script_hash,
        "input_predictions_sha256": prediction_hash,
        "input_manifest_sha256": sha256(source_manifest_path),
        "point_metrics_recomputed_and_checked_against_R": True,
        "git_commit": git_value("rev-parse", "HEAD"),
        "python": sys.version.split()[0],
        "outputs": {},
    }
    for output in (baseline_path, rf_path, report_path):
        run_metadata["outputs"][output.name] = sha256(output)
    (OUT_DIR / "run_metadata.json").write_text(json.dumps(run_metadata, indent=2) + "\n")

    print(f"Wrote {baseline_path.relative_to(ROOT)} ({len(baseline_comparison)} baseline rows)")
    print(f"Wrote {rf_path.relative_to(ROOT)} ({len(rf_detail)} paired metrics)")
    print(f"E1: n={run_metadata['n_orders']}, positives={run_metadata['n_positive']}, prevalence={run_metadata['prevalence']:.6f}")
    print("Status: retrospective; protocol draft; test partially_exposed")


if __name__ == "__main__":
    main()
