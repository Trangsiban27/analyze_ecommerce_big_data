#!/usr/bin/env python3
"""Create a deterministic, development-only single-order SHAP illustration."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from features.transform import FeatureTransformer

G0 = ROOT / "artifacts/v6/research/g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v3"
G1 = ROOT / "artifacts/v6/research/g1-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v4"
E1 = ROOT / (
    "artifacts/v6/research/e1-retrospective-h60-approved-"
    "f35607e5ab324790989cc982bf8697b0-v5"
)
BUNDLE = G1 / "xgb_bundle"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def check(ok: bool, message: str) -> None:
    if not ok:
        raise SystemExit(message)


protocol = json.loads((E1 / "evaluation_protocol.json").read_text(encoding="utf-8"))
g0_protocol = json.loads((G0 / "protocol_manifest.json").read_text(encoding="utf-8"))
g1_protocol = json.loads((G1 / "protocol_manifest.json").read_text(encoding="utf-8"))
metadata = json.loads((BUNDLE / "metadata.json").read_text(encoding="utf-8"))
preprocess = json.loads((BUNDLE / "preprocess.json").read_text(encoding="utf-8"))

for name, expected in protocol["xgb_bundle_files_sha256"].items():
    check(sha256(BUNDLE / name) == expected, f"E1 source-bound bundle hash mismatch: {name}")
check(
    sha256(G0 / "development_a_core.parquet")
    == g0_protocol["artifacts_sha256"]["development_a_core.parquet"],
    "G0 development feature input hash mismatch.",
)
check(
    sha256(G0 / "development_membership.parquet")
    == g0_protocol["artifacts_sha256"]["development_membership.parquet"],
    "G0 development membership input hash mismatch.",
)
check(
    sha256(G1 / "protocol_manifest.json") == metadata["protocol_manifest_sha256"],
    "G1 model protocol hash mismatch.",
)

features = pd.read_parquet(G0 / "development_a_core.parquet")
membership = pd.read_parquet(G0 / "development_membership.parquet")
pool = membership.loc[
    membership["horizon_days"].eq(60)
    & membership["split"].eq("val_tune")
    & membership["disposition"].eq("S_A"),
    ["order_id", "split", "horizon_days"],
].copy()
pool["stable_hash"] = pool["order_id"].astype(str).map(
    lambda value: hashlib.sha256(value.encode("utf-8")).hexdigest()
)
chosen = pool.sort_values("stable_hash", kind="stable").iloc[0]
record = features.loc[features["order_id"].eq(chosen["order_id"])]
check(len(record) == 1, "Selected development order is not unique in G0 feature data.")
record_dict = record.iloc[0].to_dict()

transformer = FeatureTransformer(preprocess, scenario="A")
vector = transformer.transform_one(record_dict)
names = transformer.feature_names
check(len(vector) == len(names) == len(preprocess["scenario_a_features"]), "Feature width mismatch.")

booster = xgb.Booster()
booster.load_model(str(BUNDLE / "model.json"))
dmatrix = xgb.DMatrix(vector.reshape(1, -1), feature_names=names)
contrib_matrix = booster.predict(dmatrix, pred_contribs=True)
margin = float(booster.predict(dmatrix, output_margin=True)[0])
probability = float(booster.predict(dmatrix)[0])
contrib = contrib_matrix[0, :-1]
base_value = float(contrib_matrix[0, -1])
additivity_error = float(abs(base_value + contrib.sum() - margin))
check(additivity_error <= 1e-5, f"TreeSHAP additivity error too large: {additivity_error}.")

# Match the selected row to the logged validation prediction without reading test rows.
dev_predictions_path = G1 / "development_predictions.parquet"
dev_predictions = pd.read_parquet(dev_predictions_path)
logged = dev_predictions.loc[
    dev_predictions["model"].eq("xgboost")
    & dev_predictions["split"].eq("val_tune")
    & dev_predictions["order_id"].eq(chosen["order_id"])
]
check(len(logged) == 1, "Selected development order lacks one logged XGBoost prediction.")
logged_probability = float(logged.iloc[0]["raw_score"])
prediction_delta = abs(logged_probability - probability)
check(prediction_delta <= 1e-10, "Reconstructed probability differs from recorded validation prediction.")

groups: dict[str, float] = {}
for name, value in zip(names, contrib, strict=True):
    group = name.split("__", 1)[0] if "__" in name else name
    groups[group] = groups.get(group, 0.0) + float(value)

group_values = {
    "purchase_month": str(record_dict["purchase_month"]),
    "purchase_weekday": str(record_dict["purchase_weekday"]),
    "customer_state": str(record_dict["customer_state"]),
    "customer_zip_prefix": f"{record_dict['customer_zip_prefix']} (mapped to other)",
    "item_count": str(record_dict["item_count"]),
    "seller_count": str(record_dict["seller_count"]),
    "total_price": f"{float(record_dict['total_price']):.2f}",
    "total_freight": f"{float(record_dict['total_freight']):.2f}",
}
group_rows = [
    {
        "group": group,
        "feature_value": group_values[group],
        "shap_raw_margin": contribution,
        "base_value_raw_margin": base_value,
        "reconstructed_raw_margin": margin,
        "model_probability": probability,
    }
    for group, contribution in groups.items()
]
group_frame = pd.DataFrame(group_rows).sort_values("shap_raw_margin")
group_frame.to_csv(OUT / "single_order_shap_grouped.csv", index=False, float_format="%.12g")

feature_rows = [
    {
        "feature": name,
        "feature_value": record_dict.get(name.split("__", 1)[0], ""),
        "shap_raw_margin": float(value),
    }
    for name, value in zip(names, contrib, strict=True)
]
pd.DataFrame(feature_rows).to_csv(
    OUT / "single_order_shap_features.csv", index=False, float_format="%.12g"
)

inputs = [
    G0 / "protocol_manifest.json",
    G0 / "development_a_core.parquet",
    G0 / "development_membership.parquet",
    G1 / "protocol_manifest.json",
    dev_predictions_path,
    BUNDLE / "model.json",
    BUNDLE / "preprocess.json",
    BUNDLE / "metadata.json",
    E1 / "evaluation_protocol.json",
    Path(__file__),
]
summary = {
    "artifact_id": "chapter-7-single-order-shap-development-20261218-v1",
    "generated_at": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(timespec="seconds"),
    "status": "PASS_DEVELOPMENT_ILLUSTRATION",
    "scope": {
        "split": "val_tune",
        "horizon_days": 60,
        "feature_tier": "A_core",
        "feature_count": len(names),
    "selection_rule": "minimum SHA-256(order_id) over H=60 val_tune S_A membership rows with logged predictions; outcome/score is not used for selection",
        "test_rows_read": False,
        "formal_protocol_lock_status": protocol["formal_protocol_lock_status"],
        "test_independence_status": protocol["test_independence_status"],
        "interpretation": "single-row additive explanation in raw-margin log-odds; descriptive example only, not causal or population evidence",
    },
    "example": {
        "order_id_short": str(chosen["order_id"])[:8],
        "order_id_sha256": chosen["stable_hash"],
        "model_id": metadata["model_id"],
        "g1_protocol_manifest_sha256": metadata["protocol_manifest_sha256"],
        "feature_values_by_group": group_values,
        "base_value_raw_margin": base_value,
        "reconstructed_raw_margin": margin,
        "model_probability": probability,
        "recorded_val_tune_raw_score": logged_probability,
        "probability_abs_difference": prediction_delta,
        "tree_shap_additivity_abs_error": additivity_error,
        "sum_group_contributions": float(group_frame["shap_raw_margin"].sum()),
    },
    "input_sha256": {rel(p): sha256(p) for p in inputs},
    "output_sha256": {},
}
for name in ("single_order_shap_grouped.csv", "single_order_shap_features.csv"):
    path = OUT / name
    summary["output_sha256"][name] = sha256(path)
(OUT / "single_order_shap_summary.json").write_text(
    json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

short_report = f"""# Chapter 7 — single-order SHAP illustration

**Status:** `{summary['status']}`  
**Generated:** {summary['generated_at']}  
**Example:** development `val_tune`, H=60, A_core, order reference `{str(chosen['order_id'])[:8]}…`.

The order was selected by the minimum SHA-256 of `order_id` over H=60 `val_tune` `S_A` rows with logged predictions, before inspecting its feature values, score or outcome. No test rows were read. The 35 feature-level TreeSHAP contributions were grouped to the eight A_core concepts for display. Their sum plus base value reconstructs raw-margin log-odds with absolute error `{additivity_error:.3g}`; the resulting model probability matches the stored validation score within `{prediction_delta:.3g}`.

This is one development example, not a representative summary, test explanation, causal effect, customer-facing risk reason, or evidence of production quality. Full contributions and input/code/model hashes are recorded in the adjacent CSV and JSON manifest.
"""
(OUT / "single_order_shap_report.md").write_text(short_report, encoding="utf-8")
print(
    f"PASS: val_tune example {str(chosen['order_id'])[:8]}…, "
    f"SHAP additivity {additivity_error:.3g}, score parity {prediction_delta:.3g}."
)
