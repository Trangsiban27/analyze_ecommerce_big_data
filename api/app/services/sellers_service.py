"""Seller leaderboard, detail, and category trend services."""

from __future__ import annotations

import base64
from typing import Any

import orjson
from pymongo import ASCENDING, DESCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.db import (
    combine_filters,
    resolve_approved_source_context,
    serialize_bson,
    source_lineage_filter,
)
from app.pseudonym import order_reference, validate_pseudonym_config

SELLER_SORT_FIELDS = {
    "order_count",
    "gross_revenue",
    "low_rating_rate_pct",
    "late_rate_pct",
    "avg_review_score",
    "avg_delivery_days",
}


def _encode_seller_cursor(sort_val: Any, seller_id: str) -> str:
    payload = orjson.dumps({"v": sort_val, "id": seller_id})
    return base64.urlsafe_b64encode(payload).decode("ascii")


def _decode_seller_cursor(token: str) -> tuple[Any, str]:
    data = orjson.loads(base64.urlsafe_b64decode(token.encode("ascii")))
    return data.get("v"), str(data["id"])


async def _compute_sellers_from_orders(
    db: AsyncDatabase,
    orders_coll: str,
    sellers_coll: str,
    source_filter: dict[str, Any],
    max_time_ms: int = 10_000,
) -> list[dict[str, Any]]:
    pipeline = [
        {"$match": combine_filters(source_filter, {"order_status": "delivered"})},
        {
            "$project": {
                "order_id": 1,
                "items": 1,
                "review": {"$arrayElemAt": ["$reviews", -1]},
                "delivered_day": {
                    "$dateTrunc": {
                        "date": "$timestamps.delivered_customer",
                        "unit": "day",
                        "timezone": "UTC",
                    }
                },
                "estimated_day": {
                    "$dateTrunc": {
                        "date": "$timestamps.estimated_delivery",
                        "unit": "day",
                        "timezone": "UTC",
                    }
                },
                "purchase_ts": "$timestamps.purchase",
                "delivered_ts": "$timestamps.delivered_customer",
            }
        },
        {"$unwind": "$items"},
        {"$match": {"items.seller_id": {"$ne": None}}},
        {
            "$group": {
                "_id": {"seller_id": "$items.seller_id", "order_id": "$order_id"},
                "item_count": {"$sum": 1},
                "gross_revenue": {"$sum": {"$ifNull": ["$items.price", 0.0]}},
                "review_score": {"$first": "$review.review_score"},
                "delivered_day": {"$first": "$delivered_day"},
                "estimated_day": {"$first": "$estimated_day"},
                "purchase_ts": {"$first": "$purchase_ts"},
                "delivered_ts": {"$first": "$delivered_ts"},
            }
        },
        {
            "$project": {
                "seller_id": "$_id.seller_id",
                "item_count": 1,
                "gross_revenue": 1,
                "review_score": 1,
                "is_late": {
                    "$cond": [
                        {
                            "$and": [
                                {"$ne": ["$delivered_day", None]},
                                {"$ne": ["$estimated_day", None]},
                            ]
                        },
                        {"$cond": [{"$gt": ["$delivered_day", "$estimated_day"]}, 1, 0]},
                        None,
                    ]
                },
                "delivery_days": {
                    "$cond": [
                        {
                            "$and": [
                                {"$ne": ["$delivered_ts", None]},
                                {"$ne": ["$purchase_ts", None]},
                            ]
                        },
                        {
                            "$divide": [
                                {"$subtract": ["$delivered_ts", "$purchase_ts"]},
                                86_400_000,
                            ]
                        },
                        None,
                    ]
                },
            }
        },
        {
            "$group": {
                "_id": "$seller_id",
                "order_count": {"$sum": 1},
                "item_count": {"$sum": "$item_count"},
                "gross_revenue": {"$sum": "$gross_revenue"},
                "avg_review_score": {"$avg": "$review_score"},
                "review_count": {
                    "$sum": {"$cond": [{"$ne": ["$review_score", None]}, 1, 0]}
                },
                "low_reviews": {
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
                "eligible_late": {
                    "$sum": {"$cond": [{"$in": ["$is_late", [0, 1]]}, 1, 0]}
                },
                "late_orders": {
                    "$sum": {"$cond": [{"$eq": ["$is_late", 1]}, 1, 0]}
                },
                "avg_delivery_days": {"$avg": "$delivery_days"},
            }
        },
        {
            "$lookup": {
                "from": sellers_coll,
                "localField": "_id",
                "foreignField": "_id",
                "pipeline": [{"$match": source_filter}],
                "as": "seller_meta",
            }
        },
        {"$unwind": {"path": "$seller_meta", "preserveNullAndEmptyArrays": True}},
        {
            "$project": {
                "_id": 0,
                "seller_id": "$_id",
                "seller_state": "$seller_meta.state",
                "seller_city": "$seller_meta.city",
                "order_count": 1,
                "item_count": 1,
                "gross_revenue": {"$round": ["$gross_revenue", 2]},
                "avg_review_score": {"$round": ["$avg_review_score", 3]},
                "low_rating_rate_pct": {
                    "$cond": [
                        {"$gt": ["$review_count", 0]},
                        {"$round": [{"$multiply": [{"$divide": ["$low_reviews", "$review_count"]}, 100]}, 2]},
                        None,
                    ]
                },
                "late_rate_pct": {
                    "$cond": [
                        {"$gt": ["$eligible_late", 0]},
                        {"$round": [{"$multiply": [{"$divide": ["$late_orders", "$eligible_late"]}, 100]}, 2]},
                        None,
                    ]
                },
                "avg_delivery_days": {"$round": ["$avg_delivery_days", 2]},
            }
        },
    ]

    return await (
        await db[orders_coll].aggregate(pipeline, maxTimeMS=max_time_ms)
    ).to_list(length=5000)


async def list_sellers(
    db: AsyncDatabase,
    source: str | None = None,
    min_orders: int = 10,
    sort_by: str = "order_count",
    sort_dir: str = "desc",
    state: str | None = None,
    cursor_token: str | None = None,
    limit: int = 30,
    max_time_ms: int = 10_000,
    page_number: int | None = None,
) -> dict[str, Any]:
    if sort_by not in SELLER_SORT_FIELDS:
        sort_by = "order_count"
    clamped_limit = max(1, min(int(limit), 200))
    offset = ((page_number or 1) - 1) * clamped_limit
    context = await resolve_approved_source_context(db, source)
    names = set(await db.list_collection_names())

    precompute = context.get("precompute_outputs") or {}
    precompute_counts = precompute.get("output_collection_counts") or {}
    if (
        precompute.get("variant") == context["variant"]
        and precompute_counts.get("agg_sellers", 0) > 0
        and "agg_sellers" in names
    ):
        source_filter = source_lineage_filter(context, "precompute")
        base_filter: dict[str, Any] = {"order_count": {"$gte": min_orders}}
        base_filter = combine_filters(source_filter, base_filter)
        if state:
            base_filter["seller_state"] = state.strip().upper()
        query = base_filter.copy()
        direction = DESCENDING if sort_dir == "desc" else ASCENDING
        if cursor_token:
            val, last_id = _decode_seller_cursor(cursor_token)
            if sort_dir == "desc":
                query["$or"] = [
                    {sort_by: {"$lt": val}},
                    {sort_by: val, "seller_id": {"$lt": last_id}},
                ]
            else:
                query["$or"] = [
                    {sort_by: {"$gt": val}},
                    {sort_by: val, "seller_id": {"$gt": last_id}},
                ]
        total_sellers = int(await db["agg_sellers"].count_documents(base_filter, maxTimeMS=max_time_ms))
        docs = []
        if page_number is None or offset < total_sellers:
            docs = await (
                db["agg_sellers"]
                .find(query, {"_id": 0}, max_time_ms=max_time_ms)
                .sort([(sort_by, direction), ("seller_id", direction)])
                .skip(offset)
                .limit(clamped_limit + 1)
            ).to_list(length=clamped_limit + 1)
        has_more = len(docs) > clamped_limit
        page = [serialize_bson(d) for d in docs[:clamped_limit]]
        next_cursor = (
            _encode_seller_cursor(page[-1].get(sort_by), page[-1]["seller_id"])
            if has_more and page
            else None
        )
        return {
            "source": "agg_sellers",
            "total_sellers": total_sellers,
            "min_orders": min_orders,
            "sort_by": sort_by,
            "next_cursor": next_cursor,
            "has_more": has_more,
            "items": page,
        }

    orders_coll = context["orders_collection"]
    sellers_coll = "clean_sellers" if context["variant"] == "clean" else "sellers"
    all_sellers = await _compute_sellers_from_orders(
        db,
        orders_coll,
        sellers_coll,
        source_lineage_filter(context),
        max_time_ms=max_time_ms,
    )
    filtered = [
        s
        for s in all_sellers
        if int(s.get("order_count", 0)) >= min_orders
        and (not state or (s.get("seller_state") or "").upper() == state.strip().upper())
    ]

    reverse = sort_dir == "desc"
    filtered.sort(
        key=lambda row: (
            row.get(sort_by) is None,
            -(float(row[sort_by]) if row.get(sort_by) is not None else 0.0)
            if reverse
            else (float(row[sort_by]) if row.get(sort_by) is not None else 0.0),
            row["seller_id"],
        )
    )

    if cursor_token:
        _, last_id = _decode_seller_cursor(cursor_token)
        idx = next((i for i, item in enumerate(filtered) if item["seller_id"] == last_id), -1)
        sliced = filtered[idx + 1 :] if idx >= 0 else filtered
    else:
        sliced = filtered[offset:]

    has_more = len(sliced) > clamped_limit
    page = sliced[:clamped_limit]
    next_cursor = (
        _encode_seller_cursor(page[-1].get(sort_by), page[-1]["seller_id"])
        if has_more and page
        else None
    )

    return {
        "source": orders_coll,
        "total_sellers": len(filtered),
        "min_orders": min_orders,
        "sort_by": sort_by,
        "next_cursor": next_cursor,
        "has_more": has_more,
        "items": page,
    }


async def get_seller_detail(
    db: AsyncDatabase,
    seller_id: str,
    source: str | None = None,
    pseudonym_secret: str | None = None,
    pseudonym_namespace: str | None = None,
    max_time_ms: int = 10_000,
) -> dict[str, Any] | None:
    context = await resolve_approved_source_context(db, source)
    orders_coll = context["orders_collection"]
    sellers_coll = "clean_sellers" if context["variant"] == "clean" else "sellers"
    products_coll = "clean_products" if context["variant"] == "clean" else "products"
    raw_filter = source_lineage_filter(context)
    if pseudonym_secret is None:
        raise ValueError("Research order pseudonymization is required for seller detail.")
    validate_pseudonym_config(pseudonym_secret, pseudonym_namespace or "")
    seller_doc = await db[sellers_coll].find_one(
        {"_id": seller_id, **raw_filter}, max_time_ms=max_time_ms
    )
    if seller_doc is None:
        return None

    pipeline = [
        {
            "$match": combine_filters(
                raw_filter,
                {"items.seller_id": seller_id, "order_status": "delivered"},
            )
        },
        {"$sort": {"timestamps.purchase": -1}},
        {"$limit": 200},
        {
            "$project": {
                "_id": 0,
                "order_id": 1,
                "order_status": 1,
                "customer_state": "$customer.state",
                "purchase_timestamp": "$timestamps.purchase",
                "item_count": {"$size": "$items"},
                "seller_count": {"$size": {"$setUnion": ["$items.seller_id", []]}},
                "total_price": {"$sum": "$items.price"},
                "total_freight": {"$sum": "$items.freight_value"},
                "review_score": {"$let": {"vars": {"r": {"$arrayElemAt": ["$reviews", -1]}}, "in": "$$r.review_score"}},
                "delivered_day": {
                    "$dateTrunc": {"date": "$timestamps.delivered_customer", "unit": "day", "timezone": "UTC"}
                },
                "estimated_day": {
                    "$dateTrunc": {"date": "$timestamps.estimated_delivery", "unit": "day", "timezone": "UTC"}
                },
                "items": 1,
            }
        },
    ]
    orders = await (
        await db[orders_coll].aggregate(pipeline, maxTimeMS=max_time_ms)
    ).to_list(length=200)

    recent_orders: list[dict[str, Any]] = []
    prod_ids: set[str] = set()
    late_count = 0
    eligible_late = 0
    scores: list[int] = []
    gross_rev = 0.0
    total_items = 0

    for doc in orders:
        d_day = doc.pop("delivered_day", None)
        e_day = doc.pop("estimated_day", None)
        items = doc.pop("items", [])
        is_late = None
        if d_day is not None and e_day is not None:
            eligible_late += 1
            is_late = 1 if d_day > e_day else 0
            late_count += is_late
        score = doc.get("review_score")
        if score is not None:
            scores.append(int(score))
        for item in items:
            if item.get("seller_id") == seller_id:
                total_items += 1
                gross_rev += float(item.get("price") or 0.0)
                if item.get("product_id"):
                    prod_ids.add(str(item["product_id"]))
        if len(recent_orders) < 25:
            ser = serialize_bson(doc)
            ser["is_late"] = is_late
            raw_order_id = ser.pop("order_id", None)
            if not isinstance(raw_order_id, str) or not raw_order_id:
                raise ValueError("Order row is missing its Olist order identifier.")
            ser["order_ref"] = order_reference(
                raw_order_id,
                source=orders_coll,
                namespace=str(pseudonym_namespace),
                secret=pseudonym_secret,
            )
            recent_orders.append(ser)

    top_categories: list[dict[str, Any]] = []
    if prod_ids:
        cat_counts: dict[str, int] = {}
        async for prod in db[products_coll].find(
            {"_id": {"$in": list(prod_ids)}, **raw_filter},
            {"_id": 0, "category": 1},
            max_time_ms=max_time_ms,
        ):
            cat = (prod.get("category") or {}).get("name_en") or "unknown"
            cat_counts[cat] = cat_counts.get(cat, 0) + 1
        top_categories = [
            {"category": cat, "product_count": count}
            for cat, count in sorted(cat_counts.items(), key=lambda kv: kv[1], reverse=True)[:8]
        ]

    n_orders = len(orders)
    summary = {
        "seller_id": seller_id,
        "seller_state": seller_doc.get("state"),
        "seller_city": seller_doc.get("city"),
        "order_count": n_orders,
        "item_count": total_items,
        "gross_revenue": round(gross_rev, 2),
        "avg_review_score": round(sum(scores) / len(scores), 3) if scores else None,
        "low_rating_rate_pct": round(sum(1 for s in scores if s <= 2) / len(scores) * 100, 2)
        if scores
        else None,
        "late_rate_pct": round(late_count / eligible_late * 100, 2) if eligible_late else None,
        "avg_delivery_days": None,
    }
    return {
        "summary": summary,
        "recent_orders": recent_orders,
        "top_categories": top_categories,
    }
