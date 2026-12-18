# Official Olist dataset timezone source audit · v1

**Result:** `BLOCKED_SOURCE_TIMEZONE_UNDOCUMENTED` — no explicit timestamp timezone attestation was found in the official public dataset card or targeted search of the publisher page.

## Evidence reviewed

- The [official Olist Brazilian E-Commerce dataset card on Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) describes the dataset and its timestamp fields. The review found no explicit timezone or UTC-offset policy in the published card text or targeted search of the publisher page.
- The local snapshot census already recorded in the [source-calendar compatibility audit](../g0-e19-source-calendar-compatibility-v1/report.md) parsed 99,441 purchase timestamps without an explicit UTC offset. That establishes only the string format; it does not identify the timezone used when those values were recorded.
- The approved Commerce cohort rule is `America/Sao_Paulo`. This is a downstream policy decision, not evidence of the Olist source calendar.

## Decision

Do not create a `VERIFIED` source-calendar attestation or publish a V3 reference from the current materials. The reviewed public publisher card is useful provenance for dataset origin, but the review found no timezone statement to resolve the source timestamp semantics. T41 remains `BLOCKED_REFERENCE`; E19 remains `NOT_EVALUABLE_YET`.

To close the calendar gate, obtain source-owner/Olist documentation that explicitly states the timezone and timestamp policy for this dataset version, record its provenance, and bind it to the reviewed source manifest. Do not infer the timezone from Brazil's location or from third-party data dictionaries.

This was a documentation review only. No source rows, training, Mongo, Spark, R, API, or browser were accessed.
