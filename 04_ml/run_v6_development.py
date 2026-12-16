"""Run the V6 A_core ranking and calibration pipeline on development only."""

from __future__ import annotations

import argparse
from hashlib import sha256
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from audit_v6 import ROOT
from evaluate import compute_metrics
from preflight_v6 import write_json
from v6_development_protocol import prepare_development
from v6_exposure import sha_file

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from features.calibration import apply_platt_array, fit_platt_calibration
from features.contract import validate_feature_contract
from features.transform import FeatureTransformer

SEED = 42
TOP_K = 0.05
ZIP_MIN_TRAIN_ORDERS = 25
LR_WEIGHTS = (None, "balanced")
RF_DEPTHS = (8, 12)
XGB_DEPTHS = (3, 5)
XGB_WEIGHT_MODES = ("unit", "negative_to_positive_train")
XGB_SETTINGS = {"eta": 0.05, "subsample": 0.85, "colsample_bytree": 0.85, "lambda": 2,
                "tree_method": "hist", "objective": "binary:logistic", "nthread": 2,
                "disable_default_eval_metric": True, "seed": SEED}
XGB_ROUNDS = 500
XGB_PATIENCE = 30
GBT_SETTINGS = {"maxIter": 40, "maxDepth": 3, "seed": SEED}
EVAL_SPLITS = ("val_tune", "val_calibrate")


def fit_preprocess(train: pd.DataFrame, predictors: list[str]) -> dict:
    validate_feature_contract(predictors, "A")
    categorical = ("customer_state", "customer_zip_prefix")
    numeric = [name for name in predictors if name not in categorical]
    vocabularies = {}
    for name in categorical:
        counts = train[name].dropna().value_counts()
        minimum = ZIP_MIN_TRAIN_ORDERS if name == "customer_zip_prefix" else 1
        vocabularies[name] = [*sorted(counts[counts.ge(minimum)].index.tolist()), "other"]
    medians = {name: float(train[name].median()) for name in numeric}
    if not all(math.isfinite(value) for value in medians.values()):
        raise ValueError("A numeric predictor has no finite train median.")
    names = numeric + [f"{column}__{token}" for column, vocabulary in vocabularies.items() for token in vocabulary]
    return {
        "scenario_a_features": names, "scenario_a_numeric_features": numeric, "has_scenario_b": False,
        "categorical_features": list(categorical), "categorical_vocabularies": vocabularies, "other_label": "other",
        "numeric_medians": medians, "quantile_bounds": {}, "fitted_on": "train",
    }


def spark_gbt(frames, matrices):
    spark_image = os.environ.get("V6_SPARK_GBT_DOCKER_IMAGE")
    if spark_image:
        return spark_gbt_in_container(frames, matrices, spark_image)

    from pyspark.ml.classification import GBTClassifier
    from pyspark.ml.functions import array_to_vector, vector_to_array
    from pyspark.sql import SparkSession, functions as F

    spark = (SparkSession.builder.master("local[2]").appName("olist-v6-development-gbt")
             .config("spark.ui.enabled", "false").config("spark.sql.shuffle.partitions", "2")
             .config("spark.driver.host", "127.0.0.1").getOrCreate())
    try:
        with TemporaryDirectory(prefix="olist-v6-gbt-") as tmp:
            path = Path(tmp) / "development.parquet"
            pd.concat([
                frame[["order_id", "split", "label_main"]].assign(vector=matrices[split].tolist())
                for split, frame in frames.items()
            ]).to_parquet(path, index=False)
            source = (spark.read.parquet(str(path)).withColumn("features", array_to_vector("vector"))
                      .withColumn("label", F.col("label_main").cast("double")))
            model = GBTClassifier(**GBT_SETTINGS).fit(source.where(F.col("split") == "train"))
            raw = model.transform(source.where(F.col("split") != "train")).select(
                "order_id", vector_to_array("probability")[1].alias("score"),
            ).collect()
        score_by_order = {row.order_id: row.score for row in raw}
        scores = {name: frames[name]["order_id"].map(score_by_order).to_numpy(dtype=float) for name in EVAL_SPLITS}
        return scores, spark.version
    finally:
        spark.stop()


