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

Approval alone does not make Research usable. The live Research workspace continues to fail closed until current, lineage-matched raw feature output is published and a basic read acceptance succeeds. Endpoints that explicitly require `orders_view` additionally need precompute outputs; that is a separate gate.

A static audit found both `02_spark/features.py` and `02_spark/precompute_views.py` only accepted `BUILDING / PENDING_REVIEW`, while the approved pointer is `READY / APPROVED`. The writer claim/publish/release filters now accept only these two paired states:

- `BUILDING / PENDING_REVIEW`
- `READY / APPROVED`

The current source state is preserved across the writer lock. The lock changes the stage to `FEATURE_BUILDING` or `PRECOMPUTE_BUILDING`, so Research remains fail-closed during publication, then restores the original stage and approval after checks pass. The feature writer replaces `olist.order_features_orders` and clears the raw feature/precompute registry pointers while it runs; it does not modify the five raw source collections. The precompute writer replaces `orders_view`, `route_matrix`, `agg_sellers`, and `geo_grid`; it is a separate operation and has not been run.

The raw feature writer ran successfully after code commit `2c996b4`. It replaced stale derived records and wrote Parquet into a run-specific directory. Runtime reconciliation confirmed:

- Feature run: `5f1fc1395b3e43379c122c9a2f958472`
- Source run/digest: `f35607e5ab324790989cc982bf8697b0` / `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`
- Feature rows: `96,478`; collection total equals lineage-matched total and registry row count
- Feature code SHA-256: `1ada2fedfad011009a24cce74f4b48402ffd300530b97521bbc7ba071f9b29d7`
- Parquet SHA-256: `34b2b739fe8c196887d2922e92c6b89a82051e10ad2ae89e06dc2aa92a1a3455`
- Parquet path: `02_spark/output/v6-approved-f35607e5ab324790989cc982bf8697b0/order_features_orders.parquet`
- Final source pointer: `READY / APPROVED`, stage `RAW_READY`, writer lock absent
- Raw collection counts unchanged: `orders=99,441`, `products=32,951`, `sellers=3,095`, `geo_zip=19,015`, `geolocation_raw=1,000,163`
- Precompute pointer remains absent. The first precompute attempt stopped at `NameError: uuid4 is not defined` before its registry claim; post-attempt read confirmed stage `RAW_READY`, approval `APPROVED`, no writer lock, no precompute pointer, and unchanged read model counts (`orders_view=96,470`, `route_matrix=410`, `agg_sellers=2,970`, `geo_grid=1,272`). The missing import was fixed in commit `57e1062`. A second attempt reached `PRECOMPUTE_BUILDING` but stopped before any output writes because three `_stamp_precompute_lineage` calls omitted their context. I restored the exact run lock with a compare-and-set back to `RAW_READY`; post-recovery reads confirmed no writer lock, no precompute pointer, and the same four output counts. Those call sites are fixed in the pending source phase; precompute has not yet completed.

The existing derived feature collection held 96,478 rows before this run; its records were replaced with the approved run’s lineage. If a later writer fails after taking its lock, the registry deliberately remains fail-closed for operator recovery. Do not roll the approved source pointer back to pending.

## Scope decisions

- T41 remains `BLOCKED_REFERENCE` outside this MVP; no timezone is inferred from naïve timestamps.
- E19 remains `NOT_EVALUABLE_YET`.
- The technical MVP accepts the existing `TECHNICAL_FIXTURE` success path and T36 fail-open evidence; a bundle with `EVALUATED_V6` is not required, and no model-quality claim is made.
- Browser host is unavailable in this session. HTTP 200 for Shop/Admin paths and static assets is reachability evidence only, not checkout or Admin UI interaction acceptance.
