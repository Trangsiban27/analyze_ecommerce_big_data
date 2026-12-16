"""Load the Olist CSV files into four MongoDB collections."""

from __future__ import annotations

import argparse
import atexit
import csv
import hashlib
import json
import os
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit
from uuid import uuid4

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mongo_schema import create_validated_collections, ensure_unique_catalog_key_indexes

DEFAULT_DATA_DIR = PROJECT_DIR / "dataset"
DEFAULT_MONGO_URI = "mongodb://127.0.0.1:27017"
DEFAULT_DATABASE = "olist"
BATCH_SIZE = 5_000
COLLECTION_NAMES = ("orders", "products", "sellers", "geo_zip")
RAW_GEO_COLLECTION = "geolocation_raw"
ALL_COLLECTION_NAMES = (*COLLECTION_NAMES, RAW_GEO_COLLECTION)
EXPECTED_ORDER_COUNT = 99_441
EXPECTED_ITEM_COUNT = 112_650
EXPECTED_GEOLOCATION_RAW_COUNT = 1_000_163
DATA_VERSION = os.environ.get("DATA_VERSION", "1").strip()
SOURCE_MANIFEST_COLLECTION = "source_manifests"
SOURCE_MANIFEST_REGISTRY_COLLECTION = "source_manifest_registry"
RAW_SOURCE_FILES = (
    "olist_orders_dataset.csv",
    "olist_order_reviews_dataset.csv",
    "olist_customers_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_order_payments_dataset.csv",
    "olist_products_dataset.csv",
    "olist_sellers_dataset.csv",
    "olist_geolocation_dataset.csv",
    "product_category_name_translation.csv",
)


def csv_rows(path: Path) -> Iterable[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        yield from csv.DictReader(file)


def source_file_manifest(data_dir: Path, names: Iterable[str]) -> dict[str, dict[str, Any]]:
    """Capture hashes and row counts for the exact CSV inputs to this load."""
    result: dict[str, dict[str, Any]] = {}
    for name in sorted(set(names)):
        path = data_dir / name
        digest = hashlib.sha256()
        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)
        result[name] = {
            "sha256": digest.hexdigest(),
            "records": sum(1 for _ in csv_rows(path)),
        }
    return result


def require_unchanged_source_files(data_dir: Path, identity: dict[str, Any]) -> None:
    """Reject a load if input bytes or row counts changed after the initial scan."""
    expected = identity["source_files"]
    actual = source_file_manifest(data_dir, expected.keys())
    if actual != expected:
        raise RuntimeError("Source CSV files changed during ingestion; manifest remains BUILDING.")


def begin_source_manifest(
    database: Any,
    data_dir: Path,
    *,
    scope: str,
    input_files: Iterable[str],
    output_collections: tuple[str, ...],
    source_to_collection: dict[str, list[str]],
) -> tuple[str, dict[str, Any]]:
    """Publish a pending candidate before writes; a later step marks it READY."""
    if not DATA_VERSION:
        raise RuntimeError("DATA_VERSION must not be empty.")
    manifest_id = uuid4().hex
    implementation_files = {
        "01_ingest/load_to_mongo.py": Path(__file__).resolve(),
        "01_ingest/mongo_schema.py": Path(__file__).with_name("mongo_schema.py").resolve(),
    }
    implementation_sha256 = {
        name: hashlib.sha256(path.read_bytes()).hexdigest()
        for name, path in sorted(implementation_files.items())
    }
    identity: dict[str, Any] = {
        "manifest_version": "olist-raw-ingest-v1",
        "dataset": "olist",
        "run_id": manifest_id,
        "scope": scope,
        "data_version": DATA_VERSION,
        "source_files": source_file_manifest(data_dir, input_files),
        "source_to_collection": source_to_collection,
        "output_collections": list(output_collections),
        "implementation_sha256": implementation_sha256,
    }
    database[SOURCE_MANIFEST_COLLECTION].insert_one(
        {
            "_id": manifest_id,
            **identity,
            "build_status": "BUILDING",
            "approval_status": "PENDING_REVIEW",
            "created_at": datetime.now(timezone.utc),
        }
    )
    return manifest_id, identity


