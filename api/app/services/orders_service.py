"""Order explorer (keyset cursor pagination, facets, CSV streaming) and order detail."""

from __future__ import annotations

import base64
import csv
import io
import re
from datetime import datetime, timezone
from typing import Any, AsyncIterator

import orjson
from pymongo import ASCENDING, DESCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.db import resolve_feature_collection, resolve_orders_collection, serialize_bson
from app.ml.predictor import ServingBundle, predict_record_with_shap

SORT_FIELDS: dict[str, str] = {
    "purchase_timestamp": "date",
    "total_price": "float",
    "total_freight": "float",
    "max_distance_km": "float",
    "delivery_days": "float",
    "delay_days": "int",
    "review_score": "int",
    "order_id": "str",
}

ORDER_LIST_PROJECTION = {
    "_id": 1,
    "order_id": 1,
    "source_collection": 1,
    "order_status": 1,
    "customer_state": 1,
    "purchase_timestamp": 1,
    "item_count": 1,
    "seller_count": 1,
    "total_price": 1,
    "total_freight": 1,
    "max_distance_km": 1,
    "most_expensive_item_category": 1,
    "same_state_flag": 1,
    "est_days": 1,
    "delivery_days": 1,
    "delay_days": 1,
    "is_late": 1,
    "review_score": 1,
    "low_score_m0": 1,
    "low_score_m1": 1,
    "main_payment_method": 1,
    "max_installments": 1,
    "risk_score": 1,
    "alert": 1,
}


def encode_cursor(sort_value: Any, last_id: str) -> str:
    serialized_val = serialize_bson(sort_value)
    payload = orjson.dumps({"v": serialized_val, "id": last_id})
    return base64.urlsafe_b64encode(payload).decode("ascii")


def decode_cursor(cursor: str, field_type: str) -> tuple[Any, str]:
    raw = base64.urlsafe_b64decode(cursor.encode("ascii"))
    data = orjson.loads(raw)
    val = data.get("v")
    last_id = str(data["id"])
    if val is not None and field_type == "date" and isinstance(val, str):
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        val = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return val, last_id


def _explanation_lineage_status(
    prediction: dict[str, Any] | None,
    explanation: dict[str, Any] | None,
) -> str | None:
    """Return a fail-closed status unless score and SHAP share a known bundle."""
    if not prediction or not explanation:
        return "MODEL_LINEAGE_UNVERIFIED"

    prediction_model = prediction.get("model_id") or prediction.get("run_id")
    explanation_model = explanation.get("model_id") or explanation.get("run_id")
    prediction_hash = prediction.get("bundle_hash")
    explanation_hash = explanation.get("bundle_hash")

    if prediction_model and explanation_model and prediction_model != explanation_model:
        return "MODEL_VERSION_MISMATCH"
    if prediction_hash and explanation_hash and prediction_hash != explanation_hash:
        return "MODEL_VERSION_MISMATCH"
    if not prediction_model or not explanation_model or not prediction_hash or not explanation_hash:
        return "MODEL_LINEAGE_UNVERIFIED"
    return None


def build_keyset_condition(
    sort_by: str, sort_dir: str, cursor_token: str | None
) -> dict[str, Any] | None:
    if not cursor_token:
        return None
    field_type = SORT_FIELDS[sort_by]
    val, last_id = decode_cursor(cursor_token, field_type)
    op = "$gt" if sort_dir == "asc" else "$lt"

    if sort_by == "order_id":
        return {"_id": {op: last_id}}

    if val is None:
        if sort_dir == "asc":
            return {
                "$or": [
                    {sort_by: None, "_id": {op: last_id}},
                    {sort_by: {"$ne": None}},
                ]
            }
        return {sort_by: None, "_id": {op: last_id}}

    if sort_dir == "desc":
        return {
            "$or": [
                {sort_by: {"$lt": val}},
                {sort_by: val, "_id": {"$lt": last_id}},
                {sort_by: None},
            ]
        }
    return {
        "$or": [
            {sort_by: {"$gt": val}},
            {sort_by: val, "_id": {"$gt": last_id}},
        ]
    }


