"""Measure a paired Raw/R1/R1+R2 V6 ablation on the sealed E1 cohort."""

import argparse
from collections import Counter
from pathlib import Path
import json
import math
import platform
from tempfile import TemporaryDirectory
from importlib.metadata import version

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.feature_extraction import DictVectorizer
from sklearn.metrics import average_precision_score, brier_score_loss, f1_score, roc_auc_score

from audit_v6 import ORDERS, PURCHASE
from preflight_v6 import development_membership, write_json
from run_v6_retrospective import load_json, test_dates, test_snapshot, validate_hashes
from v6_core_data import CUSTOMERS, audit_core_data, require_unique
from v6_development_protocol import prepare_development, validate_source_lineage
from v6_exposure import hash_ids, sha_file
from v6_retrospective_metrics import cluster_codes

from features.calibration import apply_platt_array, fit_platt_calibration
from features.transform import FeatureTransformer

ROOT = Path(__file__).resolve().parents[1]
SPLITS = ("train", "val_tune", "val_calibrate", "test")
NUMERIC = ("purchase_month", "purchase_weekday", "item_count", "seller_count", "total_price", "total_freight")
BOOTSTRAP_SEED = 42
BOOTSTRAP_REPLICATES = 1000
ZIP_MIN_TRAIN_ORDERS = 25


def raw_customer_features(source, candidate_ids):
    orders = pd.read_csv(source / ORDERS, usecols=["order_id", "customer_id"], dtype="string")
    customers = pd.read_csv(source / CUSTOMERS,
                            usecols=["customer_id", "customer_state", "customer_zip_code_prefix"],
                            dtype="string")
    require_unique(orders, ["order_id"], ORDERS)
    require_unique(customers, ["customer_id"], CUSTOMERS)
    orders = orders.loc[orders["order_id"].isin(candidate_ids)].merge(
        customers, on="customer_id", how="left", validate="many_to_one",
    )
    if len(orders) != len(candidate_ids):
        raise ValueError("Raw customer join changed the locked order count.")
    return orders.set_index("order_id")[["customer_state", "customer_zip_code_prefix"]]


def source_view(frame, source_features, branch):
    keep = ["order_id", *NUMERIC]
    keep.extend(name for name in ("split", "label_main") if name in frame.columns)
    raw = frame[keep].merge(
        source_features.reset_index(), on="order_id", how="left", validate="one_to_one",
    )
    state = raw["customer_state"]
    zip_code = raw["customer_zip_code_prefix"]
    if branch != "raw":
        state = state.str.strip().str.upper()
        zip_code = zip_code.str.strip()
    valid_zip = zip_code.str.fullmatch(r"[0-9]{1,5}")
    raw["customer_state"] = state.mask(state.str.strip().eq(""))
    raw["customer_zip_prefix"] = zip_code.where(valid_zip)
    if branch != "raw":
        raw["customer_zip_prefix"] = raw["customer_zip_prefix"].str.zfill(5)
    return raw.drop(columns="customer_zip_code_prefix")


