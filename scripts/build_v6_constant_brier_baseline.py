#!/usr/bin/env python3
"""Audit the train-fitted constant-probability baseline against E1 test scores.

The baseline is already part of the pinned G1/E1 artifacts. This builder does
not fit a new model or tune from test labels; it verifies the training prior,
recomputes retrospective test Brier scores, and writes aggregate-only evidence.
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "artifacts/v6/research"
G0 = RESEARCH / "g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v3"
G1 = RESEARCH / "g1-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v4"
E1 = RESEARCH / "e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5"
OUTPUT = RESEARCH / "bl06-constant-brier-baseline-20261219-v1"
TOLERANCE = 1e-12


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_hashes(directory: Path, hashes: dict[str, str], *, required: tuple[str, ...]) -> None:
    for relative in required:
        expected = hashes.get(relative)
        target = directory / relative
        if not expected or not target.is_file() or sha256(target) != expected:
            raise RuntimeError(f"Hash verification failed for {directory.name}/{relative}.")


def brier(y: np.ndarray, p: np.ndarray) -> float:
    if len(y) == 0 or len(y) != len(p) or not np.isfinite(p).all():
        raise RuntimeError("Brier inputs are empty, misaligned, or non-finite.")
    return float(np.mean(np.square(p - y)))


def build() -> dict[str, Any]:
    if OUTPUT.exists():
        raise FileExistsError(f"Refusing to overwrite BL-06 evidence: {OUTPUT}")

    g0_protocol = read_json(G0 / "protocol_manifest.json")
    g1_run = read_json(G1 / "development_run.json")
    g1_protocol = read_json(G1 / "protocol_manifest.json")
    trials = read_json(G1 / "development_trials.json")
    e1_protocol = read_json(E1 / "evaluation_protocol.json")
    e1_run = read_json(E1 / "results/retrospective_run.json")

    verify_hashes(
        G1,
        g1_run["artifact_sha256"],
        required=("development_metrics.csv", "development_predictions.parquet", "development_trials.json", "protocol_manifest.json"),
    )
    verify_hashes(
        E1 / "results",
        e1_run["artifact_sha256"],
        required=("test_predictions.parquet", "test_metrics.csv"),
    )

    lineage_keys = (
        "source_run_id", "source_data_version", "source_manifest_sha256",
        "source_scope", "source_stage_status", "source_approval_status",
    )
    source_lineage = {key: str(g0_protocol["source_lineage"][key]) for key in lineage_keys}
    for name, candidate in (
        ("G1 development run", g1_run.get("source_lineage", {})),
        ("G1 protocol", g1_protocol.get("source_lineage", {})),
        ("E1 evaluation protocol", e1_protocol.get("source_lineage", {})),
        ("E1 retrospective run", e1_run.get("source_lineage", {})),
    ):
        if {key: str(candidate.get(key, "")) for key in lineage_keys} != source_lineage:
            raise RuntimeError(f"Source lineage mismatch in {name}.")

    if g1_run.get("scope") != "DEVELOPMENT_ONLY" or g1_run.get("test_metrics_computed") is not False:
        raise RuntimeError("G1 is not an eligible development-only baseline source.")
    if e1_protocol.get("H_primary_days") != 60:
        raise RuntimeError("E1 is not the H=60 protocol selected for BL-06.")
    if e1_protocol.get("formal_protocol_lock_status") != "draft" or e1_protocol.get("test_independence_status") != "partially_exposed":
        raise RuntimeError("Research limitations differ from the pinned E1 record.")

    membership = pd.read_parquet(G0 / "development_membership.parquet")
    training = membership.loc[
        (membership["horizon_days"] == 60)
        & (membership["split"] == "train")
        & (membership["disposition"] == "S_A")
        & membership["label_main"].notna(),
        ["label_main"],
    ]
    if training.empty or not training["label_main"].isin([0, 1]).all():
        raise RuntimeError("The H=60 labeled S_A training split is empty or invalid.")
    n_train = int(len(training))
    positives_train = int(training["label_main"].sum())
    p_train = positives_train / n_train
    selected = trials.get("selected", {}).get("constant", {}).get("parameters", {})
    selected_prior = float(selected.get("train_prior", float("nan")))
    expected_train_n = int(g1_run["n_orders_by_split"]["train"])
    if n_train != expected_train_n:
        raise RuntimeError(f"G0 train count {n_train} differs from G1 train count {expected_train_n}.")
    if not np.isclose(p_train, selected_prior, rtol=0.0, atol=TOLERANCE):
        raise RuntimeError("Stored constant-model prior does not equal H=60 train prevalence.")

    dev_predictions = pd.read_parquet(G1 / "development_predictions.parquet")
    constant_dev = dev_predictions.loc[dev_predictions["model"] == "constant"]
    if constant_dev.empty or not np.allclose(constant_dev["raw_score"].dropna().unique(), [p_train], rtol=0.0, atol=TOLERANCE):
        raise RuntimeError("Archived G1 constant raw scores are inconsistent with train prevalence.")

    test_predictions = pd.read_parquet(E1 / "results/test_predictions.parquet")
    test_predictions = test_predictions.loc[
        (test_predictions["scenario"] == "primary")
        & test_predictions["model"].isin(["constant", "logistic", "random_forest", "spark_gbt", "xgboost"])
    ].copy()
    if test_predictions.empty or test_predictions["order_id"].duplicated().any():
        # A single model's rows are unique, while the pooled table has one row per model/order.
        constant_test = test_predictions.loc[test_predictions["model"] == "constant"]
        if constant_test.empty or constant_test["order_id"].duplicated().any():
            raise RuntimeError("E1 primary constant predictions are missing or duplicated.")
    constant_test = test_predictions.loc[test_predictions["model"] == "constant"].copy()
    if constant_test.empty or not np.allclose(constant_test["raw_score"].unique(), [p_train], rtol=0.0, atol=TOLERANCE):
        raise RuntimeError("E1 constant test predictions do not use the G1 train-fitted prior.")
    if not np.allclose(constant_test["calibrated_score"].unique(), [p_train], rtol=0.0, atol=TOLERANCE):
        raise RuntimeError("E1 constant baseline was not kept as an identity-calibrated constant.")

    constant_test = constant_test.sort_values("order_id")
    y_test = constant_test["y_main"].to_numpy(dtype=float)
    p_test = constant_test["raw_score"].to_numpy(dtype=float)
    computed_constant_brier = brier(y_test, p_test)
    test_prevalence = float(y_test.mean())
    metrics = pd.read_csv(E1 / "results/test_metrics.csv")
    metrics = metrics.loc[metrics["scenario"] == "primary"].set_index("model")
    constant_metric = metrics.loc["constant"]
    if int(constant_metric["n_labeled"]) != len(y_test) or int(constant_metric["n_positive"]) != int(y_test.sum()):
        raise RuntimeError("E1 constant metrics have a different test denominator or positive count.")
    if not np.isclose(computed_constant_brier, float(constant_metric["brier_raw"]), rtol=0.0, atol=TOLERANCE):
        raise RuntimeError("Recomputed constant test Brier differs from E1 metrics.")
    if not np.isclose(computed_constant_brier, float(constant_metric["brier_calibrated"]), rtol=0.0, atol=TOLERANCE):
        raise RuntimeError("Constant baseline calibrated Brier differs from its raw score.")

    comparison_rows: list[dict[str, Any]] = []
    for model, row in metrics.iterrows():
        model_rows = test_predictions.loc[test_predictions["model"] == model].sort_values("order_id")
        if len(model_rows) != len(constant_test) or not np.array_equal(model_rows["y_main"].to_numpy(), y_test):
            raise RuntimeError(f"Model {model} does not use the same ordered test labels as the baseline.")
        raw_brier = brier(y_test, model_rows["raw_score"].to_numpy(dtype=float))
        calibrated_brier = brier(y_test, model_rows["calibrated_score"].to_numpy(dtype=float))
        if not np.isclose(raw_brier, float(row["brier_raw"]), rtol=0.0, atol=TOLERANCE):
            raise RuntimeError(f"Recomputed raw Brier differs from E1 for {model}.")
        if not np.isclose(calibrated_brier, float(row["brier_calibrated"]), rtol=0.0, atol=TOLERANCE):
            raise RuntimeError(f"Recomputed calibrated Brier differs from E1 for {model}.")
        comparison_rows.append({
            "model": model,
            "n_test": int(row["n_labeled"]),
            "n_positive": int(row["n_positive"]),
            "train_prior": p_train,
            "brier_raw": raw_brier,
            "brier_calibrated": calibrated_brier,
            "delta_calibrated_brier_vs_constant": calibrated_brier - computed_constant_brier,
            "source_scope": "RETROSPECTIVE_OBSERVATION_PROXY",
        })

    checks = {
        "source_lineage_matches_g0_g1_e1": True,
        "g1_is_development_only_and_did_not_compute_test_metrics": True,
        "baseline_probability_equals_h60_train_prevalence": True,
        "e1_constant_test_score_equals_frozen_train_prior": True,
        "constant_brier_recomputed_from_per_order_test_predictions": True,
        "all_model_brier_values_recomputed_and_match_e1": True,
        "test_labels_used_only_for_retrospective_scoring_not_baseline_fit": True,
    }
    inputs = {
        "g0/development_membership.parquet": sha256(G0 / "development_membership.parquet"),
        "g0/protocol_manifest.json": sha256(G0 / "protocol_manifest.json"),
        "g1/development_predictions.parquet": sha256(G1 / "development_predictions.parquet"),
        "g1/development_run.json": sha256(G1 / "development_run.json"),
        "g1/development_trials.json": sha256(G1 / "development_trials.json"),
        "g1/protocol_manifest.json": sha256(G1 / "protocol_manifest.json"),
        "e1/evaluation_protocol.json": sha256(E1 / "evaluation_protocol.json"),
        "e1/results/retrospective_run.json": sha256(E1 / "results/retrospective_run.json"),
        "e1/results/test_predictions.parquet": sha256(E1 / "results/test_predictions.parquet"),
        "e1/results/test_metrics.csv": sha256(E1 / "results/test_metrics.csv"),
    }
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "artifact_id": "v6-bl06-constant-brier-baseline-20261219-v1",
        "status": "PASS_TRAIN_FIT_CONSTANT_BRIER_BASELINE_RETROSPECTIVE",
        "generated_at_utc": now,
        "scope": "RETROSPECTIVE_OBSERVATION_PROXY",
        "protocol_status": e1_protocol["formal_protocol_lock_status"],
        "test_independence_status": e1_protocol["test_independence_status"],
        "source_lineage": source_lineage,
        "baseline": {
            "fit_split": "train",
            "fit_horizon_days": 60,
            "fit_population": "S_A labeled orders",
            "n_train": n_train,
            "n_positive_train": positives_train,
            "train_prevalence": p_train,
            "stored_g1_train_prior": selected_prior,
        },
        "test_scoring": {
            "n_test_labeled": len(y_test),
            "n_test_positive": int(y_test.sum()),
            "test_prevalence_for_description_only": test_prevalence,
            "constant_brier": computed_constant_brier,
            "reported_e1_constant_brier": float(constant_metric["brier_raw"]),
        },
        "checks": checks,
        "all_checks_passed": all(checks.values()),
        "inputs_sha256": inputs,
        "limitations": [
            "Test labels are used only to calculate retrospective Brier scores, not to fit the constant probability.",
            "E1 test status is partially_exposed and its formal protocol remains draft; these are not independent validation results.",
            "The comparison is descriptive and must not be used to retune or select a model on the exposed test cohort.",
        ],
        "comparison_rows": comparison_rows,
    }


def main() -> int:
    result = build()
    OUTPUT.mkdir(parents=True, exist_ok=False)
    comparison_path = OUTPUT / "brier_comparison.csv"
    with comparison_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(result["comparison_rows"][0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(result["comparison_rows"])
    acceptance_path = OUTPUT / "acceptance.json"
    acceptance_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    baseline = result["baseline"]
    scoring = result["test_scoring"]
    comparison = result["comparison_rows"]
    report = f"""# BL-06 · Train-fitted constant-probability Brier baseline

