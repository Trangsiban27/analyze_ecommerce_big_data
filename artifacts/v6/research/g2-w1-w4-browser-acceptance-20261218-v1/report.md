# W1 / W4 Researcher browser acceptance

**Date:** 2026-12-18 18:45 ICT
**Environment:** existing `olist-commerce` Compose stack, browser gateway `http://localhost:8088`, authenticated role `RESEARCHER`
**Result:** `PASS_UI_DATA_RENDERING`; source-version cache comparison observed. This does not establish release-bundle parity or independent model validation.

## W1 — Olist overview

The Researcher dashboard at `/admin/research/dashboard` loaded the approved Olist overview and monthly series. The page states that the data is a historical snapshot and separates it from live Commerce monitoring and risk prediction. Navigation exposes “Tổng quan Olist” and “So sánh ML & R” as separate destinations.

Provenance shown by the UI:

- Source: `orders`
- Feature collection: `order_features_orders`
- Data version: `1`
- A subsequent read displayed “Đọc từ cache cùng phiên bản nguồn” with the same source and version.

KPI values and denominators visible in the UI:

| KPI | Displayed value |
|---|---:|
| Orders / delivered | 99,441 / 96,478 |
| Payment total | R$ 16,008,872.12 across 99,441 orders |
| Late deliveries | 6,534 / 96,470 eligible orders = 6.77% |
| Average review / low rating | 4.16/5; 12,273 / 95,832 reviews = 12.81% at 1–2★ |
| Average distance | 602.1 km across 96,002 orders with distance |
| Multi-seller orders | 1,275 / 96,478 delivered orders = 1.32% |

The monthly chart rendered. The page labels the denominators for late delivery, low rating, and distance. Cache display was observed at the same version; cache invalidation after a registry generation change was not exercised.

## W4 — E1 / E8 research panel

The same Researcher session rendered E1/E8 together with verified hashes and matching evaluation run. Visible metadata included:

- `MEASURED_RETROSPECTIVE`, `RETROSPECTIVE_OBSERVATION_PROXY`, `partially_exposed`, and protocol `draft`.
- Run `v6-e1-retrospective-h60-r1`, H=60, test split, cohort `S_A`.
- 13,558 labeled rows, 1,377 positives, 13,868 matured rows / 25,844 candidates.
- E1/E8 run timestamps, observation cutoff, 5 model rows, 2 paired bootstrap intervals, 4 OR rows, and 3 Spearman rows.
- Prevalence displayed as `10.16%†`; the dagger explains that the UI derives 1,377 / 13,558 because the coverage artifact has no prevalence column. E1 metric rows read their prevalence directly from the metrics artifact.

The retrospective, draft-protocol, and partially exposed warnings remain visible. No `EVALUATED_V6`, independent validation, or future Commerce performance claim is made.

## Limits and next checks

- W2 list, filters, page sizes, pagination, and W3 pseudonymous detail already have a separate browser report. Risk-sort interaction across pages remains to be checked in browser.
- W1/W4 UI data rendering passed in the active Commerce Compose stack. The separate analytics-only Compose stack has demo login disabled and was not used to bypass authentication.
- Release-bundle parity, formal protocol lock, test independence, and E19 online evaluation remain open.
