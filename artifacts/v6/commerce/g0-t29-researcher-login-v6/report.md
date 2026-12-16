# T29 · Deployed storefront role navigation follow-up v6

**Status:** Source change complete; browser acceptance remains `NOT_VERIFIED`.

## Finding

The deployed Commerce storefront is `web-user/`, served at `/shop/`. The previous navigation fix updated the development Shop Portal in `web/`, but not this storefront. The storefront used only the primary `USER` role to render its signed-in actions, so accounts with another primary role could see guest sign-in controls while already authenticated. It also had no Admin or Researcher workspace links.

## Change

- Build the active role set from both `user.role` and `user.roles`.
- Keep customer cart, order, and profile controls specific to `USER`; retain the Staff delivery link for `STAFF`.
- Add same-origin Admin and Researcher links for accounts with those roles, including additive roles.
- Render authenticated controls and logout for every signed-in account instead of showing guest registration/login actions to non-USER roles.
- Allow the header action controls to wrap when multiple roles expose several workspace links.
- Extend the Commerce service RBAC source audit to cover the deployed storefront.

## Verification and limits

- Commerce service RBAC source audit v10 passed: 55 Commerce routes inventoried, 0 unclassified, 0 audit failures; deployed storefront role-navigation contract passed.
- `git diff --check` passed.
- Audit script Python AST parsing passed.
- No frontend build, browser, login session, gateway runtime, or MongoDB check was run.
- T29/T40 browser and session acceptance remain `NOT_VERIFIED`.

