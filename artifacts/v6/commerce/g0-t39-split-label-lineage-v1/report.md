# T39 · Split/label source lineage

**Trạng thái:** `PARTIAL_V6`. G0 now binds its CSV inputs to the active approved Olist manifest, and the legacy split CLI carries feature/source lineage into Parquet, Mongo records, and its summary. Review was source-only; tests, builds, Mongo access, artifact regeneration, and runtime acceptance were not run.

## Implemented

- G0 reads the Olist source registry and matching manifest candidate with MongoDB, requiring `READY`/`APPROVED`, `RAW_DATASET`, an unlocked active pointer, the expected raw output collections, matching run/version/hash, and matching live raw collection counts and membership.
- G0 recomputes the canonical manifest digest and checks the local nine-file CSV hash and logical row counts against the approved manifest. It rereads both CSV fingerprints and registry lineage before publishing output; `--source-run-id` can pin the expected run.
- G0 records nested `source_lineage` in `protocol_manifest.json`, `split_manifest.json`, and `source_coverage_report.json`. Its audit code hash now includes the ingest module whose canonical manifest format it validates.
- The quick `audit_v6.py` label-export command uses the same approval/hash check and stamps source lineage on each Parquet label row and its report.
- G1 copies the approved G0 lineage into its development protocol, run record, and bundle metadata, while keeping the model-specific `data_version` distinct; it refuses to start when the supplied G0 protocol has no source lineage. T13 reproducibility comparison and summary retain this lineage separately from hash fields.
- The `make_splits.py` CLI requires homogeneous `source_run_id`, `data_version`, `source_manifest_sha256`, and `feature_run_id` on feature Parquet inputs, then compares them and their row counts with the approved source and registered raw/clean feature pointers. A raw/clean pair must match the same source manifest. Deterministic hashes cover Parquet files or Spark Parquet directories before and after reading; output rows retain source and feature-run IDs, and `splits_summary.json` records those lineages and input/output hashes. Source verification uses a read-only URI; optional split collection writes use the separate write URI. Existing direct helper callers without provenance remain supported.
- Feature extraction now records a canonical content hash for its Parquet file/directory in the registered feature output. Split generation requires that hash to match the bytes it reads, in addition to the source run, feature run, and row count.
- Updated the V6 spec and README with the binding contract and current approval blocker.

## Remaining limits

- The ingest workflow still leaves the registry `BUILDING` and approval `PENDING_REVIEW`; no approval workflow exists. G0 therefore intentionally cannot produce a new artifact until an authorized process approves the registry and candidate. This phase did not approve or mutate any source record.
- The committed G0 artifact predates this contract and was not regenerated. The new G1 runner rejects it because it has no approved source lineage. Recreate G0 and dependent research artifacts only after a matching approved source exists.
- E1/E8 and most downstream analysis artifacts still bind G0/G1 transitively by protocol hashes rather than recording source lineage fields explicitly. That is a follow-up phase.
- The manifest digest covers source-file metadata/hashes and Mongo output counts; it does not cryptographically hash Mongo document contents or provide an immutable external pin. The current reader gate also has no snapshot lease.
- No tests, builds, Spark/R jobs, Mongo reads/writes, or runtime checks were run in this phase.

## Changed areas

`04_ml/preflight_v6.py`, `04_ml/audit_v6.py`, `04_ml/v6_development_protocol.py`, `04_ml/run_v6_development.py`, `04_ml/run_v6_t13_reproducibility.py`, `04_ml/make_splits.py`, the V6 spec, and README.
