"""KPI, time-series, and Spark SQL aggregate services."""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from app.db import (
    combine_filters,
    resolve_approved_source_context,
    serialize_bson,
    source_lineage_filter,
)

SPARK_SQL_CATALOG: tuple[tuple[str, str, str], ...] = (
    ("monthly_revenue", "agg_monthly_revenue", "Doanh thu và số đơn theo tháng"),
    ("late_by_state", "agg_late_by_state", "Tỷ lệ giao trễ theo bang của người mua"),
    ("review_by_delivery", "agg_review_by_delivery", "So sánh điểm review giữa giao trễ và đúng hạn"),
    ("low_rating_by_category", "agg_low_rating_by_category", "Top 10 danh mục có tỷ lệ review thấp (1–2 sao)"),
    ("distance_delivery_review", "agg_distance_delivery_review", "Khoảng cách theo nhóm so với ngày giao và điểm review"),
    ("payment_mix", "agg_payment_mix", "Cơ cấu phương thức thanh toán và số kỳ trả góp"),
    ("same_vs_cross_state", "agg_state_comparison", "So sánh phí ship, ngày giao và điểm review cùng bang/khác bang"),
)

SPARK_SQL_ROW_FIELDS: dict[str, tuple[str, ...]] = {
    "monthly_revenue": ("order_year_month", "revenue", "order_count"),
    "late_by_state": ("customer_state", "late_order_count", "eligible_order_count", "late_rate_pct"),
    "review_by_delivery": ("delivery_group", "reviewed_order_count", "average_review_score"),
    "low_rating_by_category": (
        "category_name_en", "reviewed_order_count", "low_rating_count",
        "low_rating_rate_pct", "average_review_score",
    ),
    "distance_delivery_review": (
        "distance_band", "order_count", "average_max_distance_km", "average_delivery_days",
        "reviewed_order_count", "average_review_score",
    ),
    "payment_mix": ("main_payment_method", "max_installments", "payment_segment", "order_count", "share_pct"),
    "same_vs_cross_state": (
        "state_group", "order_count", "average_total_freight", "average_delivery_days",
        "reviewed_order_count", "average_review_score",
    ),
}
SPARK_SQL_TIMING_FIELDS = (
    "query_name", "target_collection", "purpose", "source_collection", "source_rows",
    "source_read_ms", "result_rows", "execution_ms", "write_ms", "total_ms", "executed_at",
)

SPARK_SQL_ARTIFACTS: tuple[tuple[str, str], ...] = (
    ("q1", "q1_agg_monthly_orders.csv"),
    ("q2", "q2_agg_review_distribution.csv"),
    ("q3", "q3_agg_state_risk.csv"),
    ("q4", "q4_agg_delay_score.csv"),
    ("q5", "q5_agg_distance_risk.csv"),
    ("q6", "q6_agg_category_risk.csv"),
    ("q7", "q7_agg_payment_mix.csv"),
)
SPARK_SQL_CELL_SUPPRESSION_FLOOR = 20
SPARK_SQL_MIN_COUNT_FIELDS: dict[str, tuple[str, ...]] = {
    "q1": ("order_count",),
    "q2": ("review_count", "reviewed_order_count"),
    "q3": ("order_count", "delivery_eligible_orders", "late_orders", "reviewed_orders", "low_review_orders"),
    "q4": ("delivered_order_count", "reviewed_orders", "low_review_orders"),
    "q5": ("order_count", "reviewed_orders", "low_review_orders"),
    "q6": ("category_order_count", "reviewed_orders", "low_review_orders"),
    "q7": ("payment_record_count", "order_count"),
}
SPARK_SQL_REQUIRED_CHECKS = (
    "all_seven_spark_results_match_independent_pandas",
    "approved_label_snapshot_matches_active_lineage",
    "approved_registry_and_feature_pointer_current",
    "registry_and_feature_pointer_stable_for_entire_run",
    "q1_monthly_counts_conserve_all_orders",
)


