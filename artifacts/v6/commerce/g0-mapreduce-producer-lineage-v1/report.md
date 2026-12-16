# G0 · MapReduce producer lineage v1

**Status:** `PARTIAL_V6`. The MapReduce runner now binds E12 outputs to an approved raw manifest, the active repair run, and the registered clean-feature run. Static source review only; tests, build, MongoDB, Spark/MapReduce execution, and browser acceptance were not run.

## Implemented

- The runner resolves the approved source using the shared G0 manifest preflight, then requires `stage_status=REPAIRED`, the registered clean feature record, active repair ID, and matching feature/repair collection counts.
- Mongo inputs are filtered to the active raw run/version; derived feature rows also require the matching source manifest hash and `feature_run_id`. `clean_orders` and `geolocation_raw` counts are checked against the active registry.
- Spark parity and benchmark inputs are materialized from those same filtered rows. The runner no longer uses an unfiltered direct Mongo read for Spark parity.
- The source and derived-run context is revalidated before publication. A changed context aborts publication.
- JSON payload metadata and every Mongo result/benchmark document carry the six source-lineage fields plus `feature_run_id` and `repair_run_id`.
- `/mapreduce/results` now requires those same source, feature, and repair identities and keys its cache by the active generation.

## Remaining limits

- Existing artifacts remain hidden until the runner is executed against an approved snapshot and registered derived outputs.
- A source can change in the small interval between final preflight and file or Mongo writes; lineage keeps such an artifact from matching a later active source, but this runner does not hold a writer lock for its full duration.
- MongoDB credentials, approved source readiness, generated artifact contents, E12 parity/performance, test/build, and browser acceptance were not verified in this phase.
- Lineage identifies data generations; it does not grant a protocol namespace or establish anonymity for aggregate geography/category results.

## Changed areas

`mapreduce/benchmark.py`, the MapReduce API route/service/projections, and V6 §5.9.
