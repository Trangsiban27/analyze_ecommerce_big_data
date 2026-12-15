"""Pure Python/NumPy feature transformations driven by `preprocess.json`.

Produces feature vectors identical (to floating-point precision < 1e-9) to
`02_spark/transformers.py` for Scenario A so FastAPI `/predict` and batch
Spark/pandas inference share one canonical feature pipeline.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np


def load_preprocess_artifacts(path: str | Path) -> dict[str, Any]:
    """Load `preprocess.json` from disk."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _coerce_mapping(record: Mapping[str, Any] | Any) -> dict[str, Any]:
    if isinstance(record, Mapping):
        return dict(record)
    if hasattr(record, "model_dump"):
        return dict(record.model_dump())
    if hasattr(record, "dict"):
        return dict(record.dict())
    if hasattr(record, "__dict__"):
        return dict(vars(record))
    raise TypeError(f"Unsupported input record type: {type(record)!r}")


def _is_missing_number(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, bool):
        return False
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return True
    return math.isnan(numeric) or math.isinf(numeric)


def _impute_numeric(value: Any, median: float) -> float:
    if _is_missing_number(value):
        return float(median)
    return float(value)


def _normalize_category(value: Any, uppercase: bool = False) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null", "<na>"}:
        return None
    return text.upper() if uppercase else text


def _extract_same_state_flag(
    data: dict[str, Any],
    customer_state: str | None,
    median: float,
) -> float:
    raw = data.get("same_state_flag")
    if not _is_missing_number(raw):
        return float(raw)
    seller_state = _normalize_category(data.get("seller_state"), uppercase=True)
    if customer_state is not None and seller_state is not None:
        return 1.0 if customer_state == seller_state else 0.0
    return float(median)


class FeatureTransformer:
    """Stateless pure Python/NumPy transformer initialized from `preprocess.json`."""

    def __init__(self, artifacts: dict[str, Any], scenario: str = "A") -> None:
        scenario_key = scenario.strip().upper()
        if scenario_key not in {"A", "B"}:
            raise ValueError(f"scenario must be 'A' or 'B', got {scenario!r}.")
        if scenario_key == "B" and not artifacts.get("has_scenario_b", True):
            raise ValueError("Artifacts were fitted without Scenario B columns.")

        self.artifacts: dict[str, Any] = artifacts
        self.scenario: str = scenario_key
        self.feature_names: list[str] = list(
            artifacts["scenario_b_features"]
            if scenario_key == "B"
            else artifacts["scenario_a_features"]
        )
        self._feature_index: dict[str, int] = {
            name: idx for idx, name in enumerate(self.feature_names)
        }
        self._medians: dict[str, float] = {
            k: float(v) for k, v in artifacts["numeric_medians"].items()
        }
        self._bounds: dict[str, tuple[float, float]] = {
            k: (float(v["lower"]), float(v["upper"]))
            for k, v in artifacts["quantile_bounds"].items()
        }
        self._other_label: str = str(artifacts.get("other_label", "other"))
        self._vocabularies: dict[str, list[str]] = {
            col: list(tokens)
            for col, tokens in artifacts["categorical_vocabularies"].items()
        }
        self._known_sets: dict[str, set[str]] = {
            col: set(tokens) - {self._other_label}
            for col, tokens in self._vocabularies.items()
        }
        self._numeric_features: list[str] = list(
            artifacts["scenario_a_numeric_features"]
        ) + (
            list(artifacts.get("scenario_b_extra_numeric_features", []))
            if scenario_key == "B"
            else []
        )

    @classmethod
    def from_json(cls, path: str | Path, scenario: str = "A") -> FeatureTransformer:
        return cls(load_preprocess_artifacts(path), scenario=scenario)

    def _transform_single_values(self, record: Mapping[str, Any] | Any) -> dict[str, float]:
        data = _coerce_mapping(record)
        customer_state = _normalize_category(data.get("customer_state"), uppercase=True)
        category_raw = data.get("most_expensive_item_category")
        if _normalize_category(category_raw) is None:
            category_raw = data.get("category")
        category = _normalize_category(category_raw, uppercase=False)
        payment_method = _normalize_category(data.get("main_payment_method"), uppercase=False)

        values: dict[str, float] = {}
        for col in self._numeric_features:
            if col == "freight_ratio":
                continue
            if col == "same_state_flag":
                values[col] = _extract_same_state_flag(
                    data, customer_state, self._medians.get(col, 0.0)
                )
            else:
                values[col] = _impute_numeric(
                    data.get(col), self._medians.get(col, 0.0)
                )

        if "freight_ratio" in self._numeric_features:
            price = values.get("total_price", 0.0)
            freight = values.get("total_freight", 0.0)
            values["freight_ratio"] = (freight / price) if price > 0.0 else 0.0

        for col in self._numeric_features:
            if col in self._bounds:
                lo, hi = self._bounds[col]
                val = values[col]
                if val < lo:
                    val = lo
                elif val > hi:
                    val = hi
                values[col] = float(val)

        mapped_cats = {
            "customer_state": customer_state,
            "customer_zip_prefix": _normalize_category(data.get("customer_zip_prefix")),
            "most_expensive_item_category": category,
            "main_payment_method": payment_method,
        }
        for col, tokens in self._vocabularies.items():
            raw_cat = mapped_cats.get(col)
            known = self._known_sets[col]
            resolved = raw_cat if (raw_cat is not None and raw_cat in known) else self._other_label
            for token in tokens:
                values[f"{col}__{token}"] = 1.0 if resolved == token else 0.0

        return values

    def transform_one(self, record: Mapping[str, Any] | Any) -> np.ndarray:
        """Transform a single order dict or PredictRequest into a 1D float64 vector."""
        values = self._transform_single_values(record)
        vec = np.zeros(len(self.feature_names), dtype=np.float64)
        for idx, name in enumerate(self.feature_names):
            vec[idx] = values.get(name, 0.0)
        return vec

    def transform_to_dict(self, record: Mapping[str, Any] | Any) -> dict[str, float]:
        """Transform a single record into an ordered feature_name -> float dictionary."""
        values = self._transform_single_values(record)
        return {name: values.get(name, 0.0) for name in self.feature_names}

    def transform_batch(self, records: Iterable[Mapping[str, Any] | Any]) -> np.ndarray:
        """Transform a sequence of records into a 2D float64 matrix `(n_rows, n_features)`."""
        rows = [self.transform_one(rec) for rec in records]
        if not rows:
            return np.zeros((0, len(self.feature_names)), dtype=np.float64)
        return np.vstack(rows).astype(np.float64)


def transform_order(
    record: Mapping[str, Any] | Any,
    artifacts: dict[str, Any],
    scenario: str = "A",
) -> np.ndarray:
    """Convenience function returning a 1D float64 feature vector for one order."""
    return FeatureTransformer(artifacts, scenario=scenario).transform_one(record)


def transform_batch(
    records: Iterable[Mapping[str, Any] | Any],
    artifacts: dict[str, Any],
    scenario: str = "A",
) -> np.ndarray:
    """Convenience function returning a 2D float64 feature matrix for multiple orders."""
    return FeatureTransformer(artifacts, scenario=scenario).transform_batch(records)
