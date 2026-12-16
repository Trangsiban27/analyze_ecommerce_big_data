# T29 sensitive research permission scope guard

**Date:** 2026-12-17  
**Status:** Source guard updated; detail/export remain unavailable to all roles; runtime authorization remains `NOT_VERIFIED`.

## Finding

`research.order_detail` and `research.export` are intentionally absent from every permission bundle, so both routes currently deny all users. The API's shared Olist namespace check previously covered only `research.read` and `research.run`. A future explicit grant to either sensitive permission could therefore pass its role check without also requiring the approved `olist-approved` scope.

## Change

- Added `research.order_detail` and `research.export` to the set of permissions that require the shared Olist namespace.
- Kept both permissions out of all role bundles; adding namespace enforcement does not grant either permission.
- Kept `research.source.approve` outside the research data-scope set. Admins can continue reviewing source manifests with that independent permission and without being assigned `RESEARCHER`.
- Updated the T29 source-audit contract and V6 permission documentation to preserve this boundary.

## Verification and limits

- Python AST parsing and `git diff --check` passed.
- No tests, audit generator, service request, database access, or role mutation was run.
- Order detail and CSV export remain deny-by-default. Runtime API/session/Mongo acceptance remains `NOT_VERIFIED`.
