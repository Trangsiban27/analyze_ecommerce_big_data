# Olist raw-ingest candidate · v1

**Result:** `PASS_CANDIDATE_CREATED` — the authorized local snapshot was ingested to the standalone Olist Mongo and is ready for Admin review. No approval action was performed.

- Source commit: `3d270d601fc20ab5957b2e0cb1301425a293abe3`. Loader run: `f35607e5ab324790989cc982bf8697b0`. Source manifest SHA-256: `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`.
- Target: Compose project/service `project/mongodb`, host `127.0.0.1:27017`, database `olist`; Commerce Mongo was not targeted.
- Source scope/version: `RAW_DATASET` / `1`. The input files are under Git-ignored local `dataset/`, not tracked in the repository. The exact bytes are identified by the hashes below.
- Collections replaced: `orders`, `products`, `sellers`, `geo_zip`, `geolocation_raw`. Output counts: orders 99441, products 32951, sellers 3095, geo_zip 19015, geolocation_raw 1000163. Every collection's count equals the count of documents carrying this run's `source_run_id`.
- The authenticated Admin status API returned HTTP 200: candidate available, stage `RAW_READY`, status `BUILDING`, approval `PENDING_REVIEW`, `reviewable=true`, no integrity error. Candidate remains pending; do not use it as an approved Research source until an Admin reviews the digest.
- E19 remains `NOT_EVALUABLE_YET`; source Olist calendar/timezone is still unverified, so T41 remains `BLOCKED_REFERENCE`.

## Source file identities

- `olist_customers_dataset.csv` — `99,441` rows — SHA-256 `983a422239e1712ded753b3bf9ecf47dc73f144d306029dcfa99e70a226883d2`
- `olist_geolocation_dataset.csv` — `1,000,163` rows — SHA-256 `b514f6fc991b9566aeba02aa5d67e2c3630f034b60a0e05aa0d082a3b66d88d6`
- `olist_order_items_dataset.csv` — `112,650` rows — SHA-256 `0bc4d068c4fe38cbb01bd90e8746e3c613fe7b4baef75fab7b0e329701c3e279`
- `olist_order_payments_dataset.csv` — `103,886` rows — SHA-256 `4f713964f2815dbbaa40b9488268c55aac3627bfce5aa96cf58d1f3616de3cc0`
- `olist_order_reviews_dataset.csv` — `99,224` rows — SHA-256 `012b61c7593e34f51fa614efdf802b9c7056ce6aae5307ddb93236e7cfc797d7`
- `olist_orders_dataset.csv` — `99,441` rows — SHA-256 `8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf`
- `olist_products_dataset.csv` — `32,951` rows — SHA-256 `3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc`
- `olist_sellers_dataset.csv` — `3,095` rows — SHA-256 `1f643d2b950373b85735e7794b20986f528d7a000432e7c6f9bcbb44d0846a0e`
- `product_category_name_translation.csv` — `71` rows — SHA-256 `a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278`

## Verification

- Loader checks passed: product/seller keys have no missing or duplicate values; expected Olist row/item/geolocation counts matched; output collections were fully tagged with this run ID.
- Read-only restricted-reader checks passed for manifest metadata and all five collection lineage counts.
- Read-only Admin current-manifest check passed; no approve/revoke endpoint was called.
- No raw rows were copied into this report. No Commerce database or Commerce test stack was modified by the Olist ingest.
