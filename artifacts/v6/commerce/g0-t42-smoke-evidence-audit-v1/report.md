# T42 smoke harness evidence audit

**Date:** 2026-12-16  
**Status:** Static source review only; T42 runtime acceptance remains `NOT_VERIFIED`.

## Covered by the current script

`smoke_commerce_checkout.py` exercises customer registration/login, catalog/cart/quote validation, concurrent checkout against the last SKU, idempotent replay, payment success/failure, refund, ownership denial, fulfillment transitions, review submission/replay, and selected audit records. It tracks the winning order ID within the process and checks that the customer sees exactly that order.

## Evidence gaps against §6.2.0 T42

- The script discards most response headers, including the per-request `X-Correlation-Id` values it generates.
- It does not query the Admin order-events endpoint or assert that order/payment events and audit records for the final order share the expected IDs and correlation chain.
- It prints one generic `PASS` line and does not persist a run record containing `test_id`, commit, environment, timestamps, fixture hash, result, and the reconciled order/receipt IDs required by the V6 evidence contract.
- Source presence therefore supports a broad happy-path scenario, but does not provide a reviewable T42 acceptance artifact. Runtime execution and database reconciliation were not performed during this audit.

## Next acceptance work

Enhance the existing smoke harness to capture the receipt/order ID and relevant response correlations, reconcile the Admin event and audit timelines for that same order, and write a structured run report. Then run it against an isolated seeded Commerce stack and retain the resulting report; the runtime result must remain `NOT_VERIFIED` until that evidence exists.

## Verification

- Compared the script source with the T42 scenario and V6 evidence fields in `spec/De_Cuong_Nghien_Cuu_Olist_V6.md`.
- No tests, build, service call, database access, or runtime request was performed.

## Later source follow-up — 2026-12-17

The harness evidence gaps above were addressed in source: it now captures correlation IDs, reconciles the final order's event/audit timelines, and writes an atomic run report with expected/actual fields, fixture scope/size, error count, and receipt/order/payment identifiers. This does not satisfy the audit's runtime acceptance action. The updated harness still must run against an isolated seeded Commerce stack and its persisted report be reconciled; T42 remains `NOT_VERIFIED`. See [T42 evidence harness follow-up](../g0-t42-smoke-evidence-v2/report.md).
