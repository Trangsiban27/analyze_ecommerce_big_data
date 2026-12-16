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
COMMERCE_COMPOSE = ROOT / "compose.commerce.yml"
OLIST_COMPOSE = ROOT / "docker-compose.yml"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t40-mongo-principal-rbac-v1"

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
    failures: list[str] = []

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
            "check": "Olist init script and configure_olist_mongo reconcile roles for existing users",
            "status": "PASS" if all(fragment in olist for fragment in (
                'analyticsDb.updateUser(username, {roles: [{role: "read", db: databaseName}]});',
                'analyticsDb.updateUser("source_approval_service", {roles: [{role: sourceApprovalRole, db: databaseName}]});',
            )) and 'database.command("updateUser", username, pwd=password, roles=roles)' in provisioner else "FAIL",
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
            "check": "Olist analytics database is read-only and source approval audit is append-only",
            "status": "PASS" if (
                'roles: [{ role: "read", db: databaseName }]' in olist
                and 'actions: ["find", "insert", "createCollection"]' in olist
                and '{resource: {db: databaseName, collection: "source_manifest_registry"}, actions: ["find", "update"]}' in olist
                and '{resource: {db: databaseName, collection: "source_manifests"}, actions: ["find", "update"]}' in olist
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
        "audit_id": "v6-t40-mongo-principal-rbac-v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "scope": "Static review of Commerce and Olist Mongo user/role bootstrap and provisioning source; no database connection or mutation.",
        "checks": checks,
        "failures": failures,
        "limitations": [
            "The Commerce audit principal retains find-only access to its three declared event/assessment collections.",
            "The Olist analytics principal uses Mongo's database-wide read role; source approval is a separate collection-scoped principal. API approval, namespace, lineage, and response-field gates remain the application enforcement boundary.",
            "Source configuration does not prove the currently running Mongo users have these effective grants. No Mongo runtime probe was run.",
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
        "`analytics_service` still uses Mongo's built-in database-wide `read` role on `olist`; the source-approval principal is separate and limited to source-manifest registry/manifests/audit collections. Approved namespace, lineage, and response-field restrictions are enforced by the API, not by row-level Mongo privileges.",
        "",
        "This is source evidence only. Effective Mongo grants, Compose startup, and service access remain `NOT_VERIFIED`.",
        "",
        "See [machine-readable checks](mongo_principal_rbac_audit.json).",
        "",
    ]
    (OUTPUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    sources = [
        COMMERCE_BOOTSTRAP, OLIST_BOOTSTRAP, OLIST_PROVISIONER,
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
