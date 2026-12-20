from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import logging
import os
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Depends, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError
from redis import Redis
from redis.exceptions import RedisError

from commerce import (ApiError, PageNumber, application, customer, database, decode_cursor, encode_cursor,
                      mongo, mutation_origin, now, page_offset, require_permission, service_request,
                      service_resource_digest, write_order_event)
import risk
from workflow import run_worker, transition

app = application("order")
app.include_router(risk.router)
logger = logging.getLogger("uvicorn.error")
MUTATION = [Depends(mutation_origin)]
Sku = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,100}$")]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128,
                                       pattern=r"^[A-Za-z0-9._-]+$")]
PaymentMethod = Literal["SANDBOX_SUCCESS", "SANDBOX_FAILURE"]
STAFF_RISK_REASON_CODES = frozenset({
    "OOD_CURRENCY", "OOD_GEO", "INVALID_SNAPSHOT", "BUNDLE_NOT_CONFIGURED", "BUNDLE_MISMATCH",
    "SIMULATED_INPUT_REQUIRED", "OOD_FEATURE_RANGE", "INFERENCE_FAILED", "MODEL_VERSION_MISMATCH",
    "SCORER_UNAVAILABLE",
})
STAFF_ORDER_STATUSES = ("CONFIRMED", "SHIPPED")
STAFF_ORDER_PROJECTION = {
    "_id": 1, "status": 1, "version": 1, "correlation_id": 1, "created_at": 1, "placed_at": 1,
    "estimated_delivery_at": 1, "items.sku": 1, "items.name": 1, "items.qty": 1,
    "address.recipient_name": 1, "address.recipient_phone": 1, "address.street": 1,
    "address.number": 1, "address.city": 1, "address.state": 1, "address.zip_code": 1,
    "address.delivery_instructions": 1, "fulfillment_assignment.staff_id": 1,
    "fulfillment_assignment.expires_at": 1,
}
OrderState = Literal["PENDING_RESERVATION", "PENDING_PAYMENT", "CONFIRMED", "PAYMENT_FAILED",
                     "SHIPPED", "DELIVERED", "CANCELLATION_PENDING", "CANCELLED"]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CartUpdate(InputModel):
    qty: int = Field(ge=1, le=99, strict=True)


class CartLine(BaseModel):
    sku: str
    qty: int
    name: str | None = None
    price_minor: int | None = None
    available: int = 0


class Cart(BaseModel):
    items: list[CartLine]
    currency: Literal["BRL"] = "BRL"


class QuoteRequest(InputModel):
    address_id: UUID


class CheckoutRequest(InputModel):
    quote_id: UUID
    payment_method: PaymentMethod


class ReviewInput(InputModel):
    score: int = Field(ge=1, le=5, strict=True)
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class AddressSnapshot(BaseModel):
    address_id: UUID
    label: str
    recipient_name: str | None = None
    recipient_phone: str | None = None
    street: str
    number: str
    city: str
    state: str
    zip_code: str
    delivery_instructions: str = ""


class OrderLine(BaseModel):
    sku: str
    name: str
    product_id: str
    seller_id: str
    qty: int
    price_minor: int


class Quote(BaseModel):
    quote_id: str
    items: list[OrderLine]
    address: AddressSnapshot
    currency: Literal["BRL"]
    items_total_minor: int
    shipping_minor: int
    total_minor: int
    estimated_delivery_at: datetime
    expires_at: datetime


class OrderSummary(BaseModel):
    order_id: str
    customer_id: str
    status: OrderState
    payment_status: Literal["PENDING", "SUCCEEDED", "FAILED", "REFUNDED"]
    total_minor: int
    currency: Literal["BRL"]
    created_at: datetime
    items: list[OrderLine]


class HistoryEntry(BaseModel):
    status: OrderState
    at: datetime


class Review(ReviewInput):
    review_id: str
    review_answer_ts: datetime


class OrderDetail(OrderSummary):
    address: AddressSnapshot
    items_total_minor: int
    shipping_minor: int
    estimated_delivery_at: datetime
    placed_at: datetime | None = None
    delivered_at: datetime | None = None
    payment_id: str | None = None
    failure_reason: str | None = None
    history: list[HistoryEntry]
    review: Review | None = None


class FulfillmentAssignment(BaseModel):
    staff_id: str
    assigned_by: str
    assigned_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    revoked_by: str | None = None


class AdminOrderDetail(OrderDetail):
    correlation_id: UUID
    fulfillment_assignment: FulfillmentAssignment | None = None


