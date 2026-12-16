# T27 · Selection audit by delivery status

**Result:** `PASS_WITH_DOCUMENTED_SCOPE` for disjoint cohort partitions and denominator reconciliation.

Both retrospective H=60 scenarios begin from 25,844 orders. For each scenario, the as-of disposition partition (`RIGHT_CENSORED`, `DELIVERY_UNOBSERVED_AT_EVAL`, `DELIVERED_AFTER_H`, `MISSING_REVIEW_IN_H`, `S_A`) and the separate evidence-based selection-group partition each sum exactly to `n_all`. E8 display groups, order-level rows, the prior T20 audit, and E9's independent source reconstruction agree. Labels are non-null only for S_A; all other groups remain unlabeled.

The two partitions describe different views. Five orders with delivery archives dated after the evaluation cutoff count as delivery-unknown as-of, while the separate evidence view also counts them among the 16 with evidence of no delivery within H. Those overlapping cross-view figures must not be summed together. The test cohort is historically `partially_exposed` and the formal protocol remains `draft`; this is denominator/classification evidence, not independent validation.

See [partition counts](delivery_partition.csv), [machine-readable audit](t27_audit.json), and [T20 source audit](../g0-t20-selection-bias-v1/report.md).
