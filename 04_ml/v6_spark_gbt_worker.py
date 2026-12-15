"""Run the development-only Spark GBT estimator from JSONL on stdin files."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import types


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    # Python 3.12 removed stdlib distutils; the cached PySpark 3.5 image still
    # imports LooseVersion. Provide its version-comparison equivalent offline.
    try:
        import distutils.version  # type: ignore[import-not-found]  # noqa: F401
    except ModuleNotFoundError:
        from packaging.version import Version

        distutils_module = types.ModuleType("distutils")
        version_module = types.ModuleType("distutils.version")
        version_module.LooseVersion = Version
        distutils_module.version = version_module
        sys.modules["distutils"] = distutils_module
        sys.modules["distutils.version"] = version_module

    from pyspark.ml.classification import GBTClassifier
    from pyspark.ml.functions import array_to_vector, vector_to_array
    from pyspark.sql import SparkSession, functions as F

    spark = (
        SparkSession.builder.master("local[2]")
        .appName("olist-v6-development-gbt")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.driver.host", "127.0.0.1")
        .getOrCreate()
    )
    try:
        source = (
            spark.read.json(str(args.input))
            .withColumn("features", array_to_vector("vector"))
            .withColumn("label", F.col("label_main").cast("double"))
        )
        estimator = GBTClassifier(maxIter=40, maxDepth=3, seed=42)
        model = estimator.fit(source.where(F.col("split") == "train"))
        records = model.transform(source.where(F.col("split") != "train")).select(
            "order_id", "split", vector_to_array("probability")[1].alias("score"),
        ).collect()
        scores_by_order: dict[str, dict[str, float]] = {"val_tune": {}, "val_calibrate": {}}
        for row in records:
            split = str(row["split"])
            if split not in scores_by_order:
                raise ValueError(f"Unexpected Spark GBT split: {split}")
            order_id = str(row["order_id"])
            if order_id in scores_by_order[split]:
                raise ValueError(f"Duplicate Spark GBT order ID: {order_id}")
            scores_by_order[split][order_id] = float(row["score"])
        args.output.write_text(json.dumps({
            "spark_version": spark.version,
            "scores_by_order": scores_by_order,
        }, separators=(",", ":")), encoding="utf-8")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
