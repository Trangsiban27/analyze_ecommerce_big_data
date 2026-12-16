from __future__ import annotations

import importlib.util
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import sys
from types import SimpleNamespace
from uuid import UUID

import pytest
from pydantic import ValidationError
from starlette.requests import Request

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "services/common"))
sys.path.insert(0, str(ROOT / "services/order"))
spec = importlib.util.spec_from_file_location("commerce_order_main_for_reviews", ROOT / "services/order/main.py")
order_service = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = order_service
spec.loader.exec_module(order_service)

ORDER_ID = UUID("12345678-1234-5678-1234-567812345678")
CUSTOMER_ID = "customer-1"
OTHER_CUSTOMER_ID = "customer-2"
CORRELATION_ID = "00000000-0000-4000-8000-000000000001"
TIMESTAMP = datetime(2026, 12, 16, 1, 2, 3, 456789, tzinfo=timezone.utc)


class FakeOrders:
    def __init__(self, status="DELIVERED", customer_id=CUSTOMER_ID):
        self.document = {
            "_id": str(ORDER_ID), "order_id": str(ORDER_ID), "customer_id": customer_id,
            "status": status, "version": 7,
        }
        self.updates = []
        self.find_queries = []

    def find_one(self, filters, session=None):
        self.find_queries.append(deepcopy(filters))
        if all(self.document.get(key) == value for key, value in filters.items()):
            return deepcopy(self.document)
        return None

    def update_one(self, filters, update, session=None):
        if not self.document or self.document.get("_id") != filters.get("_id"):
            return SimpleNamespace(matched_count=0)
        self.document.update(update.get("$set", {}))
        self.document["version"] += update.get("$inc", {}).get("version", 0)
        self.updates.append(deepcopy(update))
        return SimpleNamespace(matched_count=1)


class FakeDatabase:
    def __init__(self, status="DELIVERED", customer_id=CUSTOMER_ID):
        self.orders = FakeOrders(status, customer_id)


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


def request():
    value = Request({"type": "http", "method": "POST", "path": "/review", "headers": [], "query_string": b""})
    value.state.correlation_id = CORRELATION_ID
    return value


def install(monkeypatch, db, events):
    monkeypatch.setattr(order_service, "database", lambda: db)
    monkeypatch.setattr(order_service, "mongo", FakeMongo)
    monkeypatch.setattr(order_service, "now", lambda: TIMESTAMP)
    monkeypatch.setattr(order_service, "write_order_event", lambda *args: events.append(args))


@pytest.mark.parametrize("status", ["CONFIRMED", "SHIPPED", "PAYMENT_FAILED"])
def test_review_is_rejected_until_order_is_delivered(monkeypatch, status):
    db = FakeDatabase(status=status)
    events = []
    install(monkeypatch, db, events)

    with pytest.raises(order_service.ApiError) as rejected:
        order_service.review_order(
            ORDER_ID, order_service.ReviewInput(score=5, comment="Good"), request(),
            {"sub": CUSTOMER_ID, "role": "USER"},
        )

    assert rejected.value.status == 409
    assert rejected.value.code == "ORDER_STATE_CONFLICT"
    assert db.orders.updates == []
    assert events == []


def test_only_order_owner_can_submit_review(monkeypatch):
    db = FakeDatabase(customer_id=OTHER_CUSTOMER_ID)
    events = []
    install(monkeypatch, db, events)

    with pytest.raises(order_service.ApiError) as hidden:
        order_service.review_order(
            ORDER_ID, order_service.ReviewInput(score=4), request(),
            {"sub": CUSTOMER_ID, "role": "USER"},
        )

    assert hidden.value.status == 404
    assert hidden.value.code == "NOT_FOUND"
    assert db.orders.updates == []


def test_order_detail_query_hides_foreign_customer_order(monkeypatch):
    db = FakeDatabase(customer_id=OTHER_CUSTOMER_ID)
    monkeypatch.setattr(order_service, "database", lambda: db)

    with pytest.raises(order_service.ApiError) as hidden:
        order_service.order_details(ORDER_ID, {"sub": CUSTOMER_ID, "role": "USER"})

    assert hidden.value.status == 404
    assert db.orders.find_queries == [{"_id": str(ORDER_ID), "customer_id": CUSTOMER_ID}]


def test_delivered_owner_review_is_timestamped_and_identical_retry_is_idempotent(monkeypatch):
    db = FakeDatabase()
    events = []
    install(monkeypatch, db, events)
    payload = order_service.ReviewInput(score=5, comment="  Great delivery  ")

    created = order_service.review_order(ORDER_ID, payload, request(), {"sub": CUSTOMER_ID, "role": "USER"})
    replay = order_service.review_order(ORDER_ID, payload, request(), {"sub": CUSTOMER_ID, "role": "USER"})

    assert created == replay
    assert created["score"] == 5 and created["comment"] == "Great delivery"
    assert created["review_answer_ts"].microsecond % 1000 == 0
    assert db.orders.document["version"] == 8
    assert len(db.orders.updates) == 1
    assert len(events) == 1 and events[0][2] == "ReviewSubmitted"
    assert events[0][-1]["review_score"] == 5

    with pytest.raises(order_service.ApiError) as conflict:
        order_service.review_order(
            ORDER_ID, order_service.ReviewInput(score=4, comment="Different"), request(),
            {"sub": CUSTOMER_ID, "role": "USER"},
        )
    assert conflict.value.status == 409
    assert conflict.value.code == "REVIEW_EXISTS"
    assert len(db.orders.updates) == 1
    assert len(events) == 1


@pytest.mark.parametrize("score", [0, 6, 1.5, "5"])
def test_review_score_requires_integer_from_one_through_five(score):
    with pytest.raises(ValidationError):
        order_service.ReviewInput(score=score)


@pytest.mark.parametrize("score", [1, 5])
def test_review_score_boundaries_are_accepted(score):
    assert order_service.ReviewInput(score=score).score == score
