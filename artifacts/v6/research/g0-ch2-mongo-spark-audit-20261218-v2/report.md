# V6 Chapter 2 · Read-only MongoDB → Spark audit

**Status:** `PASS`

## Scope and safety

Read-only audit of the approved Olist registry/manifest and the five raw Mongo collections using PyMongo and the MongoDB Spark Connector. The runner issues no MongoDB insert, update, delete, DDL, or publish operation. Spark event logging is disabled.

## Source lineage

- Source run: `f35607e5ab324790989cc982bf8697b0`
- Data version: `1`
- Manifest SHA-256: `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`
- Scope/stage/approval: `RAW_DATASET` / `REPAIRED` / `APPROVED`
- Repair run: `e7fb235783874f9baaf44c5084c18d6e`

## Gate results

| Check | Result |
|---|---:|
| `source_manifest_pair_valid` | PASS |
| `approved_ready_source_and_no_writer_lock` | PASS |
| `registry_unchanged_during_audit` | PASS |
| `pymongo_raw_collection_counts_and_lineage` | PASS |
| `spark_raw_collection_counts_and_lineage` | PASS |
| `orders_have_unique_non_null_ids` | PASS |
| `source_child_array_cardinality_matches_csv_manifest` | PASS |
| `child_structs_and_keys_valid` | PASS |
| `separate_catalog_keys_unique` | PASS |
| `amount_conservation` | PASS |
| `non_null_item_payment_amounts` | PASS |

## Raw collection counts

| Collection | Expected | PyMongo total/current | Spark total/current | Result |
|---|---:|---:|---:|---:|
| `orders` | 99,441 | 99,441/99,441 | 99,441/99,441 | PASS |
| `products` | 32,951 | 32,951/32,951 | 32,951/32,951 | PASS |
| `sellers` | 3,095 | 3,095/3,095 | 3,095/3,095 | PASS |
| `geo_zip` | 19,015 | 19,015/19,015 | 19,015/19,015 | PASS |
| `geolocation_raw` | 1,000,163 | 1,000,163/1,000,163 | 1,000,163/1,000,163 | PASS |

## Child-array checks

| Array | CSV rows | Array elements | Non-null structs | Duplicate key groups | Null keys | Result |
|---|---:|---:|---:|---:|---:|---:|
| `items` | 112,650 | 112,650 | 112,650 | 0 | 0 | PASS |
| `payments` | 103,886 | 103,886 | 103,886 | 0 | 0 | PASS |
| `reviews` | 99,224 | 99,224 | 99,224 | 0 | 0 | PASS |

## Amount conservation (BRL centavos)

- Item price: array `1359164370` vs exploded/grouped `1359164370`.
- Freight: array `225190954` vs exploded/grouped `225190954`.
- Payment: array `1600887212` vs exploded/grouped `1600887212`.
- Item price + freight is compared with payment only as an anomaly; it is not a conservation invariant because source payment mismatches are retained.

## Interpretation

This audit validates raw Mongo→Spark read fidelity, registered provenance/counts, child-array shape, child keys, and order-level amount conservation. It does not mutate or repair source data and does not claim that payment totals must equal item price plus freight.
