# E1 baseline comparison — V6 retrospective

**Evaluation:** `v6-e1-retrospective-h60-r1`
**Scope:** `S_A`, A_core, H=60, `2018-09-02T23:59:59` cutoff proxy
**Cohort:** n=13,558; positive=1,377; prevalence=10.1564%
**Status:** protocol `draft`, test `partially_exposed`; all values are retrospective.

## XGBoost minus each baseline

| Baseline | ΔAP | Paired cluster-bootstrap 95% CI | ΔROC-AUC | Paired DeLong 95% CI | Holm p (AUC) | ΔRecall@5% | ΔBrier |
|---|---:|---:|---:|---:|---:|---:|---:|
| logistic | +0.0079 | [-0.0029, +0.0184] | +0.0027 | [-0.0108, +0.0161] | 1.0000 | +0.0051 | -0.0020 |
| random_forest | -0.0023 | [-0.0084, +0.0043] | -0.0061 | [-0.0134, +0.0013] | 0.6301 | -0.0051 | -0.0012 |
| spark_gbt | +0.0089 | [+0.0005, +0.0176] | +0.0011 | [-0.0084, +0.0105] | 1.0000 | -0.0051 | -0.0001 |

## XGBoost vs Random Forest

The full-cohort AP difference (XGBoost − RF) is `-0.002251`. The paired customer/review-component bootstrap interval is `[-0.008358, +0.004287]` (1,000 resamples; seed 42; 13,418 clusters). The interval contains zero, so this run does not establish an AP difference between XGBoost and RF.

## Method and limits

- Point metrics were recomputed from per-order stored predictions and checked against the Chapter 4 R table; no model was fit or tuned.
- AP, Recall@5%, Brier and F1 intervals come from the paired connected customer/review-component bootstrap in the current-lineage R analysis. The point difference is computed from full-cohort metrics; the mean bootstrap difference is retained separately in `xgb_vs_rf_paired_ci.csv`.
- ROC-AUC intervals and p-values use paired DeLong; its iid assumption is not cluster-adjusted. Holm correction is provided for the AUC pair family only.
- The AP pairwise intervals are descriptive and are not adjusted for multiple comparisons. The test is `partially_exposed`, and the formal protocol is `draft`; these results are not independent validation or a basis to retune models.
- Input predictions and analysis code are hash-checked against the current-lineage manifest. See `run_metadata.json` for hashes and environment.
