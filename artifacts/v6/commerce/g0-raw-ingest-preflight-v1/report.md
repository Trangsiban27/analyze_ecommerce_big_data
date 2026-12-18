# Olist raw-ingest preflight · v1

**Status:** `AUTHORIZED_PENDING_RUN` — the user authorized ingest of the current `dataset/` snapshot to create a candidate only; approval remains a separate Admin action.

## Target verification

- The loader target is the standalone Mongo Compose service `project/mongodb`, host-bound to `127.0.0.1:27017`, with Olist volumes `olist_mongo_data` and `olist_mongo_config`.
- The `.env` admin URI was checked without printing its value: loopback host, port 27017, root principal, `authSource=admin`. The loader's database argument is explicitly `olist`.
- A restricted analytics-principal ping and metadata-only `listCollections` succeeded against `olist`. The expected raw collections exist; `source_manifest_registry` and `source_manifests` do not. Admin current-manifest GET returned HTTP 200 with `available=false` and no candidate.
- A root-credential metadata/count preflight found no registry pointer or writer lock and these current target counts: `orders=99,441`, `products=32,951`, `sellers=3,095`, `geo_zip=19,015`, `geolocation_raw=1,000,163`. Counts match the loader's expected source totals.

## Input and mutation scope

- `dataset/` contains the nine loader CSV inputs but is Git-ignored/untracked; the snapshot is local, not checked in. The loader will hash the exact local bytes and row counts before and after ingestion and bind them to the candidate. Do not describe it as a committed dataset snapshot.
- Read-only loader preflight reports `DATA_VERSION=1`; the nine CSV row counts match the expected Olist inputs (orders 99,441; items 112,650; payments 103,886; reviews 99,224; customers 99,441; products 32,951; sellers 3,095; geolocation 1,000,163; category translations 71). Product and seller key audits found zero missing or duplicate keys. The loader will persist the full file hashes in the candidate manifest.
- Full `--replace` run affects only five raw collections: `orders`, `products`, `sellers`, `geo_zip`, and `geolocation_raw`. It creates a `RAW_DATASET` manifest and changes the Olist registry pointer. On success the candidate becomes `READY`/`RAW_READY` with `approval_status=PENDING_REVIEW`; the loader has no approval step.
- The loader replaces these collections in place rather than using an atomic staging swap or backup. If it fails after replacement starts, the registry remains fail-closed and may retain the writer lock; recovery must inspect the run before retrying. The current public Olist CSV inputs are reproducible locally, and no Commerce database is targeted.

No ingest has run and no collection has been changed as of this preflight. The intended next command loads the current local snapshot with `--database olist --replace`; afterward, verify the candidate through the read-only Admin status API and leave it pending review.
