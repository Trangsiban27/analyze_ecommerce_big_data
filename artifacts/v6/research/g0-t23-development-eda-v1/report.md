# T23 · R development EDA audit

**Status:** `PARTIAL_V6`.

Re-ran the base R EDA using the G0 `development_membership.parquet` and `development_a_core.parquet` only. The input includes exactly train, `val_tune`, and `val_calibrate` across H=30, 60, 90; the outputs contain no test split. The enriched summary matches the original G0 R summary on all historical metrics. Provenance is attached to each output: dataset slice, H, split-manifest SHA-256, label-policy version, observation end, and UTC creation time.

The R run produced 9 label/coverage rows, 45 numeric feature-profile rows, and 534 grouped rows. Numeric summaries include missingness and P5/P25/median/P75/P95 for A_core fields and separately mark `est_days` as sensitivity-only. Group summaries include order, maturity-eligible, labeled, and positive-review denominators for state, purchase month, weekday, item count, and seller count.

This is not a full §4.2 final descriptive report: the protocol is still draft, the historical test status is `partially_exposed`, no decision log establishes how earlier EDA affected choices, and product-category/ZIP subgroup analysis is absent. Whole-dataset/test description remains a post-lock task and must remain descriptive only.

See the [machine-readable audit](t23_audit.json), [label and coverage table](r_development_eda.csv), [numeric feature profile](r_development_eda_features.csv), and [group profile with denominators](r_development_eda_groups.csv).
