# T40 · Order to Catalog scoped service tokens

**Status:** `PARTIAL_V6` — Order→Catalog checkout offer reads and inventory reservation transitions now use short-lived audience/action-scoped tokens. Runtime, regression, build, and Compose acceptance were not run.

## Implemented

- `POST /internal/checkout/offers` requires `catalog.checkout.offers.read`.
- `POST /internal/reservations` requires `catalog.inventory.reservation.create`.
- Reservation `consume`, `release`, and `restore` each have a separate route and scope: `catalog.inventory.reservation.consume`, `.release`, and `.restore`.
- Tokens use `iss=sub=order`, `aud=catalog`, UUID `jti`, and a maximum 60-second TTL. A dedicated `COMMERCE_ORDER_CATALOG_TOKEN_SECRET` is provisioned for Order and Catalog; the example environment, config script, Compose config, and OpenAPI contract were updated.
- Reservation state checks and idempotency behavior remain in the shared transition handler.

## Limits and rollout

- Order and Catalog must be configured and restarted together. Old Order callers using the shared key will be rejected by these routes; do not perform a mixed-version rollout.
- Catalog retains `COMMERCE_AUTH_INTERNAL_KEY` for its other internal/session bridge paths. Order retains it for Customer session and Analytics/risk calls that have not migrated.
- Tokens are not individually revoked by `jti`; rotating the pair secret revokes tokens currently in flight. Secret rotation requires redeploying both services.
- Service-token runtime acceptance, route allow/deny regressions, stock/order consistency flows, Compose secret isolation, Mongo authorization, and mixed-version deployment behavior remain `NOT_VERIFIED`.

## Verification

- `git diff --check`: passed.
- Tests, build, runtime, and Compose: not run.

## Later rollout follow-up — 2026-12-17

The unmigrated-call and configuration notes above reflect this early phase. Later phases moved Catalog's Customer session call and the remaining Order/Analytics callers to registered issuer/audience/scope-bound tokens and removed `COMMERCE_AUTH_INTERNAL_KEY` from source and Compose configuration. No unregistered internal service call is accepted. Individual `jti` denylisting and deployed token, secret-rotation, Mongo and mixed-version acceptance remain open. See [Catalog session-token migration](../g0-t40-catalog-customer-session-token-v1/report.md), [session credential binding](../g0-t40-session-credential-token-v1/report.md), and [current T40 security audit](../g0-t40-security-audit-v1/report.md).
