"""Audit or install Olist raw validators and catalog-key unique indexes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pymongo import MongoClient


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "01_ingest"))
from mongo_schema import (
    RAW_VALIDATORS,
    UNIQUE_CATALOG_KEYS,
    apply_validators,
    ensure_unique_catalog_key_indexes,
)


def read_env(path: Path) -> dict[str, str]:
    return {
        key: value
        for line in path.read_text().splitlines()
        if line and not line.lstrip().startswith("#") and "=" in line
        for key, value in [line.split("=", 1)]
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Install strict validators and unique catalog-key indexes after the audit passes.",
    )
    args = parser.parse_args()

    env = read_env(ROOT / ".env")
    mongo_uri = env.get("MONGO_ADMIN_URI")
    if not mongo_uri:
        parser.error("MONGO_ADMIN_URI is missing; run scripts/configure_olist_mongo.py first.")

    client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
    client.admin.command("ping")
    database = client[env.get("MONGO_DATABASE", "olist")]
    audit: dict[str, dict[str, int]] = {}
    for name, validator in RAW_VALIDATORS.items():
        total = database[name].count_documents({})
        valid = database[name].count_documents(validator)
        audit[name] = {"total": total, "valid": valid, "invalid": total - valid}

    key_audit: dict[str, dict[str, int]] = {}
    for collection_name, (field_name, _) in UNIQUE_CATALOG_KEYS.items():
        collection = database[collection_name]
        missing = collection.count_documents(
            {"$or": [{field_name: {"$exists": False}}, {field_name: None}, {field_name: ""}]}
        )
        duplicate_groups = list(
            collection.aggregate(
                [
                    {"$match": {field_name: {"$type": "string", "$ne": ""}}},
                    {"$group": {"_id": f"${field_name}", "n": {"$sum": 1}}},
                    {"$match": {"n": {"$gt": 1}}},
                ]
            )
        )
        key_audit[collection_name] = {
            "missing_or_blank": missing,
            "duplicate_groups": len(duplicate_groups),
            "duplicate_rows": sum(item["n"] - 1 for item in duplicate_groups),
        }

    print(json.dumps({"schema": audit, "catalog_keys": key_audit}, indent=2, sort_keys=True))
    if any(counts["invalid"] for counts in audit.values()):
        client.close()
        raise SystemExit("Validators were not changed: existing documents need review.")
    if any(
        counts["missing_or_blank"] or counts["duplicate_rows"]
        for counts in key_audit.values()
    ):
        client.close()
        raise SystemExit("Unique indexes were not changed: catalog keys are missing or repeated.")
    if not args.apply:
        client.close()
        print("Audit only; rerun with --apply to install strict validators and unique indexes.")
        return

    apply_validators(database)
    ensure_unique_catalog_key_indexes(database)
    client.close()
    print("Installed strict validators and unique product_id/seller_id indexes.")


if __name__ == "__main__":
    main()
