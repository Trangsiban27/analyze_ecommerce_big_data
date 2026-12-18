# T41 · V3 reference readiness audit

**Result:** `BLOCKED_REFERENCE` — no validated V3 baseline or matching R output is present in the repository; required source approval and calendar evidence are absent.

## Findings

- The checked-in H=60 Commerce reference artifacts are `g0-h60-train-sa-distribution-v1.json`, `g0-h60-train-sa-distribution-v2.json`, and `g0-h60-train-sa-range-v1.json`. Their existing lineage is draft; no V3 reference artifact was found.
- `artifacts/v6/research/g0-development-probe/protocol_manifest.json`, `feature_contract.json`, and `split_manifest.json` do not provide verified source lineage and source-calendar evidence for an E19 V3 release.
- The current registry lookup in `api/app/services/source_manifest_service.py` reads the `olist` pointer from `source_manifest_registry`. Existing inspection recorded `available=false`; the repo does not contain a replacement approval candidate. Source CSVs alone are not an approved manifest.
- `04_ml/run_v6_commerce_reference_distribution.py::build` requires G0 lineage and verified calendar attestation before building the V3 distribution. `02_spark/commerce_batch.py::load_reference_baseline` and `load_drift_approval` require the V3/Sao Paulo reference and approved lineage. T41's legacy-batch check skips the old C4 v1 fixture batch. These guards keep draft or stale outputs from being reported as V3.
- Olist timestamp timezone semantics remain `UNVERIFIED`; the selected Commerce cohort timezone `America/Sao_Paulo` does not establish the source Olist calendar. See [source-calendar compatibility audit](../g0-e19-source-calendar-compatibility-v1/report.md).
- The last recorded T41 batch is `20261215T063021Z-dbf9cf5c`, an E19 v1/simulated fixture. No valid E19 v3 batch manifest, V3 R output, or completion marker was found. See [R output integrity gate](../g0-t41-r-output-integrity-v1/report.md).

## Safe next step

An authorized data owner must identify the intended Olist snapshot and provide authoritative, hash-bound source-calendar evidence. An authorized operator can then create a current source manifest through the controlled ingest path, and an Admin can review/approve that candidate. Only after those inputs exist should the team refresh lineage artifacts, build V3, create an explicit reference approval, run a fresh Spark batch and R pipeline, and verify API/UI provenance.

No manifest was created or approved, no R output was generated, and no V2 artifact was substituted for V3 during this audit. E19 remains `NOT_EVALUABLE_YET`; T41 remains `BLOCKED_REFERENCE`. This read-only audit does not claim live Mongo/cohort reconciliation.
