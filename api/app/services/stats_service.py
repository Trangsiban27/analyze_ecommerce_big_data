"""KPI, time-series, and Spark SQL aggregate services."""

from __future__ import annotations

from datetime import datetime, timezone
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
