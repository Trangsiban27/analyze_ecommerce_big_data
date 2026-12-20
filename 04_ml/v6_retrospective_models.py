"""Score frozen A_core models; reconstruct baselines only from their recorded development recipes."""

import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from run_v6_development import FeatureTransformer, result_tables

EVAL_SPLITS = ("val_tune", "val_calibrate")


def spark_scores(frames, matrix, test_frame, test_matrix, settings):
    spark_image = os.environ.get("V6_SPARK_GBT_DOCKER_IMAGE")
    if spark_image:
        return spark_scores_in_container(frames, matrix, test_frame, test_matrix, settings, spark_image)

    from pyspark.ml.classification import GBTClassifier
    from pyspark.ml.functions import array_to_vector, vector_to_array
    from pyspark.sql import SparkSession, functions as F

    spark = (SparkSession.builder.master("local[2]").appName("olist-v6-retrospective-gbt")
             .config("spark.ui.enabled", "false").config("spark.sql.shuffle.partitions", "2")
             .config("spark.driver.host", "127.0.0.1").getOrCreate())
    try:
        if spark.version != settings["spark_version"]:
            raise ValueError("Spark version differs from the development run.")
        with TemporaryDirectory(prefix="olist-v6-retrospective-gbt-") as directory:
            dev = Path(directory) / "development.parquet"
            pd.concat([
                frame[["order_id", "split", "label_main"]].assign(vector=matrix[split].tolist())
                for split, frame in frames.items()
            ]).to_parquet(dev, index=False)
            development = (spark.read.parquet(str(dev)).withColumn("features", array_to_vector("vector"))
                           .withColumn("label", F.col("label_main").cast("double")))
            estimator = GBTClassifier(**{k: v for k, v in settings.items() if k != "spark_version"})
            classifier = estimator.fit(development.where(F.col("split") == "train"))

            def predict(frame, spark_frame):
                rows = classifier.transform(spark_frame).select("order_id", vector_to_array("probability")[1].alias("p")).collect()
                return frame["order_id"].map({row.order_id: row.p for row in rows}).to_numpy(dtype=float)

            scores = {split: predict(frames[split], development.where(F.col("split") == split)) for split in EVAL_SPLITS}
            test = Path(directory) / "test_features.parquet"
            test_frame[["order_id"]].assign(vector=test_matrix.tolist()).to_parquet(test, index=False)
            scores["test"] = predict(test_frame, spark.read.parquet(str(test)).withColumn("features", array_to_vector("vector")))
            return scores
    finally:
        spark.stop()


def spark_scores_in_container(frames, matrix, test_frame, test_matrix, settings, image: str):
    """Replay Spark GBT in the same pinned container runtime used by development."""
    root = Path(__file__).resolve().parents[1]
    worker = root / "04_ml/v6_spark_gbt_retro_worker.py"
    with TemporaryDirectory(prefix="olist-v6-retrospective-gbt-", dir="/private/tmp") as directory:
        io_dir = Path(directory)
        input_path = io_dir / "development.jsonl"
        output_path = io_dir / "scores.json"
        with input_path.open("w", encoding="utf-8") as stream:
            for split, frame in frames.items():
                for order_id, label, vector in zip(
                    frame["order_id"].astype(str), frame["label_main"], matrix[split], strict=True,
                ):
                    stream.write(json.dumps({
                        "order_id": order_id,
                        "split": split,
                        "label_main": int(label),
                        "vector": vector.astype(float).tolist(),
                    }, separators=(",", ":"), allow_nan=False) + "\n")
            for order_id, vector in zip(test_frame["order_id"].astype(str), test_matrix, strict=True):
                stream.write(json.dumps({
                    "order_id": order_id,
                    "split": "test",
                    "vector": vector.astype(float).tolist(),
                }, separators=(",", ":"), allow_nan=False) + "\n")
        command = [
            "docker", "run", "--network", "none", "--rm",
            "-e", "SPARK_LOCAL_HOSTNAME=localhost", "-e", "SPARK_LOCAL_IP=127.0.0.1",
            "-v", f"{root}:/workspace:ro", "-v", f"{io_dir}:/io",
            "-w", "/workspace/04_ml", "--entrypoint", "python", image,
            "/workspace/04_ml/v6_spark_gbt_retro_worker.py",
            "--input", "/io/development.jsonl", "--output", "/io/scores.json",
            "--max-iter", str(settings["maxIter"]), "--max-depth", str(settings["maxDepth"]),
            "--seed", str(settings["seed"]),
        ]
        subprocess.run(command, check=True, text=True)
        result = json.loads(output_path.read_text(encoding="utf-8"))
        if result.get("spark_version") != settings.get("spark_version"):
            raise ValueError("Spark container version differs from the development run.")
        scores_by_order = result.get("scores_by_order", {})
        scores = {
            split: frame["order_id"].astype(str).map(scores_by_order.get(split, {})).to_numpy(dtype=float)
            for split, frame in frames.items() if split in EVAL_SPLITS
        }
        scores["test"] = test_frame["order_id"].astype(str).map(scores_by_order.get("test", {})).to_numpy(dtype=float)
        if any(not np.isfinite(values).all() for values in scores.values()):
            raise ValueError("Container Spark GBT returned missing or non-finite predictions.")
        return scores


