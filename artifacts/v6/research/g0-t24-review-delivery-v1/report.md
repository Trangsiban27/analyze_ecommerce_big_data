# T24 · Review and delivery timing audit

**Result:** `PASS_SYNTHETIC` for the S_A/S_B and late-review classification boundaries.

The focused H=10-day fixture checks review before delivery, equal timestamps, review after delivery within H, both events exactly at H, review after H observed by the evaluation cutoff, review after H not yet observable, and delivery after H. Only the strictly post-delivery review inside H is eligible for S_B. Every mature order delivered and reviewed within H is S_A, including review-before-delivery and equal-time cases. A review after H stays outside S_A with null labels; it receives `late_review_observed=true` only when that answer is visible by `t_eval`. Delivery after H also keeps both labels null.

The test uses synthetic local timestamps and verifies mechanics only. It does not establish timezone correctness, the real Olist source event order, a locked protocol, or test independence.

See [case results](case_results.csv), [machine-readable audit](t24_audit.json), and [focused regression](../../../../04_ml/tests/test_v6_t24_review_delivery.py).