def spark_gbt_in_container(frames, matrices, image: str):
    """Run only Spark GBT in an offline PySpark image when the host lacks a JVM."""
    with TemporaryDirectory(prefix="olist-v6-spark-gbt-", dir="/private/tmp") as tmp:
        io_dir = Path(tmp)
        source = io_dir / "development.jsonl"
        target = io_dir / "scores.json"
        with source.open("w", encoding="utf-8") as stream:
            for split, frame in frames.items():
                for order_id, label, vector in zip(
                    frame["order_id"].astype(str), frame["label_main"], matrices[split],
                ):
                    stream.write(json.dumps({
                        "order_id": order_id,
                        "split": split,
                        "label_main": int(label),
                        "vector": vector.astype(float).tolist(),
                    }, separators=(",", ":"), allow_nan=False) + "\n")
        root = Path(__file__).resolve().parents[1]
        worker = root / "04_ml/v6_spark_gbt_worker.py"
        command = [
            "docker", "run", "--network", "none", "--rm",
            "-e", "SPARK_LOCAL_HOSTNAME=localhost", "-e", "SPARK_LOCAL_IP=127.0.0.1",
            "-v", f"{root}:/workspace:ro", "-v", f"{io_dir}:/io",
            "-w", "/workspace/04_ml", "--entrypoint", "python", image,
            "/workspace/04_ml/v6_spark_gbt_worker.py",
            "--input", "/io/development.jsonl", "--output", "/io/scores.json",
        ]
        subprocess.run(command, check=True, text=True)
        result = json.loads(target.read_text(encoding="utf-8"))
        scores = {
            split: frame["order_id"].astype(str).map(result["scores_by_order"][split]).to_numpy(dtype=float)
            for split, frame in frames.items() if split in EVAL_SPLITS
        }
        if any(not np.isfinite(values).all() for values in scores.values()):
            raise ValueError("Container Spark GBT returned missing or non-finite development scores.")
        return scores, result["spark_version"]


def fit_models(frames, matrices, labels, feature_names):
    logs, winners = [], {}

    def record(name, parameters, scores, model=None):
        ap = float(average_precision_score(labels["val_tune"], scores["val_tune"]))
        logs.append({"model": name, "parameters": parameters, "val_tune_ap": ap})
        if name not in winners or ap > winners[name]["val_tune_ap"]:
            winners[name] = {**logs[-1], "scores": scores, "estimator": model}

    prior = float(labels["train"].mean())
    record("constant", {"train_prior": prior}, {name: np.full(len(frames[name]), prior) for name in EVAL_SPLITS})
    for weights in LR_WEIGHTS:
        params = {"class_weight": weights, "max_iter": 700, "random_state": SEED}
        model = make_pipeline(StandardScaler(with_mean=False), LogisticRegression(**params))
        model.fit(matrices["train"], labels["train"])
        record("logistic", params, {name: model.predict_proba(matrices[name])[:, 1] for name in EVAL_SPLITS})
    for depth in RF_DEPTHS:
        params = {"max_depth": depth, "n_estimators": 160, "min_samples_leaf": 15,
                  "class_weight": "balanced_subsample", "random_state": SEED, "n_jobs": 2}
        model = RandomForestClassifier(**params).fit(matrices["train"], labels["train"])
        record("random_forest", params, {name: model.predict_proba(matrices[name])[:, 1] for name in EVAL_SPLITS})

    data = {name: xgb.DMatrix(x, label=labels[name], feature_names=feature_names, nthread=2) for name, x in matrices.items()}
    positives = labels["train"].sum()
    weights = {"unit": 1.0, "negative_to_positive_train": float((len(labels["train"]) - positives) / positives)}

    def average_precision(prediction, matrix):
        return "ap_low", float(average_precision_score(matrix.get_label(), prediction))

    for depth in XGB_DEPTHS:
        for mode in XGB_WEIGHT_MODES:
            params = {**XGB_SETTINGS, "max_depth": depth, "scale_pos_weight": weights[mode]}
            booster = xgb.train(params, data["train"], num_boost_round=XGB_ROUNDS,
                                evals=[(data["val_tune"], "val_tune")], custom_metric=average_precision,
                                callbacks=[xgb.callback.EarlyStopping(rounds=XGB_PATIENCE, maximize=True, save_best=True)],
                                verbose_eval=False)
            record("xgboost", {**params, "weight_mode": mode, "tree_rounds": booster.num_boosted_rounds()},
                   {name: booster.predict(data[name]) for name in EVAL_SPLITS}, booster)
    gbt_scores, spark_version = spark_gbt(frames, matrices)
    record("spark_gbt", {**GBT_SETTINGS, "spark_version": spark_version}, gbt_scores)
    return winners, logs


