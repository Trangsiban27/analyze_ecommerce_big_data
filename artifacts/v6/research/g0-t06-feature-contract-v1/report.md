# G0 / T06 — feature availability by prediction snapshot

**Date:** 2026-12-15 (Asia/Ho_Chi_Minh)
**Result:** `PASS_V6` for the A/B feature contract

## Contract

| Snapshot | Allowed | Rejected |
|---|---|---|
| A, at order placement | Transaction and declared snapshot predictors; `est_days` remains an explicit sensitivity | Payment fields, review/label fields, order status, actual delivery fields, and `delivery_days`/`delay_days`/`is_late` |
| B, after delivery and before first review answer | A predictors plus `delivery_days`; `delay_days` and `is_late` only when the paired feature set includes `est_days` | Payment/review/label fields, order status, raw actual-delivery timestamps; delay flags when the estimate is absent |

The shared validator is [features/contract.py](../../../../features/contract.py). Training entry points call it through `common.assert_no_leakage` and the V6 development preprocessor. A-built preprocessing no longer includes `main_payment_method` or `max_installments`. The Commerce risk API checks the bundle feature list at load time; the generic serving loader now fails closed for incompatible A bundles.

`resolve_feature_names(..., scenario="B", ablation_drop="est_days")` removes the estimate and its dependent delay flags. Regression asserts that the B feature set differs from the matching A-without-estimate set by exactly `delivery_days`.

## Snapshot and regression evidence

The eligibility fixture admits B when delivery is observed before the first answer and within the matured H window; an answer at the exact delivery time is excluded from B. A does not accept any delivery outcome, payment input, or review/label input. Tests also cover the V6 feature builder's payment-free core, generic train-time feature selection, and the Commerce API bundle contract.

Command:

```text
.venv/bin/pytest -q 04_ml/tests/test_v6_feature_contract.py 04_ml/tests/test_v6_development.py 04_ml/tests/test_ml_prep.py::test_preprocess_and_feature_transform_parity_under_1e_9 04_ml/tests/test_training_pipeline.py::test_train_spark_dry_run_and_leakage_guard 04_ml/tests/test_week7_experiments.py::test_e3_e4_e6_e7_week7_pipeline api/tests/test_feature_contract.py api/tests/test_commerce_risk.py
```

Result: **31 passed**. The existing synthetic Commerce A_core bundle loads and scores through the API; the legacy `04_ml/models/xgb_scenario_a_m0_clean` bundle, which contains payment features, is rejected by the serving loader.

## Result boundary

T06 verifies the feature contract and B snapshot eligibility. No B model was trained in this phase. The compliant G1 bundle remains `DEVELOPMENT_ONLY` under a `draft` protocol, so this is not a release approval; the old generic Olist model is intentionally unavailable until a compliant bundle replaces it.
