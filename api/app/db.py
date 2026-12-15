"""Async MongoDB access helpers and BSON/JSON normalization."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.decimal128 import Decimal128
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
    """Return (collection_name, resolved_source_label) for order features."""
    names = set(await db.list_collection_names())
    if source == "orders_view" and "orders_view" in names:
        if await db["orders_view"].estimated_document_count() > 0:
            return "orders_view", "orders_view"
    if source in ("clean_orders", "repaired"):
        if "order_features_clean_orders" in names:
            return "order_features_clean_orders", "clean_orders"
    if source == "orders" and "order_features_orders" in names:
        return "order_features_orders", "orders"
    if source in (None, "", "auto"):
        for coll, label in (
            ("orders_view", "orders_view"),
            ("order_features_clean_orders", "clean_orders"),
            ("order_features_orders", "orders"),
        ):
            if coll in names and await db[coll].estimated_document_count() > 0:
                return coll, label
    return "order_features_orders", "orders"


async def resolve_orders_collection(db: AsyncDatabase, source: str | None) -> str:
    """Return clean_orders if present and requested, otherwise orders."""
    names = set(await db.list_collection_names())
    if source in ("clean_orders", "repaired") and "clean_orders" in names:
        return "clean_orders"
    if source in (None, "", "auto") and "clean_orders" in names:
        if await db["clean_orders"].estimated_document_count() > 0:
            return "clean_orders"
    return "orders"
