# T29 Admin role visibility

**Date:** 2026-12-16  
**Status:** Source change complete; Admin API/UI runtime remains `NOT_VERIFIED`.

## Change

- The Admin-only customer directory response now joins the identity account's normalized roles for the current page and reports whether the corresponding identity account exists.
- The role-management panel shows current roles before an operator chooses grant or revoke. It disables role changes when the identity account is missing.
- It also disables duplicate grants and revocations of roles the account does not hold, with a short explanation of the current state.
- Successful role changes invalidate both the account's audit history and the customer list so displayed roles refresh immediately.
- The endpoint does not add role data to customer self-profile responses.

## Verification and limits

- Python AST parsing and `git diff --check` passed.
- No tests, build, database query, service request, or browser interaction was run.
- Live role visibility, session revocation, and identity/database behavior remain `NOT_VERIFIED`.
