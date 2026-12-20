"""Regression coverage for Commerce Admin risk source isolation and access control."""

from __future__ import annotations

import importlib.util
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "services/common"))
sys.path.insert(0, str(ROOT / "services/order"))

import commerce

order_spec = importlib.util.spec_from_file_location(
    "commerce_order_main_for_risk_admin_test", ROOT / "services/order/main.py"
)
order_service = importlib.util.module_from_spec(order_spec)
sys.modules[order_spec.name] = order_service
order_spec.loader.exec_module(order_service)

NOW = datetime(2026, 12, 16, tzinfo=timezone.utc)
ORDER_IDS = [f"00000000-0000-4000-8000-{index:012d}" for index in range(1, 8)]
C1, C2, C3, C4, C5, R1, R2 = ORDER_IDS


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows
        self.sort_spec = None
        self.offset = 0
        self.count = None

    def sort(self, fields):
        self.sort_spec = fields
        # Model Mongo's numeric-descending/null-last order and _id tie-break.
        self.rows.sort(key=lambda row: (
            row.get("calibrated_score") is None,
            -(row["calibrated_score"] or 0),
            row["_id"],
        ))
        return self

    def skip(self, offset):
        self.offset = offset
        return self

    def limit(self, count):
        self.count = count
        return self

    def __iter__(self):
        end = None if self.count is None else self.offset + self.count
        return iter(self.rows[self.offset:end])


class FakeAssessments:
    def __init__(self, rows):
        self.rows = deepcopy(rows)
        self.count_queries = []
        self.find_queries = []
        self.find_one_queries = []
        self.find_one_sorts = []
        self.cursors = []

    @staticmethod
    def matches(row, query):
        return all(row.get(key) == value for key, value in query.items())

    def count_documents(self, query):
        self.count_queries.append(deepcopy(query))
        return sum(self.matches(row, query) for row in self.rows)

    def find(self, query):
        self.find_queries.append(deepcopy(query))
        cursor = FakeCursor([deepcopy(row) for row in self.rows if self.matches(row, query)])
        self.cursors.append(cursor)
        return cursor

    def find_one(self, query, _projection=None, sort=None):
        self.find_one_queries.append(deepcopy(query))
        self.find_one_sorts.append(deepcopy(sort))
        matches = [row for row in self.rows if self.matches(row, query)]
        if sort:
            for key, direction in reversed(sort):
                matches.sort(key=lambda row: row.get(key) or 0, reverse=direction < 0)
        return deepcopy(matches[0]) if matches else None


class FakeOrders:
    def __init__(self, rows):
        self.rows = {row["_id"]: deepcopy(row) for row in rows}

    def find_one(self, query, _projection=None):
        row = self.rows.get(query["_id"])
        return deepcopy(row) if row else None


class FakeDatabase:
    def __init__(self, assessments, orders=()):
        self.risk_assessments = FakeAssessments(assessments)
        self.orders = FakeOrders(orders)


def assessment(order_id, source, score, status="EXPERIMENTAL"):
    return {
        "_id": order_id,
        "order_id": order_id,
        "source_system": source,
        "status": status,
        "calibrated_score": score,
        "as_of": NOW,
        "assessed_at": NOW,
        "model_id": f"model-{source}",
        "bundle_hash": "a" * 64,
        "data_version": "fixture-data",
        "evidence": "TECHNICAL_FIXTURE",
        "shap_contributions": [{
            "feature": "item_count", "label": "Số dòng", "shap_value": 0.1,
            "abs_shap": 0.1, "direction": "increase_risk",
        }],
    }


def install_database(monkeypatch, db):
    monkeypatch.setattr(order_service.risk, "database", lambda: db)


