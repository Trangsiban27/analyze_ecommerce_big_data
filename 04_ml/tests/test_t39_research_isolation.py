"""T39 guards between Olist research cohort inputs and live Commerce sources."""

from pathlib import Path
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "04_ml"))

from make_splits import OLIST_SOURCE_LABELS, _validate_olist_source, build_splits, read_split_source  # noqa: E402
from run_v6_e18_lite import commerce_features  # noqa: E402


def test_research_split_builder_rejects_commerce_source_label():
    frame = pd.DataFrame({"order_id": ["C-1"], "review_score": [4], "purchase_timestamp": ["2018-01-01"]})

    with pytest.raises(ValueError, match="expected an Olist orders collection"):
        build_splits(frame, source_label="commerce_orders")


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("source_system", "commerce_demo", "source_system"),
        ("source_collection", "commerce_orders", "source_collection"),
        ("source_collection", "risk_assessments", "source_collection"),
        ("source_system", None, "missing source_system"),
        ("source_collection", None, "missing source_collection"),
    ],
)
def test_research_split_builder_rejects_commerce_rows_when_source_metadata_is_present(column, value, message):
    frame = pd.DataFrame({
        "order_id": ["O-1", "C-1"], "review_score": [4, 5],
        "purchase_timestamp": ["2018-01-01", "2025-11-14"],
        column: ["olist" if column == "source_system" else "orders", value],
    })

    with pytest.raises(ValueError, match=message):
        build_splits(frame, source_label="orders")


def test_olist_provenance_is_allowed_and_companion_is_checked_too():
    olist_rows = pd.DataFrame({
        "source_system": ["olist", "olist"], "source_collection": ["orders", "clean_orders"],
    })
    _validate_olist_source(olist_rows, "fixture")
    assert OLIST_SOURCE_LABELS == {"orders", "clean_orders"}

    primary = pd.DataFrame({"order_id": ["O-1"], "review_score": [4], "purchase_timestamp": ["2018-01-01"]})
    companion = pd.DataFrame({"order_id": ["C-1"], "review_score": [4], "source_system": ["commerce_demo"]})
    with pytest.raises(ValueError, match="Companion DataFrame contains non-Olist"):
        build_splits(primary, companion_df=companion, source_label="orders")


@pytest.mark.parametrize("collections", [["clean_orders"], ["orders", "clean_orders"]])
def test_split_builder_rejects_primary_collection_mismatch_or_mixing(collections):
    frame = pd.DataFrame({
        "order_id": [f"O-{index}" for index in range(len(collections))],
        "review_score": [4] * len(collections),
        "purchase_timestamp": ["2018-01-01"] * len(collections),
        "source_collection": collections,
    })
    with pytest.raises(ValueError, match="Primary DataFrame source_collection must be exactly 'orders'"):
        build_splits(frame, source_label="orders")


def test_split_builder_rejects_wrong_companion_collection():
    primary = pd.DataFrame({"order_id": ["O-1"], "review_score": [4], "purchase_timestamp": ["2018-01-01"]})
    companion = pd.DataFrame({"order_id": ["O-1"], "review_score": [4], "source_collection": ["orders"]})
    with pytest.raises(ValueError, match="Companion DataFrame source_collection must be exactly 'clean_orders'"):
        build_splits(primary, companion_df=companion, source_label="orders")


def test_split_source_reader_preserves_and_checks_parquet_provenance(tmp_path):
    primary_path = tmp_path / "primary.parquet"
    pd.DataFrame({
        "order_id": ["C-1"], "review_score": [4], "purchase_timestamp": ["2025-11-14"],
        "source_collection": ["commerce_orders"],
    }).to_parquet(primary_path)
    with pytest.raises(ValueError, match="Primary DataFrame contains non-Olist source_collection"):
        read_split_source(primary_path, include_purchase_timestamp=True, role="Primary", expected_collection="orders")

    companion_path = tmp_path / "companion.parquet"
    pd.DataFrame({"order_id": ["O-1"], "review_score": [4], "source_collection": ["clean_orders"]}).to_parquet(companion_path)
    companion = read_split_source(
        companion_path, include_purchase_timestamp=False, role="Companion", expected_collection="clean_orders",
    )
    assert "source_collection" in companion.columns
    assert companion.loc[0, "source_collection"] == "clean_orders"


def test_commerce_and_research_compose_databases_and_principals_are_separate():
    research_compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    commerce_compose = (ROOT / "compose.commerce.yml").read_text(encoding="utf-8")
    commerce_users = (ROOT / "infra/commerce/users.js").read_text(encoding="utf-8")
    research_user = (ROOT / "infra/mongo/10-analytics-user.js").read_text(encoding="utf-8")

    assert "MONGO_DATABASE: olist" in research_compose
    assert "olist_mongo_data:/data/db" in research_compose
    assert "commerce_orders?replicaSet=commerce" in commerce_compose
    assert "MONGO_URI: ${ANALYTICS_MONGO_URI:?Run scripts/configure_olist_mongo.py}" in commerce_compose
    assert '"order_service", "commerce_orders"' in commerce_users
    assert '"analytics_service", "olist", process.env.ANALYTICS_DB_PASSWORD, "read"' not in commerce_users
    assert 'legacyOlistDb.dropUser("analytics_service");' in commerce_users
    assert 'const analyticsReaderRole = "olist_analytics_reader";' in research_user
    assert 'actions: ["find", "listIndexes"]' in research_user
    assert 'analyticsDb.updateUser(username, {roles: [{role: analyticsReaderRole, db: databaseName}]});' in research_user


def placed_event(**extra_fields):
    payload = {
        "snapshot_version": "A_CORE_CHECKOUT_V1",
        "placed_at": "2025-11-14T01:30:00Z",
        "source_system": "commerce_demo",
        "input_kind": "SIMULATED_INPUT",
        "currency": "BRL",
        "items_total_minor": 10000,
        "shipping_minor": 1200,
        "item_count": 1,
        "seller_count": 1,
        "customer_state": "SP",
        "customer_zip_prefix": "01001",
        "estimated_delivery_at": "2025-11-21T01:30:00Z",
        **extra_fields,
    }
    return {"order_id": "commerce-order-1", "event_id": "placed-event-1", "payload": payload}


@pytest.mark.parametrize("field", [
    "review_score", "answer_timestamp", "Y_main", "label_sens", "label_available_at",
    "eligible_a", "snapshot_ts", "payments", "payment_sequential", "refund_status",
    "delivered_at", "delivery_days", "order_status", "label_future", "review_future",
    "payment_outcome", "payments_outcome", "low_score_future",
])
def test_e18_compatibility_reader_rejects_post_purchase_outcomes(field):
    with pytest.raises(ValueError, match="post-purchase fields"):
        commerce_features([placed_event(**{field: "outcome"})])


@pytest.mark.parametrize("field", [
    "review", "delivery_status", "shipment_status", "actual_delivery_date", "refund_amount", "unrecognized_payload_key",
])
def test_e18_compatibility_reader_rejects_unrecognized_payload_fields(field):
    with pytest.raises(ValueError, match="unsupported fields"):
        commerce_features([placed_event(**{field: "outcome"})])

    frame, audit = commerce_features([placed_event()])
    assert audit["all_commerce_demo_source"] is True
    assert audit["all_simulated_input"] is True
    assert audit["post_order_fields_present"] == []
    assert set(frame.columns).isdisjoint({"review_score", "payment_status", "delivered_at", "order_status"})
