"""Regression cases for retrospective isolation and paired cluster resampling."""

from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_v6_retrospective as runner
from v6_retrospective_metrics import cluster_codes, evaluate_metrics, weighted_top_recall


def test_measure_checks_frozen_hash_before_reading_source(tmp_path):
    (tmp_path / "evaluation_protocol.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="Evaluation protocol hash mismatch"):
        runner.measure(tmp_path, tmp_path, tmp_path / "absent-data", tmp_path, "0" * 64)


def test_transitive_identity_groups_do_not_merge_missing_ids():
    cohort = pd.DataFrame({
        "customer_unique_id": ["a", "a", "b", None, None],
        "review_id_selected": ["one", "two", "two", None, None],
    })
    clusters = cluster_codes(cohort)
    assert clusters[0] == clusters[1] == clusters[2]
    assert len(set(clusters)) == 3


def test_weighted_top_k_matches_explicit_replication_at_ties():
    y = np.array([1, 0, 1])
    weights = np.array([2, 4, 1])
    order = np.array([1, 0, 2])
    ranked = np.repeat(y[order], weights[order])
    expected = ranked[:5].sum() / ranked.sum()
    assert weighted_top_recall(y, weights, order, 0.6) == pytest.approx(expected)


def test_frozen_threshold_and_top_k_use_different_decisions_for_tied_scores():
    cohort = pd.DataFrame({"order_id": ["z", "a", "b", "m"], "label_main": [0, 1, 0, 1],
                           "constant_raw": [0.2] * 4, "constant_calibrated": [0.2] * 4})
    metrics, top, bins = evaluate_metrics(cohort, ["constant"], {"constant": {"threshold": 0.2}}, [0.05], "primary")
    assert metrics.iloc[0]["true_positive"] == 2
    assert metrics.iloc[0]["ap_calibrated"] == pytest.approx(0.5)
    assert top.iloc[0]["k"] == 1
    assert top.iloc[0]["n_positive_in_top_k"] == 1  # order ID "a" wins the score tie.
    assert bins["n_orders"].sum() == 8