class StaffOrderLine(BaseModel):
    sku: str
    name: str
    qty: int


class StaffDeliveryAddress(BaseModel):
    recipient_name: str | None = None
    recipient_phone: str | None = None
    street: str
    number: str
    city: str
    state: str
    zip_code: str
    delivery_instructions: str = ""


class StaffOrderSummary(BaseModel):
    order_id: str
    status: OrderState
    created_at: datetime
    estimated_delivery_at: datetime
    item_count: int
    assignment_expires_at: datetime


class StaffOrderDetail(StaffOrderSummary):
    address: StaffDeliveryAddress
    items: list[StaffOrderLine]


class StaffOrderPage(BaseModel):
    items: list[StaffOrderSummary]
    next_cursor: str | None
    has_more: bool
    total_matching: int | None = None


class StaffRiskSummary(BaseModel):
    order_id: str
    risk_status: Literal["PENDING", "NOT_APPLICABLE", "EXPERIMENTAL", "UNAVAILABLE"]
    reason_code: str | None = None
    assessed_at: datetime | None = None


class AssignmentChange(InputModel):
    action: Literal["assign", "revoke"]
    staff_id: UUID | None = None
    expires_at: datetime | None = None
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=500)]


class AssignmentChangeResponse(BaseModel):
    order_id: str
    assignment: FulfillmentAssignment | None
    changed: bool


class OrderEventSummary(BaseModel):
    event_id: str
    event_type: str
    aggregate_version: int
    occurred_at: datetime
    correlation_id: UUID


class OrderAuditSummary(BaseModel):
    audit_id: str
    occurred_at: datetime
    correlation_id: UUID
    actor_id: str
    actor_role: Literal["ADMIN", "STAFF"]
    action: Literal["order.status_transition", "order.fulfillment_assignment"]
    from_status: OrderState | None = None
    to_status: OrderState | None = None
    previous_staff_id: str | None = None
    assigned_staff_id: str | None = None
    reason: str | None = None


class OrderPage(BaseModel):
    items: list[OrderSummary]
    next_cursor: str | None
    has_more: bool
    total_matching: int | None = None


@asynccontextmanager
async def lifespan(_app):
    db = database()
    for field in ("idempotency_key", "quote_id"):
        db.orders.create_index([("customer_id", 1), (field, 1)], unique=True,
                               partialFilterExpression={field: {"$type": "string"}})
    db.orders.create_index([("customer_id", 1), ("created_at", -1), ("_id", -1)], name="customer_created")
    db.orders.create_index([("status", 1), ("created_at", -1), ("_id", -1)], name="status_created")
    db.orders.create_index([("created_at", -1), ("_id", -1)], name="admin_created")
    db.orders.create_index([("fulfillment_assignment.staff_id", 1), ("status", 1),
                            ("created_at", -1), ("_id", -1)], name="staff_assignee_status_created")
    db.orders.create_index([("risk_input_kind", 1), ("placed_at", 1)], name="risk_input_maturity")
    db.orders.create_index("work_at")
    db.audit_events.create_index([("resource_id", 1), ("occurred_at", -1)], name="audit_resource_time")
    db.audit_events.create_index([("actor_id", 1), ("occurred_at", -1)], name="audit_actor_time")
    db.quotes.create_index("expires_at", expireAfterSeconds=0)
    try:
        risk.initialize(db)
    except PyMongoError as exc:
        logger.warning("Risk indexes unavailable during startup: %s", type(exc).__name__)
    stop = asyncio.Event()
    worker = asyncio.create_task(run_worker(stop))
    risk_worker = asyncio.create_task(run_worker(stop, risk.work_one, "Risk"))
    try:
        yield
    finally:
        stop.set()
        await asyncio.gather(worker, risk_worker)


app.router.lifespan_context = lifespan


def active_customer(claims):
    if claims.get("account_status") != "ACTIVE":
        raise ApiError(403, "CUSTOMER_BLOCKED", "Tài khoản đang bị khóa mua hàng.")


def active_staff(claims):
    if claims.get("account_status") != "ACTIVE":
        raise ApiError(403, "STAFF_BLOCKED", "Tài khoản nhân viên đang bị khóa.")


def offers_for(items, request):
    if not items:
        return {}
    skus = sorted(items)
    offers = service_request("catalog", "POST", "/internal/checkout/offers", request.state.correlation_id,
                             payload={"skus": skus}, action="catalog.checkout.offers.read",
                             resource={"skus_sha256": service_resource_digest(skus)})
    return {offer["sku"]: offer for offer in offers}