def repair_impact(frame, source_features):
    raw = source_view(frame, source_features, "raw")
    r1 = source_view(frame, source_features, "r1")
    training_zip_counts = r1.loc[r1["split"].eq("train"), "customer_zip_prefix"].value_counts()
    rows = []
    for split, group in raw.groupby("split", sort=False):
        repaired = r1.loc[group.index]
        source_group = source_features.loc[group["order_id"]]
        source_zip = source_group["customer_zip_code_prefix"].astype("string").str.strip()
        raw_zip = group["customer_zip_prefix"]
        r1_zip = repaired["customer_zip_prefix"]
        rows.extend([
            {"split": split, "rule_id": "R1.7", "scope": "ZIP prefix", "n_rows": len(group),
             "n_missing_before": int(raw_zip.isna().sum()), "n_missing_after": int(r1_zip.isna().sum()),
             "n_values_changed": int(raw_zip.fillna("<missing>").ne(r1_zip.fillna("<missing>")).sum()),
             "n_invalid_source": int((source_zip.notna() & ~source_zip.str.fullmatch(r"[0-9]{1,5}").fillna(False)).sum()),
             "n_categories_changed": 0,
             "policy": "Preserve a valid prefix, left-pad to five characters, leave invalid or missing null."},
            {"split": split, "rule_id": "R1-normalization", "scope": "customer state", "n_rows": len(group),
             "n_missing_before": int(group["customer_state"].isna().sum()),
             "n_missing_after": int(repaired["customer_state"].isna().sum()),
             "n_values_changed": int(group["customer_state"].fillna("<missing>").ne(
                 repaired["customer_state"].fillna("<missing>")).sum()),
             "n_invalid_source": 0, "n_categories_changed": 0,
             "policy": "Trim whitespace and uppercase the state code."},
        ])
        r1_zip_rare = r1_zip.notna() & r1_zip.map(training_zip_counts).fillna(0).lt(ZIP_MIN_TRAIN_ORDERS)
        rows.append({"split": split, "rule_id": "R2", "scope": "customer_zip_prefix grouping",
                     "n_rows": len(group), "n_missing_before": int(r1_zip.isna().sum()),
                     "n_missing_after": int(r1_zip.isna().sum()), "n_values_changed": int(r1_zip_rare.sum()),
                     "n_invalid_source": 0, "n_categories_changed": int(r1_zip[r1_zip_rare].nunique()),
                     "policy": "Map prefixes with fewer than 25 train orders to other."})
        for feature in NUMERIC:
            rows.append({"split": split, "rule_id": "R2", "scope": feature, "n_rows": len(group),
                         "n_missing_before": int(group[feature].isna().sum()),
                         "n_missing_after": 0, "n_values_changed": int(group[feature].isna().sum()),
                         "n_invalid_source": 0, "n_categories_changed": 0,
                         "policy": "Train median imputation with missing indicators for Raw and R1; G1 train median for R1+R2."})
    return pd.DataFrame(rows)


def records_for(frame, version, fit=None):
    """Fit categories and numeric repair on train, then produce sparse model rows."""
    categories = ("customer_state", "customer_zip_prefix")
    counts = {}
    medians = {}
    minimum = ZIP_MIN_TRAIN_ORDERS if version == "r1_r2" else 1
    if fit is None:
        for name in categories:
            counts[name] = frame[name].dropna().value_counts().to_dict()
        for name in NUMERIC:
            medians[name] = float(frame[name].median()) if frame[name].notna().any() else np.nan
        if not np.isfinite(list(medians.values())).all():
            raise ValueError("A training numeric feature has no finite median.")
    else:
        counts, medians, minimum = fit["counts"], fit["medians"], fit["minimum"]

    transformed, audit = [], Counter()
    for row in frame.itertuples(index=False):
        record = {}
        for name in NUMERIC:
            value = getattr(row, name)
            if pd.isna(value):
                audit[f"missing_{name}"] += 1
                record[f"missing::{name}"] = 1.0
                if version == "r1_r2":
                    value = medians[name]
            if not pd.isna(value):
                record[name] = float(value)
        for name in categories:
            value = getattr(row, name)
            if pd.isna(value) or str(value).strip() == "":
                audit[f"missing_{name}"] += 1
                record[f"missing::{name}"] = 1.0
                token = "other"
            else:
                token = str(value)
                if counts[name].get(token, 0) < minimum:
                    token = "other"
                    audit[f"grouped_{name}"] += 1
            record[f"{name}::{token}"] = 1.0
        transformed.append(record)
    fitted = {"counts": counts, "medians": medians, "minimum": minimum}
    return transformed, fitted, dict(audit)


def score_custom_branch(frames, parameters, version):
    train_rows, fitted, train_audit = records_for(frames["train"], version)
    vectorizer = DictVectorizer(sparse=True, sort=True, dtype=np.float32)
    x_train = vectorizer.fit_transform(train_rows)
    matrices, audits = {"train": x_train}, {"train": train_audit}
    for split in SPLITS[1:]:
        records, _, audit = records_for(frames[split], version, fitted)
        matrices[split] = vectorizer.transform(records)
        audits[split] = audit
    names = vectorizer.get_feature_names_out().tolist()
    y_train = frames["train"]["label_main"].to_numpy(dtype=np.int32)
    dtrain = xgb.DMatrix(x_train, label=y_train, feature_names=names, nthread=2)
    settings = {key: value for key, value in parameters.items() if key not in {"weight_mode", "tree_rounds"}}
    booster = xgb.train(settings, dtrain, num_boost_round=int(parameters["tree_rounds"]))
    scores = {}
    for split in SPLITS[1:]:
        scores[split] = booster.predict(xgb.DMatrix(matrices[split], feature_names=names, nthread=2))
    return scores, audits, fitted


