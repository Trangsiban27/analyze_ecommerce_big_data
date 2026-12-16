# T29 RBAC audit generator follow-up

**Date:** 2026-12-17  
**Status:** Audit generator updated for current source; generated audit and runtime acceptance remain `NOT_VERIFIED`.

## Change

- The one-shot T29 role-lifecycle audit generator now writes to a new v2 artifact path rather than the historical v1 output.
- It no longer labels Research API guards or Staff assignment scope as unimplemented. Its source checks now cover role-derived shared Olist scope, the approved view allowlist, Admin assignment permission, and Staff assignment-bound transitions.
- The generated report template distinguishes permission boundaries: `research.order_detail` and `research.export` remain ungranted, and require the shared Olist namespace if later granted. It still separates source review from live identity/Mongo acceptance and keeps overall T29/T40 runtime at `NOT_VERIFIED`.
- The API identity guard now also allows permission evaluation only for exact `account_status=ACTIVE`; `BLOCKED` is denied and missing/unknown status fails closed.

## Verification and limits

- Python AST parsing and `git diff --check` passed.
- The audit generator was not run: it invokes pytest and probes the Commerce gateway. No tests, service requests, database access, or role changes were performed.
- Historical v1 audit artifacts remain unchanged. The v2 audit output will be generated when the project intentionally runs the audit workflow.
