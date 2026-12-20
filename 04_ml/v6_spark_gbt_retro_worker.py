"""Score V6 retrospective development and test matrices in the pinned Spark runtime."""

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
    parser.add_argument("--max-iter", required=True, type=int)
    parser.add_argument("--max-depth", required=True, type=int)
    parser.add_argument("--seed", required=True, type=int)
    args = parser.parse_args()

    # Spark 3.5's vendored PySpark may import distutils on a newer Python runtime.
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
        .appName("olist-v6-retrospective-gbt")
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
        classifier = GBTClassifier(
            maxIter=args.max_iter,
            maxDepth=args.max_depth,
            seed=args.seed,
        ).fit(source.where(F.col("split") == "train"))
        rows = classifier.transform(source.where(F.col("split") != "train")).select(
            "order_id", "split", vector_to_array("probability")[1].alias("score"),
        ).collect()
        scores_by_order: dict[str, dict[str, float]] = {
            "val_tune": {}, "val_calibrate": {}, "test": {},
        }
        for row in rows:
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