def top_k(scores, labels, order_ids) -> dict:
    k = math.ceil(len(scores) * TOP_K)
    positions = np.lexsort((order_ids, -scores))[:k]
    caught = int(labels[positions].sum())
    return {"k": k, "precision_at_5pct": caught / k, "recall_at_5pct": caught / int(labels.sum())}


def result_tables(winners, frames, labels):
    rows, predictions, calibration = [], [], {}
    for name, model in winners.items():
        val = model["scores"]["val_calibrate"]
        platt = fit_platt_calibration(labels["val_calibrate"], val) if np.ptp(val) > 0 else None
        if platt:
            platt["fitted_on"] = "val_calibrate"
        p_cal = apply_platt_array(val, platt)
        threshold = float(np.sort(p_cal)[-math.ceil(len(val) * TOP_K)])
        calibration[name] = {"threshold": threshold, "calibration": platt,
                             "threshold_basis": "5% ranking boundary on val_calibrate, ties can exceed 5%"}
        for split in EVAL_SPLITS:
            raw = model["scores"][split]
            y = labels[split]
            score = raw if split == "val_tune" else p_cal
            ids = frames[split]["order_id"].to_numpy(dtype=str)
            raw_metrics = compute_metrics(y, raw)
            row = {
                "model": name, "split": split, "n_orders": len(raw), "n_positive": int(y.sum()),
                "prevalence": float(y.mean()), "ap_raw": raw_metrics["ap_low"], "roc_auc_raw": raw_metrics["roc_auc"],
                **top_k(score, y, ids),
            }
            if split == "val_calibrate":
                fitted = compute_metrics(y, score, threshold)
                row.update({
                    "ap_calibrated": fitted["ap_low"], "brier_raw": raw_metrics["brier"],
                    "brier_calibrated": fitted["brier"], "log_loss_raw": float(log_loss(y, raw)),
                    "log_loss_calibrated": float(log_loss(y, score)), "threshold": threshold,
                    "fraction_at_or_above_threshold": float(np.mean(score >= threshold)),
                    "f1_at_threshold": fitted["f1_low"], "platt_fitted": platt is not None,
                })
            rows.append(row)
            predictions.append(pd.DataFrame({"model": name, "split": split, "order_id": ids, "y_main": y,
                                             "raw_score": raw, "calibrated_score": score if split == "val_calibrate" else None}))
    return pd.DataFrame(rows), pd.concat(predictions, ignore_index=True), calibration


def save_bundle(out, protocol_digest, parameters, booster, preprocess, calibration, train, cal_frame, matrix, raw,
                source_lineage):
    bundle = out / "xgb_bundle"
    bundle.mkdir()
    booster.save_model(bundle / "model.json")
    write_json(bundle / "preprocess.json", preprocess)
    write_json(bundle / "threshold.json", calibration)
    write_json(bundle / "metadata.json", {
        "model_id": "v6_a_core_dev_" + protocol_digest[:12], "model_family": "xgboost", "scenario": "A",
        "feature_tier": "A_core", "feature_version": "A_CORE_CHECKOUT_V1", "target": "Y_main",
        "evidence": "DEVELOPMENT_ONLY", "data_version": "v6_g0_development", "protocol_manifest_sha256": protocol_digest,
        "source_lineage": source_lineage,
        "time_policy": "preserve_source_calendar_naive", "hyperparameters": parameters,
        "commerce_ranges": {name: [float(train[name].min()), float(train[name].max())]
                            for name in preprocess["scenario_a_numeric_features"]},
    })

    positions = np.linspace(0, len(cal_frame) - 1, min(len(cal_frame), 1000), dtype=int)
    encoder = FeatureTransformer.from_json(bundle / "preprocess.json")
    values = encoder.transform_batch(cal_frame.iloc[positions].to_dict("records"))
    np.testing.assert_array_equal(matrix[positions], values)
    restored = xgb.Booster(model_file=bundle / "model.json")
    replay = restored.predict(xgb.DMatrix(values, feature_names=encoder.feature_names, nthread=2))
    np.testing.assert_array_equal(raw[positions], replay)
    restored_calibration = json.loads((bundle / "threshold.json").read_text(encoding="utf-8"))
    np.testing.assert_array_equal(apply_platt_array(replay, restored_calibration["calibration"]),
                                  apply_platt_array(raw[positions], calibration["calibration"]))
    files = {path.name: sha_file(path) for path in sorted(bundle.iterdir())}
    digest = sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"bundle_sha256": digest, "files_sha256": files, "development_round_trip_rows": len(positions),
            "development_round_trip_exact": True, "serving_parity_status": "NOT_EVALUATED"}


