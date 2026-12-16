"""Select and record a development protocol without exposing candidate test labels."""

import json
from pathlib import Path
from typing import Any

import pandas as pd

from audit_v6 import ANSWER, DELIVERY, ORDERS, PURCHASE, REVIEWS, parse_columns
from preflight_v6 import DEVELOPMENT_SPLITS
from v6_exposure import hash_ids, sha_file

MIN_POSITIVE = 500
MIN_LABELED_SHARE = 0.90
SOURCE_REFERENCES = {
    "publisher_dataset": "https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce",
    "field_dictionary": "https://github.com/aduverger/olist/blob/master/data/README.md#olist_orders_dataset",
}
LOCK_REQUIRED_FIELDS = (
    "H_primary_days", "timezone_policy", "boundaries_b0_to_b4", "t_observation_end",
    "feature_contract_hash", "split_manifest_hash", "label_policy_version",
    "selection_metric", "topK_primary", "calibration_policy", "decision_threshold_rule",
    "hyperparameter_budget", "seed", "approved_at", "approved_by",
)
SOURCE_LINEAGE_FIELDS = (
    "source_run_id", "source_data_version", "source_manifest_sha256",
    "source_scope", "source_stage_status", "source_approval_status",
)


def validate_source_lineage(value: Any, role: str = "Source") -> dict[str, str]:
    """Validate the nested approved-source identity carried across research artifacts."""
    if not isinstance(value, dict) or not set(SOURCE_LINEAGE_FIELDS).issubset(value):
        raise ValueError(f"{role} source lineage is missing required fields.")
    lineage = {field: value[field] for field in SOURCE_LINEAGE_FIELDS}
    if any(not isinstance(item, str) or not item for item in lineage.values()):
        raise ValueError(f"{role} source lineage contains an empty or non-string field.")
    if lineage["source_scope"] != "RAW_DATASET" or lineage["source_approval_status"] != "APPROVED":
        raise ValueError(f"{role} source lineage is not an approved raw Olist source.")
    if lineage["source_stage_status"] not in {"RAW_READY", "REPAIRED"}:
        raise ValueError(f"{role} source lineage has an invalid source stage.")
    digest = lineage["source_manifest_sha256"]
    if len(digest) != 64:
        raise ValueError(f"{role} source manifest hash has an invalid length.")
    try:
        int(digest, 16)
    except ValueError as exc:
        raise ValueError(f"{role} source manifest hash is not hexadecimal.") from exc
    return lineage


def verified_artifact(directory: Path, manifest: dict, name: str) -> Path:
    path = directory / name
    if manifest["artifacts_sha256"][name] != sha_file(path):
        raise ValueError(f"G0 artifact hash mismatch: {name}.")
    return path


def choose_horizon(feasibility: pd.DataFrame) -> tuple[int, list[dict]]:
    development = feasibility.loc[feasibility["split"].isin(DEVELOPMENT_SPLITS)]
    evidence = []
    for horizon, group in development.groupby("horizon_days", sort=True):
        if group["split"].duplicated().any() or set(group["split"]) != set(DEVELOPMENT_SPLITS):
            raise ValueError(f"Missing or duplicate development splits for H={horizon}.")
        rates = group["n_labeled"] / group["n_matured"].where(group["n_matured"].gt(0))
        feasible = bool(rates.ge(MIN_LABELED_SHARE).all() and group["n_positive"].ge(MIN_POSITIVE).all()
                        and group["n_negative"].gt(0).all())
        evidence.append({
            "horizon_days": int(horizon), "eligible": feasible,
            "min_n_positive_on_development": int(group["n_positive"].min()),
            "min_labeled_share_of_matured": float(rates.min()) if rates.notna().all() else None,
        })
    viable = [row["horizon_days"] for row in evidence if row["eligible"]]
    if not viable:
        raise ValueError("No development horizon satisfies the cohort rule.")
    return viable[0], evidence


