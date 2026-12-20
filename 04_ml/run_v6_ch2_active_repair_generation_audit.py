"""Read-only comparison of the approved active R1 generation with its audit."""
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

DEFAULT_OUTPUT = ROOT / "artifacts/v6/research/g0-ch2-active-repair-generation-20261218-v6"
DEFAULT_R1_AUDIT = ROOT / "artifacts/v6/research/g0-ch2-r1-transform-audit-20261218-v6"
CLEAN_COLLECTIONS = (
    "clean_orders", "clean_products", "clean_sellers", "clean_geo_zip", "clean_geo_city", "repair_log",
)
REQUIRED_INDEXES = {
    "clean_orders": [
        [("source_run_id", 1)], [("order_status", 1)], [("timestamps.purchase", 1)],
        [("customer.customer_unique_id", 1)], [("items.product_id", 1)],
        [("items.seller_id", 1)], [("reviews.review_id", 1)],
    ],
    "clean_products": [[("category.name_en", 1)], [("category.name_pt", 1)], [("source_run_id", 1)]],
    "clean_sellers": [[("state", 1), ("city", 1)], [("zip_code_prefix", 1)], [("source_run_id", 1)]],
    "clean_geo_zip": [
        [("location", "2dsphere")], [("state", 1)], [("state", 1), ("city", 1)], [("source_run_id", 1)],
    ],
    "clean_geo_city": [
        [("location", "2dsphere")], [("state", 1), ("city", 1)], [("source_run_id", 1)],
    ],
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local_env() -> dict[str, str]:
    path = ROOT / ".env"
    return {
        key: value.strip().strip("\"'")
        for line in path.read_text(encoding="utf-8").splitlines()
        if line and not line.lstrip().startswith("#") and "=" in line
        for key, value in [line.split("=", 1)]
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--r1-audit-dir", type=Path, default=DEFAULT_R1_AUDIT)
    args = parser.parse_args()
    output_dir = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    r1_audit_dir = args.r1_audit_dir if args.r1_audit_dir.is_absolute() else ROOT / args.r1_audit_dir
    if output_dir.exists():
        raise FileExistsError(f"Use a new output directory: {output_dir}")

    env = local_env()
    uri = env.get("MONGO_URI")
    if not uri:
        raise RuntimeError("Scoped Mongo analytics reader URI is not configured.")
    client = MongoClient(uri, serverSelectionTimeoutMS=4_000, connectTimeoutMS=4_000)
    try:
        client.admin.command("ping")
        users = client.admin.command("connectionStatus", showPrivileges=False)["authInfo"].get("authenticatedUsers", [])
        if not any(user.get("user") == "analytics_service" and user.get("db") == "olist" for user in users):
            raise PermissionError("Active-generation audit requires scoped analytics_service read access.")
        database = client[env.get("MONGO_DATABASE", "olist")]
        pointer_fields = (
            "status", "scope", "stage_status", "approval_status", "run_id", "data_version",
            "source_manifest_sha256", "output_collection_counts", "repair_run_id", "repair_code_sha256",
            "repair_output_collection_counts", "writer_lock_owner",
        )
        pointer = database["source_manifest_registry"].find_one(
            {"_id": "olist"}, {field: 1 for field in pointer_fields}
        )
        if not isinstance(pointer, dict):
            raise RuntimeError("Olist registry pointer is missing.")
        source_manifest = database["source_manifests"].find_one({"_id": pointer.get("run_id")})
        manifest_error = (
            validate_source_manifest_pair(pointer, source_manifest, pointer.get("source_manifest_sha256"))
            if isinstance(source_manifest, dict) else "Source manifest is missing."
        )
        code_hash = sha256(ROOT / "02_spark/repair.py")
        registry_counts = pointer.get("repair_output_collection_counts", {})
        actual_counts = {name: int(database[name].count_documents({})) for name in CLEAN_COLLECTIONS}
        index_info = {name: database[name].index_information() for name in REQUIRED_INDEXES}
        index_checks = {
            name: all(
                any(tuple(index.get("key", ())) == tuple(required) for index in index_info[name].values())
                for required in required_indexes
            )
            for name, required_indexes in REQUIRED_INDEXES.items()
        }
    finally:
        client.close()

    transform = json.loads((r1_audit_dir / "audit.json").read_text(encoding="utf-8"))
    transform_counts = transform.get("counts", {})
    expected_transform_counts = {
        "clean_orders": transform_counts.get("clean_orders"),
        "clean_products": transform_counts.get("clean_products"),
        "clean_sellers": transform_counts.get("clean_sellers"),
        "clean_geo_zip": transform_counts.get("clean_geo_zip"),
        "clean_geo_city": transform_counts.get("clean_geo_city"),
        "repair_log": transform_counts.get("repair_log_entries"),
    }
    source_lineage = transform.get("source_lineage", {})
    lineage_matches = all(
        source_lineage.get(audit_key) == pointer.get(pointer_key)
        for audit_key, pointer_key in (
            ("source_run_id", "run_id"), ("source_data_version", "data_version"),
            ("source_manifest_sha256", "source_manifest_sha256"), ("repair_run_id", "repair_run_id"),
        )
    )
    registry_stable = (
        pointer.get("status") == "READY"
        and pointer.get("scope") == "RAW_DATASET"
        and pointer.get("stage_status") == "REPAIRED"
        and pointer.get("approval_status") == "APPROVED"
        and "writer_lock_owner" not in pointer
        and isinstance(source_manifest, dict)
        and source_manifest.get("approval_status") == "APPROVED"
        and manifest_error is None
    )
    output_counts_match = isinstance(registry_counts, dict) and registry_counts == actual_counts
    transform_counts_match = expected_transform_counts == actual_counts
    code_matches = pointer.get("repair_code_sha256") == code_hash == transform.get("repair_code_sha256")
    checks = {
        "active_registry_and_manifest_approved_and_unlocked": registry_stable,
        "source_manifest_contract_valid": manifest_error is None,
        "active_repair_code_matches_workspace_and_audit": code_matches,
        "active_clean_counts_match_registry": output_counts_match,
        "active_clean_counts_match_full_snapshot_transform": transform_counts_match,
        "active_source_and_repair_lineage_match_transform": lineage_matches,
        "required_clean_indexes_present": all(index_checks.values()),
        "full_snapshot_transform_audit_passes": transform.get("status") == "PASS" and all(transform.get("checks", {}).values()),
    }
    status = "PASS_CURRENT_GENERATION" if all(checks.values()) else "PARTIAL"
    audit = {
        "artifact_id": "v6-ch2-active-repair-generation-audit-v4",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "read_only": True,
        "mongo_write_attempted": False,
        "checks": checks,
        "active_registry": {key: pointer.get(key) for key in ("_id", *pointer_fields)},
        "active_source_manifest": {
            key: source_manifest.get(key)
            for key in ("_id", "approval_status", "source_manifest_sha256", "output_collection_counts")
        } if isinstance(source_manifest, dict) else None,
        "active_clean_counts": actual_counts,
        "active_clean_indexes": index_info,
        "clean_index_checks": index_checks,
        "workspace_repair_code_sha256": code_hash,
        "current_transform_audit": {
            "artifact": str(r1_audit_dir.relative_to(ROOT)),
            "source_lineage": source_lineage,
            "clean_counts": expected_transform_counts,
            "repair_code_sha256": transform.get("repair_code_sha256"),
            "status": transform.get("status"),
            "read_only": transform.get("read_only"),
            "mongo_write_attempted": transform.get("mongo_write_attempted"),
        },
    }
    output_dir.mkdir(parents=True)
    audit_path = output_dir / "audit.json"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    check_rows = "\n".join(
        f"| `{name}` | {'PASS' if passed else 'FAIL'} |" for name, passed in checks.items()
    )
    report = f"""# Chapter 2 · Active R1 generation audit

**Status:** `{status}`. This audit reads the active registry, manifest, clean collection counts, and indexes; it writes no MongoDB data.

| Check | Result |
|---|---|
{check_rows}

- Active repair run: `{pointer.get('repair_run_id')}`
- Active repair code SHA-256: `{pointer.get('repair_code_sha256')}`
- Workspace repair code SHA-256: `{code_hash}`
- Active clean counts: `{json.dumps(actual_counts, sort_keys=True)}`
- Full-snapshot R1 transform counts: `{json.dumps(expected_transform_counts, sort_keys=True)}`
- Raw source lineage digest: `{pointer.get('source_manifest_sha256')}`
- Transform audit: [{r1_audit_dir.name}/report.md](../{r1_audit_dir.name}/report.md)

The audit does not write, replace, or approve collections. It verifies that the separately published and Admin-approved active generation matches the current deterministic full-snapshot transform, source lineage, code hash, counts, and required indexes.
"""
    report_path = output_dir / "report.md"
    report_path.write_text(report, encoding="utf-8")
    manifest = {
        "artifact_id": audit["artifact_id"],
        "status": status,
        "read_only": True,
        "runner": str(Path(__file__).relative_to(ROOT)),
        "runner_sha256": sha256(Path(__file__)),
        "repair_code_sha256": code_hash,
        "audit_sha256": sha256(audit_path),
        "report_sha256": sha256(report_path),
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "checks": checks, "active_clean_counts": actual_counts,
                      "current_transform_clean_counts": expected_transform_counts,
                      "output": str(output_dir.relative_to(ROOT))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
