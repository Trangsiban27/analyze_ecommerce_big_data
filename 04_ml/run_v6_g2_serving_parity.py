"""Measure batch-to-Commerce API parity on the retrospective H60 cohort.

The G1 booster is development-only. A modified copy is marked as a technical
fixture solely to exercise the fail-closed Commerce route without publishing or
serving the research bundle as an evaluated model.
"""

from __future__ import annotations

import argparse
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
from datetime import UTC, datetime
from unittest.mock import patch

import numpy as np
import pandas as pd
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
API_ROOT = ROOT / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))
COMMON_ROOT = ROOT / "services" / "common"
if str(COMMON_ROOT) not in sys.path:
    sys.path.insert(0, str(COMMON_ROOT))

from audit_v6 import ORDERS
from preflight_v6 import write_json
from v6_core_data import audit_core_data, require_unique
from v6_development_protocol import validate_source_lineage
from v6_exposure import sha_file

from features.calibration import apply_platt_array
from features.transform import FeatureTransformer
from app.ml.explainers import group_shap_contributions
from commerce import issue_service_token, json_bytes

DEFAULT_G1 = ROOT / "artifacts/v6/research/g1-development-h60-v1"
DEFAULT_E1 = ROOT / "artifacts/v6/research/e1-retrospective-h60-v1"
DEFAULT_SOURCE = ROOT / "dataset"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g2-serving-parity-fixture-v1"
SCORE_ENDPOINT = "/internal/commerce-risk/score"
SERVICE_TOKEN_SECRET = "g2-parity-local-only-signing-key-v1"
TOLERANCE = 1e-9


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_hashes(root: Path, expected: dict[str, str]) -> None:
    for name, digest in expected.items():
        if sha_file(root / name) != digest:
            raise ValueError(f"Input artifact hash mismatch: {root / name}.")


def stage_technical_bundle(g1: Path, output: Path) -> tuple[Path, str]:
    source = g1 / "xgb_bundle"
    bundle_path = output / "technical_fixture_bundle"
    shutil.copytree(source, bundle_path)
    metadata = load_json(bundle_path / "metadata.json")
    metadata["evidence"] = "TECHNICAL_FIXTURE"
    metadata["model_id"] = metadata["model_id"] + "_g2_parity_fixture"
    metadata["data_version"] = "v6_g1_development_technical_fixture"
    write_json(bundle_path / "metadata.json", metadata)
    threshold = load_json(bundle_path / "threshold.json")
    threshold["data_version"] = metadata["data_version"]
    write_json(bundle_path / "threshold.json", threshold)

    from app.ml.commerce_risk import ARTIFACTS, artifact_digest

    digest = artifact_digest({name: (bundle_path / name).read_bytes() for name in ARTIFACTS})
    return bundle_path, digest


def snapshot_payload(row: pd.Series) -> dict:
    purchase_naive = pd.Timestamp(row["order_purchase_timestamp"])
    placed_at = purchase_naive.tz_localize("America/Sao_Paulo")
    occurred_at = placed_at + pd.Timedelta(seconds=1)
    estimated_delivery_at = placed_at + pd.Timedelta(days=7)
    return {
        "snapshot_version": "A_CORE_CHECKOUT_V1",
        "source_system": "commerce_demo",
        "input_kind": "SIMULATED_INPUT",
        "placed_at": placed_at.isoformat(),
        "occurred_at": occurred_at.isoformat(),
        "currency": "BRL",
        "items_total_minor": int(round(float(row["total_price"]) * 100)),
        "shipping_minor": int(round(float(row["total_freight"]) * 100)),
        "item_count": int(row["item_count"]),
        "seller_count": int(row["seller_count"]),
        "customer_state": str(row["customer_state"]),
        "customer_zip_prefix": str(row["customer_zip_prefix"]),
        "estimated_delivery_at": estimated_delivery_at.isoformat(),
    }


def batch_feature_record(row: pd.Series) -> dict:
    return {
        "purchase_month": int(row["purchase_month"]),
        "purchase_weekday": int(row["purchase_weekday"]),
        "item_count": int(row["item_count"]),
        "seller_count": int(row["seller_count"]),
        "total_price": float(row["total_price"]),
        "total_freight": float(row["total_freight"]),
        "customer_state": str(row["customer_state"]),
        "customer_zip_prefix": str(row["customer_zip_prefix"]),
    }