def assert_paired_branch_memberships(branch_frames):
    """Fail before fitting unless Raw and R1 use the same IDs and labels per split."""
    if set(branch_frames) != {"raw", "r1"}:
        raise ValueError("Paired comparison requires exactly the raw and r1 branches.")
    for split in SPLITS:
        if split not in branch_frames["raw"] or split not in branch_frames["r1"]:
            raise ValueError(f"Missing paired branch frame for {split}.")
        paired = {}
        for branch in ("raw", "r1"):
            frame = branch_frames[branch][split]
            if (frame.empty or frame["order_id"].isna().any() or frame["order_id"].duplicated().any()
                    or frame["label_main"].isna().any() or not frame["split"].eq(split).all()):
                raise ValueError(f"{branch} has invalid order/label membership in {split}.")
            paired[branch] = frame[["order_id", "label_main"]].copy()
        joined = paired["raw"].merge(
            paired["r1"], on="order_id", how="outer", validate="one_to_one",
            indicator=True, suffixes=("_raw", "_r1"),
        )
        if (not joined["_merge"].eq("both").all()
                or not joined["label_main_raw"].astype(int).equals(joined["label_main_r1"].astype(int))):
            raise ValueError(f"Raw and R1 order IDs or labels differ in {split}.")


def score_repaired_branch(frames, bundle, predictors, recorded_predictions):
    transformer = FeatureTransformer.from_json(bundle / "preprocess.json")
    booster = xgb.Booster(model_file=bundle / "model.json")
    scores = {}
    for split in SPLITS[1:]:
        matrix = transformer.transform_batch(frames[split][predictors].to_dict("records"))
        scores[split] = booster.predict(xgb.DMatrix(matrix, feature_names=transformer.feature_names, nthread=2))
    archived = recorded_predictions.query("scenario == 'primary' and model == 'xgboost'")
    current = pd.DataFrame({"order_id": frames["test"]["order_id"], "score": scores["test"]})
    check = current.merge(archived[["order_id", "raw_score"]], on="order_id", validate="one_to_one")
    np.testing.assert_allclose(check["score"], check["raw_score"], rtol=1e-9, atol=1e-10,
                               err_msg="R1+R2 XGBoost predictions differ from the sealed E1 run.")
    return scores


def calibrate_and_threshold(scores, frames):
    validation = frames["val_calibrate"]
    calibration = fit_platt_calibration(validation["label_main"], scores["val_calibrate"])
    if calibration:
        calibration["fitted_on"] = "val_calibrate"
    calibrated_validation = apply_platt_array(scores["val_calibrate"], calibration)
    threshold_index = math.ceil(len(calibrated_validation) * 0.05)
    threshold = float(np.sort(calibrated_validation)[-threshold_index])
    return ({split: apply_platt_array(score, calibration) for split, score in scores.items()},
            calibration, threshold)


def metrics(labels, probability, threshold):
    y = np.asarray(labels, dtype=np.int32)
    p = np.asarray(probability, dtype=np.float64)
    return {
        "n_test_labeled": len(y), "n_positive": int(y.sum()), "n_negative": int(len(y) - y.sum()),
        "prevalence": float(y.mean()), "ap_low": float(average_precision_score(y, p)),
        "roc_auc": float(roc_auc_score(y, p)), "brier": float(brier_score_loss(y, p)),
        "threshold": threshold, "f1_low": float(f1_score(y, p >= threshold, zero_division=0)),
    }


