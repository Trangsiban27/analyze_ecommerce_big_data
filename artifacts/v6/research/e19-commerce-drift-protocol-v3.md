# E19 Commerce feature drift protocol v3

**Status:** `PRE_REGISTERED_DESCRIPTIVE_ONLY`

**Version:** 3.0
**Purpose:** Define eligibility and fixed estimators for aggregate feature-distribution monitoring. This protocol does not validate predictive quality and is not a model release gate.

## Scope and cohort

- Compare one calendar-month cohort at a time with the hash-pinned G0 H60 train `S_A` reference `G0_H60_TRAIN_S_A_DISTRIBUTION_V3`. Keep `input_kind` separate; never combine simulated and non-simulated rows.
- Assign each cohort month in **`America/Sao_Paulo`**. Convert the UTC `placed_at` instant to that IANA timezone before deriving `placed_month`; use the same converted instant for the A_core `purchase_month` feature. Every monthly Spark and R aggregate uses this `placed_month`. Keep durations, ordering, and H-window calculations on the original instants.
- A cohort is eligible only when at least **500 complete A_core order snapshots** exist for the same month and `input_kind`. The current completeness contract also requires valid supported Brazil state, BRL, ZIP-prefix validity, and delivery-estimate fields. Raw ZIP prefixes are never emitted or used as distribution categories.
- Exclude `SIMULATED_INPUT` rows and any order with `TECHNICAL_FIXTURE` risk-assessment evidence. `COMMERCE_DEMO` alone does not prove live provenance: a non-fixture Commerce cohort must be approved and its provenance recorded before it is eligible.
- Runtime provenance approval requires both the `COMMERCE_DRIFT_APPROVED_INPUT_KINDS` allowlist and `COMMERCE_DRIFT_APPROVAL_REFERENCE` pointing to a reviewed JSON approval record. The record must have `status=APPROVED`, an approval ID, reviewer, ISO-8601 review time, source-provenance description, the exact approved `input_kinds`, `protocol_version=E19_COMMERCE_DRIFT_V3`, `cohort_month_timezone=America/Sao_Paulo`, the `G0_H60_TRAIN_S_A_DISTRIBUTION_V3` reference ID, and `reference_sha256` equal to the exact baseline file hash. The baseline itself must carry all six Olist `source_lineage` fields and identify an approved `RAW_DATASET` at `RAW_READY` or `REPAIRED` stage. Its SHA-256, source lineage, protocol/timezone, and the approval-record SHA-256 are recorded in the batch manifest; drift aggregation receives only the allowlist from this hash-validated approval. Both settings default to empty; a free-form string is rejected and the allowlist rejects `SIMULATED_INPUT`.
- Keep missing, invalid, unsupported-currency, and unsupported-geography counts in the existing coverage report. Do not impute them into the drift cohort.
- The 500-row floor is an operational reporting gate: it gives at least 50 observations per bin on average for the ten-bin numeric references. It is **not** a formal power calculation, a confidence guarantee, or a universally valid minimum. Report `INSUFFICIENT_N` below it and publish counts only.

## Variables and estimators

Use the six numeric `A_core` features in the reference: `purchase_month`, `purchase_weekday`, `item_count`, `seller_count`, `total_price`, and `total_freight`. Keep each feature's G0 bin cut points fixed. Do not re-bin on the Commerce cohort.

For `customer_state`, retain a reference state as its own bin when its G0 share is at least 2%; combine lower-share G0 states into `OTHER_REFERENCE`. This grouping is already materialized in the distribution reference. At the 500-row floor, each retained state has at least 10 expected observations under the unchanged reference proportions; rare states share one fixed bin. Never combine a previously unseen value with `OTHER_REFERENCE`; record it in coverage and keep it as `UNSEEN` if a future supported-domain policy allows it into the eligible cohort.

For PSI, let `p_j` and `q_j` be the reference and cohort proportions in the same fixed `K` bins. Add the fixed Jeffreys pseudocount `alpha = 0.5` to every bin in each population, then renormalize:

