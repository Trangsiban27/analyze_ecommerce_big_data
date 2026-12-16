from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from copy import deepcopy
from datetime import datetime, timezone

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "services/common"))
spec = importlib.util.spec_from_file_location("commerce_order_workflow", ROOT / "services/order/workflow.py")
workflow = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = workflow
spec.loader.exec_module(workflow)

ORDER_ID = "order-123"
CORRELATION_ID = "00000000-0000-4000-8000-000000000001"
EVENT_CORRELATION_ID = "00000000-0000-4000-8000-000000000002"
TIMESTAMP = datetime(2026, 12, 16, tzinfo=timezone.utc)


class FakeOrders:
    def __init__(self, order, *, reject_update=False):
        self.document = deepcopy(order)
        self.reject_update = reject_update
        self.filters = None

    def find_one_and_update(self, filters, update, **_kwargs):
        self.filters = filters
        if self.reject_update or self.document["version"] != filters["version"] or self.document["status"] != filters["status"]:
            return None
        self.document.update(update["$set"])
        self.document["version"] += update["$inc"]["version"]
        for key in update["$unset"]:
            self.document.pop(key, None)
        self.document.setdefault("history", []).append(update["$push"]["history"])
        return deepcopy(self.document)


class FakeAuditEvents:
    def __init__(self):
        self.documents = []

    def insert_one(self, document, **_kwargs):
        self.documents.append(deepcopy(document))


class FakeDatabase:
    def __init__(self, order, *, reject_update=False):
        self.orders = FakeOrders(order, reject_update=reject_update)
        self.audit_events = FakeAuditEvents()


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


def order(status="CONFIRMED"):
    return {
        "_id": ORDER_ID,
        "version": 4,
        "status": status,
        "correlation_id": CORRELATION_ID,
        "history": [{"status": status, "at": TIMESTAMP}],
    }


def install(monkeypatch, db, events):
    monkeypatch.setattr(workflow, "database", lambda: db)
    monkeypatch.setattr(workflow, "mongo", FakeMongo)
    monkeypatch.setattr(workflow, "now", lambda: TIMESTAMP)
    monkeypatch.setattr(workflow, "write_order_event", lambda *args: events.append(args))


def test_admin_transition_updates_version_history_and_audit_atomically(monkeypatch):
    db = FakeDatabase(order())
    events = []
    install(monkeypatch, db, events)

    updated = workflow.transition(
        order(), "SHIPPED", "OrderShipped", correlation_id=EVENT_CORRELATION_ID,
        last_actor_id="admin-1",
    )

    assert updated["status"] == "SHIPPED"
    assert updated["version"] == 5
    assert updated["history"][-1] == {
        "status": "SHIPPED", "at": TIMESTAMP, "actor_id": "admin-1",
    }
    audit = db.audit_events.documents
    assert len(audit) == 1
    assert audit[0]["actor_role"] == "ADMIN"
    assert audit[0]["actor_id"] == "admin-1"
    assert audit[0]["from_status"] == "CONFIRMED"
    assert audit[0]["to_status"] == "SHIPPED"
    assert audit[0]["correlation_id"] == EVENT_CORRELATION_ID
    assert len(events) == 1 and events[0][2] == "OrderShipped"


def test_worker_transition_requires_matching_status_and_version(monkeypatch):
    db = FakeDatabase(order(), reject_update=True)
    install(monkeypatch, db, [])

    with pytest.raises(workflow.ApiError) as conflict:
        workflow.transition(order(), "SHIPPED", "OrderShipped")

    assert conflict.value.status == 409
    assert conflict.value.code == "ORDER_CHANGED"
    assert db.audit_events.documents == []


def test_worker_transition_with_stale_order_version_cannot_overwrite_new_state(monkeypatch):
    actual = order("DELIVERED")
    db = FakeDatabase(actual)
    install(monkeypatch, db, [])
    stale = order("CONFIRMED")

    with pytest.raises(workflow.ApiError) as conflict:
        workflow.transition(stale, "SHIPPED", "OrderShipped")

    assert conflict.value.code == "ORDER_CHANGED"
    assert db.orders.document["status"] == "DELIVERED"
    assert db.audit_events.documents == []
