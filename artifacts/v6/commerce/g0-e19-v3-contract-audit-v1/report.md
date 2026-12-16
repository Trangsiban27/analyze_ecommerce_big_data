# E19 v3 cohort-month timezone · static contract audit

**Status:** `PASS_SOURCE_AUDIT`

- Protocol: `E19_COMMERCE_DRIFT_V3`
- Cohort timezone: `America/Sao_Paulo`
- Cross-component contracts passed: 7/7
- Contracts failed: 0

The static review checks the registered decision from the protocol through Spark month derivation, R validation/completion marker, Analytics API publication gate, the T41 audit generator, and README. It also confirms the existing T41 generator will skip the archived E19 v1 fixture rather than send it to the v3 R consumer.

This audit does not execute Spark, R, API, MongoDB, or a browser. No fresh approved source/reference is available, so no E19 v3 cohort result is being claimed. Historical UTC/v1/v2 outputs remain unchanged.

See [machine-readable checks](e19_v3_timezone_audit.json).
