# V6 Chapter 3 · PySpark queries Q1–Q7

**Status:** `PASS_QUERY_SCOPE` · 7/7 Spark outputs match independent pandas aggregates on the active approved snapshot.

## Results

| Query | Output | Parity | Eligible source rows | Output rows | Spark collect (ms) |
|---|---|---|---:|---:|---:|
| Q1 | `agg_monthly_orders` | PASS | 99,441 eligible rows | 25 groups | 976.89 |
| Q2 | `agg_review_distribution` | PASS | 98,245 eligible rows | 2,350 groups | 399.50 |
| Q3 | `agg_state_risk` | PASS | 99,441 eligible rows | 27 groups | 567.50 |
| Q4 | `agg_delay_score` | PASS | 96,478 eligible rows | 6 groups | 434.92 |
| Q5 | `agg_distance_risk` | PASS | 96,478 eligible rows | 5 groups | 500.96 |
| Q6 | `agg_category_risk` | PASS | 96,478 eligible rows | 52 groups | 435.07 |
| Q7 | `agg_payment_mix` | PASS | 103,886 eligible rows | 5 groups | 561.96 |

## Source and conservation

- Repair run: `08901c8f5be346f9825c966a4f36670d`; feature run: `d1e9ab9c4d4d463ab810c05988f0f04f`; label snapshot: `f35607e5ab324790989cc982bf8697b0:1:08901c8f5be346f9825c966a4f36670d:08c62034c406`.
- Order rows: 99,441; distinct IDs: 99,441; feature rows: 96,478; valid canonical labels in H=60 snapshot: 98,245.
- Child arrays were reduced independently: 112,650 item rows and 103,886 payment rows. LEFT JOINs retain one row per source order.
- Integer minor-unit totals match the existing full-snapshot audit: item price 1,359,164,370, freight 225,190,954, payments 1,600,887,212.
- All reads use the analytics reader. No Mongo collections were written; aggregate results are local CSV evidence.
- This run also exports the approved clean-order feature rows to `artifacts/v6/research/spark-demo-bd09-20261219T094500Z/model_features/order_features_clean_orders.parquet` for the downstream frozen model/R bridge; the file hash and active feature lineage are recorded in `acceptance.json`.

## Definitions and limits

- **Q1 — agg_monthly_orders:** All approved clean source orders by stored purchase month; item value and freight are summed in integer minor units. Empty item arrays remain in order counts and are flagged.
- **Q2 — agg_review_distribution:** Valid canonical first-review labels by purchase month, customer state and 1–5 score; shares use valid canonical labels in that month/state as denominator.
- **Q3 — agg_state_risk:** Per-state late rate uses delivered orders with a binary late flag; low-review rate uses valid canonical H=60 labels. The two denominators are separately reported.
- **Q4 — agg_delay_score:** Delivered feature rows by date-level delay (delivered date minus estimated date): early, on time, 1–7, 8–14, 15+ days late, or missing. Low-review denominator is valid canonical labels per bucket.
- **Q5 — agg_distance_risk:** Delivered feature rows by maximum cleaned ZIP-centroid distance band; reports average distance/freight and low-review rate among valid canonical labels.
- **Q6 — agg_category_risk:** Most-expensive-item category among delivered feature rows; category is retained only with at least 100 distinct valid canonical reviewed orders.
- **Q7 — agg_payment_mix:** Payment child rows are aggregated at order+method before method rollup. Record/value shares use all valid payment records/value as denominator; distinct order counts by method can overlap.

- Monthly buckets use the stored Olist timestamps in the fixed UTC Spark session, without asserting the source timezone. T41 remains `BLOCKED_REFERENCE`.
- Q3–Q6 describe post-order outcomes. They are not feature-as-of inputs or causal claims. Q5 uses cleaned ZIP centroids, not verified route distance.
- Execution used local `local[2]` on one Docker host; runtimes do not establish multi-node scaling or production guarantees.

See `acceptance.json`, `manifest.json` and the seven aggregate CSV files for machine-readable results and hashes.
