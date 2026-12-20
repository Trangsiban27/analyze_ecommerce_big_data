from __future__ import annotations

import importlib.util
from copy import deepcopy
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from types import SimpleNamespace
from uuid import UUID

import pytest
from starlette.requests import Request

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "services/common"))
sys.path.insert(0, str(ROOT / "services/order"))
spec = importlib.util.spec_from_file_location("commerce_order_risk_worker", ROOT / "services/order/risk.py")
risk = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = risk
spec.loader.exec_module(risk)
order_spec = importlib.util.spec_from_file_location("commerce_order_main_for_risk_test", ROOT / "services/order/main.py")
order_service = importlib.util.module_from_spec(order_spec)
sys.modules[order_spec.name] = order_service
order_spec.loader.exec_module(order_service)

NOW = datetime(2026, 12, 16, 2, 0, tzinfo=timezone.utc)
ORDER_ID = "order-t36-001"
EVENT_ID = "event-t36-001"


class FakeOutbox:
    def __init__(self, events):
        self.documents = {event["_id"]: deepcopy(event) for event in events}

    def find_one_and_update(self, filters, update, **_kwargs):
        cutoff = filters["$or"][1]["risk_next_at"]["$lte"]
        for event in sorted(self.documents.values(), key=lambda row: row["occurred_at"]):
            next_at = event.get("risk_next_at")
            if event.get("event_type") != "OrderPlaced" or event.get("risk_done_at") is not None:
                continue
            if next_at is not None and next_at > cutoff:
                continue
            event.update(update["$set"])
            event["risk_attempts"] += update["$inc"]["risk_attempts"]
            return deepcopy(event)
        return None

    def find_one(self, filters, _projection=None, **_kwargs):
        event = self.documents.get(filters.get("_id"))
        return deepcopy(event) if event else None

    def update_one(self, filters, update, **_kwargs):
        event = self.documents.get(filters.get("_id"))
        if not event or (filters.get("risk_token") and event.get("risk_token") != filters["risk_token"]):
            return SimpleNamespace(matched_count=0)
        event.update(update.get("$set", {}))
        for key in update.get("$unset", {}):
            event.pop(key, None)
        return SimpleNamespace(matched_count=1)


class FakeAssessments:
    def __init__(self, documents=None):
        self.documents = {doc["_id"]: deepcopy(doc) for doc in (documents or [])}
        self.updates = 0

    def find_one(self, filters, _projection=None, sort=None, **_kwargs):
        matches = [doc for doc in self.documents.values()
                   if all(doc.get(key) == value for key, value in filters.items())]
        if sort:
            for key, direction in reversed(sort):
                matches.sort(key=lambda row: (row.get(key) is None, row.get(key)), reverse=direction < 0)
        return deepcopy(matches[0]) if matches else None

    def update_one(self, filters, update, upsert=False, **_kwargs):
        ident = filters["_id"]
        if ident in self.documents:
            return SimpleNamespace(matched_count=1, upserted_id=None)
        if not upsert:
            return SimpleNamespace(matched_count=0, upserted_id=None)
        self.documents[ident] = deepcopy(update["$setOnInsert"])
        self.updates += 1
        return SimpleNamespace(matched_count=0, upserted_id=ident)


class FakeDatabase:
    def __init__(self, events, assessments=None):
        self.outbox_events = FakeOutbox(events)
        self.risk_assessments = FakeAssessments(assessments)


class FakeSession:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def with_transaction(self, callback):
        return callback(self)


class FakeMongo:
    def start_session(self):
        return FakeSession()


class FakeCursor:
    def limit(self, _count):
        return self

    def __iter__(self):
        return iter(())


class FakeCheckoutKeys:
    def __init__(self):
        self.documents = {}

    def find_one(self, filters, session=None):
        return deepcopy(self.documents.get(filters.get("_id")))

    def find_one_and_update(self, filters, update, **_kwargs):
        ident = filters["_id"]
        self.documents.setdefault(ident, {"_id": ident, **update.get("$setOnInsert", {})})
        return deepcopy(self.documents[ident])


