"""Geolocation state summaries and seller->buyer route matrix."""

from __future__ import annotations

from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from app.db import resolve_research_collections


async def fetch_geo_overview(
    db: AsyncDatabase,
    source: str | None = None,
    max_time_ms: int = 10_000,
) -> dict[str, Any]:
    names = set(await db.list_collection_names())
    orders_coll, feature_coll, resolved_source = await resolve_research_collections(db, source)
    geo_coll = "clean_geo_zip" if "clean_geo_zip" in names else "geo_zip"

    # Weighted state centroids directly from geo_zip coordinates
    zip_pipeline = [
        {"$match": {"state": {"$ne": None}, "location.coordinates": {"$ne": None}}},
        {
            "$group": {
                "_id": "$state",
                "zip_count": {"$sum": 1},
                "lat": {"$avg": {"$arrayElemAt": ["$location.coordinates", 1]}},
                "lng": {"$avg": {"$arrayElemAt": ["$location.coordinates", 0]}},
            }
        },
        {"$sort": {"_id": 1}},
    ]
    zip_rows = await (
        await db[geo_coll].aggregate(zip_pipeline, maxTimeMS=max_time_ms)
    ).to_list(length=50)
    zip_by_state = {row["_id"]: row for row in zip_rows}

    feat_pipeline = [
        {"$match": {"customer_state": {"$ne": None}}},
        {
            "$group": {
                "_id": "$customer_state",
                "order_count": {"$sum": 1},
                "eligible_late": {"$sum": {"$cond": [{"$in": ["$is_late", [0, 1]]}, 1, 0]}},
                "late_orders": {"$sum": {"$cond": [{"$eq": ["$is_late", 1]}, 1, 0]}},
                "review_count": {"$sum": {"$cond": [{"$ne": ["$review_score", None]}, 1, 0]}},
                "low_reviews": {
                    "$sum": {
                        "$cond": [
                            {"$and": [{"$ne": ["$review_score", None]}, {"$lte": ["$review_score", 2]}]},
                            1,
                            0,
                        ]
                    }
                },
                "avg_delivery_days": {"$avg": "$delivery_days"},
                "avg_freight": {"$avg": "$total_freight"},
            }
        },
        {"$sort": {"order_count": -1}},
    ]
    feat_rows = await (
        await db[feature_coll].aggregate(feat_pipeline, maxTimeMS=max_time_ms)
    ).to_list(length=50)

    states = []
    for row in feat_rows:
        st_code = row["_id"]
        z = zip_by_state.get(st_code, {})
        eligible = int(row.get("eligible_late", 0))
        reviews = int(row.get("review_count", 0))
        states.append(
            {
                "state": st_code,
                "zip_count": int(z.get("zip_count", 0)),
                "lat": round(float(z["lat"]), 4) if z.get("lat") is not None else None,
                "lng": round(float(z["lng"]), 4) if z.get("lng") is not None else None,
                "order_count": int(row["order_count"]),
                "late_rate_pct": round(int(row["late_orders"]) / eligible * 100, 2)
                if eligible
                else None,
                "low_rating_rate_pct": round(int(row["low_reviews"]) / reviews * 100, 2)
                if reviews
                else None,
                "avg_delivery_days": round(float(row["avg_delivery_days"]), 2)
                if row.get("avg_delivery_days") is not None
                else None,
                "avg_freight": round(float(row["avg_freight"]), 2)
                if row.get("avg_freight") is not None
                else None,
            }
        )

    routes: list[dict[str, Any]] = []
    if "route_matrix" in names and await db["route_matrix"].estimated_document_count() > 0:
        route_sources = set(await db["route_matrix"].distinct("source_collection"))
        if orders_coll in route_sources:
            async for doc in (
                db["route_matrix"]
                .find({"source_collection": orders_coll}, {"_id": 0}, max_time_ms=max_time_ms)
                .sort("order_count", -1)
                .limit(150)
            ):
                routes.append(doc)

    if not routes:
        route_pipeline = [
            {"$match": {"order_status": "delivered", "customer.state": {"$ne": None}}},
            {
                "$project": {
                    "customer_state": "$customer.state",
                    "seller_id": {"$arrayElemAt": ["$items.seller_id", 0]},
                    "review": {"$arrayElemAt": ["$reviews", -1]},
                    "delivered_day": {
                        "$dateTrunc": {"date": "$timestamps.delivered_customer", "unit": "day", "timezone": "UTC"}
                    },
                    "estimated_day": {
                        "$dateTrunc": {"date": "$timestamps.estimated_delivery", "unit": "day", "timezone": "UTC"}
                    },
                    "delivery_days": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$ne": ["$timestamps.delivered_customer", None]},
                                    {"$ne": ["$timestamps.purchase", None]},
                                ]
                            },
                            {
                                "$divide": [
                                    {"$subtract": ["$timestamps.delivered_customer", "$timestamps.purchase"]},
                                    86_400_000,
                                ]
                            },
                            None,
                        ]
                    },
                }
            },
            {"$match": {"seller_id": {"$ne": None}}},
            {
                "$lookup": {
                    "from": "sellers",
                    "localField": "seller_id",
                    "foreignField": "_id",
                    "as": "seller",
                }
            },
            {"$unwind": {"path": "$seller", "preserveNullAndEmptyArrays": False}},
            {
                "$group": {
                    "_id": {"seller_state": "$seller.state", "customer_state": "$customer_state"},
                    "order_count": {"$sum": 1},
                    "avg_delivery_days": {"$avg": "$delivery_days"},
                    "eligible_late": {
                        "$sum": {
                            "$cond": [
                                {"$and": [{"$ne": ["$delivered_day", None]}, {"$ne": ["$estimated_day", None]}]},
                                1,
                                0,
                            ]
                        }
                    },
                    "late_orders": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$and": [
                                        {"$ne": ["$delivered_day", None]},
                                        {"$ne": ["$estimated_day", None]},
                                        {"$gt": ["$delivered_day", "$estimated_day"]},
                                    ]
                                },
                                1,
                                0,
                            ]
                        }
                    },
                    "review_count": {"$sum": {"$cond": [{"$ne": ["$review.review_score", None]}, 1, 0]}},
                    "low_reviews": {
                        "$sum": {
                            "$cond": [
                                {
                                    "$and": [
                                        {"$ne": ["$review.review_score", None]},
                                        {"$lte": ["$review.review_score", 2]},
                                    ]
                                },
                                1,
                                0,
                            ]
                        }
                    },
                }
            },
            {"$sort": {"order_count": -1}},
            {"$limit": 150},
        ]
        route_rows = await (
            await db[orders_coll].aggregate(route_pipeline, maxTimeMS=max_time_ms)
        ).to_list(length=150)
        for r in route_rows:
            eligible = int(r.get("eligible_late", 0))
            reviews = int(r.get("review_count", 0))
            routes.append(
                {
                    "seller_state": r["_id"]["seller_state"],
                    "customer_state": r["_id"]["customer_state"],
                    "order_count": int(r["order_count"]),
                    "avg_delivery_days": round(float(r["avg_delivery_days"]), 2)
                    if r.get("avg_delivery_days") is not None
                    else None,
                    "late_rate_pct": round(int(r["late_orders"]) / eligible * 100, 2)
                    if eligible
                    else None,
                    "low_rating_rate_pct": round(int(r["low_reviews"]) / reviews * 100, 2)
                    if reviews
                    else None,
                }
            )

    return {
        "source": resolved_source,
        "states": states,
        "routes": routes,
    }


async def fetch_geo_grid(
    db: AsyncDatabase,
    min_orders: int = 1,
    state: str | None = None,
    limit: int = 500,
    max_time_ms: int = 10_000,
) -> dict[str, Any]:
    """Read precomputed 0.5-degree spatial bins from `geo_grid`."""
    from app.db import serialize_bson

    names = set(await db.list_collection_names())
    if "geo_grid" not in names or await db["geo_grid"].estimated_document_count() == 0:
        return {"source": "unavailable", "total_cells": 0, "cells": []}

    query: dict[str, Any] = {"order_count": {"$gte": max(1, int(min_orders))}}
    if state and state.strip():
        query["dominant_state"] = state.strip().upper()

    clamped_limit = max(1, min(int(limit), 2000))
    total_cells = int(await db["geo_grid"].count_documents(query, maxTimeMS=max_time_ms))
    docs = await (
        db["geo_grid"]
        .find(query, {"_id": 0}, max_time_ms=max_time_ms)
        .sort([("order_count", -1)])
        .limit(clamped_limit)
    ).to_list(length=clamped_limit)
    return {
        "source": "geo_grid",
        "total_cells": total_cells,
        "cells": [serialize_bson(d) for d in docs],
    }
