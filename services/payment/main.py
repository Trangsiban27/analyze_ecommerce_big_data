from contextlib import asynccontextmanager
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from commerce import ApiError, application, database, mongo, now, require_internal_auth, write_order_event

app = application("payment")
INTERNAL = [Depends(require_internal_auth)]


class SandboxPayment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total_minor: int = Field(ge=0, strict=True)
    currency: Literal["BRL"]
    method: Literal["SANDBOX_SUCCESS", "SANDBOX_FAILURE"]


class PaymentResult(SandboxPayment):
    model_config = ConfigDict(extra="ignore")
    payment_id: str
    order_id: str
    status: Literal["SUCCEEDED", "FAILED", "REFUNDED"]


@asynccontextmanager
async def lifespan(_app):
    database().payments.create_index([("order_id", 1)], name="order_payment")
    yield


app.router.lifespan_context = lifespan


@app.get("/internal/payments/{order_id}", response_model=PaymentResult, dependencies=INTERNAL)
def payment_status(order_id: UUID):
    payment = database().payments.find_one({"_id": str(order_id)})
    if not payment:
        raise ApiError(404, "PAYMENT_NOT_FOUND", "Chưa có giao dịch thanh toán.")
    return payment


@app.put("/internal/payments/{order_id}", response_model=PaymentResult, dependencies=INTERNAL)
def pay(order_id: UUID, payload: SandboxPayment, request: Request):
    db = database()
    fields = payload.model_dump()
    order = str(order_id)
    succeeded = payload.method == "SANDBOX_SUCCESS"

    def write(session):
        existing = db.payments.find_one({"_id": order}, session=session)
        if existing:
            if any(existing[key] != value for key, value in fields.items()):
                raise ApiError(409, "PAYMENT_CONFLICT", "Thông tin thanh toán không khớp giao dịch đã ghi.")
            return existing
        payment = {"_id": order, "order_id": order, **fields, "payment_id": str(uuid4()),
                   "status": "SUCCEEDED" if succeeded else "FAILED", "updated_at": now()}
        db.payments.insert_one(payment, session=session)
        write_order_event(db, session, "PaymentSucceeded" if succeeded else "PaymentFailed", order, 1,
                          request.state.correlation_id, {"payment_id": payment["payment_id"], **fields})
        return payment

    with mongo().start_session() as session:
        return session.with_transaction(write)


@app.post("/internal/payments/{order_id}/refund", response_model=PaymentResult, dependencies=INTERNAL)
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