class FakeQuotes:
    def __init__(self, quote):
        self.quote = quote

    def find_one(self, filters, **_kwargs):
        if filters.get("_id") == self.quote["_id"] and filters.get("customer_id") == self.quote["customer_id"]:
            return deepcopy(self.quote)
        return None


class FakeCarts:
    def update_one(self, _filters, _update, **_kwargs):
        return SimpleNamespace(matched_count=1)


class FakeOrdersForCheckout:
    def __init__(self):
        self.documents = []

    def find(self, _filters, **_kwargs):
        return FakeCursor()

    def insert_one(self, document, **_kwargs):
        self.documents.append(deepcopy(document))


class FakeOrderDatabase:
    def __init__(self, quote):
        self.checkout_keys = FakeCheckoutKeys()
        self.quotes = FakeQuotes(quote)
        self.carts = FakeCarts()
        self.orders = FakeOrdersForCheckout()


def event(event_id=EVENT_ID):
    return {
        "_id": event_id,
        "event_id": event_id,
        "event_type": "OrderPlaced",
        "order_id": ORDER_ID,
        "correlation_id": "00000000-0000-4000-8000-000000000001",
        "occurred_at": NOW,
        "schema_version": 1,
        "payload": {
            "placed_at": NOW.isoformat(),
            "snapshot_version": "A_CORE_CHECKOUT_V1",
            "input_kind": "SIMULATED_INPUT",
            "source_system": "commerce_demo",
        },
        "risk_done_at": None,
        "risk_next_at": None,
        "risk_attempts": 0,
    }


def unavailable(reason="SCORER_UNAVAILABLE"):
    return risk.ScoreResult(status="UNAVAILABLE", reason_code=reason)


def experimental():
    return risk.ScoreResult(
        status="EXPERIMENTAL",
        model_id="t36-test-model",
        bundle_hash="a" * 64,
        feature_version="A_CORE_CHECKOUT_V1",
        data_version="t36-test-data",
        evidence="TECHNICAL_FIXTURE",
        raw_score=0.2,
        raw_margin=-1.3,
        calibrated_score=0.18,
        threshold=0.4,
        shap_space="log_odds",
        shap_base_value=0.1,
        shap_contributions=[{
            "feature": "item_count", "label": "Item count", "display_value": 1,
            "shap_value": 0.1, "abs_shap": 0.1, "direction": "increase_risk",
        }],
    )


def install(monkeypatch, db, clock):
    monkeypatch.setattr(risk, "database", lambda: db)
    monkeypatch.setattr(risk, "mongo", FakeMongo)
    monkeypatch.setattr(risk, "now", lambda: clock[0])


def test_initialize_limits_unique_attempt_index_to_new_attempt_rows():
    class IndexCollection:
        def __init__(self):
            self.indexes = []

        def create_index(self, keys, **options):
            self.indexes.append((keys, options))

    assessments = IndexCollection()
    risk.initialize(SimpleNamespace(outbox_events=IndexCollection(), risk_assessments=assessments))

    unique_attempt = next(options for _keys, options in assessments.indexes
                          if options.get("name") == "risk_attempt_unique")
    assert unique_attempt["unique"] is True
    assert unique_attempt["partialFilterExpression"] == {"attempt_id": {"$exists": True}}


