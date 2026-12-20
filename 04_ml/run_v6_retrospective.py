"""Freeze and execute a retrospective V6 holdout analysis under an observation proxy."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import pandas as pd

from audit_v6 import DELIVERY, ORDERS, PURCHASE, REVIEWS, ROOT, development_data, parse_columns
from preflight_v6 import development_membership, write_json
from v6_core_data import CUSTOMERS, audit_core_data, require_unique
from v6_development_protocol import prepare_development, validate_source_lineage
from v6_exposure import hash_ids, sha_file
from v6_retrospective_metrics import confidence_intervals, evaluate_metrics
from v6_retrospective_models import forecast

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from features.calibration import apply_platt_array

MODELS = ("constant", "logistic", "random_forest", "spark_gbt", "xgboost")
CODE_FILES = (
    "04_ml/run_v6_retrospective.py", "04_ml/v6_retrospective_metrics.py", "04_ml/v6_retrospective_models.py",
    "04_ml/preflight_v6.py", "04_ml/audit_v6.py", "04_ml/v6_core_data.py", "04_ml/v6_development_protocol.py",
    "04_ml/run_v6_development.py", "04_ml/v6_exposure.py", "04_ml/evaluate.py", "features/transform.py", "features/calibration.py",
    "04_ml/v6_spark_gbt_retro_worker.py",
)


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate_hashes(directory, fingerprints):
    for name, digest in fingerprints.items():
        if sha_file(directory / name) != digest:
            raise ValueError(f"Hash mismatch: {directory / name}")


def freeze(g0: Path, g1: Path, output: Path):
    run_file = g1 / "development_run.json"
    run = load_json(run_file)
    g0_protocol = load_json(g0 / "protocol_manifest.json")
    development = load_json(g1 / "protocol_manifest.json")
    bundle_metadata = load_json(g1 / "xgb_bundle" / "metadata.json")
    if run["scope"] != "DEVELOPMENT_ONLY" or run["test_metrics_computed"]:
        raise ValueError("Expected a development-only artifact with no test metrics.")
    validate_hashes(g1, run["artifact_sha256"])
    validate_hashes(g1 / "xgb_bundle", run["bundle"]["files_sha256"])
    validate_hashes(ROOT, development["code_sha256"])
    g0_digest = sha_file(g0 / "protocol_manifest.json")
    if g0_digest != development["ref_g0_protocol_sha256"]:
        raise ValueError("G0 provenance differs from the recorded development protocol.")
    source_lineage = validate_source_lineage(g0_protocol.get("source_lineage"), "G0")
    if any(
        validate_source_lineage(value, role) != source_lineage
        for value, role in (
            (development.get("source_lineage"), "G1 protocol"),
            (run.get("source_lineage"), "G1 run record"),
            (bundle_metadata.get("source_lineage"), "G1 bundle metadata"),
        )
    ):
        raise ValueError("G0/G1 source lineage differs; E1 cannot be frozen.")
    proposed = development["timestamp_coverage"]
    end = pd.Timestamp(proposed["proposed_observation_end"])
    protocol = {
        "protocol_version": "V6.0", "run_id": "v6-e1-retrospective-h60-r1",
        "formal_protocol_lock_status": "draft", "analysis_lock_status": "locked_for_retrospective",
        "scope": "RETROSPECTIVE_OBSERVATION_PROXY", "test_independence_status": development["test_independence_status"],
        "H_primary_days": development["H_primary_days"], "boundaries_b0_to_b4": development["boundaries_b0_to_b4"],
        "candidate_test_order_ids_sha256": proposed["candidate_test_order_hash"],
        "expected_mature_candidate_count": proposed["n_time_eligible_at_proposed_end"],
        "timestamp_policy": proposed["timestamp_policy"], "source_references": proposed["references"],
        "observation_is_proxy": True, "source_timezone_verified": proposed["source_timezone_verified"],
        "source_snapshot_completion_verified": proposed["source_snapshot_completion_verified"],
        "scenarios": {"primary": end.isoformat(), "cutoff_minus_7_days": (end - pd.Timedelta(days=7)).isoformat()},
        "label_policy": development["label_policy_version"], "population": "S_A: mature and delivered and reviewed within H",
        "model_families": MODELS, "feature_columns": development["predictors"],
        "minimum_labeled_per_class_for_metrics": 200,
        "top_k_fractions": [0.01, 0.05, 0.10, 0.20], "ranking_tie_breaker": "order_id ascending",
        "threshold_policy": development["threshold_rule"], "calibration_policy": development["calibration_policy"],
        "bootstrap": {"models": ["logistic", "xgboost"], "replicates": 1000, "seed": development["seed"],
                      "cluster_key": "connected components through shared customer_unique_id or canonical review_id"},
        "source_lineage": source_lineage,
        "g0_protocol_sha256": g0_digest, "g1_run_sha256": sha_file(run_file),
        "g1_artifacts_sha256": run["artifact_sha256"], "xgb_bundle_files_sha256": run["bundle"]["files_sha256"],
        "xgb_bundle_sha256": run["bundle"]["bundle_sha256"], "source_sha256": development["source_sha256"],
        "evaluation_code_sha256": {name: sha_file(ROOT / name) for name in CODE_FILES},
    }
    output.mkdir(parents=True, exist_ok=False)
    lock = output / "evaluation_protocol.json"
    write_json(lock, protocol)
    print(sha_file(lock))


def test_snapshot(candidate, mature_ids, source, cutoff) -> pd.DataFrame:
    # Scope canonicalization to potentially eligible orders, while using the exact G0 label implementation.
    with TemporaryDirectory(prefix="olist-v6-retrospective-cohort-") as directory:
        scoped = Path(directory)
        candidate.loc[candidate["order_id"].isin(mature_ids), ["order_id", PURCHASE, DELIVERY]].to_csv(
            scoped / ORDERS, index=False, date_format="%Y-%m-%d %H:%M:%S",
        )
        (scoped / REVIEWS).symlink_to((source / REVIEWS).resolve())
        canonical, _ = development_data(scoped, cutoff)
    cohort = candidate[["order_id", PURCHASE, "customer_id"]].merge(
        canonical.drop(columns=PURCHASE), on="order_id", how="left", validate="one_to_one",
    )
    identities = pd.read_csv(source / CUSTOMERS, usecols=["customer_id", "customer_unique_id"], dtype="string")
    return cohort.merge(identities, on="customer_id", how="left", validate="many_to_one")


def test_dates(source: Path, protocol: dict):
    orders = pd.read_csv(source / ORDERS, usecols=["order_id", "customer_id", PURCHASE, DELIVERY],
                         dtype={"order_id": "string", "customer_id": "string"})
    require_unique(orders, ["order_id"], ORDERS)
    parse_columns(orders, [PURCHASE])
    start, end = map(pd.Timestamp, protocol["boundaries_b0_to_b4"][-2:])
    candidate = orders.loc[orders[PURCHASE].ge(start) & orders[PURCHASE].lt(end)].copy()
    cutoff = pd.Timestamp(protocol["scenarios"]["primary"])
    maturity = (candidate[PURCHASE] + pd.Timedelta(days=protocol["H_primary_days"])).le(cutoff)
    if (hash_ids(set(candidate["order_id"])) != protocol["candidate_test_order_ids_sha256"] or
            int(maturity.sum()) != protocol["expected_mature_candidate_count"]):
        raise ValueError("Candidate test IDs or maturity differ from the sealed preflight.")
    return orders["order_id"], candidate, candidate.loc[maturity, "order_id"]


def describe_cohort(name, snapshot, membership, cutoff):
    counts = membership["disposition"].value_counts().sort_index().to_dict()
    selected = membership["disposition"].eq("S_A")
    return {
        "scenario": name, "observation_end": cutoff.isoformat(), "n_candidate": len(snapshot),
        "n_purchase_after_observation": int(snapshot[PURCHASE].gt(cutoff).sum()),
        "n_matured": int(membership["matured"].sum()), "n_labeled": int(selected.sum()),
        "n_positive": int(membership["label_main"].eq(1).sum()), "n_negative": int(membership["label_main"].eq(0).sum()),
        "n_eligible_b": int(membership["eligible_b"].sum()), "n_late_review_observed": int(membership["late_review_observed"].sum()),
        **{group: int(counts.get(group, 0)) for group in (
            "RIGHT_CENSORED", "DELIVERY_UNOBSERVED_AT_EVAL", "DELIVERED_AFTER_H", "MISSING_REVIEW_IN_H", "S_A",
        )},
    }


def measure(g0: Path, g1: Path, source: Path, output: Path, expected_sha: str):
    lock = output / "evaluation_protocol.json"
    result_path = output / "results"
    if result_path.exists():
        raise FileExistsError(f"An evaluation already exists: {result_path}")
    if sha_file(lock) != expected_sha:
        raise ValueError("Evaluation protocol hash mismatch.")
    protocol = load_json(lock)
    if protocol["analysis_lock_status"] != "locked_for_retrospective" or protocol["scope"] != "RETROSPECTIVE_OBSERVATION_PROXY":
        raise ValueError("Expected a sealed retrospective protocol.")
    validate_hashes(ROOT, protocol["evaluation_code_sha256"])
    validate_hashes(source, protocol["source_sha256"])
    validate_hashes(g1, protocol["g1_artifacts_sha256"])
    validate_hashes(g1 / "xgb_bundle", protocol["xgb_bundle_files_sha256"])
    if (sha_file(g0 / "protocol_manifest.json") != protocol["g0_protocol_sha256"] or
            sha_file(g1 / "development_run.json") != protocol["g1_run_sha256"]):
        raise ValueError("The preflight or development lineage differs from the sealed protocol.")
    source_lineage = validate_source_lineage(protocol.get("source_lineage"), "E1 protocol")
    g0_protocol = load_json(g0 / "protocol_manifest.json")
    g1_protocol = load_json(g1 / "protocol_manifest.json")
    g1_run = load_json(g1 / "development_run.json")
    metadata = load_json(g1 / "xgb_bundle" / "metadata.json")
    for value, role in (
        (g0_protocol.get("source_lineage"), "G0"),
        (g1_protocol.get("source_lineage"), "G1 protocol"),
        (g1_run.get("source_lineage"), "G1 run record"),
        (metadata.get("source_lineage"), "G1 bundle metadata"),
    ):
        if validate_source_lineage(value, role) != source_lineage:
            raise ValueError(f"{role} source lineage differs from the sealed E1 protocol.")

    order_ids, candidate, mature_ids = test_dates(source, protocol)
    features, qa = audit_core_data(source, mature_ids, order_ids)
    development, _, development_protocol = prepare_development(g0, source)
    if validate_source_lineage(development_protocol.get("source_lineage"), "G0 development") != source_lineage:
        raise ValueError("Prepared development data does not match the E1 source lineage.")
    raw, thresholds = forecast(g1, development, features, protocol["feature_columns"])
    horizon = protocol["H_primary_days"]
    primary = pd.Timestamp(protocol["scenarios"]["primary"])
    # Test labels are parsed only after the SHA-sealed policy and frozen score reconstruction pass.
    snapshot = test_snapshot(candidate, mature_ids, source, primary)
    models = protocol["model_families"]
    model_ids = {model: f"{protocol['run_id']}_{model}_{expected_sha[:12]}" for model in models}
    model_ids["xgboost"] = metadata["model_id"]

    audit, membership_tables, metrics, top, reliability, predicted = [], [], [], [], [], []
    intervals = None
    for name, timestamp in protocol["scenarios"].items():
        cutoff = pd.Timestamp(timestamp)
        member = development_membership(snapshot, "test", cutoff, horizon).assign(scenario=name)
        stats = describe_cohort(name, snapshot, member, cutoff)
        stats["metrics_reportable"] = min(stats["n_positive"], stats["n_negative"]) >= protocol["minimum_labeled_per_class_for_metrics"]
        audit.append(stats)
        membership_tables.append(member)
        if not stats["metrics_reportable"]:
            continue
        rows = member.loc[member["disposition"].eq("S_A"), ["order_id", "label_main"]].merge(
            snapshot[["order_id", "customer_unique_id", "review_id_selected"]], on="order_id", validate="one_to_one",
        ).sort_values("order_id", ignore_index=True)
        for model in models:
            scores = raw.loc[rows["order_id"], model].to_numpy()
            calibrated = apply_platt_array(scores, thresholds[model]["calibration"])
            rows[f"{model}_raw"] = scores
            rows[f"{model}_calibrated"] = calibrated
            predicted.append(pd.DataFrame({
                "run_id": protocol["run_id"], "scenario": name, "model": model, "model_id": model_ids[model],
                "order_id": rows["order_id"], "y_main": rows["label_main"], "raw_score": scores,
                "calibrated_score": calibrated, "threshold": thresholds[model]["threshold"],
            }))
        model_metrics, model_top, model_reliability = evaluate_metrics(rows, models, thresholds, protocol["top_k_fractions"], name)
        metrics.append(model_metrics)
        top.append(model_top)
        reliability.append(model_reliability)
        if name == "primary":
            settings = protocol["bootstrap"]
            intervals = confidence_intervals(rows, settings["models"], 0.05, settings["replicates"], settings["seed"])

    with TemporaryDirectory(prefix=".evaluation-", dir=output) as temp:
        staging = Path(temp) / "results"
        staging.mkdir()
        pd.DataFrame(audit).to_csv(staging / "cohort_coverage.csv", index=False)
        pd.concat(membership_tables, ignore_index=True).to_parquet(staging / "test_membership.parquet", index=False)
        if metrics:
            pd.concat(metrics, ignore_index=True).to_csv(staging / "test_metrics.csv", index=False)
            pd.concat(top, ignore_index=True).to_csv(staging / "top_k.csv", index=False)
            pd.concat(reliability, ignore_index=True).to_csv(staging / "reliability.csv", index=False)
            pd.concat(predicted, ignore_index=True).to_parquet(staging / "test_predictions.parquet", index=False)
        if intervals is not None:
            intervals.to_csv(staging / "paired_cluster_bootstrap.csv", index=False)
        write_json(staging / "test_source_join.json", qa)
        write_json(staging / "model_thresholds.json", thresholds)
        write_json(staging / "retrospective_run.json", {
            "analysis_scope": protocol["scope"], "formal_protocol_lock_status": "draft",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "evaluation_status": "MEASURED_RETROSPECTIVE" if audit[0]["metrics_reportable"] else "INSUFFICIENT_LABELED_CLASSES",
            "test_independence_status": protocol["test_independence_status"], "evaluation_protocol_sha256": expected_sha,
            "source_lineage": source_lineage,
            "model_ids": model_ids, "xgb_bundle_sha256": protocol["xgb_bundle_sha256"], "development_scores_reproduced": True,
            "artifact_sha256": {file.name: sha_file(file) for file in sorted(staging.iterdir())},
        })
        staging.rename(result_path)
    print(pd.DataFrame(audit)[["scenario", "n_candidate", "n_matured", "n_labeled", "n_positive"]].to_string(index=False))
    print(f"Retrospective results → {result_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["freeze", "measure"])
    parser.add_argument("--g0-dir", required=True, type=Path)
    parser.add_argument("--g1-dir", required=True, type=Path)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "dataset")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--protocol-sha256", help="Hash printed by freeze, required before measuring.")
    args = parser.parse_args()
    if args.command == "freeze":
        freeze(args.g0_dir, args.g1_dir, args.output_dir)
    elif not args.protocol_sha256:
        parser.error("measure requires --protocol-sha256 from freeze")
    else:
        measure(args.g0_dir, args.g1_dir, args.data_dir, args.output_dir, args.protocol_sha256)


if __name__ == "__main__":
    main()
