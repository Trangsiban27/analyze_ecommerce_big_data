# T19 · A_core/A_extended feature-tier audit

**Result:** `PASS_WITH_DOCUMENTED_SCOPE` for the frozen E14 retrospective run.

Run `v6-e14-a-core-vs-extended-h60-r1` used 13,558 test orders (1,377 positive, 12,181 negative) for each of four variants. A_core IDs, labels, raw scores, and calibrated scores match E1 XGBoost. E14 selected candidates on `val_tune`, calibrated on `val_calibrate`, and records `test_used_for_selection=false`.

The exact 35-column A_core vector was checked against the shared Scenario A contract. The eight declared A_extended raw additions pass the same contract and are labeled `static_snapshot_assumption`; E14's ETA sensitivity adds `est_days` plus its missing flag, with the same test IDs and a two-column dimension delta. All E14 artifact, source-data, and upstream input hashes matched. E14 feature-builder, core feature-builder, transformer, and calibration code hashes also match. Two broader runner files changed since E14: 04_ml/run_v6_development.py, 04_ml/run_v6_retrospective.py; these are disclosed in the machine-readable audit.

The frozen E14 run did not persist its expanded A_extended one-hot feature-name list. Its extension contract is therefore verified using the saved availability allowlist, hash-matched feature-construction code, registered dimension changes, and per-order cohort/label parity, rather than a direct replay of every expanded column name. This audit does not claim event-time availability for catalog/location data. The reported ablation is ETA sensitivity; broader E3 grouped ablation remains P1.

Test exposure remains `partially_exposed` and the formal protocol remains `draft`. This is retrospective engineering evidence, not independent validation or model-release approval.

See [machine-readable audit](t19_audit.json) and the source [E14 report](../e14-retrospective-h60-v1/report.md).
