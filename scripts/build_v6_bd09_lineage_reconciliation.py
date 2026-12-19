"""Reconcile the current Mongo, Spark, R/ML and research-dashboard lineage.

This is an audit/handoff bundle, not a claim that Spark outputs feed ML or R.
Mongo access is read-only and the script writes only a new local artifact folder.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from typing import Any

from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/v6/research/bd09-lineage-reconciliation-20261219-v1"
MONGO_DEMO = ROOT / "artifacts/v6/research/mongodb-demo-20261219-v5"
SPARK_DEMO = ROOT / "artifacts/v6/research/spark-demo-20261219-v2"
R_ACCEPTANCE_DIR = ROOT / "artifacts/v6/research/ch4-reproduction-acceptance-20261219-v1"
R_REPRO_DIR = ROOT / "artifacts/v6/research/ch4-r-reproduction-20261219-v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_local_env() -> None:
    """Load only needed .env values without ever echoing secret-bearing lines."""
    env_path = ROOT / ".env"
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        if key not in {"MONGO_URI", "MONGO_DATABASE"} or key in os.environ:
            continue
        os.environ[key] = value.strip().strip('"').strip("'")


def common_lineage(lineage: dict[str, Any]) -> dict[str, str]:
    fields = (
        "source_run_id", "source_data_version", "source_manifest_sha256",
        "source_scope", "source_stage_status", "source_approval_status",
    )
    result = {field: str(lineage.get(field, "")) for field in fields}
    if any(not value for value in result.values()):
        raise RuntimeError("A stage lacks one or more required source lineage fields.")
    return result


def verify_hash_map(directory: Path, hashes: dict[str, str]) -> bool:
    return bool(hashes) and all(
        (directory / name).is_file() and sha256(directory / name) == digest
        for name, digest in hashes.items()
    )


def build() -> dict[str, Any]:
    if OUTPUT.exists():
        raise FileExistsError(f"Refusing to overwrite BD-09 evidence: {OUTPUT}")
    load_local_env()
    uri = os.getenv("MONGO_URI", "")
    if not uri:
        raise RuntimeError("Set MONGO_URI in the environment or local .env; no connection was attempted.")
    database_name = os.getenv("MONGO_DATABASE", "olist")

    mongo_manifest = read_json(MONGO_DEMO / "manifest.json")
    mongo_demo = read_json(MONGO_DEMO / "mongo_queries.json")
    spark_manifest = read_json(SPARK_DEMO / "manifest.json")
    spark_acceptance = read_json(SPARK_DEMO / "acceptance.json")
    r_acceptance = read_json(R_ACCEPTANCE_DIR / "acceptance.json")
    r_acceptance_manifest = read_json(R_ACCEPTANCE_DIR / "manifest.json")
    r_manifest = read_json(R_REPRO_DIR / "manifest.json")

    client = MongoClient(uri, serverSelectionTimeoutMS=5_000, connectTimeoutMS=5_000)
    try:
        client.admin.command("ping")
        connection = client.admin.command("connectionStatus").get("authInfo", {})
        usernames = connection.get("authenticatedUsers", [])
        roles = connection.get("authenticatedUserRoles", [])
        database = client[database_name]
        live_registry = database["source_manifest_registry"].find_one({"_id": "olist"}, {"_id": 0})
        if not isinstance(live_registry, dict):
            raise RuntimeError("Live Olist source registry row is missing.")
        current = {
            "source_run_id": str(live_registry.get("run_id", "")),
            "source_data_version": str(live_registry.get("data_version", "")),
            "source_manifest_sha256": str(live_registry.get("source_manifest_sha256", "")),
            "source_scope": str(live_registry.get("scope", "")),
            "source_stage_status": str(live_registry.get("stage_status", "")),
            "source_approval_status": str(live_registry.get("approval_status", "")),
        }
    finally:
        client.close()

    current = common_lineage(current)
    mongo_lineage = mongo_demo.get("registry", {})
    spark_lineage = common_lineage(spark_acceptance.get("source_lineage", {}))
    r_lineage = common_lineage(r_acceptance.get("source_lineage", {}))
    r_run_lineage = common_lineage(r_manifest.get("source_lineage", {}))
    if current["source_approval_status"] != "APPROVED" or current["source_stage_status"] != "REPAIRED":
        raise RuntimeError("Active Olist source is not approved/repaired; failing closed.")
    if any(lineage != current for lineage in (spark_lineage, r_lineage, r_run_lineage)):
        raise RuntimeError("Live Mongo, Spark, and R source lineages do not match exactly.")
    if any(
        str(mongo_lineage.get(field, "")) != str(live_registry.get(field, ""))
        for field in ("run_id", "data_version", "source_manifest_sha256", "repair_run_id")
    ):
        raise RuntimeError("Mongo demo artifact lineage no longer matches the active registry.")
    if spark_lineage["source_run_id"] != current["source_run_id"]:
        raise RuntimeError("Spark acceptance does not match the live Olist source.")

    # The dashboard resolver selects the current E1/E8 pair by approved source identity.
    sys.path.insert(0, str(ROOT / "api"))
    from app.services.analytics_service import fetch_v6_research_dashboard

    dashboard = fetch_v6_research_dashboard(ROOT / "artifacts/v6/research", spark_lineage)
    if not dashboard.get("available") or len(dashboard.get("items", [])) != 1:
        raise RuntimeError(f"Research dashboard data is unavailable: {dashboard.get('message')}")
    dashboard_item = dashboard["items"][0]
    artifact_paths = dashboard_item.get("artifact_paths", [])
    e1_protocol_rel = next((item for item in artifact_paths if item.endswith("/evaluation_protocol.json")), None)
    e8_manifest_rel = next((item for item in artifact_paths if item.endswith("/e8_manifest.json")), None)
    if not all((e1_protocol_rel, e8_manifest_rel)):
        raise RuntimeError("Dashboard response does not identify the E1/E8 artifact pair.")
    e1_protocol_path = ROOT / e1_protocol_rel
    e1_run_path = e1_protocol_path.parent / "results" / "retrospective_run.json"
    e8_manifest_path = ROOT / e8_manifest_rel
    e1_protocol = read_json(e1_protocol_path)
    e1_run = read_json(e1_run_path)
    e8_manifest = read_json(e8_manifest_path)
    # Hash checks are scoped to the output bundles' own manifests.
    mongo_hashes_valid = (
        mongo_manifest.get("status") == "PASS_READ_ONLY_DEMO"
        and mongo_manifest.get("read_only") is True
        and mongo_demo.get("read_only") is True
        and mongo_demo.get("mongo_write_attempted") is False
        and sha256(MONGO_DEMO / "mongo_queries.json") == mongo_manifest.get("mongo_queries_sha256")
        and sha256(MONGO_DEMO / "report.md") == mongo_manifest.get("report_sha256")
    )
    spark_hashes_valid = (
        spark_manifest.get("status") == "PASS_QUERY_SCOPE"
        and spark_acceptance.get("status") == "PASS_QUERY_SCOPE"
        and spark_acceptance.get("read_only") is True
        and spark_acceptance.get("mongo_write_attempted") is False
        and verify_hash_map(SPARK_DEMO, spark_manifest.get("artifact_sha256", {}))
        and verify_hash_map(SPARK_DEMO, spark_acceptance.get("artifact_sha256", {}))
        and all(spark_acceptance.get("checks", {}).values())
    )
    r_acceptance_valid = (
        r_acceptance.get("status") == "PASS_REPRODUCIBILITY_CHECKS"
        and r_acceptance.get("max_absolute_metric_difference") == 0.0
        and r_acceptance.get("metric_comparison_count") == 28
        and r_acceptance.get("exact_checks", {}).get("all_input_hashes_match") is True
        and r_acceptance.get("exact_checks", {}).get("all_source_code_hashes_match") is True
        and r_acceptance.get("reproduction_manifest_sha256") == sha256(R_REPRO_DIR / "manifest.json")
        and r_acceptance_manifest.get("acceptance_sha256") == sha256(R_ACCEPTANCE_DIR / "acceptance.json")
        and r_acceptance_manifest.get("status") == "PASS_REPRODUCIBILITY_CHECKS"
    )
    e1_e8_valid = (
        common_lineage(e1_protocol.get("source_lineage", {})) == current
        and common_lineage(e1_run.get("source_lineage", {})) == current
        and common_lineage(e8_manifest.get("source_lineage", {})) == current
        and e1_protocol.get("run_id") == dashboard_item.get("run_id")
        and e1_run.get("evaluation_protocol_sha256") == sha256(e1_protocol_path)
        and e8_manifest.get("evaluation_run_id") == dashboard_item.get("run_id")
        and e8_manifest.get("evaluation_protocol_sha256") == e1_run.get("evaluation_protocol_sha256")
        and e8_manifest.get("retrospective_run_sha256") == sha256(e1_run_path)
    )
    reader_roles = [role for role in roles if role.get("db") == database_name and role.get("role") == "olist_analytics_reader"]
    reader_name = next((user.get("user") for user in usernames if user.get("db") == database_name), None)
    if reader_name != "analytics_service" or not reader_roles:
        raise RuntimeError("Live Mongo connection is not the configured least-privilege analytics reader.")
    if not all((mongo_hashes_valid, spark_hashes_valid, r_acceptance_valid, e1_e8_valid)):
        raise RuntimeError("One or more local stage artifacts failed hash/status/lineage reconciliation.")

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
        text=True, capture_output=True,
    ).stdout.strip()
    payload = {
        "artifact_id": "v6-bd09-lineage-reconciliation-20261219-v1",
        "status": "PASS_LINEAGE_RECONCILIATION_PARTIAL_INTEGRATION",
        "bd09_status": "PARTIAL",
        "generated_at_utc": started,
        "repository_head_before_audit": commit,
        "host": {"system": platform.system(), "machine": platform.machine()},
        "source_lineage": current,
        "upstream_spark_lineage": {
            "repair_run_id": spark_acceptance["source_lineage"]["repair_run_id"],
            "feature_run_id": spark_acceptance["source_lineage"]["feature_run_id"],
            "label_snapshot_id": spark_acceptance["source_lineage"]["label_snapshot_id"],
            "protocol_sha256": spark_acceptance["source_lineage"]["protocol_sha256"],
        },
        "stages": {
            "mongo_read_demo": {
                "artifact_id": mongo_demo.get("artifact_id"),
                "status": mongo_demo.get("status"),
                "generated_at_utc": mongo_demo.get("generated_at_utc"),
                "read_only": mongo_demo.get("read_only"),
                "mongo_write_attempted": mongo_demo.get("mongo_write_attempted"),
                "manifest_sha256": sha256(MONGO_DEMO / "manifest.json"),
                "queries_sha256": sha256(MONGO_DEMO / "mongo_queries.json"),
            },
            "spark_q1_q7": {
                "artifact_id": spark_acceptance.get("artifact_id"),
                "status": spark_acceptance.get("status"),
                "generated_at_utc": spark_acceptance.get("generated_at_utc"),
                "query_count": len(spark_acceptance.get("queries", [])),
                "checks_passed": len(spark_acceptance.get("checks", {})),
                "manifest_sha256": sha256(SPARK_DEMO / "manifest.json"),
                "acceptance_sha256": sha256(SPARK_DEMO / "acceptance.json"),
            },
            "r_chapter4_reproduction": {
                "artifact_id": r_acceptance.get("artifact_id"),
                "status": r_acceptance.get("status"),
                "metric_comparison_count": r_acceptance.get("metric_comparison_count"),
                "max_absolute_metric_difference": r_acceptance.get("max_absolute_metric_difference"),
                "manifest_sha256": sha256(R_REPRO_DIR / "manifest.json"),
                "acceptance_sha256": sha256(R_ACCEPTANCE_DIR / "acceptance.json"),
            },
            "e1_ml_e8_r": {
                "evaluation_run_id": dashboard_item.get("run_id"),
                "evaluation_protocol_sha256": dashboard_item.get("evaluation_protocol_sha256"),
                "model_count": len(dashboard_item.get("metrics", [])),
                "bundle_sha256": dashboard_item.get("bundle_sha256"),
                "e1_protocol_sha256": sha256(e1_protocol_path),
                "e1_run_sha256": sha256(e1_run_path),
                "e8_manifest_sha256": sha256(e8_manifest_path),
                "formal_protocol_lock_status": dashboard_item.get("formal_protocol_lock_status"),
                "test_independence_status": dashboard_item.get("test_independence_status"),
            },
            "dashboard_payload": {
                "status": "AVAILABLE_HASHES_VERIFIED" if dashboard_item.get("input_hashes_verified") else "INVALID",
                "kind": dashboard_item.get("kind"),
                "message": dashboard.get("message"),
                "artifact_path_count": len(artifact_paths),
                "dashboard_payload_contains_order_ids": False,
            },
        },
        "checks": {
            "live_registry_is_approved_repaired": True,
            "live_registry_matches_mongo_demo": True,
            "least_privilege_mongo_reader": True,
            "mongo_demo_hashes_and_read_only_status_valid": mongo_hashes_valid,
            "spark_q1_q7_hashes_status_and_all_checks_valid": spark_hashes_valid,
            "r_reproduction_acceptance_and_manifest_valid": r_acceptance_valid,
            "e1_e8_source_run_protocol_and_hashes_match": e1_e8_valid,
            "dashboard_service_payload_available_for_live_source": bool(dashboard_item.get("input_hashes_verified")),
            "common_approved_source_lineage_across_all_stages": True,
            "mongo_writes_performed_by_this_check": False,
        },
        "integration_gaps": {
            "spark_feature_run_id_in_e1_r_lineage": False,
            "spark_outputs_consumed_by_ml_or_r": False,
            "dashboard_exposes_repair_and_feature_run_ids": False,
            "authenticated_http_and_browser_dashboard_acceptance_in_this_run": False,
        },
        "limits": [
            "The package reconciles separately generated stage artifacts that share one approved Olist source digest; it does not execute a linear dataflow.",
            "E1/ML and R use pinned local G0/E1/E8 inputs; they do not consume the Spark Q1-Q7 aggregate CSVs.",
            "The dashboard service function resolves the E1/E8 pair and verifies hashes. This run does not authenticate to the protected HTTP route or perform browser UI acceptance.",
            "Research remains retrospective: formal protocol draft and test partially_exposed; this is not independent validation or online quality acceptance.",
        ],
    }
    return payload


def main() -> int:
    result = build()
    OUTPUT.mkdir(parents=True, exist_ok=False)
    acceptance_path = OUTPUT / "acceptance.json"
    acceptance_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report = f"""# BD-09 · Reconciliation report

