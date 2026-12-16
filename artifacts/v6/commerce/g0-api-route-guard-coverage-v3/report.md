# API route guard coverage · static source audit

**Status:** `PASS_SOURCE_AUDIT`

**Scope:** AST inventory of FastAPI route declarations in `api/app/routers/`; no service, database, or browser was contacted.

- Routes inventoried: 42
- Routes with declared permission/service-token dependency: 36
- Explicit handler/public policy entries: 6
- Unclassified routes: 0
- Sensitive route contracts checked: 14
- RBAC permission/scope contracts checked: 6

Researcher receives only `research.read` and `research.run`; Admin, Staff, and User do not receive either permission. Order detail/export remain scope-bound but ungranted to every role. Source approval is Admin-only, and the research scope is the shared `olist-approved` namespace. Sensitive route contracts include order listing/detail/export, explanation, prediction, source-manifest approval/audit, risk scoring/status, and Admin diagnostics.

The source audit does not establish live identity, session, MongoDB, or route acceptance. T29/T40 runtime status remains `NOT_VERIFIED`.

See [machine-readable route inventory](route_guard_audit.json).
