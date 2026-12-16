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

from app.research_scope import OLIST_RESEARCH_VIEWS, OLIST_SOURCE_DATASET, RESEARCH_NAMESPACE


RAW_SOURCE_COLLECTIONS = {
    "orders",
    "products",
    "sellers",
    "geo_zip",
    "geolocation_raw",
}
CLEAN_SOURCE_COLLECTIONS = {
    "clean_orders",
    "clean_products",
    "clean_sellers",
    "clean_geo_zip",
    "clean_geo_city",
}
FEATURE_COLLECTIONS = {
    "raw": ("orders", "order_features_orders"),
    "clean": ("clean_orders", "order_features_clean_orders"),
}
PRECOMPUTE_OUTPUTS = {"orders_view", "route_matrix", "agg_sellers", "geo_grid"}


def source_lineage_filter(context: dict[str, Any], kind: str = "raw") -> dict[str, str]:
    """Return the document predicate for one approved Olist source generation."""
    lineage = {
        "source_run_id": str(context["run_id"]),
        "data_version": str(context["data_version"]),
    }
    if kind in {"feature", "precompute", "repair"}:
        lineage["source_manifest_sha256"] = str(context["source_manifest_sha256"])
    if kind in {"feature", "precompute"}:
        lineage["feature_run_id"] = str(context["feature_run_id"])
    return lineage


def combine_filters(*filters: dict[str, Any]) -> dict[str, Any]:
    """Combine optional Mongo predicates without overwriting caller clauses."""
    present = [item for item in filters if item]
    if not present:
        return {}
    if len(present) == 1:
        return present[0]
    return {"$and": present}


def _source_gate_error(reason: str = "unavailable") -> HTTPException:
    messages = {
        "unavailable": "Nguồn dữ liệu nghiên cứu Olist chưa sẵn sàng hoặc chưa được phê duyệt.",
        "invalid": "Nguồn dữ liệu không hợp lệ. Hãy chọn auto, orders, clean_orders, repaired hoặc orders_view.",
        "precompute": "Read model của nguồn Olist hiện chưa sẵn sàng hoặc không khớp lineage.",
    }
    return HTTPException(status_code=503, detail=messages.get(reason, messages["unavailable"]))


def _valid_feature_record(pointer: dict[str, Any], variant: str, run_id: str,
                          data_version: str, manifest_sha256: str,
                          names: set[str]) -> dict[str, Any] | None:
    feature_outputs = pointer.get("feature_outputs")
    record = feature_outputs.get(variant) if isinstance(feature_outputs, dict) else None
    source_collection, output_collection = FEATURE_COLLECTIONS[variant]
    if (
        not isinstance(record, dict)
        or record.get("run_id") != run_id
        or record.get("data_version") != data_version
        or record.get("source_manifest_sha256") != manifest_sha256
        or record.get("source_collection") != source_collection
        or record.get("output_collection") != output_collection
        or not isinstance(record.get("feature_run_id"), str)
        or not record.get("feature_run_id")
        or type(record.get("row_count")) is not int
        or record["row_count"] <= 0
        or not isinstance(record.get("feature_code_sha256"), str)
        or not record.get("feature_code_sha256")
        or source_collection not in names
        or output_collection not in names
    ):
        return None
    return record


def _valid_precompute_record(pointer: dict[str, Any], variant: str,
                             feature_record: dict[str, Any], run_id: str,
                             data_version: str, manifest_sha256: str,
                             names: set[str]) -> dict[str, Any] | None:
    record = pointer.get("precompute_outputs")
    counts = record.get("output_collection_counts") if isinstance(record, dict) else None
    if (
        not isinstance(record, dict)
        or record.get("run_id") != run_id
        or record.get("data_version") != data_version
        or record.get("source_manifest_sha256") != manifest_sha256
        or record.get("feature_run_id") != feature_record.get("feature_run_id")
        or record.get("feature_code_sha256") != feature_record.get("feature_code_sha256")
        or record.get("variant") != variant
        or (variant == "clean" and record.get("repair_run_id") != pointer.get("repair_run_id"))
        or not isinstance(record.get("precompute_run_id"), str)
        or not record.get("precompute_run_id")
        or not isinstance(record.get("precompute_code_sha256"), str)
        or not record.get("precompute_code_sha256")
        or not isinstance(counts, dict)
        or any(type(counts.get(name)) is not int or counts[name] < 0 for name in PRECOMPUTE_OUTPUTS)
        or counts.get("orders_view", 0) <= 0
        or not PRECOMPUTE_OUTPUTS.issubset(names)
    ):
        return None
    return record