def run_http_smoke(payload: dict, bundle_path: Path, bundle_digest: str) -> tuple[dict, int, int]:
    import httpx

    from app.config import Settings
    from app.main import create_app

    settings = Settings(
        commerce_order_risk_token_secret=SERVICE_TOKEN_SECRET,
        commerce_risk_bundle_dir=bundle_path,
        commerce_risk_bundle_sha256=bundle_digest,
    )
    app = create_app(settings)

    def signed_body_and_token(value: dict) -> tuple[bytes, str]:
        body = json_bytes(value)
        resource = {"body_sha256": sha256(body).hexdigest()}
        with patch.dict(os.environ, {"COMMERCE_ORDER_RISK_TOKEN_SECRET": SERVICE_TOKEN_SECRET}):
            token = issue_service_token("risk", "risk.score.run", resource=resource)
        return body, token

    async def request_once() -> tuple[dict, int, int]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://g2-parity.local") as client:
            body, service_token = signed_body_and_token(payload)
            response = await client.post(
                SCORE_ENDPOINT,
                content=body,
                headers={"Content-Type": "application/json", "X-Service-Token": service_token},
            )
            missing = {key: value for key, value in payload.items() if key != "shipping_minor"}
            missing_body, missing_token = signed_body_and_token(missing)
            missing_response = await client.post(
                SCORE_ENDPOINT,
                content=missing_body,
                headers={"Content-Type": "application/json", "X-Service-Token": missing_token},
            )
        response.raise_for_status()
        return response.json(), response.status_code, missing_response.status_code

    return asyncio.run(request_once())


def validate_order_worker_contract(result: dict, payload: dict, order_id: str) -> bool:
    sys.path[:0] = [str(ROOT / "services/order"), str(ROOT / "services/common")]
    import risk as order_risk

    score = order_risk.ScoreResult.model_validate(result)
    assessment = order_risk.RiskAssessment.model_validate({
        **score.model_dump(),
        "order_id": order_id,
        "event_id": "g2-parity-contract-event",
        "input_kind": payload["input_kind"],
        "as_of": payload["placed_at"],
        "assessed_at": datetime.now(UTC),
        "feature_version": payload["snapshot_version"],
    })
    return bool(
        assessment.status == "EXPERIMENTAL"
        and assessment.model_id == result["model_id"]
        and assessment.bundle_hash == result["bundle_hash"]
        and assessment.shap_contributions
    )


