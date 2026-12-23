# V6 Chapter 2 · Read-only full-snapshot R1 transformation audit

**Status:** `PASS`

This run applied the current deterministic R1 transformation functions to the full approved Mongo raw snapshot through PySpark. It is transformation evidence only: it never calls the Mongo repair publisher, never writes MongoDB, and does not create a deployable or promoted generation.

## Scope and lineage

- Source run: `f35607e5ab324790989cc982bf8697b0`
- Data version: `1`
- Manifest SHA-256: `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`
- Repair code SHA-256: `7edf073f8d5583fb86a04583360730cd36794ee47ad50e1f2fe94ffef6dac7eb`
- Mongo writes attempted: `false`

## Transformed row counts

| Output frame | Rows |
|---|---:|
| `clean_orders` | 99,441 |
| `clean_products` | 32,951 |
| `clean_sellers` | 3,095 |
| `clean_geo_zip` | 19,011 |
| `clean_geo_city` | 6,343 |
| `repair_log_entries` | 15 |

## Checks

- `approved_registry_stable`: **PASS**
- `mongo_and_spark_source_counts_match`: **PASS**
- `order_rows_preserved`: **PASS**
- `unique_non_null_output_keys`: **PASS**
- `r1_repeat_application_identical`: **PASS**
- `all_customer_and_seller_geography_tiers_accounted`: **PASS**
- `review_arrays_retained`: **PASS**

## Known limitation

- The output frames were not written to MongoDB or promoted to the approved registry.
- The approved clean collections remain the prior generation; this audit does not replace them.
- Olist source timezone attestation remains BLOCKED_REFERENCE; delivery timestamp interpretation is still an assumption.
