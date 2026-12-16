# G0 · Experiment results producer lineage v1

**Status:** `PARTIAL_V6`. The production `train_spark.py` path now binds experiment runs to the approved raw manifest, registered raw/clean feature Parquets, and current split file, then writes source/feature/repair lineage to JSON and Mongo result rows. Static source review only; tests, build, MongoDB, model training, and browser acceptance were not run.

## Implemented

- Before production training, the runner resolves the approved source manifest, reads raw and clean feature lineage columns, verifies their hashes/counts against registered feature outputs, and checks split source/feature lineage against those active generations.
- After training, the runner repeats these validations. A changed source, feature run, or split artifact aborts output publication.
- Experiment rows carry the six source-lineage fields, variant-specific `feature_run_id`, and active `repair_run_id`. JSON root metadata records both active feature run IDs, the clean feature ID, repair run, and split artifact hash.
- Mongo persistence without approved lineage is rejected. Append mode refuses to mix historical or mismatched-generation rows.
- Synthetic in-memory overrides remain usable for local development but cannot be written to Mongo; their unbound artifacts will not pass the API read gate.
- The API checks both active raw and clean feature generations for Mongo, JSON, and checkpoint fallback.

## Remaining limits

- Existing `experiment_results` Mongo rows, JSON, and `best.pt` summaries remain hidden until regenerated through the source-bound training path.
- The runner validates source provenance and split membership metadata, but does not establish release approval or independent test-cohort readiness.
- Per-order prediction output is handled in [Prediction artifact lineage v1](../g0-predictions-lineage-v1/report.md); the local Parquet and Mongo collection still contain raw order IDs and labels for restricted research use.
- At the time of this phase, Week 7 E6 still referenced historical experiment output without a generation check.
- No approved source snapshot, runtime Mongo permissions, model training, test/build, or browser acceptance was verified in this phase.

The E6 dependency was later generation-checked by [Week 7 producer lineage v1](../g0-week7-producer-lineage-v1/report.md).

## Changed areas

`04_ml/train_spark.py`, `04_ml/common.py`, the experiment results API, and V6 §5.9.
