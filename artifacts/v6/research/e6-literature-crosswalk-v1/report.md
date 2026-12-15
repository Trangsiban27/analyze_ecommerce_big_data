# E6 · Literature crosswalk for V6

**Status:** literature review completed from the primary article pages available on 2026-12-15. This is a source crosswalk, not a reproduction of the published studies. No external model run was performed.

## Comparison rule

The V6 definitions in §6.4 classify evidence as C1 only when label, cohort, features available at prediction time, split, and metric calculation are sufficiently aligned for a direct comparison. C2 means the work uses Olist but differs in protocol or target details; C3 means the task or observation unit differs. None of P1–P5 is C1. Published values below are context only and must not be interpreted as a model ranking against V6.

## Primary result crosswalk

| Study | Label and observation | Timing, features, and evaluation | Published result | Relationship to V6 |
|---|---|---|---|---|
| P1 — Madane & Azeroual (2026) | Order dissatisfaction, score 1–2; 93,663 delivered and reviewed orders | At-order model and separate in-fulfillment model. Temporal holdout: orders before 2018-05-01 for training (68,892), later orders for test (24,771; prevalence 10.0%). The at-order model uses order-time fields; the second adds realized delivery signals. | At-order RF: ROC-AUC 0.611, PR-AUC 0.181, Brier 0.087. Calibrated at-order GB: 0.609, 0.178, 0.084. Calibrated in-fulfillment GB: 0.724, 0.348, 0.075. | **C2, closest published comparison.** Same Olist and 1–2 label, but different selected cohort, split/test exposure, feature/model/calibration choices. The paper describes a delivered-and-reviewed evaluation cohort and a date cutoff; it does not establish the same H=60 maturity guard and V6 test-independence status. |
| P2 — Orman (2026) | Dissatisfied = 1–2; satisfied = 3–5; 108,449 orders | Retrospective feature set includes fulfillment, payment, seller, location and order status; review text excluded. Stratified 80:20 split; SMOTE only in training. | For the minority dissatisfied class, GRU-LSTM recall 0.1435 and F1 0.2414. | **C2.** Same threshold and source dataset, but retrospective features and random split do not match V6 at-order temporal evaluation. |
| P3 — Xu (2026) | Satisfied = score ≥4; 96,358 orders | Post-delivery retrospective prediction. 23 features include review and logistics signals, including seven post-event features. Stratified 77,086/19,272 split. | MM-CrossNet accuracy 0.8425 and F1 0.9059; GBDT ROC-AUC 0.7857. | **C2 for dataset/method context only.** Label direction and threshold differ from V6's low-rating 1–2 target; post-event features make these values unsuitable for a V6 performance comparison. |
| P4 — Lan & Wang (2026) | Late delivery among Olist orders eventually delivered | One of four dataset–task settings in a temporal reliability and model-maintenance study. | Reports temporal reliability and retraining comparisons for the late-delivery task. | **C3.** Different target; supports temporal evaluation design only. The selected Olist sample is conditional on observed delivery. |
| P5 — Zeinali et al. (2026) | Customer churn; inactivity in the last 180 days; customer-level unit | Uses customer behavior, satisfaction, and service features as of a reference date; customer-level stratified 80:20 split. | XGBoost accuracy 0.81, precision 0.79, recall 0.83, F1 0.81, ROC-AUC 0.85. | **C3.** Different label and observation unit; relevant to BI/CRM integration, not order low-rating performance. |

## V6 result to place beside the literature

E1/E7 evaluated 13,558 H=60-labeled orders, including 1,377 low-rating positives (10.16%). Random Forest had the highest V6 AP at 0.1826 (ROC-AUC 0.5939, Recall@5% 14.09%, calibrated Brier 0.0945). XGBoost AP was 0.1804 (ROC-AUC 0.5878, Recall@5% 13.58%, calibrated Brier 0.0934). See [E1/E7 report](../e1-retrospective-h60-v1/report.md) and [test metrics](../e1-retrospective-h60-v1/results/test_metrics.csv).

P1's PR-AUC and V6's average precision are related precision–recall summaries, but they need not use an identical interpolation/aggregation convention. Together with different cohorts and splits, this prevents treating close values such as 0.181 and 0.1826 as a direct tie or win. P1 is the closest reference because the target threshold and dataset align; even there, the appropriate conclusion is a descriptive contextual comparison.

V6's protocol remains `draft`, and its test-independence status remains `partially_exposed`. Therefore this crosswalk does not support a claim that V6 outperforms published work, or that its metrics estimate a fully untouched deployment holdout. Commerce integration evidence is also not evidence of research superiority on Olist.

## Sources checked

- [P1 — Madane & Azeroual, *Digital* (2026)](https://www.mdpi.com/2673-6470/6/3/57)
- [P2 — Orman, *Array* (2026)](https://www.sciencedirect.com/science/article/pii/S2590005626004765)
- [P3 — Xu, *Discover Artificial Intelligence* (2026)](https://link.springer.com/article/10.1007/s44163-026-02317-6)
- [P4 — Lan & Wang, *Scientific Reports* (2026)](https://www.nature.com/articles/s41598-026-80365-9)
- [P5 — Zeinali et al., *The Scientific World Journal* (2026)](https://pmc.ncbi.nlm.nih.gov/articles/PMC13216662/)
