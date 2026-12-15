# G2 Batch/API serving parity — technical fixture

**Result:** batch, API scoring, and E1 retrospective XGBoost scores matched on 12,541 of 13,558 H60 `S_A` test rows that passed the Commerce request/range contract. This validates the feature mapping and score path for a technical fixture only.

## Scope and evidence

- Source cohort: E1 primary H60 retrospective test. Independence remains `partially_exposed` and the formal evaluation lock remains `draft`.
- The exercised booster comes from G1, whose run is `DEVELOPMENT_ONLY`. A separate copy is labeled `TECHNICAL_FIXTURE` only to exercise the private API contract; it is not a model release and its result does not pass G5.
- `est_days` is required by the API snapshot but is not part of this G1 A_core feature vector. The fixture supplies a seven-day ETA; it has no effect on the scored vector.
- This run does not validate Mongo persistence, W2 risk ranking/read models, W3 browser detail, or production checkout mapping.

## Results

- API-scored rows: **12,541**; unavailable/invalid rows: **1,017** (`{"OOD_FEATURE_RANGE": 1017}`).
- API-to-batch max absolute difference: raw probability `0`, raw margin `0`, calibrated score `0`.
- Batch-to-E1 max absolute difference: raw probability `0`, calibrated score `0`.
- Feature vectors exact: **12,541/12,541**. Threshold `0.299818314969` and decisions matched across batch, API, and E1.
- SHAP in log-odds: API and native batch contributions match within `1e-6`; max grouped difference `0`, max additivity error `2.81e-06`. Every explanation carries the same `model_id` and bundle hash as its score.
- Valid but unseen ZIP values: **13,558**; the fitted `other` bucket handled these as encoded by the transformer. Invalid Brazil/state/ZIP checks remain fail-closed.
- Near a numeric train boundary (within 1% of any fitted range): **12,416**; low-review **1,287**, other labeled reviews **11,254**.
- Authenticated private HTTP route smoke check: **PASS** (HTTP 200); the Order worker score schema and `RiskAssessment` both parsed the score+SHAP payload. A request missing required `shipping_minor` returned **422**. No Mongo persistence was exercised.

See [summary](g2_parity_summary.json), [sample score ledger](parity_scores.csv), and [technical fixture bundle](technical_fixture_bundle/).
