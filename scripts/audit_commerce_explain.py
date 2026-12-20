#!/usr/bin/env python3
"""Capture read-only MongoDB executionStats for Commerce list workloads.

The script issues only explain, count, and find commands. It never creates
indexes or writes MongoDB data. URIs are accepted from environment variables
or CLI arguments and are never copied to the artifact or printed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

try:
    from bson.son import SON
    from pymongo import MongoClient
except ImportError as exc:  # pragma: no cover - exercised only without project deps
    print(f"Missing dependency: {type(exc).__name__}; install project requirements.", file=sys.stderr)
    raise SystemExit(2)


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "artifacts/v6/commerce/g0-commerce-explain-v1/execution_stats.json"
DEEP_OFFSET_TARGET = 1200
PAGE_SIZE = 24
TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def stages_and_indexes(node: Any) -> tuple[list[str], list[str]]:
    stages: set[str] = set()
    indexes: set[str] = set()

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            stage = value.get("stage")
            if isinstance(stage, str):
                stages.add(stage)
            index = value.get("indexName")
            if isinstance(index, str):
                indexes.add(index)
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(node)
    return sorted(stages), sorted(indexes)


def explain_find(
    database: Any,
    collection: str,
    case_id: str,
    query: dict[str, Any],
    sort: list[tuple[str, int]],
    skip: int,
    limit: int,
    filter_fields: list[str],
    pagination: str,
) -> dict[str, Any]:
    command = SON([
        ("find", collection),
        ("filter", query),
        ("sort", SON(sort)),
        ("skip", skip),
        ("limit", limit),
    ])
    try:
        result = database.command("explain", command, verbosity="executionStats")
        stats = result.get("executionStats", {})
        planner = result.get("queryPlanner", {})
        winning_plan = planner.get("winningPlan", {})
        stages, indexes = stages_and_indexes(winning_plan)
        return {
            "case_id": case_id,
            "collection": collection,
            "filter_fields": filter_fields,
            "sort": [{"field": field, "direction": direction} for field, direction in sort],
            "pagination": pagination,
            "skip": skip,
            "limit": limit,
            "status": "OK",
            "n_returned": stats.get("nReturned"),
            "total_keys_examined": stats.get("totalKeysExamined"),
            "total_docs_examined": stats.get("totalDocsExamined"),
            "execution_time_ms": stats.get("executionTimeMillis"),
            "stages": stages,
            "index_names": indexes,
            "blocking_sort": "SORT" in stages,
        }
    except Exception as exc:  # Keep connection/auth details and URIs out of evidence.
        return {
            "case_id": case_id,
            "collection": collection,
            "filter_fields": filter_fields,
            "sort": [{"field": field, "direction": direction} for field, direction in sort],
            "pagination": pagination,
            "skip": skip,
            "limit": limit,
            "status": "ERROR",
            "error_type": type(exc).__name__,
        }


def explain_workload(
    client: Any,
    database_name: str,
    collection_name: str,
    scope: str,
    query: dict[str, Any],
    sort: list[tuple[str, int]],
    filter_fields: list[str],
    deep_offset_target: int,
) -> list[dict[str, Any]]:
    database = client[database_name]
    collection = database[collection_name]
    results = [explain_find(
        database, collection_name, f"{scope}.first", query, sort, 0, PAGE_SIZE + 1,
        filter_fields, "first_page",
    )]

    matching = collection.count_documents(query)
    deep_offset = min(deep_offset_target, max(0, matching - PAGE_SIZE))
    deep_offset = (deep_offset // PAGE_SIZE) * PAGE_SIZE
    if deep_offset < PAGE_SIZE:
        results.append({
            "case_id": f"{scope}.deep_offset",
            "collection": collection_name,
            "filter_fields": filter_fields,
            "sort": [{"field": field, "direction": direction} for field, direction in sort],
            "pagination": "deep_offset",
            "skip": deep_offset,
            "limit": PAGE_SIZE + 1,
            "matching_documents": matching,
            "status": "NOT_ENOUGH_DATA",
            "required_minimum": PAGE_SIZE * 2,
        })
        return results

    boundary = collection.find(query, {"_id": 1, sort[0][0]: 1}).sort(sort).skip(deep_offset - 1).limit(1)
    row = next(iter(boundary), None)
    results.append(explain_find(
        database, collection_name, f"{scope}.deep_offset", query, sort, deep_offset,
        PAGE_SIZE + 1, filter_fields, "deep_offset",
    ))
    results[-1]["matching_documents"] = matching
    if row is None:
        results.append({
            "case_id": f"{scope}.deep_keyset",
            "collection": collection_name,
            "filter_fields": filter_fields,
            "sort": [{"field": field, "direction": direction} for field, direction in sort],
            "pagination": "keyset_after_deep_boundary",
            "status": "BOUNDARY_NOT_FOUND",
        })
        return results

    field, direction = sort[0]
    comparator = "$lt" if direction < 0 else "$gt"
    boundary_filter = {
        "$or": [
            {field: {comparator: row[field]}},
            {field: row[field], "_id": {comparator: row["_id"]}},
        ]
    }
    keyset_query = query | boundary_filter
    keyset_fields = sorted(set(filter_fields + [field, "_id"]))
    results.append(explain_find(
        database, collection_name, f"{scope}.deep_keyset", keyset_query, sort, 0,
        PAGE_SIZE + 1, keyset_fields, "keyset_after_deep_boundary",
    ))
    results[-1]["matching_documents"] = matching
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog-uri", default=os.getenv("COMMERCE_EXPLAIN_CATALOG_URI"))
    parser.add_argument("--customer-uri", default=os.getenv("COMMERCE_EXPLAIN_CUSTOMER_URI"))
    parser.add_argument("--order-uri", default=os.getenv("COMMERCE_EXPLAIN_ORDER_URI"))
    parser.add_argument("--scope", choices=("all", "catalog", "customer", "order"), default="all")
    parser.add_argument("--deep-offset", type=int, default=DEEP_OFFSET_TARGET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    if args.deep_offset < PAGE_SIZE:
        parser.error(f"--deep-offset must be at least {PAGE_SIZE}")
    if args.output.exists():
        parser.error(f"Refusing to overwrite existing artifact: {args.output}")

    output: dict[str, Any] = {
        "schema_version": 1,
        "captured_at": datetime.now(TIMEZONE).isoformat(),
        "read_only": True,
        "page_size": PAGE_SIZE,
        "deep_offset_target": args.deep_offset,
        "scope_status": {},
        "results": [],
    }
    workloads = [
        ("catalog", args.catalog_uri, "commerce_catalog", [
            ("catalog.admin_products", "catalog_listings", {}, [("published_at", -1), ("_id", -1)], []),
            ("catalog.shop_products", "catalog_listings", {"visible": True}, [("published_at", -1), ("_id", -1)], ["visible"]),
        ]),
        ("customer", args.customer_uri, "commerce_customers", [
            ("customer.admin_customers", "customers", {}, [("created_at", -1), ("_id", -1)], []),
            ("customer.admin_active_customers", "customers", {"account_status": "ACTIVE"}, [("created_at", -1), ("_id", -1)], ["account_status"]),
        ]),
        ("order", args.order_uri, "commerce_orders", [
            ("order.admin_orders", "orders", {}, [("created_at", -1), ("_id", -1)], []),
            ("order.admin_status", "orders", {"status": "PENDING_RESERVATION"}, [("created_at", -1), ("_id", -1)], ["status"]),
            ("order.admin_risk_attempt_history", "risk_assessments",
             {"source_system": "commerce_demo", "status": "UNAVAILABLE"},
             [("calibrated_score", -1), ("_id", 1)], ["source_system", "status"]),
        ]),
    ]
    if args.scope != "all":
        selected = next(workload for workload in workloads if workload[0] == args.scope)
        uri_option = {"catalog": args.catalog_uri, "customer": args.customer_uri,
                      "order": args.order_uri}[args.scope]
        scoped_uri = uri_option or os.getenv("MONGO_URI")
        workloads = [(selected[0], scoped_uri, selected[2], selected[3])]

    clients: list[Any] = []
    try:
        for scope, uri, db_name, cases in workloads:
            if not uri:
                output["scope_status"][scope] = {"status": "URI_NOT_CONFIGURED"}
                continue
            try:
                client = MongoClient(uri, serverSelectionTimeoutMS=4_000, connectTimeoutMS=4_000)
                clients.append(client)
                client.admin.command("ping")
            except Exception as exc:
                output["scope_status"][scope] = {
                    "status": "CONNECTION_ERROR",
                    "error_type": type(exc).__name__,
                }
                continue
            output["scope_status"][scope] = {"status": "CONNECTED", "database": db_name}
            for case_id, collection, query, sort, fields in cases:
                if case_id == "order.admin_status":
                    sample = client[db_name][collection].find_one({}, {"status": 1})
                    if sample and isinstance(sample.get("status"), str):
                        query = {"status": sample["status"]}
                output["results"].extend(explain_workload(
                    client, db_name, collection, case_id, query, sort, fields, args.deep_offset,
                ))
            if scope == "order":
                sample = client[db_name]["risk_assessments"].find_one(
                    {"source_system": "commerce_demo", "attempt_id": {"$exists": True}},
                    {"order_id": 1},
                    sort=[("attempt_count", -1), ("assessed_at", -1), ("_id", -1)],
                )
                if sample:
                    output["results"].append(explain_find(
                        client[db_name], "risk_assessments", "order.risk_latest_attempt",
                        {"source_system": "commerce_demo", "order_id": sample["order_id"]},
                        [("attempt_count", -1), ("assessed_at", -1), ("_id", -1)],
                        0, 1, ["source_system", "order_id"], "latest_attempt_for_order",
                    ))
    finally:
        for client in clients:
            client.close()

    serialized = json.dumps(output, indent=2, ensure_ascii=False) + "\n"
    if str(args.output) == "-":
        print(serialized, end="")
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
        print(json.dumps({
            "artifact": str(args.output),
            "scope_status": output["scope_status"],
            "result_count": len(output["results"]),
            "uri_values_written": False,
        }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
