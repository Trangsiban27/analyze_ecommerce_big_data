"""Spark SQL implementation of the saved A_core feature transform."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def transform_a_core_spark(frame: pd.DataFrame, artifacts: dict[str, Any], spark) -> np.ndarray:
    """Transform A_core rows with Spark SQL using the saved Python bundle parameters."""
    from pyspark.sql import functions as F
    from pyspark.sql.types import DoubleType, LongType, StringType, StructField, StructType

    feature_names = list(artifacts["scenario_a_features"])
    numeric_features = list(artifacts["scenario_a_numeric_features"])
    categorical_features = list(artifacts["categorical_features"])
    if not numeric_features or set(categorical_features) != {"customer_state", "customer_zip_prefix"}:
        raise ValueError("Spark parity currently supports the V6 A_core numeric/state/ZIP schema only.")
    if not set(numeric_features + categorical_features).issubset(frame.columns):
        raise ValueError("Spark input is missing one or more A_core columns.")
    if not feature_names:
        raise ValueError("A_core feature schema is empty.")
    if frame.empty:
        return np.zeros((0, len(feature_names)), dtype=np.float64)

    schema = StructType([StructField("__row_id", LongType(), nullable=False)])
    for name in numeric_features:
        schema.add(StructField(name, DoubleType(), nullable=True))
    for name in categorical_features:
        schema.add(StructField(name, StringType(), nullable=True))

    records = []
    for index, row in enumerate(frame.to_dict(orient="records")):
        record: dict[str, Any] = {"__row_id": index}
        for name in numeric_features:
            value = row.get(name)
            if value is None or pd.isna(value):
                record[name] = None
            else:
                record[name] = float(value)
        for name in categorical_features:
            value = row.get(name)
            record[name] = None if value is None or pd.isna(value) else str(value)
        records.append(record)

    source = spark.createDataFrame(records, schema=schema)
    expressions = {}
    medians = artifacts["numeric_medians"]
    bounds = artifacts.get("quantile_bounds", {})
    for name in numeric_features:
        raw = F.col(name).cast("double")
        missing = raw.isNull() | F.isnan(raw) | raw.isin(float("inf"), float("-inf"))
        value = F.when(missing, F.lit(float(medians[name]))).otherwise(raw)
        if name in bounds:
            lower = float(bounds[name]["lower"])
            upper = float(bounds[name]["upper"])
            value = F.least(F.greatest(value, F.lit(lower)), F.lit(upper))
        expressions[name] = value.cast("double")

    other = str(artifacts.get("other_label", "other"))
    for name in categorical_features:
        normalized = F.trim(F.col(name).cast("string"))
        if name == "customer_state":
            normalized = F.upper(normalized)
        is_missing = (normalized.isNull() | (F.length(normalized) == 0)
                      | F.lower(normalized).isin("nan", "none", "null", "<na>"))
        known = sorted(set(artifacts["categorical_vocabularies"][name]) - {other})
        resolved = F.when(is_missing, F.lit(other))
        if known:
            resolved = resolved.when(normalized.isin(*known), normalized)
        resolved = resolved.otherwise(F.lit(other))
        for token in artifacts["categorical_vocabularies"][name]:
            expressions[f"{name}__{token}"] = (resolved == F.lit(token)).cast("double")

    missing_features = set(feature_names) - set(expressions)
    if missing_features:
        raise ValueError(f"Saved A_core schema has unsupported features: {sorted(missing_features)}.")
    columns = [expressions[name].alias(name) for name in feature_names]
    rows = source.select("__row_id", *columns).orderBy("__row_id").collect()
    return np.asarray([[float(row[name]) for name in feature_names] for row in rows], dtype=np.float64)
