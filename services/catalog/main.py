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
from uuid import uuid4

from fastapi import Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from pymongo.read_concern import ReadConcern
from redis import Redis
from redis.exceptions import RedisError

from catalog_data import NAME, NEWEST, PRICE, init_catalog
from catalog_price_bands import PRICE_BANDS, PriceBand, facet_manifest_id, facet_scope_id
from checkout import router as checkout_router
from commerce import (ApiError, PageNumber, application, database, decode_cursor, encode_cursor,
                      json_bytes, mongo, mutation_origin, now, page_offset, public, require_permission)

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


class AdminListing(Listing):
    on_hand: int
    reserved: int
    price_version: int
    visible: bool


class AdminPage(BaseModel):
    items: list[AdminListing]
    next_cursor: str | None
    has_more: bool
    catalog_revision: int
    total_matching: int | None = None


class InventoryAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_on_hand: int = Field(ge=0, le=1_000_000, strict=True)
    delta: int = Field(ge=-1_000_000, le=1_000_000, strict=True)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=500)]

    @model_validator(mode="after")
    def nonzero_adjustment(self):
        if self.delta == 0:
            raise ValueError("Inventory adjustment must not be zero.")
        return self


class InventoryAdjustmentResult(BaseModel):
    sku: str
    previous_on_hand: int
    on_hand: int
    reserved: int
    available: int
    version: int


class InventoryAuditSummary(BaseModel):
    audit_id: str
    occurred_at: datetime
    correlation_id: str
    actor_id: str
    actor_role: Literal["ADMIN"]
    action: Literal["inventory.adjustment"]
    delta: int
    previous_on_hand: int
    on_hand: int
    reserved: int
    reason: str


class CatalogAuditSummary(BaseModel):
    audit_id: str
    occurred_at: datetime
    correlation_id: str
    actor_id: str
    actor_role: Literal["ADMIN"]
    action: Literal["catalog.product_created", "catalog.product_renamed", "catalog.offer_updated"]
    resource_type: Literal["product", "offer"]
    resource_id: str
    product_id: str | None = None
    sku: str | None = None
    category_id: str | None = None
    seller_id: str | None = None
    name: str | None = None
    previous_name: str | None = None
    price_minor: int | None = None
    previous_price_minor: int | None = None
    on_hand: int | None = None
    visible: bool | None = None
    previous_visible: bool | None = None
    price_version: int | None = None
    previous_price_version: int | None = None
    reason: str | None = None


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


class SellerOption(BaseModel):
    seller_id: str
    state: str


class AdminProductOptions(BaseModel):
    categories: list[Category]
    sellers: list[SellerOption]


class ProductCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    category_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,100}$")]
    seller_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,100}$")]
    price_minor: int = Field(ge=1, le=100_000_000_000, strict=True)
    on_hand: int = Field(ge=0, le=1_000_000, strict=True)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=500)]


class ProductRename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=500)]


class OfferUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_price_version: int = Field(ge=1, strict=True)
    price_minor: int | None = Field(default=None, ge=1, le=100_000_000_000, strict=True)
    visible: bool | None = Field(default=None, strict=True)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=500)]

    @model_validator(mode="after")
    def require_offer_change(self):
        if self.price_minor is None and self.visible is None:
            raise ValueError("At least one offer field must change.")
        return self


class ProductCreateResult(BaseModel):
    product_id: str
    sku: str
    name: str
    category_id: str
    category_name: str
    seller_id: str
    seller_state: str
    price_minor: int
    price_version: int
    visible: bool
    on_hand: int
    reserved: int
    available: int


class ProductRenameResult(BaseModel):
    product_id: str
    name: str
    changed: bool


class OfferUpdateResult(BaseModel):
    sku: str
    product_id: str
    price_minor: int
    price_version: int
    visible: bool
    changed: bool


def normalized(text: str) -> str:
    value = unicodedata.normalize("NFKD", text.lower().replace("đ", "d"))
    return " ".join("".join(c for c in value if not unicodedata.combining(c)).split())


@lru_cache
def cache():
    return Redis.from_url(os.environ["REDIS_URL"], decode_responses=True, socket_timeout=0.2, socket_connect_timeout=0.2)


