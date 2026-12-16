"""JVM-free serving model loader and thread-safe single-order predictor + TreeExplainer."""

from __future__ import annotations

import hashlib
import io
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import joblib
import numpy as np
import xgboost as xgb

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.ml.explainers import extract_binary_shap_vector, group_shap_contributions  # noqa: E402
from features.calibration import apply_platt_scalar  # noqa: E402
from features.checkpoint import CHECKPOINT_FORMAT_VERSION, load_pt_checkpoint  # noqa: E402
from features.contract import validate_feature_contract  # noqa: E402
from features.transform import FeatureTransformer  # noqa: E402


@dataclass
class ServingBundle:
    """Loaded serving model, canonical transformer, threshold config, and SHAP explainer."""

    model_id: str
    bundle_hash: str
    feature_version: str
    model_family: str
    bundle_dir: Path
    transformer: FeatureTransformer
    estimator: Any
    explainer: Any
    threshold: float
    brier_score: float | None
    calibration_note: str
    data_version: str
    categorical_features: tuple[str, ...]
    metadata: dict[str, Any]
    calibration: dict[str, Any] | None = None


def _bundle_hash(
    source_path: Path,
    *,
    model_file_name: str,
    model_bytes: bytes | None,
    preprocess: dict[str, Any],
    threshold_cfg: dict[str, Any],
    metadata: dict[str, Any],
) -> str:
    """Hash the model and its scoring contract so details cannot mix versions."""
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
            model_file_name: model_bytes if model_bytes is not None else source_path.read_bytes(),
            "preprocess.json": json.dumps(preprocess, sort_keys=True, separators=(",", ":")).encode(),
            "threshold.json": json.dumps(threshold_cfg, sort_keys=True, separators=(",", ":")).encode(),
        }
    hashes = {name: hashlib.sha256(blob).hexdigest() for name, blob in blobs.items()}
    canonical = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


