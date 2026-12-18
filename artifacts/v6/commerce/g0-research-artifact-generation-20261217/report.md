# Approved Olist G0/G1/E1/E8 regeneration — 2026-12-17

**Result:** `PASS_LINEAGE_AND_HASHES`; authenticated Research dashboard now shows the generated E1/E8 pair. Research function 13 remains `PARTIAL` until repair/clean-feature and E12/J1–J4 outputs are available.

## Source and protocol

- Approved source run: `f35607e5ab324790989cc982bf8697b0`
- Manifest SHA-256: `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`
- Data version: `1`; scope: `RAW_DATASET`; source stage: `RAW_READY`.
- G0 development artifacts and G1 development-only training outputs were regenerated from the approved snapshot. G1 explicitly records `test_metrics_computed=false` and `serving_parity_status=NOT_EVALUATED`.
- E1 run: `v6-e1-retrospective-h60-r1`; E1 protocol SHA-256: `3a42218c3fe463ea546ba9d9964d6c6ede576f0aa0ef282c55550170276d8b29`.
- E8 references the same E1 run and protocol SHA. Its XGBoost score-parity flag is recorded as true for this retrospective run.
- Formal protocol lock: `draft`; test independence: `partially_exposed`; source timezone and snapshot completion: unverified.

## Verification

- G0, G1, E1 and E8 source-lineage objects were checked against the exact approved run ID and digest above.
- SHA-256 values for the G0/G1/E1/E8 manifest-listed artifacts were recomputed and matched before copying into the versioned repository directories.
- The Researcher dashboard at `/admin/research/analytics/ml-r` loaded the pair and showed `MEASURED_RETROSPECTIVE`, `RETROSPECTIVE_OBSERVATION_PROXY`, `partially_exposed`, `draft`, and “Hash đầu vào: đã khớp manifest”. The UI also displayed its warning that this is retrospective and not an independent or Commerce prediction-quality evaluation.
- The R tables below the V6 panel remain explicitly labeled legacy and are not used as V6 evidence.

## Versioned artifacts

- [G0 development H=60](../../research/g0-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v2/)
- [G1 development H=60](../../research/g1-development-h60-approved-f35607e5ab324790989cc982bf8697b0-v2/)
- [E1 retrospective H=60](../../research/e1-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2/)
- [E8 retrospective H=60](../../research/e8-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2/)

The older probe directories and historical E1/E8 runs were not overwritten.

## Remaining work

The current approved source is `READY / APPROVED / RAW_READY`. E12’s lineage gate requires `REPAIRED`, a registered clean-feature run, and an active repair run. `02_spark/repair.py` exists, but it only accepts a `BUILDING / RAW_READY` registry, while the live source is `READY / APPROVED / RAW_READY`. Its publish step sets the registry to `PENDING_REVIEW` but leaves the source-manifest approval status unchanged, which would fail the current review contract. It overwrites the clean derived collections and removes clean-feature/precompute pointers while publishing; raw Olist collections stay unchanged, but Research reads fail closed during the transition. No repair was run and no shared Mongo documents or collections were modified.

The Analytics API Mongo principal is `olist_analytics_reader`; the source-review principal is `source_manifest_approver`. Neither has the write role required for repair/feature outputs. The next phase needs a corrected repair publisher with backup/rollback and a least-privilege repair writer principal. After publication, an Admin review must approve the repaired candidate before Research is re-enabled. Then run J1–J4/E12 and verify the authenticated Research views.

Do not interpret the retrospective E1/E8 metrics as independent test results, online performance, causality, or a quality claim for new Commerce orders.
