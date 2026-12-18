# E1 retrospective evaluation — repaired Olist lineage

## Run identity and scope

- Evaluation: `v6-e1-retrospective-h60-r1`, horizon `H=60` days.
- Scope: `RETROSPECTIVE_OBSERVATION_PROXY`; this is a retrospective result, not online validation.
- Source run: `f35607e5ab324790989cc982bf8697b0`, manifest digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`.
- Source stage/approval: `REPAIRED` / `APPROVED`.
- Protocol SHA-256: `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`.
- Protocol lock: `draft`; test independence: `partially_exposed`.

## Primary test cohort

| Measure | Count |
| --- | ---: |
| Candidate orders | 25,844 |
| H=60 matured | 13,868 |
| Labeled in `S_A` | 13,558 |
| Low-review positives | 1,377 |
| Positive prevalence | 10.16% |

The primary cohort reports the following ranking and calibration metrics:

| Model | Average precision | ROC AUC | Calibrated Brier score | Precision at top 5% |
| --- | ---: | ---: | ---: | ---: |
| Logistic | 0.1725 | 0.5851 | 0.0953 | 0.2655 |
| Random forest | 0.1826 | 0.5939 | 0.0945 | 0.2861 |
| Spark GBT | 0.1715 | 0.5867 | 0.0935 | 0.2861 |
| XGBoost | 0.1804 | 0.5878 | 0.0934 | 0.2758 |

The constant baseline average precision is `0.1016`, equal to cohort prevalence. These values are descriptive retrospective estimates; the test set is flagged `partially_exposed`, so they are not final confirmatory model-quality evidence.

## Dashboard API acceptance

Using a separate temporary Researcher session, `GET /api/admin/analytics/research/v6` returned HTTP 200, `available=true`, one dashboard item, and five model metric rows. The payload reported `input_hashes_verified=true`, the expected `REPAIRED / APPROVED` source lineage, and the protocol hash above. The temporary session was logged out immediately; the active Admin browser session was not changed.

## Artifacts

- [`evaluation_protocol.json`](./evaluation_protocol.json)
- [`retrospective_run.json`](./results/retrospective_run.json)
- [`test_metrics.csv`](./results/test_metrics.csv)
- [`top_k.csv`](./results/top_k.csv)
- [`cohort_coverage.csv`](./results/cohort_coverage.csv)
- [`paired_cluster_bootstrap.csv`](./results/paired_cluster_bootstrap.csv)

## Limitations

The protocol remains draft, test independence is partially exposed, and source-owner timestamp/timezone attestation remains unresolved (`T41: BLOCKED_REFERENCE`). The cohort is historical and uses the configured observation proxy. The result does not close online gate E19, establish production readiness, or prove that model predictions are sufficiently useful for operational decisions.
