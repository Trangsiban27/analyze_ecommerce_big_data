# E17 — Commerce OrderPlaced → risk assessment (technical fixture)

**Progress status: `PARTIAL_V6`; release acceptance remains `NOT_VERIFIED`.**

Ten new checkout orders on the local sandbox were created through the customer API with sandbox-success payment. The `OrderPlaced` worker persisted one assessment per order, and the Admin risk API returned all ten with matching `event_id`, `model_id`, bundle SHA, score and SHAP.

| Evidence | Result |
|---|---:|
| Confirmed checkout orders | 10/10 |
| Experimental assessments | 10/10 |
| `SIMULATED_INPUT` + `TECHNICAL_FIXTURE` | 10/10 |
| SHAP explanations present | 10/10 (8 contributions each) |
| Maximum SHAP log-odds additivity error | 1.6e-06 |
| Calibrated score range | 8.8526%–26.3449% |
| Fixture decision threshold | 29.9818% |
| Scores at/above threshold | 0/10 |
| One model/bundle lineage | 1 model, 1 bundle |

Model: `v6_a_core_dev_4a498bda7d57_g2_parity_fixture`. Bundle SHA-256: `1787bc7400ba4cb2ece0377b1cf651693f0b97dc6cb25d1839d6e2d5a5796af7`. Fixture threshold: `0.299818314969`. Assessments are stored as `EXPERIMENTAL`, not as accepted risk decisions.

## Scope limits

The bundle is labeled `TECHNICAL_FIXTURE` and comes from a `DEVELOPMENT_ONLY` model; this does not satisfy the E17 requirement for an evaluated offline bundle. Timeout/fallback, retry exhaustion, duplicate `OrderPlaced`, OOD worker behavior, full T36–T39 and source-isolated risk sorting were not run. The flow demonstrates the successful persistence path only; it does not validate online predictive quality.

The orders are synthetic BRL/SP/ZIP-compatible inputs. They did not use payment outcome, delivery actual, or review as scoring features. E16 fulfillment/review and T42 remain separate and unverified.

See [assessment ledger](risk_assessments.csv), [summary](e17_summary.json), and the E18-lite [snapshot audit](../e18-lite-commerce-fixture-v1/report.md).