def test_latest_attempt_pipeline_keeps_legacy_assessments_and_selects_newest_first():
    pipeline = risk.latest_attempt_per_order_pipeline({"source_system": "commerce_demo"})

    assert pipeline[0] == {"$match": {"source_system": "commerce_demo"}}
    assert pipeline[1]["$sort"] == {
        "order_id": 1, "attempt_count": -1, "assessed_at": -1, "_id": -1,
    }
    assert pipeline[2] == {"$group": {"_id": "$order_id", "assessment": {"$first": "$$ROOT"}}}
    assert pipeline[3] == {"$replaceRoot": {"newRoot": "$assessment"}}


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (TimeoutError("inference timed out"), "SCORER_UNAVAILABLE"),
        (RuntimeError("scorer crashed"), "SCORER_UNAVAILABLE"),
        (risk.ApiError(503, "SERVICE_UNAVAILABLE", "offline"), "SCORER_UNAVAILABLE"),
        (risk.ApiError(422, "INVALID_SNAPSHOT", "bad snapshot"), "INVALID_SNAPSHOT"),
    ],
)
def test_scorer_timeout_crash_and_api_errors_fail_open(monkeypatch, failure, reason):
    def fail(*_args, **_kwargs):
        raise failure

    monkeypatch.setattr(risk, "service_request", fail)
    result = risk.evaluate(event())

    assert result.status == "UNAVAILABLE"
    assert result.reason_code == reason
    assert result.raw_score is None
    assert result.shap_contributions is None


def test_scorer_feature_version_mismatch_is_unavailable(monkeypatch):
    mismatched = experimental().model_dump()
    mismatched["feature_version"] = "A_CORE_CHECKOUT_V2"
    monkeypatch.setattr(risk, "service_request", lambda *_args, **_kwargs: mismatched)

    result = risk.evaluate(event())

    assert result.status == "UNAVAILABLE"
    assert result.reason_code == "MODEL_VERSION_MISMATCH"
    assert result.raw_score is None and result.shap_contributions is None


def test_checkout_commits_order_without_invoking_failing_scorer(monkeypatch):
    customer_id = "customer-t36"
    quote_id = "12345678-1234-5678-1234-567812345678"
    quote = {
        "_id": quote_id,
        "quote_id": quote_id,
        "customer_id": customer_id,
        "cart_version": 1,
        "items": [{
            "sku": "sku-t36", "name": "Fixture product", "product_id": "product-t36",
            "seller_id": "seller-t36", "qty": 1, "price_minor": 900, "price_version": 1,
        }],
        "address": {
            "address_id": "address-t36", "label": "Test", "street": "Rua Test", "number": "1",
            "city": "São Paulo", "state": "SP", "zip_code": "01001-000",
        },
        "currency": "BRL", "items_total_minor": 900, "shipping_minor": 1200,
        "total_minor": 2100, "estimated_delivery_at": NOW + timedelta(days=7),
        "expires_at": NOW + timedelta(minutes=10),
    }
    db = FakeOrderDatabase(quote)
    events = []
    monkeypatch.setattr(order_service, "database", lambda: db)
    monkeypatch.setattr(order_service, "mongo", FakeMongo)
    monkeypatch.setattr(order_service, "checkout_lease", lambda *_args: nullcontext())
    monkeypatch.setattr(order_service, "now", lambda: NOW)
    monkeypatch.setattr(order_service, "write_order_event", lambda *args: events.append(args))

    def scorer_must_not_run(_event):
        raise TimeoutError("risk inference is offline")

    monkeypatch.setattr(order_service.risk, "evaluate", scorer_must_not_run)
    request = Request({"type": "http", "method": "POST", "path": "/orders", "headers": [], "query_string": b""})
    request.state.correlation_id = "00000000-0000-4000-8000-000000000001"
    payload = order_service.CheckoutRequest(quote_id=UUID(quote_id), payment_method="SANDBOX_SUCCESS")

    created = order_service.place_order(
        payload, request, "idempotency-t36", {"sub": customer_id, "account_status": "ACTIVE"},
    )

    assert created["status"] == "PENDING_RESERVATION"
    assert created["total_minor"] == quote["total_minor"]
    assert len(db.orders.documents) == 1
    assert db.orders.documents[0]["order_id"] == created["order_id"]
    assert len(events) == 1 and events[0][2] == "OrderCreated"


