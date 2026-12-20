#!/usr/bin/env python3
"""Publish immutable V6 canonical labels, split membership, and QC manifest."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from time import monotonic

import pandas as pd
from pymongo import MongoClient
from pymongo.errors import PyMongoError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_ml"))
sys.path.insert(0, str(ROOT / "api"))

from audit_v6 import DELIVERY, ORDERS, PURCHASE, parse_columns  # noqa: E402
from run_v6_e9 import canonical_review_audit  # noqa: E402
from app.source_manifest_contract import validate_source_manifest_pair  # noqa: E402

DATABASE = "olist"
LABELS = "v6_labels"
SPLITS = "v6_split_membership"
QUALITY = "v6_quality_reports"
EXPECTED_PUBLISHER_USER = "v6_snapshot_publisher_service"
PROTOCOL_SHA = "08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821"
G0_DIR = ROOT / "artifacts/v6/research/g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v3"
G1_DIR = ROOT / "artifacts/v6/research/g1-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v4"
E1_DIR = ROOT / "artifacts/v6/research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v5"
E2_DIR = ROOT / "artifacts/v6/research/e2-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2"
E8_DIR = ROOT / "artifacts/v6/research/e8-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v6"
E9_DIR = ROOT / "artifacts/v6/research/e9-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2"
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-v6-label-split-mongo-publish-20261218-v1"


def read_env(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    if not path.exists():
        return result
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        result[key.removeprefix("export ").strip()] = value.strip().strip("\"'")
    return result


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def count_csv_records(path: Path) -> int:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return sum(1 for _ in csv.DictReader(stream))


def safe_error(exc: BaseException) -> str:
    message = str(exc)
    message = re.sub(r"mongodb(?:\+srv)?://[^\s@]+@", "mongodb://[redacted]@", message)
    message = re.sub(r"(?i)(password|passwd|pwd)=([^&\s]+)", r"\1=[redacted]", message)
    return message[:1000]


def verify_hash_map(directory: Path, hashes: dict, artifact_group: str) -> None:
    if not isinstance(hashes, dict) or not hashes:
        raise ValueError(f"{artifact_group} has no artifact hash map.")
    for name, expected in hashes.items():
        path = directory / name
        if not path.is_file() or not isinstance(expected, str) or sha_file(path) != expected:
            raise ValueError(f"{artifact_group} artifact hash mismatch or missing file: {name}")


def verify_source(reader_uri: str) -> tuple[dict, dict]:
    with MongoClient(reader_uri, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000) as client:
        client.admin.command("ping")
        database = client[DATABASE]
        pointer = database["source_manifest_registry"].find_one({"_id": "olist"})
        if not isinstance(pointer, dict):
            raise ValueError("Approved Olist registry pointer is missing.")
        if (
            pointer.get("status") != "READY"
            or pointer.get("scope") != "RAW_DATASET"
            or pointer.get("stage_status") != "REPAIRED"
            or pointer.get("approval_status") != "APPROVED"
            or pointer.get("writer_lock_owner")
        ):
            raise ValueError("V6 labels/splits require an unlocked READY/APPROVED/REPAIRED source.")
        run_id = pointer.get("run_id")
        manifest = database["source_manifests"].find_one({"_id": run_id})
        error = validate_source_manifest_pair(pointer, manifest, pointer.get("source_manifest_sha256"))
        if error:
            raise ValueError(f"Approved Olist source manifest is invalid: {error}")
        if manifest.get("approval_status") != "APPROVED":
            raise ValueError("Source manifest is not approved.")
        lineage = {
            "source_run_id": run_id,
            "source_data_version": pointer["data_version"],
            "source_manifest_sha256": pointer["source_manifest_sha256"],
            "source_scope": pointer["scope"],
            "source_stage_status": pointer["stage_status"],
            "source_approval_status": pointer["approval_status"],
            # The research artifact lineage schema predates repair_run_id.
            # Keep the repair id as top-level metadata on the new documents.
            "repair_run_id": pointer.get("repair_run_id"),
        }
        return lineage, manifest


def verify_source_files(source_dir: Path, source_manifest: dict, e9: dict) -> None:
    """Bind local CSV inputs to both the approved Mongo manifest and E9 audit."""
    manifest_files = source_manifest.get("source_files", {})
    e9_hashes = e9.get("source_sha256", {})
    required = {
        "olist_orders_dataset.csv",
        "olist_order_reviews_dataset.csv",
        "olist_order_items_dataset.csv",
        "olist_order_payments_dataset.csv",
        "olist_customers_dataset.csv",
        "olist_products_dataset.csv",
        "olist_sellers_dataset.csv",
        "olist_geolocation_dataset.csv",
        "product_category_name_translation.csv",
    }
    if not required.issubset(manifest_files) or not required.issubset(e9_hashes):
        raise ValueError("Approved source manifest or E9 is missing one or more required CSV hashes.")
    for name in sorted(required):
        path = source_dir / name
        if not path.is_file():
            raise ValueError(f"Required approved source file is missing: {name}")
        actual = sha_file(path)
        if actual != manifest_files[name].get("sha256") or actual != e9_hashes[name]:
            raise ValueError(f"Local source CSV differs from the approved lineage or E9: {name}")
        if count_csv_records(path) != manifest_files[name].get("records"):
            raise ValueError(f"Local source CSV row count differs from the approved manifest: {name}")


def verify_artifact_lineage(lineage: dict) -> dict:
    protocol_path = E1_DIR / "evaluation_protocol.json"
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    if sha_file(protocol_path) != PROTOCOL_SHA:
        raise ValueError("E1 protocol SHA does not match the selected frozen V6 protocol.")
    e9 = json.loads((E9_DIR / "e9_manifest.json").read_text(encoding="utf-8"))
    g0 = json.loads((G0_DIR / "protocol_manifest.json").read_text(encoding="utf-8"))
    g1 = json.loads((G1_DIR / "development_run.json").read_text(encoding="utf-8"))
    e1 = json.loads((E1_DIR / "results" / "retrospective_run.json").read_text(encoding="utf-8"))
    e2 = json.loads((E2_DIR / "e2_manifest.json").read_text(encoding="utf-8"))
    e8 = json.loads((E8_DIR / "e8_manifest.json").read_text(encoding="utf-8"))
    verify_hash_map(G0_DIR, g0.get("artifacts_sha256"), "G0")
    verify_hash_map(G1_DIR, g1.get("artifact_sha256"), "G1")
    verify_hash_map(E1_DIR / "results", e1.get("artifact_sha256"), "E1")
    verify_hash_map(E2_DIR, e2.get("artifact_sha256"), "E2")
    verify_hash_map(E8_DIR, e8.get("artifact_sha256"), "E8")
    verify_hash_map(E9_DIR, e9.get("artifact_sha256"), "E9")
    lineage_fields = (
        "source_run_id", "source_data_version", "source_manifest_sha256",
        "source_scope", "source_stage_status", "source_approval_status",
    )
    expected_artifact_lineage = {field: lineage[field] for field in lineage_fields}
    for name, manifest in (("G0", g0), ("G1", g1), ("E1", e1), ("E2", e2), ("E8", e8), ("E9", e9)):
        artifact_lineage = manifest.get("source_lineage")
        if not isinstance(artifact_lineage, dict) or artifact_lineage != expected_artifact_lineage:
            raise ValueError(f"{name} source lineage differs from the approved Olist source.")
    if any(manifest.get("evaluation_protocol_sha256") != PROTOCOL_SHA for manifest in (e1, e2, e8, e9)):
        raise ValueError("E1/E2/E8/E9 do not share the requested protocol SHA.")
    for name, manifest in (("E2", e2), ("E8", e8)):
        recorded_inputs = manifest.get("input_artifacts_sha256", {})
        e1_artifacts = e1.get("artifact_sha256", {})
        for artifact_name, expected_hash in recorded_inputs.items():
            if e1_artifacts.get(artifact_name) != expected_hash:
                raise ValueError(f"{name} input does not bind the selected E1 artifact: {artifact_name}")
    expected_e1 = e9.get("input_artifacts_sha256", {}).get("e1", {})
    if not expected_e1:
        raise ValueError("E9 does not bind any E1 result artifacts.")
    for artifact_name, expected_hash in expected_e1.items():
        path = E1_DIR / "results" / artifact_name
        if not path.is_file() or sha_file(path) != expected_hash:
            raise ValueError(f"E9 input E1 artifact changed or is absent: {path}")
    e2_sha = sha_file(E2_DIR / "e2_manifest.json")
    e8_sha = sha_file(E8_DIR / "e8_manifest.json")
    recorded = e9.get("input_artifacts_sha256", {})
    if recorded.get("e2_manifest_sha256") != e2_sha or recorded.get("e8_manifest_sha256") != e8_sha:
        raise ValueError("E9 manifest does not bind the selected E2/E8 manifests.")
    if e9.get("scope") != "RETROSPECTIVE_OBSERVATION_PROXY":
        raise ValueError("E9 scope is not the expected retrospective audit scope.")
    return protocol


def py_value(value):
    if value is None or value is pd.NA:
        return None
    if isinstance(value, pd.Timestamp):
        return None if pd.isna(value) else value.to_pydatetime()
    if hasattr(value, "item"):
        value = value.item()
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def source_records(source_dir: Path, protocol: dict, source_lineage: dict) -> tuple[list[dict], list[dict], dict]:
    orders = pd.read_csv(source_dir / ORDERS, dtype={"order_id": "string"})
    parse_columns(orders, [PURCHASE, DELIVERY])
    order_ids = orders["order_id"].dropna()
    _, canonical, review_stats = canonical_review_audit(
        source_dir, set(order_ids.astype(str)), orders, pd.Timestamp(protocol["scenarios"]["primary"]),
    )
    labels = orders[["order_id"]].merge(canonical, on="order_id", how="left", validate="one_to_one")
    # Olist's review_creation_date is the survey/invite timestamp; the score
    # becomes observable at review_answer_timestamp.
    labels["review_answer_timestamp"] = labels["label_available_at"]
    labels["label_sens"] = labels["label_main"].mask(labels["review_score"].eq(3))
    labels["label_status"] = labels["review_id_selected"].notna().map({True: "VALID", False: "NO_VALID_REVIEW"})

    g0 = pd.read_parquet(G0_DIR / "development_membership.parquet")
    development = g0.loc[g0["horizon_days"].eq(protocol["H_primary_days"])].copy()
    if development["order_id"].duplicated().any():
        raise ValueError("H-primary development membership contains duplicate order IDs.")
    development["scenario"] = "primary"

    test_all = pd.read_parquet(E1_DIR / "results" / "test_membership.parquet")
    test = test_all.loc[test_all["horizon_days"].eq(protocol["H_primary_days"])].copy()
    if test.duplicated(["scenario", "order_id"]).any():
        raise ValueError("Test membership contains duplicate (scenario, order_id) keys.")
    if set(test["scenario"].dropna().astype(str)) != set(protocol["scenarios"]):
        raise ValueError("Test membership scenarios differ from the protocol.")

    assigned = set(development["order_id"].astype(str)) | set(test.loc[test["scenario"].eq("primary"), "order_id"].astype(str))
    all_ids = set(order_ids.astype(str))
    excluded = sorted(all_ids - assigned)
    if len(all_ids) != len(orders) or len(assigned) + len(excluded) != len(all_ids):
        raise ValueError("Raw order IDs do not partition into development, test, and exclusions.")
    invalid_purchase = set(orders.loc[orders[PURCHASE].isna(), "order_id"].astype(str))
    primary_eval = pd.Timestamp(protocol["scenarios"]["primary"])
    after_observation = set(
        orders.loc[orders[PURCHASE].gt(primary_eval), "order_id"].astype(str)
    )
    expected_exclusions = invalid_purchase | after_observation
    if set(excluded) != expected_exclusions:
        raise ValueError(
            "Unassigned source orders are not exactly invalid-purchase or post-observation orders."
        )

    if order_ids.isna().any() or order_ids.duplicated().any():
        raise ValueError("Source order_id must be unique and non-null before publication.")
    membership = pd.concat([development, test], ignore_index=True)
    membership = membership.merge(
        labels[["order_id", "review_id_selected", "review_score", "label_available_at", "label_main", "label_sens"]],
        on="order_id", how="left", suffixes=("_membership", "_canonical"), validate="many_to_one",
    )
    for suffix in ("membership", "canonical"):
        field = f"label_main_{suffix}"
        if field not in membership:
            continue
        expected = membership["label_main_canonical"].where(membership["disposition"].eq("S_A"))
        if not expected.astype("Int8").equals(membership["label_main_membership"].astype("Int8")):
            raise ValueError("Membership label differs from canonical first-valid review or eligibility gate.")
        break
    membership["label_main"] = membership["label_main_canonical"].where(membership["disposition"].eq("S_A")).astype("Int8")
    membership["label_sens"] = membership["label_sens_canonical"].where(
        membership["disposition"].eq("S_A") & membership["review_score"].ne(3)
    ).astype("Int8")
    membership = membership.rename(columns={"label_main_canonical": "canonical_label_main"})
    membership = membership.drop(columns=["label_main_membership", "label_sens_membership", "label_sens_canonical"])

    if excluded:
        excluded_rows = pd.DataFrame({
            "order_id": excluded,
            "split": "excluded",
            "horizon_days": protocol["H_primary_days"],
            "t_eval": pd.Timestamp(protocol["scenarios"]["primary"]),
            "followup_end": pd.NaT,
            "disposition": [
                "EXCLUDED_BAD_PURCHASE" if order_id in invalid_purchase
                else "EXCLUDED_AFTER_OBSERVATION_END"
                for order_id in excluded
            ],
            "matured": False,
            "late_review_observed": False,
            "eligible_b": False,
            "label_main": pd.NA,
            "label_sens": pd.NA,
            "scenario": "source_partition",
        })
        excluded_rows = excluded_rows.merge(
            labels[["order_id", "review_id_selected", "review_score", "label_available_at", "label_main", "label_sens"]],
            on="order_id", how="left", suffixes=("_membership", "_canonical"), validate="one_to_one",
        )
        excluded_rows["canonical_label_main"] = excluded_rows["label_main_canonical"]
        excluded_rows["label_main"] = pd.NA
        excluded_rows["label_sens"] = pd.NA
        excluded_rows = excluded_rows.drop(columns=["label_main_membership", "label_sens_membership", "label_main_canonical", "label_sens_canonical"])
        membership = pd.concat([membership, excluded_rows], ignore_index=True)

    snapshot_id = ":".join((
        source_lineage["source_run_id"],
        source_lineage["source_data_version"],
        source_lineage.get("repair_run_id") or "no-repair",
        PROTOCOL_SHA[:12],
    ))
    timestamp_policy = {
        "cohort_timezone": "America/Sao_Paulo",
        "raw_timestamp_timezone_attestation": "BLOCKED_REFERENCE",
        "timestamp_storage_policy": "Source CSV timestamps remain naive; no UTC reinterpretation is performed.",
    }
    common = {
        "snapshot_id": snapshot_id,
        "source_lineage": source_lineage,
        **source_lineage,
        "run_id": protocol["run_id"],
        "protocol_id": protocol["run_id"],
        "protocol_version": protocol["protocol_version"],
        "protocol_sha256": PROTOCOL_SHA,
        "evaluation_run_id": protocol["run_id"],
        "H_primary_days": int(protocol["H_primary_days"]),
        "horizon_days": int(protocol["H_primary_days"]),
        "t_eval": protocol["scenarios"]["primary"],
        "label_policy_version": protocol["label_policy"],
        "label_version": f"{protocol['run_id']}:{protocol['label_policy']}",
        "split_version": f"{protocol['run_id']}:H{protocol['H_primary_days']}",
        "timestamp_policy": timestamp_policy,
        "published_at": datetime.now(timezone.utc),
    }

    label_docs = []
    for record in labels.to_dict(orient="records"):
        order_id = str(record["order_id"])
        doc = {
            "_id": f"{snapshot_id}:label:{order_id}",
            **common,
            "order_id": order_id,
            "review_id_selected": py_value(record.get("review_id_selected")),
            "source_row": py_value(record.get("source_row")),
            "review_score": py_value(record.get("review_score")),
            "review_creation_date": py_value(record.get("review_creation_date")),
            "review_answer_timestamp": py_value(record.get("review_answer_timestamp")),
            "label_available_at": py_value(record.get("label_available_at")),
            "label_main": py_value(record.get("label_main")),
            "label_sens": py_value(record.get("label_sens")),
            "label_status": "VALID" if pd.notna(record.get("label_available_at")) else "NO_VALID_REVIEW",
            "record_type": "CANONICAL_FIRST_VALID_REVIEW",
        }
        label_docs.append(doc)

    split_docs = []
    for record in membership.to_dict(orient="records"):
        order_id = str(record["order_id"])
        split = str(record["split"])
        scenario = str(record["scenario"])
        doc = {
            "_id": f"{snapshot_id}:split:{scenario}:{split}:{order_id}",
            **common,
            "order_id": order_id,
            "split": split,
            "scenario": scenario,
            "t_eval": py_value(record.get("t_eval")),
            "followup_end": py_value(record.get("followup_end")),
            "disposition": py_value(record.get("disposition")),
            "matured": bool(record.get("matured", False)),
            "late_review_observed": bool(record.get("late_review_observed", False)),
            "eligible_b": bool(record.get("eligible_b", False)),
            "review_id_selected": py_value(record.get("review_id_selected")),
            "review_score": py_value(record.get("review_score")),
            "label_available_at": py_value(record.get("label_available_at")),
            "canonical_label_main": py_value(record.get("canonical_label_main")),
            "label_main": py_value(record.get("label_main")),
            "label_sens": py_value(record.get("label_sens")),
        }
        split_docs.append(doc)

    quality = json.loads((E9_DIR / "data_quality_report.json").read_text(encoding="utf-8"))
    primary_test = test.loc[test["scenario"].eq("primary")].copy()
    primary_membership = pd.concat(
        [
            development,
            primary_test,
            membership.loc[membership["scenario"].eq("source_partition")],
        ],
        ignore_index=True,
    )
    disposition_counts = {
        str(key): int(value)
        for key, value in primary_membership["disposition"].value_counts(dropna=False).items()
    }
    labels_by_split: dict[str, dict[str, int]] = {}
    for split_name in ("train", "val_tune", "val_calibrate", "test"):
        split_rows = primary_membership.loc[primary_membership["split"].eq(split_name)]
        split_labels = split_rows["label_main"].dropna()
        labels_by_split[split_name] = {
            "positive": int(split_labels.eq(1).sum()),
            "negative": int(split_labels.eq(0).sum()),
            "unlabeled": int(split_rows["label_main"].isna().sum()),
            "total": int(len(split_rows)),
        }
    test_labels = primary_test["label_main"].dropna()
    payment_audit = quality.get("payment_audit", {})
    geography = quality.get("geography", {})
    review_audit = quality.get("review_audit", {})
    products = pd.read_csv(source_dir / "olist_products_dataset.csv", dtype="string")
    translations = pd.read_csv(
        source_dir / "product_category_name_translation.csv", dtype="string"
    )
    translated_categories = set(translations["product_category_name"].dropna())
    category_values = products["product_category_name"]
    missing_category = category_values.isna() | ~category_values.isin(translated_categories)
    summary_fields = {
        "n_source_rows": int(len(orders)),
        "n_unique_orders": int(orders["order_id"].nunique()),
        "n_orders_with_multiple_reviews": int(review_audit.get("orders_with_multiple_raw_reviews", 0)),
        "n_shared_review_ids": int(review_audit.get("review_ids_shared_by_multiple_orders", 0)),
        "n_rows_filtered": int(review_audit.get("source_review_rows", 0))
        - int(review_audit.get("valid_review_rows", 0)),
        "n_missing_review_creation_date": int(review_audit.get("review_rows_with_missing_invite", 0)),
        "n_missing_review_answer_timestamp": int(review_audit.get("review_rows_with_unparseable_answer", 0)),
        "n_invalid_review_timing": int(review_audit.get("review_rows_answer_not_after_purchase", 0))
        + int(review_audit.get("review_rows_answer_before_invite", 0)),
        "n_payment_mismatch": int(payment_audit.get("n_payment_mismatch_abs_over_1_brl_and_relative_over_1pct", 0)),
        "n_unmatched_zip": int(geography.get("customer_distinct_zips_without_clean_geolocation", 0)),
        "valid_geolocation_order_pct": 100.0 * float(geography.get("orders_with_clean_coordinate_match_rate", 0.0)),
        "n_eligible_a": int(primary_membership["disposition"].eq("S_A").sum()),
        "n_eligible_b": int(primary_membership["eligible_b"].sum()),
        "n_candidate": int(len(primary_test)),
        "n_matured": int(primary_test["matured"].sum()),
        "n_labeled": int(test_labels.size),
        "n_positive": int(test_labels.eq(1).sum()),
        "n_negative": int(test_labels.eq(0).sum()),
        "n_right_censored": int(disposition_counts.get("RIGHT_CENSORED", 0)),
        "n_delivery_unobserved_at_eval": int(disposition_counts.get("DELIVERY_UNOBSERVED_AT_EVAL", 0)),
        "n_delivered_after_h": int(disposition_counts.get("DELIVERED_AFTER_H", 0)),
        "n_missing_review_in_h": int(disposition_counts.get("MISSING_REVIEW_IN_H", 0)),
        "coverage_of_matured": float(
            test_labels.size / max(int(primary_test["matured"].sum()), 1)
        ),
    }
    missing_rates = {
        "review_creation_date": float(
            review_audit.get("review_rows_with_missing_invite", 0)
            / max(int(review_audit.get("source_review_rows", 0)), 1)
        ),
        "review_answer_timestamp": float(
            review_audit.get("review_rows_with_unparseable_answer", 0)
            / max(int(review_audit.get("source_review_rows", 0)), 1)
        ),
        "delivery_timestamp": float(orders[DELIVERY].isna().mean()),
        "geolocation": float(1.0 - geography.get("orders_with_clean_coordinate_match_rate", 0.0)),
        "product_category": float(missing_category.mean()),
    }
    quality_doc = {
        "_id": f"{snapshot_id}:quality",
        **common,
        "report_id": snapshot_id,
        "report_type": "V6_LABEL_SPLIT_QUALITY",
        "generated_at": datetime.now(timezone.utc),
        "record_type": "V6_LABEL_SPLIT_PUBLICATION_COMPLETE",
        "status": "COMPLETE",
        "t_observation_end": protocol["scenarios"]["primary"],
        "labels_collection": LABELS,
        "splits_collection": SPLITS,
        "quality_collection": QUALITY,
        "label_document_count": len(label_docs),
        "split_membership_document_count": len(split_docs),
        "source_order_count": len(all_ids),
        "excluded_bad_purchase_count": len(invalid_purchase),
        "excluded_after_observation_end_count": len(after_observation),
        "e9_manifest_sha256": sha_file(E9_DIR / "e9_manifest.json"),
        "e9_quality_report_sha256": sha_file(E9_DIR / "data_quality_report.json"),
        "summary": {
            **summary_fields,
            "disposition_counts": disposition_counts,
            "label_main_by_split": labels_by_split,
            "missing_rates": missing_rates,
        },
        "quality_summary": quality,
        "review_audit_summary": review_stats,
    }
    return label_docs, split_docs, [quality_doc], {
        "snapshot_id": snapshot_id,
        "source_order_count": len(all_ids),
        "label_document_count": len(label_docs),
        "split_membership_document_count": len(split_docs),
        "development_h60_rows": len(development),
        "test_scenario_rows": len(test),
        "eligible_sa_rows": int(primary_membership["disposition"].eq("S_A").sum()),
        "excluded_bad_purchase_count": len(invalid_purchase),
        "excluded_after_observation_end_count": len(after_observation),
        "protocol_sha256": PROTOCOL_SHA,
        "source_lineage": source_lineage,
        "timestamp_policy": timestamp_policy,
    }


def assert_publisher_identity(client: MongoClient) -> None:
    status = client.admin.command("connectionStatus", showPrivileges=False)
    users = status.get("authInfo", {}).get("authenticatedUsers", [])
    roles = status.get("authInfo", {}).get("authenticatedUserRoles", [])
    if not any(user.get("user") == EXPECTED_PUBLISHER_USER and user.get("db") == DATABASE for user in users):
        raise PermissionError("Refusing publication: Mongo URI is not the V6 snapshot publisher identity.")
    if not any(role.get("role") == "olist_v6_snapshot_publisher" and role.get("db") == DATABASE for role in roles):
        raise PermissionError("Refusing publication: publisher does not have the scoped V6 snapshot role.")


def insert_batches(collection, documents: list[dict], batch_size: int = 1000) -> None:
    for start in range(0, len(documents), batch_size):
        collection.insert_many(documents[start : start + batch_size], ordered=True)


def ensure_snapshot_indexes(database) -> dict[str, list[str]]:
    """Build bounded query indexes before inserting immutable snapshot rows."""
    from pymongo import ASCENDING

    return {
        LABELS: [database[LABELS].create_index(
            [("snapshot_id", ASCENDING), ("order_id", ASCENDING)],
            unique=True,
            name="v6_snapshot_order_unique",
        )],
        SPLITS: [database[SPLITS].create_index(
            [
                ("snapshot_id", ASCENDING),
                ("scenario", ASCENDING),
                ("order_id", ASCENDING),
                ("split", ASCENDING),
            ],
            unique=True,
            name="v6_snapshot_scenario_order_split_unique",
        )],
        QUALITY: [
            database[QUALITY].create_index(
                [("snapshot_id", ASCENDING)],
                unique=True,
                name="v6_snapshot_quality_unique",
            ),
            database[QUALITY].create_index(
                [
                    ("source_lineage.source_run_id", ASCENDING),
                    ("source_lineage.source_manifest_sha256", ASCENDING),
                    ("repair_run_id", ASCENDING),
                    ("status", ASCENDING),
                    ("generated_at", -1),
                ],
                name="v6_latest_complete_source",
            ),
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "dataset")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="Build and validate documents without Mongo writes.")
    args = parser.parse_args()
    if args.output_dir is None:
        suffix = "-dry-run" if args.dry_run else ""
        args.output_dir = DEFAULT_OUTPUT.with_name(DEFAULT_OUTPUT.name + suffix)
    env = read_env(ROOT / ".env")
    reader_uri = env.get("MONGO_URI")
    writer_uri = env.get("V6_SNAPSHOT_PUBLISHER_MONGO_URI")
    if not reader_uri:
        parser.error("MONGO_URI read-only preflight principal is missing from .env.")
    if not writer_uri and not args.dry_run:
        parser.error("V6_SNAPSHOT_PUBLISHER_MONGO_URI is missing; run configure_olist_mongo.py first.")
    if args.output_dir.exists():
        parser.error(f"Refusing to overwrite publication evidence: {args.output_dir}")

    started = monotonic()
    write_attempted = False
    try:
        lineage, source_manifest = verify_source(reader_uri)
        protocol = verify_artifact_lineage(lineage)
        e9_manifest = json.loads((E9_DIR / "e9_manifest.json").read_text(encoding="utf-8"))
        verify_source_files(args.source, source_manifest, e9_manifest)
        label_docs, split_docs, quality_docs, summary = source_records(args.source, protocol, lineage)
        source_files = source_manifest.get("source_files", {})
        if not source_files or len(label_docs) != int(source_files[ORDERS]["records"]):
            raise ValueError("Canonical labels do not cover the approved source order count.")

        if not args.dry_run:
            with MongoClient(writer_uri, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000) as writer:
                writer.admin.command("ping")
                assert_publisher_identity(writer)
                database = writer[DATABASE]
                existing = {
                    collection: database[collection].count_documents(
                        {"snapshot_id": summary["snapshot_id"]}
                    )
                    for collection in (LABELS, SPLITS, QUALITY)
                }
                existing = {name: count for name, count in existing.items() if count}
                if existing:
                    raise FileExistsError(f"Snapshot is already partially or fully present in {existing}; never overwrite immutable rows.")
                indexes = ensure_snapshot_indexes(database)
                write_attempted = True
                insert_batches(database[LABELS], label_docs)
                insert_batches(database[SPLITS], split_docs)
                # The publication marker is inserted last. Readers expose only snapshots with this COMPLETE marker.
                quality_docs[0]["completed_at"] = datetime.now(timezone.utc)
                insert_batches(database[QUALITY], quality_docs)
                persisted = {
                    LABELS: database[LABELS].count_documents({"snapshot_id": summary["snapshot_id"]}),
                    SPLITS: database[SPLITS].count_documents({"snapshot_id": summary["snapshot_id"]}),
                    QUALITY: database[QUALITY].count_documents({"_id": quality_docs[0]["_id"], "status": "COMPLETE"}),
                }
                expected = {LABELS: len(label_docs), SPLITS: len(split_docs), QUALITY: 1}
                if persisted != expected:
                    raise RuntimeError(f"Published rows do not match expected counts: {persisted!r} != {expected!r}")
                summary["persisted_counts"] = persisted
                summary["publisher_identity"] = EXPECTED_PUBLISHER_USER
                summary["indexes"] = indexes
        else:
            summary["persisted_counts"] = None
            summary["publisher_identity"] = None

        summary["status"] = "DRY_RUN_PASS" if args.dry_run else "PUBLISHED_COMPLETE"
        summary["elapsed_seconds"] = round(monotonic() - started, 3)
        summary["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        args.output_dir.mkdir(parents=True)
        report = (
            "# V6 canonical labels and split membership publication\n\n"
            f"**Status:** `{summary['status']}`\n\n"
            "The publication uses append-only, data-versioned Mongo collections. The writer has `find`, `insert`, `createCollection`, `createIndex`, and `listIndexes` only on the three V6 output collections; no update/delete permission is required. The `v6_quality_reports` COMPLETE document is inserted last and serves as the publication marker.\n\n"
            f"- Snapshot ID: `{summary['snapshot_id']}`\n"
            f"- Source run / data version: `{lineage['source_run_id']}` / `{lineage['source_data_version']}`\n"
            f"- H: `{protocol['H_primary_days']}` days\n"
            f"- Protocol SHA-256: `{PROTOCOL_SHA}`\n"
            f"- Canonical label documents: {summary['label_document_count']:,}\n"
            f"- Split membership documents: {summary['split_membership_document_count']:,}\n"
            f"- Excluded invalid-purchase source orders: {summary['excluded_bad_purchase_count']:,}\n"
            f"- Excluded orders after primary observation cutoff: {summary['excluded_after_observation_end_count']:,}\n"
            f"- Timestamp policy: source timestamps remain naive; cohort timezone metadata is `America/Sao_Paulo`; source-owner attestation remains `BLOCKED_REFERENCE`.\n"
        )
        (args.output_dir / "publication.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        (args.output_dir / "report.md").write_text(report, encoding="utf-8")
        (args.output_dir / "manifest.json").write_text(json.dumps({
            "artifact_id": "v6-label-split-mongo-publication-v1",
            "status": summary["status"],
            "snapshot_id": summary["snapshot_id"],
            "source_lineage": lineage,
            "protocol_sha256": PROTOCOL_SHA,
            "script_sha256": sha_file(Path(__file__)),
            "artifact_sha256": {
                name: sha_file(args.output_dir / name)
                for name in ("publication.json", "report.md")
            },
            "database_write": not args.dry_run,
        }, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({key: summary[key] for key in (
            "status", "snapshot_id", "source_order_count", "label_document_count",
            "split_membership_document_count", "excluded_bad_purchase_count",
            "excluded_after_observation_end_count", "persisted_counts",
        )}, ensure_ascii=False))
        return 0
    except (PyMongoError, OSError, ValueError, PermissionError, FileExistsError, RuntimeError) as exc:
        message = safe_error(exc)
        status = "WRITE_STATE_UNKNOWN" if write_attempted else "FAILED_PREWRITE"
        try:
            args.output_dir.mkdir(parents=True, exist_ok=False)
            failure = {
                "status": status,
                "error_type": type(exc).__name__,
                "error": message,
                "database_write_attempted": write_attempted,
                "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            (args.output_dir / "publication.json").write_text(
                json.dumps(failure, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            (args.output_dir / "report.md").write_text(
                "# V6 canonical labels and split membership publication\n\n"
                f"**Status:** `{status}`\n\n"
                f"Publication stopped before a verified completion marker. Database write attempted: `{write_attempted}`.\n\n"
                f"Error: `{type(exc).__name__}: {message}`\n",
                encoding="utf-8",
            )
        except OSError:
            pass
        print(f"Publication stopped: {type(exc).__name__}: {message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
