"""Regression coverage for the independent Spark A_core vector transform."""

from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from run_v6_development import FeatureTransformer, fit_preprocess
from features.spark_transform import transform_a_core_spark


def java_runtime_available():
    java = shutil.which("java")
    if not java:
        return False
    return subprocess.run([java, "-version"], capture_output=True, check=False).returncode == 0


@pytest.mark.skipif(not java_runtime_available(), reason="A Java runtime is required for Spark tests.")
def test_spark_a_core_vector_matches_python_with_missing_and_unseen_categories():
    pyspark = pytest.importorskip("pyspark")
    from pyspark.sql import SparkSession

    spark = (SparkSession.builder.master("local[2]").appName("v6-spark-serving-parity-test")
             .config("spark.ui.enabled", "false").config("spark.driver.host", "127.0.0.1")
             .getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    try:
        train = pd.DataFrame({
            "purchase_month": [1.0, 2.0, 3.0] * 10,
            "purchase_weekday": [0.0, 1.0, 2.0] * 10,
            "customer_state": ["SP"] * 30,
            "customer_zip_prefix": ["01001"] * 25 + ["01111"] * 5,
            "item_count": [1.0, 2.0, 1.0] * 10,
            "seller_count": [1.0] * 30,
            "total_price": [10.0, 20.0, 30.0] * 10,
            "total_freight": [5.0, 6.0, 7.0] * 10,
        })
        predictors = train.columns.tolist()
        artifacts = fit_preprocess(train, predictors)
        holdout = pd.DataFrame([
            {**train.iloc[0].to_dict(), "customer_state": " sp ", "customer_zip_prefix": "01001"},
            {**train.iloc[1].to_dict(), "customer_state": "RJ", "customer_zip_prefix": "01111",
             "total_price": np.nan},
            {**train.iloc[2].to_dict(), "customer_state": None, "customer_zip_prefix": None,
             "total_freight": np.inf},
        ])

        python_matrix = FeatureTransformer(artifacts).transform_batch(holdout.to_dict(orient="records"))
        spark_matrix = transform_a_core_spark(holdout, artifacts, spark)

        assert spark_matrix.shape == python_matrix.shape == (3, len(artifacts["scenario_a_features"]))
        np.testing.assert_array_equal(spark_matrix, python_matrix)
    finally:
        spark.stop()
