# T20 · Selection-bias denominator and coverage audit

**Result:** `PASS_WITH_DOCUMENTED_SCOPE` for the frozen E8/E9 retrospective artifacts.

Each test scenario begins from all 25,844 candidate orders. At the primary cutoff, the mutually exclusive as-of dispositions are 11,976 right-censored, 214 with delivery time unknown at evaluation, 11 observed delivered after H, 85 delivered within H without a review in H, and 13,558 labeled `S_A`; together they sum to 25,844. The separate selection-group view counts 209 genuinely missing/invalid delivery timestamps and 16 with evidence of no delivery within H (11 observed after H plus 5 archive dates recorded after the cutoff), alongside the same 85 missing-review, 13,558 S_A, and 11,976 censored orders. The five archive cases are unknown as of the cutoff, so the evidence-based count of 16 overlaps the as-of unknown disposition by five. The delivered-in-H group reconciles as 13,558 labeled plus 85 missing review. All rows outside `S_A` keep `label_main = null`.

| Scenario | n_all | Matured | S_A labels | Delivered in H, no review | Not delivered in H with evidence | Delivery time unknown at evaluation | Null labels outside S_A | Coverage / matured | Coverage / all |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Primary | 25,844 | 13,868 | 13,558 | 85 | 16 | 214 | 12,286 | 97.76% | 52.46% |
| Cutoff −7 days | 25,844 | 12,499 | 12,219 | 78 | 15 | 193 | 13,625 | 97.76% | 47.28% |

The 16 primary not-delivered-in-H cases consist of 11 delivery events observed after H by the evaluation cutoff and 5 archived delivery dates after that cutoff. Those five are still `DELIVERY_UNOBSERVED_AT_EVAL` at the cutoff; the later archive evidence is reported separately and does not change the as-of disposition. Another 209 orders have missing/invalid delivery timestamps; together with the five archived-after-cutoff cases, the at-evaluation unknown group is 214. The early cutoff has 9 + 6 = 15 such late-delivery evidence cases, with 187 missing/invalid timestamps and 193 unknown at evaluation.

E8 artifact, source-data and upstream input hashes matched; E9 source reconstruction hashes and all partition/null-label checks also matched. The historical E8 Python runner hash differs from the current file, while the R selection-audit and E9 pipeline hashes match. This is therefore a frozen-artifact audit, not a byte-identical E8 rerun. Test status remains `partially_exposed`; protocol remains `draft`, so the figures describe selection and coverage and do not correct selection bias or establish independent validation.

See [machine-readable audit](t20_audit.json), [E8 selection report](../e8-retrospective-h60-v1/report.md), and [E9 source audit](../e9-retrospective-h60-v1/report.md).
