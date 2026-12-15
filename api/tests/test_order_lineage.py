"""Regression checks for complete score and SHAP lineage on order detail."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.ml.predictor import _data_version, _feature_version
from app.services.orders_service import _explanation_lineage_status


LINEAGE = {
    "model_id": "v6-a-core-m0",
    "bundle_hash": "a" * 64,
    "feature_version": "A_CORE_CHECKOUT_V1",
    "data_version": "v6-g0-development",
}


def test_explanation_requires_all_four_matching_lineage_fields() -> None:
    assert _explanation_lineage_status(dict(LINEAGE), dict(LINEAGE)) is None


@pytest.mark.parametrize("field", tuple(LINEAGE))
def test_explanation_rejects_each_lineage_mismatch(field: str) -> None:
    explanation = {**LINEAGE, field: f"different-{field}"}
    assert _explanation_lineage_status(dict(LINEAGE), explanation) == "MODEL_VERSION_MISMATCH"


@pytest.mark.parametrize("field", tuple(LINEAGE))
def test_explanation_fails_closed_when_a_lineage_field_is_missing(field: str) -> None:
    explanation = dict(LINEAGE)
    explanation.pop(field)
    assert _explanation_lineage_status(dict(LINEAGE), explanation) == "MODEL_LINEAGE_UNVERIFIED"


def test_explanation_accepts_persisted_lineage_aliases() -> None:
    explanation = {
        "run_id": LINEAGE["model_id"],
        "risk_bundle_hash": LINEAGE["bundle_hash"],
        "risk_feature_version": LINEAGE["feature_version"],
        "risk_data_version": LINEAGE["data_version"],
    }
    assert _explanation_lineage_status(dict(LINEAGE), explanation) is None


def test_legacy_feature_version_fingerprint_is_stable_and_scenario_scoped() -> None:
    preprocess = {"version": "1.0", "scenario_a_features": ["item_count"]}

    version_a = _feature_version(preprocess, {}, "A")
    assert version_a.startswith("transformer-sha256:")
    assert version_a == _feature_version(preprocess, {}, "A")
    assert version_a != _feature_version(preprocess, {}, "B")
    assert _feature_version(preprocess, {"feature_version": "A_CORE_V2"}, "A") == "A_CORE_V2"


def test_bundle_data_version_falls_back_to_metadata_when_threshold_is_null_or_blank() -> None:
    metadata = {"data_version": "v6_g0_development"}

    assert _data_version({"data_version": None}, metadata) == "v6_g0_development"
    assert _data_version({"data_version": "  "}, metadata) == "v6_g0_development"


def test_bundle_data_version_prefers_threshold_and_defaults_only_when_both_missing() -> None:
    assert _data_version({"data_version": "v6-rebuilt"}, {"data_version": "v6-old"}) == "v6-rebuilt"
    assert _data_version({}, {}) == "1"
