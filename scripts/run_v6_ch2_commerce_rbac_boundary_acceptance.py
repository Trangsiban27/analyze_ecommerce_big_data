#!/usr/bin/env python3
"""Read-only live Mongo role and Commerce/Olist boundary acceptance."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROJECT = "olist-mvp-acceptance-order-webhook-20261218"
CONTRACTS = (
    ("catalog", "commerce_catalog", "catalog_listings", "catalog_service_runtime", "commerce_orders", "orders"),
    ("customer", "commerce_customers", "accounts", "customer_service_runtime", "commerce_orders", "orders"),
    ("order", "commerce_orders", "orders", "order_service_runtime", "commerce_payments", "payments"),
    ("payment", "commerce_payments", "payments", "payment_service_runtime", "commerce_orders", "orders"),
)


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def t33_pass_report() -> Path:
    candidates = sorted(
        (ROOT / "artifacts/v6/commerce/t33-webhook-replay-runs").glob("*/test_report_v1.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for path in candidates:
        try:
            if json.loads(path.read_text(encoding="utf-8")).get("result") == "PASS":
                return path
        except (OSError, ValueError):
            continue
    raise RuntimeError("No passing live T33 webhook replay report exists.")


def compose_exec(project: str, service: str, code: str) -> dict:
    command = [
        "docker", "compose", "--env-file", str(ROOT / ".env.commerce"),
        "-p", project, "-f", str(ROOT / "compose.commerce.yml"),
        "exec", "-T", service, "python", "-c", code,
    ]
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=35)
    if result.returncode:
        raise RuntimeError(f"Read-only role check failed for {service}; exit={result.returncode}.")
    try:
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError) as exc:
        raise RuntimeError(f"Role check returned no machine-readable result for {service}.") from exc


def check_commerce_principal(project: str, contract: tuple[str, ...]) -> dict:
    service, database, allowed_collection, role_name, denied_database, denied_collection = contract
    code = f'''import json, os
from pymongo import MongoClient
from pymongo.errors import OperationFailure
c = MongoClient(os.environ["MONGO_URI"], serverSelectionTimeoutMS=5000, connectTimeoutMS=5000)
try:
    auth = c.admin.command("connectionStatus", showPrivileges=True)["authInfo"]
    users = auth.get("authenticatedUsers", [])
    roles = auth.get("authenticatedUserRoles", [])
    privileges = auth.get("authenticatedUserPrivileges", [])
    assert len(users) == 1 and users[0]["db"] == {database!r}
    assert roles == [{{"role": {role_name!r}, "db": {database!r}}}], roles
    assert privileges and all(p.get("resource", {{}}).get("db") == {database!r} for p in privileges), privileges
    assert not any(p.get("resource", {{}}).get("collection") == "" for p in privileges), privileges
    c[{database!r}][{allowed_collection!r}].find_one({{}}, {{"_id": 1}})
    denied = False
    try:
        c[{denied_database!r}][{denied_collection!r}].find_one({{}}, {{"_id": 1}})
    except OperationFailure as exc:
        denied = exc.code == 13
    assert denied, "cross-scope read was not denied"
    print(json.dumps({{"service": {service!r}, "principal": users[0]["user"], "role": roles[0]["role"], "db_scope": {database!r}, "cross_scope_read_denied": True}}))
finally:
    c.close()
'''
    return compose_exec(project, service, code)


def check_olist_boundary(project: str, runtime_order_id: str, expected_snapshot_id: str) -> dict:
    # The Commerce analytics container is the deployed integration point: its URI
    # targets the separate Olist Mongo and its user is read-only.
    code = f'''import json, os
from pymongo import MongoClient
from pymongo.errors import OperationFailure
c = MongoClient(os.environ["MONGO_URI"], serverSelectionTimeoutMS=5000, connectTimeoutMS=5000)
try:
    auth = c.admin.command("connectionStatus", showPrivileges=True)["authInfo"]
    users = auth.get("authenticatedUsers", [])
    roles = auth.get("authenticatedUserRoles", [])
    privileges = auth.get("authenticatedUserPrivileges", [])
    assert users == [{{"user": "analytics_service", "db": "olist"}}], users
    assert roles == [{{"role": "olist_analytics_reader", "db": "olist"}}], roles
    assert not any(set(p.get("actions", [])) & {{"insert", "update", "remove", "dropCollection", "createIndex", "createCollection"}} for p in privileges), privileges
    marker = c["olist"]["v6_quality_reports"].find_one({{"snapshot_id": {expected_snapshot_id!r}, "status": "COMPLETE"}}, {{"_id": 0, "snapshot_id": 1}})
    assert marker and marker.get("snapshot_id") == {expected_snapshot_id!r}
    label_count = c["olist"]["v6_labels"].count_documents({{"snapshot_id": {expected_snapshot_id!r}, "order_id": {runtime_order_id!r}}})
    split_count = c["olist"]["v6_split_membership"].count_documents({{"snapshot_id": {expected_snapshot_id!r}, "order_id": {runtime_order_id!r}}})
    raw_count = c["olist"]["orders"].count_documents({{"order_id": {runtime_order_id!r}}})
    assert label_count == split_count == raw_count == 0, (label_count, split_count, raw_count)
    print(json.dumps({{"service": "analytics-api", "principal": users[0]["user"], "role": roles[0]["role"], "scope": "separate Olist Mongo, read-only", "complete_snapshot_visible": True, "commerce_order_absent_from_olist_raw_labels_splits": True, "match_counts": {{"raw_orders": raw_count, "labels": label_count, "split_membership": split_count}}}}))
finally:
    c.close()
'''
    return compose_exec(project, "analytics-api", code)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=DEFAULT_PROJECT)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts/v6/commerce/g0-ch2-commerce-rbac-boundary-20261218-v1")
    args = parser.parse_args()
    if args.output_dir.exists():
        parser.error(f"Refusing to overwrite evidence: {args.output_dir}")

    webhook_path = t33_pass_report()
    webhook = json.loads(webhook_path.read_text(encoding="utf-8"))
    runtime_order_id = webhook["fixture"]["order_id"]
    source_path = ROOT / "artifacts/v6/research/g0-v6-label-split-mongo-publish-20261218-v1/publication.json"
    publication = json.loads(source_path.read_text(encoding="utf-8"))
    snapshot_id = publication["snapshot_id"]

    commerce_principals = [check_commerce_principal(args.project, contract) for contract in CONTRACTS]
    boundary = check_olist_boundary(args.project, runtime_order_id, snapshot_id)
    result = {
        "artifact_id": "v6-ch2-commerce-rbac-boundary-acceptance-v1",
        "status": "PASS",
        "read_only": True,
        "commerce_project": args.project,
        "checks": {
            "four_commerce_service_principals_confined_to_own_database": "PASS",
            "cross_database_reads_denied": "PASS",
            "analytics_api_uses_read_only_olist_principal": "PASS",
            "complete_research_snapshot_readable": "PASS",
            "live_commerce_order_absent_from_olist_raw_labels_and_splits": "PASS",
        },
        "commerce_principals": commerce_principals,
        "source_boundary": {
            **boundary,
            "commerce_order_sha256": hashlib.sha256(runtime_order_id.encode()).hexdigest(),
            "snapshot_id": snapshot_id,
        },
        "evidence_inputs": {
            "t33_webhook_replay_report": webhook_path.relative_to(ROOT).as_posix(),
            "t33_webhook_replay_report_sha256": sha_file(webhook_path),
            "label_split_publication": source_path.relative_to(ROOT).as_posix(),
            "label_split_publication_sha256": sha_file(source_path),
        },
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    args.output_dir.mkdir(parents=True)
    report_path = args.output_dir / "acceptance.json"
    report_path.write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {
        "artifact_id": result["artifact_id"],
        "status": result["status"],
        "read_only": True,
        "runner": str(Path(__file__).relative_to(ROOT)),
        "runner_sha256": sha_file(Path(__file__)),
        "artifact_sha256": {"acceptance.json": sha_file(report_path)},
        "evidence_inputs": result["evidence_inputs"],
    }
    (args.output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "checks": result["checks"], "services_checked": len(commerce_principals)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
