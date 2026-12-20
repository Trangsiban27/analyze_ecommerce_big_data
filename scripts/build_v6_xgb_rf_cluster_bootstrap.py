#!/usr/bin/env python3
"""Paired model-comparison bootstrap for the repaired-ca33 E1 test.

Reads frozen, per-order E1 predictions and E8 cluster membership. It does not
fit a model, select a threshold, or alter the exposed retrospective test.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_E1 = ROOT / "artifacts/v6/research/e1-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1"
DEFAULT_E8 = ROOT / "artifacts/v6/research/e8-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1"
DEFAULT_OUT = ROOT / "artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--e1-dir", type=Path, default=DEFAULT_E1)
    parser.add_argument("--e8-dir", type=Path, default=DEFAULT_E8)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--bootstrap-reps", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.bootstrap_reps < 1000:
        raise SystemExit("bootstrap-reps must be at least 1000")
    if args.output_dir.exists():
        raise SystemExit(f"Refusing to overwrite existing output: {args.output_dir}")

    pred_path = args.e1_dir / "results/test_predictions.parquet"
    run_path = args.e1_dir / "results/retrospective_run.json"
    protocol_path = args.e1_dir / "evaluation_protocol.json"
    metrics_path = args.e1_dir / "results/test_metrics.csv"
    e8_path = args.e8_dir / "selection_cohort.parquet"
    e8_manifest_path = args.e8_dir / "e8_manifest.json"
    for path in (pred_path, run_path, protocol_path, metrics_path, e8_path, e8_manifest_path):
        if not path.is_file():
            raise SystemExit(f"Missing input: {path}")

    run = json.loads(run_path.read_text())
    protocol = json.loads(protocol_path.read_text())
    e8_manifest = json.loads(e8_manifest_path.read_text())
    lineage = run["source_lineage"]
    protocol_sha = run["evaluation_protocol_sha256"]
    if e8_manifest.get("evaluation_protocol_sha256") != protocol_sha:
        raise SystemExit("E1/E8 protocol hashes differ")
    if e8_manifest.get("evaluation_run_id") != protocol.get("run_id"):
        raise SystemExit("E1/E8 evaluation run IDs differ")
    if e8_manifest.get("source_lineage") != lineage:
        raise SystemExit("E1/E8 source lineages differ")
    if run.get("formal_protocol_lock_status") != "draft" or run.get("test_independence_status") != "partially_exposed":
        raise SystemExit("Expected retrospective draft/partially_exposed status")

    predictions = pd.read_parquet(pred_path)
    predictions = predictions.loc[
        (predictions["scenario"] == "primary")
        & predictions["model"].isin(["logistic", "random_forest", "spark_gbt", "xgboost"])
    ].copy()
    membership = pd.read_parquet(e8_path)
    membership = membership.loc[
        (membership["scenario"] == "primary") & (membership["split"] == "test"),
        ["order_id", "label_main", "cluster_id"],
    ].copy()
    membership = membership.loc[membership["label_main"].notna()]
    joined = predictions.merge(membership, on="order_id", how="inner", validate="many_to_one")
    if joined["order_id"].nunique() != int(pd.read_csv(metrics_path).query("scenario == 'primary'").iloc[0]["n_labeled"]):
        raise SystemExit(f"Unexpected paired membership: {joined['order_id'].nunique()}")
    if joined[["raw_score", "label_main", "cluster_id"]].isna().any().any():
        raise SystemExit("Missing score, label, or cluster in paired rows")

    wide_score = joined.pivot(index="order_id", columns="model", values="raw_score").sort_index()
    wide_label = joined.pivot(index="order_id", columns="model", values="label_main").sort_index()
    wide_cluster = joined.pivot(index="order_id", columns="model", values="cluster_id").sort_index()
    required = {"logistic", "random_forest", "spark_gbt", "xgboost"}
    if set(wide_score.columns) != required or wide_score.isna().any().any():
        raise SystemExit("The four models do not have identical complete order membership")
    if wide_label.isna().any().any() or wide_label.nunique(axis=1).max() != 1:
        raise SystemExit("Model labels are missing or disagree")
    if wide_cluster.isna().any().any() or wide_cluster.nunique(axis=1).max() != 1:
        raise SystemExit("Model cluster assignments are missing or disagree")

    order_ids = wide_score.index
    y = wide_label["xgboost"].to_numpy(dtype=np.int8)
    scores = {name: wide_score[name].to_numpy(dtype=float) for name in sorted(required)}
    # Match confidence_intervals() ordering: cluster codes follow first
    # appearance in the order_id-sorted cohort, not the arbitrary E8 integer ID.
    cluster_code, cluster_values = pd.factorize(wide_cluster["xgboost"].to_numpy(), sort=False)
    clusters = np.arange(len(cluster_values))
    n_clusters = len(clusters)
    if len(order_ids) != 13558 or int(y.sum()) != 1377 or n_clusters != 13418:
        raise SystemExit("Primary cohort counts differ from the declared E1 cohort")

    point_ap = {name: float(average_precision_score(y, score)) for name, score in scores.items()}
    metric_frame = pd.read_csv(metrics_path)
    primary_metrics = metric_frame.loc[metric_frame["scenario"] == "primary"].set_index("model")
    if not required.issubset(set(primary_metrics.index)):
        raise SystemExit("E1 metrics do not contain the expected four model rows")
    for name, ap in point_ap.items():
        if abs(ap - float(primary_metrics.loc[name, "ap_raw"])) > 1e-12:
            raise SystemExit(f"Recomputed AP differs from E1 metrics for {name}")
    rng = np.random.default_rng(args.seed)
    bootstrap_delta = {name: np.empty(args.bootstrap_reps, dtype=float) for name in sorted(required - {"xgboost"})}
    for draw in range(args.bootstrap_reps):
        sampled = rng.integers(0, n_clusters, size=n_clusters)
        multiplicity = np.bincount(sampled, minlength=n_clusters)
        sample_weight = multiplicity[cluster_code]
        xgb_ap = average_precision_score(y, scores["xgboost"], sample_weight=sample_weight)
        for baseline in bootstrap_delta:
            base_ap = average_precision_score(y, scores[baseline], sample_weight=sample_weight)
            bootstrap_delta[baseline][draw] = xgb_ap - base_ap

    model_ids = joined.groupby("model")["model_id"].agg(lambda x: sorted(set(x))).to_dict()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    csv_path = args.output_dir / "pairwise_cluster_bootstrap.csv"
    rf_csv_path = args.output_dir / "xgb_vs_rf_bootstrap.csv"
    json_path = args.output_dir / "pairwise_cluster_bootstrap.json"
    report_path = args.output_dir / "report.md"
    script_path = Path(__file__).resolve()

    rows = []
    for baseline, samples in bootstrap_delta.items():
        ci_low, ci_high = np.quantile(samples, [0.025, 0.975], method="linear")
        rows.append({
            "evaluation_run_id": protocol["run_id"],
            "source_run_id": lineage["source_run_id"],
            "source_manifest_sha256": lineage["source_manifest_sha256"],
            "protocol_sha256": protocol_sha,
            "split": "test_retrospective", "scenario": "primary", "target": "Y_main", "horizon_days": 60,
            "n_orders": len(order_ids), "n_positive": int(y.sum()), "prevalence": float(y.mean()),
            "cluster_key": "connected customer/review-component cluster_id from E8 selection_cohort.parquet",
            "n_clusters": n_clusters, "model_xgb": model_ids["xgboost"][0],
            "baseline_model_id": model_ids[baseline][0], "baseline": baseline,
            "xgb_ap": point_ap["xgboost"], "baseline_ap": point_ap[baseline],
            "delta_xgb_minus_baseline_ap": point_ap["xgboost"] - point_ap[baseline],
            "ci95_lower": float(ci_low), "ci95_upper": float(ci_high),
            "ci_method": "paired customer/review-component cluster bootstrap percentile interval",
            "bootstrap_reps": args.bootstrap_reps, "seed": args.seed,
            "test_independence_status": "partially_exposed", "formal_protocol_lock_status": "draft",
        })
    out_frame = pd.DataFrame(rows)
    out_frame.to_csv(csv_path, index=False, float_format="%.12g")
    rf_row = out_frame.loc[out_frame["baseline"] == "random_forest"].to_dict(orient="records")[0]
    pd.DataFrame([rf_row]).to_csv(rf_csv_path, index=False, float_format="%.12g")
    json_path.write_text(json.dumps(rows, indent=2) + "\n")
    table_rows = "\n".join(
        f"| {r['baseline']} | {r['xgb_ap']:.6f} | {r['baseline_ap']:.6f} | "
        f"{r['delta_xgb_minus_baseline_ap']:+.6f} | [{r['ci95_lower']:+.6f}; {r['ci95_upper']:+.6f}] |"
        for r in rows
    )
    report_path.write_text(
        "# E1 pairwise AP · paired cluster bootstrap\n\n"
        f"**Evaluation:** `{protocol['run_id']}`  \n"
        f"**Source run:** `{lineage['source_run_id']}`  \n"
        f"**Protocol:** `{protocol_sha}`  \n"
        "**Scope:** H=60, primary `S_A`, temporal test; protocol `draft`, test `partially_exposed`.\n\n"
        f"The same {len(order_ids):,} order IDs and labels (positive={int(y.sum()):,}; "
        f"{n_clusters:,} connected customer/review clusters) were used for all four stored models. "
        "No model was fit or tuned.\n\n"
        "| Baseline | XGB AP | Baseline AP | Δ AP | Paired cluster-bootstrap 95% CI |\n"
        "|---|---:|---:|---:|---:|\n"
        f"{table_rows}\n\n"
        f"Each interval uses {args.bootstrap_reps:,} draws with seed {args.seed}.\n\n"
        "The interval is descriptive and includes uncertainty conditional on the stored models and this cohort. "
        "It does not undo partial test exposure or establish independent validation.\n"
    )
    manifest = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "inputs_sha256": {
            "e1_test_predictions.parquet": sha256(pred_path),
            "e1_test_metrics.csv": sha256(metrics_path),
            "e1_retrospective_run.json": sha256(run_path),
            "e8_selection_cohort.parquet": sha256(e8_path),
            "e8_manifest.json": sha256(e8_manifest_path),
        },
        "script_sha256": sha256(script_path),
        "outputs_sha256": {
            "xgb_vs_rf_bootstrap.csv": sha256(rf_csv_path),
            "pairwise_cluster_bootstrap.csv": sha256(csv_path),
            "pairwise_cluster_bootstrap.json": sha256(json_path),
            "report.md": sha256(report_path),
        },
        "checks": {
            "e1_e8_lineage_and_protocol_match": True,
            "same_order_ids_labels_and_clusters_across_four_models": True,
            "recomputed_point_ap_matches_e1": True,
            "cohort_counts_match_e1": True,
            "no_refit_or_tuning": True,
        },
    }
    (args.output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({"output_dir": str(args.output_dir), "comparison_rows": rows}, indent=2))


if __name__ == "__main__":
    main()