def _parse_iso_date(value: str | None, end_of_day: bool = False) -> datetime | None:
    if not value:
        return None
    cleaned = value.strip()
    if len(cleaned) == 10:
        suffix = "T23:59:59.999999+00:00" if end_of_day else "T00:00:00+00:00"
        return datetime.fromisoformat(cleaned + suffix)
    dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def build_feature_match(
    date_from: str | None = None,
    date_to: str | None = None,
    state: str | None = None,
    category: str | None = None,
) -> dict[str, Any]:
    match: dict[str, Any] = {}
    start_dt = _parse_iso_date(date_from, end_of_day=False)
    end_dt = _parse_iso_date(date_to, end_of_day=True)
    if start_dt or end_dt:
        ts_filter: dict[str, Any] = {}
        if start_dt:
            ts_filter["$gte"] = start_dt
        if end_dt:
            ts_filter["$lte"] = end_dt
        match["purchase_timestamp"] = ts_filter
    if state:
        match["customer_state"] = state.strip().upper()
    if category:
        match["most_expensive_item_category"] = category.strip()
    return match


async def fetch_overview_kpis(
    db: AsyncDatabase,
    source: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    state: str | None = None,
    category: str | None = None,
    max_time_ms: int = 10_000,
    source_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context = source_context or await resolve_approved_source_context(db, source)
    orders_coll = context["orders_collection"]
    feature_coll = context["feature_collection"]
    resolved_source = context["source"]
    raw_filter = source_lineage_filter(context)
    filters = build_feature_match(date_from=date_from, date_to=date_to, state=state, category=category)
    match = combine_filters(
        source_lineage_filter(context, "feature"),
        filters,
    )
    has_filters = bool(filters)

    pipeline: list[dict[str, Any]] = []
    if match:
        pipeline.append({"$match": match})
    pipeline.append(
        {
            "$group": {
                "_id": None,
                "delivered_count": {"$sum": 1},
                "revenue": {
                    "$sum": {
                        "$add": [
                            {"$ifNull": ["$total_price", 0.0]},
                            {"$ifNull": ["$total_freight", 0.0]},
                        ]
                    }
                },
                "eligible_orders": {
                    "$sum": {"$cond": [{"$in": ["$is_late", [0, 1]]}, 1, 0]}
                },
                "late_orders": {
                    "$sum": {"$cond": [{"$eq": ["$is_late", 1]}, 1, 0]}
                },
                "review_count": {
                    "$sum": {"$cond": [{"$isNumber": "$review_score"}, 1, 0]}
                },
                "low_rating_count": {
                    "$sum": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$isNumber": "$review_score"},
                                    {"$lte": ["$review_score", 2]},
                                ]
                            },
                            1,
                            0,
                        ]
                    }
                },
                "average_score": {"$avg": "$review_score"},
                "average_distance_km": {"$avg": "$max_distance_km"},
                "distance_order_count": {
                    "$sum": {"$cond": [{"$isNumber": "$max_distance_km"}, 1, 0]}
                },
                "multi_seller_orders": {
                    "$sum": {"$cond": [{"$gte": ["$seller_count", 2]}, 1, 0]}
                },
            }
        }
    )

    agg_rows = await (
        await db[feature_coll].aggregate(pipeline, maxTimeMS=max_time_ms)
    ).to_list(length=1)
    row = agg_rows[0] if agg_rows else {}

    delivered_count = int(row.get("delivered_count", 0))
    order_count = delivered_count
    revenue = float(row.get("revenue", 0.0) or 0.0)

    if not has_filters and orders_coll in await db.list_collection_names():
        total_orders = await db[orders_coll].count_documents(raw_filter)
        if total_orders > 0:
            order_count = int(total_orders)
        # Keep revenue consistent with payment_value on unfiltered global KPIs (like Streamlit overview).
        pay_rows = await (
            await db[orders_coll].aggregate(
                [
                    {"$match": raw_filter},
                    {"$unwind": "$payments"},
                    {"$group": {"_id": None, "revenue": {"$sum": "$payments.payment_value"}}},
                ],
                maxTimeMS=max_time_ms,
            )
        ).to_list(length=1)
        if pay_rows and pay_rows[0].get("revenue") is not None:
            revenue = float(pay_rows[0]["revenue"])

    eligible_orders = int(row.get("eligible_orders", 0))
    late_orders = int(row.get("late_orders", 0))
    review_count = int(row.get("review_count", 0))
    low_rating_count = int(row.get("low_rating_count", 0))
    multi_seller_orders = int(row.get("multi_seller_orders", 0))

    return {
        "source": resolved_source,
        "feature_collection": feature_coll,
        "order_count": order_count,
        "delivered_count": delivered_count,
        "revenue": round(revenue, 2),
        "late_percentage": round(late_orders / eligible_orders * 100, 2) if eligible_orders else None,
        "late_orders": late_orders,
        "eligible_orders": eligible_orders,
        "average_score": round(float(row["average_score"]), 3)
        if row.get("average_score") is not None
        else None,
        "low_rating_rate_pct": round(low_rating_count / review_count * 100, 2)
        if review_count
        else None,
        "low_rating_count": low_rating_count,
        "review_count": review_count,
        "average_distance_km": round(float(row["average_distance_km"]), 1)
        if row.get("average_distance_km") is not None
        else None,
        "distance_order_count": int(row.get("distance_order_count", 0)),
        "multi_seller_orders": multi_seller_orders,
        "multi_seller_pct": round(multi_seller_orders / delivered_count * 100, 2)
        if delivered_count
        else None,
    }


