from contextlib import asynccontextmanager
from datetime import datetime
from datetime import timedelta
import hashlib
import hmac
import json
import logging
import os
import re
import time
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from pymongo.errors import PyMongoError
from starlette.concurrency import run_in_threadpool

from commerce import (ApiError, application, database, mongo, now, require_service_auth,
                      require_service_auth_bound_to_path, require_service_auth_bound_to_path_and_body,
                      write_order_event)

app = application("payment")
logger = logging.getLogger("uvicorn.error")
PAYMENT_STATUS_READ = [Depends(require_service_auth_bound_to_path("payment", "payment.status.read", "order"))]
PAYMENT_INTENT_WRITE = [Depends(require_service_auth_bound_to_path_and_body(
    "payment", "payment.intent.write", "order", ("order_id",)
))]
PAYMENT_REFUND = [Depends(require_service_auth_bound_to_path("payment", "payment.refund", "order"))]
PAYMENT_EVENTS_READ = [Depends(require_service_auth_bound_to_path("payment", "payment.events.read", "order"))]
PAYMENT_WEBHOOK_MONITOR_READ = [Depends(require_service_auth("payment", "payment.webhook_monitor.read"))]


class SandboxPayment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total_minor: int = Field(ge=0, strict=True)
    currency: Literal["BRL"]
    method: Literal["SANDBOX_SUCCESS", "SANDBOX_FAILURE"]


class PaymentResult(SandboxPayment):
    model_config = ConfigDict(extra="ignore")
    payment_id: str
    order_id: str
    status: Literal["PENDING", "SUCCEEDED", "FAILED", "REFUNDED"]
    provider: Literal["sandbox"] = "sandbox"
    sandbox: bool = True
    provider_transaction_id: str | None = None
    provider_event_id: str | None = None
    webhook_received_at: datetime | None = None


