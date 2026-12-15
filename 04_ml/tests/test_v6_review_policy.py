"""T04 regression cases for canonical Olist review selection."""

from pathlib import Path
import sys

import pandas as pd

ML_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_DIR))

from audit_v6 import ANSWER, INVITE, PURCHASE  # noqa: E402
from run_v6_e9 import canonical_review_audit  # noqa: E402


def test_t04_canonical_review_policy_edge_cases(tmp_path: Path) -> None:
    reviews = pd.DataFrame(
        [
            # Source/invitation order differs from answer order: the second row wins.
            ("sent_order", "sent-first", 5, "2020-01-02 10:00:00", "2020-01-05 10:00:00"),
            ("sent_order", "answered-first", 1, "2020-01-03 10:00:00", "2020-01-04 10:00:00"),
            # Same answer time: review_id ascending is the deterministic tie-breaker.
            ("same_time", "z-review", 5, "2020-01-02 10:00:00", "2020-01-04 10:00:00"),
            ("same_time", "a-review", 4, "2020-01-02 10:00:00", "2020-01-04 10:00:00"),
            # Repeated review ID and timestamp: source row is the final tie-breaker.
            ("duplicate_id", "duplicate", 5, "2020-01-02 10:00:00", "2020-01-04 10:00:00"),
            ("duplicate_id", "duplicate", 1, "2020-01-02 10:00:00", "2020-01-04 10:00:00"),
            ("duplicate_id", "duplicate", 2, "2020-01-03 10:00:00", "2020-01-05 10:00:00"),
            # A review_id shared across orders must not collapse the two order labels.
            ("shared_a", "shared-id", 1, "2020-01-02 10:00:00", "2020-01-04 10:00:00"),
            ("shared_b", "shared-id", 5, "2020-01-02 10:00:00", "2020-01-04 10:00:00"),
            # An earlier response with an invalid score is ignored in favor of a valid one.
            ("invalid_first", "invalid-score", 9, "2020-01-02 10:00:00", "2020-01-02 12:00:00"),
            ("invalid_first", "valid-later", 5, "2020-01-02 10:00:00", "2020-01-03 12:00:00"),
        ],
        columns=["order_id", "review_id", "review_score", INVITE, ANSWER],
    )
    reviews.to_csv(tmp_path / "olist_order_reviews_dataset.csv", index=False)

    order_ids = reviews["order_id"].drop_duplicates().tolist()
    orders = pd.DataFrame(
        {
            "order_id": order_ids,
            PURCHASE: pd.to_datetime(["2020-01-01 00:00:00"] * len(order_ids)),
        }
    )
    _, canonical, stats = canonical_review_audit(
        tmp_path,
        pd.Series(order_ids, dtype="string"),
        orders,
        pd.Timestamp("2020-02-01 00:00:00"),
    )
    selected = canonical.set_index("order_id")

    assert selected["review_id_selected"].to_dict() == {
        "sent_order": "answered-first",
        "same_time": "a-review",
        "duplicate_id": "duplicate",
        "shared_a": "shared-id",
        "shared_b": "shared-id",
        "invalid_first": "valid-later",
    }
    assert int(selected.loc["duplicate_id", "source_row"]) == 4
    assert len(canonical) == len(order_ids) == 6
    assert stats["review_ids_shared_by_multiple_orders"] == 1
    assert stats["orders_with_shared_review_ids"] == 2