def increment_catalog_revision(db, session) -> int:
    result = db.catalog_meta.update_one({"_id": "revision"}, {"$inc": {"value": 1}}, session=session)
    if result.matched_count != 1:
        raise ApiError(503, "CATALOG_REVISION_UNAVAILABLE", "Không thể cập nhật phiên bản danh mục.")
    return revision(db, session)


def publish_catalog_revision(value: int):
    try:
        cache().eval(SYNC_REVISION, 1, REVISION_KEY, value)
    except RedisError as exc:
        logger.debug("catalog revision cache sync %s", type(exc).__name__)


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


def add_stock(items: list[dict], *, include_inventory: bool = False) -> list[dict]:
    stock = {
        row["_id"]: row for row in database().inventory.find(
            {"_id": {"$in": [item["sku"] for item in items]}}
        )
    }
    result = []
    for item in items:
        row = stock.get(item["sku"])
        on_hand = int(row.get("on_hand", 0)) if row else 0
        reserved = int(row.get("reserved", 0)) if row else 0
        enriched = {**item, "available": max(on_hand - reserved, 0)}
        if include_inventory:
            enriched.update({
                "on_hand": on_hand, "reserved": reserved,
                "price_version": int(item.get("price_version", 1)),
                "visible": bool(item.get("visible", False)),
            })
        result.append(enriched)
    return result


@app.get("/api/user/catalog/categories", response_model=list[Category])
def categories(response: Response):
    def load(db, session, _revision):
        return [public(doc) for doc in db.categories.find({"visible": True}, session=session).sort("name", 1)]
    items, state = cached("categories", load, 300, 30)
    response.headers["X-Cache"] = state
    return items


def listing_page(response: Response, category_id: str, seller_id: str, q: str, sort: str,
                 limit: int, cursor: str, admin_view: bool, price_band: PriceBand | None = None,
                 page_number: int | None = None, visible: bool | None = None,
                 stock_status: Literal["in_stock", "out_of_stock"] | None = None):
    offset = page_offset(page_number, limit, cursor)
    name = normalized(q)
    if sort.startswith("price") and not category_id and not name:
        raise ApiError(400, "VALIDATION_ERROR", "Hãy chọn danh mục để sắp xếp theo giá.")
    fields = NAME if name else NEWEST
    if not name and sort.startswith("price"):
        fields = PRICE if sort == "price_asc" else [(key, -direction) for key, direction in PRICE]
    field, direction = fields[0]
    query = [category_id, seller_id, name, fields, limit, admin_view,
             visible if admin_view else None, stock_status if admin_view else None]
    filters = {} if admin_view else {"visible": True}
    if category_id:
        filters["category_id"] = category_id
    if seller_id:
        filters["seller_id"] = seller_id
    if admin_view and visible is not None:
        filters["visible"] = visible
    if name:
        pattern = "^" + re.escape(name)
        filters["$or"] = [
            {"name_normalized": {"$regex": pattern}},
            {"_id": {"$regex": pattern}},
            {"seller_id": {"$regex": pattern}},
        ]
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
            filters.setdefault("$and", []).append({"$or": [
                {field: {op: last}}, {field: last, "_id": {op: data["sku"]}},
            ]})
        except (KeyError, TypeError, ValueError) as exc:
            raise ApiError(400, "INVALID_CURSOR", "Con trỏ phân trang không hợp lệ.") from exc

    def load(db, session, current):
        listings = db.catalog_listings
        if admin_view and stock_status is not None:
            stock_match = {"_available_for_filter": {"$gt": 0} if stock_status == "in_stock" else {"$lte": 0}}
            stock_pipeline = [
                {"$match": filters},
                {"$lookup": {
                    "from": "inventory", "localField": "_id", "foreignField": "_id", "as": "_stock_for_filter",
                }},
                {"$set": {"_available_for_filter": {"$subtract": [
                    {"$ifNull": [{"$arrayElemAt": ["$_stock_for_filter.on_hand", 0]}, 0]},
                    {"$ifNull": [{"$arrayElemAt": ["$_stock_for_filter.reserved", 0]}, 0]},
                ]}}},
                {"$match": stock_match},
            ]
            count = list(listings.aggregate([*stock_pipeline, {"$count": "total"}], session=session))
            total = int(count[0]["total"]) if count else 0
            docs = []
            if page_number is None or offset < total:
                docs = list(listings.aggregate([
                    *stock_pipeline,
                    {"$sort": dict(fields)},
                    {"$skip": offset},
                    {"$limit": limit + 1},
                    {"$project": {"_stock_for_filter": 0, "_available_for_filter": 0}},
                ], session=session))
        else:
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
    return {**page, "items": add_stock(page["items"], include_inventory=admin_view)}


