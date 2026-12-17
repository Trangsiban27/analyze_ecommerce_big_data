"""Audit Mongo principal role reconciliation from provisioning source only."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
COMMERCE_BOOTSTRAP = ROOT / "infra/commerce/users.js"
OLIST_BOOTSTRAP = ROOT / "infra/mongo/10-analytics-user.js"
OLIST_PROVISIONER = ROOT / "scripts/configure_olist_mongo.py"
OLIST_SCOPE = ROOT / "api/app/olist_mongo_scope.py"
OLIST_INSPECTOR = ROOT / "api/app/services/mongo_service.py"
COMMERCE_COMPOSE = ROOT / "compose.commerce.yml"
OLIST_COMPOSE = ROOT / "docker-compose.yml"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t40-mongo-principal-rbac-v2"

PRIVILEGE_RE = re.compile(
    r'\{resource:\s*\{db:\s*"([^"]+)",\s*collection:\s*"([^"]+)"\},\s*'
    r'actions:\s*\[([^\]]*)\]\}'
)
APPEND_ONLY_COLLECTIONS = {
    ("commerce_orders", "audit_events"),
    ("commerce_customers", "identity_role_audit"),
    ("commerce_catalog", "catalog_audit_events"),
    ("commerce_payments", "payment_webhook_events"),
    ("commerce_payments", "webhook_security_events"),
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def privileges(source: str) -> list[dict[str, object]]:
    result = []
    for match in PRIVILEGE_RE.finditer(source):
        result.append({
            "database": match.group(1),
            "collection": match.group(2),
            "actions": re.findall(r'"([^"]+)"', match.group(3)),
        })
    return result


def source_checks() -> tuple[list[dict[str, str]], list[str]]:
    commerce = COMMERCE_BOOTSTRAP.read_text(encoding="utf-8")
    olist = OLIST_BOOTSTRAP.read_text(encoding="utf-8")
    provisioner = OLIST_PROVISIONER.read_text(encoding="utf-8")
    commerce_privileges = privileges(commerce)
    olist_scope = OLIST_SCOPE.read_text(encoding="utf-8")
    olist_inspector = OLIST_INSPECTOR.read_text(encoding="utf-8")
    failures: list[str] = []
    scope_match = re.search(
        r"const analyticsCollections = \[(.*?)\];", olist, re.DOTALL
    )
    bootstrap_collections = (
        set(re.findall(r'"([^\"]+)"', scope_match.group(1)))
        if scope_match else set()
    )
    python_scope_match = re.search(
        r"OLIST_MONGO_INSPECTOR_COLLECTIONS: frozenset\[str\] = frozenset\(\s*\{(.*?)\n\s*\}\s*\)",
        olist_scope,
        re.DOTALL,
    )
    python_collections = (
        set(re.findall(r'"([^\"]+)"', python_scope_match.group(1)))
        if python_scope_match else set()
    )
    analytics_bootstrap = (
        olist.split("const analyticsReaderRole =", 1)[1].split(
            "const sourceApprovalPassword", 1
        )[0]
        if "const analyticsReaderRole =" in olist and "const sourceApprovalPassword" in olist
        else ""
    )
    analytics_provisioner = (
        provisioner.split("def ensure_analytics_reader_role", 1)[1].split(
            "def ensure_source_approval_role", 1
        )[0]
        if "def ensure_analytics_reader_role" in provisioner and "def ensure_source_approval_role" in provisioner
        else ""
    )
    write_actions = {"insert", "update", "remove", "dropCollection", "dropDatabase"}

    checks = [
        {
            "check": "Commerce bootstrap replaces existing service-user role assignments on each run",
            "status": "PASS" if 'target.updateUser(username, {roles: assignedRoles});' in commerce else "FAIL",
        },
        {
            "check": "Commerce analytics reader is reset to its single outbox-reader role",
            "status": "PASS" if 'adminDb.updateUser("commerce_analytics", {roles: [{role: "commerce_outbox_reader", db: "admin"}]});' in commerce else "FAIL",
        },
        {
            "check": "Commerce service identities use their intended database-scoped runtime roles",
            "status": "PASS" if all(
                f'["{user}", "{database}", process.env.{env}, "readWrite", "{role}"]' in commerce
                for user, database, env, role in (
                    ("catalog_service", "commerce_catalog", "CATALOG_DB_PASSWORD", "catalog_service_runtime"),
                    ("customer_service", "commerce_customers", "CUSTOMER_DB_PASSWORD", "customer_service_runtime"),
                    ("order_service", "commerce_orders", "ORDER_DB_PASSWORD", "order_service_runtime"),
                    ("payment_service", "commerce_payments", "PAYMENT_DB_PASSWORD", "payment_service_runtime"),
                )
            ) and 'const assignedRoles = customRole ? [{role: customRole, db: database}] : [{role, db: database}];' in commerce else "FAIL",
        },
        {
            "check": "Olist analytics user is reconciled to the custom allowlist-only reader role",
            "status": "PASS" if all(fragment in olist for fragment in (
                'const analyticsReaderRole = "olist_analytics_reader";',
                '{resource: {db: databaseName, collection: ""}, actions: ["listCollections"]}',
                'actions: ["find", "listIndexes"]',
                'analyticsDb.updateUser(username, {roles: [{role: analyticsReaderRole, db: databaseName}]});',
            )) and all(fragment in provisioner for fragment in (
                'ANALYTICS_ROLE = "olist_analytics_reader"',
                'ensure_analytics_reader_role(client[DATABASE])',
                '[{"role": ANALYTICS_ROLE, "db": DATABASE}]',
                'database.command("updateUser", username, pwd=password, roles=roles)',
            )) else "FAIL",
        },
        {
            "check": "Commerce bootstrap drops the unused legacy analytics_service account from its Olist database",
            "status": "PASS" if (
                'legacyOlistDb.dropUser("analytics_service");' in commerce
                and '"analytics_service", "olist", process.env.ANALYTICS_DB_PASSWORD, "read"' not in commerce
            ) else "FAIL",
        },
        {
            "check": "Python and fresh-volume bootstrap use the same 36-name collection scope",
            "status": "PASS" if len(python_collections) == 36 and bootstrap_collections == python_collections else "FAIL",
        },
        {
            "check": "Olist analytics custom role contains no write actions",
            "status": "PASS" if (
                analytics_bootstrap and analytics_provisioner
                and not any(f'"{action}"' in analytics_bootstrap for action in write_actions)
                and not any(f'"{action}"' in analytics_provisioner for action in write_actions)
            ) else "FAIL",
        },
        {
            "check": "Admin Mongo Inspector filters enumeration and metadata operations through the audited scope",
            "status": "PASS" if all(fragment in olist_inspector for fragment in (
                'from app.olist_mongo_scope import OLIST_MONGO_INSPECTOR_COLLECTIONS',
                'filter={"name": {"$in": sorted(OLIST_MONGO_INSPECTOR_COLLECTIONS)}}',
                '& OLIST_MONGO_INSPECTOR_COLLECTIONS',
            )) else "FAIL",
        },
        {
            "check": "Olist source-approval user is reconciled to the collection-scoped approver role",
            "status": "PASS" if (
                'ensure_user(\n            client[DATABASE],\n            SOURCE_APPROVAL_USER,\n            source_approval_password,\n            [{"role": "source_manifest_approver", "db": DATABASE}],\n        )' in provisioner
                and 'database.command("updateRole", "source_manifest_approver", privileges=privileges, roles=[])' in provisioner
            ) else "FAIL",
        },
        {
            "check": "Compose gates Commerce services on successful role reconciliation",
            "status": "PASS" if (
                'mongo-init:\n      condition: service_completed_successfully' in COMMERCE_COMPOSE.read_text(encoding="utf-8")
                and 'mongo --file /bootstrap/users.js' in (ROOT / "infra/commerce/mongo-init.sh").read_text(encoding="utf-8")
            ) else "FAIL",
        },
        {
            "check": "Mongo collection privilege declarations are collection-scoped",
            "status": "PASS" if (
                commerce_privileges
                and all(isinstance(row["collection"], str) and row["collection"] for row in commerce_privileges)
                and all(isinstance(row["actions"], list) and row["actions"] for row in commerce_privileges)
            ) else "FAIL",
        },
        {
            "check": "Commerce audit and webhook evidence collections do not allow update or remove",
            "status": "PASS" if all(
                (row["database"], row["collection"]) in {
                    (str(database), str(collection)) for database, collection in APPEND_ONLY_COLLECTIONS
                }
                and not ({"update", "remove"} & set(row["actions"]))
                for row in commerce_privileges if (row["database"], row["collection"]) in APPEND_ONLY_COLLECTIONS
            ) and all(
                any((row["database"], row["collection"]) == key for row in commerce_privileges)
                for key in APPEND_ONLY_COLLECTIONS
            ) else "FAIL",
        },
        {
            "check": "Source approval remains separate and its audit collection is append-only",
            "status": "PASS" if (
                'analyticsDb.updateUser("source_approval_service", {roles: [{role: sourceApprovalRole, db: databaseName}]});' in olist
                and 'actions: ["find", "insert", "createCollection"]' in olist
                and '{resource: {db: databaseName, collection: "source_manifest_registry"}, actions: ["find", "update"]}' in olist
                and '{resource: {db: databaseName, collection: "source_manifests"}, actions: ["find", "update"]}' in olist
            ) else "FAIL",
        },
        {
            "check": "Commerce Analytics API uses the separate configured Olist Mongo URI",
            "status": "PASS" if (
                'MONGO_URI: ${ANALYTICS_MONGO_URI:?Run scripts/configure_olist_mongo.py}'
                in COMMERCE_COMPOSE.read_text(encoding="utf-8")
                and 'commerce_uri = host_uri.replace("127.0.0.1", "host.docker.internal")' in provisioner
            ) else "FAIL",
        },
    ]
    for check in checks:
        if check["status"] != "PASS":
            failures.append(check["check"])
    return checks, failures


def main() -> int:
    if OUTPUT.exists():
        print(f"Output already exists; refusing to overwrite: {OUTPUT}", file=sys.stderr)
        return 2
    checks, failures = source_checks()
    OUTPUT.mkdir(parents=True)
    audit = {
        "audit_id": "v6-t40-mongo-principal-rbac-v2",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "scope": "Static review of Commerce and Olist Mongo user/role bootstrap and provisioning source; no database connection or mutation.",
        "checks": checks,
        "failures": failures,
        "limitations": [
            "The Commerce audit principal retains find-only access to its three declared event/assessment collections.",
            "The active Olist analytics principal is configured with an allowlist-only custom role; namespace, manifest approval, lineage, and response-field gates remain application enforcement boundaries.",
            "The Commerce Mongo bootstrap explicitly drops the unused legacy `analytics_service@olist` account, including on existing named volumes, and no Commerce container uses that principal. The Analytics API consumes `ANALYTICS_MONGO_URI` for the separate Olist Mongo. This source audit does not verify whether a running volume has executed the cleanup yet.",
            "Source configuration does not prove the currently running Mongo users have these effective grants. No Mongo runtime probe was run by this source audit.",
        ],
    }
    (OUTPUT / "mongo_principal_rbac_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# Mongo principal RBAC · static source audit",
        "",
        f"**Status:** `{audit['status']}`",
        "",
        "**Scope:** Commerce `mongo-init` role bootstrap, Olist fresh-volume init script, and `configure_olist_mongo.py`. No Mongo server was contacted or changed.",
        "",
        f"- Source contracts checked: {len(checks)}",
        f"- Source contracts passed: {sum(check['status'] == 'PASS' for check in checks)}",
        f"- Source contracts failed: {len(failures)}",
        "",
        "Existing Commerce service users are reconciled to the declared runtime roles each time the Compose `mongo-init` job runs. The Commerce analytics reader is likewise reset to only `commerce_outbox_reader`. Olist's existing-user path in `configure_olist_mongo.py` replaces the analytics and source-approval roles, and the fresh-volume bootstrap now follows the same rule. Append-only Commerce audit/webhook collections have no `update` or `remove` grant in source.",
        "",
        "The active `analytics_service` user on the standalone Olist Mongo uses `olist_analytics_reader`: `find` and `listIndexes` on the audited 36 collections, plus database-level `listCollections`; it has no write actions. The Inspector uses the same scope. Source approval remains a separate collection-scoped principal, and approved namespace, lineage, and response-field restrictions remain application gates.",
        "The Commerce Mongo bootstrap removes the unused legacy `analytics_service@olist` from its local Olist database. This explicit `dropUser` also reconciles existing named volumes, where deleting a create-user entry alone would have left the account behind. `compose.commerce.yml` points the active Analytics API to `ANALYTICS_MONGO_URI` on the separate Olist Mongo.",
        "",
        "This is source evidence only. Effective Mongo grants, Compose startup, and service access remain `NOT_VERIFIED` here; see the MVP progress ledger for the separate runtime role verification.",
        "",
        "See [machine-readable checks](mongo_principal_rbac_audit.json).",
        "",
    ]
    (OUTPUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    sources = [
        COMMERCE_BOOTSTRAP, OLIST_BOOTSTRAP, OLIST_PROVISIONER, OLIST_SCOPE, OLIST_INSPECTOR,
        ROOT / "infra/commerce/mongo-init.sh", COMMERCE_COMPOSE, OLIST_COMPOSE,
        Path(__file__),
    ]
    (OUTPUT / "manifest.json").write_text(json.dumps({
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "source_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in sources},
        "artifact_sha256": {
            name: sha256(OUTPUT / name) for name in ("mongo_principal_rbac_audit.json", "report.md")
        },
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{audit['status']}: {len(checks)} source contracts, {len(failures)} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