async def fetch_timeseries(
    db: AsyncDatabase,
    source: str | None = None,
    granularity: str = "month",
    date_from: str | None = None,
    date_to: str | None = None,
    state: str | None = None,
    category: str | None = None,
    max_time_ms: int = 10_000,
    source_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context = source_context or await resolve_approved_source_context(db, source)
    feature_coll = context["feature_collection"]
    resolved_source = context["source"]
    match = combine_filters(
        source_lineage_filter(context, "feature"),
        build_feature_match(date_from=date_from, date_to=date_to, state=state, category=category),
    )
    match.setdefault("purchase_timestamp", {"$ne": None})
    if isinstance(match["purchase_timestamp"], dict):
        match["purchase_timestamp"]["$ne"] = None

    fmt_map = {"day": "%Y-%m-%d", "week": "%G-W%V", "month": "%Y-%m"}
    date_fmt = fmt_map.get(granularity, "%Y-%m")

    pipeline = [
        {"$match": match},
        {
            "$group": {
                "_id": {"$dateToString": {"format": date_fmt, "date": "$purchase_timestamp", "timezone": "UTC"}},
                "order_count": {"$sum": 1},
                "revenue": {
                    "$sum": {
                        "$add": [
                            {"$ifNull": ["$total_price", 0.0]},
                            {"$ifNull": ["$total_freight", 0.0]},
                        ]
                    }
                },
                "eligible_orders": {
                    "$sum": {"$cond": [{"$in": ["$is_late", [0, 1]]}, 1, 0]}
                },
                "late_orders": {
                    "$sum": {"$cond": [{"$eq": ["$is_late", 1]}, 1, 0]}
                },
                "review_count": {
                    "$sum": {"$cond": [{"$ne": ["$review_score", None]}, 1, 0]}
                },
                "low_rating_count": {
                    "$sum": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$ne": ["$review_score", None]},
                                    {"$lte": ["$review_score", 2]},
                                ]
                            },
                            1,
                            0,
                        ]
                    }
                },
                "average_score": {"$avg": "$review_score"},
            }
        },
        {"$sort": {"_id": 1}},
    ]

    docs = await (
        await db[feature_coll].aggregate(pipeline, maxTimeMS=max_time_ms)
    ).to_list(length=2000)

    points = []
    for doc in docs:
        eligible = int(doc.get("eligible_orders", 0))
        reviews = int(doc.get("review_count", 0))
        points.append(
            {
                "period": doc["_id"],
                "order_count": int(doc["order_count"]),
                "revenue": round(float(doc.get("revenue", 0.0) or 0.0), 2),
                "late_rate_pct": round(int(doc["late_orders"]) / eligible * 100, 2)
                if eligible
                else None,
                "low_rating_rate_pct": round(int(doc["low_rating_count"]) / reviews * 100, 2)
                if reviews
                else None,
                "average_score": round(float(doc["average_score"]), 3)
                if doc.get("average_score") is not None
                else None,
            }
        )

    return {
        "source": resolved_source,
        "granularity": granularity if granularity in fmt_map else "month",
        "points": points,
    }


