"""Shared dataset loading, leakage guards, metrics packaging, and output writers for 04_ml."""

from __future__ import annotations

import importlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_curve

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))
if str(PROJECT_DIR / "04_ml") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "04_ml"))

from evaluate import compute_metrics, select_best_threshold  # noqa: E402
from features.contract import validate_feature_contract  # noqa: E402

_transformers = importlib.import_module("02_spark.transformers")
fit_preprocess_artifacts = _transformers.fit_preprocess_artifacts
save_preprocess_artifacts = _transformers.save_preprocess_artifacts
transform_dataframe = _transformers.transform_dataframe
SCENARIO_A_NUMERIC_COLS = _transformers.SCENARIO_A_NUMERIC_COLS
SCENARIO_B_EXTRA_NUMERIC_COLS = _transformers.SCENARIO_B_EXTRA_NUMERIC_COLS

DEFAULT_SPARK_OUTPUT_DIR = PROJECT_DIR / "02_spark" / "output"
DEFAULT_ML_OUTPUT_DIR = PROJECT_DIR / "04_ml" / "output"
DEFAULT_SPLITS_PATH = DEFAULT_ML_OUTPUT_DIR / "splits.parquet"
DEFAULT_MODELS_DIR = PROJECT_DIR / "04_ml" / "models"

ABLATION_GROUPS: dict[str, tuple[str, ...]] = {
    "geo": ("max_distance_km", "same_state_flag", "customer_state"),
    "sellers": ("seller_count", "item_count"),
    "category": ("most_expensive_item_category",),
    "est_days": ("est_days",),
}


def resolve_target_column(target: str) -> tuple[str, str]:
    """Normalize target identifier (`M0`|`M1`) to `(canonical_name, column_name)`."""
    key = target.strip().upper()
    if key == "M0":
        return "M0", "low_score_m0"
    if key == "M1":
        return "M1", "low_score_m1"
    raise ValueError(f"Unsupported target {target!r}; expected 'M0' or 'M1'.")


def resolve_variant_paths(variant: str, spark_output_dir: Path) -> tuple[str, str, Path]:
    """Normalize variant (`clean`|`raw`) to `(variant_key, source_collection, parquet_path)`."""
    v = variant.strip().lower()
    if v in {"clean", "repaired", "clean_orders"}:
        return "clean", "clean_orders", spark_output_dir / "order_features_clean_orders.parquet"
    if v in {"raw", "orders"}:
        return "raw", "orders", spark_output_dir / "order_features_orders.parquet"
    raise ValueError(f"Unsupported variant {variant!r}; expected 'clean' or 'raw'.")


def resolve_feature_names(
    artifacts: dict[str, Any],
    scenario: str,
    ablation_drop: str | None = None,
) -> list[str]:
    """Return ordered feature names for `scenario` with optional E3 ablation group excluded."""
    scenario_key = scenario.strip().upper()
    if scenario_key not in {"A", "B"}:
        raise ValueError(f"Unsupported scenario {scenario!r}; expected 'A' or 'B'.")

    base = list(
        artifacts["scenario_b_features"] if scenario_key == "B" else artifacts["scenario_a_features"]
    )
    if ablation_drop:
        drop_key = ablation_drop.strip().lower()
        if drop_key not in ABLATION_GROUPS:
            raise ValueError(
                f"Unknown ablation group {ablation_drop!r}; choose from {sorted(ABLATION_GROUPS)}."
            )
        dropped_prefixes = ABLATION_GROUPS[drop_key]
        base = [
            col
            for col in base
            if not any(col == pref or col.startswith(f"{pref}__") for pref in dropped_prefixes)
        ]
        if scenario_key == "B" and drop_key == "est_days":
            base = [col for col in base if col not in {"delay_days", "is_late"}]

    assert_no_leakage(base, scenario_key)
    return base


