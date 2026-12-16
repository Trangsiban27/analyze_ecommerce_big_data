# T40 · Bind Payment and inventory reservation tokens to orders

**Status:** `PARTIAL_V6` — Payment and Catalog reservation scopes now bind the signed `order_id` to the requested order path or reservation body. Runtime, regression, build, and Compose acceptance were not run.

## Implemented

- Order signs the exact `order_id` into Payment status, intent, refund, and event-read tokens.
- Order signs the exact `order_id` into Catalog reservation create, consume, release, and restore tokens.
- Payment and Catalog path guards compare signed resource claims with their path IDs. Catalog's reservation-create handler compares the claim with the validated body `order_id` before reading or writing inventory.
- Resource claim fields are scope-specific: `order_id` is required only for order-bound scopes; unrelated scopes reject resource claims.
- OpenAPI contracts and the V6 security notes document the binding.

## Limits

- Tokens still have no individual `jti` denylist; pair-secret rotation revokes outstanding tokens, and tokens expire within 60 seconds.
- Cross-order token replay denial, payment/reservation retries, and Compose/runtime acceptance remain `NOT_VERIFIED`.

## Verification

- `git diff --check`: passed.
- Tests, build, runtime, and Compose: not run.
