# E8 retrospective selection audit — repaired Olist lineage

## Run identity and scope

- Linked evaluation: `v6-e1-retrospective-h60-r1`, `H=60` days.
- Scope: `RETROSPECTIVE_OBSERVATION_PROXY`; selection and association results are descriptive.
- Source run: `f35607e5ab324790989cc982bf8697b0`, manifest digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`.
- Source stage/approval: `REPAIRED` / `APPROVED`.
- Evaluation protocol SHA-256: `08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821`.
- XGBoost primary `S_A` score parity: `true`.

## Audit coverage

The output contains two observation-cutoff scenarios (primary and cutoff minus seven days), H=60 selection profiles, selection-group and feature distributions, GLM associations, Spearman associations, prevalence summaries, and source-join coverage checks. The primary `S_A` test cohort contains 13,558 labeled orders (1,377 low-review positives). Source-join checks found zero item or payment rows without an order; all joined monetary totals matched the source totals.

The E8 manifest pins the same source lineage, E1 run, evaluation protocol hash, retrospective-run SHA-256, bootstrap seed, and XGBoost bundle hash. The live Research dashboard API confirmed it could load this E8 artifact together with E1 and verified the required input hashes.

## Artifacts

- [`e8_manifest.json`](./e8_manifest.json)
- [`source_join.json`](./source_join.json)
- [`selection_profile.csv`](./selection_profile.csv)
- [`selection_groups.csv`](./selection_groups.csv)
- [`selection_features.csv`](./selection_features.csv)
- [`glm_associations.csv`](./glm_associations.csv)
- [`spearman_associations.csv`](./spearman_associations.csv)
- [`selection_prevalence.csv`](./selection_prevalence.csv)
- [`selection_distributions.png`](./selection_distributions.png)

## Limitations

The protocol remains draft, test independence remains partially exposed, and the analysis is historical. The selection and association outputs do not establish causal effects, online performance, or operational value. E19 remains `NOT_EVALUABLE_YET`; T41 remains `BLOCKED_REFERENCE`.
