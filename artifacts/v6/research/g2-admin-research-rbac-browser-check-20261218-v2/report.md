# Dual-role Admin and Research browser acceptance

**Date:** 2026-12-18 20:56 ICT  
**Environment:** `olist-commerce`, gateway `http://localhost:8088`, isolated in-app browser  
**Result:** `PASS_DUAL_ROLE_ADMIN_AND_RESEARCH_ACCESS`

## Provisioning

The project owner explicitly requested creation of the designated account with both `ADMIN` and `RESEARCHER`. The account was created with its password hashed by the Commerce identity service and both roles assigned in one Mongo transaction. The operation appended two identity role audit records under correlation ID `req-1333b1eb1eb0`; the audit actor is `SYSTEM` because the normal self-service role API intentionally permits only `STAFF` and `RESEARCHER` grants. No generic permission bundle or self-service API capability was widened. The password and password hash are omitted from this artifact.

## Browser acceptance

- The account signed in through the Admin portal and opened `/admin/source-review`; the page showed MongoDB ready and the approved repaired source.
- The Admin customer list showed the new account with roles `ADMIN, RESEARCHER`.
- The role history displayed both grant events and the same correlation ID.
- In the same session, `/admin/research/orders` loaded the Research workspace and rendered **96,478 Olist orders**.

## Scope and limits

This proves that the account can use the Admin and Research UI surfaces and that the Research orders API returns data for the approved shared Olist scope. It does not establish model quality, a released `EVALUATED_V6` bundle, independent test validation, or online Commerce effectiveness. The Research list labels its existing model rows `LEGACY_RUN`.