def _parse_date_bound(value: str | None, end_of_day: bool) -> datetime | None:
    if not value:
        return None
    cleaned = value.strip()
    if len(cleaned) == 10:
        suffix = "T23:59:59.999999+00:00" if end_of_day else "T00:00:00+00:00"
        return datetime.fromisoformat(cleaned + suffix)
    dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def build_orders_filter(
    q: str | None = None,
    delivery_status: str | None = None,
    review_scores: list[int] | None = None,
    customer_state: str | None = None,
    category: str | None = None,
    payment_method: str | None = None,
    multi_seller_only: bool = False,
    date_from: str | None = None,
    date_to: str | None = None,
    min_distance: float | None = None,
    max_distance: float | None = None,
) -> dict[str, Any]:
    clauses: list[dict[str, Any]] = []
    if q and q.strip():
        needle = q.strip().lower()
        if len(needle) == 32 and re.fullmatch(r"[0-9a-f]{32}", needle):
            clauses.append({"order_id": needle})
        else:
            clauses.append({"order_id": {"$regex": f"^{re.escape(needle)}"}})

    if delivery_status == "late":
        clauses.append({"is_late": 1})
    elif delivery_status == "on_time":
        clauses.append({"is_late": 0})
    elif delivery_status == "missing":
        clauses.append({"is_late": None})

    if review_scores:
        valid_scores = [int(s) for s in review_scores if 1 <= int(s) <= 5]
        if valid_scores:
            clauses.append({"review_score": {"$in": valid_scores}})

    if customer_state:
        clauses.append({"customer_state": customer_state.strip().upper()})

    if category:
        clauses.append({"most_expensive_item_category": category.strip()})

    if payment_method:
        clauses.append({"main_payment_method": payment_method.strip()})

    if multi_seller_only:
        clauses.append({"seller_count": {"$gte": 2}})

    start_dt = _parse_date_bound(date_from, end_of_day=False)
    end_dt = _parse_date_bound(date_to, end_of_day=True)
    if start_dt or end_dt:
        ts_query: dict[str, Any] = {}
        if start_dt:
            ts_query["$gte"] = start_dt
        if end_dt:
            ts_query["$lte"] = end_dt
        clauses.append({"purchase_timestamp": ts_query})

    if min_distance is not None or max_distance is not None:
        dist_query: dict[str, Any] = {}
        if min_distance is not None:
            dist_query["$gte"] = float(min_distance)
        if max_distance is not None:
            dist_query["$lte"] = float(max_distance)
        clauses.append({"max_distance_km": dist_query})

    if not clauses:
        return {}
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


async def list_orders(
    db: AsyncDatabase,
    source: str | None = None,
    limit: int = 50,
    sort_by: str = "purchase_timestamp",
    sort_dir: str = "desc",
    cursor_token: str | None = None,
    max_time_ms: int = 10_000,
    page_number: int | None = None,
    **filters: Any,
) -> dict[str, Any]:
    if sort_by not in SORT_FIELDS:
        raise ValueError(f"Unsupported sort_by field: {sort_by}")
    direction = DESCENDING if sort_dir == "desc" else ASCENDING
    sort_dir_norm = "desc" if sort_dir == "desc" else "asc"
    clamped_limit = max(1, min(int(limit), 200))
    offset = ((page_number or 1) - 1) * clamped_limit

    coll_name, resolved_source = await resolve_feature_collection(db, source)
    coll = db[coll_name]

    base_filter = build_orders_filter(**filters)
    keyset = build_keyset_condition(sort_by, sort_dir_norm, cursor_token)
    if base_filter and keyset:
        query: dict[str, Any] = {"$and": [base_filter, keyset]}
    elif keyset:
        query = keyset
    else:
        query = base_filter

    sort_spec = [(sort_by, direction)]
    if sort_by != "order_id":
        sort_spec.append(("_id", direction))

    total_is_estimate = not base_filter and page_number is None
    if total_is_estimate:
        total_matching = int(await coll.estimated_document_count())
    else:
        total_matching = int(await coll.count_documents(base_filter, maxTimeMS=max_time_ms))

    docs = []
    if page_number is None or offset < total_matching:
        docs = await (
            coll.find(query, ORDER_LIST_PROJECTION, max_time_ms=max_time_ms)
            .sort(sort_spec)
            .skip(offset)
            .limit(clamped_limit + 1)
        ).to_list(length=clamped_limit + 1)

    has_more = len(docs) > clamped_limit
    page_docs = docs[:clamped_limit]

    next_cursor = None
    if has_more and page_docs:
        last_doc = page_docs[-1]
        sort_key = "order_id" if sort_by == "order_id" else sort_by
        next_cursor = encode_cursor(last_doc.get(sort_key), str(last_doc["_id"]))

    items = []
    for doc in page_docs:
        serialized = serialize_bson(doc)
        serialized.pop("_id", None)
        items.append(serialized)

    return {
        "source": resolved_source,
        "collection": coll_name,
        "limit": clamped_limit,
        "sort_by": sort_by,
        "sort_dir": sort_dir_norm,
        "next_cursor": next_cursor,
        "has_more": has_more,
        "total_matching": total_matching,
        "total_is_estimate": total_is_estimate,
        "items": items,
    }


