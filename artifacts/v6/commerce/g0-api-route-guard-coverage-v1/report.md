# API route guard coverage · static source audit

**Status:** `PASS_SOURCE_AUDIT`
**Scope:** AST inventory of FastAPI route declarations in `api/app/routers/`; no service, database, or browser was contacted.

- Routes inventoried: 42
- Routes with declared permission/service-token dependency: 36
- Explicit handler/public policy entries: 6
- Unclassified routes: 0
- Sensitive route contracts checked: 14

Sensitive route contracts include research order listing/detail/export, order explanation, prediction, source-manifest approval/audit, risk scoring/status, and Admin diagnostics. Research detail/export are separately guarded and remain absent from all role permission bundles.

The source audit does not establish live identity, session, MongoDB, or route acceptance. T29/T40 runtime status remains `NOT_VERIFIED`.

See [machine-readable route inventory](route_guard_audit.json).
