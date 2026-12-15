"""Regression checks for W2 risk-ranking keyset cursors."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.services.orders_service import build_keyset_condition, decode_cursor, encode_cursor


RISK_VERSION = {
    "model_id": "t22-fixture-m0",
    "bundle_hash": "a" * 64,
    "feature_version": "A:fixture@1",
    "data_version": "fixture-data",
    "source_data_version": "t22-fixture",
    "target": "M0",
    "population_label": "M0 · review 1–2 sao so với 4–5 sao; loại 3 sao",
    "evidence": "TECHNICAL_FIXTURE",
    "filter_hash": "sp-filter-hash",
}


def test_risk_cursor_advances_after_tie_and_null_rows() -> None:
    tied_cursor = encode_cursor(0.9, "T22-F002", RISK_VERSION)
    tied_score, tied_order_id, tied_version = decode_cursor(tied_cursor, "float")

    assert tied_score == 0.9
    assert tied_order_id == "T22-F002"
    assert tied_version == RISK_VERSION
    assert build_keyset_condition("risk_score", "desc", tied_cursor, RISK_VERSION) == {
        "$or": [
            {"__risk_sort_score": {"$lt": 0.9}},
            {"__risk_sort_score": 0.9, "order_id": {"$gt": "T22-F002"}},
            {"__risk_sort_score": None},
        ]
    }

    null_cursor = encode_cursor(None, "T22-F006", RISK_VERSION)
    assert build_keyset_condition("risk_score", "desc", null_cursor, RISK_VERSION) == {
        "__risk_sort_score": None,
        "order_id": {"$gt": "T22-F006"},
    }


def test_risk_cursor_rejects_changed_filter_or_lineage() -> None:
    cursor = encode_cursor(0.9, "T22-F002", RISK_VERSION)

    changed_filter = {**RISK_VERSION, "filter_hash": "rj-filter-hash"}
    with pytest.raises(ValueError, match="Cursor rủi ro"):
        build_keyset_condition("risk_score", "desc", cursor, changed_filter)

    changed_bundle = {**RISK_VERSION, "bundle_hash": "b" * 64}
    with pytest.raises(ValueError, match="Cursor rủi ro"):
        build_keyset_condition("risk_score", "desc", cursor, changed_bundle)
