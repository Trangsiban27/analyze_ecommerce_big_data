"""Distributed Spark TreeExplainer SHAP batch computation and global XAI summaries.

Loads the active serving bundle from `04_ml/models/` (`active.json` or `best.pt`),
computes exact per-order TreeExplainer SHAP values across the test split using
PySpark `mapInPandas` (capturing only serializable bytes/strings/primitives to avoid
Python 3.14 cloudpickle failures), verifies SHAP additivity, benchmarks Spark vs
single-process sequential SHAP execution, and persists `shap_summary.json`,
optional `shap_values.parquet`, and MongoDB `shap_values` + `shap_summary`.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import io
import json
import os
import re
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

import joblib
import numpy as np
import pandas as pd
from scipy.special import expit

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from features.checkpoint import CHECKPOINT_FORMAT_VERSION, load_pt_checkpoint  # noqa: E402

_spark_session_mod = importlib.import_module("02_spark.spark_session")
_transformers_mod = importlib.import_module("02_spark.transformers")

DEFAULT_MODELS_DIR = PROJECT_DIR / "04_ml" / "models"
DEFAULT_SPARK_OUTPUT_DIR = PROJECT_DIR / "02_spark" / "output"
DEFAULT_SPLITS_PATH = PROJECT_DIR / "04_ml" / "output" / "splits.parquet"
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "04_ml" / "output"

FEATURE_LABELS_VI: dict[str, str] = {
    "item_count": "Số mặt hàng",
    "seller_count": "Số người bán",
    "total_price": "Tổng tiền hàng (BRL)",
    "total_freight": "Tổng phí vận chuyển (BRL)",
    "freight_ratio": "Tỷ lệ phí ship / giá hàng",
    "max_distance_km": "Khoảng cách vận chuyển (km)",
    "est_days": "Số ngày giao dự kiến",
    "same_state_flag": "Giao cùng bang",
    "max_installments": "Số kỳ trả góp tối đa",
    "customer_state": "Bang người mua",
    "most_expensive_item_category": "Danh mục sản phẩm chính",
    "main_payment_method": "Phương thức thanh toán chính",
    "delivery_days": "Số ngày giao thực tế",
    "delay_days": "Số ngày trễ hạn",
    "is_late": "Cờ giao trễ",
}

SOURCE_LINEAGE_FIELDS = (
    "source_run_id", "source_data_version", "source_manifest_sha256",
    "source_scope", "source_stage_status", "source_approval_status",
)


def _validated_source_lineage(value: Any) -> dict[str, str] | None:
    if not isinstance(value, dict) or any(
        not isinstance(value.get(field), str) or not value[field].strip()
        for field in SOURCE_LINEAGE_FIELDS
    ):
        return None
    lineage = {field: value[field] for field in SOURCE_LINEAGE_FIELDS}
    if (
        lineage["source_scope"] != "RAW_DATASET"
        or lineage["source_stage_status"] not in {"RAW_READY", "REPAIRED"}
        or lineage["source_approval_status"] != "APPROVED"
        or re.fullmatch(r"[0-9a-fA-F]{64}", lineage["source_manifest_sha256"]) is None
    ):
        return None
    return lineage


def _validated_serving_artifact_metadata(
    *,
    metadata: Mapping[str, Any],
    source_lineage: dict[str, str] | None,
    variant: str,
    data_version: str,
    bundle_hash: str,
    feature_version: str,
) -> dict[str, Any]:
    """Return complete Olist/model lineage for per-order SHAP artifacts, or none."""
    feature_run_ids = metadata.get("feature_run_ids")
    feature_run_id = metadata.get("feature_run_id")
    repair_run_id = metadata.get("repair_run_id")
    splits_sha256 = metadata.get("splits_artifact_sha256")
    normalized_variant = variant.strip().lower()
    if (
        source_lineage is None
        or source_lineage.get("source_data_version") != data_version
        or normalized_variant not in {"raw", "clean"}
        or not isinstance(feature_run_ids, dict)
        or set(feature_run_ids) != {"raw", "clean"}
        or any(not isinstance(value, str) or not value.strip() for value in feature_run_ids.values())
        or not isinstance(feature_run_id, str)
        or feature_run_id != feature_run_ids.get(normalized_variant)
        or not isinstance(repair_run_id, str)
        or not repair_run_id.strip()
        or not isinstance(splits_sha256, str)
        or re.fullmatch(r"[0-9a-fA-F]{64}", splits_sha256) is None
        or re.fullmatch(r"[0-9a-fA-F]{64}", bundle_hash) is None
        or not isinstance(feature_version, str)
        or not feature_version.strip()
    ):
        return {}
    return {
        "source_lineage": source_lineage,
        "source_run_id": source_lineage["source_run_id"],
        "data_version": data_version,
        "source_manifest_sha256": source_lineage["source_manifest_sha256"],
        "feature_run_ids": dict(feature_run_ids),
        "feature_run_id": feature_run_id,
        "repair_run_id": repair_run_id,
        "splits_artifact_sha256": splits_sha256,
        "bundle_hash": bundle_hash.lower(),
        "feature_version": feature_version,
    }


def _api_bundle_hash(
    source_path: Path,
    *,
    model_file_name: str,
    model_bytes: bytes,
    preprocess: dict[str, Any],
    threshold_cfg: dict[str, Any],
    metadata: dict[str, Any],
) -> str:
    """Reproduce the API ServingBundle hash for the loaded file or bundle directory."""
    names = ("metadata.json", model_file_name, "preprocess.json", "threshold.json")
    if source_path.is_dir():
        blobs = {
            name: (source_path / name).read_bytes()
            for name in names
            if (source_path / name).is_file()
        }
    else:
        blobs = {
            "metadata.json": json.dumps(metadata, sort_keys=True, separators=(",", ":")).encode(),
            model_file_name: model_bytes,
            "preprocess.json": json.dumps(preprocess, sort_keys=True, separators=(",", ":")).encode(),
            "threshold.json": json.dumps(threshold_cfg, sort_keys=True, separators=(",", ":")).encode(),
        }
    hashes = {name: hashlib.sha256(blob).hexdigest() for name, blob in blobs.items()}
    canonical = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


def _api_feature_version(preprocess: dict[str, Any], metadata: dict[str, Any], scenario: str) -> str:
    """Reproduce the API transform-version identifier used in score/SHAP parity checks."""
    declared = metadata.get("feature_version") or preprocess.get("feature_version")
    if isinstance(declared, str) and declared.strip():
        return declared.strip()
    contract = json.dumps(
        {"scenario": scenario, "preprocess": preprocess},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"transformer-sha256:{hashlib.sha256(contract).hexdigest()}"


def _shap_lineage_fields(bundle: Mapping[str, Any]) -> dict[str, Any]:
    metadata = bundle.get("lineage_metadata")
    if not isinstance(metadata, Mapping):
        return {}
    source_lineage = bundle.get("source_lineage")
    lineage_fields = _validated_serving_artifact_metadata(
        metadata=metadata,
        source_lineage=source_lineage if isinstance(source_lineage, dict) else None,
        variant=str(bundle.get("variant", "")),
        data_version=str(bundle.get("data_version", "")),
        bundle_hash=str(bundle.get("bundle_hash", "")),
        feature_version=str(bundle.get("feature_version", "")),
    )
    if not lineage_fields:
        return {}
    return lineage_fields | {
        "scenario": str(bundle.get("scenario", "")).strip().upper(),
        "target": str(bundle.get("target", "")).strip().upper(),
        "variant": str(bundle.get("variant", "")).strip().lower(),
    }


def _validate_shap_mongo_write(
    *,
    bundle: Mapping[str, Any],
    mongo_uri: str,
    mongo_db: str,
    spark_output_dir: Path,
    splits_path: Path,
    feature_df_override: pd.DataFrame | None,
    splits_df_override: pd.DataFrame | None,
) -> None:
    """Prevent a stale or synthetic SHAP run from replacing current Mongo rows."""
    if bundle.get("scenario") != "A" or bundle.get("target") != "M0":
        raise RuntimeError("Mongo SHAP publication only accepts the active serving scenario A / target M0.")
    if feature_df_override is not None or splits_df_override is not None:
        raise RuntimeError("Mongo SHAP publication does not accept in-memory feature or split overrides.")
    artifact_fields = _shap_lineage_fields(bundle)
    if not artifact_fields:
        raise RuntimeError("Mongo SHAP publication requires a fully lineage-bound serving bundle.")

    train_dir = str(PROJECT_DIR / "04_ml")
    if train_dir not in sys.path:
        sys.path.insert(0, train_dir)
    from train_spark import _resolve_training_source_metadata

    active_metadata = _resolve_training_source_metadata(
        mongo_uri,
        mongo_db,
        spark_output_dir,
        splits_path,
    )
    variant = str(bundle.get("variant", "")).strip().lower()
    if (
        artifact_fields["source_lineage"] != active_metadata["source_lineage"]
        or artifact_fields["feature_run_ids"] != active_metadata["feature_run_ids"]
        or artifact_fields["feature_run_id"] != active_metadata["feature_run_ids"].get(variant)
        or artifact_fields["repair_run_id"] != active_metadata["repair_run_id"]
        or artifact_fields["splits_artifact_sha256"] != active_metadata["splits_artifact_sha256"]
        or str(bundle.get("data_version", "")) != active_metadata["source_lineage"]["source_data_version"]
    ):
        raise RuntimeError("Serving bundle lineage is stale relative to the active Olist training generation.")

RAW_MINIMAL_REQUIRED_A: tuple[str, ...] = (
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
)
RAW_MINIMAL_REQUIRED_B: tuple[str, ...] = RAW_MINIMAL_REQUIRED_A + (
    "delivery_days",
    "delay_days",
    "is_late",
)


def _resolve_active_bundle_dir(models_dir: Path) -> Path | None:
    """Resolve active extracted model directory under `models_dir`, or None."""
    if not models_dir.is_dir():
        return None

    def _has_bundle(d: Path) -> bool:
        return (
            (d / "preprocess.json").is_file()
            and (d / "threshold.json").is_file()
            and ((d / "model.json").is_file() or (d / "model.joblib").is_file())
        )

    active_file = models_dir / "active.json"
    if active_file.is_file():
        try:
            active_meta = json.loads(active_file.read_text(encoding="utf-8"))
            candidate = models_dir / str(active_meta.get("active_model", ""))
            if candidate.is_dir() and _has_bundle(candidate):
                return candidate
        except (OSError, ValueError):
            pass

    if _has_bundle(models_dir):
        return models_dir

    for sub in sorted(p for p in models_dir.iterdir() if p.is_dir()):
        if _has_bundle(sub):
            return sub
    return None


def load_serializable_bundle_payload(
    models_dir: Path,
    *,
    scenario_override: str | None = None,
    target_override: str | None = None,
    variant_override: str | None = None,
) -> dict[str, Any]:
    """Load serving bundle into strictly serializable primitives (`bytes`, `str`, `float`, `int`)."""
    if models_dir.is_file() and models_dir.suffix == ".pt":
        pt_path: Path | None = models_dir
        bundle_dir: Path | None = None
    else:
        bundle_dir = _resolve_active_bundle_dir(models_dir)
        pt_candidate = models_dir / "best.pt"
        pt_path = pt_candidate if bundle_dir is None and pt_candidate.is_file() else None

    if bundle_dir is not None:
        preprocess = json.loads((bundle_dir / "preprocess.json").read_text(encoding="utf-8"))
        threshold_cfg = json.loads((bundle_dir / "threshold.json").read_text(encoding="utf-8"))
        meta_path = bundle_dir / "metadata.json"
        metadata = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
        json_model = bundle_dir / "model.json"
        joblib_model = bundle_dir / "model.joblib"
        if json_model.is_file():
            model_file_name = "model.json"
            model_bytes = json_model.read_bytes()
            default_family = "xgboost"
        elif joblib_model.is_file():
            model_file_name = "model.joblib"
            model_bytes = joblib_model.read_bytes()
            default_family = "random_forest"
        else:
            raise FileNotFoundError(f"No model.json or model.joblib found in {bundle_dir}.")
        source_label = str(bundle_dir)
        model_id_default = bundle_dir.name
    elif pt_path is not None:
        ckpt = load_pt_checkpoint(pt_path)
        if ckpt.get("format_version") != CHECKPOINT_FORMAT_VERSION:
            raise ValueError(
                f"Unexpected checkpoint format_version in {pt_path}: {ckpt.get('format_version')!r}"
            )
        raw_bytes = ckpt.get("model_bytes")
        if not isinstance(raw_bytes, (bytes, bytearray)):
            raise ValueError(f"Checkpoint {pt_path} missing raw `model_bytes`.")
        model_bytes = bytes(raw_bytes)
        model_file_name = str(ckpt.get("model_file", "model.json"))
        preprocess = dict(ckpt["preprocess"])
        threshold_cfg = dict(ckpt["threshold"])
        metadata = dict(ckpt.get("metadata") or {})
        default_family = "xgboost" if model_file_name.endswith(".json") else "random_forest"
        source_label = str(pt_path)
        model_id_default = str(ckpt.get("model_id", "best"))
    else:
        raise FileNotFoundError(f"No valid serving bundle or best.pt found under {models_dir}.")

    model_id = str(metadata.get("model_id", model_id_default))
    model_family = str(metadata.get("model_family", default_family))
    scenario = (scenario_override or str(metadata.get("scenario", "A"))).strip().upper()
    target = (target_override or str(metadata.get("target", "M0"))).strip().upper()
    variant = (variant_override or str(metadata.get("variant", "clean"))).strip().lower()
    if scenario not in {"A", "B"}:
        raise ValueError(f"Unsupported scenario {scenario!r}; expected 'A' or 'B'.")
    if target not in {"M0", "M1"}:
        raise ValueError(f"Unsupported target {target!r}; expected 'M0' or 'M1'.")
    if variant not in {"clean", "raw"}:
        raise ValueError(f"Unsupported variant {variant!r}; expected 'clean' or 'raw'.")

    best_iter_raw = metadata.get("hyperparameters", {}).get("best_iteration")
    best_iteration = int(best_iter_raw) if best_iter_raw is not None else None
    brier_raw = threshold_cfg.get("brier_test")
    brier_score = float(brier_raw) if brier_raw is not None else None
    source_path_obj = Path(source_label)
    source_lineage = _validated_source_lineage(metadata.get("source_lineage"))
    bundle_hash = _api_bundle_hash(
        source_path_obj,
        model_file_name=model_file_name,
        model_bytes=model_bytes,
        preprocess=preprocess,
        threshold_cfg=threshold_cfg,
        metadata=metadata,
    )
    feature_version = _api_feature_version(preprocess, metadata, scenario)
    lineage_metadata = {
        key: metadata.get(key)
        for key in (
            "feature_run_ids",
            "feature_run_id",
            "repair_run_id",
            "splits_artifact_sha256",
        )
    }

    return {
        "source_path": source_label,
        "model_id": model_id,
        "model_family": model_family,
        "model_file_name": model_file_name,
        "model_bytes": model_bytes,
        "preprocess_json": json.dumps(preprocess, ensure_ascii=False),
        "preprocess": preprocess,
        "threshold": float(threshold_cfg["threshold"]),
        "brier_score": brier_score,
        "best_iteration": best_iteration,
        "scenario": scenario,
        "target": target,
        "variant": variant,
        "data_version": str(threshold_cfg.get("data_version", metadata.get("data_version", "1"))),
        "source_lineage": source_lineage,
        "lineage_metadata": lineage_metadata,
        "bundle_hash": bundle_hash,
        "feature_version": feature_version,
    }


def resolve_logical_feature_order(preprocess: Mapping[str, Any], scenario: str) -> list[str]:
    """Return ordered list of logical feature names (12 in Scenario A, 15 in Scenario B)."""
    ordered = (
        preprocess["scenario_b_features"] if scenario == "B" else preprocess["scenario_a_features"]
    )
    cat_prefixes = tuple(preprocess.get("categorical_features", []))
    logical_order: list[str] = []
    seen: set[str] = set()
    for col in ordered:
        matched_cat = next((c for c in cat_prefixes if col.startswith(f"{c}__")), None)
        logical = matched_cat if matched_cat is not None else col
        if logical not in seen:
            seen.add(logical)
            logical_order.append(logical)
    return logical_order


def _normalize_input_aliases_pandas(df: pd.DataFrame, preprocess: Mapping[str, Any]) -> pd.DataFrame:
    """Ensure optional alias columns (`category`, derived `same_state_flag`) match FeatureTransformer."""
    work = df.copy()
    if "most_expensive_item_category" not in work.columns and "category" in work.columns:
        work["most_expensive_item_category"] = work["category"]
    elif "category" in work.columns:
        missing_mask = work["most_expensive_item_category"].isna() | (
            work["most_expensive_item_category"].astype(str).str.strip() == ""
        )
        work.loc[missing_mask, "most_expensive_item_category"] = work.loc[missing_mask, "category"]

    if "same_state_flag" not in work.columns:
        if "customer_state" in work.columns and "seller_state" in work.columns:
            c_state = work["customer_state"].astype(str).str.strip().str.upper()
            s_state = work["seller_state"].astype(str).str.strip().str.upper()
            valid = (
                work["customer_state"].notna()
                & work["seller_state"].notna()
                & (c_state != "")
                & (s_state != "")
            )
            median = float(preprocess.get("numeric_medians", {}).get("same_state_flag", 0.0))
            work["same_state_flag"] = np.where(valid, (c_state == s_state).astype(float), median)

    for required_col in ("customer_state", "most_expensive_item_category", "main_payment_method"):
        if required_col not in work.columns:
            work[required_col] = None
    return work


def _extract_batch_shap_matrix(explainer: Any, X: np.ndarray) -> tuple[float, np.ndarray]:
    """Extract scalar base_value and `(n_rows, n_features)` positive-class SHAP matrix."""
    raw_shap = explainer.shap_values(X)
    if isinstance(raw_shap, list):
        shap_mat = np.asarray(raw_shap[1], dtype=np.float64)
        ev = explainer.expected_value
        base = (
            float(ev[1])
            if isinstance(ev, (list, tuple, np.ndarray)) and len(ev) > 1
            else float(np.asarray(ev, dtype=np.float64).reshape(-1)[0])
        )
        return base, shap_mat

    arr = np.asarray(raw_shap, dtype=np.float64)
    if arr.ndim == 3 and arr.shape[-1] == 2:
        ev = np.asarray(explainer.expected_value, dtype=np.float64).reshape(-1)
        base = float(ev[1]) if ev.size > 1 else float(ev[0])
        return base, arr[:, :, 1]

    ev = np.asarray(explainer.expected_value, dtype=np.float64).reshape(-1)
    return float(ev[0]), arr


def _compute_batch_shap_dataframe(
    pdf: pd.DataFrame,
    *,
    estimator: Any,
    explainer: Any,
    preprocess: Mapping[str, Any],
    model_family: str,
    scenario: str,
    target_col: str,
    best_iteration: int | None,
    logical_features: Sequence[str],
    cat_features: Sequence[str],
    feature_names: Sequence[str],
    transform_fn: Any,
) -> pd.DataFrame:
    """Transform a pandas batch, run TreeExplainer, verify additivity, and group SHAP columns."""
    import xgboost as xgb

    work = _normalize_input_aliases_pandas(pdf, preprocess)
    transformed_df = transform_fn(work, preprocess, scenario=scenario, return_numpy=False)
    X = transformed_df[list(feature_names)].to_numpy(dtype=np.float64)

    if isinstance(estimator, xgb.Booster):
        dmat = xgb.DMatrix(X, feature_names=list(feature_names))
        bi_attr = estimator.attr("best_iteration")
        bi = int(bi_attr) if bi_attr is not None else best_iteration
        iter_kw = {"iteration_range": (0, bi + 1)} if bi is not None else {}
        probs = np.clip(np.asarray(estimator.predict(dmat, **iter_kw), dtype=np.float64), 0.0, 1.0)
        raw_margins = np.asarray(estimator.predict(dmat, output_margin=True, **iter_kw), dtype=np.float64)
    else:
        prob_arr = np.asarray(estimator.predict_proba(X), dtype=np.float64)
        probs = np.clip(prob_arr[:, 1] if prob_arr.ndim == 2 and prob_arr.shape[1] >= 2 else prob_arr.reshape(-1), 0.0, 1.0)
        raw_margins = probs

    base_value, shap_mat = _extract_batch_shap_matrix(explainer, X)
    row_sums = base_value + np.sum(shap_mat, axis=1)
    additivity_error = np.abs(row_sums - raw_margins)
    if model_family == "xgboost":
        prob_error = np.abs(expit(row_sums) - probs)
    else:
        prob_error = np.abs(row_sums - probs)

    # Map one-hot column indices to each logical feature once per batch
    cat_set = set(cat_features)
    group_indices: dict[str, list[int]] = {feat: [] for feat in logical_features}
    for idx, fname in enumerate(feature_names):
        matched = next((c for c in cat_features if fname.startswith(f"{c}__")), None)
        logical = matched if matched is not None else fname
        if logical in group_indices:
            group_indices[logical].append(idx)

    grouped_phi: dict[str, np.ndarray] = {}
    for logical in logical_features:
        idxs = group_indices[logical]
        grouped_phi[logical] = np.sum(shap_mat[:, idxs], axis=1) if len(idxs) > 1 else shap_mat[:, idxs[0]]

    # Resolve display values matching `api/app/ml/explainers.py`
    display_cols: dict[str, list[Any]] = {}
    for logical in logical_features:
        if logical == "most_expensive_item_category":
            raw_vals = work["most_expensive_item_category"].tolist()
            display_cols[logical] = [
                str(v).strip() if (v is not None and not pd.isna(v) and str(v).strip() != "") else "other"
                for v in raw_vals
            ]
        elif logical in {"customer_state", "main_payment_method"}:
            raw_vals = work[logical].tolist()
            display_cols[logical] = [
                str(v).strip() if (v is not None and not pd.isna(v) and str(v).strip() != "") else "other"
                for v in raw_vals
            ]
        else:
            display_cols[logical] = [round(float(v), 4) for v in transformed_df[logical].tolist()]

    n_rows = len(work)
    contributions_json_list: list[str] = []
    for row_idx in range(n_rows):
        row_items = []
        for logical in logical_features:
            phi = float(grouped_phi[logical][row_idx])
            row_items.append(
                {
                    "feature": logical,
                    "label": FEATURE_LABELS_VI.get(logical, logical),
                    "display_value": display_cols[logical][row_idx],
                    "shap_value": round(phi, 6),
                    "abs_shap": round(abs(phi), 6),
                    "direction": "increase_risk" if phi >= 0.0 else "decrease_risk",
                }
            )
        row_items.sort(key=lambda item: item["abs_shap"], reverse=True)
        contributions_json_list.append(json.dumps(row_items, ensure_ascii=False))

    y_true_arr = pd.to_numeric(work[target_col], errors="coerce").fillna(-1).astype(np.int32).to_numpy()
    out_data: dict[str, Any] = {
        "order_id": work["order_id"].astype(str).tolist(),
        "y_true": y_true_arr,
        "risk_score": probs.astype(np.float64),
        "raw_output": raw_margins.astype(np.float64),
        "base_value": np.full(n_rows, float(base_value), dtype=np.float64),
        "additivity_error": additivity_error.astype(np.float64),
        "prob_error": prob_error.astype(np.float64),
        "contributions_json": contributions_json_list,
    }
    for logical in logical_features:
        out_data[f"phi__{logical}"] = grouped_phi[logical].astype(np.float64)
        if logical in cat_set:
            out_data[f"val__{logical}"] = [str(v) for v in display_cols[logical]]
        else:
            out_data[f"val__{logical}"] = np.asarray(display_cols[logical], dtype=np.float64)

    return pd.DataFrame(out_data)


def _build_map_in_pandas_worker(
    *,
    model_bytes: bytes,
    model_file_name: str,
    model_family: str,
    preprocess_json: str,
    best_iteration: int | None,
    scenario: str,
    target_col: str,
    logical_features: tuple[str, ...],
    cat_features: tuple[str, ...],
    feature_names: tuple[str, ...],
    project_dir_str: str,
):
    """Return a pure-primitive-closure iterator mapper safe for PySpark + Python 3.14 cloudpickle."""

    def _compute_partition(iterator: Iterator[pd.DataFrame]) -> Iterator[pd.DataFrame]:
        import importlib as _imp
        import io as _io
        import json as _json
        import sys as _sys

        import joblib as _joblib
        import numpy as _np
        import pandas as _pd
        import shap as _shap
        import xgboost as _xgb
        from scipy.special import expit as _expit

        if project_dir_str not in _sys.path:
            _sys.path.insert(0, project_dir_str)

        _trans_mod = _imp.import_module("02_spark.transformers")
        _transform_fn = _trans_mod.transform_dataframe
        preprocess = _json.loads(preprocess_json)

        if model_file_name.endswith(".json"):
            estimator: Any = _xgb.Booster()
            estimator.load_model(bytearray(model_bytes))
            if best_iteration is not None and estimator.attr("best_iteration") is None:
                estimator.set_attr(best_iteration=str(best_iteration))
        else:
            estimator = _joblib.load(_io.BytesIO(model_bytes))
        explainer = _shap.TreeExplainer(estimator)

        labels_vi: dict[str, str] = {
            "item_count": "Số mặt hàng",
            "seller_count": "Số người bán",
            "total_price": "Tổng tiền hàng (BRL)",
            "total_freight": "Tổng phí vận chuyển (BRL)",
            "freight_ratio": "Tỷ lệ phí ship / giá hàng",
            "max_distance_km": "Khoảng cách vận chuyển (km)",
            "est_days": "Số ngày giao dự kiến",
            "same_state_flag": "Giao cùng bang",
            "max_installments": "Số kỳ trả góp tối đa",
            "customer_state": "Bang người mua",
            "most_expensive_item_category": "Danh mục sản phẩm chính",
            "main_payment_method": "Phương thức thanh toán chính",
            "delivery_days": "Số ngày giao thực tế",
            "delay_days": "Số ngày trễ hạn",
            "is_late": "Cờ giao trễ",
        }
        cat_set = set(cat_features)
        group_indices: dict[str, list[int]] = {feat: [] for feat in logical_features}
        for idx, fname in enumerate(feature_names):
            matched = next((c for c in cat_features if fname.startswith(f"{c}__")), None)
            logical = matched if matched is not None else fname
            if logical in group_indices:
                group_indices[logical].append(idx)

        for pdf in iterator:
            if pdf.empty:
                continue

            work = pdf.copy()
            if "most_expensive_item_category" not in work.columns and "category" in work.columns:
                work["most_expensive_item_category"] = work["category"]
            elif "category" in work.columns:
                missing_mask = work["most_expensive_item_category"].isna() | (
                    work["most_expensive_item_category"].astype(str).str.strip() == ""
                )
                work.loc[missing_mask, "most_expensive_item_category"] = work.loc[missing_mask, "category"]

            if "same_state_flag" not in work.columns:
                if "customer_state" in work.columns and "seller_state" in work.columns:
                    c_state = work["customer_state"].astype(str).str.strip().str.upper()
                    s_state = work["seller_state"].astype(str).str.strip().str.upper()
                    valid = (
                        work["customer_state"].notna()
                        & work["seller_state"].notna()
                        & (c_state != "")
                        & (s_state != "")
                    )
                    median = float(preprocess.get("numeric_medians", {}).get("same_state_flag", 0.0))
                    work["same_state_flag"] = _np.where(valid, (c_state == s_state).astype(float), median)

            for req_col in ("customer_state", "most_expensive_item_category", "main_payment_method"):
                if req_col not in work.columns:
                    work[req_col] = None

            transformed_df = _transform_fn(work, preprocess, scenario=scenario, return_numpy=False)
            X = transformed_df[list(feature_names)].to_numpy(dtype=_np.float64)

            if isinstance(estimator, _xgb.Booster):
                dmat = _xgb.DMatrix(X, feature_names=list(feature_names))
                bi_attr = estimator.attr("best_iteration")
                bi = int(bi_attr) if bi_attr is not None else best_iteration
                iter_kw = {"iteration_range": (0, bi + 1)} if bi is not None else {}
                probs = _np.clip(
                    _np.asarray(estimator.predict(dmat, **iter_kw), dtype=_np.float64),
                    0.0,
                    1.0,
                )
                raw_margins = _np.asarray(
                    estimator.predict(dmat, output_margin=True, **iter_kw),
                    dtype=_np.float64,
                )
            else:
                prob_arr = _np.asarray(estimator.predict_proba(X), dtype=_np.float64)
                probs = _np.clip(
                    prob_arr[:, 1] if prob_arr.ndim == 2 and prob_arr.shape[1] >= 2 else prob_arr.reshape(-1),
                    0.0,
                    1.0,
                )
                raw_margins = probs

            raw_shap = explainer.shap_values(X)
            if isinstance(raw_shap, list):
                shap_mat = _np.asarray(raw_shap[1], dtype=_np.float64)
                ev = explainer.expected_value
                base_val = (
                    float(ev[1])
                    if isinstance(ev, (list, tuple, _np.ndarray)) and len(ev) > 1
                    else float(_np.asarray(ev, dtype=_np.float64).reshape(-1)[0])
                )
            else:
                arr = _np.asarray(raw_shap, dtype=_np.float64)
                if arr.ndim == 3 and arr.shape[-1] == 2:
                    shap_mat = arr[:, :, 1]
                    ev = _np.asarray(explainer.expected_value, dtype=_np.float64).reshape(-1)
                    base_val = float(ev[1]) if ev.size > 1 else float(ev[0])
                else:
                    shap_mat = arr
                    ev = _np.asarray(explainer.expected_value, dtype=_np.float64).reshape(-1)
                    base_val = float(ev[0])

            row_sums = base_val + _np.sum(shap_mat, axis=1)
            additivity_err = _np.abs(row_sums - raw_margins)
            prob_err = (
                _np.abs(_expit(row_sums) - probs)
                if model_family == "xgboost"
                else _np.abs(row_sums - probs)
            )

            grouped_phi: dict[str, _np.ndarray] = {}
            for logical in logical_features:
                idxs = group_indices[logical]
                grouped_phi[logical] = (
                    _np.sum(shap_mat[:, idxs], axis=1) if len(idxs) > 1 else shap_mat[:, idxs[0]]
                )

            display_cols: dict[str, list[Any]] = {}
            for logical in logical_features:
                if logical == "most_expensive_item_category":
                    raw_vals = work["most_expensive_item_category"].tolist()
                    display_cols[logical] = [
                        str(v).strip() if (v is not None and not _pd.isna(v) and str(v).strip() != "") else "other"
                        for v in raw_vals
                    ]
                elif logical in {"customer_state", "main_payment_method"}:
                    raw_vals = work[logical].tolist()
                    display_cols[logical] = [
                        str(v).strip() if (v is not None and not _pd.isna(v) and str(v).strip() != "") else "other"
                        for v in raw_vals
                    ]
                else:
                    display_cols[logical] = [round(float(v), 4) for v in transformed_df[logical].tolist()]

            n_rows = len(work)
            contributions_json_list: list[str] = []
            for r_i in range(n_rows):
                items = []
                for logical in logical_features:
                    phi = float(grouped_phi[logical][r_i])
                    items.append(
                        {
                            "feature": logical,
                            "label": labels_vi.get(logical, logical),
                            "display_value": display_cols[logical][r_i],
                            "shap_value": round(phi, 6),
                            "abs_shap": round(abs(phi), 6),
                            "direction": "increase_risk" if phi >= 0.0 else "decrease_risk",
                        }
                    )
                items.sort(key=lambda row: row["abs_shap"], reverse=True)
                contributions_json_list.append(_json.dumps(items, ensure_ascii=False))

            y_true_arr = _pd.to_numeric(work[target_col], errors="coerce").fillna(-1).astype(_np.int32).to_numpy()
            out_data: dict[str, Any] = {
                "order_id": work["order_id"].astype(str).tolist(),
                "y_true": y_true_arr,
                "risk_score": probs.astype(_np.float64),
                "raw_output": raw_margins.astype(_np.float64),
                "base_value": _np.full(n_rows, float(base_val), dtype=_np.float64),
                "additivity_error": additivity_err.astype(_np.float64),
                "prob_error": prob_err.astype(_np.float64),
                "contributions_json": contributions_json_list,
            }
            for logical in logical_features:
                out_data[f"phi__{logical}"] = grouped_phi[logical].astype(_np.float64)
                if logical in cat_set:
                    out_data[f"val__{logical}"] = [str(v) for v in display_cols[logical]]
                else:
                    out_data[f"val__{logical}"] = _np.asarray(display_cols[logical], dtype=_np.float64)

            yield _pd.DataFrame(out_data)

    return _compute_partition


def _build_map_output_schema(logical_features: Sequence[str], cat_features: Sequence[str]):
    """Build explicit PySpark SQL StructType schema for `mapInPandas` output."""
    from pyspark.sql.types import DoubleType, IntegerType, StringType, StructField, StructType

    cat_set = set(cat_features)
    fields = [
        StructField("order_id", StringType(), False),
        StructField("y_true", IntegerType(), False),
        StructField("risk_score", DoubleType(), False),
        StructField("raw_output", DoubleType(), False),
        StructField("base_value", DoubleType(), False),
        StructField("additivity_error", DoubleType(), False),
        StructField("prob_error", DoubleType(), False),
        StructField("contributions_json", StringType(), False),
    ]
    for logical in logical_features:
        fields.append(StructField(f"phi__{logical}", DoubleType(), False))
        fields.append(
            StructField(
                f"val__{logical}",
                StringType() if logical in cat_set else DoubleType(),
                False,
            )
        )
    return StructType(fields)


def _load_test_dataframe_pandas(
    *,
    variant: str,
    target: str,
    scenario: str,
    spark_output_dir: Path,
    splits_path: Path,
    feature_df_override: pd.DataFrame | None = None,
    splits_df_override: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, str]:
    """Load test-split features joined with `splits.parquet` (`split_stratified` or `split`)."""
    target_col = "low_score_m0" if target == "M0" else "low_score_m1"

    if feature_df_override is not None:
        feat_df = feature_df_override.copy()
    else:
        fname = (
            "order_features_clean_orders.parquet"
            if variant == "clean"
            else "order_features_orders.parquet"
        )
        parquet_path = spark_output_dir / fname
        if not parquet_path.exists():
            raise FileNotFoundError(f"Feature Parquet not found: {parquet_path}")
        feat_df = pd.read_parquet(parquet_path)

    if splits_df_override is not None:
        sp_df = splits_df_override.copy()
    else:
        if not splits_path.exists():
            raise FileNotFoundError(f"Splits Parquet not found: {splits_path}")
        sp_df = pd.read_parquet(splits_path)

    split_col = "split_stratified" if "split_stratified" in sp_df.columns else "split"
    if split_col not in sp_df.columns:
        raise ValueError(f"Splits DataFrame missing `split` or `split_stratified`: {sp_df.columns.tolist()}")

    feat_df["order_id"] = feat_df["order_id"].astype(str)
    sp_df["order_id"] = sp_df["order_id"].astype(str)

    test_ids = sp_df[sp_df[split_col] == "test"][["order_id", split_col]].drop_duplicates("order_id")
    joined = feat_df.merge(test_ids, on="order_id", how="inner")

    joined[target_col] = pd.to_numeric(joined[target_col], errors="coerce")
    joined = joined[joined[target_col].isin([0, 1])].copy()
    joined[target_col] = joined[target_col].astype(int)

    if variant == "raw":
        req = RAW_MINIMAL_REQUIRED_B if scenario == "B" else RAW_MINIMAL_REQUIRED_A
        joined = joined.dropna(subset=[c for c in req if c in joined.columns]).copy()

    # Keep only deterministic feature/id/target columns (no timestamp cols into Arrow)
    keep_cols = [
        "order_id",
        target_col,
        "customer_state",
        "seller_state",
        "most_expensive_item_category",
        "category",
        "main_payment_method",
        "item_count",
        "seller_count",
        "total_price",
        "total_freight",
        "freight_ratio",
        "max_distance_km",
        "est_days",
        "same_state_flag",
        "max_installments",
        "delivery_days",
        "delay_days",
        "is_late",
    ]
    selected = [c for c in keep_cols if c in joined.columns]
    result = joined[selected].sort_values("order_id").reset_index(drop=True)
    if result.empty:
        raise ValueError("Test split is empty after joining features with splits and filtering valid labels.")
    return result, target_col


def _run_sequential_benchmark(
    *,
    test_pdf: pd.DataFrame,
    bundle: Mapping[str, Any],
    target_col: str,
    logical_features: Sequence[str],
    cat_features: Sequence[str],
    feature_names: Sequence[str],
    seq_limit: int | None,
    batch_size: int = 2048,
) -> dict[str, Any]:
    """Run clean single-process sequential TreeExplainer SHAP benchmark on test rows."""
    import xgboost as xgb
    import shap

    n_total = len(test_pdf)
    if seq_limit is None or seq_limit <= 0:
        sample_n = n_total if n_total <= 20_000 else 20_000
    else:
        sample_n = min(int(seq_limit), n_total)

    sample_df = test_pdf.iloc[:sample_n].reset_index(drop=True)
    preprocess = bundle["preprocess"]

    t0 = time.perf_counter()
    if bundle["model_file_name"].endswith(".json"):
        estimator: Any = xgb.Booster()
        estimator.load_model(bytearray(bundle["model_bytes"]))
        if bundle["best_iteration"] is not None and estimator.attr("best_iteration") is None:
            estimator.set_attr(best_iteration=str(bundle["best_iteration"]))
        estimator.set_param({"nthread": 1})
        seq_single_thread = True
    else:
        estimator = joblib.load(io.BytesIO(bundle["model_bytes"]))
        if hasattr(estimator, "n_jobs"):
            estimator.n_jobs = 1
        seq_single_thread = True

    explainer = shap.TreeExplainer(estimator)
    processed = 0
    for start in range(0, sample_n, batch_size):
        chunk = sample_df.iloc[start : start + batch_size]
        out_chunk = _compute_batch_shap_dataframe(
            chunk,
            estimator=estimator,
            explainer=explainer,
            preprocess=preprocess,
            model_family=bundle["model_family"],
            scenario=bundle["scenario"],
            target_col=target_col,
            best_iteration=bundle["best_iteration"],
            logical_features=logical_features,
            cat_features=cat_features,
            feature_names=feature_names,
            transform_fn=_transformers_mod.transform_dataframe,
        )
        processed += len(out_chunk)
    elapsed = max(1e-6, time.perf_counter() - t0)
    rows_per_sec = float(processed) / elapsed
    est_full_seconds = (
        elapsed if processed == n_total else float(n_total) / rows_per_sec
    )
    return {
        "sequential_sample_size": int(processed),
        "sequential_is_full_test": bool(processed == n_total),
        "sequential_nthread_1": seq_single_thread,
        "sequential_elapsed_seconds": round(elapsed, 4),
        "sequential_estimated_full_seconds": round(est_full_seconds, 4),
        "sequential_rows_per_sec": round(rows_per_sec, 2),
    }


def _assign_outcome_group(y_true: np.ndarray, alert: np.ndarray) -> np.ndarray:
    """Vectorized assignment of `{"TP", "FP", "FN", "TN"}`."""
    return np.where(
        (y_true == 1) & alert,
        "TP",
        np.where(
            (y_true == 0) & alert,
            "FP",
            np.where((y_true == 1) & (~alert), "FN", "TN"),
        ),
    )


def _deterministic_sample_indices(
    outcome_groups: np.ndarray,
    max_samples: int,
    seed: int = 42,
) -> np.ndarray:
    """Select up to `max_samples` deterministic indices stratified by outcome_group."""
    n = len(outcome_groups)
    if n <= max_samples:
        return np.arange(n, dtype=int)

    rng = np.random.default_rng(seed)
    chosen: list[np.ndarray] = []
    for grp in ("TP", "FP", "FN", "TN"):
        grp_idx = np.flatnonzero(outcome_groups == grp)
        if grp_idx.size == 0:
            continue
        quota = max(1, int(round(max_samples * (grp_idx.size / n))))
        take = min(grp_idx.size, quota)
        chosen.append(rng.choice(grp_idx, size=take, replace=False))

    combined = np.sort(np.unique(np.concatenate(chosen))) if chosen else np.arange(n)
    if len(combined) > max_samples:
        combined = np.sort(rng.choice(combined, size=max_samples, replace=False))
    elif len(combined) < max_samples:
        remaining = np.setdiff1d(np.arange(n), combined, assume_unique=True)
        need = min(len(remaining), max_samples - len(combined))
        if need > 0:
            extra = rng.choice(remaining, size=need, replace=False)
            combined = np.sort(np.concatenate([combined, extra]))
    return combined


def _build_shap_summaries(
    *,
    result_pdf: pd.DataFrame,
    bundle: Mapping[str, Any],
    logical_features: Sequence[str],
    cat_features: Sequence[str],
    spark_elapsed: float,
    spark_partitions: int,
    seq_bench: Mapping[str, Any],
    additivity_atol: float = 1e-4,
    beeswarm_limit: int = 2000,
    dependence_limit: int = 400,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Construct compact `shap_summary` documents and `shap_summary.json` payload."""
    n_test = int(len(result_pdf))
    threshold = float(bundle["threshold"])
    y_true = result_pdf["y_true"].to_numpy(dtype=np.int64)
    risk_score = result_pdf["risk_score"].to_numpy(dtype=np.float64)
    raw_output = result_pdf["raw_output"].to_numpy(dtype=np.float64)
    alert = risk_score >= threshold
    outcome_groups = _assign_outcome_group(y_true, alert)
    result_pdf["alert"] = alert
    result_pdf["outcome_group"] = outcome_groups

    max_raw_err = float(result_pdf["additivity_error"].max())
    max_prob_err = float(result_pdf["prob_error"].max())
    mean_raw_err = float(result_pdf["additivity_error"].mean())
    base_value = float(result_pdf["base_value"].iloc[0])
    shap_space = "log_odds" if bundle["model_family"] == "xgboost" else "probability"

    additivity = {
        "verified": bool(max_raw_err <= additivity_atol),
        "tolerance": float(additivity_atol),
        "max_raw_error": max_raw_err,
        "mean_raw_error": mean_raw_err,
        "max_prob_error": max_prob_err,
        "base_value": round(base_value, 6),
        "shap_space": shap_space,
    }
    if not additivity["verified"]:
        raise AssertionError(
            f"SHAP additivity verification failed across test set: max_raw_error={max_raw_err:.3e} > {additivity_atol}"
        )

    # 1. Global importance
    cat_set = set(cat_features)
    phi_cols = {feat: result_pdf[f"phi__{feat}"].to_numpy(dtype=np.float64) for feat in logical_features}
    raw_importance = []
    for feat in logical_features:
        arr = phi_cols[feat]
        raw_importance.append(
            {
                "feature": feat,
                "label": FEATURE_LABELS_VI.get(feat, feat),
                "is_categorical": feat in cat_set,
                "mean_abs_shap": float(np.mean(np.abs(arr))),
                "mean_shap": float(np.mean(arr)),
                "std_shap": float(np.std(arr)),
            }
        )
    raw_importance.sort(key=lambda r: r["mean_abs_shap"], reverse=True)
    total_mean_abs = sum(r["mean_abs_shap"] for r in raw_importance)
    global_features = [
        {
            "rank": idx + 1,
            "feature": row["feature"],
            "label": row["label"],
            "is_categorical": row["is_categorical"],
            "mean_abs_shap": round(row["mean_abs_shap"], 6),
            "mean_shap": round(row["mean_shap"], 6),
            "std_shap": round(row["std_shap"], 6),
            "share_pct": round((row["mean_abs_shap"] / total_mean_abs * 100.0) if total_mean_abs > 0 else 0.0, 4),
        }
        for idx, row in enumerate(raw_importance)
    ]
    ordered_by_importance = [row["feature"] for row in global_features]

    common_meta = {
        "model_id": bundle["model_id"],
        "model_family": bundle["model_family"],
        "shap_space": shap_space,
        "scenario": bundle["scenario"],
        "target": bundle["target"],
        "variant": bundle["variant"],
        "n_test": n_test,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    source_lineage = _validated_source_lineage(bundle.get("source_lineage"))
    if source_lineage is not None:
        common_meta["source_lineage"] = source_lineage
    common_meta.update(_shap_lineage_fields(bundle))

    doc_global = {
        "doc_type": "global_importance",
        **common_meta,
        "threshold": round(threshold, 6),
        "base_value": round(base_value, 6),
        "additivity": additivity,
        "features": global_features,
    }

    # 2. Beeswarm sample (<= 2000 rows)
    bee_idx = _deterministic_sample_indices(outcome_groups, max_samples=min(beeswarm_limit, n_test), seed=42)
    bee_samples = []
    for i in bee_idx:
        vals_map: dict[str, Any] = {}
        shaps_map: dict[str, float] = {}
        for feat in ordered_by_importance:
            raw_v = result_pdf[f"val__{feat}"].iloc[i]
            vals_map[feat] = str(raw_v) if feat in cat_set else round(float(raw_v), 4)
            shaps_map[feat] = round(float(phi_cols[feat][i]), 5)
        bee_samples.append(
            {
                "order_id": str(result_pdf["order_id"].iloc[i]),
                "y_true": int(y_true[i]),
                "risk_score": round(float(risk_score[i]), 5),
                "outcome_group": str(outcome_groups[i]),
                "values": vals_map,
                "shaps": shaps_map,
            }
        )
    doc_beeswarm = {
        "doc_type": "beeswarm_sample",
        **common_meta,
        "sample_size": len(bee_samples),
        "features": ordered_by_importance,
        "samples": bee_samples,
    }

    # 3. Dependence scatter (<= 400 points per key feature)
    numeric_logical = [f for f in ordered_by_importance if f not in cat_set]
    key_dep_features = numeric_logical[: min(8, len(numeric_logical))]
    dep_idx = _deterministic_sample_indices(outcome_groups, max_samples=min(dependence_limit, n_test), seed=1024)
    dep_by_feature: dict[str, Any] = {}
    for feat in key_dep_features:
        # Choose strongest partner feature by |corr| with phi[feat] among numeric features
        best_partner = next((c for c in numeric_logical if c != feat), feat)
        best_corr = -1.0
        target_phi = phi_cols[feat]
        for cand in numeric_logical:
            if cand == feat:
                continue
            cand_vals = result_pdf[f"val__{cand}"].to_numpy(dtype=np.float64)
            if np.std(cand_vals) < 1e-12 or np.std(target_phi) < 1e-12:
                continue
            corr = abs(float(np.corrcoef(cand_vals, target_phi)[0, 1]))
            if np.isfinite(corr) and corr > best_corr:
                best_corr = corr
                best_partner = cand

        x_vals = result_pdf[f"val__{feat}"].to_numpy(dtype=np.float64)
        c_vals = result_pdf[f"val__{best_partner}"].to_numpy(dtype=np.float64)
        pts = [
            {
                "x": round(float(x_vals[i]), 4),
                "shap": round(float(target_phi[i]), 5),
                "color": round(float(c_vals[i]), 4),
                "y_true": int(y_true[i]),
                "risk_score": round(float(risk_score[i]), 5),
            }
            for i in dep_idx
        ]
        dep_by_feature[feat] = {
            "feature": feat,
            "label": FEATURE_LABELS_VI.get(feat, feat),
            "color_feature": best_partner,
            "color_label": FEATURE_LABELS_VI.get(best_partner, best_partner),
            "points": pts,
        }

    doc_dependence = {
        "doc_type": "dependence",
        **common_meta,
        "points_per_feature": len(dep_idx),
        "feature_keys": key_dep_features,
        "features": dep_by_feature,
    }

    # 4. Outcome groups (TP, FP, FN, TN)
    groups_summary: dict[str, Any] = {}
    for grp in ("TP", "FP", "FN", "TN"):
        mask = outcome_groups == grp
        cnt = int(np.sum(mask))
        if cnt == 0:
            groups_summary[grp] = {
                "count": 0,
                "share": 0.0,
                "mean_risk_score": None,
                "mean_raw_output": None,
                "top_features": [],
                "example_order_ids": [],
            }
            continue

        grp_feats = []
        for feat in logical_features:
            arr = phi_cols[feat][mask]
            grp_feats.append(
                {
                    "feature": feat,
                    "label": FEATURE_LABELS_VI.get(feat, feat),
                    "mean_abs_shap": round(float(np.mean(np.abs(arr))), 6),
                    "mean_shap": round(float(np.mean(arr)), 6),
                }
            )
        grp_feats.sort(key=lambda r: r["mean_abs_shap"], reverse=True)

        grp_sub = result_pdf.loc[mask, ["order_id", "risk_score"]].copy()
        ascending = grp in ("FN", "TN")
        grp_sub = grp_sub.sort_values("risk_score", ascending=ascending)
        examples = grp_sub["order_id"].head(3).astype(str).tolist()

        groups_summary[grp] = {
            "count": cnt,
            "share": round(cnt / n_test, 6),
            "mean_risk_score": round(float(np.mean(risk_score[mask])), 6),
            "mean_raw_output": round(float(np.mean(raw_output[mask])), 6),
            "top_features": grp_feats[:6],
            "example_order_ids": examples,
        }

    doc_outcome = {
        "doc_type": "outcome_groups",
        **common_meta,
        "threshold": round(threshold, 6),
        "groups": groups_summary,
    }

    # 5. Timing benchmark
    spark_rps = float(n_test) / max(1e-6, spark_elapsed)
    seq_full = float(seq_bench["sequential_estimated_full_seconds"])
    speedup = seq_full / max(1e-6, spark_elapsed)
    doc_timing = {
        "doc_type": "timing_benchmark",
        **common_meta,
        "spark_partitions": int(spark_partitions),
        "spark_elapsed_seconds": round(float(spark_elapsed), 4),
        "spark_rows_per_sec": round(spark_rps, 2),
        **seq_bench,
        "speedup": round(float(speedup), 4),
        "additivity_verified": additivity["verified"],
        "max_raw_error": additivity["max_raw_error"],
        "max_prob_error": additivity["max_prob_error"],
    }

    summary_docs = [doc_global, doc_beeswarm, doc_dependence, doc_outcome, doc_timing]
    json_payload = {
        **common_meta,
        "threshold": round(threshold, 6),
        "base_value": round(base_value, 6),
        "additivity": additivity,
        "global_importance": global_features,
        "beeswarm_sample": {
            "sample_size": doc_beeswarm["sample_size"],
            "features": doc_beeswarm["features"],
            "samples": doc_beeswarm["samples"],
        },
        "dependence": {
            "points_per_feature": doc_dependence["points_per_feature"],
            "feature_keys": doc_dependence["feature_keys"],
            "features": doc_dependence["features"],
        },
        "outcome_groups": doc_outcome["groups"],
        "timing_benchmark": {
            k: v for k, v in doc_timing.items() if k not in {"doc_type", "generated_at"}
        },
    }
    return json_payload, summary_docs


def _build_shap_values_records(
    result_pdf: pd.DataFrame,
    bundle: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Convert Spark `mapInPandas` output DataFrame into compact Mongo `shap_values` docs."""
    shap_space = "log_odds" if bundle["model_family"] == "xgboost" else "probability"
    threshold = round(float(bundle["threshold"]), 6)
    model_id = bundle["model_id"]
    model_family = bundle["model_family"]

    records: list[dict[str, Any]] = []
    for row in result_pdf.itertuples(index=False):
        records.append(
            {
                "order_id": str(row.order_id),
                "model_id": model_id,
                "model_family": model_family,
                "shap_space": shap_space,
                "base_value": round(float(row.base_value), 6),
                "raw_output": round(float(row.raw_output), 6),
                "risk_score": round(float(row.risk_score), 6),
                "threshold": threshold,
                "alert": bool(row.alert),
                "y_true": int(row.y_true),
                "outcome_group": str(row.outcome_group),
                "contributions": json.loads(row.contributions_json),
                **_shap_lineage_fields(bundle),
            }
        )
    return records


def _write_mongo_collections(
    *,
    shap_records: list[dict[str, Any]],
    summary_docs: list[dict[str, Any]],
    mongo_uri: str,
    mongo_db: str,
) -> dict[str, int]:
    """Persist `shap_values` (indexed on `order_id`) and upsert `shap_summary` docs."""
    from pymongo import MongoClient

    with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
        client.admin.command("ping")
        db = client[mongo_db]

        sv_coll = db["shap_values"]
        sv_coll.drop()
        for start in range(0, len(shap_records), 2_000):
            sv_coll.insert_many(shap_records[start : start + 2_000], ordered=False)
        sv_coll.create_index("order_id", unique=True)
        sv_coll.create_index("outcome_group")

        ss_coll = db["shap_summary"]
        for doc in summary_docs:
            ss_coll.replace_one({"doc_type": doc["doc_type"]}, {**doc}, upsert=True)
        ss_coll.create_index("doc_type", unique=True)

    return {
        "shap_values_written": len(shap_records),
        "shap_summary_upserted": len(summary_docs),
    }


def _ensure_py314_cloudpickle_compat() -> None:
    """Fix PySpark 3.5 cloudpickle `_getattribute` compatibility on Python >= 3.14."""
    if sys.version_info < (3, 14):
        return
    import pyspark.cloudpickle.cloudpickle as _cp
    import pyspark.cloudpickle.cloudpickle_fast as _cf

    def _compat_getattribute(obj: Any, name: str) -> tuple[Any, Any]:
        parent = None
        for subpath in name.split("."):
            if subpath == "<locals>":
                raise AttributeError(f"Can't get local attribute {name!r} on {obj!r}")
            parent = obj
            obj = getattr(obj, subpath)
        return obj, parent

    _cp._getattribute = _compat_getattribute
    if hasattr(_cf, "_getattribute"):
        _cf._getattribute = _compat_getattribute


def _ensure_distutils_shim(spark: Any, work_dir: Path) -> None:
    """Provide `distutils.version.LooseVersion` for PySpark Arrow workers on Python 3.12+ without setuptools."""
    shim_zip = work_dir / "distutils_shim.zip"
    if not shim_zip.exists():
        version_code = (
            "from functools import total_ordering\n\n"
            "@total_ordering\n"
            "class LooseVersion:\n"
            "    def __init__(self, vstring=None):\n"
            "        self.vstring = str(vstring or '0')\n"
            "        self.version = [\n"
            "            int(p) if p.isdigit() else p\n"
            "            for p in self.vstring.replace('-', '.').split('.')\n"
            "        ]\n\n"
            "    def __eq__(self, other):\n"
            "        o = other if isinstance(other, LooseVersion) else LooseVersion(other)\n"
            "        return self.version == o.version\n\n"
            "    def __lt__(self, other):\n"
            "        o = other if isinstance(other, LooseVersion) else LooseVersion(other)\n"
            "        for a, b in zip(self.version, o.version):\n"
            "            if a != b:\n"
            "                if type(a) is not type(b):\n"
            "                    return str(a) < str(b)\n"
            "                return a < b\n"
            "        return len(self.version) < len(o.version)\n"
        )
        with zipfile.ZipFile(shim_zip, mode="w") as zf:
            zf.writestr("distutils/__init__.py", "")
            zf.writestr("distutils/version.py", version_code)

    try:
        import distutils.version  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        if str(shim_zip) not in sys.path:
            sys.path.insert(0, str(shim_zip))
        spark.sparkContext.addPyFile(str(shim_zip))


def run_shap_batch(
    *,
    models_dir: Path = DEFAULT_MODELS_DIR,
    spark_output_dir: Path = DEFAULT_SPARK_OUTPUT_DIR,
    splits_path: Path = DEFAULT_SPLITS_PATH,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    scenario: str | None = None,
    target: str | None = None,
    variant: str | None = None,
    partitions: int | None = None,
    seq_benchmark_limit: int | None = None,
    write_parquet: bool = True,
    write_mongo: bool = False,
    mongo_uri: str | None = None,
    mongo_db: str | None = None,
    additivity_atol: float = 1e-4,
    feature_df_override: pd.DataFrame | None = None,
    splits_df_override: pd.DataFrame | None = None,
    spark_session_override: Any | None = None,
) -> dict[str, Any]:
    """Run full Week 6 Spark `mapInPandas` TreeExplainer batch SHAP + summaries."""
    bundle = load_serializable_bundle_payload(
        models_dir,
        scenario_override=scenario,
        target_override=target,
        variant_override=variant,
    )
    preprocess = bundle["preprocess"]
    resolved_scenario = bundle["scenario"]
    resolved_target = bundle["target"]
    resolved_variant = bundle["variant"]
    active_mongo_uri = mongo_uri or os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
    active_mongo_db = mongo_db or os.getenv("MONGO_DATABASE", "olist")
    if write_mongo:
        _validate_shap_mongo_write(
            bundle=bundle,
            mongo_uri=active_mongo_uri,
            mongo_db=active_mongo_db,
            spark_output_dir=spark_output_dir,
            splits_path=splits_path,
            feature_df_override=feature_df_override,
            splits_df_override=splits_df_override,
        )
    feature_names = tuple(
        preprocess["scenario_b_features"]
        if resolved_scenario == "B"
        else preprocess["scenario_a_features"]
    )
    cat_features = tuple(preprocess.get("categorical_features", []))
    logical_features = tuple(resolve_logical_feature_order(preprocess, resolved_scenario))

    test_pdf, target_col = _load_test_dataframe_pandas(
        variant=resolved_variant,
        target=resolved_target,
        scenario=resolved_scenario,
        spark_output_dir=spark_output_dir,
        splits_path=splits_path,
        feature_df_override=feature_df_override,
        splits_df_override=splits_df_override,
    )

    _ensure_py314_cloudpickle_compat()
    owns_spark = spark_session_override is None
    if spark_session_override is not None:
        spark = spark_session_override
    else:
        os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
        os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)
        _spark_session_mod.configure_java_runtime()
        from pyspark.sql import SparkSession

        builder = (
            SparkSession.builder.master("local[*]")
            .appName("olist-shap-batch")
            .config("spark.pyspark.python", sys.executable)
            .config("spark.pyspark.driver.python", sys.executable)
            .config("spark.sql.session.timeZone", _spark_session_mod.SPARK_SQL_TIMEZONE)
            .config("spark.sql.shuffle.partitions", _spark_session_mod.SPARK_SQL_SHUFFLE_PARTITIONS)
            .config("spark.sql.execution.arrow.pyspark.enabled", "true")
            .config("spark.ui.enabled", "false")
            .config("spark.driver.memory", "4g")
        )
        builder = _spark_session_mod.apply_event_log_config(
            builder, app_name="olist-shap-batch"
        )
        spark = builder.getOrCreate()

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="olist_shap_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            _ensure_distutils_shim(spark, tmp_path)
            stage_pq = tmp_path / "shap_test_input.parquet"
            test_pdf.to_parquet(stage_pq, index=False)
            sdf = spark.read.parquet(str(stage_pq))
            n_parts = int(partitions) if partitions and partitions > 0 else max(
                2, min(8, spark.sparkContext.defaultParallelism)
            )
            sdf = sdf.repartition(n_parts)

            worker_fn = _build_map_in_pandas_worker(
                model_bytes=bundle["model_bytes"],
                model_file_name=bundle["model_file_name"],
                model_family=bundle["model_family"],
                preprocess_json=bundle["preprocess_json"],
                best_iteration=bundle["best_iteration"],
                scenario=resolved_scenario,
                target_col=target_col,
                logical_features=logical_features,
                cat_features=cat_features,
                feature_names=feature_names,
                project_dir_str=str(PROJECT_DIR),
            )
            out_schema = _build_map_output_schema(logical_features, cat_features)

            t_spark0 = time.perf_counter()
            shap_sdf = sdf.mapInPandas(worker_fn, schema=out_schema)
            result_pdf = shap_sdf.toPandas()
            spark_elapsed = max(1e-6, time.perf_counter() - t_spark0)
    finally:
        if owns_spark:
            spark.stop()

    result_pdf = result_pdf.sort_values("order_id").reset_index(drop=True)
    if len(result_pdf) != len(test_pdf):
        raise RuntimeError(
            f"Row count mismatch after mapInPandas: expected {len(test_pdf)}, got {len(result_pdf)}."
        )

    seq_bench = _run_sequential_benchmark(
        test_pdf=test_pdf,
        bundle=bundle,
        target_col=target_col,
        logical_features=logical_features,
        cat_features=cat_features,
        feature_names=feature_names,
        seq_limit=seq_benchmark_limit,
    )

    summary_payload, summary_docs = _build_shap_summaries(
        result_pdf=result_pdf,
        bundle=bundle,
        logical_features=logical_features,
        cat_features=cat_features,
        spark_elapsed=spark_elapsed,
        spark_partitions=n_parts,
        seq_bench=seq_bench,
        additivity_atol=additivity_atol,
    )
    shap_records = _build_shap_values_records(result_pdf, bundle)

    summary_json_path = output_dir / "shap_summary.json"
    summary_json_path.write_text(
        json.dumps(summary_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    paths: dict[str, str] = {"shap_summary_json": str(summary_json_path)}
    if write_parquet:
        shap_pq_path = output_dir / "shap_values.parquet"
        pq_df = pd.DataFrame(
            {
                "order_id": result_pdf["order_id"].astype(str),
                "model_id": bundle["model_id"],
                "model_family": bundle["model_family"],
                "shap_space": summary_payload["shap_space"],
                "base_value": result_pdf["base_value"].round(6),
                "raw_output": result_pdf["raw_output"].round(6),
                "risk_score": result_pdf["risk_score"].round(6),
                "threshold": round(float(bundle["threshold"]), 6),
                "alert": result_pdf["alert"].astype(bool),
                "y_true": result_pdf["y_true"].astype(int),
                "outcome_group": result_pdf["outcome_group"].astype(str),
                "contributions_json": result_pdf["contributions_json"].astype(str),
            }
        )
        for key, value in _shap_lineage_fields(bundle).items():
            pq_df[key] = [value] * len(pq_df)
        pq_df.to_parquet(shap_pq_path, index=False)
        paths["shap_values_parquet"] = str(shap_pq_path)

    mongo_stats: dict[str, int] | None = None
    if write_mongo:
        _validate_shap_mongo_write(
            bundle=bundle,
            mongo_uri=active_mongo_uri,
            mongo_db=active_mongo_db,
            spark_output_dir=spark_output_dir,
            splits_path=splits_path,
            feature_df_override=feature_df_override,
            splits_df_override=splits_df_override,
        )
        mongo_stats = _write_mongo_collections(
            shap_records=shap_records,
            summary_docs=summary_docs,
            mongo_uri=active_mongo_uri,
            mongo_db=active_mongo_db,
        )

    return {
        "model_id": bundle["model_id"],
        "model_family": bundle["model_family"],
        "shap_space": summary_payload["shap_space"],
        "scenario": resolved_scenario,
        "target": resolved_target,
        "variant": resolved_variant,
        "n_test": int(len(result_pdf)),
        "additivity": summary_payload["additivity"],
        "top_5_features": summary_payload["global_importance"][:5],
        "outcome_counts": {
            grp: summary_payload["outcome_groups"][grp]["count"]
            for grp in ("TP", "FP", "FN", "TN")
        },
        "timing_benchmark": summary_payload["timing_benchmark"],
        "mongo": mongo_stats,
        "paths": paths,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compute global & per-order TreeExplainer SHAP values in Spark using mapInPandas."
    )
    parser.add_argument("--models-dir", type=Path, default=DEFAULT_MODELS_DIR)
    parser.add_argument("--spark-output-dir", type=Path, default=DEFAULT_SPARK_OUTPUT_DIR)
    parser.add_argument("--splits-path", type=Path, default=DEFAULT_SPLITS_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--scenario", choices=("A", "B"), default=None)
    parser.add_argument("--target", choices=("M0", "M1"), default=None)
    parser.add_argument("--variant", choices=("clean", "raw"), default=None)
    parser.add_argument("--partitions", type=int, default=None)
    parser.add_argument(
        "--seq-benchmark-limit",
        type=int,
        default=None,
        help="Row limit for single-process sequential SHAP timing benchmark (default: full test set when <= 20000).",
    )
    parser.add_argument("--skip-parquet", action="store_true")
    parser.add_argument("--write-mongo", action="store_true")
    parser.add_argument("--mongo-uri", default=None)
    parser.add_argument("--mongo-db", default=None)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    res = run_shap_batch(
        models_dir=args.models_dir,
        spark_output_dir=args.spark_output_dir,
        splits_path=args.splits_path,
        output_dir=args.output_dir,
        scenario=args.scenario,
        target=args.target,
        variant=args.variant,
        partitions=args.partitions,
        seq_benchmark_limit=args.seq_benchmark_limit,
        write_parquet=not args.skip_parquet,
        write_mongo=args.write_mongo,
        mongo_uri=args.mongo_uri,
        mongo_db=args.mongo_db,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
