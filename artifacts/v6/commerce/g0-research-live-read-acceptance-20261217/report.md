# Authenticated Research read acceptance — 2026-12-17

**Result:** `PASS_AUTHENTICATED_APPROVED_OLIST_READ`; the full Research workspace remains `PARTIAL` because expected analysis artifacts are unavailable.

The designated account has `USER + RESEARCHER` roles from the audited grant in [role-grant report](../g0-researcher-role-grant-20261217/report.md). After the user signed in through the Research portal, the workspace showed `MongoDB sẵn sàng`. Under that authenticated session, a read-only request to:

`GET /api/admin/analytics/orders?source=orders&page=1&limit=3`

returned HTTP 200 with `source=orders`, `collection=order_features_orders`, `total_matching=96478`, `total_is_estimate=false`, and 3 records. The returned projection used pseudonymous order references and aggregate order features; no customer ID or direct customer contact field was returned. `risk_score` remained null. No data was changed.

The Research workspace loaded, but the MapReduce page reports no J1–J4/E12 result and the ML/R page reports no E1/E8 V6 artifact pair matching the approved source lineage. These missing analysis artifacts are not misreported as a failed data read or model-quality result; keep the full workspace item `PARTIAL` until its intended experiment/artifact outputs are available and accepted.
