# Chapter 7 — retrospective result figures

**Status:** `FIGURES_GENERATED_WITH_SOURCE_PARITY`
**Generated:** 2026-12-18 22:59 ICT
**Scope:** plots from checked-in CSV exports; no model was retrained and no test suite was run.

## Source and consistency

- E1 predictions come from the current-lineage R export, filtered to `split=test`, `target=Y_main`, `variant=A_core`. There are 13,558 labeled orders and 1,377 low-rating positives per model.
- The four model AP values recomputed for the PR curve match canonical E1 `test_metrics.csv`; maximum absolute difference is `2.22e-16`.
- Top-K, reliability bins and confusion counts are read from the canonical E1 result CSVs. The confusion thresholds are the thresholds recorded by the E1 calibration procedure.
- E3 grouped SHAP reference uses development data in raw-margin log-odds. The E3 grouped ablation uses the retrospective H=60 test and remains `partially_exposed`.
- E10 reports median elapsed seconds across the three recorded repetitions per engine/scale. E12 plots the recorded mean cell times by scale and worker count; it is local single-host timing. Parity is established at ×1 only.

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

## Still not represented as figures

The architecture and checkout sequence diagrams already exist as design diagrams in §K1 and §K5; they are not runtime evidence. A measured lineage overlay, a split/cohort flow figure, the individual-order SHAP example, and visual E14/E15 sensitivity plots remain absent. Their source tables/reports are linked from §7.5. No online AP/Brier figure is appropriate while E19 is `NOT_EVALUABLE_YET`.

## Reproduction

From the repository root:

```sh
Rscript artifacts/v6/research/chapter-7-figures-20261218-v1/generate_figures.R
```

The script uses base R graphics and reads only the source artifacts named in `manifest.json`. Output SHA-256 digests and source SHA-256 digests are recorded there.
