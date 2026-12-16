# T40 · Order to Customer session scoped token

**Status:** `PARTIAL_V6` — Order session resolution now uses the existing short-lived Order→Customer key with the dedicated `customer.session.resolve` scope. Runtime, regression, build, and Compose acceptance were not run.

## Implemented

- Order identifies itself as `COMMERCE_SERVICE_ID=order`; the shared `principal()` helper then calls Customer `/internal/auth/session` with `iss=sub=order`, `aud=customer`, `scope=customer.session.resolve`, UUID `jti`, and a maximum 60-second TTL.
- Customer accepts session tokens from Order and Analytics with the exact scope, plus the legacy shared key for Catalog's remaining session calls.
- Order no longer receives `COMMERCE_AUTH_INTERNAL_KEY`; its live service calls are scoped. The generic `service_request()` fallback to the shared key was removed and unknown internal services now fail closed.
- Customer OpenAPI and the V6 security notes describe the temporary dual-auth state.

## Limits and rollout

- Customer must be upgraded before Order. Catalog still requires the legacy shared key and its session caller has not migrated.
- The existing Order↔Customer secret is shared across address, staff, and session scopes. Rotating it revokes all outstanding tokens for that pair and requires redeploying both services.
- Session ownership, expiry, secret isolation, and Compose runtime acceptance remain `NOT_VERIFIED`.

## Verification

- `git diff --check`: pending final review.
- Tests, build, runtime, and Compose: not run.
