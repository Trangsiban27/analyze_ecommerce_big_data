# T40 · Bind Catalog offer tokens to requested SKUs

**Status:** `PARTIAL_V6` — The Catalog `catalog.checkout.offers.read` token now binds a SHA-256 digest of the requested sorted SKU list. Catalog verifies the digest before querying offers or inventory. Regression, runtime, build, and Compose acceptance were not run.

## Implemented

- Order sorts the requested SKU keys and signs their deterministic JSON digest.
- Catalog sorts the validated SKU list and compares its digest with the signed resource claim before database access.
- Offer response fields and storefront request/response contracts are unchanged.
- The Catalog OpenAPI contract and V6 security notes document the binding.

## Acceptance still required

- Matching SKU lists are accepted; a token replayed with a different SKU list returns 403 before Mongo access.
- SKU order permutations yield the same digest; the token remains limited to its original SKU set during its 60-second lifetime.
- Deployed Order↔Catalog secret/runtime acceptance remains `NOT_VERIFIED`.

## Verification

- `git diff --check`: passed.
- Tests, build, runtime, and Compose: not run.
