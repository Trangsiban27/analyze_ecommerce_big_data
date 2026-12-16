"""Data profiling CSV and repair_log readers."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from app.db import serialize_bson, source_lineage_filter


def _to_float(val: str | None) -> float | None:
    if val is None:
        return None
    cleaned = val.strip()
    if not cleaned:
        return None
    return float(cleaned)


def read_profile_report(report_path: Path) -> dict[str, Any]:
    if not report_path.is_file():
        return {
            "report_path": report_path.name,
            "available": False,
            "provenance_status": "LEGACY_UNVERIFIED",
            "summary_counts": {},
            "checks": [],
        }

    checks: list[dict[str, Any]] = []
    status_counter: Counter[str] = Counter()
    with report_path.open("r", encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            status = (row.get("status") or "info").strip()
            status_counter[status] += 1
            checks.append(
                {
                    "generated_at": row.get("generated_at") or None,
                    "table": row.get("table") or "",
                    "check_type": row.get("check_type") or "",
                    "metric": row.get("metric") or "",
                    "description": row.get("description") or "",
                    "column": row.get("column") or None,
                    "value": _to_float(row.get("value")),
                    "denominator": _to_float(row.get("denominator")),
                    "percentage": _to_float(row.get("percentage")),
                    "status": status,
                    "details": row.get("details") or None,
                }
            )

    return {
        "report_path": report_path.name,
        "available": True,
        "provenance_status": "LEGACY_UNVERIFIED",
        "summary_counts": dict(status_counter),
        "checks": checks,
    }


async def fetch_repair_log(
    db: AsyncDatabase,
    max_time_ms: int = 10_000,
    source_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    names = set(await db.list_collection_names())
    if "repair_log" not in names:
        return {"available": False, "rules": []}
    query = source_lineage_filter(source_context, "repair") if source_context else {}
    projection = {
        "_id": 0,
        "rule_id": 1,
        "tier": 1,
        "collection": 1,
        "action": 1,
        "description": 1,
        "affected": 1,
        "details": 1,
        "executed_at": 1,
    }
    rules = [
        serialize_bson(doc)
        async for doc in db["repair_log"].find(query, projection, max_time_ms=max_time_ms)
    ]

    def _rule_sort_key(rule: dict[str, Any]) -> tuple[int, str]:
        rid = str(rule.get("rule_id", ""))
        parts = rid.split(".")
        if len(parts) == 2 and parts[1].isdigit():
            return (int(parts[1]), rid)
        return (999, rid)

    rules.sort(key=_rule_sort_key)
    return {"available": len(rules) > 0, "rules": rules}
