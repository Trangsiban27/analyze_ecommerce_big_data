"""MongoDB document, inferred BSON schema, collection count, and index inspector."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from bson import ObjectId
from bson.decimal128 import Decimal128
from pymongo.asynchronous.database import AsyncDatabase

from app.db import serialize_bson
from app.olist_mongo_scope import OLIST_MONGO_INSPECTOR_COLLECTIONS


def bson_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, ObjectId):
        return "ObjectId"
    if isinstance(value, Decimal128):
        return "Decimal128"
    if isinstance(value, datetime):
        return "Date"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "double"
    if isinstance(value, str):
        return "string"
    return type(value).__name__


def infer_schema(document: dict[str, Any]) -> list[dict[str, str]]:
    fields: list[dict[str, str]] = []

    def visit(value: Any, path: str) -> None:
        fields.append({"field": path, "bson_type": bson_type(value)})
        if isinstance(value, dict):
            for key, child in value.items():
                visit(child, f"{path}.{key}")
        elif isinstance(value, list) and value:
            visit(value[0], f"{path}[]")

    visit(document, "$")
    return fields


async def fetch_mongo_overview(
    db: AsyncDatabase,
    database_name: str,
    max_time_ms: int = 10_000,
) -> dict[str, Any]:
    sample_doc = await db["orders"].find_one(
        {}, sort=[("order_id", 1)], max_time_ms=max_time_ms
    )
    inferred_schema = infer_schema(sample_doc) if sample_doc else []
    serialized_sample = serialize_bson(sample_doc) if sample_doc else None

    collections: list[dict[str, Any]] = []
    indexes: list[dict[str, Any]] = []

    allowed_names = sorted(
        set(
            await db.list_collection_names(
                filter={"name": {"$in": sorted(OLIST_MONGO_INSPECTOR_COLLECTIONS)}}
            )
        )
        & OLIST_MONGO_INSPECTOR_COLLECTIONS
    )
    for coll_name in allowed_names:
        coll = db[coll_name]
        count = int(await coll.estimated_document_count())
        collections.append({"collection": coll_name, "document_count": count})
        async for idx in await coll.list_indexes():
            key_str = ", ".join(
                f"{field}: {direction}" for field, direction in idx["key"].items()
            )
            indexes.append(
                {
                    "collection": coll_name,
                    "index": str(idx["name"]),
                    "keys": key_str,
                    "unique": bool(idx.get("unique", False)),
                }
            )

    return {
        "database": database_name,
        "sample_order": serialized_sample,
        "inferred_schema": inferred_schema,
        "collections": collections,
        "indexes": indexes,
    }
