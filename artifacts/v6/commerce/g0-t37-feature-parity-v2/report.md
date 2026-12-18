# T37 · Feature and serving parity audit

**Result:** `PARTIAL_V6` — synthetic producer-to-serving parity and feature-version fail-closed regressions pass; live Commerce reconciliation and evaluated-release parity remain unverified.

The focused regression passed: 22 passed, 1 warning in 3.55s. The Order/Payment regression suite passed: 42 passed, 1 warning in 0.53s. The web production build passed (`PASS`); Vite emitted its advisory that the ECharts chunk exceeds 500 kB after minification. The synthetic parity fixture calls the same `OrderPlaced` snapshot helper used by the checkout worker, with two item rows, five units, and two sellers. It then sends the event payload and envelope timestamp through the private scoring API, checks Sao Paulo month/weekday, minor-unit conversion, line/seller counts, freight ratio, ETA, categorical fallback, the exact model/preprocessor feature order, raw and calibrated score against XGBoost, and SHAP additivity. OOD currency, geography, numeric bounds, missing fields, and post-purchase leakage are rejected without returning scores or SHAP. A mismatched response feature version becomes `UNAVAILABLE/MODEL_VERSION_MISMATCH`.

Source review passed 6/6 checks. `feature_version` now travels from the pinned bundle through score/status responses into the worker contract; Admin exposes it for the configured bundle and each assessment. The test bundle and order-worker fakes are synthetic; they do not write to Commerce or Mongo.

The local gateway health probe returned `NOT_AVAILABLE`. No live order-to-assessment reconciliation was run, and the configured G1 model is `DEVELOPMENT_ONLY`, not an `EVALUATED_V6` release. T37 therefore remains `PARTIAL_V6` / runtime `NOT_VERIFIED` despite the synthetic parity pass.

See [machine-readable audit](t37_audit.json), [audit output](audit_output.txt), [focused pytest output](test_output.txt), [Order/Payment regression output](order_payment_suite_output.txt), and [web build output](frontend_build_output.txt).
