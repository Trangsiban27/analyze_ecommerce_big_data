"""Run grouped E3 feature ablation on V6 development cohorts only.

This runner deliberately loads only the sealed G0 train/val_tune/val_calibrate
membership and never reads E1 test labels, test scores, or test predictions.
The metrics are exploratory development evidence, not a final test result.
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
from sklearn.metrics import average_precision_score, roc_auc_score

from audit_v6 import ROOT
from preflight_v6 import DEVELOPMENT_SPLITS, write_json
from run_v6_development import fit_preprocess
from run_v6_e14 import (
    ETA,
    build_extended_features,
    build_variant_matrices,
    fit_extended_encoder,
    load_json,
)
from v6_core_data import CORE_FEATURES
from v6_development_protocol import prepare_development, validate_source_lineage
from v6_exposure import sha_file
from features.transform import FeatureTransformer


DEFAULT_G0 = ROOT / "artifacts/v6/research/g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v3"
DEFAULT_G1 = ROOT / "artifacts/v6/research/g1-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v4"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/e3-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v1"
DEFAULT_SOURCE = ROOT / "dataset"
BASE_VARIANTS = {"a_core": "a_core", "a_core_plus_eta": "a_core_plus_eta",
                 "a_extended": "a_extended", "a_extended_plus_eta": "a_extended_plus_eta"}
EXTENDED_GROUPS: dict[str, tuple[str, ...]] = {
    "calendar": ("purchase_month", "purchase_weekday"),
    "geography": ("customer_state", "customer_zip_prefix", "seller_state", "seller_zip_prefix",
                  "max_distance_km", "same_state_flag"),
    "basket_composition": ("item_count", "seller_count"),
    "transaction_value": ("total_price", "total_freight"),
    "product_catalog": ("most_expensive_item_category", "product_weight_g", "product_volume_cm3",
                        "product_photos_qty"),
}
SPLITS = ("train", "val_tune")


def feature_group_indices(names: list[str], logical_features: tuple[str, ...]) -> list[int]:
    indices = [index for index, name in enumerate(names)
               if any(name == feature or name.startswith(f"{feature}__") for feature in logical_features)]
    if not indices:
        raise ValueError(f"No encoded columns found for feature group: {logical_features}")
    return indices


def metrics(y: np.ndarray, scores: np.ndarray, order_ids: np.ndarray) -> dict[str, float | int]:
    if len(y) != len(scores) or len(y) != len(order_ids) or not np.isfinite(scores).all():
        raise ValueError("Invalid development metric input.")
    k = max(1, int(np.ceil(0.05 * len(y))))
    top = np.lexsort((order_ids.astype(str), -scores))[:k]
    return {
        "n_orders": int(len(y)),
        "n_positive": int(y.sum()),
        "prevalence": float(y.mean()),
        "average_precision": float(average_precision_score(y, scores)),
        "roc_auc": float(roc_auc_score(y, scores)),
        "k_at_5pct": int(k),
        "recall_at_5pct": float(y[top].sum() / y.sum()),
        "precision_at_5pct": float(y[top].mean()),
    }


def fit_and_select(
    variant: str,
    matrices: dict[str, np.ndarray],
    feature_names: list[str],
    frames: dict[str, pd.DataFrame],
    candidates: list[dict],
) -> tuple[dict, list[dict]]:
    y_train = frames["train"]["label_main"].to_numpy(dtype=np.int64)
    y_tune = frames["val_tune"]["label_main"].to_numpy(dtype=np.int64)
    if set(np.unique(y_train)) != {0, 1} or set(np.unique(y_tune)) != {0, 1}:
        raise ValueError(f"{variant}: expected two classes in train and val_tune.")
    dtrain = xgb.DMatrix(matrices["train"], label=y_train, feature_names=feature_names, nthread=2)
    dtune = xgb.DMatrix(matrices["val_tune"], label=y_tune, feature_names=feature_names, nthread=2)
    rows, fitted = [], []
    for candidate_index, candidate in enumerate(candidates):
        params = dict(candidate["parameters"])
        rounds = int(params.pop("tree_rounds"))
        params.pop("weight_mode", None)
        booster = xgb.train(params, dtrain, num_boost_round=rounds, verbose_eval=False)
        scores = booster.predict(dtune)
        ap = float(average_precision_score(y_tune, scores))
        row = {
            "variant": variant,
            "candidate_id": int(candidate_index),
            "tree_rounds": rounds,
            "parameters": json.dumps(candidate["parameters"], sort_keys=True, separators=(",", ":")),
            "val_tune_ap": ap,
            "feature_count": int(len(feature_names)),
        }
        rows.append(row)
        fitted.append((ap, candidate_index, booster, scores, params, rounds))
    best = max(fitted, key=lambda item: item[0])
    _, candidate_index, booster, scores, params, rounds = best
    scored = metrics(y_tune, scores, frames["val_tune"]["order_id"].astype(str).to_numpy())
    return {
        "variant": variant,
        "selected_candidate_id": int(candidate_index),
        "selected_parameters": {**params, "tree_rounds": int(rounds)},
        "feature_count": int(len(feature_names)),
        "val_tune": scored,
        "booster": booster,
        "feature_names": feature_names,
        "val_tune_raw_scores": scores,
    }, rows


def json_clean(value):
    if isinstance(value, dict):
        return {str(key): json_clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_clean(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    return value


def build_report(summary: dict, result_table: pd.DataFrame, shap_table: pd.DataFrame) -> str:
    baseline = result_table.loc[result_table["variant"].eq("a_extended")].iloc[0]
    lines = [
        "# E3 V6 · Development-only feature ablation",
        "",
        "**Evidence class:** `DEVELOPMENT_ONLY`; H=60; source lineage pinned to the approved repaired Olist snapshot. "
        "Feature generation, candidate selection, and scoring use train/val_tune only. No test labels, test "
        "predictions, or test metrics were read or produced.",
        "",
        "## Design",
        "",
        "The XGBoost candidate set and fixed tree-round budget come from the current G1 development run. "
        "Each encoder is fitted using train only. Candidate selection and the displayed ablation metric both use "
        "val_tune AP, so these values are exploratory and selection-optimistic; they are not an independent "
        "validation estimate. The calibration split is retained in the sealed development cohort but is not scored "
        "or used for model selection in this E3 run.",
        "",
        "A_extended uses static product, seller, and geolocation snapshots without event-time history. "
        "It is a sensitivity tier and does not establish availability at checkout. Payment fields, actual delivery, "
        "review fields, and identifiers are excluded. A separate A_core/A_extended ETA sensitivity is reported "
        "as a development comparison.",
        "",
        "## Val_tune results",
        "",
        "| Variant | Feature count | AP | Recall@5% | ΔAP vs reference | Selected candidate |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in result_table.itertuples(index=False):
        delta = "—" if pd.isna(row.delta_ap_vs_reference) else f"{row.delta_ap_vs_reference:+.4f}"
        lines.append(f"| {row.variant} | {row.feature_count} | {row.average_precision:.4f} | "
                     f"{row.recall_at_5pct:.4f} | {delta} | {row.selected_candidate_id} |")
    lines += [
        "",
        f"Reference A_extended: AP={baseline.average_precision:.4f}, "
        f"Recall@5%={baseline.recall_at_5pct:.4f} on {int(baseline.n_orders):,} val_tune orders "
        f"({int(baseline.n_positive):,} positive). Deltas are descriptive only.",
        "",
        "## SHAP and grouped ablation",
        "",
        "Native XGBoost contributions are computed on the selected A_extended model and val_tune. One-hot columns "
        "are summed back to their logical field before the absolute group contribution is summarized; this preserves "
        "the additivity of categorical grouping. The log-odds additivity residual is included in the summary JSON. "
        "The SHAP/AP-drop rank correlation uses only five broad groups and is descriptive, with no inferential claim.",
        "",
        "| Group | ΔAP when removed | Group mean absolute SHAP (log-odds) |",
        "|---|---:|---:|",
    ]
    grouped = result_table.loc[result_table["kind"].eq("A_extended_group_ablation")].merge(
        shap_table.drop(columns=["delta_ap_vs_reference"]),
        on="group", how="left", validate="one_to_one",
    )
    for row in grouped.itertuples(index=False):
        lines.append(f"| {row.group} | {row.delta_ap_vs_reference:+.4f} | {row.mean_abs_group_shap:.6f} |")
    lines += [
        "",
        "## Interpretation limits",
        "",
        "This run closes a development-only implementation gap for E3. It does not close E3's retrospective "
        "test analysis, E11 seed/bootstrap stability, the formal protocol lock, test independence, or model release. "
        "Do not interpret the feature ranking causally or claim it predicts intervention impact.",
        "",
        "Artifacts: [group metrics](e3_group_metrics.csv), [candidate trials](e3_candidate_trials.csv), "
        "[grouped SHAP](e3_grouped_shap.csv), [summary](e3_summary.json), [manifest](manifest.json).",
        "",
    ]
    return "\n".join(lines)


def run(g0: Path, g1: Path, source: Path, output: Path) -> None:
    if output.exists():
        raise FileExistsError(f"E3 output already exists: {output}")
    g0_protocol = load_json(g0 / "protocol_manifest.json")
    g1_protocol = load_json(g1 / "protocol_manifest.json")
    g1_run = load_json(g1 / "development_run.json")
    g1_trials = load_json(g1 / "development_trials.json")
    g1_bundle = load_json(g1 / "xgb_bundle" / "metadata.json")
    source_lineage = validate_source_lineage(g0_protocol.get("source_lineage"), "G0")
    for value, role in ((g1_protocol.get("source_lineage"), "G1 protocol"),
                        (g1_run.get("source_lineage"), "G1 run"),
                        (g1_bundle.get("source_lineage"), "G1 bundle")):
        if validate_source_lineage(value, role) != source_lineage:
            raise ValueError(f"{role} source lineage differs from G0.")
    if g1_protocol.get("scope") != "DEVELOPMENT_ONLY" or g1_protocol.get("test_metrics_computed") is not False:
        raise ValueError("E3 requires a G1 development-only protocol with no test metrics.")
    if sha_file(g0 / "protocol_manifest.json") != g1_protocol.get("ref_g0_protocol_sha256"):
        raise ValueError("G0/G1 protocol lineage mismatch.")
    for name, expected in g1_run["artifact_sha256"].items():
        if sha_file(g1 / name) != expected:
            raise ValueError(f"G1 artifact hash mismatch: {name}")
    for name, expected in g1_run["bundle"]["files_sha256"].items():
        if sha_file(g1 / "xgb_bundle" / name) != expected:
            raise ValueError(f"G1 bundle hash mismatch: {name}")
    source_hashes = g1_protocol["source_sha256"]
    for name, expected in source_hashes.items():
        if sha_file(source / name) != expected:
            raise ValueError(f"Source hash mismatch: {name}")

    development, _, dev_protocol = prepare_development(g0, source)
    if dev_protocol["H_primary_days"] != 60:
        raise ValueError("Expected G1 H=60 development protocol.")
    if validate_source_lineage(dev_protocol.get("source_lineage"), "G0 development") != source_lineage:
        raise ValueError("Prepared G0 development lineage mismatch.")

    # Only the development order IDs are passed to the extended-feature builder.
    analysis_development = development.loc[development["split"].isin(SPLITS)].copy()
    development_ids = set(analysis_development["order_id"].astype(str))
    core = analysis_development[["order_id", *CORE_FEATURES]].copy()
    extended, feature_audit, geo_sensitivity = build_extended_features(source, development_ids, core)
    development_labels = analysis_development[["order_id", "split", "label_main"]]
    dev_frame = development_labels.merge(extended, on="order_id", how="inner", validate="one_to_one")
    if len(dev_frame) != len(analysis_development) or dev_frame["order_id"].duplicated().any():
        raise ValueError("Extended feature assembly changed development cohort cardinality.")
    frames = {split: dev_frame.loc[dev_frame["split"].eq(split)].sort_values(
        "order_id", ignore_index=True) for split in SPLITS}
    if any(frame.empty or frame["label_main"].isna().any() for frame in frames.values()):
        raise ValueError("A required development split is empty or has missing labels.")

    predictors = list(g1_protocol["predictors"])
    preprocess = fit_preprocess(frames["train"], predictors)
    core_transformer = FeatureTransformer(preprocess)
    eta_values = pd.to_numeric(frames["train"][ETA], errors="coerce")
    if eta_values.notna().sum() == 0:
        raise ValueError("ETA sensitivity has no finite training values.")
    eta_median = float(eta_values.median())
    extended_encoder = fit_extended_encoder(frames["train"])
    all_matrices, names_by_variant = build_variant_matrices(frames, core_transformer, eta_median, extended_encoder)
    candidates = [row for row in g1_trials["candidates"] if row["model"] == "xgboost"]
    if len(candidates) != 4:
        raise ValueError(f"Expected four G1 XGBoost candidates, got {len(candidates)}.")

    variant_inputs: dict[str, tuple[str, list[str]]] = {}
    for variant in BASE_VARIANTS:
        variant_inputs[variant] = (variant, [])
    extended_names = names_by_variant["a_extended"]
    for group, logical_features in EXTENDED_GROUPS.items():
        dropped = feature_group_indices(extended_names, logical_features)
        remaining = [index for index in range(len(extended_names)) if index not in set(dropped)]
        variant_inputs[f"a_extended_without_{group}"] = ("a_extended", remaining)

    fitted: dict[str, dict] = {}
    trial_rows: list[dict] = []
    for variant, (matrix_source, selected_columns) in variant_inputs.items():
        names = names_by_variant[matrix_source]
        columns = selected_columns or list(range(len(names)))
        used_names = [names[index] for index in columns]
        matrices = {split: all_matrices[matrix_source][split][:, columns] for split in SPLITS}
        result, trials = fit_and_select(variant, matrices, used_names, frames, candidates)
        result["matrix_source"] = matrix_source
        fitted[variant] = result
        trial_rows.extend(trials)

    # The A_core refit must reproduce the existing G1 val_tune scores before the E3 deltas are interpreted.
    stored = pd.read_parquet(g1 / "development_predictions.parquet", columns=[
        "model", "split", "order_id", "raw_score",
    ])
    stored = stored.loc[stored["model"].eq("xgboost") & stored["split"].eq("val_tune")].set_index("order_id")
    reproduced = pd.Series(fitted["a_core"]["val_tune_raw_scores"],
                           index=frames["val_tune"]["order_id"].astype(str))
    reference = stored["raw_score"].reindex(reproduced.index)
    if reference.isna().any() or not np.allclose(reproduced.to_numpy(), reference.to_numpy(), rtol=1e-8, atol=1e-8):
        raise ValueError("A_core development refit differs from the hash-pinned G1 val_tune scores.")

    rows = []
    references = {"a_core_plus_eta": "a_core", "a_extended_plus_eta": "a_extended"}
    for name, result in fitted.items():
        if name.startswith("a_extended_without_"):
            reference_name = "a_extended"
            group = name.removeprefix("a_extended_without_")
            kind = "A_extended_group_ablation"
        elif name in references:
            reference_name = references[name]
            group = "estimated_delivery_time"
            kind = "ETA_sensitivity"
        else:
            reference_name = ""
            group = "all_features"
            kind = "reference"
        base_ap = fitted[reference_name]["val_tune"]["average_precision"] if reference_name else None
        rows.append({
            "variant": name,
            "kind": kind,
            "group": group,
            "reference_variant": reference_name,
            "feature_count": result["feature_count"],
            "selected_candidate_id": result["selected_candidate_id"],
            "selected_parameters": json.dumps(result["selected_parameters"], sort_keys=True, separators=(",", ":")),
            **result["val_tune"],
            "delta_ap_vs_reference": (result["val_tune"]["average_precision"] - base_ap) if base_ap is not None else np.nan,
            "test_metrics_computed": False,
        })
    result_table = pd.DataFrame(rows).sort_values(["kind", "group", "variant"], ignore_index=True)

    full = fitted["a_extended"]
    tune_matrix = xgb.DMatrix(all_matrices["a_extended"]["val_tune"],
                              label=frames["val_tune"]["label_main"].to_numpy(dtype=int),
                              feature_names=names_by_variant["a_extended"], nthread=2)
    contributions = full["booster"].predict(tune_matrix, pred_contribs=True)
    raw_margin = full["booster"].predict(tune_matrix, output_margin=True)
    additivity_residual = np.abs(contributions.sum(axis=1) - raw_margin)
    if not np.isfinite(contributions).all() or not np.isfinite(additivity_residual).all():
        raise ValueError("Non-finite E3 SHAP contribution or additivity residual.")
    shap_rows = []
    for group, logical_features in EXTENDED_GROUPS.items():
        indices = feature_group_indices(names_by_variant["a_extended"], logical_features)
        per_row_group_contribution = contributions[:, indices].sum(axis=1)
        shap_rows.append({
            "group": group,
            "logical_features": json.dumps(logical_features),
            "encoded_columns": len(indices),
            "mean_abs_group_shap": float(np.mean(np.abs(per_row_group_contribution))),
            "shap_space": "raw_margin_log_odds",
        })
    shap_table = pd.DataFrame(shap_rows)
    ablation = result_table.loc[result_table["kind"].eq("A_extended_group_ablation")].set_index("group")
    shap_index = shap_table.set_index("group")
    rank_rows = [(float(ablation.loc[group, "delta_ap_vs_reference"]),
                  float(shap_index.loc[group, "mean_abs_group_shap"])) for group in EXTENDED_GROUPS]
    rho_result = spearmanr([pair[0] for pair in rank_rows], [pair[1] for pair in rank_rows])
    rho = float(rho_result.statistic) if np.isfinite(rho_result.statistic) else None
    shap_table = shap_table.merge(
        result_table.loc[result_table["kind"].eq("A_extended_group_ablation"),
                         ["group", "delta_ap_vs_reference"]], on="group", validate="one_to_one",
    ).sort_values("mean_abs_group_shap", ascending=False, ignore_index=True)

    output.mkdir(parents=True)
    result_table.to_csv(output / "e3_group_metrics.csv", index=False)
    pd.DataFrame(trial_rows).to_csv(output / "e3_candidate_trials.csv", index=False)
    shap_table.to_csv(output / "e3_grouped_shap.csv", index=False)
    summary = {
        "experiment": "E3",
        "status": "DEVELOPMENT_ONLY",
        "H_primary_days": 60,
        "source_lineage": source_lineage,
        "protocol_lock_status": g1_protocol["protocol_lock_status"],
        "test_independence_status": g1_protocol["test_independence_status"],
        "test_labels_read": False,
        "test_ids_used_for_features_or_scoring": False,
        "test_metrics_computed": False,
        "scope": "train and val_tune only; feature generation, candidate selection, and reported metric exclude val_calibrate and test",
        "selection_metric": "average_precision",
        "feature_groups": {key: list(value) for key, value in EXTENDED_GROUPS.items()},
        "n_by_split": {split: {"n_orders": int(len(frame)), "n_positive": int(frame["label_main"].sum())}
                       for split, frame in frames.items()},
        "a_core_g1_score_reproduction": {
            "rows": int(len(reference)), "max_abs_raw_score_difference": float(
                np.max(np.abs(reproduced.to_numpy() - reference.to_numpy()))),
        },
        "shap": {
            "model_variant": "a_extended",
            "model_candidate_id": int(full["selected_candidate_id"]),
            "value_space": "raw_margin_log_odds",
            "additivity_max_abs_residual": float(additivity_residual.max()),
            "n_val_tune_rows": int(len(contributions)),
            "grouped_shap_vs_delta_ap_spearman_rho": rho,
            "correlation_scope": "five groups; descriptive only",
        },
        "feature_audit": feature_audit,
        "geo_sensitivity_summary": {
            key: value for key, value in feature_audit["geo_aggregation"].items()
            if key != "source_rows"
        },
        "interpretation": "Development-only and selection-optimistic; no test or independent performance claim.",
    }
    write_json(output / "e3_summary.json", json_clean(summary))
    report = build_report(summary, result_table, shap_table)
    (output / "report.md").write_text(report, encoding="utf-8")

    input_paths = [g0 / "protocol_manifest.json", g0 / "development_membership.parquet",
                   g0 / "development_a_core.parquet", g0 / "development_labels.parquet",
                   g1 / "protocol_manifest.json", g1 / "development_run.json",
                   g1 / "development_trials.json", g1 / "development_predictions.parquet",
                   g1 / "xgb_bundle" / "metadata.json", g1 / "xgb_bundle" / "model.json",
                   g1 / "xgb_bundle" / "preprocess.json", g1 / "xgb_bundle" / "threshold.json"]
    input_hashes = {str(path.relative_to(ROOT)): sha_file(path) for path in input_paths}
    input_hashes.update({f"dataset/{name}": digest for name, digest in source_hashes.items()})
    outputs = [output / "e3_group_metrics.csv", output / "e3_candidate_trials.csv",
               output / "e3_grouped_shap.csv", output / "e3_summary.json", output / "report.md"]
    manifest = {
        "experiment": "E3_V6_DEVELOPMENT_ONLY",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "DEVELOPMENT_ONLY",
        "source_lineage": source_lineage,
        "protocol_manifest_sha256": sha_file(g1 / "protocol_manifest.json"),
        "source_hashes": source_hashes,
        "input_sha256": input_hashes,
        "code_sha256": {relative: sha_file(ROOT / relative) for relative in (
            "04_ml/run_v6_e3_development.py", "04_ml/run_v6_e14.py", "04_ml/run_v6_development.py",
            "04_ml/v6_development_protocol.py", "04_ml/v6_core_data.py", "04_ml/audit_v6.py",
            "04_ml/preflight_v6.py", "04_ml/v6_exposure.py", "features/transform.py",
        )},
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "pandas": pd.__version__, "scipy": scipy.__version__, "xgboost": xgb.__version__},
        "cohort_scope": {"H_primary_days": 60, "splits": list(SPLITS),
                         "val_calibrate_used_for_features_or_metrics": False,
                         "test_metrics_computed": False},
        "outputs_sha256": {path.name: sha_file(path) for path in outputs},
    }
    write_json(output / "manifest.json", json_clean(manifest))
    print(f"E3 development-only analysis → {output}")
    print(f"A_extended val_tune AP: {fitted['a_extended']['val_tune']['average_precision']:.6f}")
    print(f"SHAP additivity max residual: {additivity_residual.max():.8g}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g0", type=Path, default=DEFAULT_G0)
    parser.add_argument("--g1", type=Path, default=DEFAULT_G1)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    run(args.g0, args.g1, args.source, args.output)


if __name__ == "__main__":
    main()
