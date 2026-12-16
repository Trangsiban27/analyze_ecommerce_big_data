from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from statistics import median

from bson.int64 import Int64
from pymongo import UpdateOne
from redis.exceptions import RedisError

from catalog_data import init_catalog
from commerce import database, mongo
from main import REVISION_KEY, SYNC_REVISION, cache, normalized, revision

LABELS = {
    "bed_bath_table": "Chăn ga và đồ dùng nhà tắm", "health_beauty": "Sức khỏe và làm đẹp",
    "sports_leisure": "Thể thao và giải trí", "computers_accessories": "Phụ kiện máy tính",
    "furniture_decor": "Nội thất và trang trí", "housewares": "Đồ gia dụng",
    "watches_gifts": "Đồng hồ và quà tặng", "telephony": "Điện thoại và phụ kiện",
    "auto": "Phụ kiện ô tô", "toys": "Đồ chơi", "cool_stuff": "Đồ dùng tiện ích",
    "garden_tools": "Dụng cụ làm vườn", "perfumery": "Nước hoa",
    "baby": "Đồ dùng cho bé", "electronics": "Điện tử",
}


def rows(folder: Path, name: str):
    with (folder / name).open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def insert_missing(collection, documents, session=None):
    if not documents:
        return 0
    operations = []
    for doc in documents:
        payload = {key: value for key, value in doc.items() if key != "_id"}
        operations.append(UpdateOne({"_id": doc["_id"]}, {"$setOnInsert": payload}, upsert=True))
    return collection.bulk_write(operations, ordered=False, session=session).upserted_count


def chunks(documents, size=500):
    for start in range(0, len(documents), size):
        yield documents[start:start + size]


def seed(folder: Path):
    translations = {row["product_category_name"]: row["product_category_name_english"]
                    for row in rows(folder, "product_category_name_translation.csv")}
    orders = {row["order_id"]: datetime.fromisoformat(row["order_purchase_timestamp"]).replace(tzinfo=timezone.utc)
              for row in rows(folder, "olist_orders_dataset.csv") if row["order_purchase_timestamp"]}
    categories, products = {}, {}
    for row in rows(folder, "olist_products_dataset.csv"):
        original = row["product_category_name"]
        category = translations.get(original, original) or "other"
        label = LABELS.get(category, "Khác" if category == "other" else category.replace("_", " ").capitalize())
        categories[category] = {"_id": category, "category_id": category, "name": label, "visible": True}
        pid = row["product_id"]
        name = f"{label} {pid[:6].upper()}"
        products[pid] = {"_id": pid, "product_id": pid, "category_id": category,
                         "category_name": label, "name": name, "name_normalized": normalized(name)}
    sellers = {row["seller_id"]: {"_id": row["seller_id"], "seller_id": row["seller_id"],
                                 "state": row["seller_state"], "city": row["seller_city"]}
               for row in rows(folder, "olist_sellers_dataset.csv")}
    prices = defaultdict(list)
    dates = {}
    missing_products, missing_sellers = set(), set()
    input_items = 0
    for row in rows(folder, "olist_order_items_dataset.csv"):
        input_items += 1
        pid, seller = row["product_id"], row["seller_id"]
        if pid not in products:
            missing_products.add(pid)
        if seller not in sellers:
            missing_sellers.add(seller)
        if pid not in products or seller not in sellers or row["order_id"] not in orders:
            continue
        pair = pid, seller
        prices[pair].append(Decimal(row["price"]) * 100)
        placed = orders[row["order_id"]]
        dates[pair] = max(placed, dates.get(pair, placed))

    db = database()
    init_catalog(db)
    for collection, values in ((db.categories, categories), (db.products, products), (db.sellers, sellers)):
        for batch in chunks(list(values.values())):
            insert_missing(collection, batch)
    listings = []
    for (pid, seller), samples in prices.items():
        sku = f"{pid}-{seller}"
        price = Int64(median(samples).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        listing = {**products[pid], "_id": sku, "sku": sku, "seller_id": seller,
                   "seller_state": sellers[seller]["state"], "price_minor": price,
                   "published_at": dates[pid, seller], "visible": True}
        listings.append(listing)
    listings.sort(key=lambda row: (row["published_at"], row["_id"]), reverse=True)
    added = 0
    for start in range(0, len(listings), 500):
        batch = listings[start:start + 500]
        def save(session):
            listings_added = insert_missing(db.catalog_listings, batch, session)
            insert_missing(db.offers, batch, session)
            insert_missing(db.inventory, [
                {"_id": row["_id"], "on_hand": 1 if start == 0 and i == 0 else
                 2 + int(hashlib.sha256(row["_id"].encode()).hexdigest()[:6], 16) % 29, "reserved": 0}
                for i, row in enumerate(batch)
            ], session)
            if listings_added:
                db.catalog_meta.update_one({"_id": "revision"}, {"$inc": {"value": 1}}, session=session)
            return listings_added
        with mongo().start_session() as session:
            added += session.with_transaction(save)
    if os.getenv("REDIS_URL"):
        try:
            cache().eval(SYNC_REVISION, 1, REVISION_KEY, revision(db))
        except RedisError:
            pass
    print(json.dumps({
        "source_products": len(products), "source_sellers": len(sellers), "source_items": input_items,
        "valid_skus": len(listings), "new_listings": added, "total_listings": db.catalog_listings.count_documents({}),
        "missing_product_ids": sorted(missing_products), "missing_seller_ids": sorted(missing_sellers),
        "smoke_sku": listings[0]["_id"] if listings else None,
        "smoke_product_id": listings[0]["product_id"] if listings else None,
    }))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=Path("/dataset"))
    seed(parser.parse_args().dataset)
