"""Read-only audit of current clean features and four precompute read models."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "api") not in sys.path:
    sys.path.insert(0, str(ROOT / "api"))
from app.source_manifest_contract import validate_source_manifest_pair  # noqa: E402

DATABASE = "olist"
FEATURE_COLLECTION = "order_features_clean_orders"
PRECOMPUTE_COLLECTIONS = ("orders_view", "route_matrix", "agg_sellers", "geo_grid")
REQUIRED_INDEXES = {
    "order_features_clean_orders": [
        [("_id", 1)],
        [("source_run_id", 1), ("data_version", 1), ("feature_run_id", 1)],
    ],
    "orders_view": [
        [("order_id", 1)],
        [("source_run_id", 1), ("data_version", 1), ("feature_run_id", 1)],
        [("customer_state", 1), ("purchase_timestamp", -1), ("_id", -1)],
    ],
    "route_matrix": [
        [("seller_state", 1), ("customer_state", 1)],
        [("source_run_id", 1), ("data_version", 1), ("feature_run_id", 1)],
    ],
    "agg_sellers": [
        [("seller_id", 1)],
        [("source_run_id", 1), ("data_version", 1), ("feature_run_id", 1)],
    ],
    "geo_grid": [
        [("lat_bin", 1), ("lng_bin", 1)],
        [("source_run_id", 1), ("data_version", 1), ("feature_run_id", 1)],
    ],
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key, value = stripped.split("=", 1)
            values[key.removeprefix("export ").strip()] = value.strip().strip("\"'")
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path,
        default=ROOT / "artifacts/v6/research/g0-ch2-downstream-generation-20261218-v1",
    )
    args = parser.parse_args()
    output_dir = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    if output_dir.exists():
        parser.error(f"Refusing to overwrite audit evidence: {output_dir}")

    env = read_env()
    uri = env.get("MONGO_URI")
    if not uri:
        parser.error("MONGO_URI scoped analytics reader is missing from .env")

    checks: dict[str, bool] = {}
    counts: dict[str, int] = {}
    indexes: dict[str, dict] = {}
    details: dict[str, object] = {}
    with MongoClient(uri, serverSelectionTimeoutMS=4_000, connectTimeoutMS=4_000) as client:
        client.admin.command("ping")
        users = client.admin.command("connectionStatus", showPrivileges=False)["authInfo"].get("authenticatedUsers", [])
        checks["scoped_analytics_reader_identity"] = any(
            user.get("user") == "analytics_service" and user.get("db") == DATABASE
            for user in users
        )
        db = client[DATABASE]
        registry = db["source_manifest_registry"].find_one(
            {"_id": "olist"},
            {
                "status": 1, "scope": 1, "stage_status": 1, "approval_status": 1,
                "run_id": 1, "data_version": 1, "source_manifest_sha256": 1,
                "output_collection_counts": 1,
                "repair_run_id": 1, "repair_code_sha256": 1,
                "repair_output_collection_counts": 1, "writer_lock_owner": 1,
                "feature_outputs.clean": 1, "precompute_outputs": 1,
            },
        )
        if not isinstance(registry, dict):
            raise RuntimeError("Olist source registry pointer is missing.")
        manifest = db["source_manifests"].find_one({"_id": registry.get("run_id")})
        manifest_error = (
            validate_source_manifest_pair(registry, manifest, registry.get("source_manifest_sha256"))
            if isinstance(manifest, dict) else "Source manifest is missing."
        )
        checks["approved_repaired_registry_and_manifest"] = (
            registry.get("status") == "READY"
            and registry.get("scope") == "RAW_DATASET"
            and registry.get("stage_status") == "REPAIRED"
            and registry.get("approval_status") == "APPROVED"
            and not registry.get("writer_lock_owner")
            and manifest_error is None
            and isinstance(manifest, dict)
            and manifest.get("approval_status") == "APPROVED"
        )
        feature = registry.get("feature_outputs", {}).get("clean", {})
        current_lineage = {
            "source_run_id": registry.get("run_id"),
            "data_version": registry.get("data_version"),
            "source_manifest_sha256": registry.get("source_manifest_sha256"),
            "repair_run_id": registry.get("repair_run_id"),
        }
        expected_feature = {
            "run_id": current_lineage["source_run_id"],
            "data_version": current_lineage["data_version"],
            "source_manifest_sha256": current_lineage["source_manifest_sha256"],
            "repair_run_id": current_lineage["repair_run_id"],
            "output_collection": FEATURE_COLLECTION,
            "source_collection": "clean_orders",
        }
        checks["clean_feature_pointer_matches_active_repair"] = (
            isinstance(feature, dict)
            and all(feature.get(key) == value for key, value in expected_feature.items())
            and isinstance(feature.get("feature_run_id"), str)
            and type(feature.get("row_count")) is int
        )
        feature_run_id = feature.get("feature_run_id") if isinstance(feature, dict) else None
        feature_filter = {
            **{key: current_lineage[key] for key in (
                "source_run_id", "data_version", "source_manifest_sha256",
            )},
            "feature_run_id": feature_run_id,
        }
        counts[FEATURE_COLLECTION] = int(db[FEATURE_COLLECTION].count_documents({}))
        feature_matching = int(db[FEATURE_COLLECTION].count_documents(feature_filter)) if feature_run_id else 0
        checks["clean_feature_collection_matches_pointer"] = (
            isinstance(feature, dict)
            and counts[FEATURE_COLLECTION] == feature.get("row_count") == feature_matching
        )
        feature_indexes = db[FEATURE_COLLECTION].index_information()
        indexes[FEATURE_COLLECTION] = feature_indexes

        precompute = registry.get("precompute_outputs", {})
        checks["precompute_pointer_matches_active_feature"] = (
            isinstance(precompute, dict)
            and precompute.get("run_id") == current_lineage["source_run_id"]
            and precompute.get("data_version") == current_lineage["data_version"]
            and precompute.get("source_manifest_sha256") == current_lineage["source_manifest_sha256"]
            and precompute.get("repair_run_id") == current_lineage["repair_run_id"]
            and precompute.get("feature_run_id") == feature_run_id
            and isinstance(precompute.get("precompute_run_id"), str)
            and isinstance(precompute.get("output_collection_counts"), dict)
        )
        output_counts = precompute.get("output_collection_counts", {}) if isinstance(precompute, dict) else {}
        for collection in PRECOMPUTE_COLLECTIONS:
            count = int(db[collection].count_documents({}))
            matching = int(db[collection].count_documents({
                "source_run_id": current_lineage["source_run_id"],
                "data_version": current_lineage["data_version"],
                "source_manifest_sha256": current_lineage["source_manifest_sha256"],
                "feature_run_id": feature_run_id,
            })) if feature_run_id else 0
            counts[collection] = count
            checks[f"{collection}_matches_current_lineage"] = (
                isinstance(output_counts, dict)
                and type(output_counts.get(collection)) is int
                and count == output_counts[collection] == matching
            )
            indexes[collection] = db[collection].index_information()

        index_checks = {
            collection: all(
                any(tuple(index.get("key", ())) == tuple(required) for index in indexes[collection].values())
                for required in required_indexes
            )
            for collection, required_indexes in REQUIRED_INDEXES.items()
        }
        checks["required_feature_and_read_model_indexes_present"] = all(index_checks.values())
        details = {
            "registry": {
                key: registry.get(key)
                for key in (
                    "status", "scope", "stage_status", "approval_status", "run_id", "data_version",
                    "source_manifest_sha256", "repair_run_id", "repair_code_sha256", "writer_lock_owner",
                )
            },
            "feature_output": feature,
            "precompute_output": precompute,
            "feature_matching_document_count": feature_matching,
            "precompute_index_checks": index_checks,
            "source_manifest_contract_error": manifest_error,
        }

    status = "PASS" if all(checks.values()) else "PARTIAL"
    output_dir.mkdir(parents=True)
    report = {
        "artifact_id": "v6-ch2-downstream-generation-audit-v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "read_only": True,
        "mongo_write_attempted": False,
        "checks": checks,
        "counts": counts,
        "details": details,
        "runner": str(Path(__file__).relative_to(ROOT)),
        "runner_sha256": sha256(Path(__file__)),
    }
    (output_dir / "audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    rows = "\n".join(f"| `{name}` | {'PASS' if passed else 'FAIL'} |" for name, passed in checks.items())
    (output_dir / "report.md").write_text(
        f"# Chapter 2 · downstream generation audit\n\n**Status:** `{status}`\n\n"
        f"| Check | Result |\n|---|---|\n{rows}\n\n"
        f"- Repair run: `{details['registry'].get('repair_run_id')}`\n"
        f"- Feature run: `{details['feature_output'].get('feature_run_id') if isinstance(details['feature_output'], dict) else None}`\n"
        f"- Feature and four read-model document counts: `{json.dumps(counts, sort_keys=True)}`\n"
        "This audit uses the read-only analytics principal. It verifies pointer lineage, physical row counts and required indexes; it writes no MongoDB data.\n",
        encoding="utf-8",
    )
    print(json.dumps(
        {"status": status, "checks": checks, "counts": counts, "output": str(output_dir.relative_to(ROOT))},
        ensure_ascii=False,
        default=str,
    ))
    return 0 if status == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
