"""Run E3 feature-group ablation on the already-exposed V6 retrospective S_A test.

All feature/model choices are fitted or selected using train/val_tune only.
Test results are reported as RETROSPECTIVE_OBSERVATION_PROXY because the
registered test status is partially_exposed; no independence is claimed.
"""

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

from audit_v6 import ORDERS, development_data
from preflight_v6 import write_json
from run_v6_development import fit_preprocess
from run_v6_e14 import (
    ETA,
    build_extended_features,
    build_variant_matrices,
    fit_extended_encoder,
    load_json,
)
from run_v6_e3_development import (
    BASE_VARIANTS,
    EXTENDED_GROUPS,
    feature_group_indices,
    fit_and_select,
    json_clean,
    metrics,
)
from v6_core_data import CORE_FEATURES, audit_core_data, require_unique
from v6_development_protocol import prepare_development, validate_source_lineage
from v6_exposure import sha_file
from v6_retrospective_metrics import cluster_codes, weighted_top_recall
from features.transform import FeatureTransformer


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_G0 = ROOT / "artifacts/v6/research/g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v3"
DEFAULT_G1 = ROOT / "artifacts/v6/research/g1-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v4"
DEFAULT_E1 = ROOT / "artifacts/v6/research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5"
DEFAULT_E3_DEV = ROOT / "artifacts/v6/research/e3-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v1"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/e3-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v1"
SPLITS = ("train", "val_tune")


def paired_cluster_intervals(frame: pd.DataFrame, predictions: dict[str, np.ndarray],
                             comparisons: list[tuple[str, str, str]], *, samples: int = 1000,
                             seed: int = 42) -> pd.DataFrame:
    labels = frame["label_main"].to_numpy(dtype=np.int64)
    ids = frame["order_id"].astype(str).to_numpy()
    codes = cluster_codes(frame)
    n_clusters = int(codes.max()) + 1
    rng = np.random.default_rng(seed)
    rows = []
    for left, right, contrast in comparisons:
        left_scores, right_scores = predictions[left], predictions[right]
        left_rank = np.lexsort((ids, -left_scores))
        right_rank = np.lexsort((ids, -right_scores))

        def values(weights):
            ap_left = average_precision_score(labels, left_scores, sample_weight=weights)
            ap_right = average_precision_score(labels, right_scores, sample_weight=weights)
            recall_left = weighted_top_recall(labels, weights, left_rank, 0.05)
            recall_right = weighted_top_recall(labels, weights, right_rank, 0.05)
            return np.array([ap_right - ap_left, recall_right - recall_left], dtype=float)

        center = values(np.ones(len(frame), dtype=int))
        draws = []
        for _ in range(samples):
            sampled = rng.integers(0, n_clusters, size=n_clusters)
            weights = np.bincount(sampled, minlength=n_clusters)[codes]
            if 0 < int(weights @ labels) < int(weights.sum()):
                draws.append(values(weights))
        if not draws:
            raise ValueError(f"No two-class bootstrap draws for {contrast}.")
        low, high = np.quantile(np.asarray(draws), [0.025, 0.975], axis=0)
        for index, metric in enumerate(("ap", "recall_at_5pct")):
            rows.append({"contrast": contrast, "left_variant": left, "right_variant": right,
                         "metric": metric, "delta": float(center[index]),
                         "ci95_lower": float(low[index]), "ci95_upper": float(high[index]),
                         "n_clusters": n_clusters, "n_orders": int(len(frame)),
                         "bootstrap_draws_used": int(len(draws)), "seed": seed})
    return pd.DataFrame(rows)