async def get_orders_facets(
    db: AsyncDatabase,
    source: str | None = None,
    max_time_ms: int = 10_000,
    **filters: Any,
) -> dict[str, Any]:
    coll_name, resolved_source = await resolve_feature_collection(db, source)
    base_filter = build_orders_filter(**filters)

    pipeline: list[dict[str, Any]] = []
    if base_filter:
        pipeline.append({"$match": base_filter})
    pipeline.append(
        {
            "$facet": {
                "customer_states": [
                    {"$match": {"customer_state": {"$ne": None}}},
                    {"$group": {"_id": "$customer_state", "count": {"$sum": 1}}},
                    {"$sort": {"count": -1, "_id": 1}},
                    {"$limit": 30},
                ],
                "categories": [
                    {"$match": {"most_expensive_item_category": {"$ne": None}}},
                    {"$group": {"_id": "$most_expensive_item_category", "count": {"$sum": 1}}},
                    {"$sort": {"count": -1, "_id": 1}},
                    {"$limit": 35},
                ],
                "payment_methods": [
                    {"$match": {"main_payment_method": {"$ne": None}}},
                    {"$group": {"_id": "$main_payment_method", "count": {"$sum": 1}}},
                    {"$sort": {"count": -1, "_id": 1}},
                ],
                "delivery_statuses": [
                    {
                        "$group": {
                            "_id": {
                                "$switch": {
                                    "branches": [
                                        {"case": {"$eq": ["$is_late", 1]}, "then": "late"},
                                        {"case": {"$eq": ["$is_late", 0]}, "then": "on_time"},
                                    ],
                                    "default": "missing",
                                }
                            },
                            "count": {"$sum": 1},
                        }
                    },
                    {"$sort": {"count": -1}},
                ],
                "review_scores": [
                    {"$match": {"review_score": {"$ne": None}}},
                    {"$group": {"_id": "$review_score", "count": {"$sum": 1}}},
                    {"$sort": {"_id": 1}},
                ],
            }
        }
    )

    rows = await (
        await db[coll_name].aggregate(pipeline, maxTimeMS=max_time_ms)
    ).to_list(length=1)
    facet_doc = rows[0] if rows else {}

    def _fmt(key: str) -> list[dict[str, Any]]:
        return [
            {"value": str(entry["_id"]), "count": int(entry["count"])}
            for entry in facet_doc.get(key, [])
            if entry.get("_id") is not None
        ]

    return {
        "source": resolved_source,
        "customer_states": _fmt("customer_states"),
        "categories": _fmt("categories"),
        "payment_methods": _fmt("payment_methods"),
        "delivery_statuses": _fmt("delivery_statuses"),
        "review_scores": _fmt("review_scores"),
    }


