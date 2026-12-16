# T40 · Security and audit audit

**Result:** `PARTIAL_V6` — focused privacy, webhook, ownership and audit regressions pass; live Compose/Mongo security acceptance remains unverified.

Regression groups passed: auth_fail_closed: 2 passed, 9 deselected, 1 warning in 1.52s; payment_privacy_and_webhooks: 14 passed, 1 warning in 0.15s; order_ownership_and_audit: 19 passed, 1 warning in 0.26s. Sandbox payment and provider webhook schemas reject card number, CVV/CVC and cardholder fields. The rejected-webhook HTTP test verifies that the response and persisted rejection record expose only safe metadata; request-log canaries confirm email, password, bearer token, cookie, card number, body and query values are not logged. Existing webhook checks cover HMAC, the five-minute expiry, duplicate/event-payload conflict and amount/provider mismatch.

Order transition audits are inserted in the same Mongo transaction as the state change and carry actor, action, resource, status transition and correlation metadata. Bootstrap now grants order/payment principals collection-scoped roles: audit and webhook-security collections allow find/insert/index/collection creation, with no update or delete, and existing service users have old roles replaced. The legacy seeded API demo auth no longer has a known default secret/password and is available only in development/test when explicitly enabled with a sufficiently strong signing secret. Customer ownership and Admin access have focused regression/source checks.

The local Commerce gateway health probe returned `NOT_AVAILABLE`. Mongo privilege enforcement, deployed auth/session behavior and full ownership smoke remain unverified; T40 stays `PARTIAL_V6` / runtime `NOT_VERIFIED`.

See [machine-readable audit](t40_audit.json), [audit output](audit_output.txt), grouped pytest logs, and [T40 tests](../../../services/payment/tests/test_security_logging.py).
