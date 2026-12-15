"""Regression coverage for E2 Raw/R1 paired memberships before model fit."""

from pathlib import Path
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from run_v6_e2 import SPLITS, assert_paired_branch_memberships


def paired_frames():
    branches = {"raw": {}, "r1": {}}
    for split in SPLITS:
        base = pd.DataFrame({
            "order_id": [f"{split}-a", f"{split}-b"],
            "split": [split, split],
            "label_main": [0, 1],
        })
        branches["raw"][split] = base.copy()
        branches["r1"][split] = base.copy()
    return branches


def test_paired_raw_r1_memberships_allow_row_reordering():
    branches = paired_frames()
    branches["r1"]["test"] = branches["r1"]["test"].iloc[::-1].reset_index(drop=True)

    assert_paired_branch_memberships(branches)


@pytest.mark.parametrize("column,value", [("order_id", "test-new"), ("label_main", 1)])
def test_paired_raw_r1_memberships_reject_id_or_label_drift(column, value):
    branches = paired_frames()
    branches["r1"]["val_tune"].loc[0, column] = value

    with pytest.raises(ValueError, match="IDs or labels differ"):
        assert_paired_branch_memberships(branches)


def test_paired_raw_r1_memberships_reject_duplicate_ids_and_wrong_split():
    branches = paired_frames()
    branches["raw"]["train"].loc[1, "order_id"] = "train-a"
    with pytest.raises(ValueError, match="invalid order/label membership"):
        assert_paired_branch_memberships(branches)

    branches = paired_frames()
    branches["raw"]["train"] = branches["raw"]["train"].iloc[:0]
    with pytest.raises(ValueError, match="invalid order/label membership"):
        assert_paired_branch_memberships(branches)

    branches = paired_frames()
    branches["r1"]["test"].loc[0, "split"] = "train"
    with pytest.raises(ValueError, match="invalid order/label membership"):
        assert_paired_branch_memberships(branches)
