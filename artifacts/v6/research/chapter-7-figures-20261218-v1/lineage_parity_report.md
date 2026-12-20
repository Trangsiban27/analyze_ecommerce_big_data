# Chapter 7 — source and evaluation lineage audit

**Status:** `PASS_SHARED_SOURCE_AND_SCORE_PARITY_WITH_DISTINCT_GENERATIONS`  
**Generated:** 2026-12-18T23:18:51+07:00  
**Scope:** read-only artifact comparison; no model retraining and no test suite run.

## Verified facts

- Both recorded E1 runs have identical SHA-256 values for all 9 source CSVs.
- The source-bound evaluation records Olist run `f35607e5ab324790989cc982bf8697b0`, data version `1`, manifest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`.
- E1 test membership parquet is byte-identical across the two runs (`dfdfce6f2b7c717b71444bbd311416b1ce00d8dcdb15253b1380e547fc06f39f`); 128,885 prediction keys (`scenario/model/order_id`) match one-to-one, with labels and thresholds exactly equal.
- Maximum absolute per-order score differences are 2.22e-16 for raw score and 5e-16 for calibrated score (tolerance `1e-12`). E14 and E15 manifests point to the canonical E1 R1 prediction, membership, and protocol hashes.
- Current Chapter 2 repair/feature generation is separately recorded as repair `08901c8f5be346f9825c966a4f36670d` and feature `d1e9ab9c4d4d463ab810c05988f0f04f`. Its output digest is `50d6052cb6823547e12316d4a43d13048616489b32ea192ad5f27b4b2fba04e3`.
- T18 membership-overlap audit covers 25,844 candidate test orders. Recorded overlap is 8,478 (32.80%); adding reconstructed memberships gives 8,750 (33.86%). Human metric-view and decision-influence history remain unknown; overlap alone is not proof that a person saw or acted on a metric.

## Interpretation boundary

The shared raw source hashes and score parity make the retrospective result tables mutually comparable at recorded precision. They do **not** establish that E1 was retrained using the active Chapter 2 feature generation. The historical G0/G1 protocol/run hashes differ between the two E1 records, so the figure keeps the branches distinct. Protocol remains `draft`; test remains `partially_exposed`.

## Inputs

Every input path and SHA-256 is listed in [`lineage_parity_audit.json`](lineage_parity_audit.json).
The derived exposure chart input is [`test_exposure_overlap_summary.csv`](test_exposure_overlap_summary.csv).