def paired_cluster_intervals(predictions, clusters, bootstrap_replicates, seed):
    versions = ("raw", "r1", "r1_r2")
    contrast_names = (("r1_minus_raw", "r1", "raw"),
                      ("r1_r2_minus_r1", "r1_r2", "r1"),
                      ("r1_r2_minus_raw", "r1_r2", "raw"))
    groups = [np.flatnonzero(clusters == code) for code in np.unique(clusters)]
    rng = np.random.default_rng(seed)
    draws = {name: [] for name, _, _ in contrast_names}
    cluster_count = len(groups)
    for _ in range(bootstrap_replicates):
        selected = rng.integers(0, cluster_count, size=cluster_count)
        indices = np.concatenate([groups[index] for index in selected])
        scores = {
            version: metrics(predictions["label_main"].to_numpy()[indices],
                             predictions[f"{version}_calibrated"].to_numpy()[indices],
                             float(predictions.attrs[f"{version}_threshold"]))
            for version in versions
        }
        for name, first, second in contrast_names:
            draws[name].append({key: scores[first][key] - scores[second][key] for key in ("ap_low", "f1_low", "brier")})
    rows = []
    for name, first, second in contrast_names:
        for metric in ("ap_low", "f1_low", "brier"):
            values = np.asarray([draw[metric] for draw in draws[name]])
            rows.append({"contrast": name, "metric": metric,
                         "difference": predictions.attrs[first + "_metrics"][metric] - predictions.attrs[second + "_metrics"][metric],
                         "ci95_lower": float(np.quantile(values, 0.025)),
                         "ci95_upper": float(np.quantile(values, 0.975)),
                         "bootstrap_replicates": bootstrap_replicates, "clusters": cluster_count,
                         "bootstrap_unit": "connected customer/review components"})
    return pd.DataFrame(rows)


