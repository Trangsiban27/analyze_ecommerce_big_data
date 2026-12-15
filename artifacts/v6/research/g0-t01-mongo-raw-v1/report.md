# G0 / T01 — MongoDB raw data and indexing audit

**Date:** 2026-12-15 (Asia/Ho_Chi_Minh)
**Evidence:** `LOCAL_DEPLOYMENT_AUDIT`

## Source CSV row counts

The nine source files were scanned with `csv.DictReader`; counts exclude the header.

| File | Rows |
|---|---:|
| `olist_customers_dataset.csv` | 99,441 |
| `olist_geolocation_dataset.csv` | 1,000,163 |
| `olist_order_items_dataset.csv` | 112,650 |
| `olist_order_payments_dataset.csv` | 103,886 |
| `olist_order_reviews_dataset.csv` | 99,224 |
| `olist_orders_dataset.csv` | 99,441 |
| `olist_products_dataset.csv` | 32,951 |
| `olist_sellers_dataset.csv` | 3,095 |
| `product_category_name_translation.csv` | 71 |

## MongoDB reconciliation

| Raw collection / measure | Mongo count | Reconciliation |
|---|---:|---|
| `orders` | 99,441 | Matches orders CSV exactly |
| Embedded `items[]` | 112,650 | Matches items CSV exactly |
| Embedded `payments[]` | 103,886 | Matches payments CSV exactly |
| Embedded `reviews[]` | 99,224 | Matches reviews CSV exactly |
| `products` | 32,951 | Matches products CSV exactly |
| `sellers` | 3,095 | Matches sellers CSV exactly |
| `geolocation_raw` | 1,000,163 | Matches geolocation CSV exactly |
| `geo_zip` | 19,015 | ZIP aggregation; `source_rows` sums to 1,000,163 |

The source relationship audit found zero blank or orphan `order_id` values in item, payment and review CSVs. The five raw collections contain **1,154,665** documents. Counts were read after validator installation and remain unchanged.

## Validators

Five raw collections now use MongoDB `$jsonSchema` with `validationLevel=strict` and `validationAction=error`: `orders`, `products`, `sellers`, `geo_zip` and `geolocation_raw`. A read-only audit before installation matched **1,154,665/1,154,665** existing documents; each collection had zero invalid documents. A malformed insert probe against `orders` was rejected with Mongo validation code **121** and wrote no document.

The schema checks identifier types, nullable source fields, date fields, embedded item/payment/review arrays and GeoJSON coordinate shape. Existing records were not rewritten. The validator accepts an optional string `data_version`; the loader now writes `data_version="1"` on future loads.

## Indexes and execution plans

Existing raw indexes were retained. In particular, `orders` has `timestamps.purchase_1`, `order_status_1`, and item product/seller indexes; `geo_zip` has `location_2dsphere`.

| Query | Winning index / plan | Returned | Keys examined | Documents examined |
|---|---|---:|---:|---:|
| `order_status=delivered`, sort purchase descending, limit 10 | `timestamps.purchase_1`; IXSCAN/FETCH/LIMIT, no blocking SORT | 10 | 37 | 37 |
| `customer.state=SP`, sort purchase descending, limit 10 | `timestamps.purchase_1`; IXSCAN/FETCH/LIMIT, no blocking SORT | 10 | 20 | 20 |

These plans support keeping the current indexes for the audited page-sized workload; no additional compound index was added without evidence of a need.

## Scope

This audit reconciles the preloaded local MongoDB dataset; it did not rerun the full CSV ingestion or replace any collection. The loader now creates new raw collections with the same strict validators before inserting batches, then creates the configured indexes. Its startup log prints only the Mongo endpoint and database, not credentials.
