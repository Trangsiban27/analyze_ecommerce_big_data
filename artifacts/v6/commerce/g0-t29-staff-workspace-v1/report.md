# T29 / T38 · Staff fulfillment workspace

**Status:** `PARTIAL_V6` — a Staff browser workspace is implemented in source. No frontend build, browser acceptance, Staff API authorization regression, or Compose/runtime check was run for this phase.

## Implemented

- Added `/shop/staff` with a paginated queue containing only orders assigned to the signed-in Staff account, plus a detail route at `/shop/staff/{order_id}`.
- The workspace checks the account's role set, including multi-role `USER` + `STAFF` accounts. The API remains authoritative: list, detail, risk summary, and fulfillment mutations still require the server-side permission and active assignment checks.
- Detail shows only the Staff API projection: recipient contact, delivery address/instructions, item SKU/name/quantity, status, delivery deadline, and assignment expiry. It does not display customer profile IDs, prices, payment data, order history, risk score, or SHAP values.
- Added the allowlisted risk status/reason summary and ship/deliver actions. Deliver returns the Staff projection, revokes the assignment on the server, then returns the user to the active assignment queue.
- Added a visible `Giao hàng` entry for accounts whose role set contains `STAFF`; accounts without the role see an access-denied message if they open the Staff route directly.

## Acceptance still needed

- Build both web workspaces and exercise `/shop/staff` in a browser with USER-only, USER+STAFF, expired/revoked assignment, and active assignment sessions.
- Verify page navigation, role-revocation behavior, shipment actions and denial after reassignment against a running Commerce stack.
- A primary ADMIN-only account with STAFF but without USER cannot authenticate through the shop portal; the current operational Staff account flow assumes a USER account granted the STAFF role.
- T29/T38 runtime authorization and Compose acceptance remain `NOT_VERIFIED`.

## Files changed

`web-user/src/StaffPages.tsx`, `web-user/src/main.tsx`, and `spec/De_Cuong_Nghien_Cuu_Olist_V6.md`.
