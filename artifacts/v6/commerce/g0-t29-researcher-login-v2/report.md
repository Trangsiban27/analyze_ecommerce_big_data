# T29 · Researcher portal navigation follow-up v2

**Status:** Source navigation fix complete; session, redirect and browser acceptance remain `NOT_VERIFIED`.

## Finding

The Customer service now allows a `USER + RESEARCHER` account to sign in through the shared Admin/Researcher portal. The frontend then used the portal's generic `/admin/` default, which is protected by `RequireAdmin`; the existing-session link also looked only at the primary role and sent that account to the shop. Both paths prevented the Researcher workspace from opening without an explicit deep link.

## Change

- Login redirect selection now checks both the primary role and additive role list.
- A Researcher-only account defaults to `/admin/research/analytics/ml-r`; Admin accounts keep `/admin/` as their default.
- Redirects into the Research workspace require `RESEARCHER`; redirects into Admin routes require `ADMIN`. Disallowed destinations fall back to the account's permitted workspace.
- The existing-session “Tiếp tục” link uses the same role distinction. Backend `RequireAdmin`, `RequireResearcher`, and API permission checks remain authoritative.

## Verification and limits

- Commerce service RBAC source audit v6 passed: 55 routes inventoried, 0 unclassified, and the Researcher navigation contract passed.
- `git diff --check` and Python AST parsing for the audit script passed.
- No frontend test, typecheck/build, browser, session, or gateway runtime was run.
- T29/T40 runtime authorization and browser acceptance remain `NOT_VERIFIED`.
