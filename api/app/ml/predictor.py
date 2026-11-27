"""JVM-free serving model loader and thread-safe single-order predictor + TreeExplainer."""

from __future__ import annotations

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
from features.transform import FeatureTransformer  # noqa: E402


@dataclass
class ServingBundle:
    """Loaded serving model, canonical transformer, threshold config, and SHAP explainer."""

    model_id: str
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


def load_serving_bundle(models_dir: Path) -> ServingBundle | None:
    """Load the active serving model bundle and TreeExplainer, returning None if absent."""
    bundle_dir = resolve_active_bundle_dir(models_dir)
    if bundle_dir is None:
        return None

    import shap

    preprocess = json.loads((bundle_dir / "preprocess.json").read_text(encoding="utf-8"))
    threshold_cfg = json.loads((bundle_dir / "threshold.json").read_text(encoding="utf-8"))
    meta_path = bundle_dir / "metadata.json"
    metadata = (
        json.loads(meta_path.read_text(encoding="utf-8"))
        if meta_path.is_file()
        else {}
    )

    transformer = FeatureTransformer(preprocess, scenario="A")

    json_model = bundle_dir / "model.json"
    joblib_model = bundle_dir / "model.joblib"
    if json_model.is_file():
        booster = xgb.Booster()
        booster.load_model(str(json_model))
        estimator: Any = booster
        model_family = str(metadata.get("model_family", "xgboost"))
        explainer = shap.TreeExplainer(booster)
    elif joblib_model.is_file():
        estimator = joblib.load(joblib_model)
        model_family = str(metadata.get("model_family", "random_forest"))
        explainer = shap.TreeExplainer(estimator)
    else:
        return None

    return ServingBundle(
        model_id=str(metadata.get("model_id", bundle_dir.name)),
        model_family=model_family,
        bundle_dir=bundle_dir,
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
        data_version=str(threshold_cfg.get("data_version", metadata.get("data_version", "1"))),
        categorical_features=tuple(preprocess.get("categorical_features", [])),
        metadata=metadata,
    )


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

    risk_score, raw_output = _predict_risk_score(bundle, X_row)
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
        "model_family": bundle.model_family,
        "risk_score": round(risk_score, 6),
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
