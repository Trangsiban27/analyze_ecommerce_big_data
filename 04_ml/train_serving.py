"""Export standalone serving model bundle (XGBoost / Random Forest + preprocess.json + SHAP check).

Targets Scenario A (`pre-delivery`) on `clean_orders` / `M0` by default (Spec 5.2.7),
producing a JVM-free bundle under `04_ml/models/<model_id>/`:
  - `model.json` (XGBoost booster) or `model.joblib` (scikit-learn RandomForestClassifier)
  - `preprocess.json` (canonical transforms shared with FastAPI `features/transform.py`)
  - `threshold.json` (val-locked threshold + Brier score notice)
  - `metadata.json` (metrics, feature list, grouped categorical map, data_version)
Plus `04_ml/models/active.json` pointing FastAPI to the selected primary bundle.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import joblib
import numpy as np
import pandas as pd
from scipy.special import expit, logit
from sklearn.ensemble import RandomForestClassifier
from xgboost import XGBClassifier

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))
if str(PROJECT_DIR / "04_ml") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "04_ml"))

from common import (  # noqa: E402
    DEFAULT_MODELS_DIR,
    DEFAULT_SPARK_OUTPUT_DIR,
    DEFAULT_SPLITS_PATH,
    assert_no_leakage,
    build_feature_group_map,
    compute_calibration_bins,
    compute_class_weight_ratio,
    compute_pr_curve_points,
    fit_local_xgb_classifier,
    fit_preprocess_artifacts,
    load_joined_dataset,
)
from evaluate import compute_metrics, select_best_threshold  # noqa: E402
from features.calibration import apply_platt_array, fit_platt_calibration  # noqa: E402
from features.transform import FeatureTransformer  # noqa: E402
from train_spark import _resolve_training_source_metadata  # noqa: E402


def verify_shap_additivity(
    estimator: Any,
    model_family: str,
    X_sample: np.ndarray,
    y_prob_sample: np.ndarray,
    atol: float = 1e-4,
) -> dict[str, Any]:
    """Verify TreeExplainer additivity `base_value + sum(shap) == model output` on sample rows."""
    import shap

    explainer = shap.TreeExplainer(estimator)
    raw_shap = explainer.shap_values(X_sample)

    if isinstance(raw_shap, list):
        shap_arr = np.asarray(raw_shap[1], dtype=np.float64)
        base_raw = explainer.expected_value[1] if isinstance(explainer.expected_value, (list, np.ndarray)) else explainer.expected_value
    else:
        shap_arr = np.asarray(raw_shap, dtype=np.float64)
        if shap_arr.ndim == 3 and shap_arr.shape[-1] == 2:
            shap_arr = shap_arr[:, :, 1]
            ev = np.asarray(explainer.expected_value, dtype=np.float64)
            base_raw = float(ev[1]) if ev.size >= 2 else float(ev.reshape(-1)[0])
        else:
            ev = np.asarray(explainer.expected_value, dtype=np.float64)
            base_raw = float(ev.reshape(-1)[0])

    row_sums = float(base_raw) + np.sum(shap_arr, axis=1)
    if model_family == "xgboost":
        reconstructed_prob = expit(row_sums)
        target_space = "log_odds"
        expected_space_vals = logit(np.clip(y_prob_sample, 1e-7, 1.0 - 1e-7))
        max_space_diff = float(np.max(np.abs(row_sums - expected_space_vals)))
    else:
        reconstructed_prob = row_sums
        target_space = "probability"
        max_space_diff = float(np.max(np.abs(reconstructed_prob - y_prob_sample)))

    max_prob_diff = float(np.max(np.abs(reconstructed_prob - y_prob_sample)))
    if max_prob_diff > atol:
        raise AssertionError(
            f"SHAP additivity check failed for {model_family}: max_prob_diff={max_prob_diff:.3e} > {atol}"
        )

    return {
        "verified": True,
        "shap_space": target_space,
        "sample_size": int(len(X_sample)),
        "base_value": float(base_raw),
        "max_space_diff": max_space_diff,
        "max_prob_diff": max_prob_diff,
    }


def _fit_candidate(
    *,
    kind: str,
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    pos_weight: float,
    seed: int,
    rf_trees: int,
    rf_max_depth: int,
    xgb_estimators: int,
    xgb_early_stopping: int,
    optuna_trials: int,
) -> tuple[Any, str, dict[str, Any], float]:
    t0 = time.perf_counter()
    if kind == "xgb":
        clf, hparams = fit_local_xgb_classifier(
            X_train,
            y_train,
            X_val,
            y_val,
            pos_weight=pos_weight,
            seed=seed,
            n_estimators=xgb_estimators,
            early_stopping_rounds=xgb_early_stopping,
            optuna_trials=optuna_trials,
        )
        return clf, "xgboost", hparams, time.perf_counter() - t0

    if kind == "rf":
        clf = RandomForestClassifier(
            n_estimators=rf_trees,
            max_depth=rf_max_depth,
            max_features="sqrt",
            min_samples_leaf=5,
            class_weight="balanced",
            random_state=seed,
            n_jobs=-1,
        )
        clf.fit(X_train, y_train)
        return (
            clf,
            "random_forest",
            {
                "n_estimators": rf_trees,
                "max_depth": rf_max_depth,
                "max_features": "sqrt",
                "min_samples_leaf": 5,
                "class_weight": "balanced",
            },
            time.perf_counter() - t0,
        )

    raise ValueError(f"Unsupported serving model type {kind!r}; choose from 'xgb', 'rf', 'auto'.")


def train_and_export_serving_bundle(
    *,
    model_type: str = "auto",
    scenario: str = "A",
    target: str = "M0",
    variant: str = "clean",
    seed: int = 42,
    rf_trees: int = 200,
    rf_max_depth: int = 12,
    xgb_estimators: int = 1000,
    xgb_early_stopping: int = 50,
    optuna_trials: int = 0,
    data_version: str = "1",
    spark_output_dir: Path = DEFAULT_SPARK_OUTPUT_DIR,
    splits_path: Path = DEFAULT_SPLITS_PATH,
    models_dir: Path = DEFAULT_MODELS_DIR,
    mongo_uri: str | None = None,
    mongo_db: str | None = None,
    skip_shap_check: bool = False,
    dry_run: bool = False,
    feature_df_override: pd.DataFrame | None = None,
    splits_df_override: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Train serving model candidate(s), lock threshold on val, verify SHAP, and export bundle."""
    choice = model_type.strip().lower()
    if choice not in {"xgb", "rf", "auto"}:
        raise ValueError(f"Unsupported model_type {model_type!r}; choose 'xgb', 'rf', or 'auto'.")

    candidates = ["xgb", "rf"] if choice == "auto" else [choice]
    if dry_run:
        return {
            "dry_run": True,
            "candidates": candidates,
            "scenario": scenario.upper(),
            "target": target.upper(),
            "variant": variant.lower(),
            "models_dir": str(models_dir),
        }

    source_metadata = None
    has_in_memory_overrides = feature_df_override is not None or splits_df_override is not None
    active_mongo_uri = mongo_uri or os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
    active_database = mongo_db or os.getenv("MONGO_DATABASE", "olist")
    if not has_in_memory_overrides:
        source_metadata = _resolve_training_source_metadata(
            active_mongo_uri,
            active_database,
            spark_output_dir,
            splits_path,
        )
    effective_data_version = (
        source_metadata["source_lineage"]["source_data_version"]
        if source_metadata is not None else str(data_version)
    )

    train_df, val_df, test_df, ds_info = load_joined_dataset(
        variant=variant,
        target=target,
        scenario=scenario,
        split_mode="stratified",
        spark_output_dir=spark_output_dir,
        splits_path=splits_path,
        feature_df=feature_df_override,
        splits_df=splits_df_override,
    )
    target_col = ds_info["target_col"]
    artifacts = fit_preprocess_artifacts(train_df)
    transformer = FeatureTransformer(artifacts, scenario=scenario)
    assert_no_leakage(transformer.feature_names, scenario)

    X_train = transformer.transform_batch(train_df.to_dict(orient="records"))
    X_val = transformer.transform_batch(val_df.to_dict(orient="records"))
    X_test = transformer.transform_batch(test_df.to_dict(orient="records"))
    y_train = train_df[target_col].to_numpy(dtype=np.int64)
    y_val = val_df[target_col].to_numpy(dtype=np.int64)
    y_test = test_df[target_col].to_numpy(dtype=np.int64)
    pos_weight = compute_class_weight_ratio(y_train)

    best_entry: dict[str, Any] | None = None
    all_summaries: list[dict[str, Any]] = []

    for kind in candidates:
        estimator, family, hparams, elapsed = _fit_candidate(
            kind=kind,
            X_train=X_train,
            y_train=y_train,
            X_val=X_val,
            y_val=y_val,
            pos_weight=pos_weight,
            seed=seed,
            rf_trees=rf_trees,
            rf_max_depth=rf_max_depth,
            xgb_estimators=xgb_estimators,
            xgb_early_stopping=xgb_early_stopping,
            optuna_trials=optuna_trials,
        )
        y_prob_val = estimator.predict_proba(X_val)[:, 1]
        y_prob_test = estimator.predict_proba(X_test)[:, 1]
        val_sel = select_best_threshold(y_val, y_prob_val, metric="f1_low")
        raw_threshold = float(val_sel["threshold"])
        platt_cal = fit_platt_calibration(y_val, y_prob_val, raw_threshold=raw_threshold)
        if platt_cal is not None:
            eval_prob_val = apply_platt_array(y_prob_val, platt_cal)
            eval_prob_test = apply_platt_array(y_prob_test, platt_cal)
            threshold = float(platt_cal["calibrated_threshold"])
        else:
            eval_prob_val = np.clip(y_prob_val, 0.0, 1.0)
            eval_prob_test = np.clip(y_prob_test, 0.0, 1.0)
            threshold = raw_threshold

        val_metrics = compute_metrics(y_val, eval_prob_val, threshold=threshold)
        test_metrics = compute_metrics(y_test, eval_prob_test, threshold=threshold)

        entry = {
            "kind": kind,
            "family": family,
            "estimator": estimator,
            "hparams": hparams,
            "train_seconds": elapsed,
            "threshold": threshold,
            "raw_threshold": raw_threshold,
            "calibration": platt_cal,
            "val_metrics": val_metrics,
            "test_metrics": test_metrics,
            "y_prob_test": y_prob_test,
            "y_prob_test_calibrated": eval_prob_test,
        }
        all_summaries.append(
            {
                "kind": kind,
                "family": family,
                "val_ap_low": float(val_metrics["ap_low"]),
                "test_ap_low": float(test_metrics["ap_low"]),
                "test_f1_low": float(test_metrics["f1_low"]),
                "threshold": threshold,
            }
        )
        if best_entry is None or val_metrics["ap_low"] > best_entry["val_metrics"]["ap_low"]:
            best_entry = entry

    assert best_entry is not None
    shap_check = {"verified": False, "shap_space": "log_odds" if best_entry["family"] == "xgboost" else "probability"}
    if not skip_shap_check:
        sample_n = min(32, len(X_test))
        shap_check = verify_shap_additivity(
            best_entry["estimator"],
            best_entry["family"],
            X_test[:sample_n],
            best_entry["y_prob_test"][:sample_n],
        )

    if source_metadata is not None:
        confirmed_metadata = _resolve_training_source_metadata(
            active_mongo_uri,
            active_database,
            spark_output_dir,
            splits_path,
        )
        if confirmed_metadata != source_metadata:
            raise RuntimeError("Approved source, feature, or split generation changed during serving training.")

    model_id = (
        f"{best_entry['kind']}_scenario_{scenario.lower()}_{target.lower()}_{variant.lower()}"
    )
    bundle_dir = models_dir / model_id
    bundle_dir.mkdir(parents=True, exist_ok=True)

    if best_entry["family"] == "xgboost":
        model_file = "model.json"
        best_entry["estimator"].get_booster().save_model(str(bundle_dir / model_file))
    else:
        model_file = "model.joblib"
        joblib.dump(best_entry["estimator"], bundle_dir / model_file)

    (bundle_dir / "preprocess.json").write_text(
        json.dumps(artifacts, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    threshold_payload: dict[str, Any] = {
        "threshold": round(best_entry["threshold"], 6),
        "raw_threshold": round(best_entry["raw_threshold"], 6),
        "metric": "f1_low",
        "val_score": round(float(best_entry["val_metrics"]["f1_low"]), 6),
        "brier_test": round(float(best_entry["test_metrics"]["brier"]), 6),
        "calibration_note": (
            f"Đã hiệu chỉnh xác suất bằng Platt Scaling trên tập val (Brier test = {float(best_entry['test_metrics']['brier']):.4f})."
            if best_entry.get("calibration") is not None
            else "Tree model outputs uncalibrated risk scores in [0, 1]; interpret alongside Brier score and threshold."
        ),
        "data_version": effective_data_version,
    }
    if best_entry.get("calibration") is not None:
        threshold_payload["calibration"] = best_entry["calibration"]
    (bundle_dir / "threshold.json").write_text(
        json.dumps(threshold_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    metadata_payload = {
        "model_id": model_id,
        "model_family": best_entry["family"],
        "model_file": model_file,
        "scenario": scenario.upper(),
        "target": target.upper(),
        "variant": variant.lower(),
        "seed": int(seed),
        "data_version": effective_data_version,
        "feature_names": transformer.feature_names,
        "feature_groups": build_feature_group_map(artifacts, scenario=scenario),
        "hyperparameters": best_entry["hparams"],
        "train_seconds": round(float(best_entry["train_seconds"]), 4),
        "val_metrics": {k: round(float(v), 6) for k, v in best_entry["val_metrics"].items()},
        "test_metrics": {k: round(float(v), 6) for k, v in best_entry["test_metrics"].items()},
        "pr_curve": compute_pr_curve_points(y_test, best_entry["y_prob_test"]),
        "calibration_bins": compute_calibration_bins(y_test, best_entry["y_prob_test_calibrated"]),
        "shap_check": shap_check,
        "candidates_evaluated": all_summaries,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if source_metadata is not None:
        metadata_payload.update(source_metadata)
        metadata_payload["feature_run_id"] = source_metadata["feature_run_ids"][variant.strip().lower()]
    (bundle_dir / "metadata.json").write_text(
        json.dumps(metadata_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    if source_metadata is not None:
        confirmed_metadata = _resolve_training_source_metadata(
            active_mongo_uri,
            active_database,
            spark_output_dir,
            splits_path,
        )
        if confirmed_metadata != source_metadata:
            raise RuntimeError("Approved source, feature, or split generation changed before model activation.")

    active_payload = {
        "active_model": model_id,
        "data_version": effective_data_version,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "active.json").write_text(
        json.dumps(active_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    return {
        "dry_run": False,
        "model_id": model_id,
        "bundle_dir": str(bundle_dir),
        "family": best_entry["family"],
        "threshold": threshold_payload["threshold"],
        "val_metrics": metadata_payload["val_metrics"],
        "test_metrics": metadata_payload["test_metrics"],
        "shap_check": shap_check,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Train and export standalone FastAPI serving model bundle (without JVM dependency)."
    )
    parser.add_argument("--model-type", choices=("xgb", "rf", "auto"), default="auto")
    parser.add_argument("--scenario", choices=("A", "B"), default="A")
    parser.add_argument("--target", choices=("M0", "M1"), default="M0")
    parser.add_argument("--variant", choices=("clean", "raw"), default="clean")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--rf-trees", type=int, default=200)
    parser.add_argument("--rf-max-depth", type=int, default=12)
    parser.add_argument("--xgb-estimators", type=int, default=1000)
    parser.add_argument("--xgb-early-stopping", type=int, default=50)
    parser.add_argument("--optuna-trials", type=int, default=0)
    parser.add_argument("--data-version", default="1")
    parser.add_argument("--spark-output-dir", type=Path, default=DEFAULT_SPARK_OUTPUT_DIR)
    parser.add_argument("--splits-path", type=Path, default=DEFAULT_SPLITS_PATH)
    parser.add_argument("--models-dir", type=Path, default=DEFAULT_MODELS_DIR)
    parser.add_argument("--mongo-uri", default=None)
    parser.add_argument("--database", default=None)
    parser.add_argument("--skip-shap-check", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    res = train_and_export_serving_bundle(
        model_type=args.model_type,
        scenario=args.scenario,
        target=args.target,
        variant=args.variant,
        seed=args.seed,
        rf_trees=args.rf_trees,
        rf_max_depth=args.rf_max_depth,
        xgb_estimators=args.xgb_estimators,
        xgb_early_stopping=args.xgb_early_stopping,
        optuna_trials=args.optuna_trials,
        data_version=args.data_version,
        spark_output_dir=args.spark_output_dir,
        splits_path=args.splits_path,
        models_dir=args.models_dir,
        mongo_uri=args.mongo_uri,
        mongo_db=args.database,
        skip_shap_check=args.skip_shap_check,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
