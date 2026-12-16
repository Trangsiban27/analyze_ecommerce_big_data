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

- `git diff --check`: pending final review.
- Tests, build, runtime, and Compose: not run.
