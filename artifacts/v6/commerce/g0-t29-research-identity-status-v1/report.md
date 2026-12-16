# T29 Research API identity-status guard

**Date:** 2026-12-17  
**Status:** Source guard added; Identity endpoint/session runtime remains `NOT_VERIFIED`.

## Finding

Analytics previously denied the explicit `BLOCKED` account status, but continued to derive permissions if the trusted Identity response omitted `account_status` or returned a value outside the Customer contract. That made a malformed session response fail open at the account-status boundary.

## Change

- The Research API continues to return `403` for `BLOCKED` accounts.
- Any missing or unsupported status now returns `503` before deriving the shared Researcher namespace. Only the exact `ACTIVE` status proceeds to permission checks.
- The T29 source-audit contract now requires this status guard.

## Verification and limits

- Python AST parsing and `git diff --check` passed.
- No tests, audit generator, Identity request, Mongo access, or browser/runtime request was performed.
- Runtime session-status enforcement remains `NOT_VERIFIED` until the Commerce Identity stack is available.
