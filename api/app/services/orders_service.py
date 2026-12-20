"""Order explorer (keyset cursor pagination, facets, CSV streaming) and order detail."""

from __future__ import annotations

import base64
import binascii
import csv
import hashlib
import io
import re
from datetime import datetime, timezone
from typing import Any, AsyncIterator

import orjson
from cryptography.fernet import Fernet, InvalidToken
from pymongo import ASCENDING, DESCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.db import (
    combine_filters,
    resolve_approved_source_context,
    serialize_bson,
    source_lineage_filter,
)
from app.ml.predictor import (
    ServingBundle,
    predict_record_with_shap,
    serving_bundle_matches_source,
    serving_bundle_shap_filter,
)
from app.pseudonym import order_detail_reference, order_reference, validate_pseudonym_config
from app.research_views import SHAP_ORDER_PROJECTION

SORT_FIELDS: dict[str, str] = {
    "purchase_timestamp": "date",
    "total_price": "float",
    "total_freight": "float",
    "max_distance_km": "float",
    "delivery_days": "float",
    "delay_days": "int",
    "review_score": "int",
    "risk_score": "float",
}

RISK_POPULATION_LABELS = {
    "M0": "M0 · review 1–2 sao so với 4–5 sao; loại 3 sao",
    "M1": "M1/Y_main · review 1–2 sao so với 3–5 sao",
    "Y_main": "Y_main · review 1–2 sao so với 3–5 sao",
}
CURSOR_TTL_SECONDS = 3_600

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
    "risk_model_id": 1,
    "risk_bundle_hash": 1,
    "risk_feature_version": 1,
    "risk_data_version": 1,
    "risk_target": 1,
    "risk_population_label": 1,
    "risk_evidence": 1,
    "alert": 1,
}

PREDICTION_DETAIL_PROJECTION = {
    "_id": 0,
    "order_id": 1,
    "run_id": 1,
    "model_id": 1,
    "model_name": 1,
    "model_family": 1,
    "split": 1,
    "target": 1,
    "scenario": 1,
    "variant": 1,
    "risk_score": 1,
    "raw_risk_score": 1,
    "y_pred": 1,
    "alert": 1,
    "threshold": 1,
    "brier_score": 1,
    "bundle_hash": 1,
    "risk_bundle_hash": 1,
    "feature_version": 1,
    "risk_feature_version": 1,
    "data_version": 1,
    "risk_data_version": 1,
}


def encode_cursor(
    sort_value: Any,
    last_id: str,
    risk_version: dict[str, str] | None = None,
    cursor_secret: str | None = None,
) -> str:
    """Encode an order-list cursor; application list calls must provide the secret.

    The no-secret branch preserves the legacy unit-level helper format only. The
    list service rejects a missing pseudonym secret before it can issue a cursor.
    """
    serialized_val = serialize_bson(sort_value)
    payload_data: dict[str, Any] = {"v": serialized_val, "id": last_id}
    if risk_version is not None:
        payload_data["risk_version"] = risk_version
    payload = orjson.dumps(payload_data)
    if cursor_secret:
        cipher = _cursor_cipher(cursor_secret)
        return cipher.encrypt(payload).decode("ascii")
    return base64.urlsafe_b64encode(payload).decode("ascii")


def _cursor_cipher(secret: str) -> Fernet:
    if len(secret.encode("utf-8")) < 32:
        raise ValueError("Cursor encryption is not configured with a strong secret.")
    key_material = hashlib.sha256(
        b"olist-research-order-cursor:v1\0" + secret.encode("utf-8")
    ).digest()
    return Fernet(base64.urlsafe_b64encode(key_material))


