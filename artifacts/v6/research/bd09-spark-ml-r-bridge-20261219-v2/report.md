# BD-09 · Spark feature to XGBoost and R bridge

**Result:** `PASS_SPARK_FEATURES_REPLAYED_THROUGH_XGBOOST_AND_R`; BD-09 remains **PARTIAL**.

## What this run demonstrates

The approved Spark feature export `order_features_clean_orders.parquet` (96,478 order rows) was used directly as the predictor source for both (1) replay of the frozen XGBoost bundle and (2) a base-R logistic association reproduction. E8 contributes only primary `test_S_A` membership, its already fixed label, and cluster key; all model and R predictors are selected from Spark. Predictor values (price, freight, item count, seller count, customer state, zip prefix, month, and weekday after explicit calendar mapping) match the pinned E8 feature values within `1e-8`, with no missing S_A rows. Order IDs are used only in memory for joins and score parity and are absent from the R input and all outputs.

Frozen XGBoost bundle `97a647297de5d8ce7962e2ad816df3054c180f57a849c25874d0a91b9cf8ff02` was applied to Spark-sourced rows; raw and calibrated scores match canonical E1 XGBoost scores for all 13,558 primary S_A rows within rtol `1e-9` and atol `1e-10` (maximum raw difference 0; calibrated 0). No model was fit or retuned. R_A separately reproduces all pinned E8 terms, odds ratios, cluster-robust confidence intervals, VIF, counts and rank within `1e-8`. Each R row records source run/version/digest, repair and feature run IDs, E8 evaluation run, and protocol hash.

## Lineage

- Source: `f35607e5ab324790989cc982bf8697b0`, version `1`, digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`.
- Repair run: `08901c8f5be346f9825c966a4f36670d`.
- Spark feature run: `d1e9ab9c4d4d463ab810c05988f0f04f`.
- R evaluation context: `v6-e1-retrospective-h60-r1`; protocol `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`.

## Limits

This is a frozen prediction replay and descriptive R_A reproduction, not a new predictive experiment. It reuses the previously exposed retrospective `test_S_A` cohort only for parity, never tunes or selects a model, and does not alter canonical E1/E8 artifacts. Spark Q1–Q7 aggregates remain descriptive outputs and are not used as predictors. The protocol remains `draft`, test exposure remains `partially_exposed`, and no independent or online-performance claim follows.

See [acceptance.json](acceptance.json), [manifest.json](manifest.json), [XGBoost score parity](ml_score_parity.csv), [R input](spark_features_to_r_input.csv), [R output](glm_associations.csv), and [R session](sessionInfo.txt).
