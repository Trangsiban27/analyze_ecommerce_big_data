# G0 · Researcher browser workspace v1

**Status:** `PARTIAL_V6`. A separate research route and navigation are implemented behind a client-side `RESEARCHER` role guard. The API remains the authorization boundary. Type/build checks, role-session runtime, API authorization acceptance, and browser acceptance were not run.

## Implemented

- Added `/research/analytics/:section` for the existing research analytics sections.
- Added a dedicated research navigation shell that links only to research pages and hides the storefront shortcut.
- The route accepts users whose primary role is `RESEARCHER` or whose multi-role session includes `RESEARCHER`; Admin-only sessions are denied.
- Unauthenticated users are redirected to login with the requested route preserved. Other roles receive an access-denied message.
- The prediction demo's return link stays inside the research workspace.
- V6 §5.9 records that the client guard supplements server checks and does not replace `research.read`/`research.run` enforcement.

## Remaining limits

- This client route guard is not an authorization control; every API must continue to enforce permissions and row/data scope.
- Research results are not yet split into protocol-specific namespaces or Mongo-enforced data views. This workspace does not grant extra backend permissions.
- The Commerce auth service must return current role membership for each session. No Researcher-only account/session was provisioned as part of this code change.
- Type/build checks, runtime auth, route/API denial checks, and browser acceptance were not run.

## Changed areas

`web/src/App.tsx`, `web/src/components/RoleGuards.tsx`, `web/src/components/AppShell.tsx`, `web/src/components/PredictionDemoWorkbench.tsx`, and V6 §5.9.
