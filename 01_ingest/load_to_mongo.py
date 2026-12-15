"""Load the Olist CSV files into four MongoDB collections."""

from __future__ import annotations

import argparse
import csv
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

from pymongo import MongoClient
from pymongo.collection import Collection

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
DATA_VERSION = "1"


def csv_rows(path: Path) -> Iterable[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        yield from csv.DictReader(file)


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


def order_documents(data_dir: Path) -> tuple[list[dict[str, Any]], int, dict[str, int]]:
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


def product_documents(data_dir: Path) -> Iterable[dict[str, Any]]:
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


def seller_documents(data_dir: Path) -> Iterable[dict[str, Any]]:
    for row in csv_rows(data_dir / "olist_sellers_dataset.csv"):
        seller_id = text(row.get("seller_id"))
        if seller_id:
            yield {
                "_id": seller_id,
                "data_version": DATA_VERSION,
                "seller_id": seller_id,
                "zip_code_prefix": text(row.get("seller_zip_code_prefix")),
                "city": text(row.get("seller_city")),
                "state": text(row.get("seller_state")),
            }


def geo_zip_documents(data_dir: Path) -> Iterable[dict[str, Any]]:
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


def geolocation_raw_documents(data_dir: Path) -> Iterable[dict[str, Any]]:
    """Yield raw geolocation rows with 5-char zero-padded zip prefixes."""
    for row in csv_rows(data_dir / "olist_geolocation_dataset.csv"):
        zip_code = text(row.get("geolocation_zip_code_prefix"))
        yield {
            "data_version": DATA_VERSION,
            "zip_code_prefix": zip_code.zfill(5) if zip_code else None,
            "lat": as_float(row.get("geolocation_lat")),
            "lng": as_float(row.get("geolocation_lng")),
            "city": text(row.get("geolocation_city")),
            "state": text(row.get("geolocation_state")),
        }


def create_geolocation_raw_indexes(database: Any) -> None:
    database.geolocation_raw.create_index("zip_code_prefix")
    database.geolocation_raw.create_index([("state", 1), ("city", 1)])


def create_indexes(database: Any) -> None:
    database.orders.create_index("order_status")
    database.orders.create_index("timestamps.purchase")
    database.orders.create_index("customer.customer_unique_id")
    database.orders.create_index("items.product_id")
    database.orders.create_index("items.seller_id")
    database.orders.create_index("reviews.review_id")
    database.products.create_index("category.name_en")
    database.products.create_index("category.name_pt")
    ensure_unique_catalog_key_indexes(database)
    database.sellers.create_index([("state", 1), ("city", 1)])
    database.sellers.create_index("zip_code_prefix")
    database.geo_zip.create_index([("location", "2dsphere")])
    database.geo_zip.create_index("state")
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

    if not args.geolocation_raw_only:
        key_audits = {
            "products": catalog_key_audit(
                args.data_dir / "olist_products_dataset.csv", "product_id"
            ),
            "sellers": catalog_key_audit(
                args.data_dir / "olist_sellers_dataset.csv", "seller_id"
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
    for name in target_collections:
        if name in existing:
            database.drop_collection(name)
    create_validated_collections(database, target_collections)

    mongo_uri = urlsplit(args.mongo_uri)
    endpoint = f"{mongo_uri.hostname or 'configured-host'}:{mongo_uri.port or 27017}"
    print(f"MongoDB endpoint {endpoint}, database {args.database}; batch {BATCH_SIZE:,}.")
    if args.geolocation_raw_only:
        insert_batches(database.geolocation_raw, geolocation_raw_documents(args.data_dir))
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
        print("Đã tạo index cho geolocation_raw.")
        client.close()
        return

    orders, item_count, orphans = order_documents(args.data_dir)
    insert_batches(database.orders, orders)
    del orders
    print(f"Items nhúng: {item_count:,}; bản ghi không khớp đơn: {orphans}")
    insert_batches(database.products, product_documents(args.data_dir))
    insert_batches(database.sellers, seller_documents(args.data_dir))
    insert_batches(database.geo_zip, geo_zip_documents(args.data_dir))
    insert_batches(database.geolocation_raw, geolocation_raw_documents(args.data_dir))

    create_indexes(database)
    order_count = database.orders.count_documents({})
    item_result = list(database.orders.aggregate([
        {"$unwind": "$items"}, {"$count": "total_items"}
    ]))
    mongo_item_count = item_result[0]["total_items"] if item_result else 0
    geo_result = list(database.geo_zip.aggregate([
        {"$group": {"_id": None, "source_rows": {"$sum": "$source_rows"}}}
    ]))
    geo_source_rows = geo_result[0]["source_rows"] if geo_result else 0
    geo_count = database.geo_zip.count_documents({})
    raw_geo_count = database.geolocation_raw.count_documents({})

    print(f"Kiểm tra orders: {order_count:,} (mong đợi {EXPECTED_ORDER_COUNT:,})")
    print(f"Kiểm tra items nhúng: {mongo_item_count:,} (mong đợi {EXPECTED_ITEM_COUNT:,})")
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

    print("Đã tạo index cho các collection.")
    client.close()


if __name__ == "__main__":
    main()
