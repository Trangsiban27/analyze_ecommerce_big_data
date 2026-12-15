"""Independent OrderPlaced outbox consumer and Admin read API."""

import logging
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, ValidationError, model_validator
from pymongo import ReturnDocument

from commerce import ApiError, admin, database, mongo, now, service_request

router = APIRouter(prefix="/api/admin", dependencies=[Depends(admin)], tags=["commerce-risk"])
logger = logging.getLogger("uvicorn.error")
COMMERCE_SOURCE = "commerce_demo"
MAX_ATTEMPTS = 3


class ShapContribution(BaseModel):
    feature: str
    label: str
    display_value: Any = None
    shap_value: float
    abs_shap: float
    direction: Literal["increase_risk", "decrease_risk"]


class ScoreResult(BaseModel):
    status: Literal["EXPERIMENTAL", "UNAVAILABLE"]
    reason_code: str | None = None
    model_id: str | None = None
    bundle_hash: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None
    data_version: str | None = None
    evidence: Literal["EVALUATED_V6", "TECHNICAL_FIXTURE"] | None = None
    raw_score: float | None = Field(default=None, ge=0, le=1)
    raw_margin: float | None = None
    calibrated_score: float | None = Field(default=None, ge=0, le=1)
    threshold: float | None = Field(default=None, ge=0, le=1)
    shap_space: Literal["log_odds"] | None = None
    shap_base_value: float | None = None
    shap_contributions: list[ShapContribution] | None = None

    @model_validator(mode="after")
    def complete_result(self):
        values = (self.model_id, self.bundle_hash, self.data_version, self.evidence,
                  self.raw_score, self.raw_margin, self.calibrated_score, self.threshold,
                  self.shap_space, self.shap_base_value, self.shap_contributions)
        if self.status == "EXPERIMENTAL" and (self.reason_code or any(value is None for value in values)
                                               or not self.shap_contributions):
            raise ValueError("An experimental result requires scores and model lineage.")
        if self.status == "UNAVAILABLE" and (not self.reason_code or any(value is not None for value in values)):
            raise ValueError("An unavailable result requires a reason and empty scores.")
        return self


class RiskAssessment(BaseModel):
    order_id: str
    source_system: Literal["commerce_demo"] = COMMERCE_SOURCE
    status: Literal["PENDING", "NOT_APPLICABLE", "EXPERIMENTAL", "UNAVAILABLE"]
    event_id: str | None = None
    input_kind: Literal["COMMERCE_DEMO", "SIMULATED_INPUT"] = "COMMERCE_DEMO"
    as_of: datetime | None = None
    assessed_at: datetime | None = None
    next_retry_at: datetime | None = None
    feature_version: str | None = None
    reason_code: str | None = None
    model_id: str | None = None
    bundle_hash: str | None = None
    data_version: str | None = None
    evidence: Literal["EVALUATED_V6", "TECHNICAL_FIXTURE"] | None = None
    raw_score: float | None = None
    raw_margin: float | None = None
    calibrated_score: float | None = None
    threshold: float | None = None
    shap_space: Literal["log_odds"] | None = None
    shap_base_value: float | None = None
    shap_contributions: list[ShapContribution] | None = None


class RiskPage(BaseModel):
    items: list[RiskAssessment]
    total_matching: int


def initialize(db):
    db.outbox_events.create_index([("event_type", 1), ("risk_done_at", 1), ("risk_next_at", 1), ("occurred_at", 1)])
    db.risk_assessments.create_index([("calibrated_score", -1), ("_id", 1)], name="risk_score_order")
    db.risk_assessments.create_index([("status", 1), ("calibrated_score", -1), ("_id", 1)],
                                     name="risk_status_score_order")


def parse_as_of(payload: dict) -> datetime | None:
    try:
        value = datetime.fromisoformat(payload["placed_at"])
        return value if value.tzinfo is not None else None
    except (KeyError, TypeError, ValueError):
        return None


def evaluate(event: dict) -> ScoreResult:
    if event.get("schema_version") != 1 or not isinstance(event.get("payload"), dict):
        return ScoreResult(status="UNAVAILABLE", reason_code="INVALID_SNAPSHOT")
    try:
        data = service_request("risk", "POST", "/internal/commerce-risk/score", event["correlation_id"],
                               payload={**event["payload"], "occurred_at": event["occurred_at"]})
        return ScoreResult.model_validate(data)
    except ApiError as exc:
        logger.warning("Risk scorer unavailable correlation_id=%s status=%s",
                       event.get("correlation_id"), exc.status)
        reason = "INVALID_SNAPSHOT" if exc.status == 422 else "SCORER_UNAVAILABLE"
        return ScoreResult(status="UNAVAILABLE", reason_code=reason)
    except (KeyError, ValidationError) as exc:
        logger.warning("Risk response invalid correlation_id=%s error=%s",
                       event.get("correlation_id"), type(exc).__name__)
        return ScoreResult(status="UNAVAILABLE", reason_code="SCORER_UNAVAILABLE")
    except Exception as exc:
        # Treat unexpected scorer/transport failures like timeouts so the order
        # worker records an unavailable assessment and applies bounded retries.
        logger.warning("Risk scorer unavailable correlation_id=%s error=%s",
                       event.get("correlation_id"), type(exc).__name__)
        return ScoreResult(status="UNAVAILABLE", reason_code="SCORER_UNAVAILABLE")


