# G0 / T02 — product and seller key integrity

**Date:** 2026-12-15 (Asia/Ho_Chi_Minh)
**Evidence:** `LOCAL_DEPLOYMENT_AUDIT`

## Source and MongoDB key audit

| Entity | CSV rows | CSV distinct keys | CSV missing | CSV duplicate rows | Mongo documents | Mongo missing | Mongo duplicate groups |
|---|---:|---:|---:|---:|---:|---:|---:|
| Product / `product_id` | 32,951 | 32,951 | 0 | 0 | 32,951 | 0 | 0 |
| Seller / `seller_id` | 3,095 | 3,095 | 0 | 0 | 3,095 | 0 | 0 |

The loader maps each source key to `_id`; Mongo already enforced uniqueness through `_id_`. T02 adds explicit unique indexes on the business-key fields:

- `products.product_id_unique` on `{product_id: 1}`
- `sellers.seller_id_unique` on `{seller_id: 1}`

Duplicate-key probes against both live collections were rejected with Mongo duplicate-key code **11000**. Counts remained 32,951 products and 3,095 sellers; no source document changed.

## Ingestion behavior

`load_to_mongo.py` now audits product and seller CSV keys before connecting to Mongo or dropping target collections. It logs rows, distinct keys, missing keys and duplicate counts, then stops before replacement if a key is missing or repeated. The Mongo configuration audit checks the existing collections before applying the unique indexes.

## Result

T02 is `PASS_V6` for the current local dataset. Raw validators, full record reconciliation and index execution plans are documented in the [T01 report](../g0-t01-mongo-raw-v1/report.md).
