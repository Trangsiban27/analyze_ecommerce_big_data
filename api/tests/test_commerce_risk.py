"""Exercise the private V6 contract with an explicitly synthetic XGBoost bundle."""

import base64
import hmac
import json
import time
from datetime import datetime
from hashlib import sha256
import importlib.util
from pathlib import Path
import sys
from uuid import uuid4

from fastapi.testclient import TestClient
import numpy as np
import pytest
import xgboost as xgb

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))
ROOT = API_ROOT.parent
COMMON_ROOT = ROOT / "services/common"
if str(COMMON_ROOT) not in sys.path:
    sys.path.insert(0, str(COMMON_ROOT))
workflow_spec = importlib.util.spec_from_file_location(
    "commerce_order_workflow_for_t37", ROOT / "services/order/workflow.py"
)
workflow = importlib.util.module_from_spec(workflow_spec)
sys.modules[workflow_spec.name] = workflow
workflow_spec.loader.exec_module(workflow)

from app.config import Settings
from app.main import create_app
from app.ml.commerce_risk import (
    ARTIFACTS, CheckoutSnapshot, artifact_digest, load_risk_bundle, snapshot_to_feature_record,
)
from features.calibration import apply_platt_scalar

MODEL_ID = "synthetic_a_core_fixture"
FEATURES = [
    "purchase_month", "purchase_weekday", "item_count", "seller_count", "total_price", "total_freight",
    "customer_state__SP", "customer_state__other", "customer_zip_prefix__other",
]
NUMERIC_FEATURES = FEATURES[:6]
CALIBRATION = {"method": "platt", "coef": 1.1, "intercept": -0.35}


def write_bundle(path: Path) -> str:
    path.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(13)
    price = rng.uniform(1, 600, 100)
    freight = rng.uniform(0, 180, 100)
    weekday = rng.integers(0, 7, 100)
    month = rng.integers(1, 13, 100)
    quantity = rng.integers(1, 15, 100)
    sellers = rng.integers(1, 4, 100)
    in_sp = rng.integers(0, 2, 100)
    inputs = np.column_stack([month, weekday, quantity, sellers, price, freight,
                              in_sp, 1 - in_sp, np.ones(100)])
    model = xgb.train({"objective": "binary:logistic", "nthread": 1, "max_depth": 2},
                      xgb.DMatrix(inputs, label=(price > 180) & (quantity > 2), feature_names=FEATURES),
                      num_boost_round=5)
    model.save_model(path / "model.json")
    artifacts = {
        "preprocess.json": {
            "scenario_a_features": FEATURES, "scenario_a_numeric_features": NUMERIC_FEATURES,
            "numeric_medians": {}, "quantile_bounds": {}, "other_label": "other",
            "categorical_features": ["customer_state", "customer_zip_prefix"],
            "categorical_vocabularies": {
                "customer_state": ["SP", "other"], "customer_zip_prefix": ["other"],
            },
        },
        "metadata.json": {
            "model_id": MODEL_ID, "model_family": "xgboost", "target": "Y_main", "scenario": "A",
            "feature_tier": "A_core", "feature_version": "A_CORE_CHECKOUT_V1", "data_version": "synthetic-v1",
            "evidence": "TECHNICAL_FIXTURE", "commerce_ranges": {
                "purchase_month": [1, 12], "purchase_weekday": [0, 6], "item_count": [1, 15],
                "seller_count": [1, 3], "total_price": [0, 900_000], "total_freight": [0, 100_000],
            },
        },
        "threshold.json": {"threshold": 0.5, "calibration": CALIBRATION, "data_version": "synthetic-v1"},
    }
    for file, content in artifacts.items():
        (path / file).write_text(json.dumps(content), encoding="utf-8")
    return artifact_digest({name: (path / name).read_bytes() for name in ARTIFACTS})