def read_cart(customer_id):
    return database().carts.find_one({"_id": customer_id}) or {"items": {}, "version": 0}


def cart_view(items, request):
    offers = offers_for(items, request)
    return {"items": [{"sku": sku, "qty": qty, **offers.get(sku, {})} for sku, qty in items.items()]}


@app.get("/api/user/cart", response_model=Cart)
def cart(request: Request, claims: dict = Depends(customer)):
    return cart_view(read_cart(claims["sub"])["items"], request)


@app.put("/api/user/cart/items/{sku}", response_model=Cart, dependencies=MUTATION)
def set_cart_item(sku: Sku, payload: CartUpdate, request: Request, claims: dict = Depends(customer)):
    active_customer(claims)
    customer_id = claims["sub"]
    offer = offers_for((sku,), request).get(sku)
    if not offer or offer["available"] < payload.qty:
        raise ApiError(409, "STOCK_UNAVAILABLE", "Số lượng vượt quá tồn kho khả dụng.")
    carts = database().carts
    try:
        carts.update_one({"_id": customer_id}, {"$setOnInsert": {"items": {}, "version": 0}}, upsert=True)
    except DuplicateKeyError:
        pass  # Another request already initialized this customer's cart.
    result = carts.find_one_and_update(
        {"_id": customer_id, "$or": [{f"items.{sku}": {"$exists": True}},
         {"$expr": {"$lt": [{"$size": {"$objectToArray": "$items"}}, 50]}}]},
        {"$set": {f"items.{sku}": payload.qty}, "$inc": {"version": 1}}, return_document=ReturnDocument.AFTER,
    )
    if not result:
        raise ApiError(409, "CART_LIMIT", "Giỏ hàng chỉ hỗ trợ tối đa 50 SKU.")
    return cart_view(result["items"], request)


@app.delete("/api/user/cart/items/{sku}", status_code=204, dependencies=MUTATION)
def remove_cart_item(sku: Sku, claims: dict = Depends(customer)):
    database().carts.update_one({"_id": claims["sub"], f"items.{sku}": {"$exists": True}},
                                 {"$unset": {f"items.{sku}": ""}, "$inc": {"version": 1}})


@app.post("/api/user/checkout/quote", response_model=Quote, status_code=201, dependencies=MUTATION)
def quote(payload: QuoteRequest, request: Request, claims: dict = Depends(customer)):
    active_customer(claims)
    customer_id = claims["sub"]
    contents = read_cart(customer_id)
    items = contents["items"]
    if not items:
        raise ApiError(409, "CART_EMPTY", "Giỏ hàng chưa có sản phẩm.")
    address = service_request("customer", "GET",
                              f"/internal/customers/{UUID(customer_id)}/addresses/{payload.address_id}",
                              request.state.correlation_id, action="customer.address.read",
                              resource={"customer_id": str(UUID(customer_id)),
                                        "address_id": str(payload.address_id)})
    offers = offers_for(items, request)
    snapshot = []
    for sku, qty in items.items():
        offer = offers.get(sku)
        if not offer or offer["available"] < qty:
            raise ApiError(409, "STOCK_UNAVAILABLE", "Một mặt hàng trong giỏ đã hết hoặc không đủ số lượng.")
        line = {key: offer[key] for key in ("sku", "name", "product_id", "seller_id", "price_minor", "price_version")}
        snapshot.append({**line, "qty": qty})
    subtotal = sum(item["qty"] * item["price_minor"] for item in snapshot)
    same_state = all(offer["seller_state"] == address["state"] for offer in offers.values())
    freight = 1200 if same_state else 2200
    timestamp = now()
    quote_id = str(uuid4())
    document = {
        "_id": quote_id, "quote_id": quote_id, "customer_id": customer_id, "cart_version": contents["version"],
        "items": snapshot, "address": address, "currency": "BRL", "items_total_minor": subtotal,
        "shipping_minor": freight, "total_minor": subtotal + freight,
        "estimated_delivery_at": timestamp + timedelta(days=7 if same_state else 12),
        "expires_at": timestamp + timedelta(minutes=10),
    }
    database().quotes.insert_one(document)
    return document


@lru_cache
def redis_locks():
    return Redis.from_url(os.environ["REDIS_LOCK_URL"], socket_connect_timeout=0.2, socket_timeout=0.2)