def decode_cursor(
    cursor: str,
    field_type: str,
    cursor_secret: str | None = None,
) -> tuple[Any, str, dict[str, str] | None]:
    """Decode a cursor; HTTP order-list callers always use the encrypted branch.

    The no-secret branch exists only for legacy direct helper round-trips. Never
    pass untrusted API cursors through it.
    """
    try:
        raw = (
            _cursor_cipher(cursor_secret).decrypt(cursor.encode("ascii"), ttl=CURSOR_TTL_SECONDS)
            if cursor_secret
            else base64.urlsafe_b64decode(cursor.encode("ascii"))
        )
        data = orjson.loads(raw)
    except (InvalidToken, binascii.Error, UnicodeEncodeError, orjson.JSONDecodeError, ValueError, KeyError, TypeError) as exc:
        raise ValueError("Cursor không hợp lệ hoặc đã hết hiệu lực; hãy tải lại trang đầu.") from exc
    val = data.get("v")
    last_id = str(data["id"])
    risk_version = data.get("risk_version")
    if val is not None and field_type == "date" and isinstance(val, str):
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        val = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return val, last_id, risk_version if isinstance(risk_version, dict) else None


def _explanation_lineage_status(
    prediction: dict[str, Any] | None,
    explanation: dict[str, Any] | None,
) -> str | None:
    """Return a fail-closed status unless score and SHAP share complete lineage."""
    if not prediction or not explanation:
        return "MODEL_LINEAGE_UNVERIFIED"

    lineage_fields = (
        ("model_id", "run_id"),
        ("bundle_hash", "risk_bundle_hash"),
        ("feature_version", "risk_feature_version"),
        ("data_version", "risk_data_version"),
    )
    for aliases in lineage_fields:
        prediction_value = next(
            (
                prediction.get(field).strip()
                for field in aliases
                if isinstance(prediction.get(field), str) and prediction[field].strip()
            ),
            None,
        )
        explanation_value = next(
            (
                explanation.get(field).strip()
                for field in aliases
                if isinstance(explanation.get(field), str) and explanation[field].strip()
            ),
            None,
        )
        if prediction_value is None or explanation_value is None:
            return "MODEL_LINEAGE_UNVERIFIED"
        if prediction_value != explanation_value:
            return "MODEL_VERSION_MISMATCH"

    return None


