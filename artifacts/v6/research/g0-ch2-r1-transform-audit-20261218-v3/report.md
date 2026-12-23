# V6 Chapter 2 · Read-only full-snapshot R1 transformation audit

**Status:** `PASS`

This run applied the current deterministic R1 transformation functions to the full approved Mongo raw snapshot through PySpark. It is transformation evidence only: it never calls the Mongo repair publisher, never writes MongoDB, and does not create a deployable or promoted generation.

## Scope and lineage

- Source run: `f35607e5ab324790989cc982bf8697b0`
- Data version: `1`
- Manifest SHA-256: `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`
- Repair code SHA-256: `caae7cf05e261fc688894f1d0e89876b712f04a605336895edf8e0089baf661b`
- Mongo writes attempted: `false`

## Transformed row counts

| Output frame | Rows |
|---|---:|
| `clean_orders` | 99,441 |
| `clean_products` | 32,951 |
| `clean_sellers` | 3,095 |
| `clean_geo_zip` | 19,011 |
| `clean_geo_city` | 6,343 |
| `repair_log_entries` | 16 |

## Checks

- `approved_registry_stable`: **PASS**
- `mongo_and_spark_source_counts_match`: **PASS**
- `order_rows_preserved`: **PASS**
- `unique_non_null_output_keys`: **PASS**
- `r1_repeat_application_identical`: **PASS**
- `all_customer_and_seller_geography_tiers_accounted`: **PASS**
- `review_arrays_retained`: **PASS**

## Crosswalk and affected rows

| Implementation rule | V6 spec rule | Affected rows | Action |
|---|---|---:|---|
| `R1.1` | `V6 R1.1` | 8 | `set_flag` |
| `R1.2` | `V6 R1.2` | 0 | `set_flag` |
| `R1.3` | `V6 R1.2` | 0 | `null_invalid_usable_value_preserve_original` |
| `R1.4` | `V6 R1.2` | 1,359 | `null_invalid_usable_value_preserve_original` |
| `R1.15` | `V6 R1.11` | 6,453 | `derive_brazil_calendar_lateness` |
| `R1.5` | `V6 R1.3` | 547 | `preserve_source_array` |
| `R1.6` | `V6 R1.4` | 1,412 | `set_flag` |
| `R1.7` | `V6 R1.5` | 249 | `set_flag` |
| `R1.8` | `SUPPLEMENTARY_PAYMENT_QA` | 8 | `set_flag` |
| `R1.9` | `V6 R1.6` | 610 | `fill_default` |
| `R1.10` | `V6 R1.12` | 13 | `fill_translation` |
| `R1.11` | `V6 R1.9` | 261,831 | `deduplicate_rows` |
| `R1.12` | `V6 R1.8` | 27 | `drop_out_of_bounds` |
| `R1.13` | `V6 R1.9` | 286 | `robust_zip_median_mad_and_dedup_sensitivity` |
| `R1.14` | `V6 R1.12` | 63,641 | `normalize_city_names_with_fixed_rule` |
| `R1.16` | `V6 R1.10` | 620 | `attach_zip_city_match_tier_and_uncertainty` |

## Quality and geography summary

- Timestamp-issue orders: 1,367; multiple-review orders: 547; shared-review orders: 1,412; payment-mismatch orders: 249.
- Customer geography tiers: `{"CITY_STATE_FALLBACK": 401, "UNRESOLVED": 58, "ZIP_EXACT": 98962, "ZIP_METADATA_CONFLICT_UNRESOLVED": 20}`.
- Seller geography tiers: `{"CITY_STATE_FALLBACK": 45, "ZIP_EXACT": 2954, "ZIP_METADATA_CONFLICT_UNRESOLVED": 96}`.
- ZIP fallback summary: `{"orders_city_fallback": 221, "orders_missing": 279, "orders_state_only_candidate_unapplied": 58, "sellers_city_fallback": 7, "sellers_missing": 7, "sellers_state_only_candidate_unapplied": 0, "total_missing": 286}`.

## Known limitation

- The output frames were not written to MongoDB or promoted to the approved registry.
- The approved clean collections remain the prior generation; this audit does not replace them.
- Olist source timezone attestation remains BLOCKED_REFERENCE; delivery timestamp interpretation is still an assumption.
