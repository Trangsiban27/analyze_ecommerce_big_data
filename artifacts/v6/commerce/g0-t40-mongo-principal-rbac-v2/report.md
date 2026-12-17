# Mongo principal RBAC · static source audit

**Status:** `PASS_SOURCE_AUDIT`

**Scope:** Commerce `mongo-init` role bootstrap, Olist fresh-volume init script, and `configure_olist_mongo.py`. No Mongo server was contacted or changed.

- Source contracts checked: 14
- Source contracts passed: 14
- Source contracts failed: 0

Existing Commerce service users are reconciled to the declared runtime roles each time the Compose `mongo-init` job runs. The Commerce analytics reader is likewise reset to only `commerce_outbox_reader`. Olist's existing-user path in `configure_olist_mongo.py` replaces the analytics and source-approval roles, and the fresh-volume bootstrap now follows the same rule. Append-only Commerce audit/webhook collections have no `update` or `remove` grant in source.

The active `analytics_service` user on the standalone Olist Mongo uses `olist_analytics_reader`: `find` and `listIndexes` on the audited 36 collections, plus database-level `listCollections`; it has no write actions. The Inspector uses the same scope. Source approval remains a separate collection-scoped principal, and approved namespace, lineage, and response-field restrictions remain application gates.
The Commerce Mongo bootstrap removes the unused legacy `analytics_service@olist` from its local Olist database. This explicit `dropUser` also reconciles existing named volumes, where deleting a create-user entry alone would have left the account behind. `compose.commerce.yml` points the active Analytics API to `ANALYTICS_MONGO_URI` on the separate Olist Mongo.

This is source evidence only. Effective Mongo grants, Compose startup, and service access remain `NOT_VERIFIED` here; see the MVP progress ledger for the separate runtime role verification.

See [machine-readable checks](mongo_principal_rbac_audit.json).