def test_admin_risk_queue_filters_source_ties_nulls_and_pages(monkeypatch):
    db = FakeDatabase([
        assessment(C1, "commerce_demo", 0.9),
        assessment(C2, "commerce_demo", 0.9),
        assessment(C3, "commerce_demo", 0.8),
        assessment(C4, "commerce_demo", None, "UNAVAILABLE"),
        assessment(C5, "commerce_demo", None, "UNAVAILABLE"),
        assessment(R1, "olist_research", 0.99),
        assessment(R2, "olist_research", 0.95),
    ])
    install_database(monkeypatch, db)
    order_service.app.dependency_overrides[commerce.principal] = lambda: {"sub": "admin", "role": "ADMIN"}
    client = TestClient(order_service.app)
    try:
        pages = [client.get(f"/api/admin/risk-assessments?page={page}&limit=2") for page in (1, 2, 3, 4)]
    finally:
        order_service.app.dependency_overrides.pop(commerce.principal, None)

    assert all(response.status_code == 200 for response in pages)
    bodies = [response.json() for response in pages]
    assert [body["total_matching"] for body in bodies] == [5, 5, 5, 5]
    page_ids = [[item["order_id"] for item in body["items"]] for body in bodies]
    assert page_ids == [[C1, C2], [C3, C4], [C5], []]
    assert len({order_id for ids in page_ids for order_id in ids}) == 5
    assert all("research" not in item["source_system"] for body in bodies for item in body["items"])
    assert all(query == {"source_system": "commerce_demo"} for query in db.risk_assessments.count_queries)
    assert all(query == {"source_system": "commerce_demo"} for query in db.risk_assessments.find_queries)
    assert db.risk_assessments.cursors[0].sort_spec == [("calibrated_score", -1), ("_id", 1)]


def test_admin_risk_status_filter_uses_commerce_denominator(monkeypatch):
    db = FakeDatabase([
        assessment(C1, "commerce_demo", 0.9),
        assessment(C4, "commerce_demo", None, "UNAVAILABLE"),
        assessment(R1, "olist_research", 0.99, "UNAVAILABLE"),
    ])
    install_database(monkeypatch, db)
    order_service.app.dependency_overrides[commerce.principal] = lambda: {"sub": "admin", "role": "ADMIN"}
    try:
        response = TestClient(order_service.app).get("/api/admin/risk-assessments?status=UNAVAILABLE&page=1&limit=10")
    finally:
        order_service.app.dependency_overrides.pop(commerce.principal, None)

    assert response.status_code == 200
    assert response.json()["total_matching"] == 1
    assert [item["order_id"] for item in response.json()["items"]] == [C4]
    assert db.risk_assessments.count_queries == [{"source_system": "commerce_demo", "status": "UNAVAILABLE"}]
    assert db.risk_assessments.find_queries == [{"source_system": "commerce_demo", "status": "UNAVAILABLE"}]


def test_admin_risk_history_paginates_attempts_not_orders(monkeypatch):
    first = assessment(C1, "commerce_demo", None, "UNAVAILABLE")
    first.update({"_id": "event-1:1", "attempt_id": "event-1:1", "event_id": "event-1", "attempt_count": 1})
    second = assessment(C1, "commerce_demo", 0.27)
    second.update({"_id": "event-1:2", "attempt_id": "event-1:2", "event_id": "event-1", "attempt_count": 2})
    db = FakeDatabase([first, second])
    install_database(monkeypatch, db)
    order_service.app.dependency_overrides[commerce.principal] = lambda: {"sub": "admin", "role": "ADMIN"}
    try:
        client = TestClient(order_service.app)
        page_one = client.get("/api/admin/risk-assessments?page=1&limit=1")
        page_two = client.get("/api/admin/risk-assessments?page=2&limit=1")
    finally:
        order_service.app.dependency_overrides.pop(commerce.principal, None)

    assert page_one.status_code == page_two.status_code == 200
    assert page_one.json()["total_matching"] == page_two.json()["total_matching"] == 2
    assert {page_one.json()["items"][0]["attempt_id"], page_two.json()["items"][0]["attempt_id"]} == {
        "event-1:1", "event-1:2",
    }
    assert [page_one.json()["items"][0]["order_id"], page_two.json()["items"][0]["order_id"]] == [C1, C1]


