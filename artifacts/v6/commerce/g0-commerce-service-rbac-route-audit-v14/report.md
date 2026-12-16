# Commerce service route RBAC · static source audit

**Status:** `PASS_SOURCE_AUDIT`

**Scope:** AST inventory of route declarations in four Commerce service `main.py` files plus the Catalog checkout and Order risk `APIRouter` modules mounted by those services. Effective router prefixes and router-level dependencies are included. No service, MongoDB, or browser was contacted.

- Routes inventoried: 63
- Direct service `main.py` routes: 55
- Routes from mounted Catalog/Order `APIRouter` modules: 8
- Routes with permission, session-role, or service-token guards: 54
- Explicit public/handler-policy routes: 9
- Unclassified routes: 0
- Sensitive route contracts checked: 38
- Route permissions missing from shared role bundles: 0
- Role-specific permission bundle contracts checked: 4
- Researcher login portal contract checked: 1
- T29 auth audit generator additive-role compatibility contracts checked: 1
- Identity-status fail-closed contracts checked: 4
- Researcher portal navigation contracts checked: 1
- Shop portal additive-role navigation contracts checked: 1
- Deployed Commerce storefront full-role-set navigation contracts checked: 1
- Deployed Commerce storefront role-access contracts checked: 1

The inventory includes mounted Catalog checkout/reservation service-token routes and Order risk Admin routes, applying APIRouter prefixes and router-level dependencies. Admin product/inventory and audit routes, customer role management, Staff assignment/fulfillment, order ownership, and issuer/scope-bound payment and Customer service calls are included. Role-specific grants for USER, STAFF, ADMIN, and RESEARCHER are checked for both missing and misplaced permissions. Researcher-only login and an existing Researcher session land inside the Researcher-guarded workspace; role-aware redirects do not send that account into Admin-only routes. Frontend Admin guards, Shop Portal navigation, and the deployed Commerce storefront recognize the complete additive role set just as backend role checks do, while each signed-in role retains a visible session/logout state. Storefront cart/order/profile, purchase, and Staff gates use the same primary-plus-additive role union; signed-in non-customer accounts receive an access notice instead of being sent back through shop login. Identity claims and Staff eligibility reject missing or unknown USER account status instead of defaulting it to ACTIVE. Public catalog reads, login/registration/demo entrypoints, stateless or optional-session logout, and the signed provider webhook have explicit policy labels.

This is source-level evidence only; T29/T40 runtime identity, gateway, token, and Mongo authorization remain `NOT_VERIFIED`.

See [machine-readable route inventory](commerce_service_rbac_audit.json).
