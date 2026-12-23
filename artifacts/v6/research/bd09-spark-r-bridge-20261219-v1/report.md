# BD-09 · Spark feature export to R bridge

**Result:** `PASS_SPARK_FEATURES_DIRECTLY_CONSUMED_BY_R`; BD-09 remains **PARTIAL**.

## What this run demonstrates

The approved Spark feature export `order_features_clean_orders.parquet` (96,478 order rows) was loaded as the predictor source for a base-R logistic association reproduction. The join used E8 only for primary `test_S_A` membership, the already fixed label, and the cluster key. Predictor values (price, freight, item count, seller count, customer state, purchase month) were taken from Spark and matched the pinned E8 values within `1e-8`; there were no missing feature rows. Order IDs were used only in memory for the join and were not written to the R input or result.

The R_A output reproduces all pinned E8 terms, odds ratios, cluster-robust confidence intervals, VIF, counts and rank within `1e-8`. Each result row records raw source run/version/digest, repair run ID, Spark feature run ID, E8 evaluation run and protocol hash. The input CSV and `sessionInfo.txt` are included for review.

## Lineage

- Source: `f35607e5ab324790989cc982bf8697b0`, version `1`, digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`.
- Repair run: `08901c8f5be346f9825c966a4f36670d`.
- Spark feature run: `d1e9ab9c4d4d463ab810c05988f0f04f`.
- R evaluation context: `v6-e1-retrospective-h60-r1`; protocol `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`.

## Limits

This is a lineage and reproducibility bridge for the descriptive R_A association, not a new predictive experiment. It reuses the previously exposed retrospective `test_S_A` cohort, does not tune or select any predictive model, and does not alter the canonical E1/E8 artifacts. It does not make Spark Q1–Q7 aggregates the input to E1. The protocol remains `draft`, test exposure remains `partially_exposed`, and no independent or online-performance claim follows.

See [acceptance.json](acceptance.json), [manifest.json](manifest.json), [R input](spark_features_to_r_input.csv), [R output](glm_associations.csv), and [R session](sessionInfo.txt).