async def fetch_spark_sql_bundle(
    db: AsyncDatabase,
    requested_source: str | None = None,
    max_time_ms: int = 10_000,
) -> dict[str, Any]:
    names = set(await db.list_collection_names())
    sources: list[str] = []
    if "agg_monthly_revenue" in names:
        sources = sorted(await db["agg_monthly_revenue"].distinct("source_collection"))
    if not sources and "query_timings" in names:
        sources = sorted(await db["query_timings"].distinct("source_collection"))
    if not sources:
        sources = ["orders"]

    requested = (requested_source or "auto").strip().lower() or "auto"
    if requested == "repaired":
        requested = "clean_orders"
    if requested in {"", "auto"}:
        source = sources[0]
    elif requested in sources:
        source = requested
    else:
        raise ValueError("Nguồn Spark SQL chưa được chuẩn bị hoặc không hợp lệ.")

    latest_timings: dict[str, dict[str, Any]] = {}
    if "query_timings" in names:
        cursor = (
            db["query_timings"]
            .find(
                {"source_collection": source},
                {"_id": 0, **{field: 1 for field in SPARK_SQL_TIMING_FIELDS}},
                max_time_ms=max_time_ms,
            )
            .sort("executed_at", -1)
        )
        async for doc in cursor:
            qname = doc.get("query_name")
            if qname and qname not in latest_timings:
                latest_timings[qname] = {
                    key: serialize_bson(doc[key]) for key in SPARK_SQL_TIMING_FIELDS if key in doc
                }

    queries_out = []
    for qname, coll, purpose in SPARK_SQL_CATALOG:
        rows: list[dict[str, Any]] = []
        if coll in names:
            cursor = (
                db[coll]
                .find(
                    {"source_collection": source},
                    {"_id": 0, **{field: 1 for field in SPARK_SQL_ROW_FIELDS[qname]}},
                    max_time_ms=max_time_ms,
                )
                .sort("_id", 1)
            )
            async for doc in cursor:
                rows.append({key: serialize_bson(doc[key]) for key in SPARK_SQL_ROW_FIELDS[qname] if key in doc})
        queries_out.append(
            {
                "name": qname,
                "collection": coll,
                "purpose": purpose,
                "rows": rows,
                "timing": latest_timings.get(qname),
            }
        )

    timings_list = [latest_timings[name] for name, _, _ in SPARK_SQL_CATALOG if name in latest_timings]
    return {
        "source": source,
        "available_sources": sources,
        "queries": queries_out,
        "timings": timings_list,
    }


def resolve_spark_sql_artifact(
    research_dir: Path,
    source_context: dict[str, Any],
) -> dict[str, Any]:
    """Find the newest hash-valid Spark Q1–Q7 artifact for the active clean lineage."""
    expected_lineage = {
        "source_run_id": source_context.get("run_id"),
        "source_data_version": source_context.get("data_version"),
        "source_manifest_sha256": source_context.get("source_manifest_sha256"),
        "source_scope": "RAW_DATASET",
        "source_stage_status": source_context.get("stage_status"),
        "source_approval_status": "APPROVED",
        "repair_run_id": source_context.get("repair_run_id"),
        "feature_run_id": source_context.get("feature_run_id"),
        "feature_code_sha256": source_context.get("feature_code_sha256"),
    }
    if source_context.get("variant") != "clean" or any(not value for value in expected_lineage.values()):
        raise ValueError("Spark SQL artifact requires an approved repaired clean lineage.")

    candidates: list[dict[str, Any]] = []
    for manifest_path in research_dir.glob("ch3-spark-queries-*/manifest.json"):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            acceptance_path = manifest_path.parent / "acceptance.json"
            acceptance = json.loads(acceptance_path.read_text(encoding="utf-8"))
            artifact_hashes = manifest.get("artifact_sha256")
            acceptance_hash = hashlib.sha256(acceptance_path.read_bytes()).hexdigest()
            artifact_id = manifest.get("artifact_id")
            checks = acceptance.get("checks")
            if (
                manifest.get("status") != "PASS_QUERY_SCOPE"
                or acceptance.get("status") != "PASS_QUERY_SCOPE"
                or not isinstance(artifact_id, str)
                or not artifact_id.startswith("v6-ch3-spark-queries-")
                or acceptance.get("artifact_id") != artifact_id
                or not isinstance(artifact_hashes, dict)
                or artifact_hashes.get("acceptance.json") != acceptance_hash
                or manifest.get("source_lineage") != acceptance.get("source_lineage")
                or any(acceptance.get("source_lineage", {}).get(key) != value
                       for key, value in expected_lineage.items())
                or not isinstance(checks, dict)
                or any(checks.get(name) is not True for name in SPARK_SQL_REQUIRED_CHECKS)
            ):
                continue
            declared_outputs = acceptance.get("output_sha256")
            if not isinstance(declared_outputs, dict) or any(
                not isinstance(artifact_hashes.get(name), str)
                or artifact_hashes.get(name) != declared_outputs.get(name)
                for _, name in SPARK_SQL_ARTIFACTS
            ):
                continue
            candidates.append({
                "artifact_id": artifact_id,
                "artifact_dir": manifest_path.parent,
                "manifest": manifest,
                "acceptance": acceptance,
                "acceptance_sha256": acceptance_hash,
            })
        except (OSError, json.JSONDecodeError, AttributeError, TypeError):
            continue

    if not candidates:
        raise ValueError("No hash-valid Spark SQL artifact matches the approved source lineage.")
    candidates.sort(key=lambda item: str(item["acceptance"].get("generated_at_utc", "")))
    return candidates[-1]


