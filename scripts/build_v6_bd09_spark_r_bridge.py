#!/usr/bin/env python3
"""Run a source-verified Spark feature -> R E8 bridge and compare with pinned E8."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from features.calibration import apply_platt_array
from features.transform import FeatureTransformer


RESEARCH = ROOT / "artifacts/v6/research"
SPARK_FEATURES = RESEARCH / "ch2-order-features-clean-08901c8f5be346f9825c966a4f36670d-v3/order_features_clean_orders.parquet"
SPARK_RUN = RESEARCH / "spark-demo-20261219-v2"
E8 = RESEARCH / "e8-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v6"
E8_COHORT = E8 / "selection_cohort.parquet"
E8_REFERENCE = E8 / "glm_associations.csv"
E1 = RESEARCH / "e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5"
G1 = RESEARCH / "g1-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v4"
R_RUNNER = ROOT / "03_r_analysis/v6_spark_feature_e8_bridge.R"
OUTPUT = RESEARCH / "bd09-spark-ml-r-bridge-20261219-v2"
FEATURE_RUN_ID = "d1e9ab9c4d4d463ab810c05988f0f04f"
REPAIR_RUN_ID = "08901c8f5be346f9825c966a4f36670d"
EXPECTED_N = 13_558
EXPECTED_CLUSTERS = 13_418
NUMERIC_PARITY_TOLERANCE = 1e-8


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_directory(path: Path) -> str:
    entries: list[dict[str, Any]] = []
    for item in sorted(candidate for candidate in path.rglob("*") if candidate.is_file()):
        entries.append({
            "path": item.relative_to(path).as_posix(),
            "size_bytes": item.stat().st_size,
            "sha256": sha256_file(item),
        })
    if not entries:
        raise RuntimeError(f"Empty Spark feature artifact: {path}")
    payload = json.dumps(entries, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> None:
    global SPARK_RUN, SPARK_FEATURES, OUTPUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spark-run-dir", type=Path, default=SPARK_RUN)
    parser.add_argument("--feature-parquet", type=Path, default=SPARK_FEATURES)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    args = parser.parse_args()
    SPARK_RUN = args.spark_run_dir if args.spark_run_dir.is_absolute() else ROOT / args.spark_run_dir
    SPARK_FEATURES = args.feature_parquet if args.feature_parquet.is_absolute() else ROOT / args.feature_parquet
    OUTPUT = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    for path in (SPARK_RUN, SPARK_FEATURES):
        if not path.exists():
            raise FileNotFoundError(f"Required Spark run input is missing: {path}")
    try:
        OUTPUT.relative_to(ROOT)
    except ValueError as exc:
        raise ValueError("Bridge output must be inside this repository.") from exc

    OUTPUT.mkdir(parents=True, exist_ok=False)
    spark_manifest_path = SPARK_RUN / "manifest.json"
    spark_acceptance_path = SPARK_RUN / "acceptance.json"
    e1_protocol_path = E1 / "evaluation_protocol.json"
    e1_run_path = E1 / "results" / "retrospective_run.json"
    e8_manifest_path = E8 / "e8_manifest.json"
    spark_manifest = json.loads(spark_manifest_path.read_text(encoding="utf-8"))
    spark_acceptance = json.loads(spark_acceptance_path.read_text(encoding="utf-8"))
    exported_features = spark_acceptance.get("model_feature_export")
    e1_protocol = json.loads(e1_protocol_path.read_text(encoding="utf-8"))
    e1_run = json.loads(e1_run_path.read_text(encoding="utf-8"))
    e8_manifest = json.loads(e8_manifest_path.read_text(encoding="utf-8"))
    lineage = spark_manifest["source_lineage"]
    require(spark_manifest.get("status") == "PASS_QUERY_SCOPE", "Spark run is not accepted.")
    require(isinstance(exported_features, dict), "Spark run did not produce its model-feature export.")
    exported_path = ROOT / str(exported_features.get("path", ""))
    require(exported_path.resolve() == SPARK_FEATURES.resolve(), "Bridge input is not the feature export from this Spark run.")
    require(exported_features.get("sha256") == sha256_directory(SPARK_FEATURES),
            "Spark model-feature export hash differs from the run acceptance.")
    require(exported_features.get("read_only_mongo_source") is True,
            "Spark feature export is not attested as read-only Mongo input.")
    require(exported_features.get("row_count") == 96_478,
            "Spark model-feature export has an unexpected row count.")
    require(spark_acceptance.get("checks", {}).get("feature_rows_unique_and_count_matches_pointer") is True,
            "Spark acceptance does not confirm the active feature pointer.")
    require(spark_acceptance.get("source_lineage") == lineage,
            "Spark acceptance and manifest source lineage differ.")
    require(lineage.get("feature_run_id") == FEATURE_RUN_ID, "Unexpected Spark feature run.")
    require(lineage.get("repair_run_id") == REPAIR_RUN_ID, "Unexpected Spark repair run.")
    require(e8_manifest.get("source_lineage") == {
        key: lineage[key] for key in (
            "source_run_id", "source_data_version", "source_manifest_sha256",
            "source_scope", "source_stage_status", "source_approval_status",
        )
    }, "E8 and Spark do not share the approved raw-source identity.")
    require(e8_manifest.get("evaluation_run_id") == "v6-e1-retrospective-h60-r1",
            "Unexpected E8 evaluation run.")
    require(e8_manifest.get("formal_protocol_lock_status") == "draft", "Protocol status changed unexpectedly.")
    require(e1_protocol.get("run_id") == e8_manifest.get("evaluation_run_id"), "E1/E8 run IDs differ.")
    require(sha256_file(e1_protocol_path) == e8_manifest.get("evaluation_protocol_sha256"),
            "E1/E8 protocol hashes differ.")
    require(e1_protocol.get("source_lineage") == e8_manifest.get("source_lineage"), "E1/E8 source lineage differs.")
    g1_bundle = G1 / "xgb_bundle"
    for name, expected in e1_protocol["xgb_bundle_files_sha256"].items():
        require(sha256_file(g1_bundle / name) == expected, f"Frozen XGBoost bundle hash mismatch: {name}")
    require(e1_run.get("xgb_bundle_sha256") == e1_protocol.get("xgb_bundle_sha256"),
            "Frozen XGBoost bundle differs from the E1 run.")

    feature_cols = [
        "order_id", "customer_state", "customer_zip_code_prefix", "order_month", "order_day_of_week",
        "item_count", "seller_count", "total_price", "total_freight", "source_run_id", "data_version",
        "feature_run_id", "source_manifest_sha256",
    ]
    spark = pd.read_parquet(SPARK_FEATURES, columns=feature_cols)
    require(len(spark) == 96_478 and spark["order_id"].is_unique,
            "Spark feature output has unexpected row count or duplicate order keys.")
    require(spark["source_run_id"].nunique() == 1 and spark["source_run_id"].iloc[0] == lineage["source_run_id"],
            "Spark feature rows have mixed/wrong source run IDs.")
    require(spark["data_version"].nunique() == 1 and str(spark["data_version"].iloc[0]) == lineage["source_data_version"],
            "Spark feature rows have mixed/wrong data versions.")
    require(spark["feature_run_id"].nunique() == 1 and spark["feature_run_id"].iloc[0] == lineage["feature_run_id"],
            "Spark feature rows have mixed/wrong feature run IDs.")
    require(spark["source_manifest_sha256"].nunique() == 1 and spark["source_manifest_sha256"].iloc[0] == lineage["source_manifest_sha256"],
            "Spark feature rows have mixed/wrong raw source digests.")

    # E8 contributes only cohort membership, outcome label, and cluster key;
    # all regression predictors are selected from the Spark feature artifact.
    e8 = pd.read_parquet(
        E8_COHORT,
        columns=[
            "order_id", "scenario", "selection_group", "label_main", "cluster_id",
            "purchase_month", "purchase_weekday", "customer_state", "customer_zip_prefix", "item_count", "seller_count",
            "total_price", "total_freight",
        ],
    )
    e8 = e8.loc[(e8["scenario"] == "primary") & (e8["selection_group"] == "S_A")].copy()
    require(len(e8) == EXPECTED_N and e8["order_id"].is_unique and e8["label_main"].notna().all(),
            "E8 primary S_A cohort does not match expected labeled membership.")
    joined = e8.merge(spark, on="order_id", how="left", validate="one_to_one", suffixes=("_e8", "_spark"))
    require(joined["feature_run_id"].notna().all(), "Spark feature export does not cover all E8 S_A rows.")

    parity: dict[str, dict[str, float | int | bool]] = {}
    for e8_name, spark_name in (
        ("total_price_e8", "total_price_spark"),
        ("total_freight_e8", "total_freight_spark"),
        ("item_count_e8", "item_count_spark"),
        ("seller_count_e8", "seller_count_spark"),
        ("purchase_month", "order_month"),
    ):
        delta = np.abs(joined[e8_name].astype(float).to_numpy() - joined[spark_name].astype(float).to_numpy())
        maximum = float(np.max(delta))
        parity[e8_name] = {
            "max_absolute_difference": maximum,
            "mismatches_over_tolerance": int(np.sum(delta > NUMERIC_PARITY_TOLERANCE)),
            "passed": bool(maximum <= NUMERIC_PARITY_TOLERANCE),
        }
    state_mismatch = int((joined["customer_state_e8"].fillna("") != joined["customer_state_spark"].fillna("")).sum())
    parity["customer_state"] = {
        "max_absolute_difference": 0.0,
        "mismatches_over_tolerance": state_mismatch,
        "passed": state_mismatch == 0,
    }
    zip_mismatch = int((joined["customer_zip_prefix"].fillna("").astype(str)
                        != joined["customer_zip_code_prefix"].fillna("").astype(str)).sum())
    parity["customer_zip_prefix"] = {
        "max_absolute_difference": 0.0,
        "mismatches_over_tolerance": zip_mismatch,
        "passed": zip_mismatch == 0,
    }
    # The Spark feature stores Sunday=0..Saturday=6; E1 uses Monday=0..Sunday=6.
    mapped_weekday = (joined["order_day_of_week"].astype(int) + 6) % 7
    weekday_delta = np.abs(joined["purchase_weekday"].astype(float).to_numpy() - mapped_weekday.astype(float).to_numpy())
    parity["purchase_weekday_after_calendar_mapping"] = {
        "max_absolute_difference": float(weekday_delta.max()),
        "mismatches_over_tolerance": int(np.sum(weekday_delta > NUMERIC_PARITY_TOLERANCE)),
        "passed": bool(weekday_delta.max() <= NUMERIC_PARITY_TOLERANCE),
    }
    require(all(check["passed"] for check in parity.values()), "Spark feature values differ from the pinned E8 feature references.")
    require(joined["cluster_id"].nunique() == EXPECTED_CLUSTERS, "Unexpected connected-component cluster count.")

    # Directly replay the sealed predictive bundle from Spark features. The label
    # and cluster key are not passed to the feature transformer or booster.
    model_input = pd.DataFrame({
        "order_id": joined["order_id"],
        "purchase_month": joined["order_month"],
        "purchase_weekday": mapped_weekday,
        "customer_state": joined["customer_state_spark"],
        "customer_zip_prefix": joined["customer_zip_code_prefix"],
        "item_count": joined["item_count_spark"],
        "seller_count": joined["seller_count_spark"],
        "total_price": joined["total_price_spark"],
        "total_freight": joined["total_freight_spark"],
    })
    predictors = e1_protocol["feature_columns"]
    transformer = FeatureTransformer.from_json(g1_bundle / "preprocess.json")
    matrix = transformer.transform_batch(model_input[predictors].to_dict("records"))
    booster = xgb.Booster(model_file=str(g1_bundle / "model.json"))
    replay_raw = booster.predict(xgb.DMatrix(matrix, feature_names=transformer.feature_names, nthread=2))
    calibration = json.loads((g1_bundle / "threshold.json").read_text(encoding="utf-8"))["calibration"]
    replay_calibrated = apply_platt_array(replay_raw, calibration)
    canonical_scores = pd.read_parquet(
        E1 / "results" / "test_predictions.parquet",
        columns=["scenario", "model", "model_id", "order_id", "raw_score", "calibrated_score"],
    )
    canonical_scores = canonical_scores.loc[
        (canonical_scores["scenario"] == "primary") & (canonical_scores["model"] == "xgboost")
    ].copy()
    score_pair = model_input[["order_id"]].assign(
        replay_raw_score=replay_raw,
        replay_calibrated_score=replay_calibrated,
    ).merge(canonical_scores, on="order_id", how="left", validate="one_to_one")
    require(len(score_pair) == EXPECTED_N and score_pair["raw_score"].notna().all(),
            "Frozen XGBoost predictions do not cover the Spark-fed S_A cohort.")
    require(score_pair["model_id"].nunique() == 1 and score_pair["model_id"].iloc[0] == e1_run["model_ids"]["xgboost"],
            "Canonical XGBoost model ID differs from the pinned E1 run.")
    raw_delta = np.abs(score_pair["replay_raw_score"].to_numpy() - score_pair["raw_score"].to_numpy())
    calibrated_delta = np.abs(score_pair["replay_calibrated_score"].to_numpy() - score_pair["calibrated_score"].to_numpy())
    score_parity = {
        "raw_score_max_absolute_difference": float(raw_delta.max()),
        "calibrated_score_max_absolute_difference": float(calibrated_delta.max()),
        "rows_compared": len(score_pair),
        "tolerance_rtol": 1e-9,
        "tolerance_atol": 1e-10,
        "passed": bool(
            np.allclose(score_pair["replay_raw_score"], score_pair["raw_score"], rtol=1e-9, atol=1e-10)
            and np.allclose(score_pair["replay_calibrated_score"], score_pair["calibrated_score"], rtol=1e-9, atol=1e-10)
        ),
    }
    require(score_parity["passed"], "Spark-fed XGBoost score replay differs from canonical E1.")
    pd.DataFrame([{
        "scenario": "primary",
        "model": "xgboost",
        "model_id": e1_run["model_ids"]["xgboost"],
        "evaluation_run_id": e1_protocol["run_id"],
        "bundle_sha256": e1_protocol["xgb_bundle_sha256"],
        **score_parity,
    }]).to_csv(OUTPUT / "ml_score_parity.csv", index=False)

    # Keep order IDs only in memory for the many-to-one join. R receives no order IDs.
    cluster_keys = joined["cluster_id"].astype(str).map(
        lambda value: hashlib.sha256(("v6-bd09-spark-r:" + value).encode("utf-8")).hexdigest()
    )
    r_input = pd.DataFrame({
        "label_main": joined["label_main"].astype(int),
        "cluster_key": cluster_keys,
        "total_price": joined["total_price_spark"],
        "total_freight": joined["total_freight_spark"],
        "item_count": joined["item_count_spark"],
        "seller_count": joined["seller_count_spark"],
        "customer_state": joined["customer_state_spark"],
        "purchase_month": joined["order_month"],
    })
    input_path = OUTPUT / "spark_features_to_r_input.csv"
    r_output_path = OUTPUT / "glm_associations_raw.csv"
    r_input.to_csv(input_path, index=False)
    del r_input, joined, spark, e8, model_input, score_pair

    rscript = subprocess.run(
        ["Rscript", str(R_RUNNER), str(input_path), str(r_output_path)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    raw_result = pd.read_csv(r_output_path)
    reference = pd.read_csv(E8_REFERENCE)
    reference = reference.loc[
        (reference["scenario"] == "primary")
        & (reference["dataset_slice"] == "test_S_A")
        & (reference["model"] == "R_A")
    ].copy()
    raw_result = raw_result.sort_values("term").reset_index(drop=True)
    reference = reference.sort_values("term").reset_index(drop=True)
    require(raw_result["term"].tolist() == reference["term"].tolist(), "R bridge term list differs from pinned E8 R_A.")

    numeric_fields = [
        "odds_ratio", "ci95_lower", "ci95_upper", "coefficient_vif",
        "n_population", "n_complete", "n_low", "n_clusters", "rank",
    ]
    comparisons: dict[str, dict[str, float | bool]] = {}
    for field in numeric_fields:
        left = raw_result[field].astype(float).to_numpy()
        right = reference[field].astype(float).to_numpy()
        finite = np.isfinite(left) & np.isfinite(right)
        maximum = float(np.max(np.abs(left[finite] - right[finite]))) if finite.any() else 0.0
        comparisons[field] = {"max_absolute_difference": maximum, "passed": bool(maximum <= NUMERIC_PARITY_TOLERANCE)}
    require(all(result["passed"] for result in comparisons.values()), "Spark-to-R R_A output differs from canonical E8 beyond tolerance.")

    provenance = {
        "source_run_id": lineage["source_run_id"],
        "source_data_version": lineage["source_data_version"],
        "source_manifest_sha256": lineage["source_manifest_sha256"],
        "repair_run_id": lineage["repair_run_id"],
        "feature_run_id": lineage["feature_run_id"],
        "evaluation_run_id": e8_manifest["evaluation_run_id"],
        "evaluation_protocol_sha256": e8_manifest["evaluation_protocol_sha256"],
        "xgb_bundle_sha256": e1_protocol["xgb_bundle_sha256"],
        "e1_protocol_sha256": sha256_file(e1_protocol_path),
        "e1_predictions_sha256": sha256_file(E1 / "results" / "test_predictions.parquet"),
        "source_feature_artifact": SPARK_FEATURES.relative_to(ROOT).as_posix(),
        "source_feature_sha256": sha256_directory(SPARK_FEATURES),
        "feature_code_sha256_from_spark_run": lineage["feature_code_sha256"],
        "r_runner_sha256": sha256_file(R_RUNNER),
        "e8_reference_manifest_sha256": sha256_file(e8_manifest_path),
        "e8_selection_cohort_sha256": sha256_file(E8_COHORT),
        "e8_reference_glm_sha256": sha256_file(E8_REFERENCE),
        "spark_run_manifest_sha256": sha256_file(spark_manifest_path),
        "spark_run_acceptance_sha256": sha256_file(spark_acceptance_path),
    }
    raw_result = raw_result.assign(**provenance)
    raw_result.to_csv(OUTPUT / "glm_associations.csv", index=False)
    r_output_path.unlink()
    session = subprocess.run(["Rscript", "-e", "sessionInfo()"], cwd=ROOT, check=True, capture_output=True, text=True)
    session_text = "\n".join(line.rstrip() for line in session.stdout.splitlines()).strip() + "\n"
    (OUTPUT / "sessionInfo.txt").write_text(session_text, encoding="utf-8")

    artifact_id = f"v6-{OUTPUT.name}"
    acceptance = {
        "artifact_id": artifact_id,
        "status": "PASS_SPARK_FEATURES_REPLAYED_THROUGH_XGBOOST_AND_R",
        "scope": "frozen XGBoost prediction replay plus descriptive R_A reproduction; no model fitting, model selection, or independent validation",
        "source_lineage": {key: lineage[key] for key in (
            "source_run_id", "source_data_version", "source_manifest_sha256",
            "source_scope", "source_stage_status", "source_approval_status",
        )},
        "spark_lineage": {
            "repair_run_id": lineage["repair_run_id"],
            "feature_run_id": lineage["feature_run_id"],
            "feature_artifact_sha256": provenance["source_feature_sha256"],
            "feature_rows": 96_478,
        },
        "evaluation_lineage": {
            "evaluation_run_id": e8_manifest["evaluation_run_id"],
            "evaluation_protocol_sha256": e8_manifest["evaluation_protocol_sha256"],
            "cohort": "primary/test_S_A",
            "horizon_days": 60,
            "n_labeled": EXPECTED_N,
            "n_positive": 1377,
            "n_clusters": EXPECTED_CLUSTERS,
            "formal_protocol_lock_status": "draft",
            "test_independence_status": "partially_exposed",
        },
        "checks": {
            "spark_acceptance_confirms_active_feature_pointer": True,
            "spark_run_contains_read_only_model_feature_export": True,
            "bridge_consumes_feature_export_from_same_spark_run": True,
            "spark_feature_rows_have_single_approved_lineage": True,
            "spark_features_joined_one_to_one_to_e8_membership": True,
            "spark_features_cover_all_labeled_e8_primary_sa_rows": True,
            "feature_values_match_e8_reference_within_1e-8": all(result["passed"] for result in parity.values()),
            "r_uses_spark_feature_export_as_predictor_source": True,
            "r_a_coefficients_and_cluster_ci_match_pinned_e8": all(result["passed"] for result in comparisons.values()),
            "frozen_xgboost_bundle_hash_matches_e1": True,
            "spark_features_directly_scored_by_frozen_xgboost": True,
            "xgboost_raw_and_calibrated_scores_match_e1": score_parity["passed"],
            "order_ids_written_to_r_input_or_outputs": False,
            "canonical_e1_e8_artifacts_modified": False,
            "mongo_write_attempted": False,
        },
        "parity": {"feature_values": parity, "xgboost_scores_vs_e1": score_parity, "r_output_vs_e8": comparisons},
        "limits": [
            "The bridge replays the frozen XGBoost model and descriptive R_A association on the already exposed retrospective test_S_A rows; it does not create independent evaluation.",
            "Canonical E1/E8 artifacts are used as parity references and are not rewritten by this bridge.",
            "Spark Q1-Q7 aggregate query outputs remain separate descriptive outputs and are not used as model predictors.",
            "This read-only run starts from the currently approved Mongo source/repair/feature lineage; it does not re-ingest CSVs or rebuild the active generation.",
            "No raw HTTP status or browser screenshot is recorded; authenticated Research page acceptance is documented separately.",
        ],
    }
    acceptance_path = OUTPUT / "acceptance.json"
    acceptance_path.write_text(json.dumps(acceptance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = [
        "# BD-09 · Spark feature to XGBoost and R bridge",
        "",
        "**Result:** `PASS_SPARK_FEATURES_REPLAYED_THROUGH_XGBOOST_AND_R`; BD-09 remains **PARTIAL**.",
        "",
        "## What this run demonstrates",
        "",
        "The approved Spark feature export `order_features_clean_orders.parquet` (96,478 order rows) was used directly as the predictor source for both (1) replay of the frozen XGBoost bundle and (2) a base-R logistic association reproduction. E8 contributes only primary `test_S_A` membership, its already fixed label, and cluster key; all model and R predictors are selected from Spark. Predictor values (price, freight, item count, seller count, customer state, zip prefix, month, and weekday after explicit calendar mapping) match the pinned E8 feature values within `1e-8`, with no missing S_A rows. Order IDs are used only in memory for joins and score parity and are absent from the R input and all outputs.",
        "",
        f"Frozen XGBoost bundle `{e1_protocol['xgb_bundle_sha256']}` was applied to Spark-sourced rows; raw and calibrated scores match canonical E1 XGBoost scores for all {score_parity['rows_compared']:,} primary S_A rows within rtol `1e-9` and atol `1e-10` (maximum raw difference {score_parity['raw_score_max_absolute_difference']:.3g}; calibrated {score_parity['calibrated_score_max_absolute_difference']:.3g}). No model was fit or retuned. R_A separately reproduces all pinned E8 terms, odds ratios, cluster-robust confidence intervals, VIF, counts and rank within `1e-8`. Each R row records source run/version/digest, repair and feature run IDs, E8 evaluation run, and protocol hash.",
        "",
        "## Lineage",
        "",
        f"- Source: `{lineage['source_run_id']}`, version `{lineage['source_data_version']}`, digest `{lineage['source_manifest_sha256']}`.",
        f"- Repair run: `{lineage['repair_run_id']}`.",
        f"- Spark feature run: `{lineage['feature_run_id']}`.",
        f"- R evaluation context: `{e8_manifest['evaluation_run_id']}`; protocol `{e8_manifest['evaluation_protocol_sha256']}`.",
        "",
        "## Limits",
        "",
        "This is a frozen prediction replay and descriptive R_A reproduction, not a new predictive experiment. It reuses the previously exposed retrospective `test_S_A` cohort only for parity, never tunes or selects a model, and does not alter canonical E1/E8 artifacts. Spark Q1–Q7 aggregates remain descriptive outputs and are not used as predictors. The protocol remains `draft`, test exposure remains `partially_exposed`, and no independent or online-performance claim follows.",
        "",
        "See [acceptance.json](acceptance.json), [manifest.json](manifest.json), [XGBoost score parity](ml_score_parity.csv), [R input](spark_features_to_r_input.csv), [R output](glm_associations.csv), and [R session](sessionInfo.txt).",
        "",
    ]
    report_path = OUTPUT / "report.md"
    report_path.write_text("\n".join(report), encoding="utf-8")
    manifest = {
        "artifact_id": acceptance["artifact_id"],
        "status": acceptance["status"],
        "files_sha256": {
            path.name: sha256_file(path)
            for path in sorted(OUTPUT.iterdir()) if path.is_file()
        },
        "source_lineage": provenance,
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "artifact": str(OUTPUT.relative_to(ROOT)),
        "status": acceptance["status"],
        "rows": EXPECTED_N,
        "feature_parity": all(result["passed"] for result in parity.values()),
        "xgboost_score_parity": score_parity,
        "r_output_parity": all(result["passed"] for result in comparisons.values()),
        "r_stdout": rscript.stdout.strip(),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
