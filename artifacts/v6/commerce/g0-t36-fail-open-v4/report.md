# T36 · AI fail-open and safe retry audit

**Result:** `PARTIAL_V6` — synthetic fail-open/retry regressions pass; Commerce runtime acceptance remains unverified.

The focused T36 regression passed: 11 passed in 0.29s. The combined Order/Payment regression suite also passed: 46 passed, 1 warning in 0.41s. The T36 cases prove the checkout transaction persists an order and `OrderCreated` while a patched scorer would raise a timeout; scorer timeout, crash, and service errors become `UNAVAILABLE` without score/SHAP values; a transient failure can recover on retry; persistent failure terminates at three attempts with an `UNAVAILABLE` assessment; and duplicate `OrderPlaced` events do not replace a completed assessment. Source review passed 8/8 checks. The fixture hash is `6207f57b1a641654541c0129321c187fc57d0bff02d4be41f9414fff4bf0e346`.

The implementation keeps checkout/order/payment processing and the risk outbox consumer in separate workers. Transient inference failures retry after 2 and 4 seconds; attempt 3 is terminal. The local gateway health probe returned `NOT_AVAILABLE`, so the end-to-end Commerce test with the scorer unavailable was not run. Synthetic tests use in-memory fakes and create no persistent records.

T36 is `PASS_SYNTHETIC` for the tested failure/retry state machine, while overall T36 remains `PARTIAL_V6` / runtime `NOT_VERIFIED` until order, payment, risk assessment, and retry state are reconciled in a running Commerce stack. The current `TECHNICAL_FIXTURE` bundle also does not satisfy evaluated-model release acceptance.

See [machine-readable audit](t36_audit.json), [captured audit output](audit_output.txt), [T36 pytest output](test_output.txt), [combined Order/Payment test output](service_suite_output.txt), and [risk fail-open regressions](../../../services/order/tests/test_risk_fail_open.py).