def assert_no_leakage(
    feature_names: Sequence[str],
    scenario: str,
    allow_leakage_demo: bool = False,
) -> None:
    """Validate that no target, review, or post-delivery leakage columns enter feature matrices."""
    if allow_leakage_demo:
        return
    validate_feature_contract(feature_names, scenario)


def compute_class_weight_ratio(y_train: np.ndarray) -> float:
    """Compute `n_negative / n_positive` strictly on the training split."""
    yt = np.asarray(y_train, dtype=np.int64)
    n_pos = int(np.sum(yt == 1))
    n_neg = int(np.sum(yt == 0))
    if n_pos == 0 or n_neg == 0:
        return 1.0
    return float(n_neg / n_pos)


def _apply_temporal_val_split(
    train_part: pd.DataFrame,
    val_fraction: float = 0.15,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Chronologically hold out the tail of temporal train for validation tuning."""
    ordered = train_part.copy()
    ordered["_ts_sort"] = pd.to_datetime(ordered["purchase_timestamp"], utc=True)
    ordered = ordered.sort_values(["_ts_sort", "order_id"]).drop(columns=["_ts_sort"])
    n_val = max(1, int(round(len(ordered) * val_fraction)))
    split_at = max(1, len(ordered) - n_val)
    return ordered.iloc[:split_at].reset_index(drop=True), ordered.iloc[split_at:].reset_index(
        drop=True
    )


def load_joined_dataset(
    variant: str = "clean",
    target: str = "M0",
    scenario: str = "A",
    split_mode: str = "stratified",
    spark_output_dir: Path = DEFAULT_SPARK_OUTPUT_DIR,
    splits_path: Path = DEFAULT_SPLITS_PATH,
    feature_df: pd.DataFrame | None = None,
    splits_df: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Load features joined with deterministic splits, returning `(train, val, test, info)`."""
    variant_key, source_collection, parquet_path = resolve_variant_paths(variant, spark_output_dir)
    target_key, target_col = resolve_target_column(target)
    scenario_key = scenario.strip().upper()
    if scenario_key not in {"A", "B"}:
        raise ValueError(f"Unsupported scenario {scenario!r}; expected 'A' or 'B'.")

    mode = split_mode.strip().lower()
    if mode not in {"stratified", "temporal"}:
        raise ValueError(f"Unsupported split_mode {split_mode!r}; expected 'stratified' or 'temporal'.")

    if feature_df is None:
        if not parquet_path.exists():
            raise FileNotFoundError(f"Feature Parquet not found: {parquet_path}")
        feat = pd.read_parquet(parquet_path)
    else:
        feat = feature_df.copy()

    if splits_df is None:
        if not splits_path.exists():
            raise FileNotFoundError(f"Splits Parquet not found: {splits_path}")
        sp = pd.read_parquet(splits_path)
    else:
        sp = splits_df.copy()

    feat["order_id"] = feat["order_id"].astype(str)
    sp["order_id"] = sp["order_id"].astype(str)
    joined = feat.merge(
        sp[["order_id", "split", "temporal_split"]],
        on="order_id",
        how="inner",
    )

    joined[target_col] = pd.to_numeric(joined[target_col], errors="coerce")
    joined = joined[joined[target_col].isin([0, 1])].copy()
    joined[target_col] = joined[target_col].astype(int)

    raw_dropped = 0
    if variant_key == "raw":
        minimal_required = [
            "customer_state",
            "most_expensive_item_category",
            "main_payment_method",
            "total_price",
            "total_freight",
            "max_distance_km",
            "est_days",
            "item_count",
            "seller_count",
            "max_installments",
        ]
        if scenario_key == "B":
            minimal_required.extend(["delivery_days", "delay_days", "is_late"])
        before = len(joined)
        joined = joined.dropna(subset=[c for c in minimal_required if c in joined.columns]).copy()
        raw_dropped = before - len(joined)

    if mode == "stratified":
        train_df = joined[joined["split"] == "train"].reset_index(drop=True)
        val_df = joined[joined["split"] == "val"].reset_index(drop=True)
        test_df = joined[joined["split"] == "test"].reset_index(drop=True)
    else:
        t_train = joined[joined["temporal_split"] == "train"].reset_index(drop=True)
        train_df, val_df = _apply_temporal_val_split(t_train)
        test_df = joined[joined["temporal_split"] == "test"].reset_index(drop=True)

    info = {
        "variant": variant_key,
        "source_collection": source_collection,
        "target": target_key,
        "target_col": target_col,
        "scenario": scenario_key,
        "split_mode": mode,
        "raw_dropped": int(raw_dropped),
        "n_train": int(len(train_df)),
        "n_val": int(len(val_df)),
        "n_test": int(len(test_df)),
    }
    return train_df, val_df, test_df, info


def compute_pr_curve_points(
    y_true: Sequence[int] | np.ndarray,
    y_prob: Sequence[float] | np.ndarray,
    max_points: int = 101,
) -> list[dict[str, float]]:
    """Compute Precision-Recall curve points downsampled evenly for API/React visualization."""
    yt = np.asarray(y_true, dtype=np.int64)
    yp = np.asarray(y_prob, dtype=np.float64)
    if len(np.unique(yt)) < 2:
        return [{"recall": 1.0, "precision": float(np.mean(yt)), "threshold": 0.0}]

    precision, recall, thresholds = precision_recall_curve(yt, yp)
    thresh_padded = np.append(thresholds, 1.0)
    n_total = len(recall)
    if n_total > max_points:
        indices = np.unique(np.linspace(0, n_total - 1, max_points, dtype=int))
    else:
        indices = np.arange(n_total)

    return [
        {
            "recall": round(float(recall[i]), 6),
            "precision": round(float(precision[i]), 6),
            "threshold": round(float(thresh_padded[i]), 6),
        }
        for i in indices
    ]


def compute_calibration_bins(
    y_true: Sequence[int] | np.ndarray,
    y_prob: Sequence[float] | np.ndarray,
    n_bins: int = 10,
) -> list[dict[str, float | int]]:
    """Compute reliability / calibration bins on probability scores."""
    yt = np.asarray(y_true, dtype=np.int64)
    yp = np.clip(np.asarray(y_prob, dtype=np.float64), 0.0, 1.0)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    bins: list[dict[str, float | int]] = []
    for idx in range(n_bins):
        lo = float(edges[idx])
        hi = float(edges[idx + 1])
        mask = (yp >= lo) & (yp <= hi if idx == n_bins - 1 else yp < hi)
        cnt = int(np.sum(mask))
        if cnt == 0:
            continue
        bins.append(
            {
                "bin": idx + 1,
                "lower": round(lo, 4),
                "upper": round(hi, 4),
                "count": cnt,
                "mean_pred": round(float(np.mean(yp[mask])), 6),
                "fraction_pos": round(float(np.mean(yt[mask])), 6),
            }
        )
    return bins


def evaluate_and_package_run(
    *,
    run_id: str,
    model_name: str,
    model_family: str,
    scenario: str,
    target: str,
    variant: str,
    split_mode: str,
    seed: int,
    y_val: np.ndarray,
    y_prob_val: np.ndarray,
    y_test: np.ndarray,
    y_prob_test: np.ndarray,
    train_seconds: float,
    hyperparameters: dict[str, Any],
    feature_count: int,
    n_train: int,
    pos_weight: float,
    ablation_drop: str | None = None,
    threshold_metric: str = "f1_low",
    data_version: str = "1",
) -> tuple[dict[str, Any], float]:
    """Tune threshold on val, compute test metrics, and return `(experiment_record, threshold)`."""
    val_sel = select_best_threshold(y_val, y_prob_val, metric=threshold_metric)
    threshold = float(val_sel["threshold"])
    val_metrics = compute_metrics(y_val, y_prob_val, threshold=threshold)
    test_metrics = compute_metrics(y_test, y_prob_test, threshold=threshold)

    record: dict[str, Any] = {
        "run_id": run_id,
        "model_name": model_name,
        "model_family": model_family,
        "scenario": scenario,
        "target": target,
        "variant": variant,
        "split_mode": split_mode,
        "ablation_drop": ablation_drop,
        "seed": int(seed),
        "data_version": str(data_version),
        "n_train": int(n_train),
        "n_val": int(len(y_val)),
        "n_test": int(len(y_test)),
        "feature_count": int(feature_count),
        "pos_weight": round(float(pos_weight), 6),
        "threshold_metric": threshold_metric,
        "threshold": round(threshold, 6),
        "train_seconds": round(float(train_seconds), 4),
        "val_metrics": {k: float(v) for k, v in val_metrics.items()},
        "test_metrics": {k: float(v) for k, v in test_metrics.items()},
        # Top-level flattened test metrics for easy sorting/rendering in API/React tables.
        "ap_low": round(float(test_metrics["ap_low"]), 6),
        "f1_low": round(float(test_metrics["f1_low"]), 6),
        "precision_low": round(float(test_metrics["precision_low"]), 6),
        "recall_low": round(float(test_metrics["recall_low"]), 6),
        "roc_auc": round(float(test_metrics["roc_auc"]), 6),
        "balanced_accuracy": round(float(test_metrics["balanced_accuracy"]), 6),
        "macro_f1": round(float(test_metrics["macro_f1"]), 6),
        "brier": round(float(test_metrics["brier"]), 6),
        "prevalence": round(float(test_metrics["prevalence"]), 6),
        "hyperparameters": hyperparameters,
        "pr_curve": compute_pr_curve_points(y_test, y_prob_test),
        "calibration_bins": compute_calibration_bins(y_test, y_prob_test),
        "executed_at": datetime.now(timezone.utc).isoformat(),
    }
    return record, threshold


def build_feature_group_map(artifacts: dict[str, Any], scenario: str = "A") -> dict[str, list[str]]:
    """Map logical user-facing variable names to expanded preprocessed feature columns."""
    scenario_key = scenario.strip().upper()
    ordered = (
        artifacts["scenario_b_features"] if scenario_key == "B" else artifacts["scenario_a_features"]
    )
    groups: dict[str, list[str]] = {}
    cat_cols = tuple(artifacts.get("categorical_features", []))
    for feat in ordered:
        matched_cat = next((c for c in cat_cols if feat.startswith(f"{c}__")), None)
        logical = matched_cat if matched_cat is not None else feat
        groups.setdefault(logical, []).append(feat)
    return groups


def tune_local_xgb_optuna(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    *,
    pos_weight: float,
    seed: int,
    n_trials: int,
    early_stopping_rounds: int,
    n_estimators: int = 1000,
) -> dict[str, Any]:
    """Run Optuna TPE hyperparameter search optimizing validation `ap_low` on XGBClassifier."""
    import optuna
    from xgboost import XGBClassifier

    optuna.logging.set_verbosity(optuna.logging.WARNING)

    def objective(trial: optuna.Trial) -> float:
        params = {
            "max_depth": trial.suggest_int("max_depth", 3, 10),
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.2, log=True),
            "subsample": trial.suggest_float("subsample", 0.5, 1.0),
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.5, 1.0),
            "min_child_weight": trial.suggest_int("min_child_weight", 1, 10),
            "reg_lambda": trial.suggest_float("reg_lambda", 0.0, 10.0),
            "scale_pos_weight": float(pos_weight * trial.suggest_float("weight_mult", 0.5, 1.5)),
        }
        clf = XGBClassifier(
            n_estimators=n_estimators,
            early_stopping_rounds=early_stopping_rounds,
            eval_metric="aucpr",
            random_state=seed,
            n_jobs=-1,
            **params,
        )
        clf.fit(X_train, y_train, eval_set=[(X_val, y_val)], verbose=False)
        y_prob_v = clf.predict_proba(X_val)[:, 1]
        return float(compute_metrics(y_val, y_prob_v)["ap_low"])

    study = optuna.create_study(
        direction="maximize",
        sampler=optuna.samplers.TPESampler(seed=seed),
    )
    study.optimize(objective, n_trials=n_trials)
    best = dict(study.best_params)
    mult = float(best.pop("weight_mult", 1.0))
    best["scale_pos_weight"] = float(pos_weight * mult)
    return best


