# Chapter 7 — retrospective result figures

**Status:** `FIGURES_GENERATED_WITH_SOURCE_PARITY`
**Updated:** 2026-12-18 23:21 ICT
**Scope:** plots and read-only audits from checked-in CSV/model artifacts. No model was retrained and no test suite was run. The local SHAP illustration performs one deterministic inference on a development validation row; it reads no test rows.

## Source and consistency

- E1 predictions come from the Chapter 4 R export, filtered to `split=test`, `target=Y_main`, `variant=A_core`. There are 13,558 labeled orders and 1,377 low-rating positives per model.
- The four model AP values recomputed for the PR curve match canonical E1 `test_metrics.csv`; maximum absolute difference is `2.22e-16`.
- Top-K, reliability bins and confusion counts are read from canonical E1 result CSVs. The confusion thresholds are those recorded by E1 calibration.
- E3 grouped SHAP reference uses development data in raw-margin log-odds. The E3 grouped ablation uses retrospective H=60 test and remains `partially_exposed`.
- E10 reports median elapsed seconds across three recorded repetitions per engine/scale. E12 plots the recorded mean cell times by scale and worker count; it is local single-host timing. Parity is established at ×1 only.
- E14 paired contrasts and 95% intervals come from the recorded customer/review-cluster bootstrap. E15 applies the same H=60 XGBoost score to different horizon cohorts and is labeled sensitivity-only.
- E1 cohort-flow counts are disjoint and reconcile: 25,844 candidates = 13,868 matured + 11,976 right-censored; 13,868 matured = 13,558 labeled + 310 not in `S_A`; labeled outcomes = 1,377 low + 12,181 other ratings.
- A lineage audit compared E1 R1 with the source-bound E1 record used by the Chapter 4 R bundle. All nine source CSV digests and the test-membership file are identical; all 128,885 `(scenario, model, order_id)` prediction rows match, labels and thresholds exactly match, and maximum absolute score differences are `2.22e-16` raw / `5.00e-16` calibrated. E14/E15 manifests reference E1 R1 inputs. Historical G0/G1 protocol and run digests differ, so both evaluation records remain distinct in the report.
- Current Chapter 2 repair `08901c8f…` and feature run `d1e9ab9c…` are a separate active data generation. The audit does not claim E1 was refit on that active feature output.
- T18 found 8,478/25,844 candidate test IDs in recorded legacy memberships and 8,750/25,844 after adding reconstructed memberships. Human metric-view and decision-influence history remain unknown; membership overlap is not proof that a person viewed or acted on a metric.
- The single-order TreeSHAP example selects the minimum hashed order ID among H=60 `val_tune` `S_A` records with logged predictions, without selecting on outcome or score. It uses 35 A_core features grouped into eight concepts; additivity error is `8.94e-8` and model probability exactly matches the logged validation score. It is development-only and does not characterize a population.

## Generated figures

| Figure | File | Interpretation boundary |
|---|---|---|
| 7.1 Precision–Recall | [fig7_1_precision_recall.png](fig7_1_precision_recall.png) | Four fitted models; retrospective H=60; test partially exposed. Dashed line is prevalence. |
| 7.2 Top-K | [fig7_2_top_k.png](fig7_2_top_k.png) | Precision and recall among the labeled test cohort, not a live-order alert budget. |
| 7.3 Reliability | [fig7_3_reliability.png](fig7_3_reliability.png) | Canonical calibration bins; empty bins omitted; retrospective only. |
| 7.4 Confusion matrices | [fig7_4_confusion_matrices.png](fig7_4_confusion_matrices.png) | Test counts at recorded thresholds; rows are actual class and columns predicted class. |
| 7.5 Grouped SHAP | [fig7_5_development_grouped_shap.png](fig7_5_development_grouped_shap.png) | Development-only grouped reference; not a test-set or individual-order explanation. |
| 7.6 E3 ablation | [fig7_6_e3_ablation.png](fig7_6_e3_ablation.png) | Retrospective H=60 ΔAP; test partially exposed. |
| 7.7 E10 runtime | [fig7_7_e10_local_runtime.png](fig7_7_e10_local_runtime.png) | Single-host descriptive timing on synthetic copies; not cluster scale-out. |
| 7.8 E12 MapReduce timing | [fig7_8_e12_mapreduce_runtime.png](fig7_8_e12_mapreduce_runtime.png) | One local host; timing only at ×2/×5; parity only at ×1. |
| 7.9 E14 paired sensitivity | [fig7_9_e14_paired_sensitivity.png](fig7_9_e14_paired_sensitivity.png) | Paired ΔAP and ΔRecall@5% with stored cluster-bootstrap 95% CIs. |
| 7.10 E15 horizon sensitivity | [fig7_10_e15_horizon_sensitivity.png](fig7_10_e15_horizon_sensitivity.png) | Same H=60 model scores on different cohort sizes; not separately fit models. |
| 7.11 E1 test-cohort flow | [fig7_11_e1_test_cohort_flow.png](fig7_11_e1_test_cohort_flow.png) | Disjoint candidate/maturity/label counts from the canonical H=60 cohort. |
| 7.12 Evaluation/data lineage | [fig7_12_evaluation_and_active_data_lineage.png](fig7_12_evaluation_and_active_data_lineage.png) | Two measured branches share the source snapshot; active Chapter 2 feature generation is not presented as the E1 model-fit input. |
| 7.13 Single-order SHAP | [fig7_13_single_order_development_shap.png](fig7_13_single_order_development_shap.png) | One deterministic `val_tune` example on raw-margin log-odds; not test or causal evidence. |
| 7.14 Test-membership overlap | [fig7_14_test_membership_overlap.png](fig7_14_test_membership_overlap.png) | T18 membership reuse only; human metric-view history is unknown. |
| 7.15 R association forest plot | [fig7_15_r_associations_forest.png](fig7_15_r_associations_forest.png) | Selected cluster-robust OR/CI on shared `S_B`; descriptive associations, not causal effects. |

## Still not represented as figures

The architecture and checkout sequence diagrams exist as design diagrams in §K1 and §K5; they are not runtime evidence. Figure 7.12 shows the measured evaluation and active-data branches while preserving the generation boundary. Figure 7.13 is a development example only. No online AP/Brier figure is appropriate while E19 is `NOT_EVALUABLE_YET`.

## Reproduction

From the repository root:

```sh
./.venv/bin/python artifacts/v6/research/chapter-7-figures-20261218-v1/verify_lineage_parity.py
./.venv/bin/python artifacts/v6/research/chapter-7-figures-20261218-v1/generate_single_order_shap.py
Rscript artifacts/v6/research/chapter-7-figures-20261218-v1/generate_figures.R
```

The R plot generator uses base R graphics. Python audit scripts use the project virtual environment, pandas/pyarrow and xgboost. Inputs/outputs and SHA-256 digests are recorded in `manifest.json`, [`lineage_parity_audit.json`](lineage_parity_audit.json), and [`single_order_shap_summary.json`](single_order_shap_summary.json).
