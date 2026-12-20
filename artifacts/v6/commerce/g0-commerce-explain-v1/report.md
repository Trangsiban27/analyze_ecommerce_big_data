# Commerce MongoDB workload explain

**Status: `PARTIAL_LIVE_EXPLAIN_CAPTURED`**

Captured read-only `explain("executionStats")` from the isolated `olist-commerce` MongoDB through the catalog, customer, and order service containers, using each service's existing scoped URI. The script issues only `ping`, `count`, `find`, and `explain` commands. No Mongo documents or indexes were changed.

## Findings

| Workload | Result | Winning index/stages | Notes |
|---|---|---|---|
| Admin catalog first page | 25 returned; 25 keys and 25 documents examined | `admin_newest`, `IXSCAN → FETCH → LIMIT` | No blocking `SORT` |
| Admin catalog offset at 1,200 | 25 returned; 1,225 keys and 25 documents examined | `admin_newest`, includes `SKIP` | No blocking `SORT` |
| Admin catalog keyset after deep boundary | 25 returned; 25 keys and 25 documents examined | `admin_newest`, `IXSCAN` with `SORT_MERGE/SUBPLAN` stages | No blocking `SORT`; range page examines fewer keys than offset |
| Shop catalog first page (`visible=true`) | 25 returned; 25 keys and 25 documents examined | `newest`, `IXSCAN → FETCH → LIMIT` | No blocking `SORT` |
| Shop catalog offset at 1,200 | 25 returned; 1,225 keys and 1,225 documents examined | `newest`, includes `SKIP` | Offset reads through skipped matching documents |
| Shop catalog keyset after deep boundary | 25 returned; 25 keys and 25 documents examined | `admin_newest` and `newest`, with `SORT_MERGE` | No blocking `SORT`; 25 keys examined |
| Admin customers, all / active | 2 returned for each query; 2 keys and 2 documents examined | `customer_created` / `customer_status` | Only two customer documents exist; a deep page is not applicable |
| Admin orders, all / observed status | 10 returned for each query; 10 keys and 10 documents examined | `admin_created` / `status_created` | Only ten order documents exist; a deep page is not applicable |

The detailed values, including execution time and all planner stages, are in [execution_stats.json](execution_stats.json). Per-service captures are retained alongside it. Execution times are single-run Mongo explain timings and are not a repeatable latency benchmark. Customer/order deep-page plans are `NOT_ENOUGH_DATA`, rather than a performance pass.

## Workload shapes

The runner mirrors the service handlers:

- Admin and Shop catalog lists on `commerce_catalog.catalog_listings`, sorted by `published_at DESC, _id DESC`.
- Admin customer lists on `commerce_customers.customers`, sorted by `created_at DESC, _id DESC` (all and active customers).
- Admin order lists on `commerce_orders.orders`, sorted by `created_at DESC, _id DESC` (all orders and a status value observed from the collection; the selected value is not stored).
- Where enough rows exist, first page, deep offset page and keyset page after the deep offset boundary. Page size is 24 plus one lookahead row, matching service list handlers.

## Execution environment

The initial host Docker check was denied by the sandbox (`permission denied` on the Docker socket). After read-only Docker access became available, the stack was confirmed running and queries were run inside its service containers. MongoDB is not host-published. Only the public gateway port is mapped to the host. Connection string values were neither printed nor saved.

## Rerun

From the project root with Docker access, the runner can be streamed into each service's Python process so it uses that container's scoped `MONGO_URI` without copying the URI into artifacts:

```bash
docker compose --env-file .env.commerce -f compose.commerce.yml exec -T catalog python - --scope catalog --output - < scripts/audit_commerce_explain.py
docker compose --env-file .env.commerce -f compose.commerce.yml exec -T customer python - --scope customer --output - < scripts/audit_commerce_explain.py
docker compose --env-file .env.commerce -f compose.commerce.yml exec -T order python - --scope order --output - < scripts/audit_commerce_explain.py
```

Redirect stdout to a new versioned JSON file to preserve each run. The runner refuses to overwrite a selected output file when it writes directly to disk.

## Source references

- Catalog query and sort: `services/catalog/main.py`; indexes: `services/catalog/catalog_data.py`.
- Customer Admin query and sort: `services/customer/main.py`.
- Order Admin query and sort: `services/order/main.py`.
- Required first/deep-page explain fields and offset comparison: `spec/olist-commerce-microservices.md` §6.2.

No indexes were added, no Commerce records were changed, and no tests were run.