```text
p_j = (reference_count_j + alpha) / (reference_n + alpha * K)
q_j = (cohort_count_j + alpha) / (cohort_n + alpha * K)
PSI = sum_j (q_j - p_j) * ln(q_j / p_j)
```

The correction keeps zero-count bins finite and is applied to both populations even when no bin is empty. Keep `K`, raw counts, and `alpha` with each result so the statistic is reproducible. Do not use a changing set of bins or silently drop zero bins.

For each numeric feature, report signed SMD as `cohort_mean - reference_mean`, divided by the square root of the mean of the two sample variances. Return `NA` with a reason if the pooled standard deviation is zero or unavailable. The distribution reference stores the means and sample standard deviations needed for this calculation. Do not calculate SMD for nominal `customer_state`.

## Interpretation and limits

- PSI and SMD are descriptive comparisons. Report estimates and denominators; do not attach p-values, traffic-light labels, or an automatic model action.
- Do not apply customary PSI cutoffs such as 0.10 or 0.25 as release criteria. Published analysis notes that conventional cutoffs lack statistical grounding and that PSI behavior depends on sample size and bin count. The chosen bins and smoothing method are therefore part of this protocol, not neutral implementation details.
- The current reference remains `DRAFT_REFERENCE` with a draft G0 feature contract. Every comparison must be labeled `DESCRIPTIVE_ONLY` until the reference/domain contract is separately approved.
- Feature drift does not require mature review labels. E19 AP, Brier, calibration, and Recall@K remain a separate labeled-cohort analysis after H and label-eligibility requirements are met.
- Do not compare non-BRL or unsupported-geography cohorts against this Brazil/Olist reference. Establish a domain-compatible reference first.

## Current readiness

The checked-in v1/v2 protocol artifacts, historical UTC-bucketed batch, and reference files are not upgraded or backfilled. The v3 builder refuses to overwrite an existing artifact and requires a G0 protocol/split with matching approved source lineage. It also requires identical protocol and feature contract attestations for a verified source calendar matching `America/Sao_Paulo`; the evidence file must be a hash-listed G0 artifact whose bytes match the recorded SHA-256. The evidence reference, artifact name, and hash are carried into the reference. The checked-in G0 artifacts do not have this evidence, so the builder, Spark loader, and API fail closed; the default Commerce batch reference remains unavailable and no hash-bound approval can be created. The current local fixture has 10 `SIMULATED_INPUT` orders. It is excluded by provenance and is below the 500-row floor; no PSI/SMD result is eligible. Spark emits only aggregate bin counts and moments for approved cohorts; R applies the registered estimators, and the Admin dashboard reads aggregate R output only after its version/timezone-bound completion marker is written. With the default empty provenance allowlist and approval reference, no non-fixture cohort is authorized for metrics.

Version 3 resolves the cohort-month boundary by using the same São Paulo local calendar as `purchase_month`, and binds approvals/results to that timezone and protocol version. The cohort floor, variables, bins, PSI smoothing, SMD estimator, and descriptive-only interpretation remain as registered in v2. A v1/v2 approval record is not accepted by this protocol.

## References

- Yurdakul & Naranjo, [Statistical properties of the population stability index](https://www.risk.net/journal-of-risk-model-validation/7725371/statistical-properties-of-the-population-stability-index): PSI behavior depends on reference/review sample sizes and bin count; customary thresholds are not tied to type I/II error rates.
- Toma, [Measures of Population Stability and Instability](https://mpra.ub.uni-muenchen.de/117818/1/Measures_of_Population_Stability%2020230704.pdf): discusses sensitivity of conventional binned PSI to binning and zero-proportion handling.
- Austin, [Balance diagnostics for comparing the distribution of baseline covariates between treatment groups](https://pmc.ncbi.nlm.nih.gov/articles/PMC3472075/): describes standardized differences as effect-size diagnostics that do not depend on sample size in the same way as hypothesis tests.
