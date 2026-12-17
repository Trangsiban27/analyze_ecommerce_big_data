# Olist source approval · 2026-12-17

## Result

The exact Olist raw snapshot the user authorized is approved for the shared `olist-approved` Research scope.

- Run: `f35607e5ab324790989cc982bf8697b0`
- Scope: `RAW_DATASET`
- Stage: `RAW_READY`
- SHA-256: `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`
- Registry and manifest: `READY / APPROVED`
- Integrity: digest matched the pre-approval candidate; no integrity error
- Audit: Admin audit contains `SOURCE_MANIFEST_APPROVAL` / `APPROVE` for this run and digest

Approval followed the protected Admin source-review API after checking the exact run and digest. No Researcher account or role was created or granted.

## Research feature gate

Approval alone does not make Research usable. The current raw feature and precompute outputs are published with matching lineage. Live Research read acceptance remains blocked because there are no accounts with role `RESEARCHER`; the user will designate an existing account. No role was granted.

A static audit found both `02_spark/features.py` and `02_spark/precompute_views.py` only accepted `BUILDING / PENDING_REVIEW`, while the approved pointer is `READY / APPROVED`. The writer claim/publish/release filters now accept only these two paired states:

- `BUILDING / PENDING_REVIEW`
- `READY / APPROVED`

The current source state is preserved across each writer lock. The lock changes the stage to `FEATURE_BUILDING` or `PRECOMPUTE_BUILDING`, so Research remains fail-closed during publication, then restores the original stage and approval after checks pass. The feature writer replaces `olist.order_features_orders` and clears the raw feature/precompute registry pointers while it runs; it does not modify the five raw source collections. The precompute writer replaces the derived `orders_view`, `route_matrix`, `agg_sellers`, and `geo_grid` collections. Neither pipeline changes raw Olist data.

The raw feature writer ran successfully after code commit `2c996b4`. It replaced stale derived records and wrote Parquet into a run-specific directory. Runtime reconciliation confirmed:

- Feature run: `5f1fc1395b3e43379c122c9a2f958472`
- Source run/digest: `f35607e5ab324790989cc982bf8697b0` / `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`
- Feature rows: `96,478`; collection total equals lineage-matched total and registry row count
- Feature code SHA-256: `1ada2fedfad011009a24cce74f4b48402ffd300530b97521bbc7ba071f9b29d7`
- Parquet SHA-256: `34b2b739fe8c196887d2922e92c6b89a82051e10ad2ae89e06dc2aa92a1a3455`
- Parquet path: `02_spark/output/v6-approved-f35607e5ab324790989cc982bf8697b0/order_features_orders.parquet`
- Final source pointer: `READY / APPROVED`, stage `RAW_READY`, writer lock absent
- Raw collection counts unchanged: `orders=99,441`, `products=32,951`, `sellers=3,095`, `geo_zip=19,015`, `geolocation_raw=1,000,163`
- Precompute run: `18877af36bd646218b36e6e12bdf0046`; code SHA-256: `a8a745f15d3ed6e8c9e53904c177e9234e770088d9e7566421ffab7065f7b148`
- Precompute variant: `raw`; source run and feature run match the approved candidate and feature output
- Counts and registry expectations: `orders_view=96,478`, `route_matrix=410`, `agg_sellers=2,970`, `geo_grid=1,277`; every row in every output matched the source, manifest digest, and feature run
- Model scoring was deliberately disabled because there is no `EVALUATED_V6` release; verification found zero numeric `risk_score` rows in `orders_view`
- Final source pointer: `READY / APPROVED`, stage `RAW_READY`, writer lock absent; precompute pointer is now published
- Raw collection counts remain unchanged: `orders=99,441`, `products=32,951`, `sellers=3,095`, `geo_zip=19,015`, `geolocation_raw=1,000,163`

Precompute attempt history: the first attempt stopped before claiming the registry because `uuid4` was not imported. The second attempt claimed the registry but stopped before output writes because three `_stamp_precompute_lineage` calls omitted `context`; I restored that exact lock with a compare-and-set and verified counts unchanged. Fixes were committed in `57e1062` and `323d560`; the subsequent run completed successfully.

The existing derived feature collection held 96,478 rows before this run; its records were replaced with the approved run’s lineage. If a later writer fails after taking its lock, the registry deliberately remains fail-closed for operator recovery. Do not roll the approved source pointer back to pending.

## Scope decisions

- T41 remains `BLOCKED_REFERENCE` outside this MVP; no timezone is inferred from naïve timestamps.
- E19 remains `NOT_EVALUABLE_YET`.
- The technical MVP accepts the existing `TECHNICAL_FIXTURE` success path and T36 fail-open evidence; a bundle with `EVALUATED_V6` is not required, and no model-quality claim is made.
- Browser host is unavailable in this session. HTTP 200 for Shop/Admin paths and static assets is reachability evidence only, not checkout or Admin UI interaction acceptance.