def test_unavailable_assessment_retries_then_recovers(monkeypatch):
    clock = [NOW]
    db = FakeDatabase([event()])
    install(monkeypatch, db, clock)
    results = iter([unavailable(), experimental()])
    monkeypatch.setattr(risk, "evaluate", lambda _event: next(results))

    assert risk.work_one() is True
    first = db.risk_assessments.documents[f"{EVENT_ID}:1"]
    assert first["status"] == "UNAVAILABLE" and first["attempt_count"] == 1
    assert first["attempt_id"] == first["_id"] == f"{EVENT_ID}:1"
    assert first["decision_status"] == "UNAVAILABLE"
    assert first["next_retry_at"] == NOW + timedelta(seconds=2)
    outbox = db.outbox_events.documents[EVENT_ID]
    assert outbox["risk_done_at"] is None
    assert outbox["risk_next_at"] == NOW + timedelta(seconds=2)
    assert "risk_token" not in outbox

    clock[0] += timedelta(seconds=2)
    assert risk.work_one() is True
    recovered = db.risk_assessments.documents[f"{EVENT_ID}:2"]
    assert recovered["status"] == "EXPERIMENTAL"
    assert recovered["attempt_count"] == 2
    assert recovered["next_retry_at"] is None
    assert len(db.risk_assessments.documents) == 2
    assert [row["status"] for row in sorted(db.risk_assessments.documents.values(), key=lambda row: row["attempt_count"])] == [
        "UNAVAILABLE", "EXPERIMENTAL",
    ]
    assert db.outbox_events.documents[EVENT_ID]["risk_done_at"] == clock[0]
    assert db.risk_assessments.updates == 2


def test_repeated_inference_failure_stops_after_three_attempts(monkeypatch):
    clock = [NOW]
    db = FakeDatabase([event()])
    install(monkeypatch, db, clock)
    monkeypatch.setattr(risk, "evaluate", lambda _event: unavailable())

    assert risk.work_one() is True
    assert db.risk_assessments.documents[f"{EVENT_ID}:1"]["next_retry_at"] == NOW + timedelta(seconds=2)
    clock[0] += timedelta(seconds=2)
    assert risk.work_one() is True
    assert db.risk_assessments.documents[f"{EVENT_ID}:2"]["next_retry_at"] == NOW + timedelta(seconds=6)
    clock[0] += timedelta(seconds=4)
    assert risk.work_one() is True

    final = db.risk_assessments.documents[f"{EVENT_ID}:3"]
    assert final["status"] == "UNAVAILABLE"
    assert final["reason_code"] == "SCORER_UNAVAILABLE"
    assert final["attempt_count"] == risk.MAX_ATTEMPTS == 3
    assert final["next_retry_at"] is None
    assert len(db.risk_assessments.documents) == risk.MAX_ATTEMPTS
    assert db.outbox_events.documents[EVENT_ID]["risk_done_at"] == clock[0]
    assert risk.work_one() is False
    assert db.risk_assessments.updates == 3


def test_duplicate_order_placed_event_does_not_replace_completed_assessment(monkeypatch):
    duplicate = event("event-t36-duplicate")
    existing = {
        "_id": f"{EVENT_ID}:1",
        "attempt_id": f"{EVENT_ID}:1",
        "order_id": ORDER_ID,
        "event_id": EVENT_ID,
        "attempt_count": 1,
        "source_system": "commerce_demo",
        "status": "EXPERIMENTAL",
        "model_id": "original-model",
        "next_retry_at": None,
    }
    clock = [NOW]
    db = FakeDatabase([duplicate], [existing])
    install(monkeypatch, db, clock)

    def unexpected(_event):
        pytest.fail("Duplicate OrderPlaced event must not invoke the scorer again.")

    monkeypatch.setattr(risk, "evaluate", unexpected)
    assert risk.work_one() is True
    assert db.outbox_events.documents[duplicate["_id"]]["risk_done_at"] == NOW
    assert db.risk_assessments.documents[f"{EVENT_ID}:1"] == existing
    assert db.risk_assessments.updates == 0

