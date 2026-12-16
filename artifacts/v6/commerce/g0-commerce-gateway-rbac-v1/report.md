# Commerce gateway RBAC routing · static source audit

**Status:** `PASS_SOURCE_AUDIT`

- NGINX locations inventoried: 38
- Routing/auth contracts passed: 17/17
- Contracts failed: 0

Research analytics uses the Researcher session verifier; Commerce-batch and system diagnostics plus source-manifest review use the Admin verifier. NGINX denies Analytics internal paths. Commerce service prefixes map to the matching backend, whose route-level permission and service-token guards are checked separately.

This is a source review only. NGINX syntax, Compose networking, identity behavior, and browser/runtime authorization remain unverified.

See [machine-readable audit](gateway_rbac_audit.json).