async def stream_orders_csv(
    db: AsyncDatabase,
    source: str | None = None,
    sort_by: str = "purchase_timestamp",
    sort_dir: str = "desc",
    max_rows: int = 25_000,
    max_time_ms: int = 10_000,
    **filters: Any,
) -> AsyncIterator[bytes]:
    if sort_by not in SORT_FIELDS:
        sort_by = "purchase_timestamp"
    direction = DESCENDING if sort_dir == "desc" else ASCENDING
    coll_name, _ = await resolve_feature_collection(db, source)
    base_filter = build_orders_filter(**filters)

    columns = [
        "order_id",
        "customer_state",
        "purchase_timestamp",
        "item_count",
        "seller_count",
        "total_price",
        "total_freight",
        "max_distance_km",
        "most_expensive_item_category",
        "same_state_flag",
        "est_days",
        "delivery_days",
        "delay_days",
        "is_late",
        "review_score",
        "low_score_m0",
        "low_score_m1",
        "main_payment_method",
        "max_installments",
    ]
    projection = {col: 1 for col in columns}
    projection["_id"] = 0

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    yield ("\ufeff" + buf.getvalue()).encode("utf-8")

    sort_spec = [(sort_by, direction)]
    if sort_by != "order_id":
        sort_spec.append(("_id", direction))

    cursor = (
        db[coll_name]
        .find(base_filter, projection, max_time_ms=max_time_ms, batch_size=500)
        .sort(sort_spec)
        .limit(max_rows)
    )

    chunk_lines: list[dict[str, Any]] = []
    async for doc in cursor:
        chunk_lines.append(serialize_bson(doc))
        if len(chunk_lines) >= 250:
            buf = io.StringIO()
            writer = csv.writer(buf)
            for item in chunk_lines:
                writer.writerow([item.get(c, "") for c in columns])
            yield buf.getvalue().encode("utf-8")
            chunk_lines.clear()

    if chunk_lines:
        buf = io.StringIO()
        writer = csv.writer(buf)
        for item in chunk_lines:
            writer.writerow([item.get(c, "") for c in columns])
        yield buf.getvalue().encode("utf-8")


