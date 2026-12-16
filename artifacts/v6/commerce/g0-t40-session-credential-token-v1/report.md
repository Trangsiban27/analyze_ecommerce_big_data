# T40 · Bind session resolver tokens to the forwarded credential

**Status:** `PARTIAL_V6` — Order, Catalog, and Analytics now sign the SHA-256 digest of the user session credential accompanying `customer.session.resolve`. Customer checks the digest before resolving the session. Regression, runtime, build, and Compose acceptance were not run.

## Implemented

- The `customer.session.resolve` scope requires exactly one resource field: `session_token_sha256`.
- Service-token verification rejects missing, unexpected, non-string, non-ASCII, or oversized resource values.
- Order and Catalog hash the token selected from the incoming bearer or cookie credential before forwarding it to Customer.
- Analytics signs the hash of the exact session token it forwards as a bearer credential.
- Customer compares the claim with the incoming bearer or cookie token before `local_principal` reads session state.
- The raw session credential is not included in the service token or logs.
- The Customer OpenAPI contract and V6 security notes document the binding.

## Acceptance still required

- Matching credentials work for Order, Catalog, and Analytics issuers.
- Replaying a service token with a different bearer or cookie credential returns 403 before session lookup.
- Cookie and bearer flows, issuer rotation, and deployed four-service rollout remain `NOT_VERIFIED`.

## Verification

- `git diff --check`: passed.
- Tests, build, runtime, and Compose: not run.
