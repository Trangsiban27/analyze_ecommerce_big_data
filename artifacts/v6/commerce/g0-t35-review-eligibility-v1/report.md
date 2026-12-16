# T35 · Review eligibility audit

**Result:** `PARTIAL_V6` — focused synthetic eligibility/idempotency regressions pass; gateway acceptance was not run.

The focused regression passed: 11 passed in 0.25s. It checks that a non-owner receives 404; non-delivered states receive 409; scores 0, 6, fractional values, and numeric strings are rejected; scores 1 and 5 are accepted; a delivered owner can submit a review; an identical retry returns the original review without a second update/event; and a changed retry returns 409. The saved timestamp is rounded to MongoDB millisecond precision. Source review passed 5/5 checks.

The Commerce smoke script also submits a review after delivery, retries the same body, and checks that a changed score conflicts. The local gateway health probe returned `NOT_AVAILABLE`, so the HTTP/database smoke was not run. The synthetic fixture left no persistent rows.

T35 remains `NOT_VERIFIED` at runtime until review submission, replay, and persisted order/event reconciliation pass against a running Commerce stack.

See [machine-readable audit](t35_audit.json), [captured audit output](audit_output.txt), [pytest output](test_output.txt), and [review regressions](../../../services/order/tests/test_review_eligibility.py).