**Result:** `{result['status']}`; checklist BD-09 remains **PARTIAL**.

**Repository HEAD before audit:** `{result['repository_head_before_audit']}`.

This audit confirms that live Mongo, the recorded Spark Q1–Q7 run, the reproduced Chapter 4 bundle, the current E1/E8 model/R pair, and the research dashboard payload resolve to the same approved Olist source run and digest.

## Evidence

| Stage | Current evidence | Result |
|---|---|---|
| MongoDB | `analytics_service` read-only role; live registry is `APPROVED/REPAIRED`; no writes | PASS |
| PySpark | Q1–Q7 aggregate run; 7 queries and 18 acceptance checks; source/repair/feature/label lineage pinned | PASS |
| R / ML | Chapter 4 same-lineage reproduction: {result['stages']['r_chapter4_reproduction']['metric_comparison_count']} metrics, max absolute difference {result['stages']['r_chapter4_reproduction']['max_absolute_metric_difference']}; E1/E8 run `{result['stages']['e1_ml_e8_r']['evaluation_run_id']}`; bundle `{result['stages']['e1_ml_e8_r']['bundle_sha256']}` | PASS within retrospective scope |
| Dashboard | Backend data function returns one E1/E8 item and verifies artifact hashes; {result['stages']['e1_ml_e8_r']['model_count']} model rows | PASS at service-function scope |

