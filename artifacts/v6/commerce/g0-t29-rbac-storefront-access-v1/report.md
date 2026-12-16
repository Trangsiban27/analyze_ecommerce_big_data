# T29 · Commerce storefront role-union access gates v1

**Status:** Source change complete; browser acceptance remains `NOT_VERIFIED`.

## Finding

Several customer-side storefront controls still tested only the primary role. A valid signed-in account without primary role `USER` could be sent back through the shop login flow from cart/order or profile routes, and the product page could show a shop-login link even while the account was already signed in. Staff access used a separate inline role-union implementation.

## Change

- Add a shared `hasRole` helper that recognizes the primary role and additive roles.
- Use it for storefront Admin/Researcher/Staff navigation, customer cart/order/profile gates, product purchase eligibility, and the Staff workspace guard.
- Show a customer-access notice with available Admin/Researcher destinations when a signed-in account lacks `USER`; retain shop login only for unauthenticated sessions.
- Distinguish an identity-service error from an unauthenticated session on the product page.
- Extend the source audit to check the helper and all storefront role gates.

## Verification and limits

- Commerce service RBAC source audit v12 passed: 63 mounted routes, 0 unclassified, 38 required guard contracts passed; storefront navigation and role-access contracts passed.
- `git diff --check` passed.
- Audit script Python AST parsing passed.
- No frontend build, browser, login session, gateway runtime, or MongoDB check was run.
- The API remains authoritative for every customer, Staff, Admin, and Researcher operation. T29/T40 runtime and browser acceptance remain `NOT_VERIFIED`.