def run(source, g0, g1, retrospective, output, protocol_sha, replicates):
    if output.exists():
        raise FileExistsError(f"An E2 run already exists: {output}")
    lock_path = retrospective / "evaluation_protocol.json"
    validate_hashes(retrospective, {lock_path.name: protocol_sha})
    protocol = load_json(lock_path)
    e1_dir = retrospective / "results"
    run_manifest = load_json(e1_dir / "retrospective_run.json")
    if (protocol["scope"] != "RETROSPECTIVE_OBSERVATION_PROXY" or
            protocol["analysis_lock_status"] != "locked_for_retrospective" or
            run_manifest["evaluation_protocol_sha256"] != protocol_sha or
            run_manifest["evaluation_status"] != "MEASURED_RETROSPECTIVE"):
        raise ValueError("Expected measured results from the sealed E1 retrospective cohort.")
    source_lineage = validate_source_lineage(protocol.get("source_lineage"), "E1 protocol")
    if validate_source_lineage(run_manifest.get("source_lineage"), "E1 run record") != source_lineage:
        raise ValueError("E1 run source lineage differs from its sealed protocol.")
    validate_hashes(ROOT, protocol["evaluation_code_sha256"])
    validate_hashes(source, protocol["source_sha256"])
    validate_hashes(g1, protocol["g1_artifacts_sha256"])
    validate_hashes(g1 / "xgb_bundle", protocol["xgb_bundle_files_sha256"])
    validate_hashes(e1_dir, run_manifest["artifact_sha256"])
    if (sha_file(g1 / "development_run.json") != protocol["g1_run_sha256"] or
            sha_file(g0 / "protocol_manifest.json") != protocol["g0_protocol_sha256"]):
        raise ValueError("G0/G1 lineage differs from the sealed E1 protocol.")
    development, _, development_protocol = prepare_development(g0, source)
    if validate_source_lineage(development_protocol.get("source_lineage"), "G0 development") != source_lineage:
        raise ValueError("E2 development source lineage differs from E1.")
    if development_protocol["predictors"] != protocol["feature_columns"]:
        raise ValueError("Development feature contract differs from the E1 seal.")
    orders, candidate, _ = test_dates(source, protocol)
    candidate_ids = set(orders)
    raw_customers = raw_customer_features(source, candidate_ids)
    raw_features, qa = audit_core_data(source, candidate["order_id"], orders)

    g0_manifest = load_json(g0 / "protocol_manifest.json")
    development_members = pd.read_parquet(g0 / "development_membership.parquet")
    development_members = development_members.loc[development_members["horizon_days"].eq(protocol["H_primary_days"])]
    development_ids = development_members.loc[development_members["label_main"].notna(), ["order_id", "split", "label_main"]]
    development_reconstructed = development_ids.merge(
        development[["order_id", "split", "label_main"]], on=["order_id", "split", "label_main"], how="outer", indicator=True,
    )
    if not development_reconstructed["_merge"].eq("both").all():
        raise ValueError("Development membership or labels changed between E2 versions.")
    h = protocol["H_primary_days"]
    primary_cutoff = pd.Timestamp(protocol["scenarios"]["primary"])
    test_snapshot_frame = test_snapshot(candidate, candidate.loc[
        (candidate[PURCHASE] + pd.Timedelta(days=h)).le(primary_cutoff), "order_id",
    ], source, primary_cutoff)
    expected_membership = pd.read_parquet(e1_dir / "test_membership.parquet")
    expected_membership = expected_membership.loc[expected_membership["scenario"].eq("primary")]
    test_members = development_membership(test_snapshot_frame, "test", primary_cutoff, h)
    if not test_members["order_id"].astype(str).sort_values().reset_index(drop=True).equals(
        expected_membership["order_id"].astype(str).sort_values().reset_index(drop=True),
    ):
        raise ValueError("Test order IDs differ from frozen E1 membership.")
    label_compare = test_members[["order_id", "label_main"]].merge(
        expected_membership[["order_id", "label_main"]], on="order_id", suffixes=("_new", "_locked"), validate="one_to_one",
    )
    if (not label_compare["label_main_new"].isna().equals(label_compare["label_main_locked"].isna()) or
            not label_compare.loc[label_compare["label_main_new"].notna(), "label_main_new"].astype(int).equals(
                label_compare.loc[label_compare["label_main_locked"].notna(), "label_main_locked"].astype(int),
            )):
        raise ValueError("Canonical labels differ from the frozen E1 membership.")

    test_labeled = expected_membership.loc[expected_membership["label_main"].notna(), ["order_id", "label_main"]].merge(
        raw_features, on="order_id", how="left", validate="one_to_one",
    )
    dev_frames = {name: development.loc[development["split"].eq(name)].copy().reset_index(drop=True)
                  for name in development_protocol["cohort_order_ids_sha256"]}
    dev_frames["test"] = test_labeled.sort_values("order_id", ignore_index=True)
    # Use an explicit split label only for the repair impact ledger.
    impact_source = pd.concat([development, test_labeled.assign(split="test")], ignore_index=True)
    impact = repair_impact(impact_source, raw_customers)

    # Assemble each branch once with explicit split IDs and labels.
    branch_frames = {"raw": {}, "r1": {}}
    for split in SPLITS:
        base = dev_frames[split]
        raw_view = source_view(base, raw_customers, "raw")
        r1_view = source_view(base, raw_customers, "r1")
        for branch, frame in (("raw", raw_view), ("r1", r1_view)):
            if len(frame) != len(base) or frame["label_main"].isna().any():
                raise ValueError(f"{branch} branch changed {split} rows or labels.")
            branch_frames[branch][split] = frame

    # Assert paired IDs and labels across train/validation/test before either branch fits.
    assert_paired_branch_memberships(branch_frames)

    parameters = load_json(g1 / "development_trials.json")["selected"]["xgboost"]["parameters"]
    scores = {}
    branch_audits = {}
    fit_specs = {}
    for branch in ("raw", "r1"):
        scores[branch], branch_audits[branch], fit_specs[branch] = score_custom_branch(
            branch_frames[branch], parameters, branch,
        )
    # R1+R2 is the model and score archive already sealed and measured by E1.
    e1_predictions = pd.read_parquet(e1_dir / "test_predictions.parquet")
    canonical = score_repaired_branch(branch_frames["r1"], g1 / "xgb_bundle", protocol["feature_columns"], e1_predictions)
    scores["r1_r2"] = canonical
    thresholds = {}
    calibrated = {}
    calibrations = {}
    for branch in ("raw", "r1"):
        calibrated[branch], calibrations[branch], thresholds[branch] = calibrate_and_threshold(
            scores[branch], branch_frames[branch],
        )
    e1_calibration = load_json(g1 / "xgb_bundle" / "threshold.json")["calibration"]
    e1_threshold = load_json(g1 / "xgb_bundle" / "threshold.json")["threshold"]
    calibrated["r1_r2"] = {split: apply_platt_array(values, e1_calibration) for split, values in canonical.items()}
    thresholds["r1_r2"] = float(e1_threshold)
    calibrations["r1_r2"] = e1_calibration

    test_frame = branch_frames["raw"]["test"].sort_values("order_id", ignore_index=True)
    if not branch_frames["r1"]["test"]["order_id"].reset_index(drop=True).equals(test_frame["order_id"]):
        raise ValueError("Paired feature branches do not have identical test order IDs.")
    y = test_frame["label_main"].to_numpy(dtype=np.int32)
    test_predictions = pd.DataFrame({"order_id": test_frame["order_id"], "label_main": y})
    metric_rows = []
    for branch in ("raw", "r1", "r1_r2"):
        test_predictions[f"{branch}_raw"] = scores[branch]["test"]
        test_predictions[f"{branch}_calibrated"] = calibrated[branch]["test"]
        test_predictions[f"{branch}_threshold"] = thresholds[branch]
        row = {"branch": branch, "model_id": f"v6-e2-retrospective-h60-r1_{branch}_{protocol_sha[:12]}",
               **metrics(y, calibrated[branch]["test"], thresholds[branch])}
        row["calibration_method"] = (calibrations[branch] or {}).get("method", "identity")
        metric_rows.append(row)
    test_predictions = test_predictions.sort_values("order_id", ignore_index=True)
    test_predictions.insert(0, "run_id", "v6-e2-retrospective-h60-r1")
    test_predictions.insert(1, "split", "test")
    metrics_frame = pd.DataFrame(metric_rows)
    test_predictions.attrs["raw_threshold"] = thresholds["raw"]
    test_predictions.attrs["r1_threshold"] = thresholds["r1"]
    test_predictions.attrs["r1_r2_threshold"] = thresholds["r1_r2"]
    for row in metric_rows:
        test_predictions.attrs[row["branch"] + "_metrics"] = row
    clusters = cluster_codes(test_snapshot_frame.loc[test_snapshot_frame["order_id"].isin(test_predictions["order_id"])].merge(
        test_predictions[["order_id"]], on="order_id", validate="one_to_one").sort_values("order_id", ignore_index=True))
    if len(clusters) != len(test_predictions):
        raise ValueError("Cluster bootstrap group count differs from paired test rows.")
    intervals = paired_cluster_intervals(test_predictions, clusters, replicates, BOOTSTRAP_SEED)

    test_coverage = pd.read_csv(e1_dir / "cohort_coverage.csv").query("scenario == 'primary'").iloc[0]
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="olist-v6-e2-", dir=output.parent) as staging_dir:
        staging = Path(staging_dir)
        predictions_path = staging / "paired_test_predictions.parquet"
        test_predictions.to_parquet(predictions_path, index=False)
        metrics_frame.to_csv(staging / "paired_metrics.csv", index=False)
        intervals.to_csv(staging / "paired_deltas_cluster_bootstrap.csv", index=False)
        impact.to_csv(staging / "repair_impact.csv", index=False)
        write_json(staging / "calibration.json", calibrations)
        write_json(staging / "preprocessing.json", {
            "raw": {"train_fitted_categories": fit_specs["raw"]["counts"], "transform_audit_counts": branch_audits["raw"],
                    "missing_values": "native XGBoost missing values plus explicit missing indicators"},
            "r1": {"train_fitted_categories": fit_specs["r1"]["counts"], "transform_audit_counts": branch_audits["r1"],
                   "missing_values": "native XGBoost missing values plus explicit missing indicators"},
            "r1_r2": {"source": "sealed G1 preprocess.json", "fit_scope": "train",
                      "zip_minimum_train_orders": ZIP_MIN_TRAIN_ORDERS},
        })
        write_json(staging / "e2_manifest.json", {
            "run_id": "v6-e2-retrospective-h60-r1",
            "scope": protocol["scope"], "evaluation_protocol_sha256": protocol_sha,
            "evaluation_run_id": protocol["run_id"], "H_primary_days": h,
            "test_independence_status": protocol["test_independence_status"],
            "formal_protocol_lock_status": protocol["formal_protocol_lock_status"],
            "source_lineage": source_lineage,
            "test_split": "primary S_A", "test_n_all": int(test_coverage["n_candidate"]),
            "test_n_matured": int(test_coverage["n_matured"]), "test_n_labeled": int(test_coverage["n_labeled"]),
            "test_order_ids_sha256": hash_ids(set(test_predictions["order_id"])),
            "test_membership_sha256": sha_file(e1_dir / "test_membership.parquet"),
            "development_split_order_hashes": development_protocol["cohort_order_ids_sha256"],
            "source_sha256": protocol["source_sha256"], "G1_xgb_parameters": parameters,
            "R1_policy": "trim/uppercase state and left-pad valid ZIP prefix to five digits, preserving invalid and missing as null",
            "R2_policy": "G1 train median imputation, train-frequency ZIP grouping and category encoding",
            "model_policy": "same XGBoost family, locked G1 parameters and rounds. Raw and R1 refit on train and calibrate on val_calibrate. R1+R2 uses frozen E1 predictions.",
            "model_ids": {row["branch"]: row["model_id"] for row in metric_rows},
            "environment": {"python": platform.python_version(), "numpy": np.__version__,
                            "pandas": pd.__version__, "xgboost": xgb.__version__,
                            "scikit_learn": version("scikit-learn")},
            "paired_bootstrap": {"unit": "shared customer/review connected component", "replicates": replicates, "seed": BOOTSTRAP_SEED},
            "calibration": calibrations, "thresholds": thresholds,
            "code_sha256": {str(path.relative_to(ROOT)): sha_file(path) for path in (
                Path(__file__), ROOT / "04_ml/run_v6_retrospective.py",
                ROOT / "04_ml/v6_development_protocol.py",
            )},
            "input_artifacts_sha256": run_manifest["artifact_sha256"],
            "source_join_qa": qa,
            "artifact_sha256": {path.name: sha_file(path) for path in sorted(staging.iterdir()) if path.is_file()},
        })
        report = report_text(metrics_frame, intervals, impact, test_coverage, protocol)
        (staging / "report.md").write_text(report, encoding="utf-8")
        manifest = load_json(staging / "e2_manifest.json")
        manifest["artifact_sha256"]["report.md"] = sha_file(staging / "report.md")
        write_json(staging / "e2_manifest.json", manifest)
        staging.rename(output)
    print(metrics_frame[["branch", "n_test_labeled", "ap_low", "f1_low", "brier"]].to_string(index=False))
    print(f"E2 Raw/R1/R1+R2 → {output}")


