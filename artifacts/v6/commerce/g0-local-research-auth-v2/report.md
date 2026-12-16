# Standalone Research demo authentication · static source audit

**Status:** `PASS_SOURCE_AUDIT`

- Source contracts passed: 7/7
- Source contracts failed: 0

The standalone API's seeded login remains opt-in and is restricted to development/test. Commerce-integrated login continues to use Customer Service. The local Research login UI no longer contains a seeded password or claims to send a password-reset email.

This is source evidence only. Compose, browser, session, and runtime authentication remain `NOT_VERIFIED`.

See [machine-readable audit](local_research_auth_audit.json).
