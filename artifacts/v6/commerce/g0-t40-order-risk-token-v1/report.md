# T40 · Order to Analytics risk scoped service tokens

**Status:** `PARTIAL_V6` — Order risk scoring and bundle-status requests now require short-lived audience/action-scoped tokens. Runtime, regression, build, and Compose acceptance were not run.

## Implemented

- `POST /internal/commerce-risk/score` requires `risk.score.run`.
- `GET /internal/commerce-risk/status` requires `risk.bundle.status.read`.
- Tokens use `iss=sub=order`, `aud=risk`, UUID `jti`, and a maximum 60-second TTL. The dedicated `COMMERCE_ORDER_RISK_TOKEN_SECRET` is provisioned only to Order and Analytics API; Compose, API settings, OpenAPI, and configuration docs were updated.
- The shared `COMMERCE_AUTH_INTERNAL_KEY` remains configured for Analytics API→Customer session verification and other unmigrated calls.

## Limits and rollout

- Order and Analytics API must be configured and restarted together. Old Order callers using the shared key will be rejected by these risk routes; do not perform a mixed-version rollout.
- Analytics research session verification and Order's other service calls remain on the shared key.
- Tokens are not individually revoked by `jti`; rotating the pair secret revokes tokens currently in flight. Secret rotation requires redeploying both services.
- Scope allow/deny behavior, expiry, secret isolation, scoring/status flows, and runtime/Compose acceptance remain `NOT_VERIFIED`.

## Verification

- `git diff --check`: passed.
- Tests, build, runtime, and Compose: not run.
