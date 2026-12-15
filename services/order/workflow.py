"""Retryable Order orchestration. Only the owning services change stock or payments."""

import asyncio
import logging
import os
from datetime import timedelta
from uuid import uuid4

from pymongo import ReturnDocument

from commerce import ApiError, database, mongo, now, service_request, write_order_event

logger = logging.getLogger("uvicorn.error")
WORK_STATES = ("PENDING_RESERVATION", "PENDING_PAYMENT", "CANCELLATION_PENDING")


def transition(order, status, event_type=None, *, work_token=None, event_payload=None, correlation_id=None, **fields):
    db = database()
    order_id = order["_id"]
    event_correlation_id = correlation_id or order["correlation_id"]
    filters = {"_id": order_id, "version": order["version"], "status": order["status"]}
    if work_token:
        filters["work_token"] = work_token
    timestamp = now()
    status_change = {
        "status": status, "updated_at": timestamp, "attempts": 0, **fields,
    }
    if status in WORK_STATES:
        status_change["work_at"] = timestamp
    unset = {"work_token": ""}
    if status != "CANCELLATION_PENDING":
        unset["cancel_correlation_id"] = ""
    if status not in WORK_STATES:
        unset["work_at"] = ""

    def save(session):
        updated = db.orders.find_one_and_update(
            filters, {"$set": status_change, "$inc": {"version": 1}, "$unset": unset,
                      "$push": {"history": {"status": status, "at": timestamp,
                                            "actor_id": fields.get("last_actor_id")}}},
            return_document=ReturnDocument.AFTER, session=session,
        )
        if not updated:
            raise ApiError(409, "ORDER_CHANGED", "Trạng thái đơn vừa thay đổi. Vui lòng tải lại.")
        if actor_id := fields.get("last_actor_id"):
            db.audit_events.insert_one({
                "_id": str(uuid4()), "occurred_at": timestamp, "correlation_id": event_correlation_id,
                "actor_id": actor_id, "actor_role": "ADMIN", "action": "order.status_transition",
                "resource_type": "order", "resource_id": order_id,
                "from_status": order["status"], "to_status": status,
            }, session=session)
        if event_type:
            write_order_event(db, session, event_type, order_id, updated["version"], event_correlation_id,
                              event_payload if event_payload is not None else {"status": status})
        return updated

    with mongo().start_session() as session:
        return session.with_transaction(save)


def process_order(order):
    order_id = order["_id"]
    state = order["status"]
    workflow_correlation_id = (order.get("cancel_correlation_id") or order["correlation_id"]
                               if state == "CANCELLATION_PENDING" else order["correlation_id"])

    def call(service, method, path, payload=None):
        return service_request(service, method, path, workflow_correlation_id, payload=payload)

    if state == "PENDING_RESERVATION":
        items = [{key: line[key] for key in ("sku", "qty", "price_minor", "price_version")}
                 for line in order["items"]]
        reserved = call("catalog", "POST", "/internal/reservations", {"order_id": order_id, "items": items})
        if reserved["status"] == "REJECTED":
            transition(order, "CANCELLED", "OrderCancelled", work_token=order["work_token"],
                       failure_reason=reserved["reason"])
            return
        if reserved["status"] != "RESERVED":
            raise ApiError(409, "RESERVATION_CONFLICT", "Cần đối soát lượt giữ tồn.")
        placed = now()
        transition(order, "PENDING_PAYMENT", "OrderPlaced", work_token=order["work_token"], placed_at=placed,
                   event_payload={
                       "snapshot_version": "A_CORE_CHECKOUT_V1",
                       "placed_at": placed.isoformat(),
                       "source_system": "commerce_demo",
                       "input_kind": order.get("risk_input_kind") or (
                           "SIMULATED_INPUT" if os.getenv("COMMERCE_RISK_SIMULATED_INPUT") == "true" else "COMMERCE_DEMO"
                       ),
                       "currency": order["currency"], "items_total_minor": order["items_total_minor"],
                       "shipping_minor": order["shipping_minor"],
                       # Match Olist's count of order_item_id rows, not unit quantity.
                       "item_count": len(order["items"]),
                       "seller_count": len({item["seller_id"] for item in order["items"]}),
                       "customer_state": order["address"]["state"],
                       "customer_zip_prefix": order["address"]["zip_code"][:5],
                       "estimated_delivery_at": order["estimated_delivery_at"].isoformat(),
                   })
        return

    if state == "CANCELLATION_PENDING":
        payment = call("payment", "POST", f"/internal/payments/{order_id}/refund")
        if payment["status"] != "REFUNDED":
            raise ApiError(409, "PAYMENT_CONFLICT", "Cần đối soát hoàn tiền.")
        call("catalog", "POST", f"/internal/reservations/{order_id}/restore")
        transition(order, "CANCELLED", "OrderCancelled", work_token=order["work_token"],
                   correlation_id=workflow_correlation_id, payment_status="REFUNDED")
        return

    payment_path = f"/internal/payments/{order_id}"
    payment = None
    try:
        payment = call("payment", "GET", payment_path)
    except ApiError as exc:
        if exc.code != "PAYMENT_NOT_FOUND":
            raise
    if payment is None or payment["status"] == "PENDING":
        # A previous attempt may have stored the sandbox intent but failed
        # before its signed callback committed. PUT reuses that intent/event ID.
        payment = call("payment", "PUT", payment_path, {
            "total_minor": order["total_minor"], "currency": order["currency"], "method": order["payment_method"],
        })
    if (payment["status"] not in ("SUCCEEDED", "FAILED")
            or payment["total_minor"] != order["total_minor"]
            or payment["currency"] != order["currency"]
            or payment["method"] != order["payment_method"]):
        raise ApiError(503, "PAYMENT_UNRESOLVED", "Đang đối soát kết quả thanh toán.")
    succeeded = payment["status"] == "SUCCEEDED"
    action = "consume" if succeeded else "release"
    call("catalog", "POST", f"/internal/reservations/{order_id}/{action}")
    transition(order, "CONFIRMED" if succeeded else "PAYMENT_FAILED",
               "OrderConfirmed" if succeeded else "OrderPaymentFailed",
               work_token=order["work_token"], payment_status=payment["status"], payment_id=payment["payment_id"])


def work_one():
    db = database()
    timestamp = now()
    order = db.orders.find_one_and_update(
        {"status": {"$in": WORK_STATES}, "work_at": {"$lte": timestamp}},
        {"$set": {"work_at": timestamp + timedelta(seconds=30), "work_token": str(uuid4())},
         "$inc": {"attempts": 1}},
        sort=[("work_at", 1)], return_document=ReturnDocument.AFTER,
    )
    if not order:
        return False
    try:
        process_order(order)
    except Exception as exc:
        logger.warning("Order retry order_id=%s state=%s error=%s", order["_id"], order["status"],
                       getattr(exc, "code", type(exc).__name__))
        # HTTP timeout leaves the order and reservation pending. The next attempt reads Payment again.
        db.orders.update_one({"_id": order["_id"], "work_token": order["work_token"]},
                             {"$set": {"work_at": now() + timedelta(seconds=min(30, 2 ** min(order["attempts"], 5)))},
                              "$unset": {"work_token": ""}})
    return True


async def run_worker(stop: asyncio.Event, process_one=work_one, name="Order"):
    while not stop.is_set():
        try:
            if await asyncio.to_thread(process_one):
                continue
        except Exception as exc:
            logger.warning("%s worker temporarily unavailable: %s", name, type(exc).__name__)
        try:
            await asyncio.wait_for(stop.wait(), timeout=0.5)
        except TimeoutError:
            continue
