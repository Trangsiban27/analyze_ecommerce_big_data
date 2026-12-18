# Isolated UI acceptance stack readiness · v1

**Result:** `READY_FOR_BROWSER_ACCEPTANCE` — a dedicated Compose project is running at `http://127.0.0.1:8099` with separate Commerce Mongo/Kafka volumes.

- Compose project: `olist-mvp-ui-acceptance-20261217`.
- `up -d --build --wait --wait-timeout 180` completed. Customer, Catalog, Order, Payment, Kafka and both Redis services reported healthy; `mongo-init` and `kafka-init` completed. Analytics API, web/Admin, storefront and gateway are running.
- Read-only gateway checks returned `/health` HTTP 200, `/shop/` HTTP 200, and `/admin/catalog` HTTP 200.
- The project-scoped catalog seed completed: 32,951 source products, 3,095 sellers, 34,448 valid listings inserted into the isolated Commerce catalog. No records were written to the shared Commerce stack or Olist Mongo.
- The shared `olist-commerce` project was not restarted. No browser actions or order/catalog mutations were performed in this readiness step.

Browser automation host remains unavailable in CUA inventory, so customer address-save/checkout and Admin catalog browser mutation acceptance are still pending. Keep this isolated project available until that browser run finishes, then tear down only its project resources with `docker compose --env-file .env.commerce -f compose.commerce.yml -p olist-mvp-ui-acceptance-20261217 down -v --remove-orphans`.