TextFilter = Annotated[str, Query(max_length=100)]
Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str, Query(max_length=2048)]
Sort = Literal["newest", "price_asc", "price_desc"]


def price_facets(category_id: str, seller_id: str, catalog_revision: int):
    db = database()
    manifest = db.catalog_meta.find_one({"_id": facet_manifest_id(catalog_revision)})
    if manifest is None:
        filters = {"visible": True, "category_id": category_id}
        if seller_id:
            filters["seller_id"] = seller_id
        counts = {}
        for band, (lower, upper) in PRICE_BANDS.items():
            price = {"$gte": lower}
            if upper is not None:
                price["$lt"] = upper
            counts[band] = db.catalog_listings.count_documents(filters | {"price_minor": price})
    else:
        scope = db.catalog_price_facets.find_one(
            {"_id": facet_scope_id(manifest["batch"], category_id, seller_id)}
        )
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


@app.get("/api/admin/products", response_model=AdminPage,
         dependencies=[Depends(require_permission("catalog.manage")),
                       Depends(require_permission("inventory.manage"))])
def admin_products(response: Response, category_id: TextFilter = "", seller_id: TextFilter = "",
                   q: TextFilter = "", sort: Sort = "newest", limit: Limit = 24, cursor: Cursor = "",
                   page: PageNumber = None, visible: bool | None = None,
                   stock_status: Literal["in_stock", "out_of_stock"] | None = None):
    return listing_page(response, category_id, seller_id, q, sort, limit, cursor, True,
                        page_number=page, visible=visible, stock_status=stock_status)


Sku = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,100}$")]
ProductId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,100}$")]


@app.get("/api/admin/products/options", response_model=AdminProductOptions,
         dependencies=[Depends(require_permission("catalog.manage"))])
def admin_product_options():
    db = database()
    categories = db.categories.find({"visible": True}, {"_id": 0, "category_id": 1, "name": 1}).sort("name", 1)
    sellers = db.sellers.find({}, {"_id": 0, "seller_id": 1, "state": 1}).sort("seller_id", 1)
    return {"categories": list(categories), "sellers": list(sellers)}


@app.post("/api/admin/products", response_model=ProductCreateResult,
          dependencies=[Depends(mutation_origin), Depends(require_permission("inventory.manage"))])
