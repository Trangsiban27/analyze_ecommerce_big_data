"""T17 regression: censoring and missing reviews never become negative labels."""

from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit_v6 import DELIVERY, PURCHASE
from preflight_v6 import DEVELOPMENT_SPLITS, temporal_preflight


def test_censored_and_missing_review_orders_are_null_with_counted_reasons():
    boundaries = pd.to_datetime([
        "2018-01-01", "2018-02-01", "2018-03-01", "2018-04-01", "2018-05-01",
    ])
    horizon = 10
    rows = []
    for split, start, end in zip(DEVELOPMENT_SPLITS, boundaries[:3], boundaries[1:4]):
        cases = (
            ("eligible", start, 1, 2, 0),
            ("immature", end - pd.Timedelta(days=5), 1, 2, 1),
            ("missing-review", start + pd.Timedelta(days=1), 2, 15, 1),
            ("delivered-after-h", start + pd.Timedelta(days=1), 15, 2, 0),
            # Mature by H, but delivery is not yet observable at this evaluation.
            ("delivery-unobserved", end - pd.Timedelta(days=20), 22, 2, 1),
        )
        for case, purchase, delivery_days, answer_days, label in cases:
            rows.append({
                "order_id": f"{split}-{case}",
                PURCHASE: purchase,
                DELIVERY: purchase + pd.Timedelta(days=delivery_days),
                "label_available_at": purchase + pd.Timedelta(days=answer_days),
                "label_main": label,
                "label_sens": label,
            })

    development = pd.DataFrame(rows)
    test_candidate = pd.DataFrame({
        "order_id": ["test-mature", "test-censored"],
        PURCHASE: pd.to_datetime(["2018-04-01", "2018-04-25"]),
    })
    feasibility, membership = temporal_preflight(
        development,
        test_candidate,
        boundaries,
        pd.Timestamp("2018-05-01"),
        [horizon],
    )

    for split in DEVELOPMENT_SPLITS:
        part = membership.loc[membership["split"].eq(split)].set_index("order_id")
        assert part.loc[f"{split}-eligible", "label_main"] == 0
        for case, reason in (
            ("immature", "RIGHT_CENSORED"),
            ("missing-review", "MISSING_REVIEW_IN_H"),
            ("delivered-after-h", "DELIVERED_AFTER_H"),
            ("delivery-unobserved", "DELIVERY_UNOBSERVED_AT_EVAL"),
        ):
            row = part.loc[f"{split}-{case}"]
            assert row["disposition"] == reason
            assert pd.isna(row["label_main"])
            assert pd.isna(row["label_sens"])

        count_row = feasibility.loc[feasibility["split"].eq(split)].iloc[0]
        assert count_row["n_right_censored"] == 1
        assert count_row["n_missing_review_in_h"] == 1
        assert count_row["n_delivered_after_h_observed"] == 1
        assert count_row["n_delivery_unobserved_at_eval"] == 1
        assert count_row["n_labeled"] == 1

    test_counts = feasibility.loc[feasibility["split"].eq("test_candidate")].iloc[0]
    assert test_counts["n_matured"] == 1
    assert test_counts["n_right_censored"] == 1
    assert pd.isna(test_counts["n_labeled"])
    assert pd.isna(test_counts["n_positive"]) and pd.isna(test_counts["n_negative"])
    assert "label_main" not in test_candidate.columns
