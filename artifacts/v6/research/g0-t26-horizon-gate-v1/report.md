# T26 · Horizon feasibility and lock gate

**Result:** `PASS_WITH_OPEN_PROTOCOL` for development feasibility counting and fail-closed lock validation.

The selector chose H=60 as the shortest candidate meeting the 90% label-coverage rule, at least 500 positives in every development split, and both classes. H=30 fails coverage; H=60 and H=90 pass, so H=60 is selected without using `test_candidate` labels.

At H=60 the membership table and preflight table agree for every development split:

| Split | Orders | Matured | Labeled | Positive | Negative |
|---|---:|---:|---:|---:|---:|
| train | 23,297 | 15,128 | 14,096 | 1,563 | 12,533 |
| val_tune | 22,133 | 9,027 | 8,613 | 907 | 7,706 |
| val_calibrate | 28,147 | 14,274 | 13,625 | 2,208 | 11,417 |

The lock gate remains closed for the current candidate and recorded these unresolved blockers: unresolved:approved_at, unresolved:approved_by, unresolved:calibration_policy, unresolved:decision_threshold_rule, unresolved:feature_contract_hash, unresolved:hyperparameter_budget, unresolved:seed, unresolved:selection_metric, unresolved:split_manifest_hash, unresolved:t_observation_end, unresolved:timezone_policy, unresolved:topK_primary. The protocol remains `draft`; `test_metrics_computed=false`, test label counts are blank, and the historical exposure status remains `partially_exposed`.

Focused regressions: 2 passed in 1.49s. The gate also rejects a synthetic `val_calibrate` split with one class and rejects `TBD`/missing required fields.

See [audit JSON](t26_audit.json), [lock blockers](lock_blockers.json), [all horizon counts](horizon_feasibility.csv), and [test output](test_output.txt).
