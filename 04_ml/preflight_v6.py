"""Prepare the V6 G0 draft and audit a fixed, label-blind candidate test window."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from audit_v6 import DELIVERY, ORDERS, PURCHASE, REVIEWS, ROOT, development_data, parse_columns
from v6_core_data import CORE_FEATURES, CUSTOMERS, ITEMS, PAYMENTS, PRODUCTS, SELLERS, audit_core_data, feature_availability, require_unique
from v6_exposure import audit_exposure, hash_ids, sha_file

SOURCE_FILES = (ORDERS, REVIEWS, CUSTOMERS, ITEMS, PAYMENTS, PRODUCTS, SELLERS,
                "olist_geolocation_dataset.csv", "product_category_name_translation.csv")
DEVELOPMENT_SPLITS = ("train", "val_tune", "val_calibrate")
RAW_SOURCE_COLLECTIONS = {"orders", "products", "sellers", "geo_zip", "geolocation_raw"}
SOURCE_TO_COLLECTION = {
    "olist_orders_dataset.csv": ["orders"],
    "olist_order_reviews_dataset.csv": ["orders"],
    "olist_customers_dataset.csv": ["orders"],
    "olist_order_items_dataset.csv": ["orders"],
    "olist_order_payments_dataset.csv": ["orders"],
    "olist_products_dataset.csv": ["products"],
    "product_category_name_translation.csv": ["products"],
    "olist_sellers_dataset.csv": ["sellers"],
    "olist_geolocation_dataset.csv": ["geo_zip", "geolocation_raw"],
}
SOURCE_MANIFEST_IDENTITY_FIELDS = (
    "manifest_version", "dataset", "run_id", "scope", "data_version", "source_files",
    "source_to_collection", "output_collections", "implementation_sha256",
)


def source_file_manifest(data_dir: Path) -> dict[str, dict[str, object]]:
    """Fingerprint G0 CSV inputs with the same byte hash and CSV row semantics as ingest."""
    files: dict[str, dict[str, object]] = {}
    for name in sorted(SOURCE_FILES):
        path = data_dir / name
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        with path.open("r", encoding="utf-8-sig", newline="") as source:
            records = sum(1 for _ in csv.DictReader(source))
        files[name] = {"sha256": digest.hexdigest(), "records": records}
    return files


def resolve_approved_source_lineage(
    mongo_uri: str,
    database_name: str,
    expected_run_id: str | None = None,
) -> tuple[dict[str, str], dict[str, dict[str, object]]]:
    """Bind G0 to the active approved raw manifest without mutating MongoDB."""
    from pymongo import MongoClient
    from pymongo.errors import PyMongoError

    def reject(message: str) -> RuntimeError:
        return RuntimeError(f"G0 source approval check failed: {message}")

    def activation_key(pointer: dict | None) -> tuple | None:
        if not isinstance(pointer, dict):
            return None
        return tuple(pointer.get(field) for field in (
            "status", "scope", "approval_status", "stage_status", "run_id", "data_version",
            "source_manifest_sha256", "writer_lock_owner", "output_collection_counts",
        ))

    try:
        with MongoClient(mongo_uri, serverSelectionTimeoutMS=5_000) as client:
            database = client[database_name]
            pointer = database["source_manifest_registry"].find_one({"_id": "olist"})
            if (
                not isinstance(pointer, dict)
                or pointer.get("status") != "READY"
                or pointer.get("scope") != "RAW_DATASET"
                or pointer.get("approval_status") != "APPROVED"
                or pointer.get("stage_status") not in {"RAW_READY", "REPAIRED"}
                or "writer_lock_owner" in pointer
            ):
                raise reject("active Olist registry is missing, locked, or not approved and ready.")

            run_id = pointer.get("run_id")
            data_version = pointer.get("data_version")
            manifest_sha256 = pointer.get("source_manifest_sha256")
            if (
                not isinstance(run_id, str) or not run_id
                or not isinstance(data_version, str) or not data_version
                or not isinstance(manifest_sha256, str) or len(manifest_sha256) != 64
            ):
                raise reject("active registry lineage fields are incomplete.")
            try:
                int(manifest_sha256, 16)
            except ValueError as exc:
                raise reject("active source manifest hash is not hexadecimal.") from exc
            if expected_run_id is not None and run_id != expected_run_id:
                raise reject("active source run does not match --source-run-id.")

            candidate = database["source_manifests"].find_one({"_id": run_id})
            counts = pointer.get("output_collection_counts")
            if (
                not isinstance(candidate, dict)
                or candidate.get("_id") != run_id
                or candidate.get("run_id") != run_id
                or candidate.get("dataset") != "olist"
                or candidate.get("scope") != "RAW_DATASET"
                or candidate.get("build_status") != "READY"
                or candidate.get("approval_status") != "APPROVED"
                or candidate.get("data_version") != data_version
                or candidate.get("source_manifest_sha256") != manifest_sha256
                or candidate.get("manifest_version") != "olist-raw-ingest-v1"
                or not isinstance(candidate.get("output_collections"), list)
                or any(not isinstance(name, str) for name in candidate["output_collections"])
                or set(candidate["output_collections"]) != RAW_SOURCE_COLLECTIONS
                or not isinstance(counts, dict)
                or candidate.get("output_collection_counts") != counts
                or set(counts) != RAW_SOURCE_COLLECTIONS
                or any(type(counts.get(name)) is not int or counts[name] < 0 for name in RAW_SOURCE_COLLECTIONS)
                or not isinstance(candidate.get("source_files"), dict)
                or set(candidate["source_files"]) != set(SOURCE_FILES)
                or candidate.get("source_to_collection") != SOURCE_TO_COLLECTION
                or not isinstance(candidate.get("implementation_sha256"), dict)
                or not candidate["implementation_sha256"]
                or any(not isinstance(name, str) or not isinstance(digest, str) or len(digest) != 64
                       for name, digest in candidate["implementation_sha256"].items())
            ):
                raise reject("active pointer and approved source-manifest candidate do not match.")

            source_files = candidate["source_files"]
            for name, fingerprint in source_files.items():
                if (
                    not isinstance(fingerprint, dict)
                    or not isinstance(fingerprint.get("sha256"), str)
                    or len(fingerprint["sha256"]) != 64
                    or type(fingerprint.get("records")) is not int
                    or fingerprint["records"] < 0
                ):
                    raise reject(f"source file fingerprint is invalid for {name}.")
                try:
                    int(fingerprint["sha256"], 16)
                except ValueError as exc:
                    raise reject(f"source file hash is not hexadecimal for {name}.") from exc

            identity = {field: candidate[field] for field in SOURCE_MANIFEST_IDENTITY_FIELDS}
            digest_payload = {**identity, "output_collection_counts": counts}
            computed_sha256 = hashlib.sha256(
                json.dumps(digest_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            ).hexdigest()
            if computed_sha256 != manifest_sha256:
                raise reject("approved source-manifest digest does not match its canonical contents.")

            collection_names = set(database.list_collection_names())
            if not RAW_SOURCE_COLLECTIONS.issubset(collection_names):
                raise reject("one or more raw Olist source collections are missing.")
            for name in sorted(RAW_SOURCE_COLLECTIONS):
                collection = database[name]
                total = int(collection.count_documents({}))
                current = int(collection.count_documents({
                    "source_run_id": run_id,
                    "data_version": data_version,
                }))
                if total != counts[name] or current != total:
                    raise reject(f"raw collection {name} does not match the active source run and counts.")

            pointer_after = database["source_manifest_registry"].find_one({"_id": "olist"})
            candidate_after = database["source_manifests"].find_one({"_id": run_id})
            candidate_after_sha256 = None
            if isinstance(candidate_after, dict):
                try:
                    candidate_after_identity = {
                        field: candidate_after[field] for field in SOURCE_MANIFEST_IDENTITY_FIELDS
                    }
                    candidate_after_payload = {
                        **candidate_after_identity,
                        "output_collection_counts": candidate_after["output_collection_counts"],
                    }
                    candidate_after_sha256 = hashlib.sha256(
                        json.dumps(
                            candidate_after_payload,
                            sort_keys=True,
                            separators=(",", ":"),
                            ensure_ascii=False,
                        ).encode("utf-8")
                    ).hexdigest()
                except (KeyError, TypeError, ValueError):
                    candidate_after_sha256 = None
            if (
                activation_key(pointer_after) != activation_key(pointer)
                or not isinstance(candidate_after, dict)
                or candidate_after.get("_id") != run_id
                or candidate_after.get("approval_status") != "APPROVED"
                or candidate_after.get("source_manifest_sha256") != manifest_sha256
                or candidate_after.get("build_status") != "READY"
                or candidate_after_sha256 != manifest_sha256
            ):
                raise reject("active registry or manifest changed during verification.")
    except PyMongoError as exc:
        raise reject("MongoDB registry could not be verified with the configured read account.") from exc

    lineage = {
        "source_run_id": run_id,
        "source_data_version": data_version,
        "source_manifest_sha256": manifest_sha256,
        "source_scope": "RAW_DATASET",
        "source_stage_status": pointer["stage_status"],
        "source_approval_status": "APPROVED",
    }
    return lineage, source_files


def development_membership(orders: pd.DataFrame, split: str, t_eval: pd.Timestamp, days: int) -> pd.DataFrame:
    followup = orders[PURCHASE] + pd.Timedelta(days=days)
    mature = followup.le(t_eval)
    delivered = orders[DELIVERY].le(followup)
    delivery_observed = orders[DELIVERY].le(t_eval)
    answered = orders["label_available_at"].le(followup)
    eligible = mature & delivered & answered
    group = np.select(
        [~mature, ~delivery_observed, ~delivered, ~answered],
        ["RIGHT_CENSORED", "DELIVERY_UNOBSERVED_AT_EVAL", "DELIVERED_AFTER_H", "MISSING_REVIEW_IN_H"],
        default="S_A",
    )
    return pd.DataFrame({
        "order_id": orders["order_id"], "split": split, "horizon_days": days, "t_eval": t_eval,
        "followup_end": followup, "disposition": group, "matured": mature,
        "late_review_observed": mature & delivered & orders["label_available_at"].gt(followup) & orders["label_available_at"].le(t_eval),
        "eligible_b": eligible & orders["label_available_at"].gt(orders[DELIVERY]),
        "label_main": orders["label_main"].where(eligible).astype("Int8"),
        "label_sens": orders["label_sens"].where(eligible).astype("Int8"),
    })


def temporal_preflight(dev, proposed_test, boundaries, observation_end, horizons):
    frames, rows = [], []
    for days in horizons:
        for name, start, end in zip(DEVELOPMENT_SPLITS, boundaries[:3], boundaries[1:4]):
            cohort = dev.loc[dev[PURCHASE].ge(start) & dev[PURCHASE].lt(end)]
            member = development_membership(cohort, name, end, days)
            frames.append(member)
            groups = member["disposition"].value_counts()
            rows.append({
                "horizon_days": days, "split": name, "purchase_start": start, "purchase_end_exclusive": end,
                "t_eval": end, "n_orders": len(cohort), "n_matured": int(member["matured"].sum()),
                "n_right_censored": int(groups.get("RIGHT_CENSORED", 0)),
                "n_delivery_unobserved_at_eval": int(groups.get("DELIVERY_UNOBSERVED_AT_EVAL", 0)),
                "n_delivered_after_h_observed": int(groups.get("DELIVERED_AFTER_H", 0)),
                "n_missing_review_in_h": int(groups.get("MISSING_REVIEW_IN_H", 0)),
                "n_late_review_observed": int(member["late_review_observed"].sum()),
                "n_labeled": int(groups.get("S_A", 0)), "n_positive": int(member["label_main"].eq(1).sum()),
                "n_negative": int(member["label_main"].eq(0).sum()), "n_eligible_b": int(member["eligible_b"].sum()),
                "label_basis": "development_only",
            })
        mature_test = (proposed_test[PURCHASE] + pd.Timedelta(days=days)).le(observation_end)
        rows.append({
            "horizon_days": days, "split": "test_candidate", "purchase_start": boundaries[3],
            "purchase_end_exclusive": boundaries[4], "t_eval": observation_end, "n_orders": len(proposed_test),
            "n_matured": int(mature_test.sum()), "n_right_censored": int((~mature_test).sum()),
            "label_basis": "purchase_time_only",
        })
    feasibility = pd.DataFrame(rows)
    for column in feasibility.filter(regex="^n_").columns:
        feasibility[column] = feasibility[column].astype("Int64")
    return feasibility, pd.concat(frames, ignore_index=True)


def write_json(path: Path, body: dict) -> None:
    path.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def git_revision() -> str | None:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def report_text(table: pd.DataFrame, exposure: dict) -> str:
    def number(value):
        return "—" if pd.isna(value) else f"{int(value):,}".replace(",", ".")

    lines = [
        "# Khảo sát H và mốc thời gian V6",
        "",
        "Bản nháp G0. Các mốc dùng để khảo sát độ khả thi, H chính và ngưỡng cỡ mẫu vẫn chờ xác nhận. "
        "Thời điểm được giữ theo giờ cục bộ trong nguồn CSV. Mốc kết thúc quan sát là giả định của lần chạy này.",
        "",
        "| H ngày | Tập | Số đơn | Đủ H | Có nhãn | Dương | Âm | Đủ điều kiện B |",
        "|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in table.itertuples():
        values = (row.horizon_days, row.split, *(number(value) for value in (
            row.n_orders, row.n_matured, row.n_labeled, row.n_positive, row.n_negative, row.n_eligible_b,
        )))
        lines.append("| " + " | ".join(map(str, values)) + " |")
    lines += [
        "", "Các cột nhãn ở `test_candidate` để trống. `n_matured` của tập này chỉ dựa trên ngày mua và mốc quan sát giả định.",
        "", f"Test đề xuất có {number(exposure['n_candidate_test_orders'])} mã đơn. "
        f"Có {number(exposure['recorded_overlap'])} mã từng xuất hiện trong artifact test lưu được, "
        f"và {number(exposure['recorded_or_reconstructed_overlap'])} mã khi tính cả membership tái dựng. "
        "Dùng kết quả hồi cứu nếu giữ cửa sổ này. Lịch sử xem metric và quyết định từ các lần chạy cũ còn thiếu.",
    ]
    return "\n".join(lines) + "\n"


def run_r_eda(features: pd.DataFrame, membership: pd.DataFrame, output: Path, *,
              split_version: str, observation_end: pd.Timestamp, created_at_utc: str) -> Path:
    script = ROOT / "03_r_analysis" / "v6_development_eda.R"
    fields = ["order_id", "split", "horizon_days", "matured", "disposition", "label_main", "eligible_b", "late_review_observed"]
    feature_fields = ["order_id", "customer_state", "purchase_month", "purchase_weekday", "item_count",
                      "seller_count", "total_price", "total_freight", "est_days"]
    sample = membership[fields].merge(features[feature_fields], on="order_id", validate="many_to_one")
    sample = sample.drop(columns="order_id")
    sample["dataset_slice"] = "development_only"
    sample["split_version"] = split_version
    sample["label_policy_version"] = "FIRST_VALID_REVIEW_ANSWER"
    sample["observation_end"] = observation_end.isoformat()
    sample["created_at_utc"] = created_at_utc
    for flag in ("matured", "eligible_b", "late_review_observed"):
        sample[flag] = sample[flag].astype("int8")
    with TemporaryDirectory(prefix="olist-v6-r-eda-") as temporary:
        input_path = Path(temporary) / "development.csv.gz"
        sample.to_csv(input_path, index=False, compression="gzip")
        feature_output = output.with_name("r_development_eda_features.csv")
        group_output = output.with_name("r_development_eda_groups.csv")
        subprocess.run(["Rscript", str(script), str(input_path), str(output),
                        str(feature_output), str(group_output)], check=True)
    return script


def run(source: Path, output: Path, boundaries, observation_end, horizons, legacy: Path, clean_features: Path,
        *, run_r=False, mongo_uri: str | None = None, mongo_db: str | None = None,
        source_run_id: str | None = None):
    if output.exists():
        raise FileExistsError(f"Use a fresh output directory: {output}")
    mongo_uri = mongo_uri or os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
    mongo_db = mongo_db or os.getenv("MONGO_DATABASE", "olist")
    source_lineage, approved_source_files = resolve_approved_source_lineage(
        mongo_uri, mongo_db, expected_run_id=source_run_id,
    )
    files = source_file_manifest(source)
    if files != approved_source_files:
        raise ValueError("Local G0 CSV bytes or record counts do not match the approved source manifest.")

    orders = pd.read_csv(source / ORDERS, usecols=["order_id", PURCHASE], dtype={"order_id": "string"})
    require_unique(orders, ["order_id"], ORDERS)
    parse_columns(orders, [PURCHASE])
    dev, coverage = development_data(source, boundaries[3], boundaries[0])
    candidate = orders.loc[orders[PURCHASE].ge(boundaries[3]) & orders[PURCHASE].lt(boundaries[4])]
    features, join = audit_core_data(source, dev["order_id"], orders["order_id"])
    feasibility, membership = temporal_preflight(dev, candidate, boundaries, observation_end, horizons)
    exposure, exposure_summary = audit_exposure(set(candidate["order_id"]), legacy, clean_features)

    if source_file_manifest(source) != files:
        raise RuntimeError("Source CSV files changed while G0 was reading them; no artifacts were published.")
    final_lineage, final_source_files = resolve_approved_source_lineage(
        mongo_uri, mongo_db, expected_run_id=source_lineage["source_run_id"],
    )
    if final_lineage != source_lineage or final_source_files != approved_source_files:
        raise RuntimeError("Approved Olist source changed while G0 was running; no artifacts were published.")

    output.mkdir(parents=True, exist_ok=False)
    dev.sort_values("order_id").to_parquet(output / "development_labels.parquet", index=False)
    features.to_parquet(output / "development_a_core.parquet", index=False)
    membership.sort_values(["horizon_days", "split", "order_id"]).to_parquet(output / "development_membership.parquet", index=False)
    feature_availability().to_csv(output / "feature_availability_matrix.csv", index=False)
    feasibility.to_csv(output / "temporal_feasibility.csv", index=False)
    exposure.to_csv(output / "test_exposure_audit.csv", index=False)
    write_json(output / "feature_contract.json", {
        "status": "draft", "feature_tier": "A_core", "commerce_snapshot_version": "A_CORE_CHECKOUT_V1",
        "predictors": CORE_FEATURES, "sensitivity_only": ["est_days"], "key": "order_id",
        "time_assumption": "local calendar in source; timezone not verified",
        "label_or_post_purchase_columns_in_features": False,
    })
    write_json(output / "source_coverage_report.json", {
        "source_lineage": source_lineage,
        "source_files": files,
        "canonical_review": coverage,
        "join": join,
    })
    write_json(output / "test_exposure_summary.json", exposure_summary)
    write_json(output / "split_manifest.json", {
        "status": "draft", "boundaries_b0_to_b4_for_probe": [date.isoformat() for date in boundaries],
        "observation_end_for_probe": observation_end.isoformat(), "horizon_candidates_days": horizons,
        "source_lineage": source_lineage,
        "order_ids_sha256_by_split_before_H": {
            **{name: hash_ids(set(dev.loc[dev[PURCHASE].ge(start) & dev[PURCHASE].lt(end), "order_id"]))
               for name, start, end in zip(DEVELOPMENT_SPLITS, boundaries[:3], boundaries[1:4])},
            "test_candidate": exposure_summary["candidate_test_order_hash"],
        },
        "test_label_computed": False,
    })
    (output / "horizon_selection_report.md").write_text(report_text(feasibility, exposure_summary), encoding="utf-8")
    audit_code = tuple(Path(__file__).parent / name for name in (
        "audit_v6.py", "preflight_v6.py", "v6_core_data.py", "v6_exposure.py",
    )) + (ROOT / "01_ingest" / "load_to_mongo.py",)
    if run_r:
        split_version = f"sha256:{sha_file(output / 'split_manifest.json')}"
        created_at_utc = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        audit_code += (run_r_eda(features, membership, output / "r_development_eda.csv",
                                 split_version=split_version, observation_end=observation_end,
                                 created_at_utc=created_at_utc),)
    write_json(output / "protocol_manifest.json", {
        "protocol_version": "V6.0", "protocol_lock_status": "draft", "research_release_status": "DESIGN_ONLY",
        "source_lineage": source_lineage,
        "data_sha256": {name: fingerprint["sha256"] for name, fingerprint in files.items()},
        "label_policy_version": "FIRST_VALID_REVIEW_ANSWER", "label_definition": "1=1–2 stars; 0=3–5 stars; null outside S_A",
        "population": "matured orders delivered and reviewed within H",
        "feature_tier_primary": "A_core", "H_primary_days": None, "timezone_policy": None,
        "boundaries_b0_to_b4": None, "t_observation_end": None, "min_positive_by_development_split": None,
        "test_independence_status": exposure_summary["test_independence_status"], "test_metrics_computed": False,
        "feature_contract_hash": sha_file(output / "feature_contract.json"),
        "split_manifest_hash": sha_file(output / "split_manifest.json"),
        "test_exposure_audit_hash": sha_file(output / "test_exposure_audit.csv"),
        "selection_metric": "AP_low", "topK_primary": 0.05, "calibration_policy": "Platt on val_calibrate",
        "decision_threshold_rule": None, "hyperparameter_budget": None, "seed": None,
        "approved_at": None, "approved_by": None, "code_commit": git_revision(),
        "audit_code_sha256": {path.relative_to(ROOT).as_posix(): sha_file(path) for path in audit_code},
        "r_development_eda": "executed" if run_r else "not_requested",
        "artifacts_sha256": {path.name: sha_file(path) for path in sorted(output.iterdir())},
    })
    print(f"V6 G0 draft: {len(dev):,} development orders, {len(candidate):,} candidate test orders → {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "dataset")
    parser.add_argument("--legacy-dir", type=Path, default=ROOT / "04_ml" / "output")
    parser.add_argument("--legacy-clean-features", type=Path, default=ROOT / "02_spark" / "output" / "order_features_clean_orders.parquet")
    parser.add_argument("--mongo-uri", default=os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"))
    parser.add_argument("--mongo-db", default=os.getenv("MONGO_DATABASE", "olist"))
    parser.add_argument("--source-run-id", default=None,
                         help="Optionally require this exact approved active Olist source run.")
    parser.add_argument("--boundaries", type=pd.Timestamp, required=True, nargs=5, metavar=("B0", "B1", "B2", "B3", "B4"))
    parser.add_argument("--observation-end", type=pd.Timestamp, required=True)
    parser.add_argument("--horizons", type=int, nargs="+", default=[30, 60, 90])
    parser.add_argument("--run-r", action="store_true", help="Run base R summaries on the development membership only.")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    points = [*args.boundaries, args.observation_end]
    if any(pd.isna(date) or date.tzinfo is not None for date in points) or min(args.horizons) < 1:
        parser.error("Use local timestamps without a timezone and positive horizons.")
    if any(start >= end for start, end in zip(args.boundaries, args.boundaries[1:])) or args.boundaries[-1] > args.observation_end:
        parser.error("Require B0 < B1 < B2 < B3 < B4 <= observation-end.")
    run(args.data_dir, args.output_dir, args.boundaries, args.observation_end, sorted(set(args.horizons)),
        args.legacy_dir, args.legacy_clean_features, run_r=args.run_r,
        mongo_uri=args.mongo_uri, mongo_db=args.mongo_db, source_run_id=args.source_run_id)


if __name__ == "__main__":
    main()