def test_order_risk_detail_never_returns_foreign_source_assessment(monkeypatch):
    db = FakeDatabase(
        [assessment(C1, "olist_research", 0.97)],
        [{"_id": C1, "placed_at": None, "status": "CONFIRMED"}],
    )
    install_database(monkeypatch, db)
    order_service.app.dependency_overrides[commerce.principal] = lambda: {"sub": "admin", "role": "ADMIN"}
    try:
        client = TestClient(order_service.app)
        response = client.get(f"/api/admin/orders/{C1}/risk")
    finally:
        order_service.app.dependency_overrides.pop(commerce.principal, None)

    assert response.status_code == 200
    body = response.json()
    assert body["source_system"] == "commerce_demo"
    assert body["status"] == "NOT_APPLICABLE"
    assert body["model_id"] is None and body["shap_contributions"] is None
    assert db.risk_assessments.find_one_queries == [{"order_id": C1, "source_system": "commerce_demo"}]

    db.risk_assessments.rows[0]["source_system"] = "commerce_demo"
    db.risk_assessments.rows[0]["model_id"] = "model-commerce_demo"
    order_service.app.dependency_overrides[commerce.principal] = lambda: {"sub": "admin", "role": "ADMIN"}
    try:
        commerce_response = client.get(f"/api/admin/orders/{C1}/risk")
    finally:
        order_service.app.dependency_overrides.pop(commerce.principal, None)
    assert commerce_response.status_code == 200
    commerce_body = commerce_response.json()
    assert commerce_body["status"] == "EXPERIMENTAL"
    assert commerce_body["model_id"] == "model-commerce_demo"
    assert commerce_body["shap_contributions"][0]["feature"] == "item_count"
    assert db.risk_assessments.find_one_queries[-1] == {"order_id": C1, "source_system": "commerce_demo"}
    assert db.risk_assessments.find_one_sorts[-1] == [
        ("attempt_count", -1), ("assessed_at", -1), ("_id", -1),
    ]


def test_order_risk_detail_returns_latest_attempt_while_retaining_attempt_rows(monkeypatch):
    first = assessment(C1, "commerce_demo", None, "UNAVAILABLE")
    first.update({"_id": "event-1:1", "attempt_id": "event-1:1", "event_id": "event-1", "attempt_count": 1})
    latest = assessment(C1, "commerce_demo", 0.27)
    latest.update({"_id": "event-1:2", "attempt_id": "event-1:2", "event_id": "event-1", "attempt_count": 2})
    db = FakeDatabase(
        [first, latest],
        [{"_id": C1, "placed_at": NOW, "status": "CONFIRMED"}],
    )
    install_database(monkeypatch, db)
    order_service.app.dependency_overrides[commerce.principal] = lambda: {"sub": "admin", "role": "ADMIN"}
    try:
        response = TestClient(order_service.app).get(f"/api/admin/orders/{C1}/risk")
    finally:
        order_service.app.dependency_overrides.pop(commerce.principal, None)

    assert response.status_code == 200
    assert response.json()["attempt_id"] == "event-1:2"
    assert response.json()["attempt_count"] == 2
    assert len(db.risk_assessments.rows) == 2


def test_admin_risk_endpoints_reject_anonymous_and_customer_roles(monkeypatch):
    db = FakeDatabase([], [{"_id": C1, "placed_at": None, "status": "CONFIRMED"}])
    install_database(monkeypatch, db)
    client = TestClient(order_service.app)
    paths = ["/api/admin/risk-assessments", f"/api/admin/orders/{C1}/risk"]

    for path in paths:
        anonymous = client.get(path)
        assert anonymous.status_code == 401

    order_service.app.dependency_overrides[commerce.principal] = lambda: {"sub": "user-1", "role": "USER"}
    try:
        for path in paths:
            customer_response = client.get(path)
            assert customer_response.status_code == 403
            assert customer_response.json()["error"]["code"] == "FORBIDDEN"
    finally:
        order_service.app.dependency_overrides.pop(commerce.principal, None)

    assert db.risk_assessments.find_queries == []