async def get_order_detail(
    db: AsyncDatabase,
    order_id: str,
    source: str | None = None,
    max_time_ms: int = 10_000,
    serving_bundle: ServingBundle | None = None,
) -> dict[str, Any] | None:
    orders_coll = await resolve_orders_collection(db, source)
    feature_coll, _ = await resolve_feature_collection(db, source)
    names = set(await db.list_collection_names())

    doc = await db[orders_coll].find_one({"_id": order_id}, max_time_ms=max_time_ms)
    if doc is None:
        doc = await db[orders_coll].find_one({"order_id": order_id}, max_time_ms=max_time_ms)
    if doc is None:
        return None

    serialized = serialize_bson(doc)
    items = serialized.get("items") or []

    product_ids = list({item.get("product_id") for item in items if item.get("product_id")})
    seller_ids = list({item.get("seller_id") for item in items if item.get("seller_id")})

    products_map: dict[str, dict[str, Any]] = {}
    if product_ids and "products" in names:
        async for prod in db["products"].find(
            {"_id": {"$in": product_ids}},
            {"_id": 1, "category": 1, "weight_g": 1, "photos_qty": 1},
            max_time_ms=max_time_ms,
        ):
            products_map[str(prod["_id"])] = serialize_bson(prod)

    sellers_map: dict[str, dict[str, Any]] = {}
    if seller_ids and "sellers" in names:
        async for seller in db["sellers"].find(
            {"_id": {"$in": seller_ids}},
            {"_id": 1, "state": 1, "city": 1, "zip_code_prefix": 1},
            max_time_ms=max_time_ms,
        ):
            sellers_map[str(seller["_id"])] = serialize_bson(seller)

    enriched_items = []
    for item in items:
        pid = item.get("product_id")
        sid = item.get("seller_id")
        prod = products_map.get(pid or "", {})
        seller = sellers_map.get(sid or "", {})
        cat = prod.get("category") or {}
        enriched_items.append(
            {
                **item,
                "category_en": cat.get("name_en") or cat.get("name_pt"),
                "category_pt": cat.get("name_pt"),
                "weight_g": prod.get("weight_g"),
                "photos_qty": prod.get("photos_qty"),
                "seller_state": seller.get("state"),
                "seller_city": seller.get("city"),
            }
        )

    raw_feat_coll = "order_features_orders" if orders_coll == "orders" else "order_features_clean_orders"
    if raw_feat_coll in names:
        feat_doc = await db[raw_feat_coll].find_one(
            {"$or": [{"_id": order_id}, {"order_id": order_id}]},
            {"_id": 0},
            max_time_ms=max_time_ms,
        )
    else:
        feat_doc = await db[feature_coll].find_one(
            {"$or": [{"_id": order_id}, {"order_id": order_id}]},
            {"_id": 0},
            max_time_ms=max_time_ms,
        )

    prediction = None
    if "predictions" in names:
        pred_candidates: list[dict[str, Any]] = [
            {"order_id": order_id, "scenario": "A", "variant": "clean", "target": "M0"},
            {"order_id": order_id, "scenario": "A"},
            {"order_id": order_id},
        ]
        if serving_bundle is not None:
            pred_candidates.insert(
                0,
                {
                    "order_id": order_id,
                    "scenario": str(serving_bundle.metadata.get("scenario", "A")),
                    "target": str(serving_bundle.metadata.get("target", "M0")),
                    "variant": str(serving_bundle.metadata.get("variant", "clean")),
                    "model_name": serving_bundle.model_id.split("_")[0],
                },
            )
        pred_doc = None
        for q in pred_candidates:
            pred_doc = await db["predictions"].find_one(q, {"_id": 0}, max_time_ms=max_time_ms)
            if pred_doc:
                break
        if pred_doc:
            prediction = serialize_bson(pred_doc)
            if prediction.get("alert") is None:
                if prediction.get("y_pred") is not None:
                    prediction["alert"] = bool(prediction["y_pred"])
                elif (
                    prediction.get("risk_score") is not None
                    and prediction.get("threshold") is not None
                ):
                    prediction["alert"] = float(prediction["risk_score"]) >= float(
                        prediction["threshold"]
                    )
            if prediction.get("model_id") is None and prediction.get("run_id") is not None:
                prediction["model_id"] = prediction["run_id"]

    shap_doc = None
    if "shap_values" in names:
        raw_shap = await db["shap_values"].find_one(
            {"order_id": order_id}, {"_id": 0}, max_time_ms=max_time_ms
        )
        if raw_shap:
            shap_doc = serialize_bson(raw_shap)

    lineage_status = _explanation_lineage_status(prediction, shap_doc)
    if serving_bundle is not None and feat_doc is not None and lineage_status is not None:
        import anyio

        live = await anyio.to_thread.run_sync(predict_record_with_shap, serving_bundle, feat_doc)
        shared_lineage = {
            "model_id": live["model_id"],
            "bundle_hash": live["bundle_hash"],
            "data_version": live["data_version"],
        }
        prediction = {
            "source": "live_serving_model",
            **shared_lineage,
            "model_family": live["model_family"],
            "risk_score": live["risk_score"],
            "raw_risk_score": live.get("raw_risk_score"),
            "alert": live["alert"],
            "threshold": live["threshold"],
            "brier_score": live["brier_score"],
        }
        shap_doc = {
            "source": "live_serving_model",
            **shared_lineage,
            "base_value": live["base_value"],
            "raw_output": live["raw_output"],
            "shap_space": live["shap_space"],
            "contributions": live["shap_contributions"],
        }
    elif lineage_status is not None:
        if shap_doc is not None:
            shap_doc = {
                "status": lineage_status,
                "reason_code": lineage_status,
                "model_id": shap_doc.get("model_id"),
                "bundle_hash": shap_doc.get("bundle_hash"),
                "contributions": [],
            }
        elif prediction is not None:
            shap_doc = {
                "status": "SHAP_UNAVAILABLE",
                "reason_code": "NO_MATCHING_EXPLANATION",
                "contributions": [],
            }

    return {
        "order_id": serialized.get("order_id", order_id),
        "source_collection": orders_coll,
        "order_status": serialized.get("order_status"),
        "customer": serialized.get("customer"),
        "items": enriched_items,
        "payments": serialized.get("payments") or [],
        "reviews": serialized.get("reviews") or [],
        "timestamps": serialized.get("timestamps") or {},
        "features": serialize_bson(feat_doc) if feat_doc else None,
        "prediction": prediction,
        "shap_explanation": shap_doc,
    }
