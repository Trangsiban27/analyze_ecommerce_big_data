# G0 · identity-role audit read v1

**Status:** `PARTIAL_V6`. The Admin customer page can load recent role-change audit for one account through a permission-guarded read endpoint. The Customer Mongo principal has `find`/`insert` on the audit collection and no update/remove. Runtime database grants and UI/API acceptance were not checked.

## Implemented

- Added `GET /api/admin/accounts/{account_id}/roles/audit` with the `audit.read` permission and a bounded limit of 1–100 entries.
- Returns only the role audit allowlist: actor, subject, role/action, before/after roles, reason, timestamp, and correlation ID.
- The Customer page loads audit only when an account's role disclosure is opened and refreshes it after a role mutation.
- Added Mongo `find` to the Customer principal's identity-role audit collection grants; existing `insert` remains, with no update/remove actions.
- V6 records the read policy and append-only collection access.

## Remaining limits

- The collection grants in `infra/commerce/users.js` are source configuration; effective Mongo privileges were not verified at runtime.
- The endpoint intentionally returns only the latest bounded rows for a subject. It has no cross-account search or export.
- Tests, build, Compose/Mongo runtime, and browser acceptance were not run.

## Changed areas

`services/customer/main.py`, `infra/commerce/users.js`, `scripts/run_v6_t29_rbac_lifecycle_audit.py`, `web/src/api/commerce.ts`, `web/src/pages/CommerceAdminPages.tsx`, and V6 RBAC status.