def lock_readiness_issues(protocol: dict, feasibility: pd.DataFrame) -> list[str]:
    """Return fail-closed blockers before a development-selected protocol can be frozen."""
    issues = []
    unresolved_tokens = {"", "tbd", "null", "pending"}

    def unresolved(value) -> bool:
        if value is None:
            return True
        if isinstance(value, str):
            return value.strip().lower() in unresolved_tokens
        if isinstance(value, dict):
            return not value or any(unresolved(item) for item in value.values())
        if isinstance(value, (list, tuple)):
            return not value or any(unresolved(item) for item in value)
        return bool(pd.isna(value))

    for field in LOCK_REQUIRED_FIELDS:
        value = protocol.get(field)
        if field not in protocol or unresolved(value):
            issues.append(f"unresolved:{field}")
    if protocol.get("test_metrics_computed") is not False:
        issues.append("test_metrics_must_remain_uncomputed")

    horizon = protocol.get("H_primary_days")
    if unresolved(horizon):
        return sorted(set(issues))
    required = {"horizon_days", "split", "n_orders", "n_matured", "n_labeled", "n_positive", "n_negative"}
    if not required.issubset(feasibility.columns):
        issues.append("missing_feasibility_columns")
        return sorted(set(issues))
    rows = feasibility.loc[
        feasibility["horizon_days"].eq(int(horizon)) & feasibility["split"].isin(DEVELOPMENT_SPLITS)
    ].copy()
    if rows["split"].duplicated().any() or set(rows["split"]) != set(DEVELOPMENT_SPLITS):
        issues.append("development_split_counts_missing_or_duplicated")
    for row in rows.itertuples(index=False):
        counts = (row.n_orders, row.n_matured, row.n_labeled, row.n_positive, row.n_negative)
        if any(pd.isna(value) for value in counts):
            issues.append(f"missing_class_counts:{row.split}")
            continue
        if not (0 <= row.n_labeled <= row.n_matured <= row.n_orders):
            issues.append(f"invalid_cohort_counts:{row.split}")
        if row.n_positive + row.n_negative != row.n_labeled:
            issues.append(f"label_counts_do_not_reconcile:{row.split}")
        if row.n_positive < MIN_POSITIVE or row.n_negative <= 0:
            issues.append(f"validation_or_development_class_gate_failed:{row.split}")
        if row.n_matured <= 0 or row.n_labeled / row.n_matured < MIN_LABELED_SHARE:
            issues.append(f"label_coverage_gate_failed:{row.split}")
    return sorted(set(issues))


def timestamp_preflight(source: Path, boundaries, horizon: int) -> tuple[pd.DataFrame, dict]:
    orders = pd.read_csv(source / ORDERS, usecols=["order_id", PURCHASE, DELIVERY])
    answers = pd.read_csv(source / REVIEWS, usecols=[ANSWER])
    parse_columns(orders, [PURCHASE, DELIVERY])
    parse_columns(answers, [ANSWER])
    series = {"purchases": orders[PURCHASE], "deliveries": orders[DELIVERY], "review_answers": answers[ANSWER]}
    counts = pd.DataFrame({key: values.dt.to_period("W-SUN").value_counts() for key, values in series.items()})
    reference_start = pd.Period("2018-07-30", freq="W-SUN")
    weeks = pd.period_range(reference_start, counts.index.max(), freq="W-SUN")
    counts = counts.reindex(weeks).fillna(0).astype(int)
    event_columns = ["deliveries", "review_answers"]
    reference = counts.iloc[:4][event_columns].median()
    decline = counts.iloc[4:][event_columns].lt(reference / 2, axis="columns").any(axis=1)
    if (reference <= 0).any() or not decline.any():
        raise ValueError("The timestamp tail does not support the proposed coverage rule.")
    first_sparse = decline[decline].index[0]
    observation_proposal = first_sparse.start_time - pd.Timedelta(seconds=1)
    start, end = map(pd.Timestamp, boundaries[-2:])
    candidate = orders.loc[orders[PURCHASE].ge(start) & orders[PURCHASE].lt(end)]
    observed = candidate[PURCHASE].add(pd.Timedelta(days=horizon)).le(observation_proposal)
    evidence = {
        "timestamp_policy": "preserve_source_calendar_naive",
        "assumption": "Elapsed time and weekday/month use the CSV clock; assume a shared clock across tables.",
        "source_timezone_verified": False, "source_snapshot_completion_verified": False,
        "references": SOURCE_REFERENCES,
        "coverage_proxy_rule": "End of the week before either delivery or review-answer counts first fall below half of their median in the four full weeks starting 2018-07-30.",
        "proposed_observation_end": observation_proposal.isoformat(),
        "first_sparse_week_start": first_sparse.start_time.date().isoformat(),
        "reference_median_counts": reference.to_dict(),
        "max_source_timestamps": {key: values.max().isoformat() for key, values in series.items()},
        "candidate_test_order_hash": hash_ids(set(candidate["order_id"])),
        "n_candidate_test_orders": len(candidate), "n_time_eligible_at_proposed_end": int(observed.sum()),
        "test_label_columns_read": False,
    }
    counts.index = counts.index.start_time
    return counts.rename_axis("week_start").reset_index(), evidence


