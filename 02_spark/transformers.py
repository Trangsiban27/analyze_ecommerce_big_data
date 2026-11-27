"""Train-only Tier R2 preprocessing transformers and preprocess.json exporter.

Note: `pyspark.ml` is intentionally not imported at module load time because
PySpark 3.5's `pyspark.ml.image` imports `distutils`, which is absent in Python
3.12+ environments without `setuptools`. All Spark operations use `pyspark.sql`
directly and all classes support both `pyspark.sql.DataFrame` and
`pandas.DataFrame`.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import TYPE_CHECKING, Any, Sequence

import numpy as np
import pandas as pd

if TYPE_CHECKING:
    from pyspark.sql import DataFrame as SparkDataFrame

BASE_SCENARIO_A_NUMERIC_COLS: tuple[str, ...] = (
    "item_count",
    "seller_count",
    "total_price",
    "total_freight",
    "max_distance_km",
    "est_days",
    "same_state_flag",
    "max_installments",
)

SCENARIO_A_NUMERIC_COLS: tuple[str, ...] = (
    "item_count",
    "seller_count",
    "total_price",
    "total_freight",
    "freight_ratio",
    "max_distance_km",
    "est_days",
    "same_state_flag",
    "max_installments",
)

SCENARIO_B_EXTRA_NUMERIC_COLS: tuple[str, ...] = (
    "delivery_days",
    "delay_days",
    "is_late",
)

DEFAULT_CAPPED_NUMERIC_COLS: tuple[str, ...] = (
    "item_count",
    "seller_count",
    "total_price",
    "total_freight",
    "freight_ratio",
    "max_distance_km",
    "est_days",
    "max_installments",
    "delivery_days",
    "delay_days",
)

CATEGORICAL_COLS: tuple[str, ...] = (
    "customer_state",
    "most_expensive_item_category",
    "main_payment_method",
)

BINARY_FLAG_COLS: tuple[str, ...] = ("same_state_flag", "is_late")

DEFAULT_RARE_MIN_COUNT = 100
DEFAULT_OTHER_LABEL = "other"
DEFAULT_LOWER_QUANTILE = 0.01
DEFAULT_UPPER_QUANTILE = 0.99


def _is_spark_dataframe(df: Any) -> bool:
    """Return True if df is a PySpark SQL DataFrame without importing pyspark.ml."""
    if isinstance(df, pd.DataFrame):
        return False
    try:
        from pyspark.sql import DataFrame as SparkDF
    except ImportError:
        return False
    return isinstance(df, SparkDF)


def _ensure_columns_exist(columns_present: Sequence[str], required: Sequence[str]) -> None:
    missing = [col for col in required if col not in columns_present]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")


def _normalize_category_series(series: pd.Series, uppercase: bool = False) -> pd.Series:
    """Normalize string categories while preserving missing values as None."""
    result: list[str | None] = []
    for val in series.tolist():
        if val is None or (isinstance(val, float) and math.isnan(val)) or pd.isna(val):
            result.append(None)
            continue
        text = str(val).strip()
        if not text or text.lower() in {"nan", "none", "null", "<na>"}:
            result.append(None)
            continue
        result.append(text.upper() if uppercase else text)
    return pd.Series(result, index=series.index, dtype=object)


class QuantileCapper:
    """Winsorize numeric columns to [lower_quantile, upper_quantile] learned on train."""

    def __init__(
        self,
        columns: Sequence[str],
        lower_quantile: float = DEFAULT_LOWER_QUANTILE,
        upper_quantile: float = DEFAULT_UPPER_QUANTILE,
        bounds: dict[str, dict[str, float]] | None = None,
    ) -> None:
        if not (0.0 <= lower_quantile < upper_quantile <= 1.0):
            raise ValueError(
                f"Expected 0.0 <= lower_quantile < upper_quantile <= 1.0, "
                f"got ({lower_quantile}, {upper_quantile})."
            )
        self.columns: list[str] = list(columns)
        self.lower_quantile: float = float(lower_quantile)
        self.upper_quantile: float = float(upper_quantile)
        self.bounds_: dict[str, dict[str, float]] | None = (
            {
                col: {
                    "lower": float(vals["lower"]),
                    "upper": float(vals["upper"]),
                }
                for col, vals in bounds.items()
            }
            if bounds is not None
            else None
        )

    @property
    def is_fitted(self) -> bool:
        return self.bounds_ is not None

    def fit(self, df: pd.DataFrame | SparkDataFrame) -> QuantileCapper:
        """Learn P1/P99 bounds exclusively from the supplied training DataFrame."""
        if _is_spark_dataframe(df):
            return self._fit_spark(df)
        if not isinstance(df, pd.DataFrame):
            raise TypeError(f"Unsupported DataFrame type: {type(df)!r}")
        return self._fit_pandas(df)

    def _fit_pandas(self, df: pd.DataFrame) -> QuantileCapper:
        _ensure_columns_exist(df.columns, self.columns)
        bounds: dict[str, dict[str, float]] = {}
        for col in self.columns:
            series = pd.to_numeric(df[col], errors="coerce").dropna()
            if series.empty:
                bounds[col] = {"lower": 0.0, "upper": 0.0}
            else:
                lo = float(series.quantile(self.lower_quantile))
                hi = float(series.quantile(self.upper_quantile))
                if hi < lo:
                    lo, hi = hi, lo
                bounds[col] = {"lower": lo, "upper": hi}
        self.bounds_ = bounds
        return self

    def _fit_spark(self, df: SparkDataFrame) -> QuantileCapper:
        from pyspark.sql import functions as F

        _ensure_columns_exist(df.columns, self.columns)
        cast_df = df
        for col in self.columns:
            cast_df = cast_df.withColumn(col, F.col(col).cast("double"))

        # relativeError=0.0 ensures deterministic exact quantiles on train.
        quantiles = cast_df.approxQuantile(
            self.columns,
            [self.lower_quantile, self.upper_quantile],
            0.0,
        )
        bounds: dict[str, dict[str, float]] = {}
        for col, pair in zip(self.columns, quantiles):
            if len(pair) < 2 or pair[0] is None or pair[1] is None:
                bounds[col] = {"lower": 0.0, "upper": 0.0}
            else:
                lo, hi = float(pair[0]), float(pair[1])
                if hi < lo:
                    lo, hi = hi, lo
                bounds[col] = {"lower": lo, "upper": hi}
        self.bounds_ = bounds
        return self

    def transform(self, df: pd.DataFrame | SparkDataFrame) -> pd.DataFrame | SparkDataFrame:
        """Clamp columns to learned bounds while preserving null entries."""
        if self.bounds_ is None:
            raise RuntimeError("QuantileCapper must be fitted before transform().")
        if _is_spark_dataframe(df):
            return self._transform_spark(df)
        if not isinstance(df, pd.DataFrame):
            raise TypeError(f"Unsupported DataFrame type: {type(df)!r}")
        return self._transform_pandas(df)

    def _transform_pandas(self, df: pd.DataFrame) -> pd.DataFrame:
        assert self.bounds_ is not None
        out = df.copy()
        for col in self.columns:
            if col not in out.columns:
                continue
            b = self.bounds_[col]
            series = pd.to_numeric(out[col], errors="coerce").astype(np.float64)
            out[col] = series.clip(lower=b["lower"], upper=b["upper"])
        return out

    def _transform_spark(self, df: SparkDataFrame) -> SparkDataFrame:
        from pyspark.sql import functions as F

        assert self.bounds_ is not None
        out = df
        for col in self.columns:
            if col not in out.columns:
                continue
            b = self.bounds_[col]
            lo = F.lit(float(b["lower"])).cast("double")
            hi = F.lit(float(b["upper"])).cast("double")
            c = F.col(col).cast("double")
            out = out.withColumn(
                col,
                F.when(c.isNull(), F.lit(None).cast("double"))
                .when(c < lo, lo)
                .when(c > hi, hi)
                .otherwise(c),
            )
        return out

    def to_dict(self) -> dict[str, Any]:
        if self.bounds_ is None:
            raise RuntimeError("QuantileCapper must be fitted before serialization.")
        return {
            "columns": list(self.columns),
            "lower_quantile": self.lower_quantile,
            "upper_quantile": self.upper_quantile,
            "bounds": self.bounds_,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> QuantileCapper:
        return cls(
            columns=payload["columns"],
            lower_quantile=float(payload.get("lower_quantile", DEFAULT_LOWER_QUANTILE)),
            upper_quantile=float(payload.get("upper_quantile", DEFAULT_UPPER_QUANTILE)),
            bounds=payload["bounds"],
        )


class RareCategoryGrouper:
    """Map categories occurring fewer than `min_count` times on train to `other_label`."""

    def __init__(
        self,
        columns: Sequence[str],
        min_count: int = DEFAULT_RARE_MIN_COUNT,
        other_label: str = DEFAULT_OTHER_LABEL,
        vocabularies: dict[str, list[str]] | None = None,
        counts: dict[str, dict[str, int]] | None = None,
        uppercase_columns: Sequence[str] = ("customer_state",),
    ) -> None:
        if min_count < 1:
            raise ValueError(f"min_count must be >= 1, got {min_count}.")
        self.columns: list[str] = list(columns)
        self.min_count: int = int(min_count)
        self.other_label: str = str(other_label)
        self.uppercase_columns: set[str] = set(uppercase_columns)
        self.vocabularies_: dict[str, list[str]] | None = (
            {col: list(vals) for col, vals in vocabularies.items()}
            if vocabularies is not None
            else None
        )
        self.counts_: dict[str, dict[str, int]] | None = (
            {col: {k: int(v) for k, v in d.items()} for col, d in counts.items()}
            if counts is not None
            else None
        )

    @property
    def is_fitted(self) -> bool:
        return self.vocabularies_ is not None

    def fit(self, df: pd.DataFrame | SparkDataFrame) -> RareCategoryGrouper:
        """Learn frequent category vocabularies from the training DataFrame only."""
        if _is_spark_dataframe(df):
            return self._fit_spark(df)
        if not isinstance(df, pd.DataFrame):
            raise TypeError(f"Unsupported DataFrame type: {type(df)!r}")
        return self._fit_pandas(df)

    def _fit_pandas(self, df: pd.DataFrame) -> RareCategoryGrouper:
        _ensure_columns_exist(df.columns, self.columns)
        vocabularies: dict[str, list[str]] = {}
        counts: dict[str, dict[str, int]] = {}
        for col in self.columns:
            normalized = _normalize_category_series(
                df[col], uppercase=(col in self.uppercase_columns)
            )
            vc = normalized.dropna().value_counts()
            col_counts = {str(k): int(v) for k, v in vc.items()}
            frequent = sorted(
                k for k, cnt in col_counts.items() if cnt >= self.min_count and k != self.other_label
            )
            vocabularies[col] = frequent + [self.other_label]
            counts[col] = col_counts
        self.vocabularies_ = vocabularies
        self.counts_ = counts
        return self

    def _fit_spark(self, df: SparkDataFrame) -> RareCategoryGrouper:
        from pyspark.sql import functions as F

        _ensure_columns_exist(df.columns, self.columns)
        vocabularies: dict[str, list[str]] = {}
        counts: dict[str, dict[str, int]] = {}
        for col in self.columns:
            expr = F.trim(F.col(col).cast("string"))
            if col in self.uppercase_columns:
                expr = F.upper(expr)
            grouped = (
                df.select(
                    F.when(expr.isNull() | (expr == ""), F.lit(None).cast("string"))
                    .otherwise(expr)
                    .alias("_cat")
                )
                .filter(F.col("_cat").isNotNull())
                .groupBy("_cat")
                .count()
                .collect()
            )
            col_counts = {str(row["_cat"]): int(row["count"]) for row in grouped}
            frequent = sorted(
                k for k, cnt in col_counts.items() if cnt >= self.min_count and k != self.other_label
            )
            vocabularies[col] = frequent + [self.other_label]
            counts[col] = col_counts
        self.vocabularies_ = vocabularies
        self.counts_ = counts
        return self

    def transform(self, df: pd.DataFrame | SparkDataFrame) -> pd.DataFrame | SparkDataFrame:
        """Map missing, rare, or unseen categories to `other_label`."""
        if self.vocabularies_ is None:
            raise RuntimeError("RareCategoryGrouper must be fitted before transform().")
        if _is_spark_dataframe(df):
            return self._transform_spark(df)
        if not isinstance(df, pd.DataFrame):
            raise TypeError(f"Unsupported DataFrame type: {type(df)!r}")
        return self._transform_pandas(df)

    def _transform_pandas(self, df: pd.DataFrame) -> pd.DataFrame:
        assert self.vocabularies_ is not None
        out = df.copy()
        for col in self.columns:
            if col not in out.columns:
                continue
            known = set(self.vocabularies_[col]) - {self.other_label}
            normalized = _normalize_category_series(
                out[col], uppercase=(col in self.uppercase_columns)
            )
            out[col] = normalized.where(normalized.isin(known), self.other_label)
        return out

    def _transform_spark(self, df: SparkDataFrame) -> SparkDataFrame:
        from pyspark.sql import functions as F

        assert self.vocabularies_ is not None
        out = df
        for col in self.columns:
            if col not in out.columns:
                continue
            known = sorted(set(self.vocabularies_[col]) - {self.other_label})
            expr = F.trim(F.col(col).cast("string"))
            if col in self.uppercase_columns:
                expr = F.upper(expr)
            if known:
                out = out.withColumn(
                    col,
                    F.when(expr.isNotNull() & expr.isin(known), expr).otherwise(
                        F.lit(self.other_label)
                    ),
                )
            else:
                out = out.withColumn(col, F.lit(self.other_label))
        return out

    def to_dict(self) -> dict[str, Any]:
        if self.vocabularies_ is None:
            raise RuntimeError("RareCategoryGrouper must be fitted before serialization.")
        return {
            "columns": list(self.columns),
            "min_count": self.min_count,
            "other_label": self.other_label,
            "uppercase_columns": sorted(self.uppercase_columns),
            "vocabularies": self.vocabularies_,
            "counts": self.counts_ or {},
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> RareCategoryGrouper:
        return cls(
            columns=payload["columns"],
            min_count=int(payload.get("min_count", DEFAULT_RARE_MIN_COUNT)),
            other_label=str(payload.get("other_label", DEFAULT_OTHER_LABEL)),
            vocabularies=payload["vocabularies"],
            counts=payload.get("counts"),
            uppercase_columns=payload.get("uppercase_columns", ("customer_state",)),
        )


def _compute_numeric_medians_pandas(
    df: pd.DataFrame, columns: Sequence[str]
) -> dict[str, float]:
    medians: dict[str, float] = {}
    for col in columns:
        if col not in df.columns:
            continue
        series = pd.to_numeric(df[col], errors="coerce").dropna()
        medians[col] = float(series.median()) if not series.empty else 0.0
    return medians


def _compute_numeric_medians_spark(
    df: SparkDataFrame, columns: Sequence[str]
) -> dict[str, float]:
    from pyspark.sql import functions as F

    present = [col for col in columns if col in df.columns]
    if not present:
        return {}
    cast_df = df
    for col in present:
        cast_df = cast_df.withColumn(col, F.col(col).cast("double"))
    quantiles = cast_df.approxQuantile(present, [0.5], 0.0)
    medians: dict[str, float] = {}
    for col, pair in zip(present, quantiles):
        medians[col] = float(pair[0]) if pair and pair[0] is not None else 0.0
    return medians


def _impute_and_derive_pandas(
    df: pd.DataFrame,
    numeric_medians: dict[str, float],
    include_scenario_b: bool,
) -> pd.DataFrame:
    out = df.copy()
    cols = list(BASE_SCENARIO_A_NUMERIC_COLS)
    if include_scenario_b:
        cols.extend(SCENARIO_B_EXTRA_NUMERIC_COLS)
    for col in cols:
        if col in out.columns:
            series = pd.to_numeric(out[col], errors="coerce").astype(np.float64)
            out[col] = series.fillna(float(numeric_medians.get(col, 0.0)))
        else:
            out[col] = float(numeric_medians.get(col, 0.0))

    price = out["total_price"].to_numpy(dtype=np.float64)
    freight = out["total_freight"].to_numpy(dtype=np.float64)
    out["freight_ratio"] = np.divide(
        freight,
        price,
        out=np.zeros_like(freight, dtype=np.float64),
        where=price > 0.0,
    )
    return out


def _impute_and_derive_spark(
    df: SparkDataFrame,
    numeric_medians: dict[str, float],
    include_scenario_b: bool,
) -> SparkDataFrame:
    from pyspark.sql import functions as F

    out = df
    cols = list(BASE_SCENARIO_A_NUMERIC_COLS)
    if include_scenario_b:
        cols.extend(SCENARIO_B_EXTRA_NUMERIC_COLS)
    for col in cols:
        fill_val = float(numeric_medians.get(col, 0.0))
        if col in out.columns:
            out = out.withColumn(
                col, F.coalesce(F.col(col).cast("double"), F.lit(fill_val).cast("double"))
            )
        else:
            out = out.withColumn(col, F.lit(fill_val).cast("double"))

    out = out.withColumn(
        "freight_ratio",
        F.when(F.col("total_price") > F.lit(0.0), F.col("total_freight") / F.col("total_price"))
        .otherwise(F.lit(0.0))
        .cast("double"),
    )
    return out


def fit_preprocess_artifacts(
    train_df: pd.DataFrame | SparkDataFrame,
    output_path: str | Path | None = None,
    min_category_count: int = DEFAULT_RARE_MIN_COUNT,
    lower_quantile: float = DEFAULT_LOWER_QUANTILE,
    upper_quantile: float = DEFAULT_UPPER_QUANTILE,
) -> dict[str, Any]:
    """Fit all Tier R2 preprocessing statistics strictly on `train_df` and optionally save `preprocess.json`."""
    is_spark = _is_spark_dataframe(train_df)
    if not is_spark and not isinstance(train_df, pd.DataFrame):
        raise TypeError(f"Unsupported DataFrame type: {type(train_df)!r}")

    _ensure_columns_exist(train_df.columns, BASE_SCENARIO_A_NUMERIC_COLS)
    _ensure_columns_exist(train_df.columns, CATEGORICAL_COLS)

    has_scenario_b = all(col in train_df.columns for col in SCENARIO_B_EXTRA_NUMERIC_COLS)
    base_cols = list(BASE_SCENARIO_A_NUMERIC_COLS) + (
        list(SCENARIO_B_EXTRA_NUMERIC_COLS) if has_scenario_b else []
    )

    if is_spark:
        numeric_medians = _compute_numeric_medians_spark(train_df, base_cols)
        imputed_train = _impute_and_derive_spark(
            train_df, numeric_medians, include_scenario_b=has_scenario_b
        )
        fr_median = _compute_numeric_medians_spark(imputed_train, ["freight_ratio"])
    else:
        numeric_medians = _compute_numeric_medians_pandas(train_df, base_cols)
        imputed_train = _impute_and_derive_pandas(
            train_df, numeric_medians, include_scenario_b=has_scenario_b
        )
        fr_median = _compute_numeric_medians_pandas(imputed_train, ["freight_ratio"])

    numeric_medians["freight_ratio"] = fr_median.get("freight_ratio", 0.0)

    capped_cols = [
        col
        for col in DEFAULT_CAPPED_NUMERIC_COLS
        if col in SCENARIO_A_NUMERIC_COLS or has_scenario_b
    ]
    capper = QuantileCapper(
        columns=capped_cols,
        lower_quantile=lower_quantile,
        upper_quantile=upper_quantile,
    ).fit(imputed_train)

    grouper = RareCategoryGrouper(
        columns=CATEGORICAL_COLS,
        min_count=min_category_count,
        other_label=DEFAULT_OTHER_LABEL,
        uppercase_columns=("customer_state",),
    ).fit(train_df)

    vocabularies = grouper.vocabularies_ or {}
    one_hot_features: list[str] = []
    for col in CATEGORICAL_COLS:
        for token in vocabularies.get(col, [DEFAULT_OTHER_LABEL]):
            one_hot_features.append(f"{col}__{token}")

    scenario_a_features = list(SCENARIO_A_NUMERIC_COLS) + one_hot_features
    scenario_b_extra = list(SCENARIO_B_EXTRA_NUMERIC_COLS) if has_scenario_b else []
    scenario_b_features = (
        list(SCENARIO_A_NUMERIC_COLS) + scenario_b_extra + one_hot_features
    )

    artifacts: dict[str, Any] = {
        "version": "1.0",
        "rare_min_count": int(min_category_count),
        "other_label": DEFAULT_OTHER_LABEL,
        "lower_quantile": float(lower_quantile),
        "upper_quantile": float(upper_quantile),
        "has_scenario_b": bool(has_scenario_b),
        "numeric_medians": numeric_medians,
        "quantile_bounds": capper.bounds_,
        "capped_numeric_columns": capped_cols,
        "binary_flag_columns": [
            col for col in BINARY_FLAG_COLS if col in numeric_medians
        ],
        "categorical_vocabularies": vocabularies,
        "categorical_counts_train": grouper.counts_ or {},
        "scenario_a_numeric_features": list(SCENARIO_A_NUMERIC_COLS),
        "scenario_b_extra_numeric_features": scenario_b_extra,
        "categorical_features": list(CATEGORICAL_COLS),
        "one_hot_features": one_hot_features,
        "scenario_a_features": scenario_a_features,
        "scenario_b_features": scenario_b_features,
        "scenario_a_feature_count": len(scenario_a_features),
        "scenario_b_feature_count": len(scenario_b_features),
    }

    if output_path is not None:
        save_preprocess_artifacts(artifacts, output_path)
    return artifacts


def save_preprocess_artifacts(artifacts: dict[str, Any], path: str | Path) -> Path:
    """Persist preprocess artifacts dictionary to UTF-8 JSON."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(artifacts, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return target


