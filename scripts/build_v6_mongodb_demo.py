"""Run a read-only, privacy-preserving MongoDB demonstration for V6."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "artifacts/v6/research" / f"mongodb-demo-run-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
EXPECTED_USER = "analytics_service"
DATABASE = "olist"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if not line or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip("\"'")
    return env


def walk(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def explain_stats(database, collection: str, pipeline: list[dict[str, Any]]) -> dict[str, Any]:
    reply = database.command({
        "explain": {"aggregate": collection, "pipeline": pipeline, "cursor": {}},
        "verbosity": "executionStats",
    })
    nodes = list(walk(reply))
    execution = [node["executionStats"] for node in nodes if isinstance(node.get("executionStats"), dict)]
    plans = [node for node in nodes if "stage" in node and ("indexName" in node or node.get("stage") == "COLLSCAN")]
    totals = execution[0] if execution else {}
    return {
        "execution_time_millis": totals.get("executionTimeMillis"),
        "execution_stage_n_returned": totals.get("nReturned"),
        "total_docs_examined": totals.get("totalDocsExamined"),
        "total_keys_examined": totals.get("totalKeysExamined"),
        "plan_stages": sorted({str(node.get("stage")) for node in plans}),
        "indexes_used": sorted({str(node.get("indexName")) for node in plans if node.get("indexName")}),
        "raw_explain_sha256": hashlib.sha256(json.dumps(reply, default=str, sort_keys=True).encode()).hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    if output.exists():
        raise FileExistsError(f"Output already exists; choose a new output directory: {output}")

    env = load_env()
    uri = env.get("MONGO_URI")
    if not uri:
        raise RuntimeError("MONGO_URI is not configured. Configure the scoped Olist analytics reader first.")
    if env.get("MONGO_DATABASE", DATABASE) != DATABASE:
        raise RuntimeError("This demo is pinned to the Olist research database.")

    client = MongoClient(uri, serverSelectionTimeoutMS=5_000, connectTimeoutMS=5_000)
    try:
        client.admin.command("ping")
        identity = client.admin.command("connectionStatus", showPrivileges=False)["authInfo"].get("authenticatedUsers", [])
        if not any(user.get("user") == EXPECTED_USER and user.get("db") == DATABASE for user in identity):
            raise PermissionError("Mongo demo requires the scoped analytics_service identity on database olist.")
        database = client[DATABASE]
        registry = database["source_manifest_registry"].find_one({"_id": "olist"}, {
            "status": 1, "scope": 1, "stage_status": 1, "approval_status": 1,
            "run_id": 1, "data_version": 1, "source_manifest_sha256": 1,
            "repair_run_id": 1, "writer_lock_owner": 1,
        })
        if not registry or registry.get("status") != "READY" or registry.get("approval_status") != "APPROVED":
            raise RuntimeError("Olist source registry is not READY/APPROVED; refusing to run the demo.")
        if registry.get("writer_lock_owner"):
            raise RuntimeError("Olist registry has an active writer lock; refusing to run the demo.")

        queries: list[dict[str, Any]] = [
            {
                "id": "M1",
                "collection": "clean_orders",
                "purpose": "Count delivered orders by buyer state for a fixed purchase-date interval.",
                "pipeline": [
                    {"$match": {
                        "order_status": "delivered",
                        "timestamps.purchase": {
                            "$gte": datetime(2018, 6, 1, tzinfo=timezone.utc),
                            "$lt": datetime(2018, 8, 1, tzinfo=timezone.utc),
                        },
                    }},
                    {"$group": {"_id": "$customer.state", "order_count": {"$sum": 1}}},
                    {"$sort": {"order_count": -1, "_id": 1}},
                    {"$limit": 5},
                ],
            },
            {
                "id": "M2",
                "collection": "clean_sellers",
                "purpose": "Count seller records by city in São Paulo state.",
                "pipeline": [
                    {"$match": {"state": "SP"}},
                    {"$group": {"_id": "$city", "seller_count": {"$sum": 1}}},
                    {"$sort": {"seller_count": -1, "_id": 1}},
                    {"$limit": 5},
                ],
            },
            {
                "id": "M3",
                "collection": "clean_geo_zip",
                "purpose": "Count ZIP centroid records within 100 km of São Paulo using the 2dsphere index.",
                "pipeline": [
                    {"$geoNear": {
                        "near": {"type": "Point", "coordinates": [-46.6333, -23.5505]},
                        "key": "location",
                        "distanceField": "distance_m",
                        "maxDistance": 100_000,
                        "spherical": True,
                    }},
                    {"$count": "zip_centroid_count"},
                ],
            },
        ]

        results = []
        for query in queries:
            collection = database[query["collection"]]
            rows = list(collection.aggregate(query["pipeline"], allowDiskUse=True, maxTimeMS=20_000))
            safe_rows = [{key: value for key, value in row.items()} for row in rows]
            results.append({
                **query,
                "result": safe_rows,
                "output_rows": len(safe_rows),
                "explain": explain_stats(database, query["collection"], query["pipeline"]),
            })

        indexes = {
            "clean_orders": list(database["clean_orders"].index_information().keys()),
            "clean_sellers": list(database["clean_sellers"].index_information().keys()),
            "clean_geo_zip": list(database["clean_geo_zip"].index_information().keys()),
        }
        registry_after = database["source_manifest_registry"].find_one({"_id": "olist"}, {
            "status": 1, "scope": 1, "stage_status": 1, "approval_status": 1,
            "run_id": 1, "data_version": 1, "source_manifest_sha256": 1,
            "repair_run_id": 1, "writer_lock_owner": 1,
        })
        if not registry_after or any(registry_after.get(key) != registry.get(key) for key in (
            "status", "scope", "stage_status", "approval_status", "run_id", "data_version",
            "source_manifest_sha256", "repair_run_id", "writer_lock_owner",
        )) or registry_after.get("writer_lock_owner"):
            raise RuntimeError("Olist registry changed or became locked during the read-only demo.")
    finally:
        client.close()

    output.mkdir(parents=True)
    metadata = {
        "artifact_id": "v6-mongodb-readonly-demo-v1",
        "status": "PASS_READ_ONLY_DEMO",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "database": DATABASE,
        "authenticated_user": EXPECTED_USER,
        "read_only": True,
        "mongo_write_attempted": False,
        "registry": {key: registry.get(key) for key in (
            "status", "scope", "stage_status", "approval_status", "run_id", "data_version",
            "source_manifest_sha256", "repair_run_id",
        )},
        "query_count": len(results),
        "queries": results,
        "indexes": indexes,
        "limits": [
            "Purchase timestamps are interpreted as stored calendar values; this demo does not attest a source timezone.",
            "The outputs are aggregates only; no order/customer/seller identifiers or addresses are emitted.",
            "Explain timing is one local observation, not a benchmark or production SLA.",
        ],
        "runner": str(Path(__file__).relative_to(ROOT)),
        "runner_sha256": sha256(Path(__file__)),
    }
    result_path = output / "mongo_queries.json"
    result_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    rows = []
    for query in results:
        explain = query["explain"]
        rows.append(
            f"| {query['id']} | `{query['collection']}` | {query['purpose']} | {query['output_rows']} | "
            f"{', '.join(explain['indexes_used']) or 'not reported'} | {explain['total_docs_examined']} | "
            f"{explain['total_keys_examined']} | {explain['execution_time_millis']} |"
        )
    report = f"""# MongoDB query demo — approved Olist snapshot

