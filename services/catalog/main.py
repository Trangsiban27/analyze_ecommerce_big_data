from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import re
import unicodedata
from contextlib import asynccontextmanager
from datetime import datetime
from functools import lru_cache
from threading import Lock
from typing import Annotated, Literal

from fastapi import Depends, Query, Response
from pydantic import BaseModel
from pymongo.read_concern import ReadConcern
from redis import Redis
from redis.exceptions import RedisError

from catalog_data import NAME, NEWEST, PRICE, init_catalog
from catalog_price_bands import PRICE_BANDS, PriceBand, facet_manifest_id, facet_scope_id
from checkout import router as checkout_router
from commerce import (ApiError, PageNumber, admin, application, database, decode_cursor, encode_cursor,
                      json_bytes, mongo, page_offset, public)

app = application("catalog")
app.include_router(checkout_router)
logger = logging.getLogger("uvicorn.error")
fill_locks = tuple(Lock() for _ in range(64))
REVISION_KEY = "catalog:v1:revision"
SYNC_REVISION = """
local current = redis.call('GET', KEYS[1])
if not current or tonumber(ARGV[1]) >= tonumber(current) then
  redis.call('SET', KEYS[1], ARGV[1], 'EX', 15)
  return ARGV[1]
end
return current
"""


@asynccontextmanager
async def lifespan(_app):
    init_catalog(database())
    yield


app.router.lifespan_context = lifespan


class Listing(BaseModel):
    sku: str
    product_id: str
    seller_id: str
    seller_state: str
    category_id: str
    category_name: str
    name: str
    price_minor: int
    published_at: datetime
    available: int


class Page(BaseModel):
    items: list[Listing]
    next_cursor: str | None
    has_more: bool
    catalog_revision: int
    total_matching: int | None = None


class PriceFacet(BaseModel):
    price_band: PriceBand
    min_price_minor: int
    max_price_minor: int | None
    count: int


class CatalogPage(Page):
    price_facets: list[PriceFacet]


class Category(BaseModel):
    category_id: str
    name: str


class Product(BaseModel):
    product_id: str
    name: str
    category_id: str
    category_name: str
    offers: list[Listing]


def normalized(text: str) -> str:
    value = unicodedata.normalize("NFKD", text.lower().replace("đ", "d"))
    return " ".join("".join(c for c in value if not unicodedata.combining(c)).split())


@lru_cache
def cache():
    return Redis.from_url(os.environ["REDIS_URL"], decode_responses=True, socket_timeout=0.2, socket_connect_timeout=0.2)


def revision(db, session=None) -> int:
    record = db.catalog_meta.find_one({"_id": "revision"}, session=session)
    return int((record or {}).get("value", 0))


def tagged(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:32]


def cached(suffix: str, load, ttl: int, jitter: int, expected_revision: int | None = None):
    db = database()

    def read_snapshot():
        with mongo().start_session() as session:
            with session.start_transaction(read_concern=ReadConcern("snapshot")):
                current = revision(db, session)
                check_revision(expected_revision, current)
                return current, load(db, session, current)

    if ttl == 0:
        return read_snapshot()[1], "BYPASS"
    try:
        client = cache()
        current = client.get(REVISION_KEY)
        if current is None:
            current = client.eval(SYNC_REVISION, 1, REVISION_KEY, revision(db))
        cached_revision = int(current)
        check_revision(expected_revision, cached_revision)
        key = f"catalog:v1:{cached_revision}:{suffix}"
        if (value := client.get(key)) is not None:
            return json.loads(value), "HIT"
        with fill_locks[hash(key) % len(fill_locks)]:
            if (value := client.get(key)) is not None:
                return json.loads(value), "HIT"
            latest, payload = read_snapshot()
            if latest != cached_revision:
                client.eval(SYNC_REVISION, 1, REVISION_KEY, latest)
            client.set(f"catalog:v1:{latest}:{suffix}", json_bytes(payload), ex=ttl + random.randint(0, jitter))
            return payload, "MISS"
    except RedisError as exc:
        logger.debug("catalog cache fallback %s", type(exc).__name__)
        return read_snapshot()[1], "BYPASS"


def check_revision(expected: int | None, actual: int):
    if expected is not None and actual != expected:
        raise ApiError(409, "CATALOG_CHANGED", "Danh mục vừa cập nhật. Vui lòng tải lại trang đầu.")


def add_stock(items: list[dict]) -> list[dict]:
    stock = {
        row["_id"]: max(row["on_hand"] - row["reserved"], 0)
        for row in database().inventory.find({"_id": {"$in": [item["sku"] for item in items]}})
    }
    return [{**item, "available": stock.get(item["sku"], 0)} for item in items]


@app.get("/api/user/catalog/categories", response_model=list[Category])
def categories(response: Response):
    def load(db, session, _revision):
        return [public(doc) for doc in db.categories.find({"visible": True}, session=session).sort("name", 1)]
    items, state = cached("categories", load, 300, 30)
    response.headers["X-Cache"] = state
    return items


