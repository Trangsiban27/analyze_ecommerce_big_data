# T39 · Explicit Research source binding

**Status:** `PARTIAL_V6` — explicit source requests now fail closed when unsupported or unavailable. Source-manifest verification and consistent automatic source selection remain open. This phase was reviewed from source only; no tests or runtime acceptance were run.

## Implemented

- Feature collection selection accepts `orders`, `clean_orders`/`repaired`, and `orders_view`. An explicit unsupported or missing collection returns HTTP 400 instead of silently reading `order_features_orders`; CSV export validates before starting the streaming response.
- Raw collection selection follows the explicit source. `orders_view` is paired only when all rows report one supported `source_collection` (`orders` or `clean_orders`); missing, mixed, or unsupported lineage is rejected.
- Spark SQL aggregate selection rejects an explicit source that is not present in its available source set. `repaired` is normalized to `clean_orders`.
- `auto` retains its existing source priority and fallback for compatibility.

## Limits and acceptance still open

- The `auto` feature and raw resolvers still select independently; they can resolve different source collections when both raw and derived collections exist. The current preference order was deliberately preserved in this phase.
- `source_collection` consistency is not a substitute for a signed/approved `source_manifest`, pinned data hash, or field allowlist. No manifest/hash is verified here, and source version defaults still need an operationally governed update process.
- No API regression suite, frontend build, or live Mongo/Compose request was run. T39 remains `PARTIAL_V6`; source-provenance acceptance is `NOT_VERIFIED`.

## Changed areas

Central Olist collection resolvers; Spark SQL source validation and HTTP error mapping; V6 Research RBAC/source scope documentation.
