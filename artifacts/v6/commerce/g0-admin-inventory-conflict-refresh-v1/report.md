# Admin inventory stale-write refresh · v1

**Result:** `PASS_BUILD` — after the inventory API rejects a stale write with HTTP 409 (`INVENTORY_CHANGED`), the Admin product query now invalidates so the operator sees current stock before retrying.

- Changed `web/src/pages/CommerceAdminPages.tsx`: `InventoryAdjustmentForm` invalidates `['commerce-products']` on an `ApiRequestError` with status 409. Other error handling and successful mutation behavior are unchanged.
- Verification: `npm --prefix web run build` passed (`tsc -b` and Vite; 2,928 modules transformed).
- Deployment: rebuilt/recreated only Compose service `web` (`olist-commerce-admin:week1`). `gateway` and `web` are running; `GET /admin/catalog` returned HTTP 200 and served `assets/index-BpVORHDu.js`.
- Existing build warning remains: the ECharts chunk is about 1.1 MB, above Vite's 500 kB advisory threshold.
- No browser interaction or database access occurred; Admin UI mutation acceptance remains pending browser-host availability.
