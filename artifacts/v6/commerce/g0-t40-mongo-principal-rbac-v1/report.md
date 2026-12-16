# Mongo principal RBAC · static source audit

**Status:** `PASS_SOURCE_AUDIT`

**Scope:** Commerce `mongo-init` role bootstrap, Olist fresh-volume init script, and `configure_olist_mongo.py`. No Mongo server was contacted or changed.

- Source contracts checked: 9
- Source contracts passed: 9
- Source contracts failed: 0

Existing Commerce service users are reconciled to the declared runtime roles each time the Compose `mongo-init` job runs. The Commerce analytics reader is likewise reset to only `commerce_outbox_reader`. Olist's existing-user path in `configure_olist_mongo.py` replaces the analytics and source-approval roles, and the fresh-volume bootstrap now follows the same rule. Append-only Commerce audit/webhook collections have no `update` or `remove` grant in source.

`analytics_service` still uses Mongo's built-in database-wide `read` role on `olist`; the source-approval principal is separate and limited to source-manifest registry/manifests/audit collections. Approved namespace, lineage, and response-field restrictions are enforced by the API, not by row-level Mongo privileges.

This is source evidence only. Effective Mongo grants, Compose startup, and service access remain `NOT_VERIFIED`.

See [machine-readable checks](mongo_principal_rbac_audit.json).
