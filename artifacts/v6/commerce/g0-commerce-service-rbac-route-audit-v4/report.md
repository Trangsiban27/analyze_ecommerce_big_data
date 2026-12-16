# Commerce service route RBAC · static source audit

**Status:** `PASS_SOURCE_AUDIT`

**Scope:** AST inventory of Catalog, Customer, Order, and Payment route declarations. No service, MongoDB, or browser was contacted.

- Routes inventoried: 55
- Routes with permission, session-role, or service-token guards: 46
- Explicit public/handler-policy routes: 9
- Unclassified routes: 0
- Sensitive route contracts checked: 30
- Route permissions missing from shared role bundles: 0
- Role-specific permission bundle contracts checked: 4
- Researcher login portal contract checked: 1
- Identity-status fail-closed contracts checked: 3

Admin product/inventory and audit routes, customer role management, Staff assignment/fulfillment, order ownership, and issuer/scope-bound payment and Customer service calls are included in the inventory. Role-specific grants for USER, STAFF, ADMIN, and RESEARCHER are checked for both missing and misplaced permissions. The login contract permits a Researcher-only account to open the shared frontend shell while the Admin page/API guards remain in effect. Identity claims and Staff eligibility now reject missing or unknown USER account status instead of defaulting it to ACTIVE. Public catalog reads, login/registration/demo entrypoints, stateless or optional-session logout, and the signed provider webhook have explicit policy labels.

This is source-level evidence only; T29/T40 runtime identity, gateway, token, and Mongo authorization remain `NOT_VERIFIED`.

See [machine-readable route inventory](commerce_service_rbac_audit.json).