@contextmanager
def checkout_lease(customer_id, quote_id):
    cache = redis_locks()
    lock = f"lock:checkout:v1:{customer_id}:{quote_id}"
    token = str(uuid4())
    try:
        acquired = cache.set(lock, token, nx=True, px=8000)
    except RedisError:
        logger.info("Redis checkout lease unavailable; using MongoDB uniqueness")
        yield
        return
    if not acquired:
        raise ApiError(409, "CHECKOUT_BUSY", "Đơn đang được tạo. Vui lòng thử lại cùng báo giá.")
    try:
        yield
    finally:
        try:
            cache.eval("if redis.call('get',KEYS[1]) == ARGV[1] then return redis.call('del',KEYS[1]) end", 1, lock, token)
        except RedisError:
            logger.info("Checkout lease release deferred to expiry")


@app.post("/api/user/orders", response_model=OrderDetail, status_code=202, dependencies=MUTATION)
def place_order(payload: CheckoutRequest, request: Request, idempotency_key: IdempotencyKey,
                claims: dict = Depends(customer)):
    db = database()
    customer_id = claims["sub"]
    quote_id = str(payload.quote_id)
    key_id = f"{customer_id}:{idempotency_key}"

    def bind_key(order_id, session):
        binding = db.checkout_keys.find_one_and_update(
            {"_id": key_id}, {"$setOnInsert": {"order_id": order_id}},
            upsert=True, return_document=ReturnDocument.AFTER, session=session,
        )
        if binding["order_id"] != order_id:
            raise ApiError(409, "CHECKOUT_CONFLICT", "Khóa đặt hàng đã dùng với đơn khác.")

    def existing(session=None):
        keys = [{"idempotency_key": idempotency_key}, {"quote_id": quote_id}]
        if binding := db.checkout_keys.find_one({"_id": key_id}, session=session):
            keys.append({"_id": binding["order_id"]})
        search = {"customer_id": customer_id, "$or": keys}
        matches = list(db.orders.find(search, session=session).limit(2))
        if not matches:
            return None
        if len(matches) != 1 or matches[0]["quote_id"] != quote_id or matches[0]["payment_method"] != payload.payment_method:
            raise ApiError(409, "CHECKOUT_CONFLICT", "Khóa đặt hàng hoặc báo giá đã dùng với yêu cầu khác.")
        return matches[0]

    previous = existing()
    if previous and previous["idempotency_key"] == idempotency_key:
        return previous
    if not previous:
        active_customer(claims)
    order_id = str(uuid4())

    def create(session):
        if previous := existing(session):
            bind_key(previous["_id"], session)
            return previous
        bind_key(order_id, session)
        timestamp = now()
        current_quote = db.quotes.find_one({"_id": quote_id, "customer_id": customer_id}, session=session)
        if not current_quote:
            raise ApiError(404, "QUOTE_NOT_FOUND", "Báo giá không còn hiệu lực. Vui lòng tạo báo giá mới.")
        if current_quote["expires_at"] <= timestamp:
            raise ApiError(409, "QUOTE_EXPIRED", "Báo giá đã hết hiệu lực.")
        cart_update = db.carts.update_one({"_id": customer_id, "version": current_quote["cart_version"]},
                                         {"$set": {"items": {}}, "$inc": {"version": 1}}, session=session)
        if cart_update.matched_count != 1:
            raise ApiError(409, "CART_CHANGED", "Giỏ hàng đã thay đổi. Vui lòng tạo báo giá mới.")
        doc = {key: current_quote[key] for key in ("quote_id", "items", "address", "currency", "items_total_minor",
                                                    "shipping_minor", "total_minor", "estimated_delivery_at")}
        doc.update({"_id": order_id, "order_id": order_id, "customer_id": customer_id,
                    "correlation_id": request.state.correlation_id, "idempotency_key": idempotency_key,
                    "risk_input_kind": "SIMULATED_INPUT" if os.getenv("COMMERCE_RISK_SIMULATED_INPUT") == "true" else "COMMERCE_DEMO",
                    "payment_method": payload.payment_method, "payment_status": "PENDING",
                    "status": "PENDING_RESERVATION", "version": 1, "created_at": timestamp,
                    "updated_at": timestamp, "work_at": timestamp, "attempts": 0,
                    "history": [{"status": "PENDING_RESERVATION", "at": timestamp, "actor_id": customer_id}]})
        db.orders.insert_one(doc, session=session)
        write_order_event(db, session, "OrderCreated", order_id, 1, request.state.correlation_id,
                          {"status": doc["status"], "source_system": "commerce_demo"})
        return doc

    with checkout_lease(customer_id, quote_id), mongo().start_session() as session:
        try:
            return session.with_transaction(create)
        except DuplicateKeyError:
            return session.with_transaction(create)


