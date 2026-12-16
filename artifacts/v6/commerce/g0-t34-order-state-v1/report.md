# T34 · Order and shipment state machine audit

**Result:** `PARTIAL_V6` — focused transition regressions pass; fulfillment runtime acceptance was not run.

The focused regression passed: 3 passed in 0.19s. It verifies an admin transition increments order version/history and writes an audit/outbox event with the same correlation ID; stale or rejected compare-and-set updates return `ORDER_CHANGED` without adding audit rows. Source review passed 5/5 checks.

The fulfillment route allows only `CONFIRMED→SHIPPED`, `SHIPPED→DELIVERED`, and `CONFIRMED→CANCELLATION_PENDING`; invalid current states return 409. Cancel processing waits for refund, restores inventory, and then records `CANCELLED`. The Commerce smoke script covers invalid and repeated ship/deliver/cancel actions, delivery timestamp, refund/inventory recovery, and admin audit fields. Those HTTP scenarios were not run because the local gateway health probe returned `NOT_AVAILABLE`.

T34 remains `NOT_VERIFIED` at runtime until the fulfillment smoke scenarios and audit records are reconciled against a running Commerce stack and MongoDB.

See [machine-readable audit](t34_audit.json), [captured audit output](audit_output.txt), [pytest output](test_output.txt), and [state-transition regressions](../../../services/order/tests/test_state_transition.py).
