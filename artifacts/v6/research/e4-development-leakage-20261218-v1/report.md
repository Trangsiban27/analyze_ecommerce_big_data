# E4 — controlled leakage demonstration (development only)

**Status:** `PASS_DEVELOPMENT_ONLY_LEAKAGE_DEMONSTRATION`

**Protocol:** `draft`; test exposure `partially_exposed`.

This run fits on G0 `train` and reports only on G0 `val_tune`. It never fits, selects, calibrates, or reports on `test`; these metrics are a controlled development illustration, not `MEASURED_V6` or a model-quality claim.

Train n=14,096; val_tune n=8,613; val_tune positives=907 (10.53%).

| Variant | Extra field | AP | ROC-AUC | Brier | ΔAP vs A_core | Contract rejects leak? |
|---|---|---:|---:|---:|---:|---|
| `A_core_baseline` | `none` | 0.186656 | 0.592049 | 0.091972 | +0.000000 | None |
| `A_core_plus_post_event_comment_length` | `review_comment_length` | 0.368430 | 0.781695 | 0.079856 | +0.181774 | True |
| `A_core_plus_direct_target_positive_control` | `review_score` | 1.000000 | 1.000000 | 0.000034 | +0.813344 | True |

`review_comment_length` is taken from the canonical first-valid review and is post-purchase. `review_score` is an intentional positive control that exactly defines Y_main; the feature contract rejects both from Scenario A. Neither field was added to the production A_core contract.

Payment source columns: `order_id, payment_sequential, payment_type, payment_installments, payment_value`. No payment event timestamp is present, so payment-field availability at the placement instant cannot be established. Timestamp/payment decisions are recorded in [feature availability](feature_availability.csv); metric rows are in [CSV](e4_development_metrics.csv), and hashes/lineage are in [manifest](e4_manifest.json).

The source timezone has not received an authoritative attestation (T41 remains `BLOCKED_REFERENCE`). This E4 audit does not change it or infer that payment fields are available at order placement.