def create_admin_product(payload: ProductCreate, request: Request,
                         claims: dict = Depends(require_permission("catalog.manage"))):
    db = database()
    product_id = uuid4().hex
    sku = f"{product_id}-{payload.seller_id}"
    timestamp = now()

    def write(session):
        category = db.categories.find_one(
            {"_id": payload.category_id, "visible": True},
            {"category_id": 1, "name": 1}, session=session,
        )
        seller = db.sellers.find_one(
            {"_id": payload.seller_id}, {"seller_id": 1, "state": 1}, session=session,
        )
        if not category:
            raise ApiError(422, "CATEGORY_NOT_AVAILABLE", "Danh mục được chọn không còn hoạt động.")
        if not seller:
            raise ApiError(422, "SELLER_NOT_FOUND", "Không tìm thấy người bán được chọn.")

        name_key = normalized(payload.name)
        common = {
            "product_id": product_id, "name": payload.name, "name_normalized": name_key,
            "category_id": category["category_id"], "category_name": category["name"],
        }
        product = {"_id": product_id, **common}
        offer = {
            "_id": sku, **common, "sku": sku, "seller_id": seller["seller_id"],
            "seller_state": seller["state"], "price_minor": payload.price_minor,
            "price_version": 1, "published_at": timestamp, "visible": True,
        }
        db.products.insert_one(product, session=session)
        db.catalog_listings.insert_one(offer, session=session)
        db.offers.insert_one(offer, session=session)
        db.inventory.insert_one({
            "_id": sku, "product_id": product_id, "seller_id": seller["seller_id"],
            "on_hand": payload.on_hand, "reserved": 0, "version": 1,
        }, session=session)
        revision_value = increment_catalog_revision(db, session)
        db.catalog_audit_events.insert_one({
            "_id": str(uuid4()), "occurred_at": timestamp,
            "correlation_id": request.state.correlation_id, "actor_id": claims["sub"],
            "actor_role": "ADMIN", "action": "catalog.product_created", "resource_type": "product",
            "resource_id": product_id, "sku": sku, "name": payload.name,
            "category_id": category["category_id"], "seller_id": seller["seller_id"],
            "price_minor": payload.price_minor, "price_version": 1, "visible": True,
            "on_hand": payload.on_hand, "reason": payload.reason,
        }, session=session)
        return ({"product_id": product_id, "sku": sku, "name": payload.name,
                 "category_id": category["category_id"], "category_name": category["name"],
                 "seller_id": seller["seller_id"], "seller_state": seller["state"],
                 "price_minor": payload.price_minor, "price_version": 1, "visible": True,
                 "on_hand": payload.on_hand, "reserved": 0, "available": payload.on_hand}, revision_value)

    with mongo().start_session() as session:
        result, revision_value = session.with_transaction(write)
    publish_catalog_revision(revision_value)
    return result


@app.patch("/api/admin/products/{product_id}", response_model=ProductRenameResult,
          dependencies=[Depends(mutation_origin)])
def rename_admin_product(product_id: ProductId, payload: ProductRename, request: Request,
                         claims: dict = Depends(require_permission("catalog.manage"))):
    db = database()
    timestamp = now()

    def write(session):
        product = db.products.find_one({"_id": product_id}, session=session)
        if not product:
            raise ApiError(404, "PRODUCT_NOT_FOUND", "Không tìm thấy sản phẩm.")
        if product["name"] != payload.expected_name:
            raise ApiError(409, "PRODUCT_CHANGED", "Tên sản phẩm vừa thay đổi. Vui lòng tải lại.")
        if product["name"] == payload.name:
            return ({"product_id": product_id, "name": product["name"], "changed": False}, None)

        product_filter = {"_id": product_id, "name": product["name"]}
        changed_product = db.products.update_one(
            product_filter,
            {"$set": {"name": payload.name, "name_normalized": normalized(payload.name)}},
            session=session,
        )
        listing_filter = {"product_id": product_id}
        listing_count = db.catalog_listings.count_documents(listing_filter, session=session)
        offer_count = db.offers.count_documents(listing_filter, session=session)
        if changed_product.matched_count != 1 or listing_count < 1 or listing_count != offer_count:
            raise ApiError(409, "CATALOG_INCONSISTENT", "Dữ liệu sản phẩm và listing cần được đối soát.")
        values = {"name": payload.name, "name_normalized": normalized(payload.name), "updated_at": timestamp}
        listing_update = db.catalog_listings.update_many(listing_filter, {"$set": values}, session=session)
        offer_update = db.offers.update_many(
            listing_filter, {"$set": {"name": payload.name, "name_normalized": normalized(payload.name)}},
            session=session,
        )
        if listing_update.matched_count != listing_count or offer_update.matched_count != offer_count:
            raise ApiError(409, "CATALOG_INCONSISTENT", "Dữ liệu sản phẩm và listing cần được đối soát.")
        revision_value = increment_catalog_revision(db, session)
        db.catalog_audit_events.insert_one({
            "_id": str(uuid4()), "occurred_at": timestamp,
            "correlation_id": request.state.correlation_id, "actor_id": claims["sub"],
            "actor_role": "ADMIN", "action": "catalog.product_renamed", "resource_type": "product",
            "resource_id": product_id, "previous_name": product["name"],
            "name": payload.name, "reason": payload.reason,
        }, session=session)
        return ({"product_id": product_id, "name": payload.name, "changed": True}, revision_value)

    with mongo().start_session() as session:
        result, revision_value = session.with_transaction(write)
    if revision_value is not None:
        publish_catalog_revision(revision_value)
    return result


