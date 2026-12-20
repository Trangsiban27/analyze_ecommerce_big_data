"""Independent OrderPlaced outbox consumer and Admin read API."""

import logging
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, ValidationError, model_validator
from pymongo import ReturnDocument

from commerce import ApiError, database, mongo, now, require_permission, service_request, service_resource_digest

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_permission("risk.read_full"))],
                    tags=["commerce-risk"])
logger = logging.getLogger("uvicorn.error")
COMMERCE_SOURCE = "commerce_demo"
MAX_ATTEMPTS = 3
KNOWN_INPUT_KINDS = frozenset({"COMMERCE_DEMO", "SIMULATED_INPUT"})


def normalize_input_kind(value: Any) -> str:
    return value if isinstance(value, str) and value in KNOWN_INPUT_KINDS else "UNKNOWN"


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
    feature_version: str | None = None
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
        values = (self.model_id, self.bundle_hash, self.feature_version, self.data_version, self.evidence,
                  self.raw_score, self.raw_margin, self.calibrated_score, self.threshold,
                  self.shap_space, self.shap_base_value, self.shap_contributions)
        if self.status == "EXPERIMENTAL" and (self.reason_code or any(value is None for value in values)
                                               or not self.shap_contributions):
            raise ValueError("An experimental result requires scores and model lineage.")
        if self.status == "UNAVAILABLE" and (not self.reason_code or any(value is not None for value in values)):
            raise ValueError("An unavailable result requires a reason and empty scores.")
        return self


class RiskAssessment(BaseModel):
    attempt_id: str | None = None
    order_id: str
    source_system: Literal["commerce_demo"] = COMMERCE_SOURCE
    status: Literal["PENDING", "NOT_APPLICABLE", "EXPERIMENTAL", "UNAVAILABLE"]
    decision_status: Literal["PENDING", "NOT_APPLICABLE", "EXPERIMENTAL", "UNAVAILABLE"] | None = None
    event_id: str | None = None
    input_kind: Literal["COMMERCE_DEMO", "SIMULATED_INPUT", "UNKNOWN"] = "UNKNOWN"
    as_of: datetime | None = None
    assessed_at: datetime | None = None
    attempt_count: int | None = Field(default=None, ge=1, le=MAX_ATTEMPTS)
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


class PaymentWebhookRejection(BaseModel):
    occurred_at: datetime
    correlation_id: UUID
    reason_code: str
    body_size_bytes: int


class CommerceMonitoring(BaseModel):
    as_of: datetime
    horizon_days: int
    total_orders: int
    placed_orders: int
    order_status_counts: dict[str, int]
    placed_input_kind_counts: dict[str, int]
    risk_status_counts: dict[str, int]
    risk_input_kind_counts: dict[str, int]
    experimental_by_input_kind_counts: dict[str, int]
    risk_evidence_counts: dict[str, int]
    scoring_bundle_status: Literal["NOT_CONFIGURED", "INVALID", "CONFIGURED", "UNAVAILABLE"]
    scoring_bundle_model_id: str | None
    scoring_bundle_hash: str | None
    scoring_bundle_feature_version: str | None
    scoring_bundle_data_version: str | None
    scoring_bundle_evidence: Literal["EVALUATED_V6", "TECHNICAL_FIXTURE"] | None
    pending_risk_events: int
    retrying_risk_events: int
    stuck_risk_events: int
    oldest_pending_age_seconds: int | None
    pending_order_work_count: int
    retrying_order_work_count: int
    due_order_work_count: int
    oldest_pending_order_age_seconds: int | None
    rejected_payment_webhooks_24h: int | None
    recent_payment_webhook_rejections: list[PaymentWebhookRejection]
    payment_webhook_monitoring_status: Literal["AVAILABLE", "UNAVAILABLE"]
    matured_commerce_orders: int
    review_labels_eligible_in_horizon: int
    matured_commerce_orders_without_eligible_review: int
    online_quality_status: Literal["NOT_EVALUABLE_YET"] = "NOT_EVALUABLE_YET"


HORIZON_DAYS = 60


class BundleStatus(BaseModel):
    status: Literal["NOT_CONFIGURED", "INVALID", "CONFIGURED"]
    model_id: str | None = None
    bundle_hash: str | None = None
    feature_version: str | None = None
    data_version: str | None = None
    evidence: Literal["EVALUATED_V6", "TECHNICAL_FIXTURE"] | None = None


