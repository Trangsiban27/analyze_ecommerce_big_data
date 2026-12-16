"""T24 regression for review timing relative to delivery and H."""

from pathlib import Path
import sys

import pandas as pd

ML_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_DIR))

from v6_t24_review_delivery import EXPECTED, evaluate_cases  # noqa: E402


def test_review_delivery_order_and_late_review_censoring_are_classified() -> None:
    membership = evaluate_cases().set_index("order_id")

    assert set(membership.index) == set(EXPECTED)
    assert membership["matured"].all()
    assert not membership.index.str.contains("test").any()
    for order_id, expected in EXPECTED.items():
        row = membership.loc[order_id]
        assert row["disposition"] == expected["disposition"]
        assert bool(row["eligible_b"]) is expected["eligible_b"]
        assert bool(row["late_review_observed"]) is expected["late_review_observed"]
        if expected["label_main"] is None:
            assert pd.isna(row["label_main"])
            assert pd.isna(row["label_sens"])
        else:
            assert int(row["label_main"]) == expected["label_main"]

    assert set(membership.index[membership["eligible_b"]]) == {"review_after_delivery_in_h"}
    assert membership.loc["review_after_h_observed", "late_review_observed"]
    assert not membership.loc["review_after_h_not_yet_observed", "late_review_observed"]
