"""Exercise the private V6 contract with an explicitly synthetic XGBoost bundle."""

import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import numpy as np
import pytest
import xgboost as xgb

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.config import Settings
from app.main import create_app
from app.ml.commerce_risk import ARTIFACTS, artifact_digest
from features.calibration import apply_platt_scalar

MODEL_ID = "synthetic_a_core_fixture"
FEATURES = ["total_price", "item_count", "purchase_weekday", "customer_state__SP", "customer_state__other"]
CALIBRATION = {"method": "platt", "coef": 1.1, "intercept": -0.35}


def write_bundle(path: Path) -> str:
    path.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(13)
    price = rng.uniform(1, 600, 100)
    weekday = rng.integers(0, 7, 100)
    quantity = rng.integers(1, 15, 100)
    in_sp = rng.integers(0, 2, 100)
    inputs = np.column_stack([price, quantity, weekday, in_sp, 1 - in_sp])
    model = xgb.train({"objective": "binary:logistic", "nthread": 1, "max_depth": 2},
                      xgb.DMatrix(inputs, label=(price > 180) & (quantity > 2), feature_names=FEATURES),
                      num_boost_round=5)
    model.save_model(path / "model.json")
    artifacts = {
        "preprocess.json": {
            "scenario_a_features": FEATURES, "scenario_a_numeric_features": FEATURES[:3],
            "numeric_medians": {}, "quantile_bounds": {}, "other_label": "other",
            "categorical_features": ["customer_state"], "categorical_vocabularies": {"customer_state": ["SP", "other"]},
        },
        "metadata.json": {
            "model_id": MODEL_ID, "model_family": "xgboost", "target": "Y_main", "scenario": "A",
            "feature_tier": "A_core", "feature_version": "A_CORE_CHECKOUT_V1", "data_version": "synthetic-v1",
            "evidence": "TECHNICAL_FIXTURE", "commerce_ranges": {
                "total_price": [0, 900_000], "item_count": [1, 15], "purchase_weekday": [0, 6],
            },
        },
        "threshold.json": {"threshold": 0.5, "calibration": CALIBRATION, "data_version": "synthetic-v1"},
    }
    for file, content in artifacts.items():
        (path / file).write_text(json.dumps(content), encoding="utf-8")
    return artifact_digest({name: (path / name).read_bytes() for name in ARTIFACTS})


SNAPSHOT = {
    "snapshot_version": "A_CORE_CHECKOUT_V1", "source_system": "commerce_demo", "input_kind": "SIMULATED_INPUT",
    "placed_at": "2025-11-14T01:30:00Z", "occurred_at": "2025-11-14T01:30:00.001Z",
    "currency": "BRL", "items_total_minor": 22475, "shipping_minor": 1200,
    "item_count": 3, "seller_count": 1, "customer_state": "SP", "customer_zip_prefix": "01001",
    "estimated_delivery_at": "2025-11-21T01:30:00Z",
}
ENDPOINT = "/internal/commerce-risk/score"
HEADERS = {"X-Service-Token": "unit-test-service-token"}


def test_score_fixture_matches_booster_and_calibration(tmp_path):
    expected = write_bundle(tmp_path)
    client = TestClient(create_app(Settings(commerce_service_token=HEADERS["X-Service-Token"],
                                            commerce_risk_bundle_dir=tmp_path, commerce_risk_bundle_sha256=expected)))
    response = client.post(ENDPOINT, json=SNAPSHOT, headers=HEADERS)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "EXPERIMENTAL"
    assert result["model_id"] == MODEL_ID and result["bundle_hash"] == expected
    assert result["evidence"] == "TECHNICAL_FIXTURE"
    model = xgb.Booster(model_file=tmp_path / "model.json")
    # Friday UTC at 01:30 is Thursday at checkout in São Paulo. Monday starts at 0.
    vector = xgb.DMatrix(np.array([[224.75, 3, 3, 1, 0]]), feature_names=FEATURES)
    raw = float(model.predict(vector)[0])
    assert result["raw_score"] == pytest.approx(raw)
    assert result["calibrated_score"] == pytest.approx(apply_platt_scalar(raw, CALIBRATION))

    for fields, reason in (
        ({"input_kind": "COMMERCE_DEMO"}, "SIMULATED_INPUT_REQUIRED"),
        ({"currency": "VND"}, "OOD_CURRENCY"),
        ({"customer_state": "RJ"}, "OOD_GEO"),
        ({"item_count": 25}, "OOD_FEATURE_RANGE"),
        ({"placed_at": "2025-11-14T01:31:00Z"}, "INVALID_SNAPSHOT"),
    ):
        payload = {**SNAPSHOT, **fields}
        assert client.post(ENDPOINT, json=payload, headers=HEADERS).json() == {
            "status": "UNAVAILABLE", "reason_code": reason,
        }
    assert client.post(ENDPOINT, json={**SNAPSHOT, "review_score": 1}, headers=HEADERS).status_code == 422
    assert client.post(ENDPOINT, json=SNAPSHOT).status_code == 403


def test_default_and_wrong_digest_return_no_score(tmp_path):
    write_bundle(tmp_path)
    for directory, digest, reason in (
        (None, None, "BUNDLE_NOT_CONFIGURED"),
        (tmp_path, "0" * 64, "BUNDLE_MISMATCH"),
    ):
        client = TestClient(create_app(Settings(commerce_service_token=HEADERS["X-Service-Token"],
                                                commerce_risk_bundle_dir=directory, commerce_risk_bundle_sha256=digest)))
        assert client.post(ENDPOINT, json=SNAPSHOT, headers=HEADERS).json() == {
            "status": "UNAVAILABLE", "reason_code": reason,
        }