def list_orders(scope, filters, limit, cursor, page):
    offset = page_offset(page, limit, cursor)
    if cursor:
        value = decode_cursor(cursor)
        try:
            if value["scope"] != scope or value["filters"] != filters:
                raise ValueError
            last = datetime.fromisoformat(value["date"])
            page_filter = {"$or": [{"created_at": {"$lt": last}},
                                   {"created_at": last, "_id": {"$lt": value["id"]}}]}
        except (KeyError, ValueError, TypeError) as exc:
            raise ApiError(400, "INVALID_CURSOR", "Con trỏ phân trang không hợp lệ.") from exc
    else:
        page_filter = {}
    collection = database().orders
    total = collection.count_documents(filters) if page is not None else None
    docs = []
    if total is None or offset < total:
        docs = list(collection.find(filters | page_filter).sort([("created_at", -1), ("_id", -1)])
                    .skip(offset).limit(limit + 1))
    rows = docs[:limit]
    next_cursor = encode_cursor({"scope": scope, "filters": filters, "date": rows[-1]["created_at"].isoformat(),
                                 "id": rows[-1]["_id"]}) if len(docs) > limit else None
    return {"items": rows, "has_more": next_cursor is not None, "next_cursor": next_cursor, "total_matching": total}


Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str, Query(max_length=2048)]


def active_staff_assignment(staff_id: str, timestamp: datetime | None = None) -> dict:
    return {
        "fulfillment_assignment.staff_id": staff_id,
        "fulfillment_assignment.expires_at": {"$gt": timestamp or now()},
        "fulfillment_assignment.revoked_at": {"$exists": False},
    }


def staff_summary(order: dict) -> dict:
    return {
        "order_id": order["_id"],
        "status": order["status"],
        "created_at": order["created_at"],
        "estimated_delivery_at": order["estimated_delivery_at"],
        "item_count": order.get("item_count", len(order.get("items", []))),
        "assignment_expires_at": order["fulfillment_assignment"]["expires_at"],
    }


def staff_detail(order: dict) -> dict:
    source_address = order.get("address") or {}
    summary = staff_summary(order)
    return {
        **summary,
        "address": {key: source_address.get(key) for key in (
            "recipient_name", "recipient_phone", "street", "number", "city", "state", "zip_code",
        )} | {"delivery_instructions": source_address.get("delivery_instructions") or ""},
        "items": [{key: line[key] for key in ("sku", "name", "qty")} for line in order.get("items", [])],
    }


def find_assigned_order(order_id: UUID, staff_id: str) -> dict:
    order = database().orders.find_one({
        "_id": str(order_id), "status": {"$in": STAFF_ORDER_STATUSES},
        **active_staff_assignment(staff_id),
    }, STAFF_ORDER_PROJECTION)
    if not order:
        raise ApiError(404, "NOT_FOUND", "Không tìm thấy đơn hàng được phân công.")
    return order


@app.get("/api/staff/orders", response_model=StaffOrderPage)
def staff_orders(limit: Limit = 24, cursor: Cursor = "", page: PageNumber = None,
                 claims: dict = Depends(require_permission("order.read_assigned"))):
    active_staff(claims)
    staff_id = claims["sub"]
    offset = page_offset(page, limit, cursor)
    cursor_filters = {"staff_id": staff_id}
    mongo_filter = active_staff_assignment(staff_id) | {"status": {"$in": STAFF_ORDER_STATUSES}}
    if cursor:
        value = decode_cursor(cursor)
        try:
            if value["scope"] != "staff_orders" or value["filters"] != cursor_filters:
                raise ValueError
            last = datetime.fromisoformat(value["date"])
            page_filter = {"$or": [{"created_at": {"$lt": last}},
                                   {"created_at": last, "_id": {"$lt": value["id"]}}]}
        except (KeyError, ValueError, TypeError) as exc:
            raise ApiError(400, "INVALID_CURSOR", "Con trỏ phân trang không hợp lệ.") from exc
    else:
        page_filter = {}

    collection = database().orders
    total = collection.count_documents(mongo_filter) if page is not None else None
    docs = []
    if total is None or offset < total:
        docs = list(collection.aggregate([
            {"$match": mongo_filter | page_filter},
            {"$sort": {"created_at": -1, "_id": -1}},
            {"$skip": offset},
            {"$limit": limit + 1},
            {"$project": {
                "_id": 1, "status": 1, "created_at": 1, "estimated_delivery_at": 1,
                "fulfillment_assignment.expires_at": 1,
                "item_count": {"$size": {"$ifNull": ["$items", []]}},
            }},
        ]))
    rows = docs[:limit]
    next_cursor = encode_cursor({
        "scope": "staff_orders", "filters": cursor_filters,
        "date": rows[-1]["created_at"].isoformat(), "id": rows[-1]["_id"],
    }) if len(docs) > limit else None
    return {"items": [staff_summary(row) for row in rows], "has_more": next_cursor is not None,
            "next_cursor": next_cursor, "total_matching": total}


