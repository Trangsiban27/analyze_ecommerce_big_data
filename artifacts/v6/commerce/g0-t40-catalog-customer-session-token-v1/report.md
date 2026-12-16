# T40 · Catalog to Customer session scoped token

**Status:** `PARTIAL_V6` — Catalog session resolution now uses an issuer-specific Customer token. The legacy shared internal key has been removed from Commerce runtime configuration and guards. Runtime, regression, build, and Compose acceptance were not run.

## Implemented

- Catalog identifies as `COMMERCE_SERVICE_ID=catalog` and signs `iss=sub=catalog`, `aud=customer`, `scope=customer.session.resolve`, UUID `jti`, and a maximum 60-second TTL.
- Customer accepts only the exact scoped session permission from Order, Catalog, or Analytics issuers.
- A dedicated `COMMERCE_CATALOG_CUSTOMER_TOKEN_SECRET` is provisioned only to Catalog and Customer. The global `COMMERCE_AUTH_INTERNAL_KEY` was removed from Commerce Compose/example configuration and its unused helper was removed.
- The shared `principal()` helper fails closed for unknown service IDs; `service_request()` also fails closed when a service has no registered scope.
- Customer OpenAPI and the V6 security notes were updated.

## Limits and rollout

- Customer and Catalog must be redeployed together. Existing Customer session calls from those services require the issuer-specific secrets.
- Order/Catalog and Order/Customer continue to use their separate pair secrets for checkout actions and session resolution respectively.
- Token expiry, issuer/scope allow-deny behavior, secret isolation, and Compose runtime acceptance remain `NOT_VERIFIED`.

## Verification

- `git diff --check`: passed.
- Tests, build, runtime, and Compose: not run.
