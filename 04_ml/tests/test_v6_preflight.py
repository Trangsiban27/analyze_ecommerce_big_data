"""Regression cases for the draft V6 label, JOIN and pre-freeze boundaries."""

from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit_v6 import ANSWER, DELIVERY, INVITE, ORDERS, PURCHASE, REVIEWS, development_data
from preflight_v6 import development_membership, temporal_preflight
from v6_core_data import CORE_FEATURES, CUSTOMERS, ESTIMATE, ITEMS, PAYMENTS, PRODUCTS, SELLERS, audit_core_data
from v6_exposure import audit_exposure


def write_csv(path, filename, columns, rows):
    pd.DataFrame(rows, columns=columns).to_csv(path / filename, index=False)


def test_canonical_uses_answer_ties_and_leaves_future_reviews_out(tmp_path):
    columns = ["order_id", PURCHASE, DELIVERY]
    write_csv(tmp_path, ORDERS, columns, [
        ("one", "2018-01-01 00:00:00", "2018-01-05 00:00:00"),
        ("two", "2018-01-01 00:00:00", "2018-01-05 00:00:00"),
        ("three", "2018-01-01 00:00:00", "2018-02-03 00:00:00"),
        ("test", "2018-02-01 00:00:00", "2018-02-03 00:00:00"),
    ])
    write_csv(tmp_path, REVIEWS, ["order_id", "review_id", "review_score", INVITE, ANSWER], [
        ("one", "slow", 5, "2018-01-02 00:00:00", "2018-01-18 00:00:00"),
        ("one", "bad", 1, "2018-01-03 00:00:00", "2018-01-02 00:00:00"),
        ("one", None, 5, "2018-01-05 00:00:00", "2018-01-06 00:00:00"),
        ("one", "a", 2, "2018-01-05 00:00:00", "2018-01-06 00:00:00"),
        ("one", "a", 4, "2018-01-05 00:00:00", "2018-01-06 00:00:00"),
        ("two", "a", 3, None, "2018-02-01 00:00:00"),
        ("three", "late", 1, "2018-02-02 00:00:00", "2018-02-03 00:00:00"),
        ("test", "ignored", "not-a-score", "2018-02-01 00:00:00", "2018-02-03 00:00:00"),
    ])
    frame, audit = development_data(tmp_path, pd.Timestamp("2018-02-01"))
    labels = frame.set_index("order_id")
    assert labels.loc["one", ["review_id_selected", "review_score", "label_main", "source_row"]].tolist() == ["a", 2, 1, 3]
    assert labels.loc["two", "label_main"] == 0 and pd.isna(labels.loc["two", "label_sens"])
    assert pd.isna(labels.loc["three", "label_main"]) and pd.isna(labels.loc["three", DELIVERY])
    assert "test" not in labels.index
    assert audit["observed_review_ids_shared_by_orders"] == 1
    assert audit["observed_review_rows_with_invalid_sequence"] == 1
    assert audit["observed_review_rows_with_invalid_score"] == 0


def test_temporal_maturity_boundaries_b_order_and_label_blind_test():
    cohort = pd.DataFrame({
        "order_id": ["exact", "immature", "late_delivery", "late_review"],
        PURCHASE: pd.to_datetime(["2018-01-01", "2018-01-02", "2017-12-31", "2017-12-31"]),
        DELIVERY: pd.to_datetime(["2018-01-06", "2018-01-06", "2018-01-31", "2018-01-05"]),
        "label_available_at": pd.to_datetime(["2018-01-06", "2018-01-07", "2018-01-31", "2018-01-31"]),
        "label_main": pd.Series([1, 0, 1, 0], dtype="Int8"), "label_sens": pd.Series([1, 0, 1, 0], dtype="Int8"),
    })
    snapshot = development_membership(cohort, "train", pd.Timestamp("2018-01-31"), 30)
    assert snapshot["disposition"].tolist() == ["S_A", "RIGHT_CENSORED", "DELIVERED_AFTER_H", "MISSING_REVIEW_IN_H"]
    assert snapshot["eligible_b"].sum() == 0  # response at the instant of delivery belongs only to A
    assert snapshot["late_review_observed"].sum() == 1
    assert snapshot["label_main"].notna().sum() == 1

    candidate = pd.DataFrame({"order_id": ["blind"], PURCHASE: pd.to_datetime(["2018-04-01"])})
    bounds = pd.to_datetime(["2017-12-01", "2018-01-31", "2018-03-01", "2018-04-01", "2018-04-05"])
    table, membership = temporal_preflight(cohort, candidate, bounds, pd.Timestamp("2018-05-01"), [30])
    test = table.loc[table["split"].eq("test_candidate")].iloc[0]
    assert test["n_matured"] == 1 and test[["n_labeled", "n_positive", "n_negative"]].isna().all()
    assert "blind" not in set(membership["order_id"])