def fit_local_xgb_classifier(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    *,
    pos_weight: float,
    seed: int,
    n_estimators: int = 1000,
    early_stopping_rounds: int = 50,
    optuna_trials: int = 0,
) -> tuple[Any, dict[str, Any]]:
    """Fit `xgboost.XGBClassifier` with aucpr early stopping and optional Optuna tuning."""
    from xgboost import XGBClassifier

    params: dict[str, Any] = {
        "max_depth": 6,
        "learning_rate": 0.05,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "min_child_weight": 1,
        "reg_lambda": 1.0,
        "scale_pos_weight": round(float(pos_weight), 6),
    }
    if optuna_trials > 0:
        params = tune_local_xgb_optuna(
            X_train,
            y_train,
            X_val,
            y_val,
            pos_weight=pos_weight,
            seed=seed,
            n_trials=optuna_trials,
            early_stopping_rounds=early_stopping_rounds,
            n_estimators=n_estimators,
        )
    clf = XGBClassifier(
        n_estimators=n_estimators,
        early_stopping_rounds=early_stopping_rounds,
        eval_metric="aucpr",
        random_state=seed,
        n_jobs=-1,
        **params,
    )
    clf.fit(X_train, y_train, eval_set=[(X_val, y_val)], verbose=False)
    hparams: dict[str, Any] = {
        "n_estimators": n_estimators,
        "early_stopping_rounds": early_stopping_rounds,
        "eval_metric": "aucpr",
        "optuna_trials": optuna_trials,
        **params,
    }
    best_iter = getattr(clf, "best_iteration", None)
    if best_iter is not None:
        hparams["best_iteration"] = int(best_iter)
    return clf, hparams


