# T40 · Bind payment intent tokens to order and request contents

**Status:** `PARTIAL_V6` — `payment.intent.write` now binds the signed `order_id` to the route and binds the exact canonical JSON intent body by SHA-256. Payment verifies both before creating or reading an intent. Regression, runtime, build, and Compose acceptance were not run.

## Implemented

- Order signs `order_id` and a deterministic digest of `total_minor`, `currency`, and `method`.
- The shared service client sends the canonical bytes covered by the body digest.
- Payment compares the signed `order_id` with the path and the digest with the received body before the handler accesses the database.
- Same-payload retries remain bound to the same intent request; mismatched terms cannot create or reuse an intent.
- OpenAPI and the V6 security notes document the binding.

## Acceptance still required

- Matching path/body are accepted; changing order, amount, currency, or method is denied before database access.
- Same-payload retry preserves existing payment intent idempotency; payment failure, callback replay, and deployed service-token acceptance remain `NOT_VERIFIED`.

## Verification

- `git diff --check`: passed.
- Tests, build, runtime, and Compose: not run.