async def resolve_approved_source_context(
    db: AsyncDatabase,
    source: str | None = None,
    *,
    require_feature: bool = True,
    require_precompute: bool = False,
    require_repaired: bool = False,
) -> dict[str, Any]:
    """Resolve one approved, unlocked Olist snapshot and its matching outputs.

    The registry is the activation pointer. Writers leave it in BUILDING/
    PENDING_REVIEW, so this reader deliberately returns 503 until an operator
    approves both the registry and its source-manifest candidate.
    """
    selected = (source or "auto").strip().lower() or "auto"
    # Keep read-path integrity verification aligned with the reviewed source-manifest contract.
    from app.source_manifest_contract import SHA256_RE, validate_source_manifest_pair

    if selected not in OLIST_RESEARCH_VIEWS:
        raise HTTPException(status_code=400, detail=_source_gate_error("invalid").detail)

    try:
        names = set(await db.list_collection_names())
        pointer = await db["source_manifest_registry"].find_one({"_id": OLIST_SOURCE_DATASET})
    except PyMongoError as exc:
        raise _source_gate_error() from exc
    if not isinstance(pointer, dict):
        raise _source_gate_error()

    run_id = pointer.get("run_id")
    data_version = pointer.get("data_version")
    manifest_sha256 = pointer.get("source_manifest_sha256")
    stage = pointer.get("stage_status")
    if (
        pointer.get("status") != "READY"
        or pointer.get("scope") != "RAW_DATASET"
        or pointer.get("approval_status") != "APPROVED"
        or "writer_lock_owner" in pointer
        or stage not in {"RAW_READY", "REPAIRED"}
        or not isinstance(run_id, str)
        or not run_id
        or not isinstance(data_version, str)
        or not data_version
        or not isinstance(manifest_sha256, str)
        or not SHA256_RE.fullmatch(manifest_sha256)
    ):
        raise _source_gate_error()

    try:
        manifest = await db["source_manifests"].find_one({"_id": run_id})
    except PyMongoError as exc:
        raise _source_gate_error() from exc
    if (
        not isinstance(manifest, dict)
        or validate_source_manifest_pair(pointer, manifest, manifest_sha256) is not None
    ):
        raise _source_gate_error()
    raw_counts = pointer.get("output_collection_counts")
    output_collections = manifest.get("output_collections") if isinstance(manifest, dict) else None
    if (
        not isinstance(manifest, dict)
        or manifest.get("dataset") != OLIST_SOURCE_DATASET
        or manifest.get("run_id") != run_id
        or manifest.get("scope") != "RAW_DATASET"
        or manifest.get("build_status") != "READY"
        or manifest.get("approval_status") != "APPROVED"
        or manifest.get("data_version") != data_version
        or manifest.get("source_manifest_sha256") != manifest_sha256
        or not isinstance(output_collections, list)
        or any(not isinstance(name, str) for name in output_collections)
        or set(output_collections) != RAW_SOURCE_COLLECTIONS
        or not isinstance(raw_counts, dict)
        or manifest.get("output_collection_counts") != raw_counts
        or any(type(raw_counts.get(name)) is not int or raw_counts[name] < 0 for name in RAW_SOURCE_COLLECTIONS)
        or any(name not in names for name in RAW_SOURCE_COLLECTIONS)
    ):
        raise _source_gate_error()

    if require_repaired and stage != "REPAIRED":
        raise _source_gate_error()
    if stage == "REPAIRED":
        clean_counts = pointer.get("repair_output_collection_counts")
        if (
            not isinstance(pointer.get("repair_run_id"), str)
            or not pointer.get("repair_run_id")
            or not isinstance(pointer.get("repair_code_sha256"), str)
            or not pointer.get("repair_code_sha256")
            or not isinstance(clean_counts, dict)
            or type(clean_counts.get("repair_log")) is not int
            or clean_counts["repair_log"] < 0
            or any(type(clean_counts.get(name)) is not int or clean_counts[name] < 0 for name in CLEAN_SOURCE_COLLECTIONS)
            or any(name not in names for name in {*CLEAN_SOURCE_COLLECTIONS, "repair_log"})
        ):
            raise _source_gate_error()

    feature_records = {
        variant: _valid_feature_record(pointer, variant, run_id, data_version, manifest_sha256, names)
        for variant in ("raw", "clean")
        if variant == "raw" or stage == "REPAIRED"
    }
    precompute_records = {
        variant: _valid_precompute_record(pointer, variant, feature_record, run_id, data_version, manifest_sha256, names)
        for variant, feature_record in feature_records.items()
        if feature_record is not None
    }

    if not require_feature and selected == "auto":
        variant = "clean" if stage == "REPAIRED" else "raw"
        feature_record = feature_records.get(variant)
        precompute_record = precompute_records.get(variant)
        feature_collection = FEATURE_COLLECTIONS[variant][1]
        resolved_source = "clean_orders" if variant == "clean" else "orders"
    else:
        precompute_pointer = pointer.get("precompute_outputs")
        precompute_variant = (
            precompute_pointer.get("variant") if isinstance(precompute_pointer, dict) else None
        )
        if selected == "orders_view":
            variants = [precompute_variant]
        elif selected in {"clean_orders", "repaired"}:
            variants = ["clean"]
        elif selected == "orders":
            variants = ["raw"]
        else:
            variants = [
                precompute_variant,
                "clean",
                "raw",
            ]
        variant = next(
            (
                candidate
                for candidate in variants
                if candidate in feature_records
                and feature_records.get(candidate) is not None
                and (selected != "orders_view" or precompute_records.get(candidate) is not None)
            ),
            None,
        )
        if variant is None:
            raise _source_gate_error("precompute" if selected == "orders_view" or require_precompute else "unavailable")
        feature_record = feature_records[variant]
        precompute_record = precompute_records.get(variant)
        use_orders_view = selected == "orders_view" or (
            selected == "auto" and precompute_record is not None
        )
        feature_collection = "orders_view" if use_orders_view else FEATURE_COLLECTIONS[variant][1]
        resolved_source = "orders_view" if use_orders_view else FEATURE_COLLECTIONS[variant][0]

    if not require_feature:
        feature_record = None
        feature_collection = FEATURE_COLLECTIONS[variant][1]
        resolved_source = FEATURE_COLLECTIONS[variant][0]
    if require_precompute and precompute_record is None:
        raise _source_gate_error("precompute")

    context = {
        "run_id": run_id,
        "data_version": data_version,
        "source_manifest_sha256": manifest_sha256,
        "stage_status": stage,
        "variant": variant,
        "source": resolved_source,
        "orders_collection": FEATURE_COLLECTIONS[variant][0],
        "feature_collection": feature_collection,
        "feature_output_collection": FEATURE_COLLECTIONS[variant][1],
        "feature_run_id": feature_record.get("feature_run_id") if feature_record else None,
        "feature_code_sha256": feature_record.get("feature_code_sha256") if feature_record else None,
        "feature_row_count": (
            (precompute_record.get("output_collection_counts") or {}).get("orders_view")
            if feature_collection == "orders_view" and precompute_record
            else feature_record.get("row_count") if feature_record else None
        ),
        "precompute_run_id": precompute_record.get("precompute_run_id") if precompute_record else None,
        "precompute_outputs": precompute_record,
        "repair_run_id": pointer.get("repair_run_id"),
        "cache_identity": f"{RESEARCH_NAMESPACE}:" + ":".join(
            str(value or "") for value in (
                run_id,
                data_version,
                manifest_sha256,
                feature_record.get("feature_run_id") if feature_record else None,
                precompute_record.get("precompute_run_id") if precompute_record else None,
            )
        ),
    }
    return context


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

        The analytics connection remains read-only. Source-manifest review uses
        a separate, collection-scoped principal; this check reports only the
        effective principal for this connection.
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
    """Return the feature source bound to the approved Olist registry pointer."""
    context = await resolve_approved_source_context(db, source)
    return context["feature_collection"], context["source"]


async def resolve_orders_collection(db: AsyncDatabase, source: str | None) -> str:
    """Resolve a raw Olist collection from the same approved source context."""
    context = await resolve_approved_source_context(db, source)
    return context["orders_collection"]


async def resolve_research_collections(
    db: AsyncDatabase, source: str | None
) -> tuple[str, str, str]:
    """Resolve one consistent, manifest-approved raw/feature collection pair."""
    context = await resolve_approved_source_context(db, source)
    return context["orders_collection"], context["feature_collection"], context["source"]
