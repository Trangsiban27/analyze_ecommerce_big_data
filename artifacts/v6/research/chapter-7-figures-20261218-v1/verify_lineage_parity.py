#!/usr/bin/env python3
"""Verify the Chapter 7 evaluation and active-data lineage boundary."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
E1 = ROOT / "artifacts/v6/research/e1-retrospective-h60-v1"
E1_BOUND = ROOT / (
    "artifacts/v6/research/e1-retrospective-h60-approved-"
    "f35607e5ab324790989cc982bf8697b0-v5"
)
E9 = ROOT / (
    "artifacts/v6/research/e9-retrospective-h60-approved-"
    "08901c8f5be346f9825c966a4f36670d-v7"
)
CROSSWALK = ROOT / "artifacts/v6/research/g0-chapter-2-crosswalk-20261218-v10"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def fail_if(condition: bool, message: str) -> None:
    if condition:
        raise SystemExit(message)


e1_protocol_path = E1 / "evaluation_protocol.json"
bound_protocol_path = E1_BOUND / "evaluation_protocol.json"
e1_run_path = E1 / "results/retrospective_run.json"
bound_run_path = E1_BOUND / "results/retrospective_run.json"
e1_pred_path = E1 / "results/test_predictions.parquet"
bound_pred_path = E1_BOUND / "results/test_predictions.parquet"
e1_membership_path = E1 / "results/test_membership.parquet"
bound_membership_path = E1_BOUND / "results/test_membership.parquet"
e14_path = ROOT / "artifacts/v6/research/e14-retrospective-h60-v1/e14_manifest.json"
e15_path = ROOT / "artifacts/v6/research/e15-horizon-audit-h60-v1/e15_manifest.json"
e9_path = E9 / "e9_manifest.json"
crosswalk_path = CROSSWALK / "acceptance.json"
t18_summary_path = ROOT / "artifacts/v6/research/g0-t18-test-exposure-v1/summary.json"
t18_audit_path = ROOT / "artifacts/v6/research/g0-t18-test-exposure-v1/test_exposure_audit.csv"

e1_protocol = read_json(e1_protocol_path)
bound_protocol = read_json(bound_protocol_path)
e1_run = read_json(e1_run_path)
bound_run = read_json(bound_run_path)
e14 = read_json(e14_path)
e15 = read_json(e15_path)
e9 = read_json(e9_path)
crosswalk = read_json(crosswalk_path)
t18 = read_json(t18_summary_path)

fail_if(
    e1_protocol["source_sha256"] != bound_protocol["source_sha256"],
    "E1 protocol source CSV SHA-256 maps differ.",
)
source_lineage = bound_protocol["source_lineage"]
fail_if(
    e9["source_lineage"] != source_lineage,
    "E9 source lineage does not match the source-bound E1 protocol.",
)
active = e9["active_repair_generation"]
generation = crosswalk["pipeline_generation"]
fail_if(
    active["repair_run_id"] != generation["repair_run_id"],
    "E9 repair run differs from the Chapter 2 active generation.",
)
fail_if(
    active["source_run_id"] != source_lineage["source_run_id"]
    or active["source_manifest_sha256"] != source_lineage["source_manifest_sha256"],
    "Active repair source lineage differs from the source-bound E1 lineage.",
)

fail_if(
    sha256(e1_membership_path) != sha256(bound_membership_path),
    "E1 membership outputs are not byte-identical.",
)
left = pd.read_parquet(e1_pred_path)
right = pd.read_parquet(bound_pred_path)
keys = ["scenario", "model", "order_id"]
fail_if(left.duplicated(keys).any() or right.duplicated(keys).any(), "Duplicate E1 prediction keys.")
paired = left.merge(right, on=keys, how="outer", suffixes=("_r1", "_bound"), indicator=True,
                     validate="one_to_one")
fail_if(not paired["_merge"].eq("both").all(), "E1 prediction memberships do not align.")

for col in ("y_main", "threshold"):
    fail_if(
        not paired[f"{col}_r1"].equals(paired[f"{col}_bound"]),
        f"E1 {col} differs across recorded runs.",
    )

max_diffs = {}
for col in ("raw_score", "calibrated_score"):
    max_diffs[col] = float(
        (paired[f"{col}_r1"] - paired[f"{col}_bound"]).abs().max()
    )
    fail_if(max_diffs[col] > 1e-12, f"E1 {col} parity exceeds 1e-12.")

membership_hash = sha256(e1_membership_path)
prediction_hash = sha256(e1_pred_path)
for label, manifest in (("E14", e14), ("E15", e15)):
    inputs = manifest["input_hashes"]
    fail_if(inputs["e1_membership"] != membership_hash, f"{label} membership input mismatch.")
    fail_if(inputs["e1_predictions"] != prediction_hash, f"{label} prediction input mismatch.")
    fail_if(
        inputs["e1_protocol"] != sha256(e1_protocol_path),
        f"{label} protocol input mismatch.",
    )

candidate_n = int(t18["n_candidate_test_orders"])
recorded_overlap = int(t18["recorded_overlap"])
reconstructed_overlap = int(t18["recorded_plus_reconstructed_overlap"])
fail_if(
    not (0 <= recorded_overlap <= reconstructed_overlap <= candidate_n),
    "T18 overlap counts do not reconcile.",
)
exposure_rows = [
    {
        "evidence_scope": "Recorded legacy memberships",
        "overlap_orders": recorded_overlap,
        "not_in_overlap": candidate_n - recorded_overlap,
        "candidate_orders": candidate_n,
        "overlap_percent": 100 * recorded_overlap / candidate_n,
    },
    {
        "evidence_scope": "Recorded plus reconstructed memberships",
        "overlap_orders": reconstructed_overlap,
        "not_in_overlap": candidate_n - reconstructed_overlap,
        "candidate_orders": candidate_n,
        "overlap_percent": 100 * reconstructed_overlap / candidate_n,
    },
]
exposure_csv = OUT / "test_exposure_overlap_summary.csv"
pd.DataFrame(exposure_rows).to_csv(exposure_csv, index=False, float_format="%.8f")

crosswalk_generation = {
    k: generation[k]
    for k in (
        "repair_run_id",
        "feature_run_id",
        "precompute_run_id",
        "feature_code_sha256",
        "precompute_code_sha256",
        "parquet_artifact_sha256",
    )
}

inputs = [
    e1_protocol_path,
    bound_protocol_path,
    e1_run_path,
    bound_run_path,
    e1_pred_path,
    bound_pred_path,
    e1_membership_path,
    bound_membership_path,
    e14_path,
    e15_path,
    e9_path,
    crosswalk_path,
    t18_summary_path,
    t18_audit_path,
]
result = {
    "artifact_id": "chapter-7-lineage-parity-20261218-v1",
    "generated_at": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(timespec="seconds"),
    "status": "PASS_SHARED_SOURCE_AND_SCORE_PARITY_WITH_DISTINCT_GENERATIONS",
    "scope": {
        "protocol_lock_status": "draft",
        "test_independence_status": "partially_exposed",
        "model_retrained": False,
        "claim_boundary": (
            "The active Chapter 2 feature generation is not the feature artifact used to fit the "
            "historical E1 model. The comparison establishes identical source CSV digests, test "
            "membership, labels and near-machine-precision E1 scores across recorded runs; it "
            "does not claim that E1 was refit on the active feature generation."
        ),
    },
    "source_lineage": source_lineage,
    "evaluation_runs": {
        "canonical_e1_r1": {
            "protocol_sha256": sha256(e1_protocol_path),
            "g0_protocol_sha256": e1_protocol["g0_protocol_sha256"],
            "g1_run_sha256": e1_protocol["g1_run_sha256"],
            "run_record_sha256": sha256(e1_run_path),
            "membership_sha256": membership_hash,
            "predictions_sha256": prediction_hash,
            "e14_run_id": e14["run_id"],
            "e15_run_id": e15["run_id"],
        },
        "source_bound_e1": {
            "source_lineage": source_lineage,
            "protocol_sha256": sha256(bound_protocol_path),
            "g0_protocol_sha256": bound_protocol["g0_protocol_sha256"],
            "g1_run_sha256": bound_protocol["g1_run_sha256"],
            "run_record_sha256": sha256(bound_run_path),
            "membership_sha256": sha256(bound_membership_path),
            "predictions_sha256": sha256(bound_pred_path),
        },
        "prediction_comparison": {
            "matched_rows": int(len(paired)),
            "key_columns": keys,
            "labels_exact": True,
            "thresholds_exact": True,
            "max_abs_score_difference": max_diffs,
            "tolerance": 1e-12,
        },
    },
    "active_chapter_2_generation": crosswalk_generation,
    "test_exposure_audit": {
        "status": t18["status"],
        "candidate_test_orders": candidate_n,
        "recorded_overlap_orders": recorded_overlap,
        "recorded_and_reconstructed_overlap_orders": reconstructed_overlap,
        "legacy_union_ids": int(t18["legacy_union_ids"]),
        "human_metric_view_history": t18["human_metric_view_history"],
        "decision_influence_history": t18["decision_influence_history"],
        "summary_csv": {"path": rel(exposure_csv), "sha256": sha256(exposure_csv)},
    },
    "inputs": [{"path": rel(p), "sha256": sha256(p)} for p in inputs],
}

(OUT / "lineage_parity_audit.json").write_text(
    json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

report = f"""# Chapter 7 — source and evaluation lineage audit