def report_text(summary: dict, table: pd.DataFrame, ci: pd.DataFrame, shap: pd.DataFrame) -> str:
    lines = [
        "# E3 V6 · Retrospective grouped feature ablation",
        "",
        "**Evidence:** `RETROSPECTIVE_OBSERVATION_PROXY`; H=60; S_A only. The source and E1 protocol record "
        "test independence as `partially_exposed`, and the formal protocol remains `draft`. This report does "
        "not claim an independent holdout.",
        "",
        "All feature construction uses train/val_tune/test S_A IDs; preprocessing is fitted on train, and model "
        "candidate selection uses val_tune only. No candidate or feature group was selected from test metrics. "
        "The test is reported once here as a retrospective result. A_core scoring is checked against the stored E1 run.",
        "",
        "## Test metrics",
        "",
        "| Variant | AP | Recall@5% | ΔAP vs reference | Selected candidate |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in table.itertuples(index=False):
        delta = "—" if pd.isna(row.delta_ap_vs_reference) else f"{row.delta_ap_vs_reference:+.4f}"
        lines.append(f"| {row.variant} | {row.average_precision:.4f} | {row.recall_at_5pct:.4f} | "
                     f"{delta} | {row.selected_candidate_id} |")
    lines += [
        "",
        "## Paired cluster-bootstrap differences",
        "",
        "Differences are right minus left; the bootstrap resamples connected customer/review components "
        "(1,000 draws, seed 42). Intervals quantify sampling variability only and do not repair prior test exposure.",
        "",
        "| Contrast | Metric | Δ | 95% CI |",
        "|---|---|---:|---:|",
    ]
    for row in ci.itertuples(index=False):
        lines.append(f"| {row.contrast} | {row.metric} | {row.delta:+.4f} | "
                     f"[{row.ci95_lower:+.4f}, {row.ci95_upper:+.4f}] |")
    lines += [
        "",
        "## SHAP alignment",
        "",
        "Grouped SHAP is taken from the paired development-only E3 run on val_tune, not computed from test labels. "
        "The small number of groups makes the rank correlation descriptive only.",
        "",
        "| Group | Test ΔAP when removed | Development mean absolute SHAP (log-odds) |",
        "|---|---:|---:|",
    ]
    for row in shap.itertuples(index=False):
        lines.append(f"| {row.group} | {row.delta_ap_vs_reference:+.4f} | {row.mean_abs_group_shap:.6f} |")
    lines += [
        "",
        f"Grouped SHAP vs test ΔAP rank correlation: {summary['shap_test_delta_ap_spearman_rho']:.3f} "
        "(descriptive; five groups). A mismatch between global contribution rank and ablation effect is not a model defect: "
        "SHAP attribution and retrained-model ablation measure different quantities.",
        "",
        "## Limits",
        "",
        "A_extended catalog and location fields are static snapshot assumptions without event-time history. "
        "This run does not change the registered test status, lock the formal protocol, establish causal effects, "
        "or qualify the bundle for release. See [manifest](manifest.json) for lineage and hashes.",
        "",
    ]
    return "\n".join(lines)


def run(g0: Path, g1: Path, e1: Path, e3_dev: Path, source: Path, output: Path,
        bootstrap_samples: int = 1000) -> None:
    if output.exists():
        raise FileExistsError(f"E3 retrospective output already exists: {output}")
    g0_protocol = load_json(g0 / "protocol_manifest.json")
    g1_protocol = load_json(g1 / "protocol_manifest.json")
    g1_run = load_json(g1 / "development_run.json")
    e1_protocol = load_json(e1 / "evaluation_protocol.json")
    e1_run = load_json(e1 / "results" / "retrospective_run.json")
    source_lineage = validate_source_lineage(g0_protocol.get("source_lineage"), "G0")
    for value, role in ((g1_protocol.get("source_lineage"), "G1 protocol"),
                        (g1_run.get("source_lineage"), "G1 run"),
                        (e1_protocol.get("source_lineage"), "E1 protocol"),
                        (e1_run.get("source_lineage"), "E1 run")):
        if validate_source_lineage(value, role) != source_lineage:
            raise ValueError(f"{role} source lineage differs from G0.")
    if e1_protocol.get("test_independence_status") != "partially_exposed":
        raise ValueError("This retrospective runner expects the recorded partially_exposed E1 test.")
    if e1_protocol.get("H_primary_days") != 60 or e1_protocol.get("g0_protocol_sha256") != sha_file(g0 / "protocol_manifest.json"):
        raise ValueError("G0/E1 protocol or horizon mismatch.")
    for name, expected in e1_protocol["source_sha256"].items():
        if sha_file(source / name) != expected:
            raise ValueError(f"Source hash mismatch: {name}")
    if sha_file(e1 / "results" / "test_membership.parquet") != e1_run["artifact_sha256"]["test_membership.parquet"]:
        raise ValueError("E1 test membership hash mismatch.")
    if sha_file(e1 / "results" / "test_predictions.parquet") != e1_run["artifact_sha256"]["test_predictions.parquet"]:
        raise ValueError("E1 test predictions hash mismatch.")
    dev_summary = load_json(e3_dev / "e3_summary.json")
    dev_manifest = load_json(e3_dev / "manifest.json")
    if dev_summary.get("source_lineage") != source_lineage or dev_summary.get("test_metrics_computed") is not False:
        raise ValueError("E3 development reference is not the expected sealed source artifact.")

    development, _, dev_protocol = prepare_development(g0, source)
    analysis_development = development.loc[development["split"].isin(SPLITS)].copy()
    membership = pd.read_parquet(e1 / "results" / "test_membership.parquet")
    test_membership = membership.loc[
        membership["scenario"].eq("primary") & membership["disposition"].eq("S_A"),
        ["order_id", "label_main"],
    ].copy()
    test_membership["order_id"] = test_membership["order_id"].astype(str)
    if test_membership["order_id"].duplicated().any() or test_membership["label_main"].isna().any():
        raise ValueError("E1 primary S_A test membership must be unique and labeled.")
    dev_ids = set(analysis_development["order_id"].astype(str))
    test_ids = set(test_membership["order_id"])
    if dev_ids & test_ids:
        raise ValueError("Development and retrospective test order IDs overlap.")
    feature_ids = dev_ids | test_ids
    all_orders = pd.read_csv(source / ORDERS, usecols=["order_id"], dtype={"order_id": "string"})
    require_unique(all_orders, ["order_id"], ORDERS)
    core, core_audit = audit_core_data(source, pd.Series(sorted(feature_ids), dtype="string"), all_orders["order_id"])
    original_core = analysis_development.set_index("order_id").loc[
        core.loc[core["order_id"].isin(dev_ids), "order_id"], list(CORE_FEATURES),
    ].reset_index(drop=True)
    rebuilt_core = core.loc[core["order_id"].isin(dev_ids), list(CORE_FEATURES)].reset_index(drop=True)
    if not original_core.equals(rebuilt_core):
        raise ValueError("Rebuilt development A_core differs from the sealed G0 matrix.")
    extended, feature_audit, _ = build_extended_features(source, feature_ids, core)

    dev_frame = analysis_development[["order_id", "split", "label_main"]].merge(
        extended, on="order_id", how="inner", validate="one_to_one",
    )
    test_frame = test_membership.merge(extended, on="order_id", how="inner", validate="one_to_one")
    # Link the canonical review ID for cluster bootstrap and verify the existing E1 label source.
    boundaries = list(map(pd.Timestamp, e1_protocol["boundaries_b0_to_b4"]))
    observed_end = pd.Timestamp(e1_protocol["scenarios"]["primary"])
    source_test, _ = development_data(source, observed_end, boundaries[3])
    source_test = source_test.loc[source_test["order_id"].astype(str).isin(test_ids),
                                  ["order_id", "review_id_selected", "label_main"]].copy()
    source_test["order_id"] = source_test["order_id"].astype(str)
    source_test = source_test.rename(columns={"label_main": "source_label_main"})
    test_frame = test_frame.merge(source_test, on="order_id", how="left", validate="one_to_one")
    if (len(dev_frame) != len(analysis_development) or len(test_frame) != len(test_membership)
            or test_frame["customer_unique_id"].isna().any()
            or not test_frame["label_main"].eq(test_frame["source_label_main"]).all()):
        raise ValueError("Feature/test-label source join failed identity or label parity.")
    test_frame = test_frame.drop(columns="source_label_main").sort_values("order_id", ignore_index=True)
    frames = {split: dev_frame.loc[dev_frame["split"].eq(split)].sort_values(
        "order_id", ignore_index=True) for split in SPLITS}
    test_ids_sorted = test_frame["order_id"].astype(str).to_numpy()
    all_frames = {**frames, "test": test_frame}

    preprocess = fit_preprocess(frames["train"], list(g1_protocol["predictors"]))
    core_transformer = FeatureTransformer(preprocess)
    eta_train = pd.to_numeric(frames["train"][ETA], errors="coerce")
    ext_encoder = fit_extended_encoder(frames["train"])
    all_matrices, names_by_variant = build_variant_matrices(all_frames, core_transformer,
                                                            float(eta_train.median()), ext_encoder)
    candidates = [row for row in load_json(g1 / "development_trials.json")["candidates"]
                  if row["model"] == "xgboost"]
    if len(candidates) != 4:
        raise ValueError("Expected the four hash-pinned G1 XGBoost candidates.")

    variant_inputs: dict[str, tuple[str, list[int]]] = {name: (name, []) for name in BASE_VARIANTS}
    ext_names = names_by_variant["a_extended"]
    for group, logical in EXTENDED_GROUPS.items():
        dropped = set(feature_group_indices(ext_names, logical))
        variant_inputs[f"a_extended_without_{group}"] = (
            "a_extended", [index for index in range(len(ext_names)) if index not in dropped],
        )
    fitted, trial_rows, scores = {}, [], {}
    for variant, (matrix_source, selected) in variant_inputs.items():
        names = names_by_variant[matrix_source]
        columns = selected or list(range(len(names)))
        used_names = [names[index] for index in columns]
        matrices_dev = {split: all_matrices[matrix_source][split][:, columns] for split in SPLITS}
        result, trials = fit_and_select(variant, matrices_dev, used_names, frames, candidates)
        fitted[variant] = result
        trial_rows.extend(trials)
        test_matrix = all_matrices[matrix_source]["test"][:, columns]
        dtest = xgb.DMatrix(test_matrix, feature_names=used_names, nthread=2)
        scores[variant] = result["booster"].predict(dtest)

    # E1 XGBoost is an identity anchor only; it is not used for feature selection or tuning.
    e1_predictions = pd.read_parquet(e1 / "results" / "test_predictions.parquet")
    e1_xgb = e1_predictions.loc[e1_predictions["scenario"].eq("primary") & e1_predictions["model"].eq("xgboost")]
    e1_xgb = e1_xgb.set_index("order_id").reindex(test_ids_sorted)
    core_scores = pd.Series(scores["a_core"], index=test_ids_sorted).reindex(e1_xgb.index).to_numpy()
    if e1_xgb["raw_score"].isna().any() or not np.allclose(
        core_scores, e1_xgb["raw_score"].to_numpy(), rtol=1e-8, atol=1e-8,
    ):
        raise ValueError("A_core E3 replay does not reproduce hash-pinned E1 test scores.")

    y_test = test_frame["label_main"].to_numpy(dtype=np.int64)
    group_metrics, prediction_parts = [], []
    refs = {"a_core_plus_eta": "a_core", "a_extended_plus_eta": "a_extended"}
    for variant, result in fitted.items():
        row = metrics(y_test, scores[variant], test_ids_sorted)
        if variant.startswith("a_extended_without_"):
            ref, group, kind = "a_extended", variant.removeprefix("a_extended_without_"), "A_extended_group_ablation"
        elif variant in refs:
            ref, group, kind = refs[variant], "estimated_delivery_time", "ETA_sensitivity"
        else:
            ref, group, kind = "", "all_features", "reference"
        delta = row["average_precision"] - metrics(y_test, scores[ref], test_ids_sorted)["average_precision"] if ref else None
        group_metrics.append({"variant": variant, "kind": kind, "group": group,
                              "reference_variant": ref, "selected_candidate_id": result["selected_candidate_id"],
                              "selected_parameters": json.dumps(result["selected_parameters"], sort_keys=True),
                              **row, "delta_ap_vs_reference": delta, "test_independence_status": "partially_exposed"})
        prediction_parts.append(pd.DataFrame({"variant": variant, "order_id": test_ids_sorted,
                                              "label_main": y_test, "raw_score": scores[variant]}))
    group_table = pd.DataFrame(group_metrics).sort_values(["kind", "group", "variant"], ignore_index=True)
    prediction_table = pd.concat(prediction_parts, ignore_index=True)

    comparisons = []
    for group in EXTENDED_GROUPS:
        comparisons.append(("a_extended", f"a_extended_without_{group}", f"drop_{group}"))
    comparisons.extend([("a_core", "a_core_plus_eta", "add_eta_to_a_core"),
                        ("a_extended", "a_extended_plus_eta", "add_eta_to_a_extended")])
    intervals = paired_cluster_intervals(test_frame, scores, comparisons, samples=bootstrap_samples)
    dev_shap = pd.read_csv(e3_dev / "e3_grouped_shap.csv")
    test_ablation = group_table.loc[group_table["kind"].eq("A_extended_group_ablation"),
                                    ["group", "delta_ap_vs_reference"]]
    shap_join = dev_shap.drop(columns=["delta_ap_vs_reference"]).merge(
        test_ablation, on="group", validate="one_to_one",
    )
    corr = spearmanr(shap_join["mean_abs_group_shap"], shap_join["delta_ap_vs_reference"])
    rho = float(corr.statistic) if np.isfinite(corr.statistic) else 0.0

    output.mkdir(parents=True)
    group_table.to_csv(output / "e3_retrospective_group_metrics.csv", index=False)
    intervals.to_csv(output / "e3_retrospective_cluster_ci.csv", index=False)
    dev_shap.to_csv(output / "e3_development_grouped_shap_reference.csv", index=False)
    prediction_table.to_parquet(output / "e3_test_predictions.parquet", index=False)
    pd.DataFrame(trial_rows).to_csv(output / "e3_candidate_trials.csv", index=False)
    summary = {
        "experiment": "E3_V6_RETROSPECTIVE",
        "status": "RETROSPECTIVE_OBSERVATION_PROXY",
        "analysis_lock_status": "locked_for_retrospective",
        "formal_protocol_lock_status": e1_protocol["formal_protocol_lock_status"],
        "test_independence_status": e1_protocol["test_independence_status"],
        "H_primary_days": 60,
        "source_lineage": source_lineage,
        "test_cohort": {"n_orders": int(len(test_frame)), "n_positive": int(y_test.sum()),
                        "n_negative": int(len(y_test) - y_test.sum()),
                        "prevalence": float(y_test.mean()), "scenario": "primary S_A"},
        "candidate_selection": "val_tune AP only; test metrics not used for model or group selection",
        "e1_a_core_score_reproduction": {"rows": int(len(test_ids_sorted)),
                                          "max_abs_raw_score_difference": float(np.max(np.abs(
                                              core_scores - e1_xgb["raw_score"].to_numpy())))},
        "bootstrap": {"unit": "connected customer_unique_id/review_id_selected component",
                      "samples_requested": int(bootstrap_samples), "seed": 42,
                      "n_clusters": int(intervals["n_clusters"].iloc[0])},
        "shap_test_delta_ap_spearman_rho": rho,
        "shap_alignment_scope": "five feature groups; SHAP from val_tune development artifact",
        "feature_audit": feature_audit,
        "core_audit": core_audit,
        "warning": "Test has been partially exposed; CIs do not restore independence.",
    }
    write_json(output / "e3_summary.json", json_clean(summary))
    (output / "report.md").write_text(report_text(summary, group_table, intervals, shap_join), encoding="utf-8")

    code_files = ("04_ml/run_v6_e3_retrospective.py", "04_ml/run_v6_e3_development.py",
                  "04_ml/run_v6_e14.py", "04_ml/run_v6_development.py", "04_ml/v6_development_protocol.py",
                  "04_ml/v6_core_data.py", "04_ml/audit_v6.py", "04_ml/v6_retrospective_metrics.py",
                  "04_ml/v6_exposure.py", "04_ml/preflight_v6.py", "features/transform.py")
    inputs = [g0 / "protocol_manifest.json", g0 / "development_membership.parquet",
              g0 / "development_a_core.parquet", g0 / "development_labels.parquet",
              g1 / "protocol_manifest.json", g1 / "development_trials.json",
              e1 / "evaluation_protocol.json", e1 / "results" / "retrospective_run.json",
              e1 / "results" / "test_membership.parquet", e1 / "results" / "test_predictions.parquet",
              e3_dev / "e3_summary.json", e3_dev / "e3_grouped_shap.csv"]
    input_hashes = {str(path.relative_to(ROOT)): sha_file(path) for path in inputs}
    input_hashes.update({f"dataset/{name}": digest for name, digest in e1_protocol["source_sha256"].items()})
    outputs = [output / "e3_retrospective_group_metrics.csv", output / "e3_retrospective_cluster_ci.csv",
               output / "e3_development_grouped_shap_reference.csv", output / "e3_test_predictions.parquet",
               output / "e3_candidate_trials.csv", output / "e3_summary.json", output / "report.md"]
    manifest = {
        "experiment": "E3_V6_RETROSPECTIVE",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": summary["status"], "source_lineage": source_lineage,
        "formal_protocol_lock_status": summary["formal_protocol_lock_status"],
        "analysis_lock_status": summary["analysis_lock_status"],
        "test_independence_status": summary["test_independence_status"],
        "input_sha256": input_hashes,
        "code_sha256": {name: sha_file(ROOT / name) for name in code_files},
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "pandas": pd.__version__, "scipy": scipy.__version__, "xgboost": xgb.__version__},
        "outputs_sha256": {path.name: sha_file(path) for path in outputs},
    }
    write_json(output / "manifest.json", json_clean(manifest))
    print(f"E3 retrospective analysis → {output}")
    print(f"S_A n={len(test_frame):,}, positive={int(y_test.sum()):,}, A_core E1 max diff="
          f"{summary['e1_a_core_score_reproduction']['max_abs_raw_score_difference']:.3g}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g0", type=Path, default=DEFAULT_G0)
    parser.add_argument("--g1", type=Path, default=DEFAULT_G1)
    parser.add_argument("--e1", type=Path, default=DEFAULT_E1)
    parser.add_argument("--e3-dev", type=Path, default=DEFAULT_E3_DEV)
    parser.add_argument("--source", type=Path, default=ROOT / "dataset")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--bootstrap-samples", type=int, default=1000)
    args = parser.parse_args()
    run(args.g0, args.g1, args.e1, args.e3_dev, args.source, args.output, args.bootstrap_samples)


if __name__ == "__main__":
    main()