def mark_source_manifest_ready(
    database: Any,
    manifest_id: str,
    identity: dict[str, Any],
    output_collection_counts: dict[str, int],
) -> str:
    """Finalize the candidate digest after all output checks have succeeded."""
    digest_payload = {
        **identity,
        "output_collection_counts": output_collection_counts,
    }
    manifest_sha256 = hashlib.sha256(
        json.dumps(digest_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    result = database[SOURCE_MANIFEST_COLLECTION].update_one(
        {"_id": manifest_id, "build_status": "BUILDING"},
        {
            "$set": {
                "build_status": "READY",
                "output_collection_counts": output_collection_counts,
                "source_manifest_sha256": manifest_sha256,
                "ready_at": datetime.now(timezone.utc),
            }
        },
    )
    if result.matched_count != 1:
        raise RuntimeError("Source manifest run was not in BUILDING state; it was not marked READY.")
    return manifest_sha256


def begin_raw_source_replacement(
    database: Any, manifest_id: str, scope: str, data_version: str
) -> None:
    """Acquire the sole-writer lock and invalidate the old pointer before replacement."""
    try:
        database[SOURCE_MANIFEST_REGISTRY_COLLECTION].update_one(
            {"_id": "olist", "writer_lock_owner": {"$exists": False}},
            {
                "$set": {
                    "status": "BUILDING",
                    "stage_status": "REPLACING_RAW_COLLECTIONS",
                    "scope": scope,
                    "run_id": manifest_id,
                    "data_version": data_version,
                    "approval_status": "PENDING_REVIEW",
                    "writer_lock_owner": manifest_id,
                    "writer_lock_acquired_at": datetime.now(timezone.utc),
                    "updated_at": datetime.now(timezone.utc),
                },
                "$unset": {
                    "source_manifest_sha256": "",
                    "output_collection_counts": "",
                    "repair_run_id": "",
                    "repair_code_sha256": "",
                    "repair_output_collection_counts": "",
                    "repair_ready_at": "",
                    "feature_outputs": "",
                    "approval_record": "",
                    "revocation_record": "",
                    "approval_attempt": "",
                },
            },
            upsert=True,
        )
    except DuplicateKeyError as exc:
        raise RuntimeError(
            "Another raw-ingest writer holds the Olist source lock; inspect its run before retrying."
        ) from exc


def mark_raw_source_ready(
    database: Any,
    manifest_id: str,
    scope: str,
    data_version: str,
    manifest_sha256: str,
    output_collection_counts: dict[str, int],
) -> None:
    """Record raw ingest completion without activating an unapproved research snapshot."""
    result = database[SOURCE_MANIFEST_REGISTRY_COLLECTION].update_one(
        {
            "_id": "olist",
            "run_id": manifest_id,
            "status": "BUILDING",
            "writer_lock_owner": manifest_id,
        },
        {
            "$set": {
                "status": "BUILDING",
                "stage_status": "RAW_READY",
                "scope": scope,
                "data_version": data_version,
                "approval_status": "PENDING_REVIEW",
                "source_manifest_sha256": manifest_sha256,
                "output_collection_counts": output_collection_counts,
                "updated_at": datetime.now(timezone.utc),
            },
            "$unset": {
                "writer_lock_owner": "",
                "writer_lock_acquired_at": "",
            },
        },
    )
    if result.matched_count != 1:
        raise RuntimeError("Current Olist source pointer changed during ingestion; it remains unavailable.")


def verified_output_collection_counts(
    database: Any, output_collections: tuple[str, ...], manifest_id: str
) -> dict[str, int]:
    """Require every output document to carry this exact ingestion run ID."""
    counts: dict[str, int] = {}
    for name in output_collections:
        total = int(database[name].count_documents({}))
        current_run = int(database[name].count_documents({"source_run_id": manifest_id}))
        if current_run != total:
            raise RuntimeError(
                f"Collection {name!r} contains records outside source run {manifest_id}."
            )
        counts[name] = total
    return counts


def text(value: str | None) -> str | None:
    value = value.strip() if value is not None else ""
    return value or None


def as_int(value: str | None) -> int | None:
    value = text(value)
    return int(float(value)) if value is not None else None


def as_float(value: str | None) -> float | None:
    value = text(value)
    return float(value) if value is not None else None


def as_date(value: str | None) -> datetime | None:
    value = text(value)
    if value is None:
        return None
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    # Olist timestamps have no timezone. Preserve the source clock time and
    # mark it UTC so MongoDB stores a consistent BSON Date.
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    return date.astimezone(timezone.utc)


def catalog_key_audit(path: Path, field_name: str) -> dict[str, int]:
    """Count missing and repeated catalog keys before any target is replaced."""
    counts: Counter[str] = Counter()
    rows = missing_or_blank = 0
    for row in csv_rows(path):
        rows += 1
        key = text(row.get(field_name))
        if key is None:
            missing_or_blank += 1
        else:
            counts[key] += 1
    duplicate_groups = sum(count > 1 for count in counts.values())
    duplicate_rows = sum(count - 1 for count in counts.values() if count > 1)
    return {
        "rows": rows,
        "missing_or_blank": missing_or_blank,
        "distinct_keys": len(counts),
        "duplicate_groups": duplicate_groups,
        "duplicate_rows": duplicate_rows,
    }


def insert_batches(
    collection: Collection,
    documents: Iterable[dict[str, Any]],
    batch_size: int = BATCH_SIZE,
) -> int:
    batch: list[dict[str, Any]] = []
    inserted = 0
    for document in documents:
        batch.append(document)
        if len(batch) == batch_size:
            collection.insert_many(batch, ordered=False)
            inserted += len(batch)
            print(f"  {collection.name}: {inserted:,} document")
            batch = []
    if batch:
        collection.insert_many(batch, ordered=False)
        inserted += len(batch)
        print(f"  {collection.name}: {inserted:,} document")
    return inserted


def order_documents(
    data_dir: Path, source_run_id: str | None = None
) -> tuple[list[dict[str, Any]], int, dict[str, int]]:
    customers: dict[str, dict[str, Any]] = {}
    for row in csv_rows(data_dir / "olist_customers_dataset.csv"):
        customer_id = text(row.get("customer_id"))
        if customer_id:
            customers[customer_id] = {
                "customer_id": customer_id,
                "customer_unique_id": text(row.get("customer_unique_id")),
                "zip_code_prefix": text(row.get("customer_zip_code_prefix")),
                "city": text(row.get("customer_city")),
                "state": text(row.get("customer_state")),
            }

    items: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in csv_rows(data_dir / "olist_order_items_dataset.csv"):
        order_id = text(row.get("order_id"))
        if order_id:
            items[order_id].append({
                "order_item_id": as_int(row.get("order_item_id")),
                "product_id": text(row.get("product_id")),
                "seller_id": text(row.get("seller_id")),
                "shipping_limit_date": as_date(row.get("shipping_limit_date")),
                "price": as_float(row.get("price")),
                "freight_value": as_float(row.get("freight_value")),
            })

    payments: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in csv_rows(data_dir / "olist_order_payments_dataset.csv"):
        order_id = text(row.get("order_id"))
        if order_id:
            payments[order_id].append({
                "payment_sequential": as_int(row.get("payment_sequential")),
                "payment_type": text(row.get("payment_type")),
                "payment_installments": as_int(row.get("payment_installments")),
                "payment_value": as_float(row.get("payment_value")),
            })

    reviews: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in csv_rows(data_dir / "olist_order_reviews_dataset.csv"):
        order_id = text(row.get("order_id"))
        if order_id:
            reviews[order_id].append({
                "review_id": text(row.get("review_id")),
                "review_score": as_int(row.get("review_score")),
                "comment_title": text(row.get("review_comment_title")),
                "comment_message": text(row.get("review_comment_message")),
                "creation_date": as_date(row.get("review_creation_date")),
                "answer_timestamp": as_date(row.get("review_answer_timestamp")),
            })

    documents: list[dict[str, Any]] = []
    order_ids: set[str] = set()
    item_count = 0
    for row in csv_rows(data_dir / "olist_orders_dataset.csv"):
        order_id = text(row.get("order_id"))
        if not order_id:
            continue
        order_ids.add(order_id)
        order_customer_id = text(row.get("customer_id"))
        order_items = items.get(order_id, [])
        item_count += len(order_items)
        documents.append({
            "_id": order_id,
            "data_version": DATA_VERSION,
            **({"source_run_id": source_run_id} if source_run_id else {}),
            "order_id": order_id,
            "customer_id": order_customer_id,
            "customer": customers.get(order_customer_id or ""),
            "order_status": text(row.get("order_status")),
            "items": order_items,
            "payments": payments.get(order_id, []),
            "reviews": reviews.get(order_id, []),
            "timestamps": {
                "purchase": as_date(row.get("order_purchase_timestamp")),
                "approved": as_date(row.get("order_approved_at")),
                "delivered_carrier": as_date(row.get("order_delivered_carrier_date")),
                "delivered_customer": as_date(row.get("order_delivered_customer_date")),
                "estimated_delivery": as_date(row.get("order_estimated_delivery_date")),
            },
        })

    orphans = {
        "items": sum(len(rows) for key, rows in items.items() if key not in order_ids),
        "payments": sum(len(rows) for key, rows in payments.items() if key not in order_ids),
        "reviews": sum(len(rows) for key, rows in reviews.items() if key not in order_ids),
    }
    return documents, item_count, orphans


def product_documents(data_dir: Path, source_run_id: str | None = None) -> Iterable[dict[str, Any]]:
    translations = {}
    for row in csv_rows(data_dir / "product_category_name_translation.csv"):
        category = text(row.get("product_category_name"))
        if category:
            translations[category] = text(row.get("product_category_name_english"))

    for row in csv_rows(data_dir / "olist_products_dataset.csv"):
        product_id = text(row.get("product_id"))
        if not product_id:
            continue
        category = text(row.get("product_category_name"))
        yield {
            "_id": product_id,
            "data_version": DATA_VERSION,
            **({"source_run_id": source_run_id} if source_run_id else {}),
            "product_id": product_id,
            "category": {
                "name_pt": category,
                "name_en": translations.get(category) if category else None,
            } if category else None,
            "name_length": as_int(row.get("product_name_lenght")),
            "description_length": as_int(row.get("product_description_lenght")),
            "photos_qty": as_int(row.get("product_photos_qty")),
            "weight_g": as_int(row.get("product_weight_g")),
            "length_cm": as_int(row.get("product_length_cm")),
            "height_cm": as_int(row.get("product_height_cm")),
            "width_cm": as_int(row.get("product_width_cm")),
        }


def seller_documents(data_dir: Path, source_run_id: str | None = None) -> Iterable[dict[str, Any]]:
    for row in csv_rows(data_dir / "olist_sellers_dataset.csv"):
        seller_id = text(row.get("seller_id"))
        if seller_id:
            yield {
                "_id": seller_id,
                "data_version": DATA_VERSION,
                **({"source_run_id": source_run_id} if source_run_id else {}),
                "seller_id": seller_id,
                "zip_code_prefix": text(row.get("seller_zip_code_prefix")),
                "city": text(row.get("seller_city")),
                "state": text(row.get("seller_state")),
            }


def geo_zip_documents(data_dir: Path, source_run_id: str | None = None) -> Iterable[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for row in csv_rows(data_dir / "olist_geolocation_dataset.csv"):
        zip_code = text(row.get("geolocation_zip_code_prefix"))
        if not zip_code:
            continue
        zip_code = zip_code.zfill(5)
        group = groups.setdefault(zip_code, {
            "source_rows": 0, "coordinate_count": 0,
            "lat_sum": 0.0, "lng_sum": 0.0,
            "lat_min": None, "lat_max": None,
            "lng_min": None, "lng_max": None,
            "cities": Counter(), "states": Counter(),
        })
        group["source_rows"] += 1
        city, state = text(row.get("geolocation_city")), text(row.get("geolocation_state"))
        if city:
            group["cities"][city] += 1
        if state:
            group["states"][state] += 1
        lat, lng = as_float(row.get("geolocation_lat")), as_float(row.get("geolocation_lng"))
        if lat is None or lng is None:
            continue
        group["coordinate_count"] += 1
        group["lat_sum"] += lat
        group["lng_sum"] += lng
        group["lat_min"] = lat if group["lat_min"] is None else min(group["lat_min"], lat)
        group["lat_max"] = lat if group["lat_max"] is None else max(group["lat_max"], lat)
        group["lng_min"] = lng if group["lng_min"] is None else min(group["lng_min"], lng)
        group["lng_max"] = lng if group["lng_max"] is None else max(group["lng_max"], lng)

    for zip_code, group in groups.items():
        count = group["coordinate_count"]
        city, state = group["cities"].most_common(1), group["states"].most_common(1)
        yield {
            "_id": zip_code,
            "data_version": DATA_VERSION,
            **({"source_run_id": source_run_id} if source_run_id else {}),
            "zip_code_prefix": zip_code,
            "source_rows": group["source_rows"],
            "coordinate_count": count,
            "location": {
                "type": "Point",
                "coordinates": [group["lng_sum"] / count, group["lat_sum"] / count],
            } if count else None,
            "latitude_range": [group["lat_min"], group["lat_max"]],
            "longitude_range": [group["lng_min"], group["lng_max"]],
            "city": city[0][0] if city else None,
            "state": state[0][0] if state else None,
        }


def geolocation_raw_documents(
    data_dir: Path, source_run_id: str | None = None
) -> Iterable[dict[str, Any]]:
    """Yield raw geolocation rows with 5-char zero-padded zip prefixes."""
    for row in csv_rows(data_dir / "olist_geolocation_dataset.csv"):
        zip_code = text(row.get("geolocation_zip_code_prefix"))
        yield {
            "data_version": DATA_VERSION,
            **({"source_run_id": source_run_id} if source_run_id else {}),
            "zip_code_prefix": zip_code.zfill(5) if zip_code else None,
            "lat": as_float(row.get("geolocation_lat")),
            "lng": as_float(row.get("geolocation_lng")),
            "city": text(row.get("geolocation_city")),
            "state": text(row.get("geolocation_state")),
        }


def create_geolocation_raw_indexes(database: Any) -> None:
    database.geolocation_raw.create_index("zip_code_prefix")
    database.geolocation_raw.create_index([("state", 1), ("city", 1)])
    database.geolocation_raw.create_index("source_run_id")


def create_indexes(database: Any) -> None:
    database.orders.create_index("source_run_id")
    database.orders.create_index("order_status")
    database.orders.create_index("timestamps.purchase")
    database.orders.create_index("customer.customer_unique_id")
    database.orders.create_index("items.product_id")
    database.orders.create_index("items.seller_id")
    database.orders.create_index("reviews.review_id")
    database.products.create_index("category.name_en")
    database.products.create_index("category.name_pt")
    database.products.create_index("source_run_id")
    ensure_unique_catalog_key_indexes(database)
    database.sellers.create_index([("state", 1), ("city", 1)])
    database.sellers.create_index("zip_code_prefix")
    database.sellers.create_index("source_run_id")
    database.geo_zip.create_index([("location", "2dsphere")])
    database.geo_zip.create_index("state")
    database.geo_zip.create_index("source_run_id")
    create_geolocation_raw_indexes(database)


def main() -> None:
    parser = argparse.ArgumentParser(description="Nạp Olist vào MongoDB theo batch 5.000.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--mongo-uri", default=os.environ.get("MONGO_URI", DEFAULT_MONGO_URI))
    parser.add_argument("--database", default=DEFAULT_DATABASE)
    parser.add_argument("--replace", action="store_true", help="Thay thế các collection mục tiêu hiện có.")
    parser.add_argument(
        "--geolocation-raw-only",
        action="store_true",
        help="Chỉ nạp collection geolocation_raw mà không xóa orders, products, sellers, geo_zip.",
    )
    args = parser.parse_args()
    if not args.data_dir.is_dir():
        parser.error(f"Không tìm thấy thư mục dữ liệu: {args.data_dir}")

    input_files = ("olist_geolocation_dataset.csv",) if args.geolocation_raw_only else RAW_SOURCE_FILES
    input_snapshot = tempfile.TemporaryDirectory(prefix="olist-ingest-source-")
    atexit.register(input_snapshot.cleanup)
    data_dir = Path(input_snapshot.name)
    for name in input_files:
        source_path = args.data_dir / name
        if not source_path.is_file():
            parser.error(f"Không tìm thấy tệp dữ liệu nguồn: {source_path}")
        snapshot_path = data_dir / name
        shutil.copyfile(source_path, snapshot_path)
        os.chmod(snapshot_path, 0o400)

    if not args.geolocation_raw_only:
        key_audits = {
            "products": catalog_key_audit(
                data_dir / "olist_products_dataset.csv", "product_id"
            ),
            "sellers": catalog_key_audit(
                data_dir / "olist_sellers_dataset.csv", "seller_id"
            ),
        }
        for name, result in key_audits.items():
            print(f"Khóa {name}: {result}")
        if any(
            result["missing_or_blank"] or result["duplicate_rows"]
            for result in key_audits.values()
        ):
            raise SystemExit(
                "Có khóa catalog thiếu hoặc trùng; dừng trước khi thay collection MongoDB."
            )

    target_collections = (RAW_GEO_COLLECTION,) if args.geolocation_raw_only else ALL_COLLECTION_NAMES

    client = MongoClient(args.mongo_uri, serverSelectionTimeoutMS=5_000)
    client.admin.command("ping")
    database = client[args.database]
    existing = set(database.list_collection_names())
    populated = [
        name for name in target_collections
        if name in existing and database[name].estimated_document_count() > 0
    ]
    if populated and not args.replace:
        raise SystemExit(
            f"Collection đã có dữ liệu: {', '.join(populated)}. "
            "Dùng --replace để xóa và nạp lại."
        )
    if args.geolocation_raw_only:
        manifest_files = ("olist_geolocation_dataset.csv",)
        source_to_collection = {"olist_geolocation_dataset.csv": ["geolocation_raw"]}
        manifest_scope = "GEOLOCATION_RAW_ONLY"
    else:
        manifest_files = RAW_SOURCE_FILES
        source_to_collection = {
            "olist_orders_dataset.csv": ["orders"],
            "olist_order_reviews_dataset.csv": ["orders"],
            "olist_customers_dataset.csv": ["orders"],
            "olist_order_items_dataset.csv": ["orders"],
            "olist_order_payments_dataset.csv": ["orders"],
            "olist_products_dataset.csv": ["products"],
            "product_category_name_translation.csv": ["products"],
            "olist_sellers_dataset.csv": ["sellers"],
            "olist_geolocation_dataset.csv": ["geo_zip", "geolocation_raw"],
        }
        manifest_scope = "RAW_DATASET"
    manifest_id, manifest_identity = begin_source_manifest(
        database,
        data_dir,
        scope=manifest_scope,
        input_files=manifest_files,
        output_collections=target_collections,
        source_to_collection=source_to_collection,
    )
    try:
        begin_raw_source_replacement(database, manifest_id, manifest_scope, DATA_VERSION)
    except RuntimeError:
        database[SOURCE_MANIFEST_COLLECTION].update_one(
            {"_id": manifest_id, "build_status": "BUILDING"},
            {
                "$set": {
                    "build_status": "ABORTED",
                    "failure_code": "RAW_INGEST_WRITER_LOCK_HELD",
                    "finished_at": datetime.now(timezone.utc),
                }
            },
        )
        raise
    for name in target_collections:
        if name in existing:
            database.drop_collection(name)
    create_validated_collections(database, target_collections)

    mongo_uri = urlsplit(args.mongo_uri)
    endpoint = f"{mongo_uri.hostname or 'configured-host'}:{mongo_uri.port or 27017}"
    print(f"MongoDB endpoint {endpoint}, database {args.database}; batch {BATCH_SIZE:,}.")
    if args.geolocation_raw_only:
        insert_batches(
            database.geolocation_raw,
            geolocation_raw_documents(data_dir, source_run_id=manifest_id),
        )
        create_geolocation_raw_indexes(database)
        raw_geo_count = database.geolocation_raw.count_documents({})
        print(
            f"Kiểm tra geolocation_raw: {raw_geo_count:,} "
            f"(mong đợi {EXPECTED_GEOLOCATION_RAW_COUNT:,})"
        )
        if raw_geo_count != EXPECTED_GEOLOCATION_RAW_COUNT:
            raise RuntimeError(
                f"Số geolocation_raw không khớp: {raw_geo_count:,} != {EXPECTED_GEOLOCATION_RAW_COUNT:,}"
            )
        require_unchanged_source_files(data_dir, manifest_identity)
        output_counts = verified_output_collection_counts(
            database,
            target_collections,
            manifest_id,
        )
        manifest_sha256 = mark_source_manifest_ready(
            database,
            manifest_id,
            manifest_identity,
            output_counts,
        )
        mark_raw_source_ready(
            database,
            manifest_id,
            manifest_scope,
            DATA_VERSION,
            manifest_sha256,
            output_counts,
        )
        print(f"Source manifest READY ({manifest_sha256}); approval remains PENDING_REVIEW.")
        print("Đã tạo index cho geolocation_raw.")
        client.close()
        return

    orders, item_count, orphans = order_documents(data_dir, source_run_id=manifest_id)
    insert_batches(database.orders, orders)
    del orders
    print(f"Items nhúng: {item_count:,}; bản ghi không khớp đơn: {orphans}")
    insert_batches(database.products, product_documents(data_dir, source_run_id=manifest_id))
    insert_batches(database.sellers, seller_documents(data_dir, source_run_id=manifest_id))
    insert_batches(database.geo_zip, geo_zip_documents(data_dir, source_run_id=manifest_id))
    insert_batches(
        database.geolocation_raw,
        geolocation_raw_documents(data_dir, source_run_id=manifest_id),
    )

    create_indexes(database)
    order_count = database.orders.count_documents({})
    product_count = database.products.count_documents({})
    seller_count = database.sellers.count_documents({})
    item_result = list(database.orders.aggregate([
        {
            "$group": {
                "_id": None,
                "total_items": {"$sum": {"$size": "$items"}},
                "total_payments": {"$sum": {"$size": "$payments"}},
                "total_reviews": {"$sum": {"$size": "$reviews"}},
            }
        }
    ]))
    embedded_counts = item_result[0] if item_result else {}
    mongo_item_count = int(embedded_counts.get("total_items", 0))
    mongo_payment_count = int(embedded_counts.get("total_payments", 0))
    mongo_review_count = int(embedded_counts.get("total_reviews", 0))
    geo_result = list(database.geo_zip.aggregate([
        {"$group": {"_id": None, "source_rows": {"$sum": "$source_rows"}}}
    ]))
    geo_source_rows = geo_result[0]["source_rows"] if geo_result else 0
    geo_count = database.geo_zip.count_documents({})
    raw_geo_count = database.geolocation_raw.count_documents({})
    source_counts = manifest_identity["source_files"]

    print(f"Kiểm tra orders: {order_count:,} (mong đợi {EXPECTED_ORDER_COUNT:,})")
    print(f"Kiểm tra items nhúng: {mongo_item_count:,} (mong đợi {EXPECTED_ITEM_COUNT:,})")
    print(
        f"Kiểm tra products: {product_count:,} "
        f"(mong đợi {source_counts['olist_products_dataset.csv']['records']:,})"
    )
    print(
        f"Kiểm tra sellers: {seller_count:,} "
        f"(mong đợi {source_counts['olist_sellers_dataset.csv']['records']:,})"
    )
    print(f"geo_zip: {geo_source_rows:,} dòng -> {geo_count:,} document")
    print(f"geolocation_raw: {raw_geo_count:,} document (mong đợi {EXPECTED_GEOLOCATION_RAW_COUNT:,})")
    if order_count != EXPECTED_ORDER_COUNT:
        raise RuntimeError(f"Số đơn không khớp: {order_count:,} != {EXPECTED_ORDER_COUNT:,}")
    if mongo_item_count != EXPECTED_ITEM_COUNT:
        raise RuntimeError(f"Số item không khớp: {mongo_item_count:,} != {EXPECTED_ITEM_COUNT:,}")
    if raw_geo_count != EXPECTED_GEOLOCATION_RAW_COUNT:
        raise RuntimeError(
            f"Số geolocation_raw không khớp: {raw_geo_count:,} != {EXPECTED_GEOLOCATION_RAW_COUNT:,}"
        )

    expected_output_counts = {
        "orders": source_counts["olist_orders_dataset.csv"]["records"],
        "products": source_counts["olist_products_dataset.csv"]["records"],
        "sellers": source_counts["olist_sellers_dataset.csv"]["records"],
        "items": source_counts["olist_order_items_dataset.csv"]["records"],
        "payments": source_counts["olist_order_payments_dataset.csv"]["records"],
        "reviews": source_counts["olist_order_reviews_dataset.csv"]["records"],
        "geo_source_rows": source_counts["olist_geolocation_dataset.csv"]["records"],
        "geolocation_raw": source_counts["olist_geolocation_dataset.csv"]["records"],
    }
    actual_output_counts = {
        "orders": order_count,
        "products": product_count,
        "sellers": seller_count,
        "items": mongo_item_count,
        "payments": mongo_payment_count,
        "reviews": mongo_review_count,
        "geo_source_rows": int(geo_source_rows),
        "geolocation_raw": raw_geo_count,
    }
    mismatches = {
        name: {"expected": expected, "actual": actual_output_counts[name]}
        for name, expected in expected_output_counts.items()
        if expected != actual_output_counts[name]
    }
    if mismatches:
        raise RuntimeError(f"Số lượng bản ghi đầu ra không khớp manifest nguồn: {mismatches}")

    require_unchanged_source_files(data_dir, manifest_identity)
    output_collection_counts = verified_output_collection_counts(
        database,
        target_collections,
        manifest_id,
    )
    manifest_sha256 = mark_source_manifest_ready(
        database,
        manifest_id,
        manifest_identity,
        output_collection_counts,
    )
    mark_raw_source_ready(
        database,
        manifest_id,
        manifest_scope,
        DATA_VERSION,
        manifest_sha256,
        output_collection_counts,
    )
    print(f"Source manifest READY ({manifest_sha256}); approval remains PENDING_REVIEW.")

    print("Đã tạo index cho các collection.")
    client.close()


if __name__ == "__main__":
    main()
