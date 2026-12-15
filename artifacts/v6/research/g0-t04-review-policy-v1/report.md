# G0 / T04 — canonical review selection

**Date:** 2026-12-15 (Asia/Ho_Chi_Minh)
**Result:** `PASS_V6` for canonical review selection

## Policy

For each order, keep the earliest valid review answer. The implementation orders candidate rows by answer timestamp, then `review_id` ascending, then original source row ascending. Invalid score/timing rows are excluded before selection. Review IDs are not global keys: selection remains scoped to `order_id`.

## Regression cases

The focused [T04 regression test](../../../../04_ml/tests/test_v6_review_policy.py), run as `.venv/bin/pytest -q 04_ml/tests/test_v6_review_policy.py`, passed (`1 passed`). It exercises:

- invitation/source order differing from answer order;
- two valid answers at the same time, resolved by `review_id`;
- repeated review ID within one order, with source row as the final tie-breaker;
- one review ID shared across two orders, retaining both order-level labels;
- an earlier invalid-score row followed by a valid response.

## Source audit

The linked [E9 source audit](../e9-retrospective-h60-v1/report.md) used run `v6-e9-retrospective-h60-r1`: 99,224 raw review rows, 99,161 valid responses after time checks, 544 orders with multiple valid reviews, and 758 review IDs shared across orders. First-versus-last selection changes 93 low-rating labels, which supports keeping the first-answer rule explicit. The [E9 manifest](../e9-retrospective-h60-v1/e9_manifest.json) records the source and pipeline hashes.

The separate R1.5 clean-order repair still retains the latest review in its embedded clean array; E9 documents this policy divergence. T04 covers canonical label selection and does not claim that the clean-array repair has been changed.
