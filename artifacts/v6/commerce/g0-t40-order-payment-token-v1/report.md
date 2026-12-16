# T40 · Order to Payment scoped service tokens

**Status:** `PARTIAL_V6` — source guards and Compose configuration bind Order→Payment calls to short-lived, action-scoped tokens. No tests, build, or Compose/Mongo runtime acceptance were run.

## Implemented

- Order signs HMAC tokens with `iss=sub=order`, `aud=payment`, one route scope, issue/expiry times, and a unique `jti`. Payment rejects malformed/noncanonical encodings, bad signatures, wrong issuer/subject/audience/scope, future or expired timestamps, excessive TTL, and invalid JTI values.
- The maximum token lifetime is 60 seconds. Rotating the pair-specific `COMMERCE_ORDER_PAYMENT_TOKEN_SECRET` rejects all tokens signed with the old key; deploy Order and Payment together during rotation.
- Payment routes require separate scopes: `payment.status.read`, `payment.intent.write`, `payment.refund`, `payment.events.read`, and `payment.webhook_monitor.read`. The provider webhook retains its separate raw-body HMAC validation.
- Compose gives the pair-specific signing secret only to Order and Payment. The shared `COMMERCE_AUTH_INTERNAL_KEY` remains on Catalog, Customer, Order, and Analytics paths that have not been migrated. Existing `.env.commerce` files receive the new random secret from `scripts/configure_commerce.py` when it is missing.

## Remaining work and acceptance

- This is not a full service-mesh token migration. Order→Catalog/Customer/Analytics and Analytics→Customer still use the shared internal key.
- Revocation is pair-wide key rotation; there is no individual `jti` denylist. A captured token may be replayed until its short expiry, while Payment intent and refund operations retain their existing idempotent/order-state checks.
- Route scope allow/deny behavior, expiration, key rotation, checkout/refund/events/monitoring flows, and deployed secret isolation remain `NOT_VERIFIED` until focused regressions and Compose acceptance are recorded. T40 remains `PARTIAL_V6`.

## Later rollout follow-up — 2026-12-17

Later phases completed the source-level migration of registered internal service calls to issuer/audience/scope-bound tokens, added resource/body binding to sensitive calls, and removed `COMMERCE_AUTH_INTERNAL_KEY` from the service configuration. The individual `jti` denylist remains unimplemented; pair-secret rotation revokes outstanding tokens. Deployed token allow/deny, rotation, secret isolation, service ownership and Mongo privilege acceptance remain `NOT_VERIFIED`. See [session credential binding](../g0-t40-session-credential-token-v1/report.md), [risk request binding](../g0-t40-risk-body-token-v1/report.md), and [current T40 security audit](../g0-t40-security-audit-v1/report.md).
