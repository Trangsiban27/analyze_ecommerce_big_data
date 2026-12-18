# V6 Chapter 2 §2.5 · Full-snapshot MongoDB → Spark aggregation audit

**Status:** `PASS`

Each child collection was expanded and aggregated in its own branch. The item, payment, and canonical review aggregates were independently reduced to one row per `order_id` before separate left joins to the source order ledger. The audit is read-only and made no MongoDB writes.

## Source lineage

- Source run: `f35607e5ab324790989cc982bf8697b0`
- Data version: `1`
- Manifest SHA-256: `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`
- Protocol SHA-256: `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`
- Primary observation end: `2018-09-02T23:59:59`; H=60 days

## Full-snapshot cardinality and child rows

| Measure | Rows |
|---|---:|
| Source orders | 99,441 |
| Distinct source order IDs | 99,441 |
| Valid item rows / manifest CSV rows | 112,650 / 112,650 |
| Valid payment rows / manifest CSV rows | 103,886 / 103,886 |
| Raw review rows / manifest CSV rows | 99,224 / 99,224 |
| Valid review rows by primary cutoff | 98,793 |
| Canonical review rows / distinct orders | 98,245 / 98,245 |
| Rows after left-joining the three aggregates | 99,441 |

## Amount conservation (BRL centavos)

| Amount | Array source | Grouped child rows | Mismatched orders |
|---|---:|---:|---:|
| Item price | 1,359,164,370 | 1,359,164,370 | 0 |
| Freight | 225,190,954 | 225,190,954 | 0 |
| Payment | 1,600,887,212 | 1,600,887,212 | 0 |

The audit deliberately does not assert that payments equal item price plus freight; observed source payment mismatches are retained for quality analysis.

## Empty and null child behavior observed in source

| Array | Empty or null parent arrays | Null parent arrays | Null child slots | Child rows with null key |
|---|---:|---:|---:|---:|
| `items` | 775 | 0 | 0 | 0 |
| `payments` | 1 | 0 | 0 | 0 |
| `reviews` | 768 | 0 | 0 | 0 |

| Left-joined zero counts | Orders |
|---|---:|
| Without items | 775 |
| Without payments | 1 |
| Without canonical review by cutoff | 1,196 |

## Acceptance checks

- `registry_stable_during_read_only_run`: **PASS**
- `orders_have_unique_non_null_order_ids`: **PASS**
- `each_child_row_count_matches_approved_csv_manifest`: **PASS**
- `valid_item_keys_unique_and_positive`: **PASS**
- `valid_payment_keys_unique`: **PASS**
- `each_aggregate_has_at_most_one_row_per_order`: **PASS**
- `array_aggregates_match_independent_child_aggregates`: **PASS**
- `joined_rows_equal_source_orders`: **PASS**
- `joined_order_ids_unique_and_non_null`: **PASS**
- `canonical_review_rows_at_most_one_per_order`: **PASS**
- `empty_and_null_child_arrays_zero_fill_after_left_join`: **PASS**

## Limits

- Null arrays, null array elements, and null child keys are absent in the current approved Mongo snapshot; their behavior remains covered by the separate synthetic T25 fixture.
- Canonical review selection uses the frozen E1 primary observation cutoff and the defined first-valid ordering. Timestamp source attestation remains BLOCKED_REFERENCE.
