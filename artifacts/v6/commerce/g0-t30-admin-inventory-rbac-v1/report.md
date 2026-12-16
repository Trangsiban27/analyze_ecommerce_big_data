# T30 · Admin catalog and inventory management

**Status:** `PARTIAL_V6` — named Admin permissions, product/listing create-edit, inventory adjustment, append-only audit, and a catalog-service collection role are implemented in source. No API regression, frontend build, Mongo privilege runtime check, or Compose acceptance was run.

## Implemented

- `GET /api/admin/products` requires both `catalog.manage` and `inventory.manage` because the response includes current `on_hand`, `reserved`, and `available` quantities for each SKU.
- Admin product options list visible categories and registered sellers. `POST /api/admin/products` validates both references and creates a product, first seller offer, and inventory row in one transaction; the server generates product ID and SKU. It requires `catalog.manage` and `inventory.manage` and appends an audit record with actor, price, stock, reason, and correlation ID.
- `PATCH /api/admin/products/{product_id}` renames a product and synchronizes denormalized catalog listings/offers. It checks the expected current name, increments the catalog revision, and appends an audit record.
- `PATCH /api/admin/products/offers/{sku}` edits price and listing visibility for one seller offer. It checks `expected_price_version`, synchronizes `offers` with `catalog_listings`, and increments the version so existing quotes fail the Order Service price/version check; it also appends an audit record.
- `GET /api/admin/products/{product_id}/audit` requires `catalog.manage`, `inventory.manage`, and `audit.read`, returning at most 50 newest product create/rename and offer update events, including initial stock. Stock adjustments remain in the separately guarded inventory audit.
- `PATCH /api/admin/inventory/{sku}` requires `inventory.manage`, an `expected_on_hand` value, nonzero signed `delta`, and a reason. The transaction rejects stale stock, negative or excessive stock, and any adjustment below the quantity reserved by open orders.
- Successful adjustments update inventory and append an audit record in one Mongo transaction. The record includes actor, correlation ID, SKU, delta, before/after stock, reserved quantity, timestamp, and reason. Mongo grants audit read and insert only; update/delete are absent.
- `GET /api/admin/inventory/{sku}/audit` requires `inventory.manage` and `audit.read`, returning at most the 50 newest immutable adjustment records. The Mongo role has `find` but no update/remove permission on audit documents.
- The Admin products page lazily loads product/offer audit history and shows action-specific changes, actor, timestamp, reason, and correlation ID. The audit collection has a compound product/time index for bounded history queries.
- The Admin products table now displays stock/held/available counts and offers a reasoned adjustment form. Gateway routing includes the new inventory endpoint.
- Catalog service Mongo privileges are defined by a collection-scoped runtime role. The role preserves seed, reservation, facet-build and catalog operations while removing database-wide `readWrite`; the existing Catalog user is migrated to the custom role on Mongo bootstrap.

## Remaining work and acceptance

- The Admin page provides forms to create products, rename products, change an individual seller offer price/visibility, and adjust stock. Catalog revision updates synchronize Redis; if a price-facet manifest for the new revision is not present, the Catalog API computes live category facets.
- Mongo transaction behavior, role migration, denied database actions, frontend behavior, and T30 checkout regressions remain unverified at runtime. T30 remains `PARTIAL_V6`.
- No product prices are changed by this inventory route; checkout reservations continue to validate stock and offer price/version independently.

## Files changed

`services/catalog/main.py`, `services/catalog/catalog_data.py`, `infra/commerce/users.js`, `infra/commerce/gateway.conf`, `web/src/api/commerce.ts`, `web/src/pages/CommerceAdminPages.tsx`, and `spec/De_Cuong_Nghien_Cuu_Olist_V6.md`.