def save_result(db, event, assessment, next_attempt):
    def write(session):
        fields = {"risk_next_at": next_attempt, "risk_done_at": None if next_attempt else now()}
        claim = {"_id": event["_id"], "risk_token": event["risk_token"]}
        if not db.outbox_events.update_one(claim, {"$set": fields, "$unset": {"risk_token": ""}},
                                           session=session).matched_count:
            return
        order_id = event["order_id"]
        existing = db.risk_assessments.find_one({"_id": order_id}, {"event_id": 1, "next_retry_at": 1}, session=session)
        if existing is None or (existing["event_id"] == event["event_id"] and existing.get("next_retry_at")):
            db.risk_assessments.update_one({"_id": order_id}, {"$set": assessment}, upsert=True, session=session)

    with mongo().start_session() as session:
        session.with_transaction(write)


def work_one():
    db = database()
    timestamp = now()
    event = db.outbox_events.find_one_and_update(
        {"event_type": "OrderPlaced", "risk_done_at": None,
         "$or": [{"risk_next_at": None}, {"risk_next_at": {"$lte": timestamp}}]},
        {"$set": {"risk_next_at": timestamp + timedelta(seconds=30), "risk_token": str(uuid4())},
         "$inc": {"risk_attempts": 1}},
        sort=[("occurred_at", 1), ("_id", 1)], return_document=ReturnDocument.AFTER,
    )
    if event is None:
        return False
    existing = db.risk_assessments.find_one({"_id": event["order_id"]}, {"event_id": 1, "next_retry_at": 1})
    if existing and (existing["event_id"] != event["event_id"] or existing.get("next_retry_at") is None):
        db.outbox_events.update_one({"_id": event["_id"], "risk_token": event["risk_token"]},
                                   {"$set": {"risk_next_at": None, "risk_done_at": now()}, "$unset": {"risk_token": ""}})
        return True
    result = evaluate(event)
    attempts = event["risk_attempts"]
    next_attempt = (now() + timedelta(seconds=2 ** attempts)
                    if result.reason_code in {"SCORER_UNAVAILABLE", "INFERENCE_FAILED"} and attempts < MAX_ATTEMPTS
                    else None)
    payload = event["payload"] if isinstance(event.get("payload"), dict) else {}
    feature_version = payload.get("snapshot_version")
    record = RiskAssessment(
        order_id=event["order_id"], event_id=event["event_id"], as_of=parse_as_of(payload),
        assessed_at=now(), next_retry_at=next_attempt,
        feature_version=feature_version if isinstance(feature_version, str) else None,
        input_kind="SIMULATED_INPUT" if payload.get("input_kind") == "SIMULATED_INPUT" else "COMMERCE_DEMO",
        **result.model_dump(),
    )
    save_result(db, event, record.model_dump(), next_attempt)
    return True


@router.get("/risk-assessments", response_model=RiskPage)
def risk_assessments(
    status: Literal["EXPERIMENTAL", "UNAVAILABLE"] | None = None,
    page: Annotated[int, Query(ge=1, le=2_147_483_647)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
):
    collection = database().risk_assessments
    query = {"source_system": COMMERCE_SOURCE}
    if status:
        query["status"] = status
    total = collection.count_documents(query)
    offset = (page - 1) * limit
    rows = [] if offset >= total else list(collection.find(query).sort(
        [("calibrated_score", -1), ("_id", 1)]).skip(offset).limit(limit))
    return {"items": rows, "total_matching": total}


@router.get("/orders/{order_id}/risk", response_model=RiskAssessment)
def order_risk(order_id: UUID):
    key = str(order_id)
    db = database()
    order = db.orders.find_one({"_id": key}, {"placed_at": 1, "status": 1})
    if not order:
        raise ApiError(404, "NOT_FOUND", "Không tìm thấy đơn hàng.")
    if assessment := db.risk_assessments.find_one({"_id": key, "source_system": COMMERCE_SOURCE}):
        return assessment
    pending = order.get("placed_at") is not None or order["status"] == "PENDING_RESERVATION"
    return {"order_id": key, "status": "PENDING" if pending else "NOT_APPLICABLE", "as_of": order.get("placed_at")}