def _feature_version(
    preprocess: dict[str, Any], metadata: dict[str, Any], scenario: str
) -> str:
    """Use the declared feature version or fingerprint fitted transformer artifacts."""
    declared = metadata.get("feature_version") or preprocess.get("feature_version")
    if isinstance(declared, str) and declared.strip():
        return declared.strip()

    contract = json.dumps(
        {"scenario": scenario, "preprocess": preprocess},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"transformer-sha256:{hashlib.sha256(contract).hexdigest()}"


def _data_version(threshold_cfg: Mapping[str, Any], metadata: Mapping[str, Any]) -> str:
    """Prefer threshold lineage, falling back to bundle metadata when it is null/blank."""
    for value in (threshold_cfg.get("data_version"), metadata.get("data_version")):
        if isinstance(value, str):
            if value.strip():
                return value.strip()
        elif value is not None:
            return str(value)
    return "1"


def resolve_active_bundle_dir(models_dir: Path) -> Path | None:
    """Resolve the active exported model directory under `models_dir`, or None if unready."""
    if not models_dir.is_dir():
        return None

    def _has_bundle(d: Path) -> bool:
        has_prep = (d / "preprocess.json").is_file()
        has_thresh = (d / "threshold.json").is_file()
        has_model = (d / "model.json").is_file() or (d / "model.joblib").is_file()
        return has_prep and has_thresh and has_model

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


def _build_bundle_from_dicts(
    *,
    source_path: Path,
    preprocess: dict[str, Any],
    threshold_cfg: dict[str, Any],
    metadata: dict[str, Any],
    model_id_default: str,
    model_file_name: str,
    model_bytes: bytes | None = None,
    model_path: Path | None = None,
) -> ServingBundle | None:
    try:
        validate_feature_contract(preprocess.get("scenario_a_features", []), "A")
    except (TypeError, ValueError):
        return None

    import shap

    transformer = FeatureTransformer(preprocess, scenario="A")

    if model_file_name.endswith(".json"):
        booster = xgb.Booster()
        if model_bytes is not None:
            booster.load_model(bytearray(model_bytes))
        elif model_path is not None:
            booster.load_model(str(model_path))
        else:
            return None
        estimator: Any = booster
        model_family = str(metadata.get("model_family", "xgboost"))
        explainer = shap.TreeExplainer(booster)
    elif model_file_name.endswith(".joblib"):
        if model_bytes is not None:
            estimator = joblib.load(io.BytesIO(model_bytes))
        elif model_path is not None:
            estimator = joblib.load(model_path)
        else:
            return None
        model_family = str(metadata.get("model_family", "random_forest"))
        explainer = shap.TreeExplainer(estimator)
    else:
        return None

    return ServingBundle(
        model_id=str(metadata.get("model_id", model_id_default)),
        bundle_hash=_bundle_hash(
            source_path,
            model_file_name=model_file_name,
            model_bytes=model_bytes,
            preprocess=preprocess,
            threshold_cfg=threshold_cfg,
            metadata=metadata,
        ),
        feature_version=_feature_version(preprocess, metadata, transformer.scenario),
        model_family=model_family,
        bundle_dir=source_path,
        transformer=transformer,
        estimator=estimator,
        explainer=explainer,
        threshold=float(threshold_cfg["threshold"]),
        brier_score=(
            float(threshold_cfg["brier_test"])
            if threshold_cfg.get("brier_test") is not None
            else None
        ),
        calibration_note=str(
            threshold_cfg.get(
                "calibration_note",
                "Điểm rủi ro phản ánh xếp hạng nguy cơ [0, 1], chưa hiệu chỉnh xác suất tuyệt đối.",
            )
        ),
        data_version=_data_version(threshold_cfg, metadata),
        categorical_features=tuple(preprocess.get("categorical_features", [])),
        metadata=metadata,
        calibration=(
            dict(threshold_cfg["calibration"])
            if isinstance(threshold_cfg.get("calibration"), Mapping)
            else None
        ),
    )


def load_serving_bundle(models_dir: Path) -> ServingBundle | None:
    """Load active serving bundle (extracted dir or direct `best.pt`) + TreeExplainer."""
    if models_dir.is_file() and models_dir.suffix == ".pt":
        pt_path: Path | None = models_dir
        bundle_dir: Path | None = None
    else:
        bundle_dir = resolve_active_bundle_dir(models_dir)
        pt_candidate = models_dir / "best.pt"
        pt_path = pt_candidate if bundle_dir is None and pt_candidate.is_file() else None

    if bundle_dir is not None:
        preprocess = json.loads((bundle_dir / "preprocess.json").read_text(encoding="utf-8"))
        threshold_cfg = json.loads((bundle_dir / "threshold.json").read_text(encoding="utf-8"))
        meta_path = bundle_dir / "metadata.json"
        metadata = (
            json.loads(meta_path.read_text(encoding="utf-8"))
            if meta_path.is_file()
            else {}
        )
        json_model = bundle_dir / "model.json"
        joblib_model = bundle_dir / "model.joblib"
        if json_model.is_file():
            return _build_bundle_from_dicts(
                source_path=bundle_dir,
                preprocess=preprocess,
                threshold_cfg=threshold_cfg,
                metadata=metadata,
                model_id_default=bundle_dir.name,
                model_file_name="model.json",
                model_path=json_model,
            )
        if joblib_model.is_file():
            return _build_bundle_from_dicts(
                source_path=bundle_dir,
                preprocess=preprocess,
                threshold_cfg=threshold_cfg,
                metadata=metadata,
                model_id_default=bundle_dir.name,
                model_file_name="model.joblib",
                model_path=joblib_model,
            )
        return None

    if pt_path is not None:
        ckpt = load_pt_checkpoint(pt_path)
        if ckpt.get("format_version") != CHECKPOINT_FORMAT_VERSION:
            return None
        model_bytes = ckpt.get("model_bytes")
        if not isinstance(model_bytes, (bytes, bytearray)):
            return None
        return _build_bundle_from_dicts(
            source_path=pt_path,
            preprocess=dict(ckpt["preprocess"]),
            threshold_cfg=dict(ckpt["threshold"]),
            metadata=dict(ckpt.get("metadata") or {}),
            model_id_default=str(ckpt.get("model_id", "best")),
            model_file_name=str(ckpt.get("model_file", "model.json")),
            model_bytes=bytes(model_bytes),
        )

    return None


def serving_bundle_matches_source(
    bundle: ServingBundle | None,
    source_context: Mapping[str, Any],
) -> bool:
    """Require an Olist serving bundle to match the active source/feature/repair generation."""
    if bundle is None:
        return False
    metadata = bundle.metadata
    variant = str(source_context.get("variant", "")).strip().lower()
    source_lineage = metadata.get("source_lineage")
    feature_run_ids = metadata.get("feature_run_ids")
    expected_lineage = {
        "source_run_id": source_context.get("run_id"),
        "source_data_version": source_context.get("data_version"),
        "source_manifest_sha256": source_context.get("source_manifest_sha256"),
        "source_scope": "RAW_DATASET",
        "source_stage_status": source_context.get("stage_status"),
        "source_approval_status": "APPROVED",
    }
    return bool(
        variant in {"raw", "clean"}
        and metadata.get("scenario") == "A"
        and metadata.get("target") == "M0"
        and str(metadata.get("variant", "")).strip().lower() == variant
        and isinstance(source_lineage, Mapping)
        and all(source_lineage.get(field) == value for field, value in expected_lineage.items())
        and isinstance(feature_run_ids, Mapping)
        and all(isinstance(feature_run_ids.get(name), str) and feature_run_ids[name] for name in ("raw", "clean"))
        and metadata.get("feature_run_id") == source_context.get("feature_run_id")
        and feature_run_ids.get(variant) == source_context.get("feature_run_id")
        and metadata.get("repair_run_id") == source_context.get("repair_run_id")
        and bundle.data_version == str(source_context.get("data_version", ""))
        and isinstance(metadata.get("splits_artifact_sha256"), str)
        and len(metadata["splits_artifact_sha256"]) == 64
        and all(char in "0123456789abcdef" for char in metadata["splits_artifact_sha256"].lower())
    )


def serving_bundle_shap_filter(
    bundle: ServingBundle,
    source_context: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Build an exact SHAP-row predicate for a bundle already bound to this source."""
    if not serving_bundle_matches_source(bundle, source_context):
        return None
    metadata = bundle.metadata
    source_lineage = metadata.get("source_lineage")
    feature_run_ids = metadata.get("feature_run_ids")
    if not isinstance(source_lineage, Mapping) or not isinstance(feature_run_ids, Mapping):
        return None
    return {
        "source_lineage": dict(source_lineage),
        "source_run_id": source_context.get("run_id"),
        "data_version": str(source_context.get("data_version", "")),
        "source_manifest_sha256": source_context.get("source_manifest_sha256"),
        "feature_run_ids": dict(feature_run_ids),
        "feature_run_id": source_context.get("feature_run_id"),
        "repair_run_id": source_context.get("repair_run_id"),
        "splits_artifact_sha256": metadata.get("splits_artifact_sha256"),
        "model_id": bundle.model_id,
        "model_family": bundle.model_family,
        "scenario": "A",
        "target": "M0",
        "variant": str(metadata.get("variant", "")).strip().lower(),
        "bundle_hash": bundle.bundle_hash,
        "feature_version": bundle.feature_version,
    }


def _predict_risk_score(bundle: ServingBundle, X_row: np.ndarray) -> tuple[float, float]:
    """Return `(risk_score_in_0_1, raw_margin_or_prob)`."""
    if isinstance(bundle.estimator, xgb.Booster):
        dmat = xgb.DMatrix(X_row, feature_names=bundle.transformer.feature_names)
        best_iter_attr = bundle.estimator.attr("best_iteration")
        if best_iter_attr is not None:
            iter_range: tuple[int, int] | None = (0, int(best_iter_attr) + 1)
        else:
            best_iter_meta = bundle.metadata.get("hyperparameters", {}).get("best_iteration")
            iter_range = (0, int(best_iter_meta) + 1) if best_iter_meta is not None else None
        predict_kwargs = {"iteration_range": iter_range} if iter_range is not None else {}
        prob = float(bundle.estimator.predict(dmat, **predict_kwargs)[0])
        raw_margin = float(
            bundle.estimator.predict(dmat, output_margin=True, **predict_kwargs)[0]
        )
        return float(np.clip(prob, 0.0, 1.0)), raw_margin

    probs = bundle.estimator.predict_proba(X_row)
    prob = float(probs[0, 1]) if probs.ndim == 2 and probs.shape[1] >= 2 else float(probs.reshape(-1)[0])
    return float(np.clip(prob, 0.0, 1.0)), float(np.clip(prob, 0.0, 1.0))


def score_transformed_row(bundle: ServingBundle, row: np.ndarray) -> tuple[float, float, float]:
    raw_probability, raw_output = _predict_risk_score(bundle, row)
    return apply_platt_scalar(raw_probability, bundle.calibration), raw_probability, raw_output


def predict_record_with_shap(
    bundle: ServingBundle,
    record: Mapping[str, Any] | Any,
) -> dict[str, Any]:
    """Compute risk score, alert decision, and grouped SHAP breakdown for one order."""
    if hasattr(record, "model_dump"):
        raw_dict = dict(record.model_dump())
    elif isinstance(record, Mapping):
        raw_dict = dict(record)
    else:
        raw_dict = dict(vars(record))

    X_row = bundle.transformer.transform_one(raw_dict).reshape(1, -1)
    transformed_dict = bundle.transformer.transform_to_dict(raw_dict)

    risk_score, raw_prob, raw_output = score_transformed_row(bundle, X_row)
    alert = bool(risk_score >= bundle.threshold)

    base_value, shap_vec = extract_binary_shap_vector(bundle.explainer, X_row)
    contributions = group_shap_contributions(
        feature_names=bundle.transformer.feature_names,
        shap_vector=shap_vec,
        categorical_features=bundle.categorical_features,
        raw_record=raw_dict,
        transformed_dict=transformed_dict,
    )

    shap_space = "log_odds" if bundle.model_family == "xgboost" else "probability"
    return {
        "model_loaded": True,
        "model_id": bundle.model_id,
        "bundle_hash": bundle.bundle_hash,
        "feature_version": bundle.feature_version,
        "data_version": bundle.data_version,
        "model_family": bundle.model_family,
        "risk_score": round(risk_score, 6),
        "raw_risk_score": round(raw_prob, 6),
        "alert": alert,
        "threshold": round(bundle.threshold, 6),
        "brier_score": bundle.brier_score,
        "calibration_note": bundle.calibration_note,
        "base_value": round(base_value, 6),
        "raw_output": round(raw_output, 6),
        "shap_space": shap_space,
        "message": (
            f"Dự đoán từ `{bundle.model_id}` ({bundle.model_family}): điểm rủi ro "
            f"{risk_score:.3f} ({'CẢNH BÁO' if alert else 'An toàn'} tại ngưỡng {bundle.threshold:.3f})."
        ),
        "shap_contributions": contributions,
    }
