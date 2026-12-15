"""Guard V6 development selection and train-only encoding."""

import copy
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from run_v6_development import FeatureTransformer, fit_preprocess, top_k
from v6_development_protocol import choose_horizon, timestamp_preflight


def test_choose_horizon_uses_all_development_splits_and_ignores_test():
    rows = []
    for horizon, labeled, positives in [(30, 850, 600), (60, 940, 550), (90, 960, 700)]:
        rows.extend({"horizon_days": horizon, "split": split, "n_matured": 1000,
                     "n_labeled": labeled, "n_positive": positives, "n_negative": labeled - positives}
                    for split in ("train", "val_tune", "val_calibrate"))
        # Deliberately misleading test numbers are ignored by the selector.
        rows.append({"horizon_days": horizon, "split": "test_candidate", "n_matured": 1,
                     "n_labeled": 0, "n_positive": 0, "n_negative": 0})
    chosen, evidence = choose_horizon(pd.DataFrame(rows))
    assert chosen == 60 and [row["eligible"] for row in evidence] == [False, True, True]
    with pytest.raises(ValueError, match="duplicate"):
        choose_horizon(pd.DataFrame([*rows, rows[0]]))


def test_coverage_bound_uses_dates_even_if_rating_values_are_invalid(tmp_path):
    dates = ["2018-07-30", "2018-08-06", "2018-08-13", "2018-08-20", "2018-08-27"]
    events = [f"{date} 12:00:00" for date in dates for _ in range(4)]
    events += ["2018-09-03 12:00:00", "2018-09-10 12:00:00"]
    order_ids = [str(i) for i in range(len(events))]
    pd.DataFrame({"order_id": order_ids, "order_purchase_timestamp": events,
                  "order_delivered_customer_date": events}).to_csv(tmp_path / "olist_orders_dataset.csv", index=False)
    pd.DataFrame({"review_answer_timestamp": events, "review_score": "unreadable"}).to_csv(
        tmp_path / "olist_order_reviews_dataset.csv", index=False,
    )
    _, coverage = timestamp_preflight(tmp_path, [None, None, None, "2018-07-30", "2018-09-01"], horizon=14)
    assert coverage["proposed_observation_end"] == "2018-09-02T23:59:59"
    assert coverage["n_candidate_test_orders"] == 20 and coverage["n_time_eligible_at_proposed_end"] == 12
    assert coverage["test_label_columns_read"] is False


def test_train_only_preprocess_maps_unknown_zip_and_top_k_breaks_ties_by_id():
    train = pd.DataFrame({"total_price": [10.0] * 25 + [99.0], "customer_state": ["SP"] * 26,
                          "customer_zip_prefix": ["01001"] * 25 + ["01111"]})
    preprocess = fit_preprocess(train, list(train.columns))
    encoder = FeatureTransformer(preprocess)
    fitted_snapshot = copy.deepcopy(preprocess)
    record = {"total_price": None, "customer_state": "RJ", "customer_zip_prefix": "01111"}
    transformed = encoder.transform_to_dict(record)
    assert transformed["total_price"] == 10.0
    assert transformed["customer_state__other"] == transformed["customer_zip_prefix__other"] == 1.0
    assert "customer_zip_prefix__01111" not in encoder.feature_names
    assert preprocess["fitted_on"] == "train"
    assert preprocess["quantile_bounds"] == {}  # V6 A_core has no capping stage.
    assert preprocess == fitted_snapshot  # Validation transforms cannot mutate train-fitted state.
    extreme = encoder.transform_to_dict({"total_price": 999999.0, "customer_state": "RJ"})
    assert extreme["total_price"] == 999999.0
    assert preprocess == fitted_snapshot

    ids = np.array([f"order{i:02}" for i in reversed(range(20))])
    labels = np.zeros(20, dtype=int)
    labels[-1] = 1
    result = top_k(np.ones(20), labels, ids)
    assert result == {"k": 1, "precision_at_5pct": 1.0, "recall_at_5pct": 1.0}