def write_evaluated_bundle(path: Path, tamper: str | None = None) -> str:
    write_bundle(path)
    metadata_path = path / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["evidence"] = "EVALUATED_V6"

    protocol = {"protocol_lock_status": "locked_for_test", "test_independence_status": "partially_exposed"}
    if tamper == "unlocked_protocol":
        protocol["protocol_lock_status"] = "draft"
    protocol_bytes = json.dumps(protocol, sort_keys=True, separators=(",", ":")).encode()
    (path / "protocol_manifest.json").write_bytes(protocol_bytes)
    protocol_hash = sha256(protocol_bytes).hexdigest()
    metadata["protocol_manifest_sha256"] = protocol_hash

    gates = {}
    for gate in ("T11", "T12", "T21", "T22"):
        evidence_path = path / "evidence" / f"{gate}.log"
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        evidence_path.write_text(f"{gate}: PASS\n", encoding="utf-8")
        gates[gate] = {
            "status": "PASS",
            "path": f"evidence/{gate}.log",
            "sha256": sha256(evidence_path.read_bytes()).hexdigest(),
        }
    if tamper == "missing_gate":
        gates.pop("T22")
    elif tamper == "failed_gate":
        gates["T21"]["status"] = "FAIL"
    elif tamper == "bad_path":
        gates["T21"]["path"] = "../outside.log"

    manifest = {
        "model_id": MODEL_ID,
        "protocol_manifest_sha256": protocol_hash,
        "artifacts_sha256": {
            name: sha256((path / name).read_bytes()).hexdigest()
            for name in ("model.json", "preprocess.json", "threshold.json")
        },
        "gates": gates,
    }
    manifest_bytes = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    (path / "release_manifest.json").write_bytes(manifest_bytes)
    metadata["release_manifest_sha256"] = sha256(manifest_bytes).hexdigest()
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    if tamper == "artifact_hash":
        with (path / "model.json").open("ab") as model:
            model.write(b"tampered")
    elif tamper == "evidence_hash":
        with (path / "evidence/T12.log").open("a", encoding="utf-8") as evidence:
            evidence.write("tampered\n")
    elif tamper == "protocol_hash":
        with (path / "protocol_manifest.json").open("a", encoding="utf-8") as manifest_file:
            manifest_file.write(" ")
    elif tamper == "release_manifest_hash":
        with (path / "release_manifest.json").open("a", encoding="utf-8") as manifest_file:
            manifest_file.write(" ")

    return artifact_digest({name: (path / name).read_bytes() for name in ARTIFACTS})


SNAPSHOT = {
    "snapshot_version": "A_CORE_CHECKOUT_V1", "source_system": "commerce_demo", "input_kind": "SIMULATED_INPUT",
    "placed_at": "2025-11-14T01:30:00Z", "occurred_at": "2025-11-14T01:30:00.001Z",
    "currency": "BRL", "items_total_minor": 22475, "shipping_minor": 1200,
    "item_count": 3, "seller_count": 1, "customer_state": "SP", "customer_zip_prefix": "01001",
    "estimated_delivery_at": "2025-11-21T01:30:00Z",
}
ENDPOINT = "/internal/commerce-risk/score"
SERVICE_TOKEN_SECRET = "unit-test-commerce-order-risk-token-secret"


