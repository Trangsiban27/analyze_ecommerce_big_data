# T40 · Bind risk scoring tokens to the request body

**Status:** `PARTIAL_V6` — `risk.score.run` now signs the SHA-256 digest of the canonical JSON request body. Analytics compares the digest with the received body before model scoring. Regression, runtime, build, and Compose acceptance were not run.

## Implemented

- Order computes a deterministic digest from the submitted scoring payload.
- The shared service client sends the exact canonical JSON bytes whose digest is signed into the token.
- Analytics requires a `body_sha256` resource for `risk.score.run`, hashes the received request body, and rejects a mismatch before invoking the scorer.
- Other risk scopes reject unexpected resource claims; global bundle-status reads remain unbound.
- OpenAPI and the V6 security notes document the request binding.

## Acceptance still required

- Matching token/body is accepted; changing any snapshot field while replaying the token returns 403 before inference.
- Service token scope, expiry, secret rotation, scorer fail-open behavior, and deployed Order↔Analytics acceptance remain `NOT_VERIFIED`.

## Verification

- `git diff --check`: passed.
- Tests, build, runtime, and Compose: not run.