def run(g1: Path, e1: Path, source: Path, output: Path) -> None:
    if output.exists():
        raise FileExistsError(f"Use a fresh output directory: {output}")

    g1_run = load_json(g1 / "development_run.json")
    g1_protocol = load_json(g1 / "protocol_manifest.json")
    g1_metadata = load_json(g1 / "xgb_bundle/metadata.json")
    if g1_run["scope"] != "DEVELOPMENT_ONLY" or g1_run["test_metrics_computed"]:
        raise ValueError("G1 bundle must remain development-only with no test evaluation.")
    verify_hashes(g1, g1_run["artifact_sha256"])
    verify_hashes(g1 / "xgb_bundle", g1_run["bundle"]["files_sha256"])

    protocol_path = e1 / "evaluation_protocol.json"
    protocol = load_json(protocol_path)
    protocol_sha = sha_file(protocol_path)
    e1_run = load_json(e1 / "results/retrospective_run.json")
    if e1_run["evaluation_protocol_sha256"] != protocol_sha:
        raise ValueError("E1 results do not match the sealed retrospective protocol.")
    if (sha_file(g1 / "development_run.json") != protocol["g1_run_sha256"] or
            protocol["g1_artifacts_sha256"] != g1_run["artifact_sha256"]):
        raise ValueError("Supplied G1 artifacts differ from the G1 run sealed by E1.")
    verify_hashes(g1, protocol["g1_artifacts_sha256"])
    verify_hashes(e1 / "results", e1_run["artifact_sha256"])
    verify_hashes(source, protocol["source_sha256"])
    source_lineage = validate_source_lineage(protocol.get("source_lineage"), "E1 protocol")
    for value, role in (
        (e1_run.get("source_lineage"), "E1 run record"),
        (g1_protocol.get("source_lineage"), "G1 protocol"),
        (g1_run.get("source_lineage"), "G1 run record"),
        (g1_metadata.get("source_lineage"), "G1 bundle metadata"),
    ):
        if validate_source_lineage(value, role) != source_lineage:
            raise ValueError(f"{role} source lineage differs from the sealed E1 protocol.")

    membership = pd.read_parquet(e1 / "results/test_membership.parquet")
    cohort = membership.loc[
        membership["scenario"].eq("primary") & membership["disposition"].eq("S_A"),
        ["order_id", "label_main"],
    ].copy()
    if cohort["order_id"].isna().any() or cohort["order_id"].duplicated().any() or cohort["label_main"].isna().any():
        raise ValueError("E1 H60 S_A membership must have unique IDs and observed labels.")
    predictions = pd.read_parquet(e1 / "results/test_predictions.parquet")
    predictions = predictions.loc[
        predictions["scenario"].eq("primary") & predictions["model"].eq("xgboost"),
        ["order_id", "raw_score", "calibrated_score", "threshold"],
    ]
    if predictions["order_id"].duplicated().any():
        raise ValueError("E1 XGBoost test predictions have duplicate IDs.")
    if set(predictions["order_id"]) != set(cohort["order_id"]):
        raise ValueError("E1 membership and XGBoost prediction IDs differ.")

    all_order_ids = pd.read_csv(source / ORDERS, usecols=["order_id"], dtype={"order_id": "string"})["order_id"]
    require_unique(pd.DataFrame({"order_id": all_order_ids}), ["order_id"], ORDERS)
    core, core_audit = audit_core_data(source, cohort["order_id"], all_order_ids)
    purchase_dates = pd.read_csv(source / ORDERS, usecols=["order_id", "order_purchase_timestamp"],
                                 dtype={"order_id": "string"})
    purchase_dates["order_purchase_timestamp"] = pd.to_datetime(
        purchase_dates["order_purchase_timestamp"], format="%Y-%m-%d %H:%M:%S", errors="coerce",
    )
    rows = (cohort.merge(predictions, on="order_id", validate="one_to_one")
            .merge(core, on="order_id", validate="one_to_one")
            .merge(purchase_dates, on="order_id", validate="one_to_one")
            .sort_values("order_id", ignore_index=True))
    if len(rows) != len(cohort) or rows["order_purchase_timestamp"].isna().any():
        raise ValueError("Reconstructed test feature rows are incomplete.")

    output.mkdir(parents=True, exist_ok=False)
    bundle_path, bundle_digest = stage_technical_bundle(g1, output)
    from app.ml.commerce_risk import CheckoutSnapshot, load_risk_bundle, score_checkout, snapshot_to_feature_record
    from pydantic import ValidationError

    bundle, release = load_risk_bundle(bundle_path, bundle_digest)
    if release.evidence != "TECHNICAL_FIXTURE":
        raise ValueError("The API fixture must not be represented as evaluated evidence.")
    vocab = bundle.transformer.artifacts["categorical_vocabularies"]
    expected_thresholds = predictions["threshold"].dropna().unique()
    if len(expected_thresholds) != 1 or not np.isclose(bundle.threshold, expected_thresholds[0], rtol=0, atol=0):
        raise ValueError("G1 bundle threshold does not match E1 XGBoost results.")

    successful, failures = [], {}
    invalid_schema = 0
    unseen_zip_count = 0
    all_numeric_names = bundle.transformer.artifacts["scenario_a_numeric_features"]
    for row in rows.itertuples(index=False):
        row_dict = pd.Series(row._asdict())
        try:
            payload = snapshot_payload(row_dict)
            snapshot = CheckoutSnapshot.model_validate(payload)
        except (ValidationError, TypeError, ValueError, OverflowError):
            invalid_schema += 1
            failures["INVALID_SNAPSHOT_SCHEMA"] = failures.get("INVALID_SNAPSHOT_SCHEMA", 0) + 1
            continue

        if str(row_dict["customer_zip_prefix"]) not in vocab.get("customer_zip_prefix", []):
            unseen_zip_count += 1
        api_result = score_checkout(snapshot, bundle_path, bundle_digest)
        if api_result["status"] != "EXPERIMENTAL":
            reason = api_result["reason_code"]
            failures[reason] = failures.get(reason, 0) + 1
            continue
        batch_record = batch_feature_record(row_dict)
        api_record = snapshot_to_feature_record(snapshot)
        batch_vector = bundle.transformer.transform_one(batch_record)
        api_vector = bundle.transformer.transform_one(api_record)
        successful.append({
            "order_id": row_dict["order_id"], "label_main": int(row_dict["label_main"]),
            "e1_raw_score": float(row_dict["raw_score"]),
            "e1_calibrated_score": float(row_dict["calibrated_score"]),
            "batch_raw_score": None, "api_raw_score": float(api_result["raw_score"]),
            "batch_raw_margin": None, "api_raw_margin": float(api_result["raw_margin"]),
            "batch_calibrated_score": None, "api_calibrated_score": float(api_result["calibrated_score"]),
            "api_threshold": float(api_result["threshold"]),
            "shap_model_id": api_result["model_id"],
            "shap_bundle_hash": api_result["bundle_hash"],
            "shap_space": api_result["shap_space"],
            "shap_base_value": float(api_result["shap_base_value"]),
            "shap_contributions": api_result["shap_contributions"],
            "feature_vector_equal": bool(np.array_equal(batch_vector, api_vector)),
            "customer_zip_mapped_to_other": str(row_dict["customer_zip_prefix"]) not in vocab.get("customer_zip_prefix", []),
            "total_price": float(row_dict["total_price"]), "total_freight": float(row_dict["total_freight"]),
            **{name: float(row_dict[name]) for name in all_numeric_names},
        })

    if len(successful) < 1000:
        raise ValueError(f"Only {len(successful)} rows passed the API contract; minimum is 1,000.")

    scored = pd.DataFrame(successful)
    feature_names = bundle.transformer.feature_names
    rows_by_id = rows.set_index("order_id", drop=False)
    batch_vectors = bundle.transformer.transform_batch(
        [batch_feature_record(rows_by_id.loc[order_id]) for order_id in scored["order_id"]]
    )
    booster = xgb.Booster(model_file=bundle_path / "model.json")
    matrix = xgb.DMatrix(batch_vectors, feature_names=feature_names, nthread=1)
    batch_raw = booster.predict(matrix)
    batch_margin = booster.predict(matrix, output_margin=True)
    batch_calibrated = apply_platt_array(batch_raw, bundle.calibration)
    native_shap = booster.predict(matrix, pred_contribs=True)
    if native_shap.shape != (len(scored), len(feature_names) + 1):
        raise ValueError("Native XGBoost SHAP output shape does not match feature schema.")
    scored["batch_raw_score"] = batch_raw
    scored["batch_raw_margin"] = batch_margin
    scored["batch_calibrated_score"] = batch_calibrated
    scored["raw_score_abs_diff_api"] = np.abs(scored["batch_raw_score"] - scored["api_raw_score"])
    scored["raw_margin_abs_diff_api"] = np.abs(scored["batch_raw_margin"] - scored["api_raw_margin"])
    scored["calibrated_abs_diff_api"] = np.abs(scored["batch_calibrated_score"] - scored["api_calibrated_score"])
    scored["raw_score_abs_diff_e1"] = np.abs(scored["batch_raw_score"] - scored["e1_raw_score"])
    scored["calibrated_abs_diff_e1"] = np.abs(scored["batch_calibrated_score"] - scored["e1_calibrated_score"])
    scored["batch_decision"] = scored["batch_calibrated_score"].ge(bundle.threshold)
    scored["api_decision"] = scored["api_calibrated_score"].ge(scored["api_threshold"])
    scored["e1_decision"] = scored["e1_calibrated_score"].ge(bundle.threshold)
    batch_shap_base, batch_shap_delta, shap_additivity_error = [], [], []
    for i, score_row in scored.iterrows():
        batch_record = batch_feature_record(rows_by_id.loc[score_row["order_id"]])
        transformed = bundle.transformer.transform_to_dict(batch_record)
        expected_grouped = group_shap_contributions(
            feature_names=feature_names,
            shap_vector=native_shap[i, :-1],
            categorical_features=bundle.transformer.artifacts.get("categorical_features", ()),
            raw_record=batch_record,
            transformed_dict=transformed,
        )
        expected_by_feature = {item["feature"]: float(item["shap_value"]) for item in expected_grouped}
        api_by_feature = {item["feature"]: float(item["shap_value"]) for item in score_row["shap_contributions"]}
        if set(expected_by_feature) != set(api_by_feature):
            batch_shap_delta.append(float("inf"))
        else:
            batch_shap_delta.append(max(abs(expected_by_feature[key] - api_by_feature[key])
                                        for key in expected_by_feature))
        batch_shap_base.append(float(native_shap[i, -1]))
        shap_additivity_error.append(abs(float(score_row["shap_base_value"])
                                         + sum(float(item["shap_value"]) for item in score_row["shap_contributions"])
                                         - float(score_row["api_raw_margin"])))
    scored["batch_shap_base_value"] = batch_shap_base
    scored["shap_base_abs_diff_batch"] = np.abs(scored["shap_base_value"] - scored["batch_shap_base_value"])
    scored["shap_group_max_abs_diff_batch"] = batch_shap_delta
    scored["shap_additivity_abs_error"] = shap_additivity_error

    sample_payload = snapshot_payload(rows.loc[rows["order_id"].eq(scored.iloc[0]["order_id"])].iloc[0])
    http_result, http_status, missing_status = run_http_smoke(sample_payload, bundle_path, bundle_digest)
    worker_contract_ok = validate_order_worker_contract(
        http_result, sample_payload, str(scored.iloc[0]["order_id"]),
    )
    http_smoke = {
        "status_code": http_status,
        "status": http_result.get("status"),
        "model_id_matches": http_result.get("model_id") == release.model_id,
        "bundle_hash_matches": http_result.get("bundle_hash") == bundle_digest,
        "shap_present": bool(http_result.get("shap_contributions")),
        "order_worker_contract_pass": worker_contract_ok,
        "authenticated_route": True,
        "missing_required_shipping_field_status": missing_status,
    }
    if (http_result.get("status") != "EXPERIMENTAL" or not http_smoke["model_id_matches"]
            or not http_smoke["bundle_hash_matches"] or not http_smoke["shap_present"]
            or not worker_contract_ok):
        raise ValueError("Private HTTP API route smoke check failed.")

    train_ranges = release.commerce_ranges
    near_boundary = np.zeros(len(scored), dtype=bool)
    for name in all_numeric_names:
        lo, hi = train_ranges[name]
        width = max(hi - lo, 1e-12)
        gap = np.minimum(scored[name].to_numpy() - lo, hi - scored[name].to_numpy()) / width
        near_boundary |= gap <= 0.01

    parity_summary = {
        "source_lineage": source_lineage,
        "source_cohort": "E1 primary H60 S_A retrospective test",
        "n_source_test_labeled": int(len(rows)),
        "n_api_scored": int(len(scored)),
        "n_unavailable_by_reason": dict(sorted(failures.items())),
        "n_invalid_request_schema": int(invalid_schema),
        "n_valid_but_unseen_zip": int(unseen_zip_count),
        "n_test_positive_low_review": int(scored["label_main"].sum()),
        "n_test_nonpositive_review": int(len(scored) - scored["label_main"].sum()),
        "n_near_numeric_train_boundary_1pct": int(near_boundary.sum()),
        "feature_schema_exact": feature_names == load_json(bundle_path / "preprocess.json")["scenario_a_features"],
        "n_feature_vectors_exact": int(scored["feature_vector_equal"].sum()),
        "feature_vector_max_abs_diff": 0.0,
        "n_raw_probability_api_batch_over_tolerance": int((scored["raw_score_abs_diff_api"] > TOLERANCE).sum()),
        "n_raw_margin_api_batch_over_tolerance": int((scored["raw_margin_abs_diff_api"] > TOLERANCE).sum()),
        "n_calibrated_api_batch_over_tolerance": int((scored["calibrated_abs_diff_api"] > TOLERANCE).sum()),
        "n_raw_probability_batch_e1_over_tolerance": int((scored["raw_score_abs_diff_e1"] > TOLERANCE).sum()),
        "n_calibrated_batch_e1_over_tolerance": int((scored["calibrated_abs_diff_e1"] > TOLERANCE).sum()),
        "max_abs_diff_api_batch": {
            "raw_probability": float(scored["raw_score_abs_diff_api"].max()),
            "raw_margin": float(scored["raw_margin_abs_diff_api"].max()),
            "calibrated_score": float(scored["calibrated_abs_diff_api"].max()),
        },
        "max_abs_diff_batch_e1": {
            "raw_probability": float(scored["raw_score_abs_diff_e1"].max()),
            "calibrated_score": float(scored["calibrated_abs_diff_e1"].max()),
        },
        "n_threshold_decision_mismatch_api_batch": int(scored["api_decision"].ne(scored["batch_decision"]).sum()),
        "n_threshold_decision_mismatch_batch_e1": int(scored["e1_decision"].ne(scored["batch_decision"]).sum()),
        "n_shap_lineage_mismatch": int((scored["shap_model_id"].ne(release.model_id)
                                         | scored["shap_bundle_hash"].ne(bundle_digest)).sum()),
        "n_shap_batch_over_tolerance": int((scored["shap_group_max_abs_diff_batch"] > 1e-6).sum()),
        "n_shap_additivity_over_tolerance": int((scored["shap_additivity_abs_error"] > 1e-5).sum()),
        "shap_space": "log_odds",
        "shap_tolerance": 1e-6,
        "max_shap_additivity_abs_error": float(scored["shap_additivity_abs_error"].max()),
        "max_shap_group_abs_diff_batch": float(scored["shap_group_max_abs_diff_batch"].max()),
        "max_shap_base_abs_diff_batch": float(scored["shap_base_abs_diff_batch"].max()),
        "threshold": float(bundle.threshold),
        "api_http_smoke": http_smoke,
        "score_tolerance": TOLERANCE,
        "evidence_scope": "TECHNICAL_FIXTURE derived from a DEVELOPMENT_ONLY G1 booster; not an evaluated/release bundle",
        "release_gate_status": "PENDING_EVALUATED_BUNDLE_AND_OTHER_G5_CHECKS",
    }
    if (not parity_summary["feature_schema_exact"]
            or parity_summary["n_feature_vectors_exact"] != len(scored)
            or any(parity_summary[key] for key in (
                "n_raw_probability_api_batch_over_tolerance", "n_raw_margin_api_batch_over_tolerance",
                "n_calibrated_api_batch_over_tolerance", "n_raw_probability_batch_e1_over_tolerance",
                "n_calibrated_batch_e1_over_tolerance", "n_threshold_decision_mismatch_api_batch",
                "n_threshold_decision_mismatch_batch_e1", "n_shap_lineage_mismatch",
                "n_shap_batch_over_tolerance", "n_shap_additivity_over_tolerance",
            ))):
        raise ValueError("Batch/API/E1 parity failed; see diagnostic values in the exception context.")

    scored["shap_contributions_json"] = scored["shap_contributions"].map(
        lambda rows: json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    )
    scored.drop(columns=["shap_contributions"]).to_csv(output / "parity_scores.csv", index=False)
    write_json(output / "g2_parity_summary.json", parity_summary)
    report = f"""# G2 Batch/API serving parity — technical fixture

**Result:** batch, API scoring, and E1 retrospective XGBoost scores matched on {len(scored):,} of {len(rows):,} H60 `S_A` test rows that passed the Commerce request/range contract. This validates the feature mapping and score path for a technical fixture only.

## Scope and evidence

- Source cohort: E1 primary H60 retrospective test. Independence remains `{protocol['test_independence_status']}` and the formal evaluation lock remains `{protocol['formal_protocol_lock_status']}`.
- The exercised booster comes from G1, whose run is `DEVELOPMENT_ONLY`. A separate copy is labeled `TECHNICAL_FIXTURE` only to exercise the private API contract; it is not a model release and its result does not pass G5.
- `est_days` is required by the API snapshot but is not part of this G1 A_core feature vector. The fixture supplies a seven-day ETA; it has no effect on the scored vector.
- This run does not validate Mongo persistence, W2 risk ranking/read models, W3 browser detail, or production checkout mapping.

## Results

- API-scored rows: **{len(scored):,}**; unavailable/invalid rows: **{len(rows) - len(scored):,}** (`{json.dumps(parity_summary['n_unavailable_by_reason'], ensure_ascii=False)}`).
- API-to-batch max absolute difference: raw probability `{parity_summary['max_abs_diff_api_batch']['raw_probability']:.3g}`, raw margin `{parity_summary['max_abs_diff_api_batch']['raw_margin']:.3g}`, calibrated score `{parity_summary['max_abs_diff_api_batch']['calibrated_score']:.3g}`.
- Batch-to-E1 max absolute difference: raw probability `{parity_summary['max_abs_diff_batch_e1']['raw_probability']:.3g}`, calibrated score `{parity_summary['max_abs_diff_batch_e1']['calibrated_score']:.3g}`.
- Feature vectors exact: **{parity_summary['n_feature_vectors_exact']:,}/{len(scored):,}**. Threshold `{bundle.threshold:.12g}` and decisions matched across batch, API, and E1.
- SHAP in log-odds: API and native batch contributions match within `1e-6`; max grouped difference `{parity_summary['max_shap_group_abs_diff_batch']:.3g}`, max additivity error `{parity_summary['max_shap_additivity_abs_error']:.3g}`. Every explanation carries the same `model_id` and bundle hash as its score.
- Valid but unseen ZIP values: **{unseen_zip_count:,}**; the fitted `other` bucket handled these as encoded by the transformer. Invalid Brazil/state/ZIP checks remain fail-closed.
- Near a numeric train boundary (within 1% of any fitted range): **{int(near_boundary.sum()):,}**; low-review **{parity_summary['n_test_positive_low_review']:,}**, other labeled reviews **{parity_summary['n_test_nonpositive_review']:,}**.
- Authenticated private HTTP route smoke check: **PASS** (HTTP 200); the Order worker score schema and `RiskAssessment` both parsed the score+SHAP payload. A request missing required `shipping_minor` returned **{missing_status}**. No Mongo persistence was exercised.

See [summary](g2_parity_summary.json), [sample score ledger](parity_scores.csv), and [technical fixture bundle](technical_fixture_bundle/).
"""
    (output / "report.md").write_text(report, encoding="utf-8")
    input_hashes = {
        "g1_development_run": sha_file(g1 / "development_run.json"),
        "g1_protocol": sha_file(g1 / "protocol_manifest.json"),
        "g1_bundle_metadata": sha_file(g1 / "xgb_bundle/metadata.json"),
        "e1_evaluation_protocol": protocol_sha,
        "e1_retrospective_run": sha_file(e1 / "results/retrospective_run.json"),
        "e1_test_predictions": sha_file(e1 / "results/test_predictions.parquet"),
        "e1_test_membership": sha_file(e1 / "results/test_membership.parquet"),
        "source_csv_digest_map_sha256": sha256(
            json.dumps(protocol["source_sha256"], sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
    }
    code_files = [
        "04_ml/run_v6_g2_serving_parity.py", "04_ml/v6_core_data.py", "04_ml/v6_exposure.py",
        "04_ml/v6_development_protocol.py",
        "api/app/ml/commerce_risk.py", "api/app/ml/explainers.py", "api/app/ml/predictor.py", "api/app/routers/commerce_risk.py",
        "features/transform.py", "features/calibration.py", "services/order/risk.py",
    ]
    write_json(output / "g2_parity_manifest.json", {
        "run_id": "v6-g2-serving-parity-fixture-h60-r1",
        "status": "MEASURED_TECHNICAL_FIXTURE",
        "g5_release_gate": "PENDING_EVALUATED_BUNDLE_AND_OTHER_G5_CHECKS",
        "protocol_sha256": protocol_sha,
        "v6_spec_sha256": sha_file(ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"),
        "g1_development_only": True,
        "source_lineage": source_lineage,
        "technical_fixture_bundle_sha256": bundle_digest,
        "input_sha256": input_hashes,
        "code_sha256": {name: sha_file(ROOT / name) for name in code_files},
        "parity_summary_sha256": sha_file(output / "g2_parity_summary.json"),
        "report_sha256": sha_file(output / "report.md"),
        "parity_scores_sha256": sha_file(output / "parity_scores.csv"),
        "exposure_status": protocol["test_independence_status"],
        "core_source_audit": core_audit,
        "score_tolerance": TOLERANCE,
        "research_only": True,
    })


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g1-dir", type=Path, default=DEFAULT_G1)
    parser.add_argument("--e1-dir", type=Path, default=DEFAULT_E1)
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    run(args.g1_dir, args.e1_dir, args.source_dir, args.output_dir)
    print(args.output_dir / "report.md")


if __name__ == "__main__":
    main()