**Status:** `{result['status']}`. This verifies the already-recorded G1/E1 baseline; it does not refit or retune any model.

## Fit and scoring

The constant probability was fitted from the H=60 `S_A` **train** split only: {baseline['n_positive_train']:,} positive labels among {baseline['n_train']:,} labeled orders, giving `p_train = {baseline['train_prevalence']:.12f}`. This equals the selected G1 `train_prior` and the constant raw score saved in the E1 test predictions. Validation and test prevalence were not used to fit the baseline.

The frozen constant probability was scored on {scoring['n_test_labeled']:,} retrospectively labeled test orders ({scoring['n_test_positive']:,} positives; test prevalence {scoring['test_prevalence_for_description_only']:.6%}, shown descriptively only). Its recomputed Brier score is **{scoring['constant_brier']:.8f}**, matching the E1 metric. The table includes raw and calibrated model scores; lower Brier is better.

| Model | Brier, raw | Brier, calibrated | Calibrated delta vs constant |
|---|---:|---:|---:|
""" + "\n".join(
        f"| {row['model']} | {row['brier_raw']:.8f} | {row['brier_calibrated']:.8f} | {row['delta_calibrated_brier_vs_constant']:+.8f} |"
        for row in comparison
    ) + f"""

## Interpretation and limits