@app.get("/api/staff/orders/{order_id}", response_model=StaffOrderDetail)
def staff_order_detail(order_id: UUID,
                       claims: dict = Depends(require_permission("order.read_assigned"))):
    active_staff(claims)
    return staff_detail(find_assigned_order(order_id, claims["sub"]))


@app.get("/api/staff/orders/{order_id}/risk-summary", response_model=StaffRiskSummary,
         dependencies=[Depends(require_permission("order.read_assigned"))])
def staff_order_risk_summary(order_id: UUID,
                             claims: dict = Depends(require_permission("risk.read_assigned_summary"))):
    active_staff(claims)
    order = find_assigned_order(order_id, claims["sub"])
    key = str(order_id)
    assessment = database().risk_assessments.find_one(
        {"order_id": key, "source_system": "commerce_demo"},
        {"status": 1, "reason_code": 1, "assessed_at": 1, "attempt_count": 1},
        sort=[("attempt_count", -1), ("assessed_at", -1), ("_id", -1)],
    )
    if assessment:
        reason = assessment.get("reason_code")
        return {
            "order_id": key,
            "risk_status": assessment["status"],
            "reason_code": reason if reason in STAFF_RISK_REASON_CODES else None,
            "assessed_at": assessment.get("assessed_at"),
        }
    is_pending = order.get("placed_at") is not None or order["status"] in {"PENDING_RESERVATION", "PENDING_PAYMENT"}
    return {"order_id": key, "risk_status": "PENDING" if is_pending else "NOT_APPLICABLE"}


@app.get("/api/user/orders", response_model=OrderPage)
def orders(limit: Limit = 24, cursor: Cursor = "", page: PageNumber = None, claims: dict = Depends(customer)):
    return list_orders("user_orders", {"customer_id": claims["sub"]}, limit, cursor, page)


@app.get("/api/admin/orders", response_model=OrderPage,
         dependencies=[Depends(require_permission("order.admin.read"))])
def admin_orders(limit: Limit = 24, cursor: Cursor = "", status: OrderState | None = None, page: PageNumber = None):
    return list_orders("admin_orders", {"status": status} if status else {}, limit, cursor, page)


def find_order(order_id, customer_id=None):
    filters = {"_id": str(order_id)}
    if customer_id:
        filters["customer_id"] = customer_id
    doc = database().orders.find_one(filters)
    if not doc:
        raise ApiError(404, "NOT_FOUND", "Không tìm thấy đơn hàng.")
    return doc


@app.get("/api/user/orders/{order_id}", response_model=OrderDetail)
def order_details(order_id: UUID, claims: dict = Depends(customer)):
    return find_order(order_id, claims["sub"])


@app.get("/api/admin/orders/{order_id}", response_model=AdminOrderDetail,
         dependencies=[Depends(require_permission("order.admin.read"))])
def admin_details(order_id: UUID):
    return find_order(order_id)


@app.get("/api/admin/orders/{order_id}/events", response_model=list[OrderEventSummary],
         dependencies=[Depends(require_permission("order.admin.read")), Depends(require_permission("audit.read"))])
def admin_order_events(order_id: UUID, request: Request):
    key = str(order_id)
    find_order(order_id)
    rows = list(database().outbox_events.find({"order_id": key}, {
        "_id": 0, "event_id": 1, "event_type": 1, "aggregate_version": 1,
        "occurred_at": 1, "correlation_id": 1,
    }).sort([("occurred_at", 1), ("event_id", 1)]).limit(100))
    payment_rows = service_request(
        "payment", "GET", f"/internal/payments/{key}/events", request.state.correlation_id,
        action="payment.events.read", resource={"order_id": key},
    )
    events = rows + payment_rows
    events.sort(key=lambda event: (
        datetime.fromisoformat(event["occurred_at"].replace("Z", "+00:00")), event["event_id"],
    ))
    return events[:100]


@app.get("/api/admin/orders/{order_id}/audit", response_model=list[OrderAuditSummary],
         dependencies=[Depends(require_permission("order.admin.read")), Depends(require_permission("audit.read"))])
