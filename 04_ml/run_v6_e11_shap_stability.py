"""Measure development-only SHAP group stability across fixed XGBoost seeds."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform

import numpy as np
import pandas as pd
import scipy
import xgboost as xgb
from scipy.stats import spearmanr
from sklearn.metrics import average_precision_score

from audit_v6 import ROOT
from preflight_v6 import write_json
from run_v6_development import fit_preprocess
from run_v6_e14 import build_extended_features, build_variant_matrices, fit_extended_encoder, load_json
from run_v6_e3_development import EXTENDED_GROUPS, feature_group_indices, json_clean
from v6_core_data import CORE_FEATURES
from v6_development_protocol import prepare_development, validate_source_lineage
from v6_exposure import sha_file
from features.transform import FeatureTransformer


DEFAULT_G0 = ROOT / "artifacts/v6/research/g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v3"
DEFAULT_G1 = ROOT / "artifacts/v6/research/g1-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v4"
DEFAULT_E3_DEV = ROOT / "artifacts/v6/research/e3-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v1"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/e11-shap-stability-h60-approved-f35607e5ab324790989cc982bf8697b0-v1"
SEEDS = tuple(range(42, 62))


def report_text(summary: dict, stability: pd.DataFrame) -> str:
    lines = [
        "# E11 V6 · SHAP stability across development seeds",
        "",
        "**Evidence:** `DEVELOPMENT_ONLY`; H=60; only train/val_tune features and labels are used. "
        "No test labels, test predictions, or test metrics are read or produced.",
        "",
        "The selected A_extended candidate and tree-round count are fixed from G1/E3 development; only the XGBoost "
        "random seed changes across 20 fits. This is a seed-sensitivity analysis, not hyperparameter tuning. "
        "Global grouped SHAP is measured on the same val_tune rows in raw-margin/log-odds space.",
        "",
        "## Results",
        "",
        f"Val_tune AP across seeds: mean {summary['val_tune_ap']['mean']:.4f}, "
        f"SD {summary['val_tune_ap']['sd']:.4f}, range "
        f"[{summary['val_tune_ap']['min']:.4f}, {summary['val_tune_ap']['max']:.4f}].",
        f"Pairwise SHAP group-rank Spearman: median {summary['rank_stability']['median_pairwise_spearman']:.3f}; "
        f"5th–95th percentile [{summary['rank_stability']['p05']:.3f}, {summary['rank_stability']['p95']:.3f}].",
        f"Maximum raw-margin additivity residual across all seed/val_tune rows: "
        f"{summary['shap']['max_additivity_residual']:.3g}; tolerance `1e-5`, "
        f"violations {summary['shap']['n_additivity_violations']}.",
        "",
        "| Group | Mean absolute grouped SHAP | Seed SD | Mean rank | Rank range |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in stability.itertuples(index=False):
        lines.append(f"| {row.group} | {row.mean_group_shap:.6f} | {row.sd_group_shap:.6f} | "
                     f"{row.mean_rank:.2f} | {row.min_rank}–{row.max_rank} |")
    lines += [
        "",
        "## Interpretation limits",
        "",
        "Seed stability only describes this fitted development design. It does not establish ranking stability "
        "on new populations or causal importance. E3 retrospective test metrics remain separately labeled "
        "`partially_exposed`; protocol lock and release gates are unchanged. Existing T11/T12 fixture evidence "
        "covers serving parity and additivity for a single technical bundle, not production release.",
        "",
        "Artifacts: [group stability](e11_group_importance_stability.csv), [seed results](e11_seed_results.csv), "
        "[pairwise ranks](e11_pairwise_rank_correlations.csv), [manifest](manifest.json).",
        "",
    ]
    return "\n".join(lines)


def run(g0: Path, g1: Path, e3_dev: Path, source: Path, output: Path) -> None:
    if output.exists():
        raise FileExistsError(f"E11 output already exists: {output}")
    g0_manifest = load_json(g0 / "protocol_manifest.json")
    g1_protocol = load_json(g1 / "protocol_manifest.json")
    g1_run = load_json(g1 / "development_run.json")
    trials = load_json(g1 / "development_trials.json")
    e3_summary = load_json(e3_dev / "e3_summary.json")
    lineage = validate_source_lineage(g0_manifest.get("source_lineage"), "G0")
    for value, role in ((g1_protocol.get("source_lineage"), "G1 protocol"),
                        (g1_run.get("source_lineage"), "G1 run"),
                        (e3_summary.get("source_lineage"), "E3 development")):
        if validate_source_lineage(value, role) != lineage:
            raise ValueError(f"{role} source lineage differs from G0.")
    if g1_protocol.get("scope") != "DEVELOPMENT_ONLY" or g1_protocol.get("test_metrics_computed") is not False:
        raise ValueError("E11 seed stability requires the sealed G1 development artifact.")
    for name, expected in g1_protocol["source_sha256"].items():
        if sha_file(source / name) != expected:
            raise ValueError(f"Source hash mismatch: {name}")

    development, _, dev_protocol = prepare_development(g0, source)
    if dev_protocol["H_primary_days"] != 60:
        raise ValueError("Expected H=60 development membership.")
    analysis = development.loc[development["split"].isin(["train", "val_tune"])].copy()
    order_ids = set(analysis["order_id"].astype(str))
    core = analysis[["order_id", *CORE_FEATURES]].copy()
    extended, audit, _ = build_extended_features(source, order_ids, core)
    frame = analysis[["order_id", "split", "label_main"]].merge(
        extended, on="order_id", how="inner", validate="one_to_one",
    )
    if len(frame) != len(analysis):
        raise ValueError("Development A_extended join changed train/val_tune membership.")
    frames = {split: frame.loc[frame["split"].eq(split)].sort_values("order_id", ignore_index=True)
              for split in ("train", "val_tune")}

    core_preprocess = fit_preprocess(frames["train"], list(g1_protocol["predictors"]))
    core_transformer = FeatureTransformer(core_preprocess)
    eta_train = pd.to_numeric(frames["train"]["est_days"], errors="coerce")
    ext_encoder = fit_extended_encoder(frames["train"])
    matrices, feature_names_by_variant = build_variant_matrices(
        frames, core_transformer, float(eta_train.median()), ext_encoder,
    )
    xgb_candidates = [row for row in trials["candidates"] if row["model"] == "xgboost"]
    e3_metrics = pd.read_csv(e3_dev / "e3_group_metrics.csv")
    selected_id = int(e3_metrics.loc[e3_metrics["variant"].eq("a_extended"), "selected_candidate_id"].iloc[0])
    if len(xgb_candidates) != 4 or selected_id >= len(xgb_candidates):
        raise ValueError("E3 selected XGBoost candidate is absent from the G1 budget.")
    selected = dict(xgb_candidates[selected_id]["parameters"])
    rounds = int(selected.pop("tree_rounds"))
    selected.pop("weight_mode", None)
    names = feature_names_by_variant["a_extended"]
    x_train = matrices["a_extended"]["train"]
    x_tune = matrices["a_extended"]["val_tune"]
    y_train = frames["train"]["label_main"].to_numpy(dtype=np.int64)
    y_tune = frames["val_tune"]["label_main"].to_numpy(dtype=np.int64)
    ids_tune = frames["val_tune"]["order_id"].astype(str).to_numpy()
    dtrain = xgb.DMatrix(x_train, label=y_train, feature_names=names, nthread=2)
    dtune = xgb.DMatrix(x_tune, label=y_tune, feature_names=names, nthread=2)
    group_columns = {group: feature_group_indices(names, logical) for group, logical in EXTENDED_GROUPS.items()}

    seed_rows, group_rows, rank_vectors, max_residual, violations = [], [], [], 0.0, 0
    for seed in SEEDS:
        params = {**selected, "seed": int(seed)}
        booster = xgb.train(params, dtrain, num_boost_round=rounds, verbose_eval=False)
        scores = booster.predict(dtune)
        contribution = booster.predict(dtune, pred_contribs=True)
        margin = booster.predict(dtune, output_margin=True)
        residual = np.abs(contribution.sum(axis=1) - margin)
        local_max = float(residual.max())
        max_residual = max(max_residual, local_max)
        violations += int(np.count_nonzero(residual > 1e-5))
        ap = float(average_precision_score(y_tune, scores))
        seed_rows.append({"seed": int(seed), "val_tune_ap": ap, "tree_rounds": rounds,
                          "candidate_id": selected_id, "max_additivity_residual": local_max})
        importances = {}
        for group, indices in group_columns.items():
            per_row = contribution[:, indices].sum(axis=1)
            importances[group] = float(np.mean(np.abs(per_row)))
        ranked = sorted(importances, key=lambda group: (-importances[group], group))
        rank_vectors.append({group: rank + 1 for rank, group in enumerate(ranked)})
        for group in EXTENDED_GROUPS:
            group_rows.append({"seed": int(seed), "group": group,
                               "mean_abs_group_shap": importances[group],
                               "shap_space": "raw_margin_log_odds"})

    group_frame = pd.DataFrame(group_rows)
    rank_frame = pd.DataFrame(rank_vectors)
    pairs = []
    for left in range(len(SEEDS)):
        for right in range(left + 1, len(SEEDS)):
            rho = spearmanr(rank_frame.iloc[left].to_numpy(), rank_frame.iloc[right].to_numpy()).statistic
            pairs.append({"seed_left": SEEDS[left], "seed_right": SEEDS[right], "spearman_rank_rho": float(rho)})
    pair_table = pd.DataFrame(pairs)
    group_summary = group_frame.groupby("group", sort=True).agg(
        mean_group_shap=("mean_abs_group_shap", "mean"),
        sd_group_shap=("mean_abs_group_shap", "std"),
        min_group_shap=("mean_abs_group_shap", "min"),
        max_group_shap=("mean_abs_group_shap", "max"),
    ).reset_index()
    ranks_long = pd.DataFrame([{"group": group, "rank": row[group]} for row in rank_vectors
                               for group in EXTENDED_GROUPS])
    rank_summary = ranks_long.groupby("group").agg(mean_rank=("rank", "mean"),
                                                     min_rank=("rank", "min"),
                                                     max_rank=("rank", "max")).reset_index()
    group_summary = group_summary.merge(rank_summary, on="group", validate="one_to_one")
    ap_values = np.array([row["val_tune_ap"] for row in seed_rows], dtype=float)
    pair_values = pair_table["spearman_rank_rho"].to_numpy(dtype=float)
    summary = {
        "experiment": "E11_SHAP_SEED_STABILITY",
        "status": "DEVELOPMENT_ONLY",
        "source_lineage": lineage,
        "H_primary_days": 60,
        "protocol_lock_status": g1_protocol["protocol_lock_status"],
        "test_independence_status": g1_protocol["test_independence_status"],
        "test_labels_read": False,
        "test_metrics_computed": False,
        "seeds": list(SEEDS),
        "fixed_candidate_id": selected_id,
        "fixed_tree_rounds": rounds,
        "val_tune_ap": {"mean": float(ap_values.mean()), "sd": float(ap_values.std(ddof=1)),
                         "min": float(ap_values.min()), "max": float(ap_values.max())},
        "rank_stability": {"n_seed_pairs": len(pair_values),
                           "median_pairwise_spearman": float(np.median(pair_values)),
                           "p05": float(np.quantile(pair_values, 0.05)),
                           "p95": float(np.quantile(pair_values, 0.95))},
        "shap": {"value_space": "raw_margin_log_odds", "tolerance": 1e-5,
                 "max_additivity_residual": max_residual, "n_additivity_violations": violations,
                 "n_val_tune_rows_per_seed": int(len(y_tune))},
        "feature_groups": {key: list(value) for key, value in EXTENDED_GROUPS.items()},
        "feature_audit": audit,
    }
    output.mkdir(parents=True)
    pd.DataFrame(seed_rows).to_csv(output / "e11_seed_results.csv", index=False)
    group_summary.to_csv(output / "e11_group_importance_stability.csv", index=False)
    pair_table.to_csv(output / "e11_pairwise_rank_correlations.csv", index=False)
    group_frame.to_csv(output / "e11_seed_group_shap.csv", index=False)
    write_json(output / "e11_summary.json", json_clean(summary))
    (output / "report.md").write_text(report_text(summary, group_summary), encoding="utf-8")

    code_files = ("04_ml/run_v6_e11_shap_stability.py", "04_ml/run_v6_e3_development.py",
                  "04_ml/run_v6_e14.py", "04_ml/run_v6_development.py", "04_ml/v6_development_protocol.py",
                  "04_ml/v6_core_data.py", "04_ml/audit_v6.py", "04_ml/preflight_v6.py",
                  "features/transform.py")
    inputs = [g0 / "protocol_manifest.json", g0 / "development_membership.parquet",
              g0 / "development_a_core.parquet", g0 / "development_labels.parquet",
              g1 / "protocol_manifest.json", g1 / "development_trials.json",
              e3_dev / "e3_summary.json", e3_dev / "e3_group_metrics.csv"]
    input_hashes = {str(path.relative_to(ROOT)): sha_file(path) for path in inputs}
    input_hashes.update({f"dataset/{name}": digest for name, digest in g1_protocol["source_sha256"].items()})
    outputs = [output / "e11_seed_results.csv", output / "e11_group_importance_stability.csv",
               output / "e11_pairwise_rank_correlations.csv", output / "e11_seed_group_shap.csv",
               output / "e11_summary.json", output / "report.md"]
    manifest = {
        "experiment": summary["experiment"],
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": summary["status"], "source_lineage": lineage,
        "input_sha256": input_hashes,
        "code_sha256": {name: sha_file(ROOT / name) for name in code_files},
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "pandas": pd.__version__, "scipy": scipy.__version__, "xgboost": xgb.__version__},
        "cohort_scope": {"splits": ["train", "val_tune"], "n_seeds": len(SEEDS),
                         "test_labels_read": False, "test_metrics_computed": False},
        "outputs_sha256": {path.name: sha_file(path) for path in outputs},
    }
    write_json(output / "manifest.json", json_clean(manifest))
    print(f"E11 seed stability → {output}")
    print(f"median pairwise SHAP group-rank rho: {summary['rank_stability']['median_pairwise_spearman']:.3f}")
    print(f"max SHAP additivity residual: {max_residual:.8g}; violations={violations}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g0", type=Path, default=DEFAULT_G0)
    parser.add_argument("--g1", type=Path, default=DEFAULT_G1)
    parser.add_argument("--e3-dev", type=Path, default=DEFAULT_E3_DEV)
    parser.add_argument("--source", type=Path, default=ROOT / "dataset")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    run(args.g0, args.g1, args.e3_dev, args.source, args.output)


if __name__ == "__main__":
    main()
