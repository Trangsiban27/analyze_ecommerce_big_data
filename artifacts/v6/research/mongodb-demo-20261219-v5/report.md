# MongoDB query demo — approved Olist snapshot

**Status:** `PASS_READ_ONLY_DEMO`<br>
**Identity:** `analytics_service` on `olist`<br>
**Lineage:** repair `08901c8f5be346f9825c966a4f36670d`, data version `1`, source digest `c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110`<br>
**Writes:** none attempted

## Demonstration queries

| ID | Collection | Purpose | Result rows | Index reported by explain | Docs examined | Keys examined | One-run execution ms |
|---|---|---|---:|---|---:|---:|---:|
| M1 | `clean_orders` | Count delivered orders by buyer state for a fixed purchase-date interval. | 5 | order_status_1, timestamps.purchase_1 | 12459 | 12459 | 21 |
| M2 | `clean_sellers` | Count seller records by city in São Paulo state. | 5 | state_1_city_1 | 0 | 1849 | 0 |
| M3 | `clean_geo_zip` | Count ZIP centroid records within 100 km of São Paulo using the 2dsphere index. | 1 | location_2dsphere | 4979 | 5471 | 11 |

M1 groups delivered orders by buyer state within a fixed purchase-date interval. M2 filters sellers to state SP and groups by city. M3 uses `$geoNear` on the `location` field and counts ZIP-centroid records within 100 km of São Paulo. Results are aggregate-only. Full pipelines, sample result rows, observed `executionStats`, and query-plan hashes are in [`mongo_queries.json`](mongo_queries.json).

## Notes

- The runner checks the authenticated principal and requires an approved, unlocked Olist registry before reading.
- M1 uses stored calendar timestamps. It makes no claim about source timezone.
- Explain timings are a single local observation, not performance evidence or SLA. An explain plan can vary with MongoDB version/data statistics; inspect `indexes_used`, keys/documents examined and `plan_stages` together.
- No order/seller/customer IDs, ZIP prefixes or result coordinates are emitted. M3 stores only the public São Paulo reference point in its query pipeline.