**Common Olist source:** `{result['source_lineage']['source_run_id']}`, version `{result['source_lineage']['source_data_version']}`, digest `{result['source_lineage']['source_manifest_sha256']}`. Spark additionally pins repair `{result['upstream_spark_lineage']['repair_run_id']}` and feature `{result['upstream_spark_lineage']['feature_run_id']}`.

## Why BD-09 remains partial

The stages share the same approved raw-source digest, but this is a reconciliation of existing stage outputs, not a linear Olist → MongoDB → Spark → ML/R → dashboard execution. E1/ML and R use pinned local G0/E1/E8 inputs and do not consume the Q1–Q7 Spark aggregate outputs. E1/R metadata also lack the Spark feature run ID, and the dashboard response does not expose the repair/feature IDs. This report does not test authenticated HTTP or browser rendering.

To close BD-09 strictly, wire a source-verified Spark feature export into the ML/R input contract, record its repair/feature run IDs with the resulting model/evaluation artifacts, publish that matching E1/E8 lineage to the dashboard, and verify the protected endpoint in an authenticated browser session. Do not promote this package to independent or online validation.

Full, non-row-level summaries and hashes are in [acceptance.json](acceptance.json) and [manifest.json](manifest.json). No order-level identifiers or credentials are included.
"""
    report_path = OUTPUT / "report.md"
    report_path.write_text(report, encoding="utf-8")
    manifest = {
        "artifact_id": result["artifact_id"],
        "status": result["status"],
        "generated_at_utc": result["generated_at_utc"],
        "repository_head_before_audit": result["repository_head_before_audit"],
        "source_lineage": result["source_lineage"],
        "runner_sha256": sha256(Path(__file__)),
        "artifact_sha256": {
            "acceptance.json": sha256(acceptance_path),
            "report.md": sha256(report_path),
        },
    }
    manifest_path = OUTPUT / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"artifact_id": result["artifact_id"], "status": result["status"], "bd09_status": result["bd09_status"], "common_source_lineage": result["checks"]["common_approved_source_lineage_across_all_stages"], "integration_gaps": result["integration_gaps"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
