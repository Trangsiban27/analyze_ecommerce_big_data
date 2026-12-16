# G0 · Admin role assignment UI v1

**Status:** `PARTIAL_V6`. Admin can grant or revoke `STAFF` and `RESEARCHER` from the Customer list using the existing identity-role endpoint. The endpoint remains the authorization and audit boundary. Type/build checks, runtime auth, audit persistence, and browser acceptance were not run.

## Implemented

- Added a per-account role form to each Admin customer row; only `STAFF` and `RESEARCHER` can be selected.
- Requires a reason of 8–500 characters and reports the API result.
- Calls `POST /api/admin/accounts/{account_id}/roles`; existing backend policy checks `identity.roles.manage`, prevents self-change, records the role audit transactionally, and revokes sessions when roles change.
- The UI informs the operator when sessions were revoked so the subject can sign in again with the updated role set.
- Updated V6 §5.9 to connect the role lifecycle to the Researcher workspace.

## Remaining limits

- The role guard in the browser is supplementary; API permission checks remain authoritative.
- Customer list currently supplies account IDs for these controls. The UI does not provide an independent directory for accounts without a customer profile.
- Whether current Commerce auth responses return the updated role set after re-login, and the lifecycle endpoint's transaction/audit behavior, were not runtime-verified.
- Tests, build, and browser acceptance were not run.

## Changed areas

`web/src/api/commerce.ts`, `web/src/pages/CommerceAdminPages.tsx`, and V6 §5.9.
