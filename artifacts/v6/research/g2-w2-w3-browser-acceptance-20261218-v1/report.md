# W2/W3 Researcher browser smoke acceptance

**Date:** 2026-12-18 (ICT)

**Environment:** Commerce Compose at `http://localhost:8088`

**Account role:** `RESEARCHER`

**Result:** `PASS_BROWSER_SMOKE` for the observed list and one order-detail path

## W2 — Olist order explorer

- Researcher session opened `/admin/research/orders` successfully; MongoDB readiness showed ready.
- List returned 96,478 matching Olist orders.
- Filters and facets rendered; page size choices were 10, 20, and 50, with numbered page controls.
- Risk labels remained visibly marked `LEGACY_RUN`; this smoke check does not validate release-model ranking parity.

## W3 — Order detail by pseudonymous reference

- Order references in the list opened a Researcher detail route successfully.
- The browser displayed order status, customer delivery area, timeline, items, payment summary, review, and SHAP status.
- The displayed order identifier was the pseudonymous `ord_…` value; the source order ID was not shown in the Researcher UI.
- SHAP correctly displayed “no prediction data” for the inspected order rather than inventing an explanation.
- API detail access is restricted by `research.order_detail`; the Researcher role was granted this permission by explicit user approval.
- Detail references are encrypted, expire after 7 days, and are checked against the currently approved source and data version before lookup.

## Scope and limits

This is a browser smoke acceptance of the Researcher list and one detail path. It does not close release-bundle parity (`G5/T28`), prove W3 parity for every order, or change research validity. Existing `LEGACY_RUN`, protocol `draft`, test `partially_exposed`, and E19 `NOT_EVALUABLE_YET` statuses remain unchanged. E19 remains unevaluable because Olist is a fixed snapshot and new Commerce labels cannot mature to H=60 within the two-week submission window.