def listing_page(response: Response, category_id: str, seller_id: str, q: str, sort: str,
                 limit: int, cursor: str, admin_view: bool, price_band: PriceBand | None = None,
                 page_number: int | None = None):
    offset = page_offset(page_number, limit, cursor)
    name = normalized(q)
    if sort.startswith("price") and not category_id and not name:
        raise ApiError(400, "VALIDATION_ERROR", "Hãy chọn danh mục để sắp xếp theo giá.")
    fields = NAME if name else NEWEST
    if not name and sort.startswith("price"):
        fields = PRICE if sort == "price_asc" else [(key, -direction) for key, direction in PRICE]
    field, direction = fields[0]
    query = [category_id, seller_id, name, fields, limit, admin_view]
    filters = {} if admin_view else {"visible": True}
    if category_id:
        filters["category_id"] = category_id
    if seller_id:
        filters["seller_id"] = seller_id
    if name:
        filters["name_normalized"] = {"$regex": "^" + re.escape(name)}
    if price_band:
        if not category_id or q:
            raise ApiError(400, "VALIDATION_ERROR", "Hãy chọn danh mục và bỏ từ khóa để lọc theo khoảng giá.")
        lower, upper = PRICE_BANDS[price_band]
        price_range = {"$gte": lower}
        if upper is not None:
            price_range["$lt"] = upper
        filters["price_minor"] = price_range
        query.append(price_band)
    fingerprint = tagged(json_bytes(query).decode())
    position = f"number:{page_number}" if page_number is not None else ""
    depth = (page_number or 1) - 1
    expected_revision = None
    if cursor:
        data = decode_cursor(cursor)
        if data.get("query") != fingerprint:
            raise ApiError(400, "INVALID_CURSOR", "Con trỏ không khớp bộ lọc đang chọn.")
        try:
            last = datetime.fromisoformat(data["last"]) if field == "published_at" else data["last"]
            depth = int(data["depth"])
            expected_revision = int(data["revision"])
            position = tagged(json_bytes([data["last"], data["sku"]]).decode())
            op = "$gt" if direction == 1 else "$lt"
            filters["$or"] = [{field: {op: last}}, {field: last, "_id": {op: data["sku"]}}]
        except (KeyError, TypeError, ValueError) as exc:
            raise ApiError(400, "INVALID_CURSOR", "Con trỏ phân trang không hợp lệ.") from exc

    def load(db, session, current):
        listings = db.catalog_listings
        total = listings.count_documents(filters, session=session) if page_number is not None else None
        docs = []
        if total is None or offset < total:
            docs = list(listings.find(filters, session=session).sort(fields).skip(offset).limit(limit + 1))
        more = len(docs) > limit
        batch = docs[:limit]
        next_cursor = None
        if more:
            last = batch[-1][field]
            next_cursor = encode_cursor({
                "query": fingerprint, "last": last.isoformat() if isinstance(last, datetime) else last,
                "sku": batch[-1]["_id"], "revision": current, "depth": depth + 1,
            })
        return {"items": [public(doc) for doc in batch], "has_more": more,
                "next_cursor": next_cursor, "catalog_revision": current, "total_matching": total}

    ttl = 45 if not admin_view and not name and depth < 3 else 0
    page, state = cached(f"page:{fingerprint}:{position or 'first'}", load, ttl, 15, expected_revision)
    response.headers["X-Cache"] = state
    return {**page, "items": add_stock(page["items"])}


TextFilter = Annotated[str, Query(max_length=100)]
Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str, Query(max_length=2048)]
Sort = Literal["newest", "price_asc", "price_desc"]


def price_facets(category_id: str, seller_id: str, catalog_revision: int):
    db = database()
    manifest = db.catalog_meta.find_one({"_id": facet_manifest_id(catalog_revision)})
    if manifest is None:
        return []
    scope = db.catalog_price_facets.find_one({"_id": facet_scope_id(manifest["batch"], category_id, seller_id)})
    counts = scope["counts"] if scope else {}
    return [
        {"price_band": band, "min_price_minor": lower, "max_price_minor": upper, "count": counts.get(band, 0)}
        for band, (lower, upper) in PRICE_BANDS.items()
    ]


@app.get("/api/user/catalog/products", response_model=CatalogPage)
def products(response: Response, category_id: TextFilter = "", seller_id: TextFilter = "",
             q: TextFilter = "", sort: Sort = "newest", limit: Limit = 24, cursor: Cursor = "",
             price_band: PriceBand | None = None, page: PageNumber = None):
    result = listing_page(response, category_id, seller_id, q, sort, limit, cursor, False, price_band, page)
    facets = price_facets(category_id, seller_id, result["catalog_revision"]) if category_id and not q else []
    return {**result, "price_facets": facets}


@app.get("/api/admin/products", response_model=Page, dependencies=[Depends(admin)])
def admin_products(response: Response, category_id: TextFilter = "", seller_id: TextFilter = "",
                   q: TextFilter = "", sort: Sort = "newest", limit: Limit = 24, cursor: Cursor = "",
                   page: PageNumber = None):
    return listing_page(response, category_id, seller_id, q, sort, limit, cursor, True, page_number=page)


@app.get("/api/user/catalog/products/{product_id}", response_model=Product)
def detail(product_id: str, response: Response):
    def load(db, session, _current):
        product = db.products.find_one({"_id": product_id}, session=session)
        offers = [public(doc) for doc in db.catalog_listings.find(
            {"product_id": product_id, "visible": True}, session=session
        ).sort(PRICE)]
        if not product or not offers:
            raise ApiError(404, "NOT_FOUND", "Sản phẩm hiện không có trong cửa hàng.")
        return {"product_id": product_id, "name": product["name"], "category_id": product["category_id"],
                "category_name": product["category_name"], "offers": offers}
    doc, state = cached(f"product:{product_id}", load, 90, 15)
    response.headers["X-Cache"] = state
    return {**doc, "offers": add_stock(doc["offers"])}
