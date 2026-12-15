# G0 / T05 — primary and sensitivity review labels

**Date:** 2026-12-15 (Asia/Ho_Chi_Minh)
**Result:** `PASS_V6` for the canonical label mapping

## Mapping

For a canonical valid review score of 1–2, `Y_main=1`; for 3–5, `Y_main=0`. `Y_sens` keeps the 1–2 versus 4–5 comparison and sets the 3-star row to null. Orders without an eligible canonical review remain unlabeled.

## Regression and cohort evidence

The existing focused regression, `.venv/bin/pytest -q 04_ml/tests/test_v6_preflight.py::test_canonical_uses_answer_ties_and_leaves_future_reviews_out`, passed (`1 passed`). Its 3-star fixture asserts `label_main=0` and `label_sens=null`.

The [E9 H60 label distribution](../e9-retrospective-h60-v1/label_distribution.csv) also shows 995 3-star orders in the primary test `S_A` cohort. They contribute zero to the low-rating target, while 1- and 2-star counts (1,028 and 349) contribute 1,377 positives. The 3-star count is excluded from the sensitivity label by the same tested mapping. E9 remains a retrospective run with `partially_exposed` test and a `draft` formal protocol.

## Result boundary

T05 passes for the mapping and tested canonical cohort code. This does not change the protocol lock state or claim an independent holdout result.
