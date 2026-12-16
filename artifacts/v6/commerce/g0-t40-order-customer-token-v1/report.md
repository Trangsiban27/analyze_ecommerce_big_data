# T40 · Order to Customer scoped service tokens

**Status:** `PARTIAL_V6` — two direct Order→Customer calls now require short-lived audience/action-scoped tokens. The Customer session bridge and other service calls still use the legacy shared key. No regression, build, or Compose runtime acceptance was run.

## Implemented

- Checkout address lookup requires `customer.address.read` for `GET /internal/customers/{customer_id}/addresses/{address_id}`.
- Staff assignment verification requires `customer.staff.read` for `GET /internal/auth/staff/{account_id}`.
- Order issues HMAC tokens with `iss=sub=order`, `aud=customer`, the exact scope, `iat`, `exp` (maximum 60 seconds), and UUID `jti`. Customer rejects wrong audience/scope, malformed or noncanonical encoding, bad signature, expiry, future issue time, excess TTL, and invalid JTI.
- `COMMERCE_ORDER_CUSTOMER_TOKEN_SECRET` is generated/migrated by `configure_commerce.py` and injected only into Order and Customer in Compose. Rotation revokes all outstanding tokens for this pair.
- Payment's existing scope set and pair secret remain unchanged.

## Limits and acceptance still open

- `services/common/commerce.py::principal()` still calls Customer `/internal/auth/session` with `COMMERCE_AUTH_INTERNAL_KEY`; Catalog, Order, and Analytics still need that key. Order→Catalog/Analytics and risk calls are not migrated.
- `customer.address.read` scopes the service to the address endpoint; the token does not carry a customer/address claim. Customer still checks the requested customer/address pair in Mongo, while Order is trusted to supply the authenticated customer's ID.
- Rotation is pair-wide; there is no individual `jti` denylist, so a captured token remains usable until its 60-second expiry. The migrated endpoints are reads; workflow idempotency/state checks remain in place for existing Payment actions.
- Route allow/deny regressions, checkout-address and staff-assignment runtime flows, secret isolation in a running Compose stack, and Mongo/service ownership remain `NOT_VERIFIED`. T40 remains `PARTIAL_V6`.

## Changed areas

Shared HMAC service-token registry and verification; Order call sites; Customer route guards; Compose secret wiring and local secret migration; V6 RBAC/service identity documentation.

## Later rollout follow-up — 2026-12-17

This report predates the session, Catalog, Payment, Analytics and resource-binding token phases. All registered internal service calls now use short-lived issuer/audience/scope-bound tokens; unregistered service calls fail closed, and scoped tokens bind resource or body fields where required. The legacy `COMMERCE_AUTH_INTERNAL_KEY` was removed from source/configuration. Individual `jti` denylisting and deployed token/secret/Mongo acceptance remain open. See [session credential binding](../g0-t40-session-credential-token-v1/report.md), [Catalog session-token migration](../g0-t40-catalog-customer-session-token-v1/report.md), [risk body binding](../g0-t40-risk-body-token-v1/report.md), and [current T40 security audit](../g0-t40-security-audit-v1/report.md).
