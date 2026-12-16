"""Spark MLlib + SparkXGBClassifier training harness for Olist Experiments E1-E7.

Models supported (Spec 5.2.6):
- `b0`: Majority / train-prevalence baseline (`risk_score = pi_train`)
- `b1`: Logistic Regression (`StandardScaler` + class weights)
- `b2`: Linear SVC (`StandardScaler` + Platt calibration) or Naive Bayes (`MinMaxScaler`)
- `b3`: Gradient Boosted Trees (`GBTClassifier`)
- `rf`: Random Forest (`RandomForestClassifier`)
- `xgb`: Distributed XGBoost (`xgboost.spark.SparkXGBClassifier`) + optional Optuna HPO

Preprocessing fits strictly on the `train` split via `02_spark/transformers.py`
and persists `preprocess.json`. Evaluation uses the single canonical metric
function in `04_ml/evaluate.py` across all models.
"""

from __future__ import annotations

import argparse
import importlib
import inspect
import os
import pickle
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))
if str(PROJECT_DIR / "04_ml") not in sys.path:
    sys.path.append(str(PROJECT_DIR / "04_ml"))

from common import (  # noqa: E402
    ABLATION_GROUPS,
    DEFAULT_ML_OUTPUT_DIR,
    DEFAULT_SPARK_OUTPUT_DIR,
    DEFAULT_SPLITS_PATH,
    assert_no_leakage,
    compute_class_weight_ratio,
    evaluate_and_package_run,
    fit_local_xgb_classifier,
    fit_variant_preprocess_artifacts,
    load_joined_dataset,
    resolve_feature_names,
    resolve_variant_paths,
    transform_dataframe,
    write_experiment_outputs,
)
from evaluate import bootstrap_diff_ci, mcnemar_test  # noqa: E402

ALL_MODELS = ("b0", "b1", "b2", "b3", "rf", "xgb")


def _resolve_training_source_metadata(
    mongo_uri: str,
    database: str,
    spark_output_dir: Path,
    splits_path: Path,
) -> dict[str, Any]:
    """Require local training features/splits to match the active approved source."""
    from make_splits import _feature_lineage, _sha256_artifact, verify_registered_feature_outputs
    from preflight_v6 import resolve_approved_source_lineage
    from pymongo import MongoClient

    source_lineage, _ = resolve_approved_source_lineage(mongo_uri, database)
    expected_outputs: list[tuple[str, dict[str, str], int, str]] = []
    feature_run_ids: dict[str, str] = {}
    for variant in ("raw", "clean"):
        variant_key, source_collection, parquet_path = resolve_variant_paths(variant, spark_output_dir)
        feature_frame = pd.read_parquet(
            parquet_path,
            columns=["source_run_id", "data_version", "source_manifest_sha256", "feature_run_id"],
        )
        feature_lineage = _feature_lineage(feature_frame, f"{variant_key} feature Parquet", required=True)
        if (
            feature_lineage["source_run_id"] != source_lineage["source_run_id"]
            or feature_lineage["data_version"] != source_lineage["source_data_version"]
            or feature_lineage["source_manifest_sha256"] != source_lineage["source_manifest_sha256"]
        ):
            raise RuntimeError(f"{variant_key} feature Parquet does not match the active approved source.")
        feature_run_ids[variant_key] = feature_lineage["feature_run_id"]
        expected_outputs.append(
            (source_collection, feature_lineage, len(feature_frame), _sha256_artifact(parquet_path))
        )

    verify_registered_feature_outputs(mongo_uri, database, source_lineage, expected_outputs)

    split_frame = pd.read_parquet(splits_path)
    split_lineage = _feature_lineage(split_frame, "splits Parquet", required=True)
    if (
        split_lineage["source_run_id"] != source_lineage["source_run_id"]
        or split_lineage["data_version"] != source_lineage["source_data_version"]
        or split_lineage["source_manifest_sha256"] != source_lineage["source_manifest_sha256"]
    ):
        raise RuntimeError("Splits Parquet does not match the active approved source.")

    def _one_value(column: str, *, required: bool = False) -> str | None:
        if column not in split_frame.columns:
            if required:
                raise RuntimeError(f"Splits Parquet is missing {column!r} lineage metadata.")
            return None
        values = {str(value) for value in split_frame[column].dropna().tolist() if str(value).strip()}
        if len(values) > 1 or (required and len(values) != 1):
            raise RuntimeError(f"Splits Parquet has mixed or missing {column!r} metadata.")
        return next(iter(values)) if values else None

    collection_to_variant = {"orders": "raw", "clean_orders": "clean"}
    primary_collection = _one_value("primary_source_collection", required=True)
    if primary_collection not in collection_to_variant:
        raise RuntimeError("Splits Parquet primary source collection is unsupported.")
    primary_variant = collection_to_variant[primary_collection]
    if split_lineage["feature_run_id"] != feature_run_ids[primary_variant]:
        raise RuntimeError("Splits Parquet primary feature run does not match its active registry record.")
    companion_collection = _one_value("companion_source_collection")
    companion_feature_id = _one_value("companion_feature_run_id")
    if companion_collection is not None:
        if (
            companion_collection not in collection_to_variant
            or companion_feature_id != feature_run_ids[collection_to_variant[companion_collection]]
        ):
            raise RuntimeError("Splits Parquet companion feature run does not match its active registry record.")
    elif companion_feature_id is not None:
        raise RuntimeError("Splits Parquet has a companion feature ID without a companion collection.")

    with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
        pointer = client[database]["source_manifest_registry"].find_one({"_id": "olist"})
    repair_run_id = pointer.get("repair_run_id") if isinstance(pointer, dict) else None
    if not isinstance(repair_run_id, str) or not repair_run_id:
        raise RuntimeError("Approved repair run ID is missing for clean training data.")

    confirmed_lineage, _ = resolve_approved_source_lineage(
        mongo_uri, database, expected_run_id=source_lineage["source_run_id"]
    )
    if confirmed_lineage != source_lineage:
        raise RuntimeError("Approved source changed while validating training artifacts.")

    return {
        "source_lineage": source_lineage,
        "feature_run_ids": feature_run_ids,
        "feature_run_id": feature_run_ids["clean"],
        "repair_run_id": repair_run_id,
        "splits_artifact_sha256": _sha256_artifact(splits_path),
    }


