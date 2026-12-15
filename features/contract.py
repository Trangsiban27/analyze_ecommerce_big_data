"""Scenario-level feature availability checks shared by training and serving."""

from __future__ import annotations

from collections.abc import Sequence

_ALWAYS_FORBIDDEN = frozenset(
    {
        "review_score", "review_id", "review_text", "review_comment_title",
        "review_comment_message", "answer_timestamp", "review_creation_date",
        "label_main", "label_sens", "label_available_at", "Y_main", "Y_sens",
        "low_score_m0", "low_score_m1", "payment", "payments", "payment_value",
        "payment_type", "payment_installments", "payment_sequential", "payment_total",
        "payment_total_minor", "main_payment_method", "max_installments",
        "order_id", "_id", "customer_id", "customer_unique_id", "seller_id", "product_id",
        "source_collection", "eligible_b", "eligible_a", "snapshot_ts",
        "order_status", "delivered_at", "delivered_carrier_timestamp",
        "delivered_customer_timestamp", "order_delivered_customer_date",
        "actual_delivery_timestamp",
    }
)
_FORBIDDEN_PREFIXES = ("review_", "low_score_", "label_", "payment_", "payments_")
_SCENARIO_A_FORBIDDEN = frozenset({"delivery_days", "delay_days", "is_late"})
_B_REQUIRES_ESTIMATE = frozenset({"delay_days", "is_late"})


def validate_feature_contract(feature_names: Sequence[str], scenario: str) -> None:
    """Reject post-event inputs; B delay flags require the estimated-delivery feature."""
    scenario_key = scenario.strip().upper()
    if scenario_key not in {"A", "B"}:
        raise ValueError(f"Unsupported feature scenario {scenario!r}; expected A or B.")

    names = [str(name) for name in feature_names]
    forbidden = set(_ALWAYS_FORBIDDEN)
    if scenario_key == "A":
        forbidden.update(_SCENARIO_A_FORBIDDEN)
    elif "est_days" not in names:
        forbidden.update(_B_REQUIRES_ESTIMATE)

    violations = sorted(
        name
        for name in names
        if name in forbidden
        or any(name.startswith(f"{base}__") for base in forbidden)
        or name.startswith(_FORBIDDEN_PREFIXES)
    )
    if violations:
        raise ValueError(f"Leakage detected for Scenario {scenario_key}: {violations}")