The existing constant baseline's test Brier is lower than the calibrated Brier of each model in this E1 run. This is a descriptive calibration comparison on one retrospective cohort, not a basis for changing the selected model: protocol is `{result['protocol_status']}`, test independence is `{result['test_independence_status']}`, and the test cohort is already exposed/partially exposed. The model ranking/AP comparison is a separate question from probability calibration.

The builder verifies hashes, source lineage, the exact H=60 train denominator and prevalence, equality to the G1 stored prior, per-order test scores, and all E1 raw/calibrated Brier values. It emits only aggregate counts/metrics and file hashes—no order identifiers.

See [`acceptance.json`](acceptance.json), [`brier_comparison.csv`](brier_comparison.csv), and [`manifest.json`](manifest.json).
"""
    report_path = OUTPUT / "report.md"
    report_path.write_text(report, encoding="utf-8")
    manifest = {
        "artifact_id": result["artifact_id"],
        "status": result["status"],
        "generated_at_utc": result["generated_at_utc"],
        "source_lineage": result["source_lineage"],
        "runner_sha256": sha256(Path(__file__)),
        "inputs_sha256": result["inputs_sha256"],
        "artifacts_sha256": {
            "acceptance.json": sha256(acceptance_path),
            "brier_comparison.csv": sha256(comparison_path),
            "report.md": sha256(report_path),
        },
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "artifact_id": result["artifact_id"],
        "status": result["status"],
        "p_train": baseline["train_prevalence"],
        "train_n": baseline["n_train"],
        "test_n": scoring["n_test_labeled"],
        "constant_brier": scoring["constant_brier"],
        "all_checks_passed": result["all_checks_passed"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
