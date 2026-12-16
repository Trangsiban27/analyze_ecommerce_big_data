# T40 · Bind reservation tokens to order item contents

**Status:** `PARTIAL_V6` — Catalog reservation-create tokens bind the signed `order_id` and SHA-256 digest of the canonical item list. Catalog compares both claims with the validated request before database access. Regression, runtime, build, and Compose acceptance were not run.

## Implemented

- `service_resource_digest` hashes deterministic JSON using sorted object keys and compact separators.
- Order sorts reservation lines by SKU and signs their digest with `order_id`.
- Catalog normalizes validated item models, sorts by SKU, and rejects a digest or order mismatch before database access.
- The item digest covers SKU, quantity, price, and price version; the reservation request and response contracts are unchanged.
- The Catalog OpenAPI description and V6 security section document the binding.

## Acceptance still required

- Matching order and items are accepted; changing order, SKU, quantity, price, or price version is denied before Mongo access.
- Item-order permutations produce the same canonical digest.
- Reservation idempotency, concurrency, and deployed Order↔Catalog secret/runtime acceptance remain `NOT_VERIFIED`.

## Verification

- `git diff --check`: passed.
- Tests, build, runtime, and Compose: not run.
