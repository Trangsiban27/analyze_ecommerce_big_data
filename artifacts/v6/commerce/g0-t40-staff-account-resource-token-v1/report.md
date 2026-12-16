# T40 · Bind Staff verification tokens to account IDs

**Status:** `PARTIAL_V6` — Order's `customer.staff.read` token now binds the requested `account_id`; Customer compares the claim with the path before looking up the account. Runtime, regression, build, and Compose acceptance were not run.

## Implemented

- `customer.staff.read` requires exactly one signed resource field: `account_id`.
- Order includes the canonical staff UUID in the resource claim when checking assignment eligibility.
- Customer rejects a token whose account claim does not exactly match `/internal/auth/staff/{account_id}` before database access.
- The Customer OpenAPI contract and V6 security notes document the binding.

## Acceptance still required

- Matching token/account succeeds; a token for account A against account B returns 403 before the handler reads Mongo.
- Missing or malformed resource claims fail closed; unrelated scopes reject resource claims.
- Service-token allow/deny regressions and deployed Order↔Customer secret/runtime acceptance remain `NOT_VERIFIED`.

## Verification

- `git diff --check`: passed.
- Tests, build, runtime, and Compose: not run.
