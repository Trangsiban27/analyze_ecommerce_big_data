"""Synthetic timing cases for V6 T24 review/delivery classification."""

from __future__ import annotations

import pandas as pd

from audit_v6 import DELIVERY, PURCHASE
from preflight_v6 import development_membership

HORIZON_DAYS = 10
EVALUATION_DELAY_DAYS = 15
EXPECTED = {
    "review_before_delivery": {"disposition": "S_A", "eligible_b": False, "late_review_observed": False, "label_main": 1},
    "review_at_delivery": {"disposition": "S_A", "eligible_b": False, "late_review_observed": False, "label_main": 0},
    "review_after_delivery_in_h": {"disposition": "S_A", "eligible_b": True, "late_review_observed": False, "label_main": 1},
    "review_and_delivery_at_h": {"disposition": "S_A", "eligible_b": False, "late_review_observed": False, "label_main": 0},
    "review_after_h_observed": {"disposition": "MISSING_REVIEW_IN_H", "eligible_b": False, "late_review_observed": True, "label_main": None},
    "review_after_h_not_yet_observed": {"disposition": "MISSING_REVIEW_IN_H", "eligible_b": False, "late_review_observed": False, "label_main": None},
    "delivery_after_h": {"disposition": "DELIVERED_AFTER_H", "eligible_b": False, "late_review_observed": False, "label_main": None},
}


def evaluate_cases() -> pd.DataFrame:
    purchase = pd.Timestamp("2018-06-01 08:00:00")
    offsets = {
        "review_before_delivery": (4, 3),
        "review_at_delivery": (4, 4),
        "review_after_delivery_in_h": (3, 4),
        "review_and_delivery_at_h": (10, 10),
        "review_after_h_observed": (3, 11),
        "review_after_h_not_yet_observed": (3, 16),
        "delivery_after_h": (11, 12),
    }
    rows = []
    for order_id, (delivery_days, answer_days) in offsets.items():
        source_label = EXPECTED[order_id]["label_main"]
        source_label = 1 if source_label is None else source_label
        rows.append({
            "order_id": order_id,
            PURCHASE: purchase,
            DELIVERY: purchase + pd.Timedelta(days=delivery_days),
            "label_available_at": purchase + pd.Timedelta(days=answer_days),
            "label_main": source_label,
            "label_sens": source_label,
        })
    frame = pd.DataFrame(rows)
    frame["label_main"] = frame["label_main"].astype("Int8")
    frame["label_sens"] = frame["label_sens"].astype("Int8")
    membership = development_membership(
        frame,
        "train",
        purchase + pd.Timedelta(days=EVALUATION_DELAY_DAYS),
        HORIZON_DAYS,
    )
    return membership.set_index("order_id").loc[list(EXPECTED)].reset_index()