def admin_order_audit(order_id: UUID):
    key = str(order_id)
    find_order(order_id)
    rows = database().audit_events.find({"resource_type": "order", "resource_id": key}, {
        "_id": 1, "occurred_at": 1, "correlation_id": 1, "actor_id": 1,
        "actor_role": 1, "action": 1, "from_status": 1, "to_status": 1,
        "previous_staff_id": 1, "assigned_staff_id": 1, "reason": 1,
    }).sort([("occurred_at", 1), ("_id", 1)]).limit(100)
    return [{"audit_id": row.pop("_id"), **row} for row in rows]


@app.post("/api/admin/orders/{order_id}/assignment", response_model=AssignmentChangeResponse,
          dependencies=MUTATION)
def change_assignment(order_id: UUID, payload: AssignmentChange, request: Request,
                      claims: dict = Depends(require_permission("fulfillment.assignment.manage"))):
    staff_id = str(payload.staff_id) if payload.staff_id else None
    expires_at = payload.expires_at
    if payload.action == "assign":
        if staff_id is None or expires_at is None or expires_at.tzinfo is None:
            raise ApiError(400, "INVALID_ASSIGNMENT", "Cần mã nhân viên và thời điểm hết hạn có múi giờ.")
        expires_at = expires_at.astimezone(timezone.utc)
        if expires_at <= now():
            raise ApiError(400, "INVALID_ASSIGNMENT", "Thời điểm hết hạn phải nằm trong tương lai.")
        try:
            verified = service_request("customer", "GET", f"/internal/auth/staff/{staff_id}",
                                       request.state.correlation_id, action="customer.staff.read",
                                       resource={"account_id": staff_id})
        except ApiError as exc:
            if exc.status == 404:
                raise ApiError(422, "STAFF_NOT_ELIGIBLE", "Tài khoản nhận đơn không còn role STAFF đang hoạt động.") from exc
            raise
        if not isinstance(verified, dict) or verified.get("staff_id") != staff_id:
            raise ApiError(503, "STAFF_VERIFICATION_FAILED", "Không thể xác minh tài khoản nhân viên.")
    elif staff_id is not None or expires_at is not None:
        raise ApiError(400, "INVALID_ASSIGNMENT", "Thu hồi assignment không nhận mã nhân viên hoặc thời hạn.")

    db = database()
    order_key = str(order_id)

    def write(session):
        order = db.orders.find_one({"_id": order_key}, session=session)
        if not order:
            raise ApiError(404, "NOT_FOUND", "Không tìm thấy đơn hàng.")
        previous = order.get("fulfillment_assignment") or None
        previous_staff_id = previous.get("staff_id") if previous else None
        timestamp = now()
        if payload.action == "assign":
            if expires_at is None or expires_at <= timestamp:
                raise ApiError(400, "INVALID_ASSIGNMENT", "Assignment đã hết hạn trước khi được lưu.")
            if order["status"] not in {"CONFIRMED", "SHIPPED"}:
                raise ApiError(409, "ORDER_STATE_CONFLICT", "Chỉ có thể phân công đơn đã xác nhận hoặc đang giao.")
            assignment = {
                "staff_id": staff_id, "assigned_by": claims["sub"], "assigned_at": timestamp,
                "expires_at": expires_at,
            }
            event_type = "OrderFulfillmentReassigned" if previous_staff_id and previous_staff_id != staff_id else "OrderFulfillmentAssigned"
            current_staff_id = staff_id
        else:
            if not previous or previous.get("revoked_at"):
                return {"order_id": order_key, "assignment": previous, "changed": False}
            assignment = {**previous, "revoked_at": timestamp, "revoked_by": claims["sub"]}
            event_type = "OrderFulfillmentAssignmentRevoked"
            current_staff_id = None

        updated = db.orders.find_one_and_update(
            {"_id": order_key, "version": order["version"]},
            {"$set": {"fulfillment_assignment": assignment, "updated_at": timestamp},
             "$inc": {"version": 1}},
            return_document=ReturnDocument.AFTER, session=session,
        )
        if not updated:
            raise ApiError(409, "ORDER_CHANGED", "Đơn vừa thay đổi. Vui lòng tải lại trước khi phân công.")
        db.audit_events.insert_one({
            "_id": str(uuid4()), "occurred_at": timestamp, "correlation_id": request.state.correlation_id,
            "actor_id": claims["sub"], "actor_role": "ADMIN", "action": "order.fulfillment_assignment",
            "resource_type": "order", "resource_id": order_key,
            "previous_staff_id": previous_staff_id, "assigned_staff_id": current_staff_id,
            "reason": payload.reason,
        }, session=session)
        write_order_event(db, session, event_type, order_key, updated["version"], request.state.correlation_id, {
            "assignment_changed": True,
        })
        return {"order_id": order_key, "assignment": assignment, "changed": True}

    with mongo().start_session() as session:
        return session.with_transaction(write)