class ProviderWebhook(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_event_id: Annotated[str, StringConstraints(min_length=1, max_length=128,
                                                        pattern=r"^[A-Za-z0-9._:-]+$")]
    order_id: UUID
    status: Literal["SUCCEEDED", "FAILED"]
    total_minor: int = Field(ge=0, strict=True)
    currency: Literal["BRL"]
    provider_transaction_id: Annotated[str, StringConstraints(min_length=1, max_length=128,
                                                              pattern=r"^[A-Za-z0-9._:-]+$")]


class WebhookReceipt(BaseModel):
    received: bool = True
    duplicate: bool
    order_id: str
    status: Literal["PENDING", "SUCCEEDED", "FAILED", "REFUNDED"]


class PaymentEventSummary(BaseModel):
    event_id: str
    event_type: str
    aggregate_version: int
    occurred_at: datetime
    correlation_id: UUID


class WebhookSecurityEventSummary(BaseModel):
    occurred_at: datetime
    correlation_id: UUID
    reason_code: str
    body_size_bytes: int


class WebhookSecurityMonitoring(BaseModel):
    rejected_attempts_24h: int
    latest_rejection_at: datetime | None
    recent_rejections: list[WebhookSecurityEventSummary]


WEBHOOK_TOLERANCE_SECONDS = 300
WEBHOOK_SIGNATURE_PATTERN = re.compile(r"^t=(\d{1,12}),v1=([a-f0-9]{64})$")


@asynccontextmanager
async def lifespan(_app):
    database().payments.create_index([("order_id", 1)], name="order_payment")
    database().payment_webhook_events.create_index("provider_event_id", unique=True, name="provider_event_unique")
    database().webhook_security_events.create_index([("occurred_at", -1)], name="webhook_security_time")
    yield


app.router.lifespan_context = lifespan


@app.get("/internal/payments/{order_id}", response_model=PaymentResult, dependencies=PAYMENT_STATUS_READ)
def payment_status(order_id: UUID):
    payment = database().payments.find_one({"_id": str(order_id)})
    if not payment:
        raise ApiError(404, "PAYMENT_NOT_FOUND", "Chưa có giao dịch thanh toán.")
    return payment


@app.get("/internal/payments/{order_id}/events", response_model=list[PaymentEventSummary], dependencies=PAYMENT_EVENTS_READ)
def payment_events(order_id: UUID):
    rows = database().outbox_events.find({"order_id": str(order_id)}, {
        "_id": 0, "event_id": 1, "event_type": 1, "aggregate_version": 1,
        "occurred_at": 1, "correlation_id": 1,
    }).sort([("occurred_at", 1), ("event_id", 1)]).limit(100)
    return list(rows)


@app.get("/internal/payments/webhooks/security-monitoring", response_model=WebhookSecurityMonitoring,
         dependencies=PAYMENT_WEBHOOK_MONITOR_READ)
def webhook_security_monitoring():
    since = now() - timedelta(hours=24)
    collection = database().webhook_security_events
    recent = list(collection.find({"occurred_at": {"$gte": since}}, {
        "_id": 0, "occurred_at": 1, "correlation_id": 1, "reason_code": 1, "body_size_bytes": 1,
    }).sort([("occurred_at", -1), ("_id", -1)]).limit(10))
    return {
        "rejected_attempts_24h": collection.count_documents({"occurred_at": {"$gte": since}}),
        "latest_rejection_at": recent[0]["occurred_at"] if recent else None,
        "recent_rejections": recent,
    }


@app.put("/internal/payments/{order_id}", response_model=PaymentResult, dependencies=PAYMENT_INTENT_WRITE)
def pay(order_id: UUID, payload: SandboxPayment, request: Request):
    db = database()
    secret = webhook_secret()
    auto_callback = os.getenv("COMMERCE_PAYMENT_SANDBOX_AUTO_CALLBACK", "true").strip().lower()
    if auto_callback not in {"true", "false"}:
        raise ApiError(503, "PAYMENT_CALLBACK_MODE_INVALID", "Cấu hình callback sandbox không hợp lệ.")
    fields = payload.model_dump()
    order = str(order_id)
    succeeded = payload.method == "SANDBOX_SUCCESS"
    outcome = "SUCCEEDED" if succeeded else "FAILED"

    def create_intent(session):
        existing = db.payments.find_one({"_id": order}, session=session)
        if existing:
            if any(existing[key] != value for key, value in fields.items()):
                raise ApiError(409, "PAYMENT_CONFLICT", "Thông tin thanh toán không khớp giao dịch đã ghi.")
            return existing
        payment = {
            "_id": order, "order_id": order, **fields, "payment_id": str(uuid4()),
            "provider": "sandbox", "sandbox": True,
            "provider_transaction_id": str(uuid4()), "provider_event_id": str(uuid4()),
            "status": "PENDING", "updated_at": now(),
        }
        db.payments.insert_one(payment, session=session)
        return payment

    with mongo().start_session() as session:
        payment = session.with_transaction(create_intent)

    # The local sandbox sends a signed callback through the same verification
    # and idempotency path used by the provider-facing endpoint.
    if payment["status"] == "PENDING" and auto_callback == "true":
        event = ProviderWebhook(
            provider_event_id=payment["provider_event_id"], order_id=order_id, status=outcome,
            total_minor=payment["total_minor"], currency=payment["currency"],
            provider_transaction_id=payment["provider_transaction_id"],
        )
        raw = canonical_webhook(event)
        timestamp = int(time.time())
        signature = sign_webhook(secret, timestamp, raw)
        apply_webhook(raw, f"t={timestamp},v1={signature}", request.state.correlation_id)
    return db.payments.find_one({"_id": order})


def canonical_webhook(event: ProviderWebhook) -> bytes:
    return json.dumps(event.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode()


def webhook_secret() -> bytes:
    secret = os.getenv("COMMERCE_PAYMENT_WEBHOOK_SECRET", "")
    if len(secret) < 32:
        raise ApiError(503, "WEBHOOK_NOT_CONFIGURED", "Webhook sandbox chưa được cấu hình.")
    return secret.encode("utf-8")


def sign_webhook(secret: bytes, timestamp: int, raw: bytes) -> str:
    signed = str(timestamp).encode() + b"." + raw
    return hmac.new(secret, signed, hashlib.sha256).hexdigest()


def verify_webhook(raw: bytes, signature_header: str) -> None:
    match = WEBHOOK_SIGNATURE_PATTERN.fullmatch(signature_header)
    if not match:
        raise ApiError(401, "INVALID_WEBHOOK_SIGNATURE", "Chữ ký webhook không hợp lệ.")
    timestamp_text, supplied = match.groups()
    timestamp = int(timestamp_text)
    if abs(int(time.time()) - timestamp) > WEBHOOK_TOLERANCE_SECONDS:
        raise ApiError(401, "WEBHOOK_EXPIRED", "Webhook đã quá thời hạn xử lý.")
    expected = sign_webhook(webhook_secret(), timestamp, raw)
    if not hmac.compare_digest(expected, supplied):
        raise ApiError(401, "INVALID_WEBHOOK_SIGNATURE", "Chữ ký webhook không hợp lệ.")


def apply_webhook(raw: bytes, signature_header: str, correlation_id: str) -> WebhookReceipt:
    db = database()
    verify_webhook(raw, signature_header)
    try:
        event = ProviderWebhook.model_validate_json(raw)
    except ValidationError as exc:
        raise ApiError(422, "INVALID_WEBHOOK", "Dữ liệu webhook không hợp lệ.") from exc
    body_hash = hashlib.sha256(canonical_webhook(event)).hexdigest()
    order = str(event.order_id)

    def write(session):
        prior = db.payment_webhook_events.find_one({"_id": event.provider_event_id}, session=session)
        if prior:
            if prior["payload_hash"] != body_hash:
                raise ApiError(409, "WEBHOOK_EVENT_CONFLICT", "Mã sự kiện đã được dùng với nội dung khác.")
            payment = db.payments.find_one({"_id": order}, session=session)
            return WebhookReceipt(duplicate=True, order_id=order, status=payment["status"])

        payment = db.payments.find_one({"_id": order}, session=session)
        if not payment:
            raise ApiError(404, "PAYMENT_NOT_FOUND", "Không tìm thấy giao dịch thanh toán.")
        if payment["total_minor"] != event.total_minor or payment["currency"] != event.currency:
            raise ApiError(409, "PAYMENT_AMOUNT_CONFLICT", "Số tiền webhook không khớp giao dịch.")
        expected_status = "SUCCEEDED" if payment["method"] == "SANDBOX_SUCCESS" else "FAILED"
        if event.status != expected_status or event.provider_transaction_id != payment["provider_transaction_id"]:
            raise ApiError(409, "PAYMENT_PROVIDER_CONFLICT", "Kết quả webhook không khớp giao dịch sandbox.")
        if payment["status"] != "PENDING":
            raise ApiError(409, "PAYMENT_ALREADY_FINAL", "Giao dịch thanh toán đã có kết quả cuối.")

        timestamp = now()
        updated = db.payments.update_one(
            {"_id": order, "status": "PENDING"},
            {"$set": {"status": event.status, "provider_event_id": event.provider_event_id,
                      "webhook_received_at": timestamp, "updated_at": timestamp}},
            session=session,
        )
        if updated.matched_count != 1:
            raise ApiError(409, "PAYMENT_ALREADY_FINAL", "Giao dịch thanh toán đã có kết quả cuối.")
        db.payment_webhook_events.insert_one({
            "_id": event.provider_event_id, "provider_event_id": event.provider_event_id,
            "order_id": order, "payload_hash": body_hash, "status": event.status,
            "received_at": timestamp, "correlation_id": correlation_id,
        }, session=session)
        fields = {"payment_id": payment["payment_id"], "provider_event_id": event.provider_event_id,
                  "provider_transaction_id": event.provider_transaction_id,
                  "total_minor": event.total_minor, "currency": event.currency}
        write_order_event(db, session, "PaymentSucceeded" if event.status == "SUCCEEDED" else "PaymentFailed",
                          order, 1, correlation_id, fields)
        return WebhookReceipt(duplicate=False, order_id=order, status=event.status)

    with mongo().start_session() as session:
        try:
            return session.with_transaction(write)
        except Exception as exc:
            # Concurrent duplicate deliveries can race on the unique provider event index.
            prior = db.payment_webhook_events.find_one({"_id": event.provider_event_id})
            if prior and prior.get("payload_hash") == body_hash:
                payment = db.payments.find_one({"_id": order})
                return WebhookReceipt(duplicate=True, order_id=order, status=payment["status"])
            raise


@app.post("/payments/webhooks/provider", response_model=WebhookReceipt)
async def provider_webhook(request: Request, signature: str = Header(default="", alias="X-Sandbox-Signature")):
    raw = await request.body()
    try:
        if len(raw) > 16_384:
            raise ApiError(413, "WEBHOOK_TOO_LARGE", "Webhook vượt quá kích thước cho phép.")
        return await run_in_threadpool(apply_webhook, raw, signature, request.state.correlation_id)
    except ApiError as exc:
        if 400 <= exc.status < 500:
            audit = {
                "_id": str(uuid4()), "occurred_at": now(), "correlation_id": request.state.correlation_id,
                "actor_role": "UNVERIFIED_PROVIDER", "action": "payment.webhook.rejected",
                "reason_code": exc.code, "body_size_bytes": len(raw),
            }
            try:
                await run_in_threadpool(database().webhook_security_events.insert_one, audit)
            except PyMongoError:
                logger.warning("Webhook rejection audit unavailable correlation_id=%s reason=%s",
                               request.state.correlation_id, exc.code)
            logger.warning("Payment webhook rejected correlation_id=%s reason=%s body_size_bytes=%s",
                           request.state.correlation_id, exc.code, len(raw))
        raise


@app.post("/internal/payments/{order_id}/refund", response_model=PaymentResult, dependencies=PAYMENT_REFUND)
def refund(order_id: UUID, request: Request):
    db = database()
    order = str(order_id)

    def write(session):
        payment = db.payments.find_one({"_id": order}, session=session)
        if not payment:
            raise ApiError(404, "PAYMENT_NOT_FOUND", "Chưa có giao dịch thanh toán.")
        if payment["status"] == "REFUNDED":
            return payment
        if payment["status"] != "SUCCEEDED":
            raise ApiError(409, "PAYMENT_CONFLICT", "Giao dịch này không thể hoàn tiền.")
        changes = {"status": "REFUNDED", "updated_at": now()}
        db.payments.update_one({"_id": order}, {"$set": changes}, session=session)
        write_order_event(db, session, "PaymentRefunded", order, 2, request.state.correlation_id,
                          {key: payment[key] for key in ("payment_id", "total_minor", "currency")})
        return {**payment, **changes}

    with mongo().start_session() as session:
        return session.with_transaction(write)