def _lazy_import_pyspark_ml() -> dict[str, Any]:
    """Import Spark SQL / MLlib symbols lazily so module import works without setuptools."""
    from pyspark.ml import Pipeline
    from pyspark.ml.classification import (
        GBTClassifier,
        LinearSVC,
        LogisticRegression,
        NaiveBayes,
        RandomForestClassifier,
    )
    from pyspark.ml.feature import MinMaxScaler, StandardScaler, VectorAssembler
    from pyspark.ml.functions import vector_to_array
    from pyspark.sql import functions as F

    return {
        "Pipeline": Pipeline,
        "GBTClassifier": GBTClassifier,
        "LinearSVC": LinearSVC,
        "LogisticRegression": LogisticRegression,
        "NaiveBayes": NaiveBayes,
        "RandomForestClassifier": RandomForestClassifier,
        "MinMaxScaler": MinMaxScaler,
        "StandardScaler": StandardScaler,
        "VectorAssembler": VectorAssembler,
        "vector_to_array": vector_to_array,
        "F": F,
    }


def _pandas_to_spark_via_parquet(spark: Any, pdf: pd.DataFrame, work_dir: Path, name: str) -> Any:
    """Write pandas DataFrame to Parquet and read via JVM (avoids Python 3.14 cloudpickle issues)."""
    pq_path = work_dir / f"{name}.parquet"
    pdf.to_parquet(pq_path, index=False)
    return spark.read.parquet(str(pq_path))


def _assemble_spark_matrix(
    spark: Any,
    work_dir: Path,
    split_name: str,
    X_df: pd.DataFrame,
    y_arr: np.ndarray,
    order_ids: Sequence[str],
    feature_names: Sequence[str],
    pos_weight: float,
    ml: dict[str, Any],
) -> Any:
    """Create a Spark DataFrame with `order_id`, `label`, `class_weight`, and `raw_features`."""
    pdf = X_df[list(feature_names)].copy()
    pdf["order_id"] = list(order_ids)
    pdf["label"] = np.asarray(y_arr, dtype=np.float64)
    pdf["class_weight"] = np.where(pdf["label"] == 1.0, float(pos_weight), 1.0)
    sdf = _pandas_to_spark_via_parquet(spark, pdf, work_dir, split_name)
    assembler = ml["VectorAssembler"](
        inputCols=list(feature_names),
        outputCol="raw_features",
        handleInvalid="keep",
    )
    return assembler.transform(sdf)


def _extract_spark_positive_probs(
    pred_df: Any,
    prob_col: str,
    ml: dict[str, Any],
    order_ids_expected: Sequence[str],
) -> np.ndarray:
    """Extract `P(y=1)` aligned strictly to `order_ids_expected` without Python UDFs."""
    arr_col = ml["vector_to_array"](ml["F"].col(prob_col))
    rows = (
        pred_df.select("order_id", arr_col.getItem(1).alias("_prob_1"))
        .toPandas()
    )
    mapping = dict(zip(rows["order_id"].astype(str), rows["_prob_1"].astype(float)))
    probs = np.array([float(mapping[str(oid)]) for oid in order_ids_expected], dtype=np.float64)
    return np.clip(probs, 0.0, 1.0)


