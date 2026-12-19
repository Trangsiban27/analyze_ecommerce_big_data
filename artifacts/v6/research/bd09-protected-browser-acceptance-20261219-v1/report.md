# BD-09 · Protected Research browser acceptance

**Result:** `PASS_AUTHENTICATED_RESEARCH_ROUTE_RENDERED`; checklist BD-09 remains **PARTIAL**.

## Scope

On 19 December 2026, the deployed local app was opened in an isolated browser session at `/admin/research/analytics/ml-r`. The protected route redirected an unauthenticated visit to the admin/research login. After signing in through the Research portal, the ML/R page rendered the versioned V6 E1/E8 artifact. The session was logged out after acceptance. No email address, password, order-level identifier, or screenshot containing personal information is stored in this artifact.

## Observed evidence

- The authenticated page showed the Research navigation, `MongoDB sẵn sàng`, and the source-generation marker for approved source run `f35607e5ab324790989cc982bf8697b0`, version `1`, digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`.
- The V6 comparison panel finished loading and rendered the E1 model comparison table, paired confidence-interval table, E8 logistic odds-ratio table, and E8 Spearman table.
- The page labeled the evidence `MEASURED_RETROSPECTIVE`, scope `RETROSPECTIVE_OBSERVATION_PROXY`, test `partially_exposed`, and protocol `draft`; the rendered data included run `v6-e1-retrospective-h60-r1`, H=60, and `FIRST_VALID_REVIEW_ANSWER`.
- The route did not display a service-unavailable/permission error. Browser acceptance confirms authenticated route rendering and the frontend's artifact-backed E1/E8 content. This record does not claim a separately captured HTTP status code.
- Logout returned the isolated browser to the admin/research login page.

## Acceptance boundary

This closes only the browser/authenticated-route acceptance gap from the earlier reconciliation run. It does **not** close BD-09 end-to-end integration: Spark Q1–Q7 aggregate outputs still do not feed the ML/R input contract; E1/R do not carry the Spark repair and feature run IDs; and the dashboard does not expose those IDs. Common source digest and a working page do not prove a linear dataflow.

Research claims remain retrospective. The formal protocol is `draft`, the test is `partially_exposed`, and this is not independent validation or online performance acceptance.
