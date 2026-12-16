"""Async MongoDB access helpers and BSON/JSON normalization."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.decimal128 import Decimal128
from fastapi import HTTPException
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError


class DatabaseManager:
    """Lifecycle-managed AsyncMongoClient wrapper."""

    def __init__(self, uri: str, database_name: str) -> None:
        self.uri = uri
        self.database_name = database_name
        self.client: AsyncMongoClient | None = None

    async def connect(self) -> None:
        if self.client is None:
            self.client = AsyncMongoClient(
                self.uri,
                serverSelectionTimeoutMS=3_000,
                connectTimeoutMS=3_000,
                tz_aware=True,
            )

    async def close(self) -> None:
        if self.client is not None:
            await self.client.close()
            self.client = None

    @property
    def db(self) -> AsyncDatabase:
        if self.client is None:
            raise RuntimeError("MongoDB client has not been initialized.")
        return self.client[self.database_name]

    async def ping(self) -> bool:
        if self.client is None:
            return False
        try:
            await self.client.admin.command("ping")
            return True
        except PyMongoError:
            return False

    async def security_status(self) -> dict[str, bool]:
        """Report whether this connection is authenticated with read-only rights.

        ``read_only`` in the API health response also describes the API surface,
        which has no Mongo write handlers. This check separately reports the
        effective Mongo principal so an unauthenticated connection is not
        mistaken for a least-privilege deployment.
        """
        if self.client is None:
            return {"authenticated": False, "read_only_principal": False}

        try:
            auth_info = (await self.client.admin.command(
                "connectionStatus", showPrivileges=True
            )).get("authInfo", {})
        except PyMongoError:
            return {"authenticated": False, "read_only_principal": False}

        authenticated = bool(auth_info.get("authenticatedUsers"))
        privileges = auth_info.get("authenticatedUserPrivileges", [])
        allowed_read_actions = {
            "changeStream",
            "collStats",
            "dbHash",
            "dbStats",
            "find",
            "killCursors",
            "listCollections",
            "listIndexes",
            "listSearchIndexes",
            "planCacheRead",
            "querySettings",
        }
        database_read = any(
            "find" in privilege.get("actions", [])
            and privilege.get("resource", {}).get("db") == self.database_name
            for privilege in privileges
        )
        actions = {
            action
            for privilege in privileges
            for action in privilege.get("actions", [])
        }
        read_only_principal = (
            authenticated
            and database_read
            and bool(actions)
            and actions <= allowed_read_actions
        )
        return {
            "authenticated": authenticated,
            "read_only_principal": read_only_principal,
        }


def serialize_bson(value: Any) -> Any:
    """Convert BSON types recursively into JSON-serializable Python values."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, Decimal128):
        return float(value.to_decimal())
    if isinstance(value, dict):
        return {str(k): serialize_bson(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [serialize_bson(item) for item in value]
    return str(value)


async def resolve_feature_collection(
    db: AsyncDatabase, source: str | None
) -> tuple[str, str]:
    """Return an available explicit feature source or the established `auto` choice."""
    names = set(await db.list_collection_names())

    selected = (source or "auto").strip().lower() or "auto"
    explicit_sources = {
        "orders_view": ("orders_view", "orders_view"),
        "clean_orders": ("order_features_clean_orders", "clean_orders"),
        "repaired": ("order_features_clean_orders", "clean_orders"),
        "orders": ("order_features_orders", "orders"),
    }
    if selected != "auto":
        resolved = explicit_sources.get(selected)
        if resolved is None:
            raise HTTPException(
                status_code=400,
                detail="Nguồn dữ liệu không hợp lệ. Hãy chọn auto, orders, clean_orders, repaired hoặc orders_view.",
            )
        collection, label = resolved
        if collection not in names:
            raise HTTPException(
                status_code=400,
                detail=f"Nguồn dữ liệu '{label}' chưa được chuẩn bị.",
            )
        if collection == "orders_view" and await db[collection].estimated_document_count() == 0:
            raise HTTPException(
                status_code=400,
                detail="Nguồn dữ liệu 'orders_view' hiện chưa có bản ghi.",
            )
        return collection, label

    if selected == "auto":
        for coll, label in (
            ("orders_view", "orders_view"),
            ("order_features_clean_orders", "clean_orders"),
            ("order_features_orders", "orders"),
        ):
            if coll in names and await db[coll].estimated_document_count() > 0:
                return coll, label
    return "order_features_orders", "orders"


async def resolve_orders_collection(db: AsyncDatabase, source: str | None) -> str:
    """Resolve a raw Olist collection without silently changing an explicit source."""
    names = set(await db.list_collection_names())

    selected = (source or "auto").strip().lower() or "auto"
    if selected == "auto":
        if "clean_orders" in names:
            if await db["clean_orders"].estimated_document_count() > 0:
                return "clean_orders"
        return "orders"

    raw_sources = {
        "orders": "orders",
        "orders_view": "orders",
        "clean_orders": "clean_orders",
        "repaired": "clean_orders",
    }
    collection = raw_sources.get(selected)
    if collection is None:
        raise HTTPException(
            status_code=400,
            detail="Nguồn dữ liệu không hợp lệ. Hãy chọn auto, orders, clean_orders, repaired hoặc orders_view.",
        )
    if selected == "orders_view":
        if "orders_view" not in names or await db["orders_view"].estimated_document_count() == 0:
            raise HTTPException(
                status_code=400,
                detail="Nguồn dữ liệu 'orders_view' hiện chưa có bản ghi.",
            )
        source_collections = await db["orders_view"].distinct("source_collection")
        if (
            len(source_collections) != 1
            or not isinstance(source_collections[0], str)
            or source_collections[0] not in {"orders", "clean_orders"}
        ):
            raise HTTPException(
                status_code=400,
                detail="Không thể xác định một nguồn thô duy nhất cho 'orders_view'.",
            )
        collection = source_collections[0]
    if collection not in names:
        label = "clean_orders" if collection == "clean_orders" else selected
        raise HTTPException(
            status_code=400,
            detail=f"Nguồn dữ liệu '{label}' chưa được chuẩn bị.",
        )
    return collection


async def resolve_research_collections(
    db: AsyncDatabase, source: str | None
) -> tuple[str, str, str]:
    """Resolve one consistent (raw, feature, label) source pair for research reads."""
    feature_collection, label = await resolve_feature_collection(db, source)
    names = set(await db.list_collection_names())
    if feature_collection not in names:
        raise HTTPException(
            status_code=400,
            detail=f"Nguồn feature '{label}' chưa được chuẩn bị.",
        )
    if await db[feature_collection].estimated_document_count() == 0:
        raise HTTPException(
            status_code=400,
            detail=f"Nguồn feature '{label}' hiện chưa có bản ghi.",
        )
    if feature_collection == "orders_view":
        source_collections = await db["orders_view"].distinct("source_collection")
        if (
            len(source_collections) != 1
            or not isinstance(source_collections[0], str)
            or source_collections[0] not in {"orders", "clean_orders"}
        ):
            raise HTTPException(
                status_code=400,
                detail="Không thể xác định một nguồn thô duy nhất cho 'orders_view'.",
            )
        raw_collection = source_collections[0]
    else:
        raw_collection = "clean_orders" if label == "clean_orders" else "orders"

    if raw_collection not in names:
        raise HTTPException(
            status_code=400,
            detail=f"Nguồn dữ liệu '{raw_collection}' chưa được chuẩn bị.",
        )
    if await db[raw_collection].estimated_document_count() == 0:
        raise HTTPException(
            status_code=400,
            detail=f"Nguồn dữ liệu '{raw_collection}' hiện chưa có bản ghi.",
        )
    return raw_collection, feature_collection, label