def fit_variant_preprocess_artifacts(
    train_df: pd.DataFrame,
    variant: str = "clean",
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Fit full Tier R2 (`clean`) or minimal non-R2 (`raw`) preprocessing artifacts on `train_df`."""
    v = variant.strip().lower()
    if v in {"raw", "orders"}:
        artifacts = fit_preprocess_artifacts(
            train_df,
            output_path=None,
            min_category_count=1,
            lower_quantile=0.0,
            upper_quantile=1.0,
        )
        artifacts["quantile_bounds"] = {}
        artifacts["capped_numeric_columns"] = []
        artifacts["preprocess_tier"] = "raw_no_r2"
        if output_path is not None:
            save_preprocess_artifacts(artifacts, output_path)
        return artifacts

    artifacts = fit_preprocess_artifacts(train_df, output_path=None)
    artifacts["preprocess_tier"] = "repaired_r1_r2"
    if output_path is not None:
        save_preprocess_artifacts(artifacts, output_path)
    return artifacts


def write_experiment_outputs(
    output_dir: Path,
    experiments: list[dict[str, Any]],
    predictions_frames: list[pd.DataFrame],
    pairwise_tests: list[dict[str, Any]] | None = None,
    write_mongo: bool = False,
    append: bool = False,
    mongo_uri: str | None = None,
    mongo_db: str | None = None,
    source_metadata: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Persist experiment metadata JSON/Parquet, prediction rows, and optional Mongo collections."""
    output_dir.mkdir(parents=True, exist_ok=True)
    exp_json_path = output_dir / "experiment_results.json"
    exp_parquet_path = output_dir / "experiment_results.parquet"
    pred_parquet_path = output_dir / "predictions.parquet"

    merged_experiments = list(experiments)
    merged_pairwise = list(pairwise_tests or [])
    if write_mongo and source_metadata is None:
        raise ValueError("Refusing to persist experiment results without approved source lineage.")
    if append and exp_json_path.is_file():
        try:
            existing_payload = json.loads(exp_json_path.read_text(encoding="utf-8"))
            if source_metadata is not None:
                for field in (
                    "source_lineage", "feature_run_ids", "feature_run_id", "repair_run_id",
                    "splits_artifact_sha256",
                ):
                    if existing_payload.get(field) != source_metadata.get(field):
                        raise ValueError(f"Cannot append experiment results with mismatched {field}.")
                existing_rows = existing_payload.get("experiments", [])
                if not isinstance(existing_rows, list):
                    raise ValueError("Cannot append from an invalid experiment artifact.")
                for row in existing_rows:
                    if (
                        not isinstance(row, dict)
                        or row.get("source_lineage") != source_metadata["source_lineage"]
                        or row.get("feature_run_id") != source_metadata["feature_run_ids"].get(
                            str(row.get("variant", "")).lower()
                        )
                        or row.get("repair_run_id") != source_metadata["repair_run_id"]
                    ):
                        raise ValueError("Cannot append legacy or mismatched experiment rows.")
            new_run_ids = {str(r["run_id"]) for r in merged_experiments}
            prev_exps = [
                r
                for r in existing_payload.get("experiments", [])
                if str(r.get("run_id")) not in new_run_ids
            ]
            merged_experiments = prev_exps + merged_experiments
            new_keys = {
                (c.get("context"), c.get("model_a"), c.get("model_b"))
                for c in merged_pairwise
            }
            prev_pairs = [
                c
                for c in existing_payload.get("pairwise_comparisons", [])
                if (c.get("context"), c.get("model_a"), c.get("model_b")) not in new_keys
            ]
            merged_pairwise = prev_pairs + merged_pairwise
        except (OSError, ValueError):
            if source_metadata is not None:
                raise

    if source_metadata is not None:
        enriched_experiments = []
        for record in merged_experiments:
            variant = str(record.get("variant", "")).lower()
            feature_run_id = source_metadata["feature_run_ids"].get(variant)
            if not isinstance(feature_run_id, str) or not feature_run_id:
                raise ValueError(f"No approved feature run is registered for variant {variant!r}.")
            enriched_experiments.append({
                **record,
                "source_lineage": source_metadata["source_lineage"],
                "feature_run_id": feature_run_id,
                "repair_run_id": source_metadata["repair_run_id"],
            })
        merged_experiments = enriched_experiments

    json_payload = {
        **(source_metadata or {}),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "run_count": len(merged_experiments),
        "experiments": merged_experiments,
        "pairwise_comparisons": merged_pairwise,
    }
    json_text = json.dumps(json_payload, indent=2, ensure_ascii=False) + "\n"

    flat_rows = [
        {
            k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
            for k, v in rec.items()
        }
        for rec in merged_experiments
    ]
    exp_parquet_df = pd.DataFrame(flat_rows)

    new_pred_df = (
        pd.concat(predictions_frames, ignore_index=True)
        if predictions_frames
        else pd.DataFrame(
            columns=["order_id", "run_id", "model_name", "split", "target", "scenario", "variant", "y_true", "risk_score", "y_pred", "alert", "threshold"]
        )
    )
    if source_metadata is not None and not new_pred_df.empty:
        if "variant" not in new_pred_df.columns:
            raise ValueError("Prediction output is missing its feature variant.")
        feature_run_ids = source_metadata.get("feature_run_ids")
        if not isinstance(feature_run_ids, dict):
            raise ValueError("Prediction output is missing the approved feature run mapping.")
        variants = new_pred_df.get("variant", pd.Series(dtype="string")).astype(str).str.lower()
        prediction_feature_ids = variants.map(feature_run_ids)
        if prediction_feature_ids.isna().any():
            raise ValueError("Prediction output contains a variant without an approved feature run.")
        source_lineage = source_metadata.get("source_lineage")
        if not isinstance(source_lineage, dict):
            raise ValueError("Prediction output is missing approved source lineage.")
        new_pred_df = new_pred_df.copy()
        new_pred_df["source_run_id"] = source_lineage["source_run_id"]
        new_pred_df["data_version"] = source_lineage["source_data_version"]
        new_pred_df["source_manifest_sha256"] = source_lineage["source_manifest_sha256"]
        new_pred_df["feature_run_id"] = prediction_feature_ids.to_numpy()
        new_pred_df["repair_run_id"] = source_metadata["repair_run_id"]
    if append and pred_parquet_path.is_file() and not new_pred_df.empty:
        prev_pred_df = pd.read_parquet(pred_parquet_path)
        if source_metadata is not None:
            feature_run_ids = source_metadata["feature_run_ids"]
            required_columns = {
                "source_run_id", "data_version", "source_manifest_sha256",
                "feature_run_id", "repair_run_id", "variant",
            }
            if not required_columns.issubset(prev_pred_df.columns):
                raise ValueError("Cannot append legacy predictions without complete lineage metadata.")
            expected_feature_ids = prev_pred_df["variant"].astype(str).str.lower().map(feature_run_ids)
            if (
                expected_feature_ids.isna().any()
                or not prev_pred_df["source_run_id"].astype(str).eq(
                    str(source_metadata["source_lineage"]["source_run_id"])
                ).all()
                or not prev_pred_df["data_version"].astype(str).eq(
                    str(source_metadata["source_lineage"]["source_data_version"])
                ).all()
                or not prev_pred_df["source_manifest_sha256"].astype(str).eq(
                    str(source_metadata["source_lineage"]["source_manifest_sha256"])
                ).all()
                or not prev_pred_df["feature_run_id"].astype(str).eq(
                    expected_feature_ids.astype(str)
                ).all()
                or not prev_pred_df["repair_run_id"].astype(str).eq(
                    str(source_metadata["repair_run_id"])
                ).all()
            ):
                raise ValueError("Cannot append predictions from a different source generation.")
        new_run_ids = set(new_pred_df["run_id"].astype(str).tolist())
        prev_pred_df = prev_pred_df[~prev_pred_df["run_id"].astype(str).isin(new_run_ids)]
        pred_df = pd.concat([prev_pred_df, new_pred_df], ignore_index=True)
    else:
        pred_df = new_pred_df

    exp_json_path.write_text(json_text, encoding="utf-8")
    exp_parquet_df.to_parquet(exp_parquet_path, index=False)
    pred_df.to_parquet(pred_parquet_path, index=False)

    if write_mongo and merged_experiments:
        from pymongo import MongoClient

        uri = mongo_uri or os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
        db_name = mongo_db or os.getenv("MONGO_DATABASE", "olist")
        with MongoClient(uri, serverSelectionTimeoutMS=5000) as client:
            db = client[db_name]
            db["experiment_results"].drop()
            db["experiment_results"].insert_many([{**doc} for doc in merged_experiments])
            if not pred_df.empty:
                db["predictions"].drop()
                records = pred_df.to_dict(orient="records")
                for idx in range(0, len(records), 10_000):
                    db["predictions"].insert_many(records[idx : idx + 10_000])
                db["predictions"].create_index([("order_id", 1), ("run_id", 1)])
                db["predictions"].create_index([("order_id", 1), ("scenario", 1), ("variant", 1)])

    return {
        "experiment_results_json": str(exp_json_path),
        "experiment_results_parquet": str(exp_parquet_path),
        "predictions_parquet": str(pred_parquet_path),
    }