@app.patch("/api/admin/products/offers/{sku}", response_model=OfferUpdateResult,
          dependencies=[Depends(mutation_origin)])
def update_admin_offer(sku: Sku, payload: OfferUpdate, request: Request,
                       claims: dict = Depends(require_permission("catalog.manage"))):
    db = database()
    timestamp = now()

    def write(session):
        offer = db.offers.find_one({"_id": sku}, session=session)
        listing = db.catalog_listings.find_one({"_id": sku}, session=session)
        if not offer or not listing:
            raise ApiError(404, "SKU_NOT_FOUND", "Không tìm thấy listing cần cập nhật.")
        if offer.get("product_id") != listing.get("product_id") or offer.get("price_minor") != listing.get("price_minor"):
            raise ApiError(409, "CATALOG_INCONSISTENT", "Offer và listing cần được đối soát.")
        price_version = int(offer.get("price_version", 1))
        if price_version != payload.expected_price_version:
            raise ApiError(409, "OFFER_CHANGED", "Giá hoặc trạng thái listing vừa thay đổi. Vui lòng tải lại.")
        current_visible = bool(offer.get("visible", True))
        new_price = payload.price_minor if payload.price_minor is not None else int(offer["price_minor"])
        new_visible = payload.visible if payload.visible is not None else current_visible
        if new_price == int(offer["price_minor"]) and new_visible == current_visible:
            return ({"sku": sku, "product_id": offer["product_id"], "price_minor": new_price,
                     "price_version": price_version, "visible": new_visible, "changed": False}, None)

        next_version = price_version + 1
        changes = {"price_minor": new_price, "price_version": next_version,
                   "visible": new_visible, "updated_at": timestamp}
        expected = {"_id": sku, "price_minor": offer["price_minor"], "visible": current_visible}
        offer_update = db.offers.update_one(expected, {"$set": changes}, session=session)
        listing_update = db.catalog_listings.update_one(expected, {"$set": changes}, session=session)
        if offer_update.matched_count != 1 or listing_update.matched_count != 1:
            raise ApiError(409, "CATALOG_INCONSISTENT", "Offer và listing cần được đối soát.")
        revision_value = increment_catalog_revision(db, session)
        db.catalog_audit_events.insert_one({
            "_id": str(uuid4()), "occurred_at": timestamp,
            "correlation_id": request.state.correlation_id, "actor_id": claims["sub"],
            "actor_role": "ADMIN", "action": "catalog.offer_updated", "resource_type": "offer",
            "resource_id": sku, "product_id": offer["product_id"], "previous_price_minor": offer["price_minor"],
            "price_minor": new_price, "previous_visible": current_visible,
            "visible": new_visible, "previous_price_version": price_version,
            "price_version": next_version, "reason": payload.reason,
        }, session=session)
        return ({"sku": sku, "product_id": offer["product_id"], "price_minor": new_price,
                 "price_version": next_version, "visible": new_visible, "changed": True}, revision_value)

    with mongo().start_session() as session:
        result, revision_value = session.with_transaction(write)
    if revision_value is not None:
        publish_catalog_revision(revision_value)
    return result


@app.get("/api/admin/products/{product_id}/audit", response_model=list[CatalogAuditSummary],
         dependencies=[Depends(require_permission("catalog.manage")),
                       Depends(require_permission("inventory.manage")),
                       Depends(require_permission("audit.read"))])