def grouped_counts(collection, match: dict, expression: str | dict) -> dict[str, int]:
    rows = collection.aggregate([
        {"$match": match},
        {"$group": {"_id": expression, "count": {"$sum": 1}}},
    ])
    return {str(row["_id"] if row["_id"] is not None else "UNSPECIFIED"): row["count"] for row in rows}


def input_kind_expression(field: str) -> dict:
    value = {"$ifNull": [field, "UNKNOWN"]}
    return {"$cond": [{"$in": [value, ["COMMERCE_DEMO", "SIMULATED_INPUT"]]}, value, "UNKNOWN"]}


def latest_attempt_per_order_pipeline(match: dict) -> list[dict]:
    """Select each order's current assessment while retaining older attempt rows."""
    return [
        {"$match": match},
        {"$sort": {"order_id": 1, "attempt_count": -1, "assessed_at": -1, "_id": -1}},
        {"$group": {"_id": "$order_id", "assessment": {"$first": "$$ROOT"}}},
        {"$replaceRoot": {"newRoot": "$assessment"}},
    ]


def initialize(db):
    db.outbox_events.create_index([("event_type", 1), ("risk_done_at", 1), ("risk_next_at", 1), ("occurred_at", 1)])
    db.risk_assessments.create_index([("calibrated_score", -1), ("_id", 1)], name="risk_score_order")
    db.risk_assessments.create_index([("status", 1), ("calibrated_score", -1), ("_id", 1)],
                                     name="risk_status_score_order")
    db.risk_assessments.create_index(
        [("order_id", 1), ("event_id", 1), ("attempt_count", 1)],
        unique=True,
        name="risk_attempt_unique",
        partialFilterExpression={"attempt_id": {"$exists": True}},
    )
    db.risk_assessments.create_index(
        [("order_id", 1), ("attempt_count", -1), ("assessed_at", -1), ("_id", -1)],
        name="risk_order_latest_attempt",
    )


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
        payload = {**event["payload"], "occurred_at": event["occurred_at"]}
        payload["input_kind"] = normalize_input_kind(payload.get("input_kind"))
        data = service_request("risk", "POST", "/internal/commerce-risk/score", event["correlation_id"],
                               payload=payload, action="risk.score.run",
                               resource={"body_sha256": service_resource_digest(payload)})
        result = ScoreResult.model_validate(data)
        if (result.status == "EXPERIMENTAL"
                and result.feature_version != event["payload"].get("snapshot_version")):
            return ScoreResult(status="UNAVAILABLE", reason_code="MODEL_VERSION_MISMATCH")
        return result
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
        latest = db.risk_assessments.find_one(
            {"order_id": order_id, "source_system": COMMERCE_SOURCE},
            {"event_id": 1, "next_retry_at": 1, "attempt_count": 1},
            sort=[("attempt_count", -1), ("assessed_at", -1), ("_id", -1)],
            session=session,
        )
        if latest is None or (latest["event_id"] == event["event_id"] and latest.get("next_retry_at")):
            # The attempt id is stable for this outbox event + retry ordinal. Keep
            # the record immutable while making transaction retries idempotent.
            db.risk_assessments.update_one(
                {"_id": assessment["attempt_id"]},
                {"$setOnInsert": assessment},
                upsert=True,
                session=session,
            )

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
    existing = db.risk_assessments.find_one(
        {"order_id": event["order_id"], "source_system": COMMERCE_SOURCE},
        {"event_id": 1, "next_retry_at": 1, "attempt_count": 1},
        sort=[("attempt_count", -1), ("assessed_at", -1), ("_id", -1)],
    )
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
    attempt_id = f"{event['event_id']}:{attempts}"
    record = RiskAssessment(
        attempt_id=attempt_id,
        order_id=event["order_id"], event_id=event["event_id"], as_of=parse_as_of(payload),
        assessed_at=now(), attempt_count=attempts, next_retry_at=next_attempt,
        feature_version=feature_version if isinstance(feature_version, str) else None,
        input_kind=normalize_input_kind(payload.get("input_kind")),
        decision_status=result.status,
        **result.model_dump(exclude={"feature_version"}),
    )
    record_document = record.model_dump()
    record_document["_id"] = attempt_id
    save_result(db, event, record_document, next_attempt)
    return True


