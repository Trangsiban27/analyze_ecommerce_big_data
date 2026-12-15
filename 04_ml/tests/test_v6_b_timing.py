"""T07 regression cases for the delivery-time scenario B boundary."""

from pathlib import Path
import sys

import pandas as pd

ML_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_DIR))

from audit_v6 import ANSWER, DELIVERY, INVITE, ORDERS, PURCHASE, REVIEWS, development_data  # noqa: E402
from preflight_v6 import development_membership  # noqa: E402


def test_t07_delivery_and_review_order_uses_full_timestamps_and_paired_ids(tmp_path: Path) -> None:
    orders = pd.DataFrame(
        [
            ("answer_before", "2018-01-01 08:00:00", "2018-01-10 09:00:00"),
            ("answer_equal", "2018-01-01 08:00:00", "2018-01-10 09:00:00"),
            ("same_day_after", "2018-01-01 08:00:00", "2018-01-10 09:00:00"),
            ("invalid_delivery", "2018-01-01 08:00:00", "2018-01-01 07:59:59"),
            ("next_day", "2018-01-01 08:00:00", "2018-01-10 09:00:00"),
        ],
        columns=["order_id", PURCHASE, DELIVERY],
    )
    reviews = pd.DataFrame(
        [
            ("answer_before", "r_before", 1, "2018-01-02 00:00:00", "2018-01-10 08:59:59"),
            ("answer_equal", "r_equal", 2, "2018-01-02 00:00:00", "2018-01-10 09:00:00"),
            ("same_day_after", "r_after", 3, "2018-01-02 00:00:00", "2018-01-10 09:00:01"),
            ("invalid_delivery", "r_invalid", 4, "2018-01-02 00:00:00", "2018-01-02 09:00:00"),
            ("next_day", "r_next", 5, "2018-01-02 00:00:00", "2018-01-11 09:00:00"),
        ],
        columns=["order_id", "review_id", "review_score", INVITE, ANSWER],
    )
    orders.to_csv(tmp_path / ORDERS, index=False)
    reviews.to_csv(tmp_path / REVIEWS, index=False)

    cohort, _ = development_data(tmp_path, pd.Timestamp("2018-02-01 00:00:00"))
    by_id = cohort.set_index("order_id")
    assert pd.isna(by_id.loc["invalid_delivery", DELIVERY])

    membership = development_membership(cohort, "train", pd.Timestamp("2018-02-01 00:00:00"), 30)
    paired_ids = {"same_day_after", "next_day"}
    actual_paired_ids = set(membership.loc[membership["eligible_b"], "order_id"])
    assert actual_paired_ids == paired_ids

    flags = membership.set_index("order_id")["eligible_b"].to_dict()
    assert flags["answer_before"] is False
    assert flags["answer_equal"] is False
    assert flags["same_day_after"] is True
    assert flags["invalid_delivery"] is False

    paired = membership.loc[membership["eligible_b"], ["order_id", "label_main"]].merge(
        cohort[["order_id", PURCHASE, DELIVERY]], on="order_id", validate="one_to_one"
    ).sort_values("order_id")
    a_on_b = paired[["order_id", "label_main"]].copy()
    b_on_a = a_on_b.assign(
        delivery_days=(paired[DELIVERY] - paired[PURCHASE]).dt.total_seconds() / 86400
    )
    assert a_on_b["order_id"].tolist() == b_on_a["order_id"].tolist()
    assert a_on_b["label_main"].tolist() == b_on_a["label_main"].tolist()
