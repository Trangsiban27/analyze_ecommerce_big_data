"""Fixture-only fail-closed checks for Research source and RBAC gates.

These tests override every database/auth dependency. They never connect to a
Commerce or Olist MongoDB and the fake collections reject all writes.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.config import Settings
from app.deps import get_cache_dep, get_db_dep, get_source_approval_db_dep
from app.main import create_app
from app.authz import research_principal


class ReadOnlyFakeCollection:
    def __init__(self, name: str, documents: list[dict[str, Any]], reads: Counter[str]) -> None:
        self.name = name
        self.documents = documents
        self.reads = reads

    async def find_one(self, query: dict[str, Any], *_args: Any, **_kwargs: Any) -> dict[str, Any] | None:
        self.reads[self.name] += 1
        for document in self.documents:
            if all(document.get(key) == value for key, value in query.items()):
                return dict(document)
        return None

    async def insert_one(self, *_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("Fixture-only acceptance must not write Mongo documents.")

    async def update_one(self, *_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("Fixture-only acceptance must not write Mongo documents.")

    async def delete_one(self, *_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("Fixture-only acceptance must not write Mongo documents.")


class ReadOnlyFakeDatabase:
    def __init__(self, registry: dict[str, Any] | None = None) -> None:
        self.reads: Counter[str] = Counter()
        documents = [registry] if registry else []
        self.collections = {
            "source_manifest_registry": ReadOnlyFakeCollection(
                "source_manifest_registry", documents, self.reads
            )
        }

    def __getitem__(self, name: str) -> ReadOnlyFakeCollection:
        if name not in self.collections:
            self.collections[name] = ReadOnlyFakeCollection(name, [], self.reads)
        return self.collections[name]

    async def list_collection_names(self, *_args: Any, **_kwargs: Any) -> list[str]:
        return list(self.collections)


class RejectingCache:
    async def get_or_set(self, *_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("The source gate must reject before reading or populating cache.")


RESEARCHER = {
    "sub": "fixture-researcher",
    "roles": ["RESEARCHER"],
    "account_status": "ACTIVE",
    "research_scopes": ["olist-approved"],
}
ADMIN_ONLY = {
    "sub": "fixture-admin",
    "roles": ["ADMIN"],
    "account_status": "ACTIVE",
}


def _client(
    data_db: ReadOnlyFakeDatabase,
    *,
    principal: dict[str, Any],
    approval_db: ReadOnlyFakeDatabase | None = None,
) -> TestClient:
    app = create_app(Settings(redis_url="", cache_mode="memory"))
    approval_db = approval_db or ReadOnlyFakeDatabase()
    app.dependency_overrides[get_db_dep] = lambda: data_db
    app.dependency_overrides[get_source_approval_db_dep] = lambda: approval_db
    app.dependency_overrides[get_cache_dep] = lambda: RejectingCache()
    app.dependency_overrides[research_principal] = lambda: principal
    return TestClient(app)


def _pending_registry() -> dict[str, Any]:
    return {
        "_id": "olist",
        "run_id": "fixture-pending-run",
        "data_version": "fixture-v1",
        "scope": "RAW_DATASET",
        "stage_status": "RAW_READY",
        "status": "BUILDING",
        "approval_status": "PENDING_REVIEW",
        "source_manifest_sha256": "a" * 64,
    }


def _locked_registry() -> dict[str, Any]:
    return {
        "_id": "olist",
        "run_id": "fixture-locked-run",
        "data_version": "fixture-v1",
        "scope": "RAW_DATASET",
        "stage_status": "RAW_READY",
        "status": "READY",
        "approval_status": "APPROVED",
        "source_manifest_sha256": "b" * 64,
        "writer_lock_owner": "fixture-writer",
    }


def test_research_list_and_facets_fail_closed_without_rows_for_unapproved_source() -> None:
    states = {
        "missing": None,
        "pending": _pending_registry(),
        "locked": _locked_registry(),
    }
    for state, registry in states.items():
        fake_db = ReadOnlyFakeDatabase(registry)
        client = _client(fake_db, principal=RESEARCHER)

        expected_registry_reads = 0
        for path in ("/orders?limit=5", "/orders/facets"):
            response = client.get(path)
            expected_registry_reads += 1
            assert response.status_code == 503, (state, path, response.text)
            body = response.json()
            assert "items" not in body and "orders" not in body
            assert fake_db.reads["source_manifest_registry"] == expected_registry_reads
            assert set(fake_db.reads) == {"source_manifest_registry"}


def test_admin_without_research_scope_is_denied_before_source_read() -> None:
    fake_db = ReadOnlyFakeDatabase(_pending_registry())
    client = _client(fake_db, principal=ADMIN_ONLY)

    response = client.get("/orders?limit=5")

    assert response.status_code == 403
    assert fake_db.reads == Counter()


def test_researcher_detail_and_export_remain_denied_by_default() -> None:
    fake_db = ReadOnlyFakeDatabase(_pending_registry())
    client = _client(fake_db, principal=RESEARCHER)

    for path in ("/orders/fixture-order", "/orders/export"):
        response = client.get(path)
        assert response.status_code == 403, (path, response.text)
    assert fake_db.reads == Counter()


def test_admin_can_read_empty_source_review_status_without_approving() -> None:
    approval_db = ReadOnlyFakeDatabase()
    client = _client(
        ReadOnlyFakeDatabase(), principal=ADMIN_ONLY, approval_db=approval_db
    )

    response = client.get("/admin/source-manifests/current")

    assert response.status_code == 200
    assert response.json() == {
        "available": False,
        "candidate": None,
        "message": "Chưa có registry nguồn Olist.",
    }
    assert approval_db.reads["source_manifest_registry"] == 1


def test_researcher_cannot_read_source_review_status() -> None:
    approval_db = ReadOnlyFakeDatabase()
    client = _client(
        ReadOnlyFakeDatabase(), principal=RESEARCHER, approval_db=approval_db
    )

    response = client.get("/admin/source-manifests/current")

    assert response.status_code == 403
    assert approval_db.reads == Counter()
