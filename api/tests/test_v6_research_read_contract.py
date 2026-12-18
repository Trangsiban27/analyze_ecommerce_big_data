"""Narrow Research read contracts for V6 labels, split membership and QC."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import sys
from pathlib import Path
from typing import Any

import pytest

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.olist_mongo_scope import OLIST_MONGO_INSPECTOR_COLLECTIONS
from app.research_scope import (
    OLIST_V6_RESEARCH_COLLECTIONS,
    RESEARCHER_SCOPES,
    RESEARCH_NAMESPACE,
)
from app.research_views import RESEARCH_MONGO_PROJECTIONS, sanitize_research_document
from app.services.analytics_service import fetch_v6_research_collection


V6_COLLECTIONS = {"v6_labels", "v6_split_membership", "v6_quality_reports"}
FORBIDDEN_PROJECTION_TOKENS = (
    "review_text", "review_comment", "customer_id", "customer_unique_id",
    "email", "phone", "address", "customer_name", "details", "examples",
)


def test_v6_collections_use_the_shared_approved_olist_scope() -> None:
    assert RESEARCH_NAMESPACE == "olist-approved"
    assert RESEARCHER_SCOPES == {"olist-approved"}
    assert OLIST_V6_RESEARCH_COLLECTIONS == V6_COLLECTIONS
    assert V6_COLLECTIONS <= OLIST_MONGO_INSPECTOR_COLLECTIONS
    assert V6_COLLECTIONS <= RESEARCH_MONGO_PROJECTIONS.keys()


@pytest.mark.parametrize("collection", sorted(V6_COLLECTIONS))
def test_v6_mongo_projection_is_explicit_and_excludes_pii_and_review_text(collection: str) -> None:
    projection = RESEARCH_MONGO_PROJECTIONS[collection]
    assert projection["_id"] == 0
    projected_paths = {field.lower() for field, include in projection.items() if include == 1}
    assert not any(
        token in path
        for path in projected_paths
        for token in FORBIDDEN_PROJECTION_TOKENS
    )
    assert "source_lineage" not in projected_paths
    assert "summary" not in projected_paths

    if collection == "v6_labels":
        assert {
            "order_id", "review_id_selected", "review_score", "label_main",
            "label_sens", "review_creation_date", "review_answer_timestamp",
            "label_available_at",
        } <= projected_paths
    elif collection == "v6_split_membership":
        assert {
            "order_id", "snapshot_id", "split", "scenario", "split_version", "horizon_days", "t_eval",
            "matured", "disposition", "label_main", "label_sens",
        } <= projected_paths
    else:
        assert "summary.n_source_rows" in projected_paths
        assert "summary.disposition_counts.s_a" in projected_paths
        assert "summary.label_main_by_split.train.positive" in projected_paths
        assert "summary.missing_rates.review_answer_timestamp" in projected_paths
        assert not any(path.startswith("summary.checks") for path in projected_paths)


def test_v6_label_and_membership_sanitizers_drop_unrelated_fields() -> None:
    lineage = {
        "source_run_id": "run-1",
        "source_data_version": "v6-data-1",
        "source_manifest_sha256": "a" * 64,
        "source_scope": "RAW_DATASET",
        "source_stage_status": "REPAIRED",
        "source_approval_status": "APPROVED",
        "customer_email": "private@example.invalid",
    }
    label = sanitize_research_document("v6_labels", {
        "order_id": "order-1",
        "snapshot_id": "snapshot-1",
        "source_lineage": lineage,
        "protocol_version": "v6-labels-v1",
        "review_id_selected": "review-1",
        "review_score": 2,
        "label_main": 1,
        "label_sens": 1,
        "review_creation_date": "2018-01-01T00:00:00Z",
        "review_answer_timestamp": "2018-01-02T00:00:00Z",
        "label_available_at": "2018-01-02T00:00:00Z",
        "review_text": "private review body",
        "review_comment": "private comment",
        "customer_id": "private-customer-id",
        "customer_unique_id": "private-customer-key",
        "address": {"city": "private"},
    })
    assert label == {
        "order_id": "order-1",
        "snapshot_id": "snapshot-1",
        "source_lineage": {
            "source_run_id": "run-1",
            "source_data_version": "v6-data-1",
            "source_manifest_sha256": "a" * 64,
            "source_scope": "RAW_DATASET",
            "source_stage_status": "REPAIRED",
            "source_approval_status": "APPROVED",
        },
        "protocol_version": "v6-labels-v1",
        "review_id_selected": "review-1",
        "review_score": 2,
        "label_main": 1,
        "label_sens": 1,
        "review_creation_date": "2018-01-01T00:00:00Z",
        "review_answer_timestamp": "2018-01-02T00:00:00Z",
        "label_available_at": "2018-01-02T00:00:00Z",
    }

    membership = sanitize_research_document("v6_split_membership", {
        "order_id": "order-1",
        "snapshot_id": "snapshot-1",
        "split": "train",
        "scenario": "primary",
        "split_version": "split-v1",
        "horizon_days": 60,
        "t_eval": "2018-02-01T00:00:00Z",
        "followup_end": "2018-03-01T00:00:00Z",
        "matured": True,
        "disposition": "S_A",
        "eligible_b": False,
        "late_review_observed": False,
        "label_main": 1,
        "review_id_selected": "review-1",
        "review_text": "private review body",
        "customer_email": "private@example.invalid",
    })
    assert membership == {
        "order_id": "order-1",
        "snapshot_id": "snapshot-1",
        "review_id_selected": "review-1",
        "label_main": 1,
        "split": "train",
        "scenario": "primary",
        "split_version": "split-v1",
        "horizon_days": 60,
        "t_eval": "2018-02-01T00:00:00Z",
        "followup_end": "2018-03-01T00:00:00Z",
        "matured": True,
        "disposition": "S_A",
        "eligible_b": False,
        "late_review_observed": False,
    }


def test_v6_quality_report_sanitizer_keeps_only_qc_summary() -> None:
    report = sanitize_research_document("v6_quality_reports", {
        "report_id": "qc-v1",
        "snapshot_id": "snapshot-1",
        "report_type": "label_cohort_quality",
        "generated_at": "2026-12-18T00:00:00Z",
        "status": "PASS_WITH_WARNINGS",
        "protocol_version": "v6-protocol-v1",
        "horizon_days": 60,
        "t_observation_end": "2018-12-31T00:00:00Z",
        "source_lineage": {"source_run_id": "run-1", "customer_id": "private"},
        "summary": {
            "n_source_rows": 100,
            "n_unique_orders": 90,
            "n_payment_mismatch": 2,
            "disposition_counts": {"S_A": 50, "RIGHT_CENSORED": 10, "private_ids": ["secret"]},
            "label_main_by_split": {
                "train": {"positive": 5, "negative": 20, "customer_email": "private"},
                "private_split": {"positive": 100},
            },
            "missing_rates": {"review_answer_timestamp": 0.1, "email": 1.0},
            "examples": [{"order_id": "private", "review_text": "private body"}],
        },
        "checks": [{"details": "contains an identifier"}],
    })

    assert report == {
        "snapshot_id": "snapshot-1",
        "protocol_version": "v6-protocol-v1",
        "report_id": "qc-v1",
        "report_type": "label_cohort_quality",
        "generated_at": "2026-12-18T00:00:00Z",
        "status": "PASS_WITH_WARNINGS",
        "horizon_days": 60,
        "t_observation_end": "2018-12-31T00:00:00Z",
        "source_lineage": {"source_run_id": "run-1"},
        "summary": {
            "n_source_rows": 100,
            "n_unique_orders": 90,
            "n_payment_mismatch": 2,
            "disposition_counts": {"RIGHT_CENSORED": 10, "S_A": 50},
            "label_main_by_split": {
                "train": {"positive": 5, "negative": 20},
            },
            "missing_rates": {"review_answer_timestamp": 0.1},
        },
    }


@pytest.mark.parametrize("collection", sorted(V6_COLLECTIONS))
def test_v6_sanitizer_rejects_non_document_values(collection: str) -> None:
    assert sanitize_research_document(collection, None) is None
    assert sanitize_research_document(collection, ["not-a-document"]) is None


def test_v6_sanitizer_drops_nested_values_from_allowlisted_scalar_fields() -> None:
    label = sanitize_research_document("v6_labels", {
        "order_id": "order-1",
        "review_score": {"review_text": "private body"},
        "label_main": {"customer_email": "private@example.invalid"},
        "protocol_version": {"address": "private"},
    })
    assert label == {"order_id": "order-1"}


class _Cursor:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = list(rows)

    def sort(self, key: str, direction: int = 1) -> "_Cursor":
        self.rows.sort(key=lambda row: row.get(key, ""), reverse=direction < 0)
        return self

    def limit(self, count: int) -> "_Cursor":
        self.rows = self.rows[:count]
        return self

    def __aiter__(self):
        self._iterator = iter(self.rows)
        return self

    async def __anext__(self):
        try:
            return next(self._iterator)
        except StopIteration as exc:
            raise StopAsyncIteration from exc


def _nested_value(document: dict[str, Any], path: str) -> Any:
    value: Any = document
    for part in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _matches(document: dict[str, Any], query: dict[str, Any]) -> bool:
    for path, expected in query.items():
        value = _nested_value(document, path)
        if isinstance(expected, dict) and "$gt" in expected:
            if value is None or value <= expected["$gt"]:
                return False
        elif value != expected:
            return False
    return True


class _Collection:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    async def find_one(self, query, _projection=None, **kwargs):
        rows = [row for row in self.rows if _matches(row, query)]
        sort = kwargs.get("sort", [])
        for field, direction in reversed(sort):
            rows.sort(key=lambda row: row.get(field, ""), reverse=direction < 0)
        return rows[0] if rows else None

    def find(self, query, _projection=None, **_kwargs):
        return _Cursor([row for row in self.rows if _matches(row, query)])


class _Database:
    def __init__(self, collections: dict[str, list[dict[str, Any]]]) -> None:
        self.collections = {name: _Collection(rows) for name, rows in collections.items()}

    def __getitem__(self, name: str) -> _Collection:
        return self.collections[name]


def test_v6_reader_paginates_only_complete_matching_snapshot() -> None:
    lineage = {
        "source_run_id": "run-1",
        "source_data_version": "1",
        "source_manifest_sha256": "a" * 64,
        "source_scope": "RAW_DATASET",
        "source_stage_status": "REPAIRED",
        "source_approval_status": "APPROVED",
    }
    base = {
        "snapshot_id": "snapshot-1",
        "source_lineage": lineage,
        "repair_run_id": "repair-1",
        "review_score": 5,
        "label_main": 0,
        "label_sens": 0,
    }
    db = _Database({
        "v6_quality_reports": [
            {
                "_id": "complete",
                **base,
                "record_type": "V6_LABEL_SPLIT_PUBLICATION_COMPLETE",
                "status": "COMPLETE",
                "generated_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
                "report_id": "snapshot-1",
                "report_type": "V6_LABEL_SPLIT_QUALITY",
                "summary": {"n_source_rows": 2},
            },
            {
                "_id": "incomplete",
                **{**base, "snapshot_id": "snapshot-incomplete"},
                "record_type": "V6_LABEL_SPLIT_PUBLICATION_COMPLETE",
                "status": "PREPARED",
                "generated_at": datetime(2026, 12, 19, tzinfo=timezone.utc),
            },
        ],
        "v6_labels": [
            {"_id": "a", **base, "order_id": "a"},
            {"_id": "b", **base, "order_id": "b"},
            {"_id": "other", **{**base, "snapshot_id": "snapshot-incomplete"}, "order_id": "c"},
        ],
    })

    async def read_page(after: str | None = None):
        return await fetch_v6_research_collection(
            db,
            collection_name="v6_labels",
            source_lineage=lineage,
            repair_run_id="repair-1",
            page_size=1,
            after_order_id=after,
        )

    first = asyncio.run(read_page())
    second = asyncio.run(read_page("a"))
    assert first["available"] is True
    assert first["snapshot_id"] == "snapshot-1"
    assert [row["order_id"] for row in first["items"]] == ["a"]
    assert first["next_after_order_id"] == "a"
    assert [row["order_id"] for row in second["items"]] == ["b"]
    assert second["next_after_order_id"] is None


def test_v6_reader_does_not_return_rows_when_complete_marker_is_missing() -> None:
    lineage = {
        "source_run_id": "run-1",
        "source_data_version": "1",
        "source_manifest_sha256": "a" * 64,
        "source_scope": "RAW_DATASET",
        "source_stage_status": "REPAIRED",
        "source_approval_status": "APPROVED",
    }
    db = _Database({
        "v6_quality_reports": [],
        "v6_split_membership": [{
            "snapshot_id": "partial",
            "source_lineage": lineage,
            "repair_run_id": "repair-1",
            "order_id": "order-1",
            "split": "train",
            "scenario": "primary",
        }],
    })
    result = asyncio.run(fetch_v6_research_collection(
        db,
        collection_name="v6_split_membership",
        source_lineage=lineage,
        repair_run_id="repair-1",
    ))
    assert result["available"] is False
    assert result["items"] == []
    assert result["snapshot_id"] is None