def scoped_headers(scope: str, body: bytes | None = None) -> dict[str, str]:
    now = int(time.time())
    claims = {
        "iss": "order",
        "sub": "order",
        "aud": "risk",
        "scope": scope,
        "iat": now,
        "exp": now + 60,
        "jti": str(uuid4()),
    }
    if scope == "risk.score.run":
        assert body is not None
        claims["resource"] = {"body_sha256": sha256(body).hexdigest()}
    else:
        assert body is None

    payload = json.dumps(claims, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    encoded_payload = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    signature = hmac.digest(SERVICE_TOKEN_SECRET.encode("utf-8"), encoded_payload.encode("ascii"), "sha256")
    encoded_signature = base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")
    return {"X-Service-Token": f"{encoded_payload}.{encoded_signature}"}


def score_request(client: TestClient, payload: dict) -> object:
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    headers = {"Content-Type": "application/json", **scoped_headers("risk.score.run", body)}
    return client.post(ENDPOINT, content=body, headers=headers)


def status_headers() -> dict[str, str]:
    return scoped_headers("risk.bundle.status.read")


def test_score_fixture_matches_booster_and_calibration(tmp_path):
    expected = write_bundle(tmp_path)
    client = TestClient(create_app(Settings(commerce_order_risk_token_secret=SERVICE_TOKEN_SECRET,
                                            commerce_risk_bundle_dir=tmp_path, commerce_risk_bundle_sha256=expected)))
    placed = datetime.fromisoformat("2025-11-14T01:30:00+00:00")
    order = {
        "currency": "BRL", "items_total_minor": 22475, "shipping_minor": 1200,
        "items": [
            {"sku": "SKU-A", "qty": 4, "seller_id": "seller-a"},
            {"sku": "SKU-B", "qty": 1, "seller_id": "seller-b"},
        ],
        "address": {"state": "SP", "zip_code": "01001-000"},
        "estimated_delivery_at": datetime.fromisoformat("2025-11-21T01:30:00+00:00"),
        "risk_input_kind": "SIMULATED_INPUT",
    }
    event_payload = workflow.order_placed_snapshot(order, placed)
    occurred_at = "2025-11-14T01:30:00.001Z"
    snapshot = {**event_payload, "occurred_at": occurred_at}
    response = score_request(client, snapshot)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "EXPERIMENTAL"
    assert result["model_id"] == MODEL_ID and result["bundle_hash"] == expected
    assert result["feature_version"] == event_payload["snapshot_version"] == "A_CORE_CHECKOUT_V1"
    assert result["data_version"] == "synthetic-v1"
    assert result["evidence"] == "TECHNICAL_FIXTURE"
    assert event_payload["item_count"] == 2  # Two Olist item rows, although quantity sums to five.
    assert event_payload["seller_count"] == 2
    snapshot_model = CheckoutSnapshot.model_validate(snapshot)
    record = snapshot_to_feature_record(snapshot_model)
    assert record == {
        "purchase_month": 11, "purchase_weekday": 3, "item_count": 2, "seller_count": 2,
        "total_price": 224.75, "total_freight": 12.0, "freight_ratio": pytest.approx(1200 / 22475),
        "est_days": 7.0, "customer_state": "SP", "customer_zip_prefix": "01001",
    }
    bundle, release = load_risk_bundle(tmp_path, expected)
    assert release.model_id == result["model_id"]
    assert release.feature_version == result["feature_version"]
    assert bundle.transformer.feature_names == FEATURES == bundle.estimator.feature_names
    transformed = bundle.transformer.transform_one(record)
    assert transformed.tolist() == pytest.approx([11, 3, 2, 2, 224.75, 12.0, 1, 0, 1])
    model = xgb.Booster(model_file=tmp_path / "model.json")
    vector = xgb.DMatrix(transformed.reshape(1, -1), feature_names=FEATURES)
    raw = float(model.predict(vector)[0])
    assert result["raw_score"] == pytest.approx(raw)
    assert result["calibrated_score"] == pytest.approx(apply_platt_scalar(raw, CALIBRATION))
    assert result["shap_base_value"] + sum(item["shap_value"] for item in result["shap_contributions"]) == pytest.approx(
        result["raw_margin"], abs=1e-5,
    )

    for fields, reason in (
        ({"input_kind": "COMMERCE_DEMO"}, "SIMULATED_INPUT_REQUIRED"),
        ({"currency": "VND"}, "OOD_CURRENCY"),
        ({"customer_state": "XX"}, "OOD_GEO"),
        ({"customer_zip_prefix": "00000"}, "OOD_GEO"),
        ({"item_count": 25}, "OOD_FEATURE_RANGE"),
        ({"seller_count": 4, "item_count": 5}, "OOD_FEATURE_RANGE"),
        ({"placed_at": "2025-11-14T01:31:00Z"}, "INVALID_SNAPSHOT"),
    ):
        payload = {**snapshot, **fields}
        assert score_request(client, payload).json() == {
            "status": "UNAVAILABLE", "reason_code": reason,
        }
    # Valid Brazilian categories absent from the fitted vocabulary fall back to the fitted `other` buckets.
    fallback = score_request(client, {**snapshot, "customer_state": "BA", "customer_zip_prefix": "99999"})
    assert fallback.json()["status"] == "EXPERIMENTAL"
    assert score_request(client, {**snapshot, "review_score": 1}).status_code == 422
    assert score_request(client, {key: value for key, value in snapshot.items() if key != "seller_count"}).status_code == 422
    assert client.post(ENDPOINT, json=snapshot).status_code == 403


def test_checkout_rejects_post_purchase_labels_and_outcomes(tmp_path):
    expected = write_bundle(tmp_path)
    client = TestClient(create_app(Settings(commerce_order_risk_token_secret=SERVICE_TOKEN_SECRET,
                                            commerce_risk_bundle_dir=tmp_path, commerce_risk_bundle_sha256=expected)))
    forbidden = {
        "review_score": 1,
        "review_answer_ts": "2025-11-25T00:00:00Z",
        "review_text": "late delivery",
        "label_main": 0,
        "low_score_m0": 0,
        "payment_status": "SUCCEEDED",
        "payment_succeeded": True,
        "payment_total_minor": 23675,
        "delivered_at": "2025-11-22T00:00:00Z",
        "delivery_days": 8,
        "order_status": "DELIVERED",
    }

    for field, value in forbidden.items():
        response = score_request(client, {**SNAPSHOT, field: value})
        assert response.status_code == 422, field
        assert "raw_score" not in response.json() and "shap_contributions" not in response.json()


def test_bundle_with_post_purchase_feature_is_unservable(tmp_path):
    write_bundle(tmp_path)
    preprocess_path = tmp_path / "preprocess.json"
    preprocess = json.loads(preprocess_path.read_text(encoding="utf-8"))
    preprocess["scenario_a_features"].append("review_score")
    preprocess["scenario_a_numeric_features"].append("review_score")
    preprocess_path.write_text(json.dumps(preprocess), encoding="utf-8")
    expected = artifact_digest({name: (tmp_path / name).read_bytes() for name in ARTIFACTS})
    client = TestClient(create_app(Settings(commerce_order_risk_token_secret=SERVICE_TOKEN_SECRET,
                                            commerce_risk_bundle_dir=tmp_path, commerce_risk_bundle_sha256=expected)))

    result = score_request(client, SNAPSHOT).json()
    assert result == {"status": "UNAVAILABLE", "reason_code": "BUNDLE_MISMATCH"}


def test_default_and_wrong_digest_return_no_score(tmp_path):
    write_bundle(tmp_path)
    for directory, digest, reason in (
        (None, None, "BUNDLE_NOT_CONFIGURED"),
        (tmp_path, "0" * 64, "BUNDLE_MISMATCH"),
    ):
        client = TestClient(create_app(Settings(commerce_order_risk_token_secret=SERVICE_TOKEN_SECRET,
                                                commerce_risk_bundle_dir=directory, commerce_risk_bundle_sha256=digest)))
        assert score_request(client, SNAPSHOT).json() == {
            "status": "UNAVAILABLE", "reason_code": reason,
        }


def test_evaluated_bundle_requires_locked_protocol_and_hashed_t11_t12_t21_t22_evidence(tmp_path):
    expected = write_evaluated_bundle(tmp_path)
    client = TestClient(create_app(Settings(
        commerce_order_risk_token_secret=SERVICE_TOKEN_SECRET,
        commerce_risk_bundle_dir=tmp_path,
        commerce_risk_bundle_sha256=expected,
    )))

    status = client.get("/internal/commerce-risk/status", headers=status_headers())
    assert status.status_code == 200
    assert status.json()["status"] == "CONFIGURED"
    assert status.json()["feature_version"] == "A_CORE_CHECKOUT_V1"
    assert status.json()["evidence"] == "EVALUATED_V6"

    response = score_request(client, SNAPSHOT)
    assert response.status_code == 200
    assert response.json()["evidence"] == "EVALUATED_V6"


@pytest.mark.parametrize(
    "tamper",
    (
        "unlocked_protocol", "missing_gate", "failed_gate", "bad_path",
        "artifact_hash", "evidence_hash", "protocol_hash", "release_manifest_hash",
    ),
)
def test_evaluated_bundle_with_invalid_release_gate_fails_closed(tmp_path, tamper):
    expected = write_evaluated_bundle(tmp_path, tamper=tamper)
    client = TestClient(create_app(Settings(
        commerce_order_risk_token_secret=SERVICE_TOKEN_SECRET,
        commerce_risk_bundle_dir=tmp_path,
        commerce_risk_bundle_sha256=expected,
    )))

    assert client.get("/internal/commerce-risk/status", headers=status_headers()).json()["status"] == "INVALID"
    assert score_request(client, SNAPSHOT).json() == {
        "status": "UNAVAILABLE", "reason_code": "BUNDLE_MISMATCH",
    }
