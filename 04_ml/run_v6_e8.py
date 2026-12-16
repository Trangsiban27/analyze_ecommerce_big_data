"""Run the R selection audit against the sealed V6 retrospective cohort."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import xgboost as xgb

from audit_v6 import DELIVERY, ORDERS, PURCHASE, ROOT, parse_columns
from preflight_v6 import development_membership, write_json
from run_v6_retrospective import load_json, test_dates, test_snapshot, validate_hashes
from v6_core_data import audit_core_data, require_unique
from v6_exposure import sha_file
from v6_development_protocol import validate_source_lineage
from v6_retrospective_metrics import cluster_codes

from features.calibration import apply_platt_array
from features.transform import FeatureTransformer

R_SCRIPT = ROOT / "03_r_analysis/v6_selection_audit.R"


def selection_rows(candidate, snapshot, membership, archived):
    """Attach archival evidence without altering the sealed outcomes or maturity."""
    columns = ["order_id", PURCHASE, DELIVERY, "label_available_at", "review_score"]
    rows = candidate[["order_id", DELIVERY, "order_status"]].rename(
        columns={DELIVERY: "delivery_timestamp_in_archive", "order_status": "status_in_archive"},
    ).merge(snapshot[columns], on="order_id", how="left", validate="one_to_one").merge(
        membership, on="order_id", how="left", validate="one_to_one",
    )
    pd.testing.assert_frame_equal(
        rows[archived.columns].sort_values("order_id").reset_index(drop=True),
        archived.sort_values("order_id").reset_index(drop=True),
        check_dtype=False, check_exact=True,
    )
    mature = rows["matured"]
    unobserved = rows["disposition"].eq("DELIVERY_UNOBSERVED_AT_EVAL")
    archived_delivery = rows["delivery_timestamp_in_archive"]
    later_proof = unobserved & archived_delivery.gt(rows["t_eval"]) & rows["status_in_archive"].eq("delivered").fillna(False)
    rows["selection_group"] = rows["disposition"].replace({
        "DELIVERED_AFTER_H": "NOT_DELIVERED_IN_H", "DELIVERY_UNOBSERVED_AT_EVAL": "DELIVERY_TIME_UNKNOWN",
    }).mask(later_proof, "NOT_DELIVERED_IN_H")
    rows["delivery_evidence"] = np.select(
        [~mature, later_proof, unobserved, rows["disposition"].eq("DELIVERED_AFTER_H")],
        ["OUTSIDE_MATURE_COHORT", "ARCHIVED_AFTER_CUTOFF", "MISSING_OR_INVALID", "OBSERVED_AFTER_H"],
        default="OBSERVED_IN_H",
    )
    observed_answer = rows["label_available_at"].le(rows["t_eval"])
    rows["review_in_h"] = mature & observed_answer & rows["label_available_at"].le(rows["followup_end"])
    rows["review_after_h"] = mature & observed_answer & rows["label_available_at"].gt(rows["followup_end"])
    rows["review_score"] = rows["review_score"].astype("Int8")
    rows["delivery_days"] = ((rows[DELIVERY] - rows[PURCHASE]).dt.total_seconds() / 86400).where(rows["eligible_b"])
    rows["cluster_id"] = rows["order_id"].map(dict(zip(snapshot["order_id"], cluster_codes(snapshot), strict=True)))
    return rows.drop(columns="delivery_timestamp_in_archive")


def frozen_scores(features, eligible_ids, bundle, predictors, predictions):
    score_features = features.loc[features["order_id"].isin(eligible_ids)]
    transformer = FeatureTransformer.from_json(bundle / "preprocess.json")
    matrix = transformer.transform_batch(score_features[predictors].to_dict("records"))
    booster = xgb.Booster(model_file=bundle / "model.json")
    raw = booster.predict(xgb.DMatrix(matrix, feature_names=transformer.feature_names, nthread=2))
    calibration = load_json(bundle / "threshold.json")["calibration"]
    scores = score_features[["order_id"]].assign(raw_score=raw, xgb_calibrated=apply_platt_array(raw, calibration))
    if not np.isfinite(scores[["raw_score", "xgb_calibrated"]].to_numpy()).all():
        raise ValueError("Non-finite score from the sealed XGBoost bundle.")
    paired = predictions.merge(scores, on="order_id", how="left", validate="one_to_one", suffixes=("_archived", ""))
    np.testing.assert_allclose(paired["raw_score"], paired["raw_score_archived"], rtol=1e-9, atol=1e-10)
    np.testing.assert_allclose(paired["xgb_calibrated"], paired["calibrated_score"], rtol=1e-9, atol=1e-10)
    return scores.drop(columns="raw_score")


def run(source, retrospective, g1, output, protocol_sha):
    if output.exists():
        raise FileExistsError(f"An audit directory already exists: {output}")
    lock = retrospective / "evaluation_protocol.json"
    validate_hashes(retrospective, {lock.name: protocol_sha})
    protocol = load_json(lock)
    result_dir = retrospective / "results"
    result = load_json(result_dir / "retrospective_run.json")
    if (protocol["analysis_lock_status"] != "locked_for_retrospective" or
            protocol["scope"] != "RETROSPECTIVE_OBSERVATION_PROXY" or
            result["evaluation_protocol_sha256"] != protocol_sha or
            result["evaluation_status"] != "MEASURED_RETROSPECTIVE" or
            result["xgb_bundle_sha256"] != protocol["xgb_bundle_sha256"]):
        raise ValueError("Expected measured results from the sealed retrospective protocol.")
    validate_hashes(g1, protocol["g1_artifacts_sha256"])
    if sha_file(g1 / "development_run.json") != protocol["g1_run_sha256"]:
        raise ValueError("G1 run differs from the sealed E1 protocol.")
    source_lineage = validate_source_lineage(protocol.get("source_lineage"), "E1 protocol")
    g1_run = load_json(g1 / "development_run.json")
    g1_protocol = load_json(g1 / "protocol_manifest.json")
    bundle_metadata = load_json(g1 / "xgb_bundle" / "metadata.json")
    for value, role in (
        (result.get("source_lineage"), "E1 run record"),
        (g1_run.get("source_lineage"), "G1 run record"),
        (g1_protocol.get("source_lineage"), "G1 protocol"),
        (bundle_metadata.get("source_lineage"), "G1 bundle metadata"),
    ):
        if validate_source_lineage(value, role) != source_lineage:
            raise ValueError(f"{role} source lineage differs from the sealed E1 protocol.")
    validate_hashes(ROOT, protocol["evaluation_code_sha256"])
    validate_hashes(source, protocol["source_sha256"])
    input_hashes = {name: result["artifact_sha256"][name] for name in (
        "test_membership.parquet", "test_predictions.parquet", "cohort_coverage.csv",
    )}
    validate_hashes(result_dir, input_hashes)
    bundle = g1 / "xgb_bundle"
    validate_hashes(bundle, protocol["xgb_bundle_files_sha256"])

    orders, candidate, mature_ids = test_dates(source, protocol)
    statuses = pd.read_csv(source / ORDERS, usecols=["order_id", "order_status"], dtype="string")
    candidate = candidate.merge(statuses, on="order_id", how="left", validate="one_to_one")
    parse_columns(candidate, [DELIVERY])
    features, join_audit = audit_core_data(source, candidate["order_id"], orders)
    members = pd.read_parquet(result_dir / "test_membership.parquet")
    require_unique(members, ["scenario", "order_id"], "E1 test membership")
    if set(members["scenario"]) != set(protocol["scenarios"]):
        raise ValueError("Retrospective membership scenarios differ from the seal.")
    predictions = pd.read_parquet(result_dir / "test_predictions.parquet").query(
        "scenario == 'primary' and model == 'xgboost'",
    )
    if set(predictions["order_id"]) != set(members.loc[members["scenario"].eq("primary") & members["label_main"].notna(), "order_id"]):
        raise ValueError("Archived XGBoost scores do not cover the primary S_A population.")
    scores = frozen_scores(features, mature_ids, bundle, protocol["feature_columns"], predictions)
    scenarios = []
    horizon = protocol["H_primary_days"]
    for scenario, end in protocol["scenarios"].items():
        cutoff = pd.Timestamp(end)
        ids = candidate.loc[(candidate[PURCHASE] + pd.Timedelta(days=horizon)).le(cutoff), "order_id"]
        snapshot = test_snapshot(candidate, ids, source, cutoff)
        membership = development_membership(snapshot, "test", cutoff, horizon).assign(scenario=scenario)
        rows = selection_rows(candidate, snapshot, membership, members.loc[members["scenario"].eq(scenario)])
        rows = rows.merge(features, on="order_id", how="left", validate="one_to_one").merge(
            scores, on="order_id", how="left", validate="one_to_one",
        )
        rows["xgb_calibrated"] = rows["xgb_calibrated"].where(rows["matured"])
        scenarios.append(rows)
    cohort = pd.concat(scenarios, ignore_index=True).sort_values(["scenario", "order_id"])
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="olist-v6-e8-", dir=output.parent) as directory:
        temp = Path(directory)
        results = temp / "results"
        results.mkdir()
        cohort.to_parquet(results / "selection_cohort.parquet", index=False)
        r_input = temp / "r_input.csv.gz"
        cohort.to_csv(r_input, index=False, date_format="%Y-%m-%dT%H:%M:%S")
        subprocess.run([
            "Rscript", "--vanilla", str(R_SCRIPT), str(r_input), str(results), protocol["run_id"],
            protocol["label_policy"], str(protocol["bootstrap"]["seed"]),
        ], check=True)
        write_json(results / "source_join.json", join_audit)
        write_json(results / "e8_manifest.json", {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "scope": protocol["scope"], "test_independence_status": protocol["test_independence_status"],
            "source_lineage": source_lineage,
            "formal_protocol_lock_status": protocol["formal_protocol_lock_status"],
            "evaluation_run_id": protocol["run_id"], "evaluation_protocol_sha256": protocol_sha,
            "retrospective_run_sha256": sha_file(result_dir / "retrospective_run.json"),
            "input_artifact_sha256": input_hashes, "source_sha256": protocol["source_sha256"],
            "bootstrap_seed": protocol["bootstrap"]["seed"], "H_primary_days": horizon,
            "scenarios": protocol["scenarios"], "label_policy_version": protocol["label_policy"],
            "XGBoost_bundle_sha256": protocol["xgb_bundle_sha256"], "XGBoost_primary_S_A_score_parity": True,
            "code_sha256": {str(path.relative_to(ROOT)): sha_file(path) for path in (
                Path(__file__), R_SCRIPT, ROOT / "04_ml/run_v6_retrospective.py",
                ROOT / "04_ml/v6_development_protocol.py",
            )},
            "artifact_sha256": {file.name: sha_file(file) for file in sorted(results.iterdir())},
        })
        results.rename(output)
    print(f"E8 selection audit → {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "dataset")
    parser.add_argument("--retrospective-dir", type=Path, required=True)
    parser.add_argument("--g1-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--protocol-sha256", required=True)
    args = parser.parse_args()
    run(args.source, args.retrospective_dir, args.g1_dir, args.output_dir, args.protocol_sha256)
