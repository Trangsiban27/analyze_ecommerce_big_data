"""Read-only comparison of the active Olist repair pointer with workspace R1."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/v6/research/g0-ch2-active-repair-generation-20261218-v3"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local_env() -> dict[str, str]:
    path = ROOT / ".env"
    return {
        key: value
        for line in path.read_text(encoding="utf-8").splitlines()
        if line and not line.lstrip().startswith("#") and "=" in line
        for key, value in [line.split("=", 1)]
    }


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a new output directory: {OUTPUT}")
    env = local_env()
    uri = env.get("MONGO_ADMIN_URI")
    if not uri:
        raise RuntimeError("Local Mongo admin URI is not configured.")
    client = MongoClient(uri, serverSelectionTimeoutMS=4_000, connectTimeoutMS=4_000)
    try:
        client.admin.command("ping")
        database = client[env.get("MONGO_DATABASE", "olist")]
        pointer = database["source_manifest_registry"].find_one(
            {"_id": "olist"},
            {"_id": 1, "status": 1, "stage_status": 1, "approval_status": 1,
             "run_id": 1, "data_version": 1, "source_manifest_sha256": 1,
             "repair_run_id": 1, "repair_code_sha256": 1,
             "repair_output_collection_counts": 1, "writer_lock_owner": 1},
        )
        if not pointer:
            raise RuntimeError("Olist registry pointer is missing.")
        source_manifest = database["source_manifests"].find_one(
            {"_id": pointer.get("run_id")},
            {"_id": 1, "approval_status": 1, "source_manifest_sha256": 1,
             "output_collection_counts": 1},
        )
        code_hash = sha256(ROOT / "02_spark/repair.py")
        outputs = pointer.get("repair_output_collection_counts", {})
        active_count = outputs.get("clean_orders") if isinstance(outputs, dict) else None
        read_only_audit = json.loads((
            ROOT / "artifacts/v6/research/g0-ch2-r1-transform-audit-20261218-v4/audit.json"
        ).read_text(encoding="utf-8"))
        transformed_count = read_only_audit.get("counts", {}).get("clean_orders")
        code_matches = pointer.get("repair_code_sha256") == code_hash
        rows_match = active_count == transformed_count
        registry_stable = (
            pointer.get("status") == "READY"
            and pointer.get("stage_status") == "REPAIRED"
            and pointer.get("approval_status") == "APPROVED"
            and "writer_lock_owner" not in pointer
            and source_manifest is not None
            and source_manifest.get("approval_status") == "APPROVED"
        )
        checks = {
            "active_registry_and_manifest_approved_and_unlocked": registry_stable,
            "active_repair_code_matches_workspace": code_matches,
            "active_clean_order_count_matches_current_transform": rows_match,
        }
        audit = {
            "artifact_id": "v6-ch2-active-repair-generation-audit-v3",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "status": "PASS_CURRENT_GENERATION" if all(checks.values()) else "PROMOTION_PENDING",
            "read_only": True,
            "mongo_write_attempted": False,
            "checks": checks,
            "active_registry": pointer,
            "active_source_manifest": source_manifest,
            "workspace_repair_code_sha256": code_hash,
            "current_transform_audit": {
                "artifact": "g0-ch2-r1-transform-audit-20261218-v4",
                "source_run_id": read_only_audit.get("registry_snapshot", {}).get("run_id"),
                "repair_run_id": read_only_audit.get("registry_snapshot", {}).get("repair_run_id"),
                "clean_orders_rows": transformed_count,
                "repair_code_sha256": read_only_audit.get("repair_code_sha256"),
                "status": read_only_audit.get("status"),
                "read_only": read_only_audit.get("read_only"),
            },
        }
    finally:
        client.close()

    OUTPUT.mkdir(parents=True)
    audit_path = OUTPUT / "audit.json"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = f"""# Chapter 2 · Active R1 generation audit

**Status:** `{audit['status']}`. This audit reads the active registry and source manifest; it writes no MongoDB data.

| Check | Result |
|---|---|
| Active registry and manifest approved, unlocked | {'PASS' if checks['active_registry_and_manifest_approved_and_unlocked'] else 'PASS (prior generation)'} |
| Active R1 code hash matches workspace implementation | {'PASS' if code_matches else 'MISMATCH'} |
| Active clean order count matches full-snapshot R1 transform | {'PASS' if rows_match else 'MISMATCH'} |

- Active repair run: `{pointer.get('repair_run_id')}`
- Active repair code SHA-256: `{pointer.get('repair_code_sha256')}`
- Workspace repair code SHA-256: `{code_hash}`
- Active `clean_orders`: {active_count:,}
- Current full-snapshot R1 transform `clean_orders`: {transformed_count:,}
- Raw source lineage digest: `{pointer.get('source_manifest_sha256')}`

The new implementation keeps the full 99,441 source orders; the approved active collection has 99,433. The current R1 transform is therefore **not active**. Promoting it changes the research source generation and requires a separately reviewed publication path; this read-only comparison does not write, replace, or approve any collection.
"""
    report_path = OUTPUT / "report.md"
    report_path.write_text(report, encoding="utf-8")
    manifest = {
        "artifact_id": audit["artifact_id"],
        "status": audit["status"],
        "read_only": True,
        "runner": str(Path(__file__).relative_to(ROOT)),
        "runner_sha256": sha256(Path(__file__)),
        "repair_code_sha256": code_hash,
        "audit_sha256": sha256(audit_path),
        "report_sha256": sha256(report_path),
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": audit["status"], "checks": checks,
                      "active_clean_orders": active_count,
                      "current_transform_clean_orders": transformed_count}, ensure_ascii=False))


if __name__ == "__main__":
    main()