def prepare_development(g0: Path, source: Path):
    draft = json.loads((g0 / "protocol_manifest.json").read_text(encoding="utf-8"))
    if draft["protocol_lock_status"] != "draft" or draft["test_metrics_computed"]:
        raise ValueError("Expected an unscored V6 G0 preflight.")
    for file, recorded_hash in draft["data_sha256"].items():
        if sha_file(source / file) != recorded_hash:
            raise ValueError(f"Source hash mismatch: {file}.")
    feasibility = pd.read_csv(verified_artifact(g0, draft, "temporal_feasibility.csv"))
    study = json.loads(verified_artifact(g0, draft, "split_manifest.json").read_text(encoding="utf-8"))
    if draft.get("source_lineage") is not None and validate_source_lineage(
        study.get("source_lineage"), "G0 split manifest",
    ) != validate_source_lineage(draft.get("source_lineage"), "G0 protocol"):
        raise ValueError("G0 split manifest source lineage differs from its protocol.")
    feature_contract = json.loads(verified_artifact(g0, draft, "feature_contract.json").read_text(encoding="utf-8"))
    horizon, evidence = choose_horizon(feasibility)
    boundaries = study["boundaries_b0_to_b4_for_probe"]
    weekly, coverage = timestamp_preflight(source, boundaries, horizon)
    if coverage["candidate_test_order_hash"] != study["order_ids_sha256_by_split_before_H"]["test_candidate"]:
        raise ValueError("Changed candidate test membership.")

    membership = pd.read_parquet(verified_artifact(g0, draft, "development_membership.parquet"),
                                 filters=[("horizon_days", "=", horizon)])
    if (not membership["split"].isin(DEVELOPMENT_SPLITS).all() or membership["order_id"].duplicated().any()
            or not membership["label_main"].notna().eq(membership["disposition"].eq("S_A")).all()):
        raise ValueError("G0 contains invalid development membership.")
    labels = pd.read_parquet(verified_artifact(g0, draft, "development_labels.parquet"), columns=["order_id", PURCHASE])
    checks = membership.merge(labels, on="order_id", validate="one_to_one")
    if len(checks) != len(membership):
        raise ValueError("Development orders are missing their purchase timestamps.")
    for split, begin, cutoff in zip(DEVELOPMENT_SPLITS, boundaries[:3], boundaries[1:4]):
        cohort = checks.loc[checks["split"].eq(split)]
        end = pd.Timestamp(cutoff)
        counts = feasibility.loc[feasibility["horizon_days"].eq(horizon) & feasibility["split"].eq(split)].iloc[0]
        if (not cohort[PURCHASE].ge(pd.Timestamp(begin)).all() or not cohort[PURCHASE].lt(end).all()
                or not cohort["t_eval"].eq(end).all()
                or not (cohort[PURCHASE] + pd.Timedelta(days=horizon)).eq(cohort["followup_end"]).all()
                or not cohort["matured"].eq(cohort["followup_end"].le(end)).all()
                or not cohort.loc[cohort["label_main"].notna(), "matured"].all()
                or int(cohort["label_main"].eq(1).sum()) != counts.n_positive
                or int(cohort["label_main"].eq(0).sum()) != counts.n_negative):
            raise ValueError(f"Development dates or class counts disagree for {split}.")
    features = pd.read_parquet(verified_artifact(g0, draft, "development_a_core.parquet"),
                               columns=["order_id", *feature_contract["predictors"]])
    eligible = membership.loc[membership["disposition"].eq("S_A"), ["order_id", "split", "label_main"]]
    frame = eligible.merge(features, on="order_id", validate="one_to_one").sort_values("order_id", ignore_index=True)
    if len(frame) != len(eligible) or not frame["label_main"].isin([0, 1]).all():
        raise ValueError("Development predictor join changed the labeled cohort.")

    protocol = {
        "protocol_version": "V6.0", "scope": "DEVELOPMENT_ONLY", "protocol_lock_status": "draft",
        "H_primary_days": horizon, "horizon_selection_rule": {
            "choose": "shortest passing candidate", "min_labeled_share_of_matured": MIN_LABELED_SHARE,
            "min_positive_per_development_split": MIN_POSITIVE, "requires_both_classes": True,
        },
        "horizon_evidence": evidence, "boundaries_b0_to_b4": boundaries,
        "t_observation_end": None, "timestamp_coverage": coverage,
        "test_independence_status": draft["test_independence_status"], "test_metrics_computed": False,
        "ref_g0_protocol_sha256": sha_file(g0 / "protocol_manifest.json"),
        "source_sha256": draft["data_sha256"], "g0_feature_contract_sha256": draft["feature_contract_hash"],
        "g0_split_manifest_sha256": draft["split_manifest_hash"], "g0_test_exposure_sha256": draft["test_exposure_audit_hash"],
        "predictors": feature_contract["predictors"], "label_policy_version": draft["label_policy_version"],
        "cohort_order_ids_sha256": {split: hash_ids(set(group["order_id"])) for split, group in frame.groupby("split")},
    }
    source_lineage = draft.get("source_lineage")
    if source_lineage is not None:
        protocol["source_lineage"] = validate_source_lineage(source_lineage, "G0")
    return frame, weekly, protocol