def catalog_product_audit(product_id: ProductId):
    rows = database().catalog_audit_events.find(
        {"$or": [
            {"resource_type": "product", "resource_id": product_id},
            {"resource_type": "offer", "product_id": product_id},
        ]},
        {"_id": 1, "occurred_at": 1, "correlation_id": 1, "actor_id": 1, "actor_role": 1,
         "action": 1, "resource_type": 1, "resource_id": 1, "product_id": 1, "sku": 1,
         "category_id": 1, "seller_id": 1, "name": 1, "previous_name": 1,
         "price_minor": 1, "previous_price_minor": 1, "on_hand": 1,
         "visible": 1, "previous_visible": 1, "price_version": 1,
         "previous_price_version": 1, "reason": 1},
    ).sort([("occurred_at", -1), ("_id", -1)]).limit(50)
    return [{
        "audit_id": str(row["_id"]), "occurred_at": row["occurred_at"],
        "correlation_id": row["correlation_id"], "actor_id": row["actor_id"],
        "actor_role": row["actor_role"], "action": row["action"],
        "resource_type": row["resource_type"], "resource_id": row["resource_id"],
        "product_id": row.get("product_id"), "sku": row.get("sku"),
        "category_id": row.get("category_id"), "seller_id": row.get("seller_id"),
        "name": row.get("name"), "previous_name": row.get("previous_name"),
        "price_minor": row.get("price_minor"), "previous_price_minor": row.get("previous_price_minor"),
        "on_hand": row.get("on_hand"),
        "visible": row.get("visible"), "previous_visible": row.get("previous_visible"),
        "price_version": row.get("price_version"),
        "previous_price_version": row.get("previous_price_version"), "reason": row.get("reason"),
    } for row in rows]


@app.patch("/api/admin/inventory/{sku}", response_model=InventoryAdjustmentResult,
          dependencies=[Depends(mutation_origin)])
def adjust_inventory(sku: Sku, payload: InventoryAdjustment, request: Request,
                     claims: dict = Depends(require_permission("inventory.manage"))):
    db = database()
    timestamp = now()

    def write(session):
        stock = db.inventory.find_one({"_id": sku}, session=session)
        if not stock:
            raise ApiError(404, "SKU_NOT_FOUND", "Không tìm thấy SKU trong kho.")
        current = int(stock["on_hand"])
        reserved = int(stock["reserved"])
        if current != payload.expected_on_hand:
            raise ApiError(409, "INVENTORY_CHANGED", "Tồn kho vừa thay đổi. Vui lòng tải lại trước khi điều chỉnh.")
        updated_on_hand = current + payload.delta
        if updated_on_hand < 0 or updated_on_hand > 1_000_000:
            raise ApiError(422, "INVALID_STOCK", "Tồn kho sau điều chỉnh phải nằm trong khoảng 0–1.000.000.")
        if updated_on_hand < reserved:
            raise ApiError(409, "STOCK_RESERVED", "Tồn kho mới không được thấp hơn số lượng đang giữ.")

        updated = db.inventory.update_one(
            {"_id": sku, "on_hand": current, "reserved": reserved},
            {"$inc": {"on_hand": payload.delta, "version": 1}, "$set": {"updated_at": timestamp}},
            session=session,
        )
        if updated.modified_count != 1:
            raise ApiError(409, "INVENTORY_CHANGED", "Tồn kho vừa thay đổi. Vui lòng tải lại trước khi điều chỉnh.")
        row = db.inventory.find_one({"_id": sku}, session=session)
        version = int(row.get("version", 1))
        db.catalog_audit_events.insert_one({
            "_id": str(uuid4()), "occurred_at": timestamp,
            "correlation_id": request.state.correlation_id, "actor_id": claims["sub"],
            "actor_role": "ADMIN", "action": "inventory.adjustment", "resource_type": "inventory",
            "resource_id": sku, "delta": payload.delta, "previous_on_hand": current,
            "on_hand": updated_on_hand, "reserved": reserved, "reason": payload.reason,
        }, session=session)
        return {"sku": sku, "previous_on_hand": current, "on_hand": updated_on_hand,
                "reserved": reserved, "available": updated_on_hand - reserved, "version": version}

    with mongo().start_session() as session:
        return session.with_transaction(write)


@app.get("/api/admin/inventory/{sku}/audit", response_model=list[InventoryAuditSummary],
         dependencies=[Depends(require_permission("inventory.manage")),
                       Depends(require_permission("audit.read"))])
def inventory_audit(sku: Sku):
    rows = database().catalog_audit_events.find(
        {"resource_type": "inventory", "resource_id": sku},
        {"_id": 1, "occurred_at": 1, "correlation_id": 1, "actor_id": 1, "actor_role": 1,
         "action": 1, "delta": 1, "previous_on_hand": 1, "on_hand": 1, "reserved": 1, "reason": 1},
    ).sort([("occurred_at", -1), ("_id", -1)]).limit(50)
    return [{"audit_id": row.pop("_id"), **row} for row in rows]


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