**Status:** `PASS_READ_ONLY_DEMO`<br>
**Identity:** `{EXPECTED_USER}` on `{DATABASE}`<br>
**Lineage:** repair `{registry.get('repair_run_id')}`, data version `{registry.get('data_version')}`, source digest `{registry.get('source_manifest_sha256')}`<br>
**Writes:** none attempted

## Demonstration queries

| ID | Collection | Purpose | Result rows | Index reported by explain | Docs examined | Keys examined | One-run execution ms |
|---|---|---|---:|---|---:|---:|---:|
{chr(10).join(rows)}

M1 groups delivered orders by buyer state within a fixed purchase-date interval. M2 filters sellers to state SP and groups by city. M3 uses `$geoNear` on the `location` field and counts ZIP-centroid records within 100 km of São Paulo. Results are aggregate-only. Full pipelines, sample result rows, observed `executionStats`, and query-plan hashes are in [`mongo_queries.json`](mongo_queries.json).

## Notes

- The runner checks the authenticated principal and requires an approved, unlocked Olist registry before reading.
- M1 uses stored calendar timestamps. It makes no claim about source timezone.
- Explain timings are a single local observation, not performance evidence or SLA. An explain plan can vary with MongoDB version/data statistics; inspect `indexes_used`, keys/documents examined and `plan_stages` together.
- No order/seller/customer IDs, ZIP prefixes or result coordinates are emitted. M3 stores only the public São Paulo reference point in its query pipeline.
"""
    report_path = output / "report.md"
    report_path.write_text(report, encoding="utf-8")
    manifest = {
        "artifact_id": metadata["artifact_id"],
        "status": "PASS_READ_ONLY_DEMO",
        "read_only": True,
        "runner_sha256": metadata["runner_sha256"],
        "mongo_queries_sha256": sha256(result_path),
        "report_sha256": sha256(report_path),
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": metadata["status"], "query_count": len(results),
        "repair_run_id": registry.get("repair_run_id"), "output": str(output.relative_to(ROOT)),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