def load_spark_sql_artifact_bundle(artifact: dict[str, Any], source_context: dict[str, Any]) -> dict[str, Any]:
    """Load pinned Q1–Q7 CSV results and expose only Spark collect timing evidence."""
    manifest = artifact["manifest"]
    acceptance = artifact["acceptance"]
    artifact_hashes = manifest["artifact_sha256"]
    acceptance_hashes = acceptance["output_sha256"]

    def parse_cell(value: str) -> Any:
        if value == "":
            return None
        try:
            number = float(value)
        except ValueError:
            return value
        if number != number or number in (float("inf"), float("-inf")):
            return None
        return int(number) if number.is_integer() else number

    query_results: list[dict[str, Any]] = []
    timings: list[dict[str, Any]] = []
    for query_id, filename in SPARK_SQL_ARTIFACTS:
        path = artifact["artifact_dir"] / filename
        file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        if file_hash != artifact_hashes.get(filename) or file_hash != acceptance_hashes.get(filename):
            raise ValueError("Spark SQL result hash does not match its accepted manifest.")
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            artifact_rows = [
                {key: parse_cell(value) for key, value in row.items() if key is not None}
                for row in csv.DictReader(csv_file)
            ]

        metric = acceptance.get("queries", {}).get(query_id)
        purpose = acceptance.get("query_definitions", {}).get(query_id)
        if (
            not isinstance(metric, dict)
            or not isinstance(purpose, str)
            or len(artifact_rows) != metric.get("output_rows")
        ):
            raise ValueError("Spark SQL output row count does not match its accepted manifest.")

        min_count_fields = SPARK_SQL_MIN_COUNT_FIELDS[query_id]
        def passes_cell_floor(row: dict[str, Any]) -> bool:
            return all(
                isinstance(row.get(field), (int, float))
                and not isinstance(row.get(field), bool)
                and row[field] >= SPARK_SQL_CELL_SUPPRESSION_FLOOR
                for field in min_count_fields
            )

        rows = [
            row for row in artifact_rows
            if passes_cell_floor(row)
        ]
        suppressed_rows = len(artifact_rows) - len(rows)

        query_name = f"{query_id}_{Path(filename).stem.removeprefix(query_id + '_agg_')}"
        timing = {
            "query_name": query_name,
            "target_collection": metric["output_collection"],
            "purpose": purpose,
            "source_collection": "clean_orders",
            "source_rows": metric["source_rows_after_eligibility"],
            "source_read_ms": None,
            "result_rows": len(rows),
            "execution_ms": metric["execution_ms_spark_collect"],
            "write_ms": None,
            "total_ms": None,
            "executed_at": acceptance.get("generated_at_utc"),
        }
        query_results.append({
            "name": query_name,
            "collection": metric["output_collection"],
            "purpose": purpose,
            "rows": rows,
            "timing": timing,
            "suppressed_rows": suppressed_rows,
            "cell_suppression_floor": SPARK_SQL_CELL_SUPPRESSION_FLOOR,
        })
        timings.append(timing)

    return {
        "source": "clean_orders",
        "available_sources": ["clean_orders"],
        "queries": query_results,
        "timings": timings,
        "artifact_id": artifact["artifact_id"],
        "source_run_id": source_context["run_id"],
        "data_version": source_context["data_version"],
        "source_generation": source_context["cache_identity"],
    }