def test_child_aggregations_conserve_money_and_core_excludes_payment(tmp_path):
    write_csv(tmp_path, ORDERS, ["order_id", "customer_id", PURCHASE, ESTIMATE], [
        ("o1", "c1", "2018-01-01 00:00:00", "2018-01-09 00:00:00"),
        ("o2", "c1", "2018-01-02 00:00:00", "2018-01-09 00:00:00"),
    ])
    write_csv(tmp_path, CUSTOMERS, ["customer_id", "customer_unique_id", "customer_state", "customer_zip_code_prefix"],
              [("c1", "u1", "SP", "1001")])
    write_csv(tmp_path, PRODUCTS, ["product_id"], [("p1",)])
    write_csv(tmp_path, SELLERS, ["seller_id"], [("s1",), ("s2",)])
    write_csv(tmp_path, ITEMS, ["order_id", "order_item_id", "product_id", "seller_id", "price", "freight_value"], [
        ("o1", 1, "p1", "s1", 12.55, 7), ("o1", 2, "p1", "s2", 30.19, 8),
    ])
    write_csv(tmp_path, PAYMENTS, ["order_id", "payment_sequential", "payment_value"], [
        ("o1", 1, 25), ("o1", 2, 6.13), ("o1", 3, 26.61),
    ])
    ids = pd.Series(["o1", "o2"])
    frame, audit = audit_core_data(tmp_path, ids, ids)
    assert frame.columns.tolist() == ["order_id", *CORE_FEATURES, "est_days"]
    assert frame.iloc[0][["item_count", "seller_count", "total_price", "total_freight", "customer_zip_prefix"]].tolist() == [2, 2, 42.74, 15, "01001"]
    assert pd.isna(frame.iloc[1]["total_price"])
    assert audit["development_joined_totals_minor"] == {"total_price_minor": 4274, "total_freight_minor": 1500, "payment_total_minor": 5774}


def test_legacy_memberships_deduplicate_without_score_columns(tmp_path):
    pd.DataFrame({"order_id": ["a", "a", "b", "other"], "split": ["test", "test", "test", "val"],
                  "run_id": ["m0_one", "m0_two", "m0_two", "m0_two"], "target": ["M0"] * 4}).to_parquet(tmp_path / "predictions.parquet")
    pd.DataFrame({"order_id": ["a", "c", "other"], "split": ["test", "test", "val"]}).to_parquet(tmp_path / "splits.parquet")
    pd.DataFrame({"order_id": ["a", "c"]}).to_parquet(tmp_path / "clean.parquet")
    (tmp_path / "week7_ml_experiments.json").write_text(
        '{"e6_m1_and_literature":{"m1_runs":[{"run_id":"m1","n_test":2,"split_mode":"stratified","variant":"clean"}]}}',
        encoding="utf-8",
    )
    table, summary = audit_exposure({"a", "b", "c", "new"}, tmp_path, tmp_path / "clean.parquet")
    assert summary["recorded_overlap"] == 2 and summary["recorded_or_reconstructed_overlap"] == 3
    assert summary["test_independence_status"] == "partially_exposed"
    assert table.set_index("legacy_run_id").loc["m1", "id_evidence"] == "RECONSTRUCTED"
    assert pd.isna(table.set_index("legacy_run_id").loc["m0_one", "legacy_test_count_reported"])