def run(g0: Path, source: Path, out: Path):
    if out.exists():
        raise FileExistsError(f"Use a fresh output directory: {out}")
    data, weekly, protocol = prepare_development(g0, source)
    if not protocol.get("source_lineage"):
        raise ValueError("G0 has no approved source lineage; regenerate it from an approved source manifest.")
    out.mkdir(parents=True, exist_ok=False)
    protocol["model_selection"] = "AP_low on val_tune; first configuration wins exact ties"
    protocol["training_budget"] = {"logistic_weights": LR_WEIGHTS, "rf_depths": RF_DEPTHS,
                                   "xgb_depths": XGB_DEPTHS, "xgb_weight_modes": XGB_WEIGHT_MODES,
                                   "xgb_rounds": XGB_ROUNDS, "xgb_early_stopping_rounds": XGB_PATIENCE,
                                   "spark_gbt": GBT_SETTINGS}
    protocol["fit_preprocessing_on"] = "train only; numeric median and ZIP levels with at least 25 train orders"
    protocol["calibration_policy"] = "Platt on val_calibrate; identity on constant scores or degenerate fit"
    protocol["threshold_rule"] = "Score of the order at the 5% boundary on val_calibrate"
    protocol["ranking_policy"] = "ceil(5% × n_labeled), score descending then order_id ascending"
    protocol["seed"] = SEED
    protocol["environment"] = {name: version(name) for name in ("numpy", "pandas", "scikit-learn", "xgboost", "pyspark")}
    protocol["spark_gbt_runtime_image"] = os.environ.get("V6_SPARK_GBT_DOCKER_IMAGE")
    protocol["code_sha256"] = {name: sha_file(ROOT / name) for name in (
        "04_ml/run_v6_development.py", "04_ml/v6_development_protocol.py", "features/transform.py", "features/calibration.py",
        "04_ml/v6_spark_gbt_worker.py",
    )}
    write_json(out / "protocol_manifest.json", protocol)
    weekly.to_csv(out / "source_timestamp_coverage.csv", index=False)
    frames = {name: data.loc[data["split"].eq(name)].reset_index(drop=True) for name in ("train", *EVAL_SPLITS)}
    labels = {name: frame["label_main"].to_numpy(dtype=int) for name, frame in frames.items()}
    preprocess = fit_preprocess(frames["train"], protocol["predictors"])
    encoder = FeatureTransformer(preprocess)
    matrices = {name: encoder.transform_batch(frame[protocol["predictors"]].to_dict("records"))
                for name, frame in frames.items()}
    winners, trials = fit_models(frames, matrices, labels, encoder.feature_names)
    metrics, predictions, calibration = result_tables(winners, frames, labels)
    metrics.to_csv(out / "development_metrics.csv", index=False)
    predictions.to_parquet(out / "development_predictions.parquet", index=False)
    write_json(out / "development_trials.json", {"candidates": trials, "selected": {
        name: {"parameters": model["parameters"], "val_tune_ap": model["val_tune_ap"]} for name, model in winners.items()
    }})
    bundle = save_bundle(out, sha_file(out / "protocol_manifest.json"), winners["xgboost"]["parameters"],
                         winners["xgboost"]["estimator"], preprocess, calibration["xgboost"], frames["train"],
                         frames["val_calibrate"], matrices["val_calibrate"], winners["xgboost"]["scores"]["val_calibrate"],
                         protocol["source_lineage"])
    write_json(out / "development_run.json", {
        "scope": "DEVELOPMENT_ONLY", "test_metrics_computed": False, "bundle": bundle,
        "source_lineage": protocol["source_lineage"],
        "n_orders_by_split": {split: len(frame) for split, frame in frames.items()},
        "artifact_sha256": {path.name: sha_file(path) for path in sorted(out.iterdir()) if path.is_file()},
    })
    print(metrics[["model", "split", "ap_raw", "recall_at_5pct", "brier_calibrated"]].to_string(index=False))
    print(f"Development-only V6 A_core H={protocol['H_primary_days']} days → {out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight-dir", required=True, type=Path)
    parser.add_argument("--data-dir", default=ROOT / "dataset", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    run(args.preflight_dir, args.data_dir, args.output_dir)


if __name__ == "__main__":
    main()
