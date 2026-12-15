# E18-lite — Olist → Commerce feature compatibility

**Status: `PARTIAL_V6` — descriptive technical fixture only.**

Run `v6-e18-lite-commerce-fixture-2026-12-14-r1` compares 10 real `OrderPlaced` snapshots from the local demo checkout with 14,096 H60 train `S_A` feature rows from the G0 development artifact. It uses no labels or predictions.

## Contract and coverage

- Required snapshot fields present: 10/10 rows; post-order fields in the scoring payload: 0.
- Input/source: all rows are `SIMULATED_INPUT` from `commerce_demo`; currency counts: `{'BRL': 10}`.
- Geography: valid Brazil state/ZIP rows 10/10; state counts `{'SP': 10}`, ZIP-prefix counts `{'01001': 10}`.
- Item and seller counts: item_count 1–1; seller_count 1–1.
- `item_count` now counts checkout SKU rows, matching Olist's `order_item_id` row count; quantity is not counted as extra rows.

## Multi-line implementation and pending evidence

The checkout path already accepts up to 50 distinct SKU lines, with quantity 1–99 per line. Quote totals multiply each SKU price by its quantity. The order worker preserves each SKU/quantity line, then sets `item_count` to `len(order["items"])` and `seller_count` to the number of distinct sellers. See [`services/order/main.py`](../../../../services/order/main.py) and [`services/order/workflow.py`](../../../../services/order/workflow.py).

The current 10-order fixture contains no multi-line order, so this is implementation evidence only. Runtime acceptance is still pending for a cart with two distinct SKU lines, quantities 2 and 1: expected `item_count=2`, total quantity `3`, item subtotal `2 × price_A + price_B`, and seller count equal to the number of distinct sellers represented by those lines. Keep the result tagged `SIMULATED_INPUT`/`TECHNICAL_FIXTURE`; it cannot qualify for E19 drift monitoring.

## Distribution and OOD summary

Numeric reference quantiles are computed on G0 H60 train `S_A`; Commerce quantiles are descriptive for this fixture. Range checks against the technical fixture's configured guards are not a release decision.

| A_core feature | G0 train min–max | Commerce min–max | Outside G0 range | Outside fixture guard |
|---|---:|---:|---:|---:|
| `purchase_month` | 1–12 | 12–12 | 0/10 | 0/10 |
| `purchase_weekday` | 0–6 | 0–0 | 0/10 | 0/10 |
| `item_count` | 1–15 | 1–1 | 0/10 | 0/10 |
| `seller_count` | 1–3 | 1–1 | 0/10 | 0/10 |
| `total_price` | 2.9–6735 | 6.9–600 | 0/10 | 0/10 |
| `total_freight` | 7.78–1002 | 12–22 | 0/10 | 0/10 |

`est_days` sensitivity only (not scored in the primary A_core vector): reference range 7.052–146.2, Commerce range 7–12; 9/10 outside the reference range.

| Category | G0 train cardinality | Commerce cardinality | Unseen rows | Fixture `other` mapping | Unseen values |
|---|---:|---:|---:|---|---|
| `customer_state` | 27 | 1 | 0/10 | 0/10 mapped | `[]` |
| `customer_zip_prefix` | 7218 | 1 | 10/10 | 10/10 mapped | `["01001"]` |

Serving transform: all vectors finite (10 × 35); ZIP prefixes mapped to the fixture's `other` bucket: 10/10.

## Limits and next evidence

This is a 10-order, one-state/one-ZIP compatible sandbox sample. It does not represent Vietnamese or other live Commerce traffic, and it does not estimate PSI/SMD because the fixture is too small and homogeneous. BRL values were not converted. Purchase month/weekday use `America/Sao_Paulo`; the source timestamp timezone for Olist remains unverified. `est_days` is descriptive sensitivity only; the checked G0 contract and serving bundle do not use it in the primary scored vector.

The serving bundle is a `TECHNICAL_FIXTURE` copied from a `DEVELOPMENT_ONLY` run, with G1 evaluation exposure still `partially_exposed` and protocol status `draft`. Therefore this run does not establish E18 completion, E17 release acceptance, or predictive validity. Next: capture runtime evidence for the two-line quantity scenario above, assess supported-domain inputs without synthetic geography, then collect a larger approved sample before drift statistics.

Artifacts: [snapshot-derived features](commerce_features.csv), [feature comparison](feature_comparison.csv), [summary](e18_summary.json), [input OrderPlaced sample](commerce_orderplaced.json).