async def risk_model_options(
    collection: Any,
    resolved_source: str,
    max_time_ms: int,
    source_filter: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """List internally consistent, fully versioned model cohorts available for ranking."""
    if resolved_source != "orders_view":
        return []

    eligible = {
        "risk_score": {"$type": "number"},
        "risk_model_id": {"$type": "string"},
        "risk_bundle_hash": {"$type": "string"},
        "risk_feature_version": {"$type": "string"},
        "risk_data_version": {"$type": "string"},
        "risk_target": {"$type": "string"},
        "risk_population_label": {"$type": "string"},
        "risk_evidence": {"$type": "string"},
    }
    metadata_fields = {
        "bundle_hash": "$risk_bundle_hash",
        "feature_version": "$risk_feature_version",
        "data_version": "$risk_data_version",
        "target": "$risk_target",
        "population_label": "$risk_population_label",
        "evidence": "$risk_evidence",
    }
    pipeline = [
        {"$match": combine_filters(source_filter or {}, eligible)},
        {
            "$group": {
                "_id": "$risk_model_id",
                **{key: {"$addToSet": value} for key, value in metadata_fields.items()},
                "scored_count": {"$sum": 1},
            }
        },
        {"$sort": {"_id": 1}},
    ]
    cursor = await collection.aggregate(pipeline, maxTimeMS=max_time_ms, allowDiskUse=True)
    rows = await cursor.to_list(length=None)
    options: list[dict[str, Any]] = []
    for row in rows:
        model_id = row.get("_id")
        if not isinstance(model_id, str) or not model_id:
            continue
        metadata = {
            key: str(row[key][0]) if len(row.get(key, [])) == 1 else None
            for key in metadata_fields
        }
        is_consistent = all(bool(metadata[key]) for key in metadata_fields)
        target = metadata["target"]
        if target == "M0":
            reviewed_population = {"review_score": {"$in": [1, 2, 4, 5]}}
        elif target in {"M1", "Y_main"}:
            reviewed_population = {"review_score": {"$in": [1, 2, 3, 4, 5]}}
        else:
            reviewed_population = None
        selectable = (
            is_consistent
            and reviewed_population is not None
            and metadata["population_label"] == RISK_POPULATION_LABELS[target]
        )
        options.append(
            {
                "model_id": model_id,
                **metadata,
                "scored_count": int(row.get("scored_count", 0)) if selectable else 0,
                "selectable": selectable,
            }
        )
    return options


async def risk_sort_context(
    collection: Any,
    resolved_source: str,
    requested_model_id: str | None,
    requested_bundle_hash: str | None,
    max_time_ms: int,
    source_filter: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str | None, str | None, str | None, str | None, str | None, str | None, str | None]:
    """Lock one risk ranking to a complete bundle/feature/data and label context."""
    if resolved_source != "orders_view":
        raise ValueError("Sắp xếp theo rủi ro cần nguồn orders_view đã có lineage mô hình.")
    if requested_model_id and requested_bundle_hash:
        selected_doc = await collection.find_one(
            combine_filters(source_filter or {}, {
                "risk_score": {"$type": "number"},
                "risk_model_id": requested_model_id,
                "risk_bundle_hash": requested_bundle_hash,
                "risk_feature_version": {"$type": "string"},
                "risk_data_version": {"$type": "string"},
                "risk_target": {"$type": "string"},
                "risk_population_label": {"$type": "string"},
                "risk_evidence": {"$type": "string"},
            }),
            {
                "_id": 0,
                "risk_model_id": 1,
                "risk_bundle_hash": 1,
                "risk_feature_version": 1,
                "risk_data_version": 1,
                "risk_target": 1,
                "risk_population_label": 1,
                "risk_evidence": 1,
            },
            max_time_ms=max_time_ms,
        )
        if selected_doc is None:
            raise ValueError("Phiên bản model/bundle đã chọn không còn hợp lệ; hãy chọn lại.")
        selected = {
            "model_id": selected_doc["risk_model_id"],
            "bundle_hash": selected_doc["risk_bundle_hash"],
            "feature_version": selected_doc["risk_feature_version"],
            "data_version": selected_doc["risk_data_version"],
            "target": selected_doc["risk_target"],
            "population_label": selected_doc["risk_population_label"],
            "evidence": selected_doc["risk_evidence"],
        }
        if not all(str(value).strip() for value in selected.values()):
            raise ValueError("Lineage của model/bundle chưa đầy đủ để xếp hạng.")
        if selected["target"] not in {"M0", "M1", "Y_main"}:
            raise ValueError(f"Không thể xếp hạng target `{selected['target']}`.")
        if selected["population_label"] != RISK_POPULATION_LABELS[selected["target"]]:
            raise ValueError("Nhãn quần thể không khớp với target của model đã chọn.")
    else:
        options = await risk_model_options(
            collection, resolved_source, max_time_ms, source_filter=source_filter
        )
        selectable = [item for item in options if item["selectable"]]
        if not selectable:
            raise ValueError("Không có risk_score với bundle, feature, data và nhãn nhất quán để xếp hạng.")
        if requested_model_id is None:
            if len(selectable) != 1:
                raise ValueError("Nguồn có nhiều phiên bản model; hãy chọn một model trước khi xếp hạng.")
            selected = selectable[0]
        else:
            selected = next((item for item in selectable if item["model_id"] == requested_model_id), None)
            if selected is None:
                raise ValueError("Phiên bản model đã chọn không còn hợp lệ; hãy chọn lại model.")

    target = selected["target"]
    reviewed_population = (
        {"review_score": {"$in": [1, 2, 4, 5]}}
        if target == "M0"
        else {"review_score": {"$in": [1, 2, 3, 4, 5]}}
    )
    return (
        reviewed_population,
        selected["model_id"],
        target,
        selected["population_label"],
        selected["evidence"],
        selected["bundle_hash"],
        selected["feature_version"],
        selected["data_version"],
    )


def build_keyset_condition(
    sort_by: str,
    sort_dir: str,
    cursor_token: str | None,
    risk_version: dict[str, str] | None = None,
    cursor_secret: str | None = None,
) -> dict[str, Any] | None:
    if not cursor_token:
        return None
    field_type = SORT_FIELDS[sort_by]
    val, last_id, cursor_risk_version = decode_cursor(cursor_token, field_type, cursor_secret)
    op = "$gt" if sort_dir == "asc" else "$lt"

    if risk_version is not None and sort_by != "risk_score" and cursor_risk_version != risk_version:
        raise ValueError("Cursor không cùng nguồn, phiên bản hoặc bộ lọc; hãy tải lại trang đầu.")

    if sort_by == "risk_score":
        if sort_dir != "desc":
            raise ValueError("Risk score chỉ hỗ trợ xếp hạng giảm dần.")
        if not risk_version or cursor_risk_version != risk_version:
            raise ValueError("Cursor rủi ro không còn cùng phiên bản model; hãy tải lại trang đầu.")
        if val is None:
            return {"__risk_sort_score": None, "order_id": {"$gt": last_id}}
        return {
            "$or": [
                {"__risk_sort_score": {"$lt": val}},
                {"__risk_sort_score": val, "order_id": {"$gt": last_id}},
                {"__risk_sort_score": None},
            ]
        }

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
    risk_model_id: str | None = None,
    risk_bundle_hash: str | None = None,
    source_data_version: str = "1",
    pseudonym_secret: str | None = None,
    pseudonym_namespace: str | None = None,
    detail_reference_key_namespace: str | None = None,
    **filters: Any,
) -> dict[str, Any]:
    if sort_by not in SORT_FIELDS:
        raise ValueError(f"Unsupported sort_by field: {sort_by}")
    if sort_by == "risk_score" and sort_dir != "desc":
        raise ValueError("Risk score chỉ hỗ trợ xếp hạng giảm dần.")
    direction = DESCENDING if sort_dir == "desc" else ASCENDING
    sort_dir_norm = "desc" if sort_dir == "desc" else "asc"
    clamped_limit = max(1, min(int(limit), 200))
    offset = ((page_number or 1) - 1) * clamped_limit

    source_context = await resolve_approved_source_context(db, source)
    coll_name = source_context["feature_collection"]
    resolved_source = source_context["source"]
    if pseudonym_secret is None:
        raise ValueError("Research order pseudonymization is required for this list.")
    validate_pseudonym_config(pseudonym_secret, pseudonym_namespace or "")
    coll = db[coll_name]

    if filters.get("q") and str(filters["q"]).strip():
        raise ValueError("Tìm kiếm bằng mã đơn Olist gốc đã bị tắt trong danh sách giả danh.")
    user_filter = build_orders_filter(**filters)
    base_filter = combine_filters(
        source_lineage_filter(source_context, "feature"),
        user_filter,
    )
    risk_model = risk_target = risk_population = risk_evidence = None
    risk_bundle = risk_feature = risk_data = None
    risk_source_data = None
    risk_version: dict[str, str] | None = None
    if sort_by == "risk_score":
        (
            risk_filter,
            risk_model,
            risk_target,
            risk_population,
            risk_evidence,
            risk_bundle,
            risk_feature,
            risk_data,
        ) = await risk_sort_context(
            coll, resolved_source, risk_model_id, risk_bundle_hash, max_time_ms,
            source_filter=source_lineage_filter(source_context, "feature"),
        )
        base_filter = {"$and": [base_filter, risk_filter]} if base_filter else risk_filter
        if risk_model is not None:
            risk_source_data = str(source_data_version)
            risk_version = {
                "model_id": risk_model,
                "bundle_hash": str(risk_bundle),
                "feature_version": str(risk_feature),
                "data_version": str(risk_data),
                "source_data_version": str(source_data_version),
                "target": str(risk_target),
                "population_label": str(risk_population),
                "evidence": str(risk_evidence),
                "filter_hash": hashlib.sha256(
                    orjson.dumps(serialize_bson(base_filter), option=orjson.OPT_SORT_KEYS)
                ).hexdigest(),
            }

    filter_hash = hashlib.sha256(
        orjson.dumps(serialize_bson(base_filter), option=orjson.OPT_SORT_KEYS)
    ).hexdigest()
    cursor_context = {
        "source": resolved_source,
        "pseudonym_namespace": str(pseudonym_namespace),
        "source_data_version": str(source_data_version),
        "sort_by": sort_by,
        "sort_dir": sort_dir_norm,
        "filter_hash": filter_hash,
    }
    if risk_version is not None:
        cursor_context.update(risk_version)

    keyset = build_keyset_condition(
        sort_by, sort_dir_norm, cursor_token, cursor_context, pseudonym_secret
    )
    if base_filter and keyset:
        query: dict[str, Any] = {"$and": [base_filter, keyset]}
    elif keyset:
        query = keyset
    else:
        query = base_filter

    total_is_estimate = False
    can_use_registered_count = not user_filter and page_number is None and sort_by != "risk_score"
    if can_use_registered_count:
        total_matching = int(source_context["feature_row_count"])
    else:
        total_matching = int(await coll.count_documents(base_filter, maxTimeMS=max_time_ms))

    risk_scored_matching: int | None = None
    if sort_by == "risk_score" and risk_model is not None:
        scored_filter: dict[str, Any] = {
            "risk_score": {"$type": "number"},
            "risk_model_id": risk_model,
            "risk_bundle_hash": risk_bundle,
            "risk_feature_version": risk_feature,
            "risk_data_version": risk_data,
            "risk_target": risk_target,
            "risk_population_label": risk_population,
            "risk_evidence": risk_evidence,
        }
        scored_query = {"$and": [base_filter, scored_filter]} if base_filter else scored_filter
        risk_scored_matching = int(
            await coll.count_documents(scored_query, maxTimeMS=max_time_ms)
        )

    docs = []
    if page_number is None or offset < total_matching:
        if sort_by == "risk_score":
            score_matches_version = {
                "$and": [
                    {"$eq": ["$risk_model_id", risk_model]},
                    {"$eq": ["$risk_bundle_hash", risk_bundle]},
                    {"$eq": ["$risk_feature_version", risk_feature]},
                    {"$eq": ["$risk_data_version", risk_data]},
                    {"$eq": ["$risk_target", risk_target]},
                    {"$eq": ["$risk_population_label", risk_population]},
                    {"$eq": ["$risk_evidence", risk_evidence]},
                    {"$isNumber": "$risk_score"},
                ]
            }
            pipeline: list[dict[str, Any]] = []
            if base_filter:
                pipeline.append({"$match": base_filter})
            pipeline.extend(
                [
                    {
                        "$set": {
                            "__risk_sort_score": {
                                "$cond": [score_matches_version, "$risk_score", None]
                            }
                        }
                    },
                    {
                        "$set": {
                            "risk_score": "$__risk_sort_score",
                            "alert": {
                                "$cond": [score_matches_version, "$alert", None]
                            },
                        }
                    },
                ]
            )
            if keyset:
                pipeline.append({"$match": keyset})
            pipeline.extend(
                [
                    {"$sort": {"__risk_sort_score": -1, "order_id": 1}},
                    {"$skip": offset},
                    {"$limit": clamped_limit + 1},
                    {
                        "$project": {
                            **ORDER_LIST_PROJECTION,
                            "_id": 1,
                            "__risk_sort_score": 1,
                        }
                    },
                ]
            )
            cursor = await coll.aggregate(pipeline, maxTimeMS=max_time_ms, allowDiskUse=True)
            docs = await cursor.to_list(length=clamped_limit + 1)
        else:
            sort_spec = [(sort_by, direction)]
            sort_spec.append(("_id", direction))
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
        sort_key = "__risk_sort_score" if sort_by == "risk_score" else sort_by
        cursor_id = (
            str(last_doc.get("order_id"))
            if sort_by == "risk_score"
            else str(last_doc["_id"])
        )
        next_cursor = encode_cursor(
            last_doc.get(sort_key), cursor_id, cursor_context, pseudonym_secret
        )

    items = []
    for doc in page_docs:
        serialized = serialize_bson(doc)
        serialized.pop("_id", None)
        serialized.pop("__risk_sort_score", None)
        raw_order_id = serialized.pop("order_id", None)
        if not isinstance(raw_order_id, str) or not raw_order_id:
            raise ValueError("Order feature row is missing its Olist order identifier.")
        serialized["order_ref"] = order_reference(
            raw_order_id,
            source=resolved_source,
            namespace=str(pseudonym_namespace),
            secret=pseudonym_secret,
        )
        serialized["detail_ref"] = order_detail_reference(
            raw_order_id,
            source=resolved_source,
            data_version=str(source_data_version),
            namespace=str(pseudonym_namespace),
            secret=pseudonym_secret,
            key_namespace=detail_reference_key_namespace,
        )
        items.append(serialized)

    return {
        "source": resolved_source,
        "collection": coll_name,
        "limit": clamped_limit,
        "sort_by": sort_by,
        "sort_dir": sort_dir_norm,
        "risk_model_id": risk_model,
        "risk_bundle_hash": risk_bundle,
        "risk_feature_version": risk_feature,
        "risk_data_version": risk_data,
        "risk_source_data_version": risk_source_data,
        "risk_target": risk_target,
        "risk_population_label": risk_population,
        "risk_evidence": risk_evidence,
        "risk_scored_matching": risk_scored_matching,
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
    source_context = await resolve_approved_source_context(db, source)
    coll_name = source_context["feature_collection"]
    resolved_source = source_context["source"]
    base_filter = combine_filters(
        source_lineage_filter(source_context, "feature"),
        build_orders_filter(**filters),
    )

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
    risk_model_id: str | None = None,
    risk_bundle_hash: str | None = None,
    **filters: Any,
) -> AsyncIterator[bytes]:
    if sort_by not in SORT_FIELDS:
        sort_by = "purchase_timestamp"
    if sort_by == "risk_score" and sort_dir != "desc":
        raise ValueError("Risk score chỉ hỗ trợ xếp hạng giảm dần.")
    direction = DESCENDING if sort_dir == "desc" else ASCENDING
    source_context = await resolve_approved_source_context(db, source)
    coll_name = source_context["feature_collection"]
    resolved_source = source_context["source"]
    coll = db[coll_name]
    base_filter = combine_filters(
        source_lineage_filter(source_context, "feature"),
        build_orders_filter(**filters),
    )
    risk_lineage: tuple[str | None, ...] = (None,) * 7
    if sort_by == "risk_score":
        (
            risk_filter,
            selected_model,
            target,
            population_label,
            evidence,
            bundle_hash,
            feature_version,
            data_version,
        ) = await risk_sort_context(
            coll, resolved_source, risk_model_id, risk_bundle_hash, max_time_ms,
            source_filter=source_lineage_filter(source_context, "feature"),
        )
        risk_lineage = (
            selected_model,
            target,
            population_label,
            evidence,
            bundle_hash,
            feature_version,
            data_version,
        )
        base_filter = {"$and": [base_filter, risk_filter]} if base_filter else risk_filter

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
        "risk_score",
        "risk_model_id",
        "risk_bundle_hash",
        "risk_feature_version",
        "risk_data_version",
        "risk_target",
        "risk_population_label",
        "risk_evidence",
    ]
    projection = {col: 1 for col in columns}
    projection["_id"] = 0

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    yield ("\ufeff" + buf.getvalue()).encode("utf-8")

    if sort_by == "risk_score":
        (
            selected_model,
            target,
            population_label,
            evidence,
            bundle_hash,
            feature_version,
            data_version,
        ) = risk_lineage
        matches_version = {
            "$and": [
                {"$eq": ["$risk_model_id", selected_model]},
                {"$eq": ["$risk_bundle_hash", bundle_hash]},
                {"$eq": ["$risk_feature_version", feature_version]},
                {"$eq": ["$risk_data_version", data_version]},
                {"$eq": ["$risk_target", target]},
                {"$eq": ["$risk_population_label", population_label]},
                {"$eq": ["$risk_evidence", evidence]},
                {"$isNumber": "$risk_score"},
            ]
        }
        pipeline: list[dict[str, Any]] = []
        if base_filter:
            pipeline.append({"$match": base_filter})
        pipeline.extend(
            [
                {
                    "$set": {
                        "__risk_sort_score": {
                            "$cond": [matches_version, "$risk_score", None]
                        }
                    }
                },
                {"$set": {"risk_score": "$__risk_sort_score"}},
                {"$sort": {"__risk_sort_score": -1, "order_id": 1}},
                {"$limit": max_rows},
                {"$project": projection},
            ]
        )
        cursor = await coll.aggregate(pipeline, maxTimeMS=max_time_ms, allowDiskUse=True)
    else:
        sort_spec = [(sort_by, direction)]
        sort_spec.append(("_id", direction))
        cursor = (
            coll.find(base_filter, projection, max_time_ms=max_time_ms, batch_size=500)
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
    source_context = await resolve_approved_source_context(db, source)
    if serving_bundle is not None and not serving_bundle_matches_source(serving_bundle, source_context):
        serving_bundle = None
    orders_coll = source_context["orders_collection"]
    feature_coll = source_context["feature_collection"]
    dimension_prefix = "clean_" if source_context["variant"] == "clean" else ""
    raw_filter = source_lineage_filter(source_context)
    feature_filter = source_lineage_filter(source_context, "feature")
    names = set(await db.list_collection_names())

    doc = await db[orders_coll].find_one(
        {"_id": order_id, **raw_filter}, max_time_ms=max_time_ms
    )
    if doc is None:
        doc = await db[orders_coll].find_one(
            {"order_id": order_id, **raw_filter}, max_time_ms=max_time_ms
        )
    if doc is None:
        return None

    serialized = serialize_bson(doc)
    items = serialized.get("items") or []

    product_ids = list({item.get("product_id") for item in items if item.get("product_id")})
    seller_ids = list({item.get("seller_id") for item in items if item.get("seller_id")})

    products_map: dict[str, dict[str, Any]] = {}
    products_collection = f"{dimension_prefix}products"
    sellers_collection = f"{dimension_prefix}sellers"
    if product_ids and products_collection in names:
        async for prod in db[products_collection].find(
            {"_id": {"$in": product_ids}, **raw_filter},
            {"_id": 1, "category": 1, "weight_g": 1, "photos_qty": 1},
            max_time_ms=max_time_ms,
        ):
            products_map[str(prod["_id"])] = serialize_bson(prod)

    sellers_map: dict[str, dict[str, Any]] = {}
    if seller_ids and sellers_collection in names:
        async for seller in db[sellers_collection].find(
            {"_id": {"$in": seller_ids}, **raw_filter},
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

    feat_doc = await db[feature_coll].find_one(
        {
            "$and": [
                {"$or": [{"_id": order_id}, {"order_id": order_id}]},
                feature_filter,
            ]
        },
        {"_id": 0},
        max_time_ms=max_time_ms,
    )

    prediction = None
    repair_run_id = source_context.get("repair_run_id")
    prediction_filter = (
        combine_filters(feature_filter, {"repair_run_id": repair_run_id})
        if isinstance(repair_run_id, str) and repair_run_id
        else None
    )
    if "predictions" in names and prediction_filter is not None:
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
                    **feature_filter,
                },
            )
        pred_doc = None
        for q in pred_candidates:
            pred_doc = await db["predictions"].find_one(
                combine_filters(q, prediction_filter), PREDICTION_DETAIL_PROJECTION, max_time_ms=max_time_ms
            )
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
    bundle_shap_filter = (
        serving_bundle_shap_filter(serving_bundle, source_context)
        if serving_bundle is not None
        else None
    )
    if "shap_values" in names and bundle_shap_filter is not None:
        raw_shap = await db["shap_values"].find_one(
            {"$and": [{"order_id": order_id}, feature_filter, bundle_shap_filter]},
            SHAP_ORDER_PROJECTION,
            max_time_ms=max_time_ms,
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
            "feature_version": live["feature_version"],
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
