# G0 / T07 — Scenario B timing and paired order set

**Date:** 2026-12-15 (Asia/Ho_Chi_Minh)
**Result:** `PASS_V6` for B eligibility and A/B pairing

## Boundary rule

B requires `purchase_timestamp < delivered_customer_timestamp < label_available_at`, with delivery and the first valid answer both inside the matured H window and observed by the evaluation cutoff. Equal delivery/answer timestamps are not ordered evidence, so the order remains eligible for A only. Delivery at or before purchase is invalidated during source preparation.

## Regression cases

The focused [T07 test](../../../../04_ml/tests/test_v6_b_timing.py), run with `.venv/bin/pytest -q 04_ml/tests/test_v6_b_timing.py`, passed (`1 passed`). It verifies:

- answer one second before delivery on the same day: excluded from B;
- answer exactly at delivery: excluded from B;
- answer one second after delivery on the same day: admitted to B;
- delivery before purchase: invalidated and excluded from B;
- paired A/B rows retain the same `order_id` and `label_main`, with B adding `delivery_days`.

## Retrospective evidence

E8 constructs one shared `matched` frame from `eligible_b` for both `R_A` and `R_B`. The [E8 report](../e8-retrospective-h60-v1/report.md) records both branches on the same 13,246 `S_B` orders. E8 is retrospective (`partially_exposed`) and the formal protocol remains `draft`; this confirms the paired analysis cohort, not a released B predictive model.

## Result boundary

T07 passes for timestamp ordering and matched membership. Source timezone is still unverified, so the result preserves the dataset clock and does not claim a timezone-aware real-time guarantee.