def _platt_calibrate_svc_margins(
    val_margins: np.ndarray,
    y_val: np.ndarray,
    test_margins: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Convert LinearSVC margins to calibrated probabilities via 1D logistic scaling on val/train."""
    from sklearn.linear_model import LogisticRegression as SkLogisticRegression

    if len(np.unique(y_val)) < 2:
        val_p = 1.0 / (1.0 + np.exp(-np.clip(val_margins, -30.0, 30.0)))
        test_p = 1.0 / (1.0 + np.exp(-np.clip(test_margins, -30.0, 30.0)))
        return val_p, test_p

    cal = SkLogisticRegression(C=1.0, max_iter=200)
    cal.fit(val_margins.reshape(-1, 1), y_val)
    val_p = cal.predict_proba(val_margins.reshape(-1, 1))[:, 1]
    test_p = cal.predict_proba(test_margins.reshape(-1, 1))[:, 1]
    return np.clip(val_p, 1e-6, 1.0 - 1e-6), np.clip(test_p, 1e-6, 1.0 - 1e-6)


def _tune_xgb_with_optuna(
    *,
    spark_train_xgb: Any,
    val_ids: Sequence[str],
    y_val: np.ndarray,
    pos_weight: float,
    seed: int,
    n_trials: int,
    early_stopping_rounds: int,
    n_workers: int,
    ml: dict[str, Any],
) -> dict[str, Any]:
    """Run Optuna TPE search optimizing validation `ap_low` for SparkXGBClassifier."""
    import optuna
    from evaluate import compute_metrics
    from xgboost.spark import SparkXGBClassifier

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
        clf = SparkXGBClassifier(
            features_col="raw_features",
            label_col="label",
            validation_indicator_col="is_val",
            num_workers=n_workers,
            n_estimators=1000,
            early_stopping_rounds=early_stopping_rounds,
            eval_metric="aucpr",
            random_state=seed,
            use_gpu=False,
            **params,
        )
        model = clf.fit(spark_train_xgb)
        val_pred = model.transform(spark_train_xgb.filter(ml["F"].col("is_val") == True))  # noqa: E712
        y_prob_v = _extract_spark_positive_probs(val_pred, "probability", ml, val_ids)
        return float(compute_metrics(y_val, y_prob_v)["ap_low"])

    study = optuna.create_study(
        direction="maximize",
        sampler=optuna.samplers.TPESampler(seed=seed),
    )
    study.optimize(objective, n_trials=n_trials)
    best = dict(study.best_params)
    mult = float(best.pop("weight_mult", 1.0))
    best["scale_pos_weight"] = round(float(pos_weight * mult), 6)
    return best


def run_single_model_spark(
    *,
    spark: Any,
    work_dir: Path,
    model_name: str,
    train_sdf: Any,
    val_sdf: Any,
    test_sdf: Any,
    train_ids: Sequence[str],
    val_ids: Sequence[str],
    test_ids: Sequence[str],
    y_train: np.ndarray,
    y_val: np.ndarray,
    y_test: np.ndarray,
    pos_weight: float,
    seed: int,
    rf_trees: int,
    rf_max_depth: int,
    rf_max_bins: int,
    xgb_estimators: int,
    xgb_early_stopping: int,
    optuna_trials: int,
    ml: dict[str, Any],
    xgb_workers: int = 1,
    X_train_np: np.ndarray | None = None,
    X_val_np: np.ndarray | None = None,
    X_test_np: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, float, dict[str, Any], str]:
    """Fit one model family on Spark and return `(y_prob_val, y_prob_test, train_sec, hparams, family)`."""
    key = model_name.strip().lower()
    t0 = time.perf_counter()

    if key == "b0":
        pi_train = float(np.mean(y_train))
        y_prob_val = np.full(len(y_val), pi_train, dtype=np.float64)
        y_prob_test = np.full(len(y_test), pi_train, dtype=np.float64)
        return (
            y_prob_val,
            y_prob_test,
            time.perf_counter() - t0,
            {"prevalence_train": round(pi_train, 6)},
            "majority_baseline",
        )

    if key == "b1":
        scaler = ml["StandardScaler"](
            inputCol="raw_features", outputCol="scaled_features", withMean=True, withStd=True
        )
        lr = ml["LogisticRegression"](
            featuresCol="scaled_features",
            labelCol="label",
            weightCol="class_weight",
            maxIter=100,
            regParam=0.01,
            elasticNetParam=0.0,
        )
        fitted = ml["Pipeline"](stages=[scaler, lr]).fit(train_sdf)
        y_prob_val = _extract_spark_positive_probs(fitted.transform(val_sdf), "probability", ml, val_ids)
        y_prob_test = _extract_spark_positive_probs(fitted.transform(test_sdf), "probability", ml, test_ids)
        return (
            y_prob_val,
            y_prob_test,
            time.perf_counter() - t0,
            {"maxIter": 100, "regParam": 0.01, "scaler": "StandardScaler"},
            "logistic_regression_mllib",
        )

    if key == "b2":
        scaler = ml["StandardScaler"](
            inputCol="raw_features", outputCol="scaled_features", withMean=True, withStd=True
        )
        svc = ml["LinearSVC"](
            featuresCol="scaled_features",
            labelCol="label",
            weightCol="class_weight",
            maxIter=100,
            regParam=0.05,
        )
        fitted = ml["Pipeline"](stages=[scaler, svc]).fit(train_sdf)
        train_margins = _extract_raw_margin(fitted.transform(train_sdf), "rawPrediction", ml, len(y_train), expected_ids=train_ids)
        val_margins = _extract_raw_margin(fitted.transform(val_sdf), "rawPrediction", ml, len(y_val), expected_ids=val_ids)
        test_margins = _extract_raw_margin(fitted.transform(test_sdf), "rawPrediction", ml, len(y_test), expected_ids=test_ids)
        # Calibrate Platt curve on train raw margins so val remains untouched for thresholding.
        from sklearn.linear_model import LogisticRegression as SkLogisticRegression

        if len(np.unique(y_train)) == 2 and train_margins.size == len(y_train):
            cal = SkLogisticRegression(C=1.0, max_iter=200)
            cal.fit(train_margins.reshape(-1, 1), y_train)
            y_prob_val = np.clip(cal.predict_proba(val_margins.reshape(-1, 1))[:, 1], 1e-6, 1.0 - 1e-6)
            y_prob_test = np.clip(cal.predict_proba(test_margins.reshape(-1, 1))[:, 1], 1e-6, 1.0 - 1e-6)
        else:
            y_prob_val, y_prob_test = _platt_calibrate_svc_margins(val_margins, y_val, test_margins)
        return (
            y_prob_val,
            y_prob_test,
            time.perf_counter() - t0,
            {"maxIter": 100, "regParam": 0.05, "calibration": "platt_train_margin"},
            "linear_svc_mllib",
        )

    if key == "b2_nb":
        scaler = ml["MinMaxScaler"](inputCol="raw_features", outputCol="scaled_features", min=0.0, max=1.0)
        nb = ml["NaiveBayes"](
            featuresCol="scaled_features",
            labelCol="label",
            weightCol="class_weight",
            smoothing=1.0,
        )
        fitted = ml["Pipeline"](stages=[scaler, nb]).fit(train_sdf)
        y_prob_val = _extract_spark_positive_probs(fitted.transform(val_sdf), "probability", ml, val_ids)
        y_prob_test = _extract_spark_positive_probs(fitted.transform(test_sdf), "probability", ml, test_ids)
        return (
            y_prob_val,
            y_prob_test,
            time.perf_counter() - t0,
            {"smoothing": 1.0, "scaler": "MinMaxScaler"},
            "naive_bayes_mllib",
        )

    if key == "b3":
        gbt = ml["GBTClassifier"](
            featuresCol="raw_features",
            labelCol="label",
            weightCol="class_weight",
            maxIter=50,
            maxDepth=5,
            stepSize=0.1,
            maxBins=rf_max_bins,
            seed=seed,
        )
        model = gbt.fit(train_sdf)
        y_prob_val = _extract_spark_positive_probs(model.transform(val_sdf), "probability", ml, val_ids)
        y_prob_test = _extract_spark_positive_probs(model.transform(test_sdf), "probability", ml, test_ids)
        return (
            y_prob_val,
            y_prob_test,
            time.perf_counter() - t0,
            {"maxIter": 50, "maxDepth": 5, "stepSize": 0.1, "maxBins": rf_max_bins},
            "gbt_mllib",
        )

    if key == "rf":
        rf = ml["RandomForestClassifier"](
            featuresCol="raw_features",
            labelCol="label",
            weightCol="class_weight",
            numTrees=rf_trees,
            maxDepth=rf_max_depth,
            featureSubsetStrategy="sqrt",
            minInstancesPerNode=5,
            maxBins=rf_max_bins,
            subsamplingRate=1.0,
            seed=seed,
        )
        model = rf.fit(train_sdf)
        y_prob_val = _extract_spark_positive_probs(model.transform(val_sdf), "probability", ml, val_ids)
        y_prob_test = _extract_spark_positive_probs(model.transform(test_sdf), "probability", ml, test_ids)
        return (
            y_prob_val,
            y_prob_test,
            time.perf_counter() - t0,
            {
                "numTrees": rf_trees,
                "maxDepth": rf_max_depth,
                "featureSubsetStrategy": "sqrt",
                "minInstancesPerNode": 5,
                "maxBins": rf_max_bins,
                "subsamplingRate": 1.0,
            },
            "random_forest_mllib",
        )

    if key == "xgb":
        from xgboost.spark import SparkXGBClassifier

        supports_profile = "profile" in inspect.signature(train_sdf.mapInPandas).parameters
        fallback_reason: str | None = None

        if supports_profile and sys.version_info < (3, 14):
            try:
                xgb_train_df = train_sdf.withColumn("is_val", ml["F"].lit(False)).unionByName(
                    val_sdf.withColumn("is_val", ml["F"].lit(True))
                )
                best_params: dict[str, Any] = {
                    "max_depth": 6,
                    "learning_rate": 0.05,
                    "subsample": 0.8,
                    "colsample_bytree": 0.8,
                    "min_child_weight": 1,
                    "reg_lambda": 1.0,
                    "scale_pos_weight": round(float(pos_weight), 6),
                }
                if optuna_trials > 0:
                    best_params = _tune_xgb_with_optuna(
                        spark_train_xgb=xgb_train_df,
                        val_ids=val_ids,
                        y_val=y_val,
                        pos_weight=pos_weight,
                        seed=seed,
                        n_trials=optuna_trials,
                        early_stopping_rounds=xgb_early_stopping,
                        n_workers=xgb_workers,
                        ml=ml,
                    )

                xgb = SparkXGBClassifier(
                    features_col="raw_features",
                    label_col="label",
                    validation_indicator_col="is_val",
                    num_workers=xgb_workers,
                    n_estimators=xgb_estimators,
                    early_stopping_rounds=xgb_early_stopping,
                    eval_metric="aucpr",
                    random_state=seed,
                    use_gpu=False,
                    **best_params,
                )
                model = xgb.fit(xgb_train_df)
                y_prob_val = _extract_spark_positive_probs(
                    model.transform(val_sdf), "probability", ml, val_ids
                )
                y_prob_test = _extract_spark_positive_probs(
                    model.transform(test_sdf), "probability", ml, test_ids
                )
                hparams = {
                    "n_estimators": xgb_estimators,
                    "early_stopping_rounds": xgb_early_stopping,
                    "eval_metric": "aucpr",
                    "optuna_trials": optuna_trials,
                    **best_params,
                }
                return y_prob_val, y_prob_test, time.perf_counter() - t0, hparams, "xgboost_spark"
            except (TypeError, pickle.PicklingError) as exc:
                fallback_reason = str(exc)
        else:
            fallback_reason = (
                f"SparkXGBClassifier skipped on PySpark {spark.version} / Python "
                f"{sys.version_info.major}.{sys.version_info.minor} "
                f"(mapInPandas profile={supports_profile}); using local XGBClassifier over Spark-preprocessed matrices."
            )

        if X_train_np is None or X_val_np is None or X_test_np is None:
            raise RuntimeError(
                f"SparkXGBClassifier unsupported ({fallback_reason}) and numpy fallback matrices were not supplied."
            )
        clf, hparams = fit_local_xgb_classifier(
            X_train_np,
            y_train,
            X_val_np,
            y_val,
            pos_weight=pos_weight,
            seed=seed,
            n_estimators=xgb_estimators,
            early_stopping_rounds=xgb_early_stopping,
            optuna_trials=optuna_trials,
        )
        hparams["spark_xgb_fallback_reason"] = fallback_reason
        y_prob_val = np.asarray(clf.predict_proba(X_val_np)[:, 1], dtype=np.float64)
        y_prob_test = np.asarray(clf.predict_proba(X_test_np)[:, 1], dtype=np.float64)
        return (
            y_prob_val,
            y_prob_test,
            time.perf_counter() - t0,
            hparams,
            "xgboost_local_spark_fallback",
        )

    raise ValueError(f"Unsupported model {model_name!r}; choose from {ALL_MODELS} or 'b2_nb'.")


def _extract_raw_margin(
    pred_df: Any,
    col_name: str,
    ml: dict[str, Any],
    expected_len: int,
    expected_ids: Sequence[str] | None,
) -> np.ndarray:
    arr_col = ml["vector_to_array"](ml["F"].col(col_name))
    pdf = pred_df.select("order_id", arr_col.getItem(1).alias("_margin")).toPandas()
    if expected_ids is None:
        arr = pdf["_margin"].to_numpy(dtype=np.float64)
        if len(arr) != expected_len:
            raise RuntimeError(f"Expected {expected_len} margins, got {len(arr)}.")
        return arr
    mapping = dict(zip(pdf["order_id"].astype(str), pdf["_margin"].astype(float)))
    if len(expected_ids) != expected_len:
        raise RuntimeError(f"Expected {expected_len} order IDs, got {len(expected_ids)}.")
    return np.array([float(mapping[str(oid)]) for oid in expected_ids], dtype=np.float64)


def _compute_paired_comparison(
    context: str,
    run_a: dict[str, Any],
    run_b: dict[str, Any],
) -> dict[str, Any] | None:
    """Run paired bootstrap CI and McNemar test on common test `order_id`s."""
    ids_a = {str(oid): idx for idx, oid in enumerate(run_a["test_ids"])}
    common_b_indices: list[int] = []
    common_a_indices: list[int] = []
    for idx_b, oid in enumerate(run_b["test_ids"]):
        idx_a = ids_a.get(str(oid))
        if idx_a is not None:
            common_a_indices.append(idx_a)
            common_b_indices.append(idx_b)
    if len(common_a_indices) < 2:
        return None

    y_true = run_a["y_test"][common_a_indices]
    p_a = run_a["y_prob_test"][common_a_indices]
    p_b = run_b["y_prob_test"][common_b_indices]
    th_a = float(run_a["threshold"])
    th_b = float(run_b["threshold"])
    if len(np.unique(y_true)) < 2:
        return None

    ci_ap = bootstrap_diff_ci(y_true, p_a, p_b, metric="ap_low")
    ci_f1 = bootstrap_diff_ci(
        y_true,
        p_a,
        p_b,
        metric="f1_low",
        threshold_a=th_a,
        threshold_b=th_b,
    )
    mc = mcnemar_test(
        y_true,
        (p_a >= th_a).astype(int),
        (p_b >= th_b).astype(int),
    )
    return {
        "context": context,
        "model_a": run_a["run_id"],
        "model_b": run_b["run_id"],
        "n_common_test": int(len(y_true)),
        "bootstrap_ap_low": ci_ap,
        "bootstrap_f1_low": ci_f1,
        "mcnemar": mc,
    }


def run_experiments_spark(
    *,
    models: Sequence[str] = ALL_MODELS,
    scenarios: Sequence[str] = ("A", "B"),
    targets: Sequence[str] = ("M0",),
    variants: Sequence[str] = ("clean",),
    split_mode: str = "stratified",
    ablation_drop: str | None = None,
    seeds: Sequence[int] = (42,),
    rf_trees: int = 200,
    rf_max_depth: int = 12,
    rf_max_bins: int = 64,
    xgb_estimators: int = 1000,
    xgb_early_stopping: int = 50,
    optuna_trials: int = 0,
    spark_output_dir: Path = DEFAULT_SPARK_OUTPUT_DIR,
    splits_path: Path = DEFAULT_SPLITS_PATH,
    output_dir: Path = DEFAULT_ML_OUTPUT_DIR,
    mongo_uri: str | None = None,
    mongo_db: str | None = None,
    write_mongo: bool = False,
    append: bool = False,
    data_version: str = "1",
    dry_run: bool = False,
    feature_df_override: pd.DataFrame | None = None,
    splits_df_override: pd.DataFrame | None = None,
    spark_session_override: Any | None = None,
    xgb_workers: int = 1,
) -> dict[str, Any]:
    """Execute full Spark ML training/evaluation matrix or return dry-run plan."""
    planned_runs: list[dict[str, Any]] = []
    for variant in variants:
        for target in targets:
            for scenario in scenarios:
                for model_name in models:
                    model_seeds = list(seeds) if model_name.lower() in {"rf", "b3", "xgb"} else [int(seeds[0])]
                    for seed in model_seeds:
                        planned_runs.append(
                            {
                                "variant": variant,
                                "target": target,
                                "scenario": scenario,
                                "split_mode": split_mode,
                                "ablation_drop": ablation_drop,
                                "model_name": model_name.lower(),
                                "seed": int(seed),
                            }
                        )

    if dry_run:
        return {
            "dry_run": True,
            "planned_run_count": len(planned_runs),
            "planned_runs": planned_runs,
        }

    source_metadata = None
    has_in_memory_overrides = feature_df_override is not None or splits_df_override is not None
    if has_in_memory_overrides:
        if write_mongo:
            raise ValueError("Synthetic in-memory overrides cannot be written as Olist research results.")
    else:
        active_mongo_uri = mongo_uri or os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
        active_database = mongo_db or os.getenv("MONGO_DATABASE", "olist")
        source_metadata = _resolve_training_source_metadata(
            active_mongo_uri,
            active_database,
            spark_output_dir,
            splits_path,
        )

    ml = _lazy_import_pyspark_ml()
    own_spark = spark_session_override is None
    if own_spark:
        spark_session_mod = importlib.import_module("02_spark.spark_session")
        spark = spark_session_mod.create_spark_session(app_name="olist-ml-experiments")
    else:
        spark = spark_session_override

    experiments: list[dict[str, Any]] = []
    prediction_frames: list[pd.DataFrame] = []
    prob_registry: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        with tempfile.TemporaryDirectory(prefix="olist_spark_ml_") as tmp_dir_str:
            work_dir = Path(tmp_dir_str)
            for variant in variants:
                for target in targets:
                    for scenario in scenarios:
                        train_df, val_df, test_df, ds_info = load_joined_dataset(
                            variant=variant,
                            target=target,
                            scenario=scenario,
                            split_mode=split_mode,
                            spark_output_dir=spark_output_dir,
                            splits_path=splits_path,
                            feature_df=feature_df_override,
                            splits_df=splits_df_override,
                        )
                        target_col = ds_info["target_col"]
                        preprocess_path = (
                            output_dir
                            / "preprocess"
                            / f"preprocess_{variant}_{target}_{scenario}_{split_mode}.json"
                        )
                        artifacts = fit_variant_preprocess_artifacts(
                            train_df, variant=variant, output_path=preprocess_path
                        )
                        feature_names = resolve_feature_names(
                            artifacts, scenario=scenario, ablation_drop=ablation_drop
                        )
                        assert_no_leakage(feature_names, scenario)

                        X_train = transform_dataframe(train_df, artifacts, scenario=scenario)
                        X_val = transform_dataframe(val_df, artifacts, scenario=scenario)
                        X_test = transform_dataframe(test_df, artifacts, scenario=scenario)
                        assert isinstance(X_train, pd.DataFrame)
                        assert isinstance(X_val, pd.DataFrame)
                        assert isinstance(X_test, pd.DataFrame)

                        y_train = train_df[target_col].to_numpy(dtype=np.int64)
                        y_val = val_df[target_col].to_numpy(dtype=np.int64)
                        y_test = test_df[target_col].to_numpy(dtype=np.int64)
                        train_ids = train_df["order_id"].astype(str).tolist()
                        val_ids = val_df["order_id"].astype(str).tolist()
                        test_ids = test_df["order_id"].astype(str).tolist()
                        pos_weight = compute_class_weight_ratio(y_train)

                        combo_prefix = f"{variant}_{target}_{scenario}_{split_mode}"
                        train_sdf = _assemble_spark_matrix(
                            spark, work_dir, f"{combo_prefix}_train", X_train, y_train,
                            train_ids, feature_names, pos_weight, ml
                        )
                        val_sdf = _assemble_spark_matrix(
                            spark, work_dir, f"{combo_prefix}_val", X_val, y_val,
                            val_ids, feature_names, pos_weight, ml
                        )
                        test_sdf = _assemble_spark_matrix(
                            spark, work_dir, f"{combo_prefix}_test", X_test, y_test,
                            test_ids, feature_names, pos_weight, ml
                        )

                        combo_models = [
                            (m, s)
                            for m in models
                            for s in (list(seeds) if m.lower() in {"rf", "b3", "xgb"} else [int(seeds[0])])
                        ]
                        for model_name, seed in combo_models:
                            run_id = (
                                f"{model_name.lower()}_{variant}_{target}_{scenario}_{split_mode}_s{seed}"
                                + (f"_no_{ablation_drop}" if ablation_drop else "")
                            )
                            y_prob_val, y_prob_test, elapsed, hparams, family = run_single_model_spark(
                                spark=spark,
                                work_dir=work_dir,
                                model_name=model_name,
                                train_sdf=train_sdf,
                                val_sdf=val_sdf,
                                test_sdf=test_sdf,
                                train_ids=train_ids,
                                val_ids=val_ids,
                                test_ids=test_ids,
                                y_train=y_train,
                                y_val=y_val,
                                y_test=y_test,
                                pos_weight=pos_weight,
                                seed=seed,
                                rf_trees=rf_trees,
                                rf_max_depth=rf_max_depth,
                                rf_max_bins=rf_max_bins,
                                xgb_estimators=xgb_estimators,
                                xgb_early_stopping=xgb_early_stopping,
                                optuna_trials=optuna_trials,
                                ml=ml,
                                xgb_workers=xgb_workers,
                                X_train_np=X_train[feature_names].to_numpy(dtype=np.float64),
                                X_val_np=X_val[feature_names].to_numpy(dtype=np.float64),
                                X_test_np=X_test[feature_names].to_numpy(dtype=np.float64),
                            )
                            rec, threshold = evaluate_and_package_run(
                                run_id=run_id,
                                model_name=model_name.lower(),
                                model_family=family,
                                scenario=scenario.upper(),
                                target=target.upper(),
                                variant=variant.lower(),
                                split_mode=split_mode,
                                seed=seed,
                                y_val=y_val,
                                y_prob_val=y_prob_val,
                                y_test=y_test,
                                y_prob_test=y_prob_test,
                                train_seconds=elapsed,
                                hyperparameters=hparams,
                                feature_count=len(feature_names),
                                n_train=len(y_train),
                                pos_weight=pos_weight,
                                ablation_drop=ablation_drop,
                                data_version=data_version,
                            )
                            experiments.append(rec)

                            y_pred_test = (y_prob_test >= threshold).astype(int)
                            prediction_frames.append(
                                pd.DataFrame(
                                    {
                                        "order_id": test_ids,
                                        "run_id": run_id,
                                        "model_name": model_name.lower(),
                                        "split": "test",
                                        "target": target.upper(),
                                        "scenario": scenario.upper(),
                                        "variant": variant.lower(),
                                        "y_true": y_test,
                                        "risk_score": np.round(y_prob_test, 6),
                                        "y_pred": y_pred_test,
                                        "alert": y_pred_test.astype(bool),
                                        "threshold": threshold,
                                    }
                                )
                            )
                            prob_registry.setdefault(
                                (variant.lower(), target.upper(), scenario.upper(), split_mode), []
                            ).append(
                                {
                                    "run_id": run_id,
                                    "model_name": model_name.lower(),
                                    "seed": int(seed),
                                    "test_ids": test_ids,
                                    "y_test": y_test,
                                    "y_prob_test": y_prob_test,
                                    "threshold": threshold,
                                }
                            )
    finally:
        if own_spark:
            spark.stop()

    pairwise_tests: list[dict[str, Any]] = []
    for combo_key, items in prob_registry.items():
        if len(items) < 2:
            continue
        sorted_items = sorted(items, key=lambda x: (x["model_name"], x["seed"]))
        by_name = {it["model_name"]: it for it in sorted_items}
        for name_a, name_b in (("rf", "xgb"), ("b1", "rf"), ("b1", "xgb")):
            if name_a in by_name and name_b in by_name:
                comp = _compute_paired_comparison("_".join(combo_key), by_name[name_a], by_name[name_b])
                if comp is not None:
                    pairwise_tests.append(comp)

    # E2 Raw vs Clean paired comparison on common test order IDs
    raw_keys = [k for k in prob_registry if k[0] == "raw"]
    for raw_k in raw_keys:
        clean_k = ("clean", raw_k[1], raw_k[2], raw_k[3])
        if clean_k not in prob_registry:
            continue
        raw_by_model = {(it["model_name"], it["seed"]): it for it in prob_registry[raw_k]}
        clean_by_model = {(it["model_name"], it["seed"]): it for it in prob_registry[clean_k]}
        for m_key, raw_item in sorted(raw_by_model.items()):
            if m_key in clean_by_model:
                comp = _compute_paired_comparison(
                    f"e2_raw_vs_clean_{raw_k[1]}_{raw_k[2]}_{raw_k[3]}_{m_key[0]}",
                    raw_item,
                    clean_by_model[m_key],
                )
                if comp is not None:
                    pairwise_tests.append(comp)

    if source_metadata is not None:
        active_mongo_uri = mongo_uri or os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
        active_database = mongo_db or os.getenv("MONGO_DATABASE", "olist")
        confirmed_metadata = _resolve_training_source_metadata(
            active_mongo_uri,
            active_database,
            spark_output_dir,
            splits_path,
        )
        if confirmed_metadata != source_metadata:
            raise RuntimeError("Approved feature or split generation changed during training; outputs were not written.")
        for record in experiments:
            variant = str(record.get("variant", "")).lower()
            feature_run_id = source_metadata["feature_run_ids"].get(variant)
            if not feature_run_id:
                raise RuntimeError(f"No active feature generation is registered for {variant!r}.")
            record.update({
                "source_lineage": source_metadata["source_lineage"],
                "feature_run_id": feature_run_id,
                "repair_run_id": source_metadata["repair_run_id"],
            })

    paths = write_experiment_outputs(
        output_dir=output_dir,
        experiments=experiments,
        predictions_frames=prediction_frames,
        pairwise_tests=pairwise_tests,
        write_mongo=write_mongo,
        append=append,
        mongo_uri=mongo_uri,
        mongo_db=mongo_db,
        source_metadata=source_metadata,
    )
    return {
        "dry_run": False,
        "run_count": len(experiments),
        "experiments": experiments,
        "pairwise_comparisons": pairwise_tests,
        "paths": paths,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Spark MLlib & SparkXGBClassifier experiments (E1-E7) without serving leakage."
    )
    parser.add_argument(
        "--models",
        default="b0,b1,b2,b3,rf,xgb",
        help="Comma-separated model list: b0,b1,b2,b2_nb,b3,rf,xgb",
    )
    parser.add_argument("--scenarios", default="A,B", help="Comma-separated scenarios: A,B")
    parser.add_argument("--targets", default="M0", help="Comma-separated labels: M0,M1")
    parser.add_argument("--variants", default="clean", help="Comma-separated variants: clean,raw")
    parser.add_argument(
        "--split-mode",
        choices=("stratified", "temporal"),
        default="stratified",
        help="Split mode: 70/15/15 stratified (default) or E5 temporal.",
    )
    parser.add_argument(
        "--ablation",
        choices=tuple(sorted(ABLATION_GROUPS)),
        default=None,
        help="Optional E3 feature-group ablation to exclude.",
    )
    parser.add_argument("--seeds", default="42", help="Comma-separated random seeds (e.g. 42,43,44,45,46)")
    parser.add_argument("--rf-trees", type=int, default=200)
    parser.add_argument("--rf-max-depth", type=int, default=12)
    parser.add_argument("--rf-max-bins", type=int, default=64)
    parser.add_argument("--xgb-estimators", type=int, default=1000)
    parser.add_argument("--xgb-early-stopping", type=int, default=50)
    parser.add_argument("--xgb-workers", type=int, default=1)
    parser.add_argument("--optuna-trials", type=int, default=0, help="Optuna HPO trials for XGBoost (0 = defaults)")
    parser.add_argument("--spark-output-dir", type=Path, default=DEFAULT_SPARK_OUTPUT_DIR)
    parser.add_argument("--splits-path", type=Path, default=DEFAULT_SPLITS_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_ML_OUTPUT_DIR)
    parser.add_argument("--mongo-uri", default=None)
    parser.add_argument("--database", default=None)
    parser.add_argument("--data-version", default="1")
    parser.add_argument("--write-mongo", action="store_true")
    parser.add_argument(
        "--append",
        action="store_true",
        help="Merge/upsert new runs with existing experiment_results instead of overwriting.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate configuration and print experiment plan without fitting models.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    scenarios = [s.strip().upper() for s in args.scenarios.split(",") if s.strip()]
    targets = [t.strip().upper() for t in args.targets.split(",") if t.strip()]
    variants = [v.strip().lower() for v in args.variants.split(",") if v.strip()]
    seeds = [int(s.strip()) for s in args.seeds.split(",") if s.strip()]

    result = run_experiments_spark(
        models=models,
        scenarios=scenarios,
        targets=targets,
        variants=variants,
        split_mode=args.split_mode,
        ablation_drop=args.ablation,
        seeds=seeds,
        rf_trees=args.rf_trees,
        rf_max_depth=args.rf_max_depth,
        rf_max_bins=args.rf_max_bins,
        xgb_estimators=args.xgb_estimators,
        xgb_early_stopping=args.xgb_early_stopping,
        optuna_trials=args.optuna_trials,
        spark_output_dir=args.spark_output_dir,
        splits_path=args.splits_path,
        output_dir=args.output_dir,
        mongo_uri=args.mongo_uri,
        mongo_db=args.database,
        write_mongo=args.write_mongo,
        append=args.append,
        data_version=args.data_version,
        dry_run=args.dry_run,
        xgb_workers=args.xgb_workers,
    )
    if result["dry_run"]:
        print(f"Dry-run experiment plan ({result['planned_run_count']} runs):")
        for item in result["planned_runs"]:
            print(f"  - {item}")
        return

    print(f"Completed {result['run_count']} Spark experiment runs -> {result['paths']}")


if __name__ == "__main__":
    main()
