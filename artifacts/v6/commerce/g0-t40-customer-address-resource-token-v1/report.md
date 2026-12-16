# T40 · Bind Order address tokens to customer resources

**Status:** `PARTIAL_V6` — Order's `customer.address.read` token now binds the exact customer and address IDs; Customer rejects path mismatches before database access. Runtime, regression, build, and Compose acceptance were not run.

## Implemented

- Order signs `resource.customer_id` and `resource.address_id` into the short-lived service token used for checkout address lookup.
- The scope-specific Customer guard compares both signed values with the exact route path parameters before invoking the address handler.
- The issuer only permits the resource claim on `customer.address.read`, requires exactly these two non-empty string fields, and rejects resource claims on other scopes.
- Customer still queries Mongo using the same customer/address pair after authorization.

## Limits

- Tokens still have no individual `jti` denylist; pair-secret rotation revokes all outstanding tokens and each token expires within 60 seconds.
- Address path mismatch denial, checkout ownership behavior, and Compose/runtime acceptance remain `NOT_VERIFIED`.

## Verification

- `git diff --check`: passed.
- Tests, build, runtime, and Compose: not run.