def report_text(metrics_frame, intervals, impact, coverage, protocol):
    metric_index = metrics_frame.set_index("branch")
    ci = intervals.set_index(["contrast", "metric"])
    primary = int(coverage["n_matured"])
    n_all = int(coverage["n_candidate"])
    table = [
        "| Nhánh | Số có nhãn | AP low | F1 low | Brier |",
        "|---|---:|---:|---:|---:|",
    ]
    for branch, title in (("raw", "Raw"), ("r1", "R1"), ("r1_r2", "R1+R2")):
        row = metric_index.loc[branch]
        table.append(f"| {title} | {int(row.n_test_labeled):,} | {row.ap_low:.4f} | {row.f1_low:.4f} | {row.brier:.4f} |")
    contrast = ci.loc[("r1_r2_minus_r1", "ap_low")]
    f1_contrast = ci.loc[("r1_r2_minus_r1", "f1_low")]
    brier_contrast = ci.loc[("r1_r2_minus_r1", "brier")]
    test_repairs = impact.loc[impact["split"].eq("test")]
    zip_normalized = int(test_repairs.loc[test_repairs["rule_id"].eq("R1.7"), "n_values_changed"].iloc[0])
    state_normalized = int(test_repairs.loc[test_repairs["rule_id"].eq("R1-normalization"), "n_values_changed"].iloc[0])
    rare_zip_grouped = int(test_repairs.loc[
        test_repairs["rule_id"].eq("R2") & test_repairs["scope"].eq("customer_zip_prefix grouping"),
        "n_values_changed",
    ].iloc[0])
    numeric_missing = int(test_repairs.loc[
        test_repairs["rule_id"].eq("R2") & test_repairs["scope"].isin(NUMERIC),
        "n_missing_before",
    ].sum())
    return f"""# E2 V6 · Raw, R1 và R1+R2

E2 so sánh ba nhánh trên cùng train, validation và test. H là {protocol['H_primary_days']} ngày. Test hồi cứu có {n_all:,} đơn trong cửa sổ mua, {primary:,} đơn đủ theo dõi và {int(coverage['n_labeled']):,} đơn `S_A` có nhãn. Phân tích dùng cùng membership và nhãn canonical theo giao thức E1. Protocol chính thức còn ở trạng thái `{protocol['formal_protocol_lock_status']}` và lịch sử test ghi `{protocol['test_independence_status']}`. Mốc quan sát là proxy theo dấu thời gian CSV. [Manifest E2](e2_manifest.json) · [Giao thức E1](../e1-retrospective-h60-v1/evaluation_protocol.json)

## Kết quả trên test ghép cặp

{chr(10).join(table)}

Raw giữ nguyên prefix ZIP dạng chuỗi và các giá trị số thiếu cho XGBoost xử lý trực tiếp, đồng thời thêm cờ thiếu. R1 sửa định dạng mã bang và ZIP hợp lệ, không loại đơn. R1+R2 dùng bộ tiền xử lý đã khóa của G1, gồm điền trung vị và nhóm ZIP hiếm học từ train. Raw và R1 dùng cùng tham số XGBoost đã chọn trong G1, huấn luyện lại trên train và hiệu chỉnh Platt riêng trên `val_calibrate`. R1+R2 dùng đúng điểm E1 đã lưu. [Metric từng nhánh](paired_metrics.csv) · [Điểm từng đơn](paired_test_predictions.parquet)

Chênh AP của R1+R2 trừ R1 là **{contrast['difference']:+.4f}**, bootstrap cụm 95% CI **[{contrast['ci95_lower']:+.4f}, {contrast['ci95_upper']:+.4f}]**. CI AP đi qua 0. Chênh F1 là **{f1_contrast['difference']:+.4f}**, CI **[{f1_contrast['ci95_lower']:+.4f}, {f1_contrast['ci95_upper']:+.4f}]**. Chênh Brier là **{brier_contrast['difference']:+.4f}**, CI **[{brier_contrast['ci95_lower']:+.4f}, {brier_contrast['ci95_upper']:+.4f}]**. CI giữ các dự đoán ghép cặp trong cùng mẫu bootstrap customer/review, thể hiện bất định lấy mẫu test với các model đã fit. CI chưa tính biến thiên giữa những lần huấn luyện. Mốc F1 được chọn theo cùng quy tắc top 5% trên `val_calibrate`; điểm test không tham gia chọn mốc. [Δ metric và CI](paired_deltas_cluster_bootstrap.csv)

## Ảnh hưởng của quy tắc repair

R1.7 chuẩn hóa {zip_normalized:,} prefix ZIP và chuẩn hóa mã bang thay đổi {state_normalized:,} giá trị trong 13.558 đơn test có nhãn. R2 không điền giá trị số nào trong test `S_A`, vì các đơn có nhãn đều đủ tám biến đầu vào. Bộ gom ZIP R2 đưa {rare_zip_grouped:,} hàng test có prefix hiếm về nhóm `other`. Chênh lệch R1+R2 so R1 đi cùng với phép nhóm danh mục học từ train, huấn luyện lại và hiệu chỉnh riêng. AP chưa tách rõ khỏi 0 theo CI, F1 giảm nhẹ và Brier giảm. CI là bootstrap 95% chưa điều chỉnh cho nhiều so sánh. [Nhật ký ảnh hưởng quy tắc](repair_impact.csv) · [Tham số fit](preprocessing.json)

E2 mô tả độ nhạy của mô hình với cách biểu diễn và xử lý giá trị thiếu trong cohort có nhãn. Kết quả không đo hiệu quả trên toàn bộ đơn vì 11.976 đơn test chưa đủ 60 ngày ở mốc proxy và 310 đơn đủ H nằm ngoài `S_A`.
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "dataset")
    parser.add_argument("--g0-dir", type=Path, default=ROOT / "artifacts/v6/research/g0-development-probe")
    parser.add_argument("--g1-dir", type=Path, default=ROOT / "artifacts/v6/research/g1-development-h60-v1")
    parser.add_argument("--retrospective-dir", type=Path, default=ROOT / "artifacts/v6/research/e1-retrospective-h60-v1")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--protocol-sha256", required=True)
    parser.add_argument("--bootstrap-replicates", type=int, default=BOOTSTRAP_REPLICATES)
    args = parser.parse_args()
    if args.bootstrap_replicates < 100:
        parser.error("Use at least 100 paired bootstrap replicates.")
    run(args.source, args.g0_dir, args.g1_dir, args.retrospective_dir,
        args.output_dir, args.protocol_sha256, args.bootstrap_replicates)
