"""Audit or install JSON Schema validators on existing Olist raw collections."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pymongo import MongoClient


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "01_ingest"))
from mongo_schema import RAW_VALIDATORS, apply_validators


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
        help="Install strict validators after confirming every existing document matches.",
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

    print(json.dumps(audit, indent=2, sort_keys=True))
    if any(counts["invalid"] for counts in audit.values()):
        client.close()
        raise SystemExit("Validators were not changed: existing documents need review.")
    if not args.apply:
        client.close()
        print("Audit only; rerun with --apply to attach strict validators.")
        return

    apply_validators(database)
    client.close()
    print("Installed validationLevel=strict, validationAction=error on Olist raw collections.")


if __name__ == "__main__":
    main()
