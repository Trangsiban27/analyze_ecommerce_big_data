# T33 · Sandbox payment and webhook audit

**Result:** `PARTIAL_V6` — focused synthetic webhook regressions pass; gateway/database acceptance remains unverified.

The focused regression passed: 7 passed in 0.20s. Seven cases cover valid and invalid HMAC, an expired timestamp, successful and failed event application, duplicate delivery, reuse of an event ID with changed payload, amount mismatch, and provider transaction/status mismatch. In-memory fixtures leave no database rows. Source review passed 5/5 checks.

The implementation uses a 300-second timestamp window and HMAC-SHA256 over timestamp plus raw JSON, constant-time signature comparison, a unique provider-event index, canonical payload hashes for duplicate detection, and exact amount/currency/transaction/outcome matching. The order worker consumes reserved stock on payment success and releases it on failure; the existing commerce smoke script checks failure recovery. The local gateway health probe returned `NOT_AVAILABLE`, so the gateway-level smoke test was not run.

The synthetic logic regression is `PASS_SYNTHETIC`; T33 overall remains `PARTIAL_V6` until callback replay and stock/payment state are verified against the running Commerce stack and MongoDB.

See [machine-readable audit](t33_audit.json), [captured audit output](audit_output.txt), [pytest output](test_output.txt), and [webhook regression tests](../../../services/payment/tests/test_webhook.py).
