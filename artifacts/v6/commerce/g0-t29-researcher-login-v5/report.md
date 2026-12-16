# T29 · Shop Portal multi-role navigation follow-up v5

**Status:** Source change complete; browser acceptance remains `NOT_VERIFIED`.

## Finding

The Shop Portal showed an Admin link only when `ADMIN` was the primary role. A `USER + ADMIN` account could therefore miss that link. Researcher workspace navigation was also absent from the Shop Portal, and a user holding both additive roles needs both destinations.

## Change

- Show the Admin link when `ADMIN` appears as the primary role or in the additive role list.
- Show the Researcher workspace link when `RESEARCHER` appears as the primary role or in the additive role list.
- Render the links independently so an account with both roles can reach both workspaces.
- Extend the Commerce service RBAC source audit to verify these Shop Portal role-navigation conditions.

## Verification and limits

- Commerce service RBAC source audit v9 passed: 55 service routes inventoried, 0 unclassified, 0 audit failures; Shop Portal additive-role navigation contract passed.
- `git diff --check` passed.
- Audit script Python AST parsing passed.
- No frontend build, browser, login session, or gateway runtime was run.
- T29/T40 browser and session acceptance remain `NOT_VERIFIED`.

