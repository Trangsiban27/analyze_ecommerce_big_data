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

- At the original audit, `git diff --check` was pending; later `git show --check 6144c47` passed (see follow-up below).
- Tests, build, runtime, and Compose: not run.

## Later rollout follow-up — 2026-12-17

This report captures an intermediate deployment step. Later phases migrated Catalog's session caller, removed the generic shared-key fallback, and registered the Order, Catalog and Analytics callers with issuer/audience/scope-bound tokens. `COMMERCE_AUTH_INTERNAL_KEY` is no longer present in the service source or Compose configuration. A retrospective `git show --check 6144c47` also passed; tests, build and runtime checks remain unrun. Deployed session allow/deny, expiry/rotation and Mongo behavior remain `NOT_VERIFIED`. See [Catalog session-token migration](../g0-t40-catalog-customer-session-token-v1/report.md) and [current T40 security audit](../g0-t40-security-audit-v1/report.md).