def forecast(artifact, development, test_features, predictors):
    selected = json.loads((artifact / "development_trials.json").read_text(encoding="utf-8"))["selected"]
    bundle = artifact / "xgb_bundle"
    transformer = FeatureTransformer.from_json(bundle / "preprocess.json")
    frames = {name: development.loc[development["split"].eq(name)].reset_index(drop=True) for name in ("train", *EVAL_SPLITS)}
    labels = {name: frame["label_main"].to_numpy(dtype=int) for name, frame in frames.items()}
    matrices = {name: transformer.transform_batch(frame[predictors].to_dict("records")) for name, frame in frames.items()}
    test_matrix = transformer.transform_batch(test_features[predictors].to_dict("records"))
    targets = {**{name: matrices[name] for name in EVAL_SPLITS}, "test": test_matrix}

    prior = selected["constant"]["parameters"]["train_prior"]
    forecasts = {"constant": {name: np.full(len(values), prior) for name, values in targets.items()}}
    logistic = make_pipeline(StandardScaler(with_mean=False), LogisticRegression(**selected["logistic"]["parameters"]))
    forest = RandomForestClassifier(**selected["random_forest"]["parameters"])
    for name, estimator in (("logistic", logistic), ("random_forest", forest)):
        estimator.fit(matrices["train"], labels["train"])
        forecasts[name] = {split: estimator.predict_proba(values)[:, 1] for split, values in targets.items()}
    booster = xgb.Booster(model_file=bundle / "model.json")
    forecasts["xgboost"] = {name: booster.predict(xgb.DMatrix(values, feature_names=transformer.feature_names, nthread=2))
                            for name, values in targets.items()}
    forecasts["spark_gbt"] = spark_scores(frames, matrices, test_features, test_matrix, selected["spark_gbt"]["parameters"])

    reference = pd.read_parquet(artifact / "development_predictions.parquet")
    reference = reference.set_index(["model", "split", "order_id"]).sort_index()
    for model, scores in forecasts.items():
        for split in EVAL_SPLITS:
            archived = reference.loc[(model, split), :].reindex(frames[split]["order_id"])
            np.testing.assert_allclose(scores[split], archived["raw_score"].to_numpy(), rtol=1e-9, atol=1e-10,
                                       err_msg=f"Recreated {model} scores differ on {split}.")
    # The baseline calibration uses the same rule applied in the development artifact.
    _, reproduced, calibration = result_tables({name: {"scores": scores} for name, scores in forecasts.items()}, frames, labels)
    archived_calibration = reference.reset_index().query("split == 'val_calibrate'").sort_values(["model", "order_id"])
    comparable = reproduced.query("split == 'val_calibrate'").sort_values(["model", "order_id"])
    if not archived_calibration[["model", "order_id"]].reset_index(drop=True).equals(comparable[["model", "order_id"]].reset_index(drop=True)):
        raise ValueError("Recreated calibration cohort differs.")
    np.testing.assert_allclose(comparable["calibrated_score"].to_numpy(dtype=float),
                               archived_calibration["calibrated_score"].to_numpy(dtype=float), rtol=1e-9, atol=1e-10)
    stored = json.loads((bundle / "threshold.json").read_text(encoding="utf-8"))
    if stored != calibration["xgboost"]:
        raise ValueError("Recreated XGBoost calibration does not match the archived bundle.")
    calibration["xgboost"] = stored
    raw = pd.DataFrame({name: scores["test"] for name, scores in forecasts.items()}, index=pd.Index(test_features["order_id"], name="order_id"))
    if not np.isfinite(raw.to_numpy()).all():
        raise ValueError("A frozen model produced an invalid prediction.")
    return raw, calibration