**Status:** `{result['status']}`  
**Generated:** {result['generated_at']}  
**Scope:** read-only artifact comparison; no model retraining and no test suite run.

## Verified facts

- Both recorded E1 runs have identical SHA-256 values for all {len(e1_protocol['source_sha256'])} source CSVs.
- The source-bound evaluation records Olist run `{source_lineage['source_run_id']}`, data version `{source_lineage['source_data_version']}`, manifest `{source_lineage['source_manifest_sha256']}`.
- E1 test membership parquet is byte-identical across the two runs (`{membership_hash}`); {len(paired):,} prediction keys (`scenario/model/order_id`) match one-to-one, with labels and thresholds exactly equal.
- Maximum absolute per-order score differences are {max_diffs['raw_score']:.3g} for raw score and {max_diffs['calibrated_score']:.3g} for calibrated score (tolerance `1e-12`). E14 and E15 manifests point to the canonical E1 R1 prediction, membership, and protocol hashes.
- Current Chapter 2 repair/feature generation is separately recorded as repair `{generation['repair_run_id']}` and feature `{generation['feature_run_id']}`. Its output digest is `{generation['parquet_artifact_sha256']}`.
- T18 membership-overlap audit covers {candidate_n:,} candidate test orders. Recorded overlap is {recorded_overlap:,} ({100*recorded_overlap/candidate_n:.2f}%); adding reconstructed memberships gives {reconstructed_overlap:,} ({100*reconstructed_overlap/candidate_n:.2f}%). Human metric-view and decision-influence history remain unknown; overlap alone is not proof that a person saw or acted on a metric.

## Interpretation boundary

The shared raw source hashes and score parity make the retrospective result tables mutually comparable at recorded precision. They do **not** establish that E1 was retrained using the active Chapter 2 feature generation. The historical G0/G1 protocol/run hashes differ between the two E1 records, so the figure keeps the branches distinct. Protocol remains `draft`; test remains `partially_exposed`.

## Inputs

Every input path and SHA-256 is listed in [`lineage_parity_audit.json`](lineage_parity_audit.json).
The derived exposure chart input is [`test_exposure_overlap_summary.csv`](test_exposure_overlap_summary.csv).
"""
(OUT / "lineage_parity_report.md").write_text(report, encoding="utf-8")
print(
    f"PASS: {len(paired):,} matched prediction rows; raw max delta "
    f"{max_diffs['raw_score']:.3g}; calibrated max delta "
    f"{max_diffs['calibrated_score']:.3g}."
)
