# T40 · Analytics to Customer session scoped token

**Status:** `PARTIAL_V6` — Analytics API now resolves Commerce sessions with a short-lived Customer audience/scope token. Runtime, regression, build, and Compose acceptance were not run.

## Implemented

- Analytics API sends `iss=sub=analytics`, `aud=customer`, `scope=customer.session.resolve`, UUID `jti`, and a maximum 60-second TTL while forwarding the user's existing bearer/cookie session.
- Customer verifies the dedicated `COMMERCE_ANALYTICS_CUSTOMER_TOKEN_SECRET`; the API no longer receives the shared `COMMERCE_AUTH_INTERNAL_KEY`.
- Customer temporarily accepts the legacy shared key on the same session endpoint so Order, Catalog, and other not-yet-migrated callers continue to work.
- Secret provisioning, API settings, Compose, Customer OpenAPI, and the V6 security notes were updated.

## Limits and rollout

- Customer dual-auth remains until all callers of `/internal/auth/session` migrate. The shared key remains in Customer and the other Commerce services.
- Analytics API and Customer must receive the dedicated key together. Rotating it revokes outstanding tokens; redeploy both services.
- Session allow/deny behavior, token expiry, secret isolation, identity outage behavior, and Compose runtime acceptance remain `NOT_VERIFIED`.

## Verification

- At the original audit, `git diff --check` was pending; later `git show --check a18dc15` passed (see follow-up below).
- Tests, build, runtime, and Compose: not run.

## Later rollout follow-up — 2026-12-17

The dual-auth state above was temporary. Subsequent Order and Catalog migrations removed the remaining legacy session callers, and Customer now accepts the registered issuer-specific scoped tokens. The generic shared-key fallback and `COMMERCE_AUTH_INTERNAL_KEY` configuration were removed. A retrospective `git show --check a18dc15` also passed; tests, build and runtime checks remain unrun. Deployed session authorization, expiry/rotation and Mongo acceptance remain `NOT_VERIFIED`. See [Order session-token phase](../g0-t40-order-customer-session-token-v1/report.md), [Catalog session-token migration](../g0-t40-catalog-customer-session-token-v1/report.md), and [current T40 security audit](../g0-t40-security-audit-v1/report.md).
