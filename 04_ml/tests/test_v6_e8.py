"""Selection accounting regressions for the archived and as-observed timelines."""

from pathlib import Path
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from run_v6_e8 import DELIVERY, PURCHASE, development_membership, selection_rows


@pytest.fixture
def selection_inputs():
    candidate = pd.DataFrame({
        "order_id": list("abcde"),
        PURCHASE: pd.to_datetime(["2018-05-01"] * 4 + ["2018-06-01"]),
        DELIVERY: pd.to_datetime(["2018-05-20", "2018-07-03", "2018-07-20", "2018-05-01", None]),
        "order_status": ["delivered", "delivered", "delivered", "delivered", "canceled"],
    })
    snapshot = candidate.copy()
    snapshot.loc[2:, DELIVERY] = pd.NaT
    snapshot["label_available_at"] = pd.to_datetime(["2018-05-21", "2018-07-04", None, "2018-05-22", None])
    snapshot["review_score"] = pd.array([5, 1, None, 2, None], dtype="Int8")
    snapshot["label_main"] = pd.array([0, 1, None, 1, None], dtype="Int8")
    snapshot["label_sens"] = snapshot["label_main"]
    snapshot["customer_unique_id"] = list("abcde")
    snapshot["review_id_selected"] = ["r1", "r2", None, "r3", None]
    membership = development_membership(snapshot, "test", pd.Timestamp("2018-07-10"), 60)
    return candidate, snapshot, membership


def test_archive_late_delivery_is_distinct_from_unknown_and_preserves_null_labels(selection_inputs):
    candidate, snapshot, membership = selection_inputs
    rows = selection_rows(candidate, snapshot, membership, membership).set_index("order_id")
    assert rows["selection_group"].to_dict() == {
        "a": "S_A", "b": "NOT_DELIVERED_IN_H", "c": "NOT_DELIVERED_IN_H",
        "d": "DELIVERY_TIME_UNKNOWN", "e": "RIGHT_CENSORED",
    }
    assert rows.loc["b", "delivery_evidence"] == "OBSERVED_AFTER_H"
    assert rows.loc["c", "delivery_evidence"] == "ARCHIVED_AFTER_CUTOFF"
    assert rows.loc["c", "disposition"] == "DELIVERY_UNOBSERVED_AT_EVAL"
    assert rows.loc["d", "review_in_h"]
    assert rows.loc["b", "review_after_h"]
    assert not rows.loc["b", "late_review_observed"]
    assert rows.loc["b":, "label_main"].isna().all()
    assert rows.loc["b":, "delivery_days"].isna().all()


def test_selection_rejects_drift_from_sealed_membership(selection_inputs):
    candidate, snapshot, membership = selection_inputs
    changed = membership.copy()
    changed.loc[0, "label_main"] = 1
    with pytest.raises(AssertionError, match="label_main"):
        selection_rows(candidate, snapshot, membership, changed)
