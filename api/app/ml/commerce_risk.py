"""Map immutable checkout snapshots to a pinned A_core scoring bundle."""

from datetime import UTC, datetime
from functools import lru_cache
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import numpy as np
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.ml.explainers import extract_binary_shap_vector, group_shap_contributions
from app.ml.predictor import _build_bundle_from_dicts, score_transformed_row
from features.contract import validate_feature_contract

CONTRACT = "A_CORE_CHECKOUT_V1"
ARTIFACTS = ("metadata.json", "model.json", "preprocess.json", "threshold.json")
RELEASE_ARTIFACTS = ("model.json", "preprocess.json", "threshold.json")
REQUIRED_RELEASE_GATES = ("T11", "T12", "T21", "T22")
NUMERIC = {"purchase_month", "purchase_weekday", "item_count", "seller_count", "total_price",
           "total_freight", "freight_ratio", "est_days"}
CATEGORICAL = {"customer_state", "customer_zip_prefix"}
BRAZIL_STATES = set("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split())
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class CheckoutSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_version: Literal["A_CORE_CHECKOUT_V1"]
    source_system: Literal["commerce_demo"]
    input_kind: Literal["COMMERCE_DEMO", "SIMULATED_INPUT", "UNKNOWN"] = "UNKNOWN"
    placed_at: AwareDatetime
    occurred_at: AwareDatetime
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    items_total_minor: int = Field(ge=0, le=10**12, strict=True)
    shipping_minor: int = Field(ge=0, le=10**12, strict=True)
    item_count: int = Field(ge=1, le=4950, strict=True)
    seller_count: int = Field(ge=1, le=50, strict=True)
    customer_state: str = Field(pattern=r"^[A-Z]{2}$")
    customer_zip_prefix: str = Field(pattern=r"^[0-9]{5}$")
    estimated_delivery_at: AwareDatetime


class BundleMetadata(BaseModel):
    model_id: str = Field(min_length=1, max_length=120)
    model_family: Literal["xgboost"]
    feature_tier: Literal["A_core"]
    feature_version: Literal["A_CORE_CHECKOUT_V1"]
    target: Literal["Y_main"]
    evidence: Literal["EVALUATED_V6", "TECHNICAL_FIXTURE"]
    protocol_manifest_sha256: Digest | None = None
    release_manifest_sha256: Digest | None = None
    data_version: str = Field(min_length=1, max_length=120)
    commerce_ranges: dict[str, tuple[float, float]]


def artifact_digest(blobs: dict[str, bytes]) -> str:
    hashes = {name: sha256(blobs[name]).hexdigest() for name in ARTIFACTS}
    return sha256(json.dumps(hashes, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def _validate_evaluated_release(path: Path, release: BundleMetadata, blobs: dict[str, bytes]) -> None:
    """Require locked protocol and hashed T11/T12/T21/T22 evidence for release bundles."""
    if not release.protocol_manifest_sha256 or not release.release_manifest_sha256:
        raise ValueError("Evaluated bundle requires protocol and release manifests.")

    protocol_path = path / "protocol_manifest.json"
    release_path = path / "release_manifest.json"
    protocol_bytes = protocol_path.read_bytes()
    release_bytes = release_path.read_bytes()
    if sha256(protocol_bytes).hexdigest() != release.protocol_manifest_sha256:
        raise ValueError("Protocol manifest hash mismatch.")
    if sha256(release_bytes).hexdigest() != release.release_manifest_sha256:
        raise ValueError("Release manifest hash mismatch.")

    protocol = json.loads(protocol_bytes)
    if protocol.get("protocol_lock_status") != "locked_for_test":
        raise ValueError("Evaluated bundle requires a locked protocol.")

    manifest = json.loads(release_bytes)
    if (manifest.get("model_id") != release.model_id
            or manifest.get("protocol_manifest_sha256") != release.protocol_manifest_sha256):
        raise ValueError("Release manifest lineage mismatch.")
    expected_artifacts = {
        name: sha256(blobs[name]).hexdigest()
        for name in RELEASE_ARTIFACTS
    }
    if manifest.get("artifacts_sha256") != expected_artifacts:
        raise ValueError("Release artifact hashes mismatch.")

    gates = manifest.get("gates")
    if not isinstance(gates, dict):
        raise ValueError("Release gate evidence is missing.")
    root = path.resolve()
    for gate in REQUIRED_RELEASE_GATES:
        evidence = gates.get(gate)
        if not isinstance(evidence, dict) or evidence.get("status") != "PASS":
            raise ValueError(f"Release gate {gate} is not PASS.")
        relative = Path(str(evidence.get("path", "")))
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise ValueError(f"Release gate {gate} has an invalid evidence path.")
        evidence_path = (path / relative).resolve()
        if not evidence_path.is_relative_to(root):
            raise ValueError(f"Release gate {gate} evidence escapes bundle directory.")
        expected_hash = evidence.get("sha256")
        if not isinstance(expected_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_hash):
            raise ValueError(f"Release gate {gate} evidence hash is invalid.")
        if sha256(evidence_path.read_bytes()).hexdigest() != expected_hash:
            raise ValueError(f"Release gate {gate} evidence hash mismatch.")


@lru_cache(maxsize=2)
def load_risk_bundle(path: Path, expected: str):
    blobs = {name: (path / name).read_bytes() for name in ARTIFACTS}
    if artifact_digest(blobs) != expected:
        raise ValueError("Bundle hash mismatch.")
    metadata = json.loads(blobs["metadata.json"])
    release = BundleMetadata.model_validate(metadata)
    if release.evidence == "EVALUATED_V6":
        _validate_evaluated_release(path, release, blobs)
    preprocess = json.loads(blobs["preprocess.json"])
    threshold = json.loads(blobs["threshold.json"])
    numeric = preprocess["scenario_a_numeric_features"]
    vocabularies = preprocess["categorical_vocabularies"]
    expected_features = set(numeric) | {
        f"{column}__{value}" for column, values in vocabularies.items() for value in values
    }
    features = preprocess["scenario_a_features"]
    validate_feature_contract(features, "A")
    if (not features or set(numeric) - NUMERIC or set(vocabularies) - CATEGORICAL
            or len(features) != len(expected_features) or set(features) != expected_features
            or ("freight_ratio" in numeric and not {"total_price", "total_freight"}.issubset(numeric))):
        raise ValueError("Bundle uses an incompatible feature contract.")
    for name in numeric:
        low, high = release.commerce_ranges[name]
        if not (math.isfinite(low) and math.isfinite(high) and low <= high):
            raise ValueError("Invalid feature range.")
    calibration = threshold["calibration"]
    if (threshold.get("data_version", release.data_version) != release.data_version
            or not 0 <= float(threshold["threshold"]) <= 1 or calibration.get("method") != "platt"
            or float(calibration["coef"]) <= 0 or not 0 < float(calibration.get("eps", 1e-6)) < 0.5
            or not all(math.isfinite(float(calibration[key])) for key in ("coef", "intercept"))):
        raise ValueError("Invalid calibration lineage.")
    bundle = _build_bundle_from_dicts(
        source_path=path, preprocess=preprocess, threshold_cfg=threshold, metadata=metadata,
        model_id_default=release.model_id, model_file_name="model.json", model_bytes=blobs["model.json"],
    )
    if bundle is None or bundle.estimator.feature_names != features:
        raise ValueError("Model and preprocessor feature order differ.")
    return bundle, release


def unavailable(reason: str) -> dict:
    return {"status": "UNAVAILABLE", "reason_code": reason}


def snapshot_to_feature_record(snapshot: CheckoutSnapshot) -> dict[str, float | int | str]:
    """Map a validated checkout snapshot to the fields consumed by A_core."""
    purchase = snapshot.placed_at.astimezone(ZoneInfo("America/Sao_Paulo"))
    return {
        "purchase_month": purchase.month,
        "purchase_weekday": purchase.weekday(),
        "item_count": snapshot.item_count,
        "seller_count": snapshot.seller_count,
        "total_price": snapshot.items_total_minor / 100,
        "total_freight": snapshot.shipping_minor / 100,
        "freight_ratio": snapshot.shipping_minor / snapshot.items_total_minor if snapshot.items_total_minor else 0.0,
        "est_days": (snapshot.estimated_delivery_at - snapshot.placed_at).total_seconds() / 86400,
        "customer_state": snapshot.customer_state,
        "customer_zip_prefix": snapshot.customer_zip_prefix,
    }


def score_checkout(snapshot: CheckoutSnapshot, path: Path | None, expected: str | None) -> dict:
    if snapshot.input_kind == "UNKNOWN":
        return unavailable("UNKNOWN_INPUT_KIND")
    if snapshot.currency != "BRL":
        return unavailable("OOD_CURRENCY")
    if snapshot.customer_state not in BRAZIL_STATES or snapshot.customer_zip_prefix == "00000":
        return unavailable("OOD_GEO")
    if (snapshot.placed_at > min(snapshot.occurred_at, datetime.now(UTC))
            or snapshot.estimated_delivery_at <= snapshot.placed_at
            or snapshot.seller_count > snapshot.item_count):
        return unavailable("INVALID_SNAPSHOT")
    if path is None and expected is None:
        return unavailable("BUNDLE_NOT_CONFIGURED")
    if path is None or not expected or not re.fullmatch(r"[a-f0-9]{64}", expected):
        return unavailable("BUNDLE_MISMATCH")
    try:
        bundle, release = load_risk_bundle(path, expected)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RuntimeError):
        return unavailable("BUNDLE_MISMATCH")
    if release.evidence == "TECHNICAL_FIXTURE" and snapshot.input_kind != "SIMULATED_INPUT":
        return unavailable("SIMULATED_INPUT_REQUIRED")

    record = snapshot_to_feature_record(snapshot)
    artifacts = bundle.transformer.artifacts
    for column in artifacts["scenario_a_numeric_features"]:
        lo, hi = release.commerce_ranges[column]
        if not lo <= record[column] <= hi:
            return unavailable("OOD_FEATURE_RANGE")
    for column, vocabulary in artifacts["categorical_vocabularies"].items():
        if record[column] not in vocabulary:
            # Training deliberately groups infrequent or unseen categories into
            # `other`. Honor that fitted mapping when the bundle contains it.
            if artifacts.get("other_label", "other") not in vocabulary:
                return unavailable("OOD_GEO")

    row = bundle.transformer.transform_one(record).reshape(1, -1)
    score, raw, raw_margin = score_transformed_row(bundle, row)
    if not (0 <= score <= 1 and 0 <= raw <= 1 and math.isfinite(raw_margin)):
        return unavailable("INFERENCE_FAILED")
    shap_base, shap_values = extract_binary_shap_vector(bundle.explainer, row)
    if not (math.isfinite(shap_base) and np.isfinite(shap_values).all()):
        return unavailable("INFERENCE_FAILED")
    if abs(shap_base + float(shap_values.sum()) - raw_margin) > 1e-5:
        return unavailable("INFERENCE_FAILED")
    contributions = group_shap_contributions(
        feature_names=bundle.transformer.feature_names,
        shap_vector=shap_values,
        categorical_features=bundle.transformer.artifacts.get("categorical_features", ()),
        raw_record=record,
        transformed_dict=bundle.transformer.transform_to_dict(record),
    )
    # Avoid exposing a customer ZIP in the Admin explanation; the encoded bucket
    # is enough to make the model input auditable without surfacing the prefix.
    for contribution in contributions:
        if contribution["feature"] == "customer_zip_prefix":
            contribution["display_value"] = (
                "known train prefix"
                if record["customer_zip_prefix"] in artifacts["categorical_vocabularies"]["customer_zip_prefix"]
                else artifacts.get("other_label", "other")
            )
    return {
        "status": "EXPERIMENTAL", "model_id": release.model_id, "bundle_hash": expected,
        "feature_version": release.feature_version,
        "data_version": release.data_version, "evidence": release.evidence,
        "raw_score": raw, "raw_margin": raw_margin,
        "calibrated_score": score, "threshold": bundle.threshold,
        "shap_space": "log_odds", "shap_base_value": shap_base,
        "shap_contributions": contributions,
    }
