"""Regression coverage for V6 temporal split and label maturity gates."""

from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit_v6 import DELIVERY, PURCHASE
from preflight_v6 import DEVELOPMENT_SPLITS, development_membership, temporal_preflight


def test_same_order_matures_at_later_eval_and_is_eligible_at_exact_h_boundary():
    purchase = pd.Timestamp("2018-06-01 12:00:00")
    horizon = 10
    order = pd.DataFrame({
        "order_id": ["same-order"],
        PURCHASE: [purchase],
        DELIVERY: [purchase + pd.Timedelta(days=2)],
        "label_available_at": [purchase + pd.Timedelta(days=5)],
        "label_main": pd.Series([1], dtype="Int8"),
        "label_sens": pd.Series([1], dtype="Int8"),
    })

    earlier = development_membership(
        order, "val_tune", purchase + pd.Timedelta(days=horizon - 1), horizon,
    ).iloc[0]
    exact_boundary = development_membership(
        order, "val_tune", purchase + pd.Timedelta(days=horizon), horizon,
    ).iloc[0]

    assert earlier["t_eval"] < earlier["followup_end"]
    assert not bool(earlier["matured"])
    assert earlier["disposition"] == "RIGHT_CENSORED"
    assert pd.isna(earlier["label_main"])

    assert exact_boundary["t_eval"] == exact_boundary["followup_end"]
    assert bool(exact_boundary["matured"])
    assert exact_boundary["disposition"] == "S_A"
    assert exact_boundary["label_main"] == 1


def test_temporal_splits_apply_each_eval_cutoff_and_keep_test_label_blind():
    boundaries = pd.to_datetime([
        "2018-01-01", "2018-02-01", "2018-03-01", "2018-04-01", "2018-05-01",
    ])
    days = 10
    rows = []
    for split, start, end in zip(DEVELOPMENT_SPLITS, boundaries[:3], boundaries[1:4]):
        cases = [
            # The left boundary belongs to this interval, including b1/b2/b3.
            (f"{split}-at-start", start, 1, 2, 0),
            # Exact H follow-up boundary is mature and can enter the development cohort.
            (f"{split}-exact-h", end - pd.Timedelta(days=days), 1, 2, 1),
            # A fast answer does not bypass the full H maturity requirement.
            (f"{split}-fast-immature", end - pd.Timedelta(days=5), 1, 2, 1),
            # An answer observed by t_eval but after H is logged and excluded.
            (f"{split}-late-review", start + pd.Timedelta(days=1), 2, 15, 0),
            # Delivery after H is excluded even when it is known by t_eval.
            (f"{split}-late-delivery", start + pd.Timedelta(days=1), 15, 18, 1),
        ]
        for order_id, purchase, delivery_delta, answer_delta, label in cases:
            rows.append({
                "order_id": order_id,
                PURCHASE: purchase,
                DELIVERY: purchase + pd.Timedelta(days=delivery_delta),
                "label_available_at": purchase + pd.Timedelta(days=answer_delta),
                "label_main": label,
                "label_sens": label,
            })

    development = pd.DataFrame(rows)
    test_candidate = pd.DataFrame({
        "order_id": ["test-mature", "test-right-censored"],
        PURCHASE: pd.to_datetime(["2018-04-01", "2018-04-25"]),
    })
    feasibility, membership = temporal_preflight(
        development,
        test_candidate,
        boundaries,
        pd.Timestamp("2018-05-01"),
        [days],
    )

    assert not membership["order_id"].duplicated().any()
    assert membership["split"].value_counts().to_dict() == {name: 5 for name in DEVELOPMENT_SPLITS}
    assert membership.groupby("split")["t_eval"].first().to_dict() == {
        "train": boundaries[1], "val_tune": boundaries[2], "val_calibrate": boundaries[3],
    }
    for split in DEVELOPMENT_SPLITS:
        part = membership.loc[membership["split"].eq(split)].set_index("order_id")
        assert part.loc[f"{split}-at-start", "matured"]
        assert part.loc[f"{split}-at-start", "disposition"] == "S_A"
        assert part.loc[f"{split}-exact-h", "matured"]
        assert part.loc[f"{split}-exact-h", "disposition"] == "S_A"
        assert part.loc[f"{split}-exact-h", "label_main"] in (0, 1)

        fast = part.loc[f"{split}-fast-immature"]
        assert not fast["matured"]
        assert fast["disposition"] == "RIGHT_CENSORED"
        assert pd.isna(fast["label_main"])

        late_review = part.loc[f"{split}-late-review"]
        assert late_review["disposition"] == "MISSING_REVIEW_IN_H"
        assert late_review["late_review_observed"]
        assert pd.isna(late_review["label_main"])

        late_delivery = part.loc[f"{split}-late-delivery"]
        assert late_delivery["disposition"] == "DELIVERED_AFTER_H"
        assert pd.isna(late_delivery["label_main"])

    test = feasibility.loc[feasibility["split"].eq("test_candidate")].iloc[0]
    assert test["n_orders"] == 2 and test["n_matured"] == 1 and test["n_right_censored"] == 1
    assert pd.isna(test["n_labeled"]) and pd.isna(test["n_positive"]) and pd.isna(test["n_negative"])
    assert "test_candidate" not in set(membership["split"])
    assert "test-mature" not in set(membership["order_id"])  # b3 is exclusive from development.
