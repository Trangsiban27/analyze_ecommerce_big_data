# T29 · Researcher route basename follow-up v4

**Status:** Source navigation path corrected; browser acceptance remains `NOT_VERIFIED`.

## Finding

Commerce uses React Router with `basename="/admin"` outside the canonical `/login` page. A link inside `RequireAdmin` that already included `/admin` could be prefixed again by the router and point to `/admin/admin/research/...`.

## Change

- The in-app Researcher link now uses `/research/analytics/ml-r`; React Router adds the Commerce basename once.
- The canonical login page keeps its explicit `/admin/research/...` redirect because it runs without the `/admin` basename.

## Verification and limits

- Commerce service RBAC source audit v8 passed: 55 routes inventoried, 0 unclassified, and the role-aware navigation contract including the basename-relative route passed.
- `git diff --check` passed.
- No frontend build, browser, login session, or gateway runtime was run.
- T29/T40 browser and session acceptance remain `NOT_VERIFIED`.
