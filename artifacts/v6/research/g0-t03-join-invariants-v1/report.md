# G0 / T03 — JOIN cardinality and amount conservation

**Date:** 2026-12-15 (Asia/Ho_Chi_Minh)
**Evidence:** `REVALIDATED_E9_SOURCE_AUDIT`
**Result:** `PASS_V6` for the CSV source preparation path

## Scope

This result covers the source-level order, item, and payment aggregation used by E9. It does not claim that the MongoDB-to-Spark production ETL has passed; that remains T25. The source audit is run `v6-e9-retrospective-h60-r1` and its artifact and pipeline-code hashes still match [the E9 manifest](../e9-retrospective-h60-v1/e9_manifest.json).

## Checks

| Invariant | Observed | Result |
|---|---:|---|
| Source orders preserved through the order-level left joins | 99,441 → 99,441 | PASS |
| Duplicate `(order_id, order_item_id)` source keys | 0 | PASS |
| Duplicate `(order_id, payment_sequential)` source keys | 0 | PASS |
| Orphan item/payment rows | 0 / 0 | PASS |
| Item source price total = joined total | 1,359,164,370 centavos | PASS |
| Item source freight total = joined total | 225,190,954 centavos | PASS |
| Payment source total = joined total | 1,600,887,212 centavos | PASS |

Both child relations contain multiple rows per order (maximum 21 item rows and 29 payment rows), so the audit exercises the one-to-many aggregation case. It aggregates items and payments separately by `order_id` before joining them to the order ledger. Left joins retain the 775 orders without item rows and the 1 order without payment rows; missing relations do not remove or multiply parent orders.

The E9 integrity manifest records `all_order_joins_preserve_cardinality=true` and `money_totals_exactly_conserved=true`. The source join QA and cardinality tables are [source_join_qa.json](../e9-retrospective-h60-v1/source_join_qa.json) and [join_cardinality.csv](../e9-retrospective-h60-v1/join_cardinality.csv); E9's report lists its payment mismatch audit.

Conservation means each source relation's amount sum survives aggregation and join. It does not claim payment totals equal item price plus freight: E9 records source payment mismatches separately and does not rewrite those amounts.

## Result boundary

T03 passes for the audited CSV source join. T25 and full MongoDB/Spark ETL reconciliation remain open, so the overall Spark ETL and JOIN group stays `PARTIAL_V6`.