@app.post("/api/admin/orders/{order_id}/{action}", response_model=AdminOrderDetail, dependencies=MUTATION)
def fulfillment(order_id: UUID, action: Literal["ship", "deliver", "cancel"], request: Request,
                claims: dict = Depends(require_permission("fulfillment.admin.transition"))):
    order = find_order(order_id)
    expected, target, event_type = {
        "ship": ("CONFIRMED", "SHIPPED", "OrderShipped"),
        "deliver": ("SHIPPED", "DELIVERED", "OrderDelivered"),
        "cancel": ("CONFIRMED", "CANCELLATION_PENDING", None),
    }[action]
    if order["status"] == target or (action == "cancel" and order.get("payment_status") == "REFUNDED"):
        return order
    if order["status"] != expected:
        raise ApiError(409, "ORDER_STATE_CONFLICT", "Không thể thực hiện thao tác ở trạng thái hiện tại.")
    fields = {"delivered_at": now()} if action == "deliver" else {}
    if action == "cancel":
        fields["cancel_correlation_id"] = request.state.correlation_id
    return transition(order, target, event_type, correlation_id=request.state.correlation_id,
                      last_actor_id=claims["sub"],
                      revoke_assignment_reason=("Đơn đã hủy" if action == "cancel" else
                                                "Đơn đã giao" if action == "deliver" else None),
                      **fields)


@app.post("/api/staff/orders/{order_id}/{action}", response_model=StaffOrderDetail,
          dependencies=[Depends(mutation_origin), Depends(require_permission("order.read_assigned"))])
def staff_fulfillment(order_id: UUID, action: Literal["ship", "deliver"], request: Request,
                      claims: dict = Depends(require_permission("fulfillment.transition_assigned"))):
    active_staff(claims)
    order = find_assigned_order(order_id, claims["sub"])
    expected, target, event_type = {
        "ship": ("CONFIRMED", "SHIPPED", "OrderShipped"),
        "deliver": ("SHIPPED", "DELIVERED", "OrderDelivered"),
    }[action]
    if order["status"] == target:
        return staff_detail(order)
    if order["status"] != expected:
        raise ApiError(409, "ORDER_STATE_CONFLICT", "Không thể thực hiện thao tác ở trạng thái hiện tại.")
    fields = {"delivered_at": now()} if action == "deliver" else {}
    updated = transition(
        order, target, event_type, correlation_id=request.state.correlation_id,
        required_assignee_id=claims["sub"], actor_role="STAFF", last_actor_id=claims["sub"],
        revoke_assignment_reason="Đơn đã giao" if action == "deliver" else None, **fields,
    )
    return staff_detail(updated)


@app.post("/api/user/orders/{order_id}/reviews", response_model=Review, dependencies=MUTATION)
def review_order(order_id: UUID, payload: ReviewInput, request: Request, claims: dict = Depends(customer)):
    db = database()
    values = payload.model_dump()
    timestamp = now()
    # MongoDB stores datetimes at millisecond precision, including on replay.
    answered_at = timestamp.replace(microsecond=(timestamp.microsecond // 1000) * 1000)
    fields = {**values, "review_id": str(uuid4()), "review_answer_ts": answered_at}

    def write(session):
        order = db.orders.find_one({"_id": str(order_id), "customer_id": claims["sub"]}, session=session)
        if not order:
            raise ApiError(404, "NOT_FOUND", "Không tìm thấy đơn hàng.")
        if order["status"] != "DELIVERED":
            raise ApiError(409, "ORDER_STATE_CONFLICT", "Bạn có thể đánh giá sau khi nhận hàng.")
        if existing := order.get("review"):
            if any(existing[key] != value for key, value in values.items()):
                raise ApiError(409, "REVIEW_EXISTS", "Đơn này đã có đánh giá.")
            return existing
        db.orders.update_one({"_id": str(order_id)}, {"$set": {"review": fields}, "$inc": {"version": 1}},
                             session=session)
        write_order_event(db, session, "ReviewSubmitted", str(order_id), order["version"] + 1,
                          request.state.correlation_id,
                          {"review_score": fields["score"], "review_answer_ts": fields["review_answer_ts"].isoformat()})
        return fields

    with mongo().start_session() as session:
        return session.with_transaction(write)