def load_preprocess_artifacts(path: str | Path) -> dict[str, Any]:
    """Load preprocess.json artifacts dictionary from disk."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def transform_dataframe(
    df: pd.DataFrame | SparkDataFrame,
    artifacts: dict[str, Any],
    scenario: str = "A",
    return_numpy: bool = False,
) -> pd.DataFrame | SparkDataFrame | np.ndarray:
    """Apply fitted Tier R2 preprocessing to a pandas or Spark DataFrame.

    Args:
        df: Input DataFrame containing raw order feature columns.
        artifacts: Dictionary produced by `fit_preprocess_artifacts()`.
        scenario: `"A"` (pre-delivery serving features) or `"B"` (post-delivery).
        return_numpy: When `df` is a `pandas.DataFrame`, return float64 NumPy matrix.
    """
    scenario_key = scenario.strip().upper()
    if scenario_key not in {"A", "B"}:
        raise ValueError(f"scenario must be 'A' or 'B', got {scenario!r}.")
    if scenario_key == "B" and not artifacts.get("has_scenario_b", True):
        raise ValueError("Artifacts were fitted without Scenario B columns.")

    include_b = scenario_key == "B"
    ordered_features: list[str] = (
        artifacts["scenario_b_features"] if include_b else artifacts["scenario_a_features"]
    )
    medians: dict[str, float] = artifacts["numeric_medians"]
    capped_cols = [
        col
        for col in artifacts.get("capped_numeric_columns", list(DEFAULT_CAPPED_NUMERIC_COLS))
        if col in ordered_features
    ]
    capper = QuantileCapper(
        columns=capped_cols,
        lower_quantile=float(artifacts.get("lower_quantile", DEFAULT_LOWER_QUANTILE)),
        upper_quantile=float(artifacts.get("upper_quantile", DEFAULT_UPPER_QUANTILE)),
        bounds=artifacts["quantile_bounds"],
    )
    grouper = RareCategoryGrouper(
        columns=artifacts.get("categorical_features", list(CATEGORICAL_COLS)),
        min_count=int(artifacts.get("rare_min_count", DEFAULT_RARE_MIN_COUNT)),
        other_label=str(artifacts.get("other_label", DEFAULT_OTHER_LABEL)),
        vocabularies=artifacts["categorical_vocabularies"],
        uppercase_columns=("customer_state",),
    )

    if _is_spark_dataframe(df):
        if return_numpy:
            raise ValueError("return_numpy=True is only supported for pandas DataFrames.")
        return _transform_spark_with_artifacts(
            df, medians, capper, grouper, ordered_features, include_b
        )
    if not isinstance(df, pd.DataFrame):
        raise TypeError(f"Unsupported DataFrame type: {type(df)!r}")

    out_df = _transform_pandas_with_artifacts(
        df, medians, capper, grouper, ordered_features, include_b
    )
    if return_numpy:
        return out_df.to_numpy(dtype=np.float64)
    return out_df


def _transform_pandas_with_artifacts(
    df: pd.DataFrame,
    medians: dict[str, float],
    capper: QuantileCapper,
    grouper: RareCategoryGrouper,
    ordered_features: list[str],
    include_b: bool,
) -> pd.DataFrame:
    work = _impute_and_derive_pandas(df, medians, include_scenario_b=include_b)
    work = capper.transform(work)
    work = grouper.transform(work)

    columns_data: dict[str, np.ndarray] = {}
    numeric_cols = list(SCENARIO_A_NUMERIC_COLS) + (
        list(SCENARIO_B_EXTRA_NUMERIC_COLS) if include_b else []
    )
    for col in numeric_cols:
        columns_data[col] = work[col].to_numpy(dtype=np.float64)

    vocabularies = grouper.vocabularies_ or {}
    for col in grouper.columns:
        col_values = work[col].astype(str)
        for token in vocabularies.get(col, [grouper.other_label]):
            feat_name = f"{col}__{token}"
            columns_data[feat_name] = (col_values == token).to_numpy(dtype=np.float64)

    return pd.DataFrame(columns_data, index=df.index)[ordered_features]


def _transform_spark_with_artifacts(
    df: SparkDataFrame,
    medians: dict[str, float],
    capper: QuantileCapper,
    grouper: RareCategoryGrouper,
    ordered_features: list[str],
    include_b: bool,
) -> SparkDataFrame:
    from pyspark.sql import functions as F

    work = _impute_and_derive_spark(df, medians, include_scenario_b=include_b)
    work = capper.transform(work)
    work = grouper.transform(work)

    vocabularies = grouper.vocabularies_ or {}
    for col in grouper.columns:
        for token in vocabularies.get(col, [grouper.other_label]):
            feat_name = f"{col}__{token}"
            work = work.withColumn(
                feat_name,
                F.when(F.col(col) == F.lit(token), F.lit(1.0)).otherwise(F.lit(0.0)).cast("double"),
            )

    return work.select(*[F.col(name).cast("double").alias(name) for name in ordered_features])
