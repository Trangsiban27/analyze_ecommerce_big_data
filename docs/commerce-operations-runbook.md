# Commerce operations runbook

Run this project as a local sandbox. It does not configure a live payment provider or establish production readiness.

## Start the local Commerce stack

From the repository root, create local credentials and start the services:

```bash
.venv/bin/python scripts/configure_commerce.py
.venv/bin/python scripts/configure_olist_mongo.py
docker compose up -d mongodb
docker compose --env-file .env.commerce -f compose.commerce.yml up -d --build
docker compose --env-file .env.commerce -f compose.commerce.yml --profile tools run --rm seed
```

Image tags are controlled by `.env.commerce`: `APP_VERSION` selects the core Commerce images (default `week1`). The `analytics-api` image follows `APP_VERSION` by default; set optional `COMMERCE_ANALYTICS_API_VERSION` only when using a separately tagged Analytics API image. This override applies only to `analytics-api`, so the other services continue using the core tag. Set it to an Analytics API image tag that has been built locally or is available in the configured registry; otherwise Compose may fail to find the image.

The Commerce Analytics API reads the shared historical Olist database through `analytics_service` with the collection-scoped `olist_analytics_reader` role. It grants `find` and `listIndexes` only on the 36 audited Analytics collections, plus database-level `listCollections` for metadata/existence checks; it has no write actions or data access outside that allowlist. The Admin Mongo Inspector uses the same 36-name allowlist. `configure_olist_mongo.py` writes the external Olist URI as `ANALYTICS_MONGO_URI` in ignored `.env.commerce`; Commerce no longer stores an `ANALYTICS_DB_PASSWORD`. Its separate Mongo bootstrap does not create `analytics_service` in the Commerce Mongo `olist` database. If that legacy user exists, it conditionally calls `dropUser` for only that account; it does not drop a database, volume, collections or documents. The dedicated Olist Mongo retains `analytics_service@olist` with `olist_analytics_reader`. Research remains fail-closed until an approved current Olist source manifest exists; configuring the connection does not approve a manifest.

Both configuration scripts create a dedicated `RESEARCH_PSEUDONYM_SECRET`. Keep it persistent across restarts. The API scopes pseudonymous order references to `RESEARCH_PSEUDONYM_NAMESPACE`, `DATA_VERSION`, and the selected source; bump `DATA_VERSION` when changing the Olist snapshot. Rotating the secret changes references and invalidates existing order-list cursors.

Open `http://127.0.0.1:8088/shop/` for the storefront and `http://127.0.0.1:8088/admin/` for Admin. The gateway binds to loopback. To stop the services while retaining MongoDB data, run:

```bash
docker compose --env-file .env.commerce -f compose.commerce.yml down
```

## Configure a risk bundle

The local example bundle is a technical fixture. Do not describe its assessments as evaluated model results. For a separately reviewed bundle, keep the four bundle files outside the repository and set these values in the ignored `.env.commerce` file:

```dotenv
COMMERCE_RISK_BUNDLE_HOST_DIR=/absolute/path/to/reviewed-bundle
COMMERCE_RISK_BUNDLE_DIR=/app/commerce-risk-bundle
COMMERCE_RISK_BUNDLE_SHA256=<digest-from-artifact_digest>
COMMERCE_RISK_SIMULATED_INPUT=false
```

The Compose bind mount is read-only. The bundle must contain `metadata.json`, `model.json`, `preprocess.json` and `threshold.json`; the configured digest must match all four files. For `EVALUATED_V6`, metadata also needs the protocol manifest hash. Keep `COMMERCE_RISK_SIMULATED_INPUT=true` only for an isolated technical-fixture demo; that setting marks new orders as simulated and those records are excluded from approved drift cohorts.

Apply a bundle or code configuration change by recreating the affected services:

```bash
docker compose --env-file .env.commerce -f compose.commerce.yml up -d --no-deps --build analytics-api order web
```

In Admin, open **Giám sát Commerce** and inspect **Bundle đang cấu hình**. `CONFIGURED` means the bundle hash and metadata loaded successfully. `INVALID` means the configured path, digest or artifacts did not validate. `NOT_CONFIGURED` means no bundle was set. `UNAVAILABLE` means the monitor could not read status from Analytics API. The displayed evidence type and hash identify the loaded bundle; neither is an E17 release pass by itself. Existing risk assessments are immutable historical results and are not rescored by changing the bundle.

## Roll back a bundle change

Restore the previously approved values for `COMMERCE_RISK_BUNDLE_HOST_DIR`, `COMMERCE_RISK_BUNDLE_DIR` and `COMMERCE_RISK_BUNDLE_SHA256` in `.env.commerce`, then recreate Analytics API and the Order service:

```bash
docker compose --env-file .env.commerce -f compose.commerce.yml up -d --no-deps analytics-api order
```

New `OrderPlaced` events use the restored bundle. Previously stored assessments keep their original model ID, evidence type and hash for audit. A bundle rollback does not change order, payment, inventory or assessment records.

## Commerce batch monitoring

Run the PySpark aggregate job and its R summary using the documented [Commerce batch commands](../README.md#pyspark-batch-analytics-cho-commerce). Leave the drift input allowlist and approval reference empty until the source is approved. Simulated inputs are always excluded, and an absent or undersized eligible cohort must remain `NOT_EVALUABLE_YET`.