@router.get("/monitoring", response_model=CommerceMonitoring)
def commerce_monitoring(request: Request):
    db = database()
    timestamp = now()
    orders = db.orders
    assessments = db.risk_assessments
    order_status_counts = grouped_counts(orders, {}, "$status")
    total_orders = orders.count_documents({})
    placed_filter = {"placed_at": {"$exists": True, "$ne": None}}
    placed_orders = orders.count_documents(placed_filter)

    risk_facets = next(assessments.aggregate([
        *latest_attempt_per_order_pipeline({"source_system": COMMERCE_SOURCE}),
        {"$facet": {
            "statuses": [{"$group": {"_id": "$status", "count": {"$sum": 1}}}],
            "input_kinds": [{"$group": {"_id": input_kind_expression("$input_kind"), "count": {"$sum": 1}}}],
            "evidence": [{"$group": {"_id": {"$ifNull": ["$evidence", "NO_MODEL"]},
                                        "count": {"$sum": 1}}}],
        }},
    ]), {})
    counts = lambda rows: {str(row["_id"] if row["_id"] is not None else "UNKNOWN"): row["count"] for row in rows}

    placed_input_rows = db.outbox_events.aggregate([
        {"$match": {"event_type": "OrderPlaced", "payload.source_system": COMMERCE_SOURCE}},
        {"$group": {"_id": "$order_id", "input_kinds": {"$addToSet": input_kind_expression("$payload.input_kind")}}},
        {"$project": {"input_kind": {"$cond": [
            {"$eq": [{"$size": "$input_kinds"}, 1]}, {"$arrayElemAt": ["$input_kinds", 0]}, "UNKNOWN"
        ]}}},
        {"$group": {"_id": "$input_kind", "count": {"$sum": 1}}},
    ])

    pending_filter = {"event_type": "OrderPlaced", "risk_done_at": None,
                      "payload.source_system": COMMERCE_SOURCE}
    pending_events = db.outbox_events
    pending_count = pending_events.count_documents(pending_filter)
    retrying_count = pending_events.count_documents(pending_filter | {"risk_attempts": {"$gte": 2}})
    stuck_count = pending_events.count_documents(pending_filter | {"risk_attempts": {"$gte": MAX_ATTEMPTS}})
    oldest = pending_events.find_one(pending_filter, {"occurred_at": 1}, sort=[("occurred_at", 1)])
    oldest_age = None
    if oldest:
        try:
            occurred = oldest["occurred_at"]
            occurred = occurred if isinstance(occurred, datetime) else datetime.fromisoformat(occurred)
            oldest_age = max(0, int((timestamp - occurred).total_seconds()))
        except (KeyError, TypeError, ValueError):
            pass

    order_work_filter = {"status": {"$in": ["PENDING_RESERVATION", "PENDING_PAYMENT", "CANCELLATION_PENDING"]}}
    pending_order_work_count = orders.count_documents(order_work_filter)
    retrying_order_work_count = orders.count_documents(order_work_filter | {"attempts": {"$gte": 2}})
    due_order_work_count = orders.count_documents(order_work_filter | {"work_at": {"$lte": timestamp}})
    oldest_pending = orders.find_one(order_work_filter, {"updated_at": 1}, sort=[("updated_at", 1)])
    oldest_pending_order_age = None
    if oldest_pending and isinstance(oldest_pending.get("updated_at"), datetime):
        updated_at = oldest_pending["updated_at"]
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        oldest_pending_order_age = max(0, int((timestamp - updated_at).total_seconds()))

    rejected_payment_webhooks_24h = None
    recent_payment_webhook_rejections = []
    payment_webhook_monitoring_status = "AVAILABLE"
    try:
        webhook_monitoring = service_request(
            "payment", "GET", "/internal/payments/webhooks/security-monitoring", request.state.correlation_id,
            action="payment.webhook_monitor.read",
        )
        rejected_payment_webhooks_24h = webhook_monitoring["rejected_attempts_24h"]
        recent_payment_webhook_rejections = webhook_monitoring["recent_rejections"]
    except ApiError as exc:
        payment_webhook_monitoring_status = "UNAVAILABLE"
        logger.warning("Payment webhook monitoring unavailable correlation_id=%s status=%s",
                       request.state.correlation_id, exc.status)

    scoring_bundle_status = "UNAVAILABLE"
    scoring_bundle_model_id = None
    scoring_bundle_hash = None
    scoring_bundle_feature_version = None
    scoring_bundle_data_version = None
    scoring_bundle_evidence = None
    try:
        bundle = service_request(
            "risk", "GET", "/internal/commerce-risk/status", request.state.correlation_id,
            action="risk.bundle.status.read",
        )
        bundle_status = BundleStatus.model_validate(bundle)
        scoring_bundle_status = bundle_status.status
        scoring_bundle_model_id = bundle_status.model_id
        scoring_bundle_hash = bundle_status.bundle_hash
        scoring_bundle_feature_version = bundle_status.feature_version
        scoring_bundle_data_version = bundle_status.data_version
        scoring_bundle_evidence = bundle_status.evidence
    except Exception as exc:
        logger.warning("Risk bundle status unavailable correlation_id=%s error=%s",
                       request.state.correlation_id, type(exc).__name__)

    cutoff = timestamp - timedelta(days=HORIZON_DAYS)
    matured_filter = {"risk_input_kind": "COMMERCE_DEMO", "placed_at": {"$lte": cutoff}}
    matured_count = orders.count_documents(matured_filter)
    horizon_ms = HORIZON_DAYS * 24 * 60 * 60 * 1000
    eligible_filter = matured_filter | {
        "status": "DELIVERED",
        "delivered_at": {"$exists": True, "$ne": None},
        "review.review_answer_ts": {"$exists": True, "$ne": None},
        "$expr": {"$and": [
            {"$gte": ["$delivered_at", "$placed_at"]},
            {"$lte": ["$delivered_at", {"$add": ["$placed_at", horizon_ms]}]},
            {"$gte": ["$review.review_answer_ts", "$delivered_at"]},
            {"$lte": ["$review.review_answer_ts", {"$add": ["$placed_at", horizon_ms]}]},
        ]},
    }
    eligible_count = orders.count_documents(eligible_filter) if matured_count else 0
    return {
        "as_of": timestamp, "horizon_days": HORIZON_DAYS,
        "total_orders": total_orders, "placed_orders": placed_orders,
        "order_status_counts": order_status_counts,
        "placed_input_kind_counts": counts(placed_input_rows),
        "risk_status_counts": counts(risk_facets.get("statuses", [])),
        "risk_input_kind_counts": counts(risk_facets.get("input_kinds", [])),
        "experimental_by_input_kind_counts": counts(assessments.aggregate([
            *latest_attempt_per_order_pipeline({"source_system": COMMERCE_SOURCE}),
            {"$match": {"status": "EXPERIMENTAL"}},
            {"$group": {"_id": input_kind_expression("$input_kind"), "count": {"$sum": 1}}},
        ])),
        "risk_evidence_counts": counts(risk_facets.get("evidence", [])),
        "scoring_bundle_status": scoring_bundle_status,
        "scoring_bundle_model_id": scoring_bundle_model_id,
        "scoring_bundle_hash": scoring_bundle_hash,
        "scoring_bundle_feature_version": scoring_bundle_feature_version,
        "scoring_bundle_data_version": scoring_bundle_data_version,
        "scoring_bundle_evidence": scoring_bundle_evidence,
        "pending_risk_events": pending_count, "retrying_risk_events": retrying_count,
        "stuck_risk_events": stuck_count, "oldest_pending_age_seconds": oldest_age,
        "pending_order_work_count": pending_order_work_count,
        "retrying_order_work_count": retrying_order_work_count,
        "due_order_work_count": due_order_work_count,
        "oldest_pending_order_age_seconds": oldest_pending_order_age,
        "rejected_payment_webhooks_24h": rejected_payment_webhooks_24h,
        "recent_payment_webhook_rejections": recent_payment_webhook_rejections,
        "payment_webhook_monitoring_status": payment_webhook_monitoring_status,
        "matured_commerce_orders": matured_count,
        "review_labels_eligible_in_horizon": eligible_count,
        "matured_commerce_orders_without_eligible_review": matured_count - eligible_count,
        "online_quality_status": "NOT_EVALUABLE_YET",
    }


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
    if assessment := db.risk_assessments.find_one(
        {"order_id": key, "source_system": COMMERCE_SOURCE},
        sort=[("attempt_count", -1), ("assessed_at", -1), ("_id", -1)],
    ):
        return assessment
    pending = order.get("placed_at") is not None or order["status"] == "PENDING_RESERVATION"
    return {"order_id": key, "status": "PENDING" if pending else "NOT_APPLICABLE", "as_of": order.get("placed_at")}
