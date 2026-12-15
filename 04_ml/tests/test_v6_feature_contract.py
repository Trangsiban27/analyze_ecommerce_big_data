"""T06 feature availability checks for the V6 A/B prediction snapshots."""

from pathlib import Path
import sys

import pandas as pd
import pytest

PROJECT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_DIR))
sys.path.insert(0, str(PROJECT_DIR / "04_ml"))

from audit_v6 import DELIVERY, PURCHASE  # noqa: E402
from common import assert_no_leakage, resolve_feature_names  # noqa: E402
from features.contract import validate_feature_contract  # noqa: E402
from preflight_v6 import development_membership  # noqa: E402


@pytest.mark.parametrize(
    "feature",
    [
        "main_payment_method__credit_card",
        "max_installments",
        "payment_value",
        "delivery_days",
        "delay_days",
        "is_late",
        "delivered_customer_timestamp",
        "order_status",
        "review_score",
        "review_id",
    ],
)
def test_scenario_a_rejects_payment_delivery_and_review_features(feature: str) -> None:
    with pytest.raises(ValueError, match="Leakage detected"):
        assert_no_leakage(["item_count", feature], "A")


def test_scenario_b_allows_observed_delivery_but_rejects_payment_and_future_fields() -> None:
    validate_feature_contract(["item_count", "delivery_days"], "B")
    for feature in ("payment_type", "main_payment_method__boleto", "review_score", "order_status"):
        with pytest.raises(ValueError, match="Leakage detected"):
            assert_no_leakage(["item_count", feature], "B")

    with pytest.raises(ValueError, match="Leakage detected"):
        assert_no_leakage(["item_count", "delay_days"], "B")
    assert_no_leakage(["item_count", "est_days", "delivery_days", "delay_days", "is_late"], "B")


def test_scenario_b_without_estimate_adds_only_delivery_days() -> None:
    artifacts = {
        "scenario_a_features": ["purchase_month", "est_days", "item_count", "customer_state__SP"],
        "scenario_b_features": [
            "purchase_month", "est_days", "item_count", "delivery_days", "delay_days",
            "is_late", "customer_state__SP",
        ],
    }
    a_without_estimate = resolve_feature_names(artifacts, "A", ablation_drop="est_days")
    b_without_estimate = resolve_feature_names(artifacts, "B", ablation_drop="est_days")
    assert set(b_without_estimate) - set(a_without_estimate) == {"delivery_days"}
    assert not {"est_days", "delay_days", "is_late"}.intersection(b_without_estimate)


def test_scenario_b_requires_delivery_before_label_and_at_snapshot() -> None:
    orders = pd.DataFrame(
        {
            "order_id": ["b_valid", "same_time"],
            PURCHASE: pd.to_datetime(["2018-01-01", "2018-01-01"]),
            DELIVERY: pd.to_datetime(["2018-01-05", "2018-01-05"]),
            "label_available_at": pd.to_datetime(["2018-01-10", "2018-01-05"]),
            "label_main": pd.Series([1, 0], dtype="Int8"),
            "label_sens": pd.Series([1, 0], dtype="Int8"),
        }
    )
    snapshot = development_membership(orders, "train", pd.Timestamp("2018-02-01"), 30)
    assert snapshot["eligible_b"].tolist() == [True, False]
