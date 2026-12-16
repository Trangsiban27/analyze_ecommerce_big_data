# T29 · Multi-role frontend guard alignment v3

**Status:** Frontend role-guard alignment complete in source; browser/session acceptance remains `NOT_VERIFIED`.

## Finding

Backend permission evaluation uses the union of valid role claims, while `RequireAdmin` previously accepted only the primary `role` field. A valid additive `ADMIN` role could therefore authorize backend requests but be rejected by the frontend. A Researcher-only account opening an Admin route also saw a generic Customer message rather than a path to its permitted workspace.

## Change

- `RequireAdmin` recognizes `ADMIN` in either the primary role or additive role list, matching backend role checks.
- A Researcher without Admin receives a Researcher-specific message and a direct link to the Research workspace.
- Researcher access and Admin access remain separately gated; an Admin role alone still does not open Research routes.

## Verification and limits

- Commerce service RBAC source audit v7 passed: 55 routes inventoried, 0 unclassified, and the multi-role frontend navigation contract passed.
- `git diff --check` passed.
- No frontend typecheck/build, browser, session, or runtime authorization was run.
- T29/T40 runtime acceptance remains `NOT_VERIFIED`.
