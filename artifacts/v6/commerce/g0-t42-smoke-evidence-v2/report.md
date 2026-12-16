# T42 smoke evidence harness follow-up

**Date:** 2026-12-16  
**Status:** Harness source updated; T42 runtime acceptance remains `NOT_VERIFIED`.

## Changes

- The checkout smoke harness records the response correlation IDs for creation of the final shipment order, Admin ship/deliver actions, and review submission.
- It reads that order's Admin event and audit timelines, checks the expected order/payment/fulfillment/review events and fulfillment transitions, and verifies their correlation IDs match the traced requests.
- The report's `actual` section also records the delivered state, successful payment ID/status, order and quote currency totals, review ID, and final one-unit inventory count; the harness asserts the values match the server quote and expected flow.
- It writes an atomic `test_report_v6.json` under a unique run-ID directory with `test_id`, `run_id`, commit, environment, timestamps, duration, fixture SHA-256, `expected`, `actual` (including final order state), status, order/receipt/payment IDs, sanitized event/audit metadata, and any failure summary. Reports default to `artifacts/v6/commerce/t42-smoke-runs/` and can be redirected with `--report-dir`.
- The run report states the fixture scope and size as one explicitly selected product, one SKU, and the supplied initial available-unit count. It records a top-level scenario `error_count` (0 on PASS, 1 on failure), clarifies that expected denial/conflict assertions are not errors, and lists the evidence sources expected for final-order reconciliation.
- The fixture digest is reproducible from the included allowlisted `fixture_metadata` (`product_id`, `sku`, currency, price, and initial availability); it identifies the observed one-unit checkout fixture and does not claim a full database snapshot hash.
- The harness requires explicit `--sku` and `--product-id` values and verifies the matching offer starts with exactly one available unit. It no longer selects an arbitrary one-unit product from the catalog; the successful flow consumes the dedicated fixture unit.
- `receipt_id` is recorded as the storefront receipt's `order_id`; the payment service's separate `payment_id` is recorded alongside it.

## Verification and limits

- Python AST parsing and `git diff --check` passed.
- The smoke harness was not run because it creates accounts, checks out orders, changes inventory, invokes payment/refund, and writes reviews in the configured Commerce environment.
- No order, database, or service state was changed by this source-only phase. T42 stays `NOT_VERIFIED` until the harness runs against a dedicated seeded stack and its persisted report is reconciled.
