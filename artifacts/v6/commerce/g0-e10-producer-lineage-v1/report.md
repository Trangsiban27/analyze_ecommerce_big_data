# G0 · E10 producer lineage v1

**Status:** `PARTIAL_V6`. The E10 pipeline benchmark now binds its inputs and output to the approved raw source, active clean feature run, and repair run. Static source review only; tests, build, MongoDB, Spark benchmark execution, and browser acceptance were not run.

## Implemented

- E10 accepts only `order_features_clean_orders` and resolves the approved Olist raw manifest through the shared G0 preflight.
- The runner requires `stage_status=REPAIRED`, the active registered clean-feature record, the matching repair run, and exact feature row counts.
- Input reads filter on source run, data version, source manifest hash, and feature run ID. The output records the six source-lineage fields plus feature/repair run IDs in both JSON and MongoDB.
- The source context is revalidated before publishing; changed source/derived generations abort publication.
- The producer metadata matches the read gate for `/benchmarks/pipeline`.

## Remaining limits

- The checked-in E10 artifact predates this contract and stays hidden until regenerated from an approved snapshot and active clean-feature run.
- The runner does not hold the registry writer lock for the full benchmark duration. A concurrent change after final validation is still possible; generation metadata prevents the artifact from matching a later active source.
- No approved source, runtime Mongo privileges, benchmark results, test/build, or UI acceptance was verified in this phase.
- Lineage does not establish a protocol-specific namespace or anonymity.

## Changed areas

`benchmarks/e10_pipeline_scale.py`, V6 §5.9, and the E10 read-lineage gate report.
