"""Inventory Commerce service route guards with a source-only AST audit."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
SERVICE_FILES = [
    ROOT / "services/catalog/main.py",
    ROOT / "services/customer/main.py",
    ROOT / "services/order/main.py",
    ROOT / "services/payment/main.py",
]
SERVICE_ROUTER_FILES = [
    ROOT / "services/catalog/checkout.py",
    ROOT / "services/order/risk.py",
]
COMMON_SOURCE = ROOT / "services/common/commerce.py"
LOGIN_PAGE_SOURCE = ROOT / "web/src/pages/LoginPage.tsx"
APP_SOURCE = ROOT / "web/src/App.tsx"
ROLE_GUARDS_SOURCE = ROOT / "web/src/components/RoleGuards.tsx"
SHOP_PORTAL_SOURCE = ROOT / "web/src/pages/ShopPortalPage.tsx"
COMMERCE_STOREFRONT_SOURCE = ROOT / "web-user/src/main.tsx"
STOREFRONT_ROLE_ACCESS_SOURCE = ROOT / "web-user/src/roleAccess.ts"
STOREFRONT_CHECKOUT_SOURCE = ROOT / "web-user/src/CheckoutPages.tsx"
STOREFRONT_STAFF_SOURCE = ROOT / "web-user/src/StaffPages.tsx"
T29_AUTH_AUDIT_SOURCE = ROOT / "scripts/run_v6_t29_auth_audit.py"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-commerce-service-rbac-route-audit-v14"

MANUAL_POLICIES = {
    ("GET", "/api/user/catalog/categories"): "PUBLIC_CATALOG_READ",
    ("GET", "/api/user/catalog/products"): "PUBLIC_CATALOG_READ",
    ("GET", "/api/user/catalog/products/{product_id}"): "PUBLIC_CATALOG_READ",
    ("POST", "/api/auth/login"): "PUBLIC_CREDENTIAL_AUTHENTICATION",
    ("POST", "/api/auth/register"): "PUBLIC_CUSTOMER_REGISTRATION",
    ("GET", "/api/auth/demo"): "PUBLIC_DEMO_AVAILABILITY",
    ("POST", "/api/auth/demo"): "LOCAL_DEMO_ORIGIN_GATED",
    ("POST", "/api/auth/logout"): "OPTIONAL_SESSION_REVOCATION",
    ("POST", "/payments/webhooks/provider"): "SIGNED_PROVIDER_WEBHOOK",
}

REQUIRED_GUARDS = {
    ("POST", "/internal/checkout/offers"): {"service_token:catalog.checkout.offers.read"},
    ("POST", "/internal/reservations"): {"service_token:catalog.inventory.reservation.create"},
    ("POST", "/internal/reservations/{order_id}/consume"): {"service_token:catalog.inventory.reservation.consume"},
    ("POST", "/internal/reservations/{order_id}/release"): {"service_token:catalog.inventory.reservation.release"},
    ("POST", "/internal/reservations/{order_id}/restore"): {"service_token:catalog.inventory.reservation.restore"},
    ("GET", "/api/admin/monitoring"): {"permission:risk.read_full"},
    ("GET", "/api/admin/risk-assessments"): {"permission:risk.read_full"},
    ("GET", "/api/admin/orders/{order_id}/risk"): {"permission:risk.read_full"},
    ("GET", "/api/admin/products"): {"permission:catalog.manage", "permission:inventory.manage"},
    ("GET", "/api/admin/products/options"): {"permission:catalog.manage"},
    ("POST", "/api/admin/products"): {"permission:catalog.manage", "permission:inventory.manage"},
    ("PATCH", "/api/admin/products/{product_id}"): {"permission:catalog.manage"},
    ("PATCH", "/api/admin/products/offers/{sku}"): {"permission:catalog.manage"},
    ("GET", "/api/admin/products/{product_id}/audit"): {
        "permission:catalog.manage", "permission:inventory.manage", "permission:audit.read",
    },
    ("PATCH", "/api/admin/inventory/{sku}"): {"permission:inventory.manage"},
    ("GET", "/api/admin/inventory/{sku}/audit"): {"permission:inventory.manage", "permission:audit.read"},
    ("POST", "/api/admin/accounts/{account_id}/roles"): {"permission:identity.roles.manage"},
    ("GET", "/api/admin/accounts/{account_id}/roles/audit"): {"permission:audit.read"},
    ("GET", "/internal/auth/session"): {"service_token:customer.session.resolve"},
    ("GET", "/internal/auth/staff/{account_id}"): {"service_token:customer.staff.read"},
    ("GET", "/internal/auth/admin"): {"session_role:ADMIN"},
    ("GET", "/internal/auth/research"): {"permission:research.read"},
    ("GET", "/internal/customers/{customer_id}/addresses/{address_id}"): {
        "service_token:customer.address.read",
    },
    ("GET", "/api/staff/orders"): {"permission:order.read_assigned"},
    ("GET", "/api/staff/orders/{order_id}"): {"permission:order.read_assigned"},
    ("GET", "/api/staff/orders/{order_id}/risk-summary"): {
        "permission:order.read_assigned", "permission:risk.read_assigned_summary",
    },
    ("POST", "/api/staff/orders/{order_id}/{action}"): {
        "permission:order.read_assigned", "permission:fulfillment.transition_assigned",
    },
    ("GET", "/api/admin/orders"): {"permission:order.admin.read"},
    ("GET", "/api/admin/orders/{order_id}"): {"permission:order.admin.read"},
    ("GET", "/api/admin/orders/{order_id}/events"): {"permission:order.admin.read", "permission:audit.read"},
    ("GET", "/api/admin/orders/{order_id}/audit"): {"permission:order.admin.read", "permission:audit.read"},
    ("POST", "/api/admin/orders/{order_id}/assignment"): {"permission:fulfillment.assignment.manage"},
    ("POST", "/api/admin/orders/{order_id}/{action}"): {"permission:fulfillment.admin.transition"},
    ("GET", "/internal/payments/{order_id}"): {"service_token:payment.status.read"},
    ("GET", "/internal/payments/{order_id}/events"): {"service_token:payment.events.read"},
    ("GET", "/internal/payments/webhooks/security-monitoring"): {
        "service_token:payment.webhook_monitor.read",
    },
    ("PUT", "/internal/payments/{order_id}"): {"service_token:payment.intent.write"},
    ("POST", "/internal/payments/{order_id}/refund"): {"service_token:payment.refund"},
}

PERMISSION_ROLE_CONTRACTS = {
    "USER": {
        "catalog.read_public", "cart.read_own", "cart.write_own", "order.create_own",
        "order.read_own", "review.create_own_delivered",
    },
    "STAFF": {
        "order.read_assigned", "fulfillment.transition_assigned", "risk.read_assigned_summary",
    },
    "ADMIN": {
        "catalog.manage", "inventory.manage", "order.admin.read", "fulfillment.admin.transition",
        "fulfillment.assignment.manage", "risk.read_full", "audit.read", "identity.roles.manage",
    },
    "RESEARCHER": {"research.read", "research.run"},
}


def call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def literal_string(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def permission_from_dependency(dependency: ast.AST) -> set[str]:
    direct_name = call_name(dependency)
    if direct_name == "admin":
        return {"session_role:ADMIN"}
    if direct_name == "customer":
        return {"session_role:USER"}
    if direct_name in {"principal", "local_principal"}:
        return {"session:authenticated"}
    if isinstance(dependency, ast.Call):
        name = call_name(dependency.func)
        if name == "require_permission" and dependency.args:
            value = literal_string(dependency.args[0])
            return {f"permission:{value}"} if value else set()
        if name and name.startswith("require_service_auth") and len(dependency.args) >= 2:
            value = literal_string(dependency.args[1])
            return {f"service_token:{value}"} if value else set()
        if name == "admin":
            return {"session_role:ADMIN"}
        if name == "customer":
            return {"session_role:USER"}
        if name in {"principal", "local_principal"}:
            return {"session:authenticated"}
    return set()


def dependency_guards(node: ast.AST, aliases: dict[str, set[str]]) -> set[str]:
    if isinstance(node, ast.Call) and call_name(node.func) == "Depends" and node.args:
        dependency = node.args[0]
        if isinstance(dependency, ast.Name) and dependency.id in aliases:
            return set(aliases[dependency.id])
        return permission_from_dependency(dependency)
    if isinstance(node, ast.Name) and node.id in aliases:
        return set(aliases[node.id])
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return set().union(*(dependency_guards(item, aliases) for item in node.elts)) if node.elts else set()
    return set()


def module_aliases(tree: ast.Module) -> dict[str, set[str]]:
    aliases: dict[str, set[str]] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        guards = dependency_guards(node.value, aliases)
        for target in node.targets:
            if isinstance(target, ast.Name):
                aliases[target.id] = guards
    return aliases


def function_guards(node: ast.FunctionDef | ast.AsyncFunctionDef, aliases: dict[str, set[str]]) -> set[str]:
    guards: set[str] = set()
    positional_defaults = list(zip(node.args.args[-len(node.args.defaults):], node.args.defaults)) if node.args.defaults else []
    keyword_defaults = list(zip(node.args.kwonlyargs, node.args.kw_defaults))
    for _, default in positional_defaults + keyword_defaults:
        if default is not None:
            guards.update(dependency_guards(default, aliases))
    return guards


def router_defaults(tree: ast.Module, aliases: dict[str, set[str]]) -> tuple[str, set[str]]:
    for node in tree.body:
        if not isinstance(node, ast.Assign) or not any(
            isinstance(target, ast.Name) and target.id == "router" for target in node.targets
        ) or not isinstance(node.value, ast.Call) or call_name(node.value.func) != "APIRouter":
            continue
        prefix = ""
        guards: set[str] = set()
        for keyword in node.value.keywords:
            if keyword.arg == "prefix":
                prefix = literal_string(keyword.value) or ""
            elif keyword.arg == "dependencies":
                guards.update(dependency_guards(keyword.value, aliases))
        return prefix, guards
    return "", set()


def route_records(path: Path) -> list[dict]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    aliases = module_aliases(tree)
    router_prefix, router_guards = router_defaults(tree, aliases)
    records: list[dict] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                continue
            if not isinstance(decorator.func.value, ast.Name) or decorator.func.value.id not in {"app", "router"}:
                continue
            path_value = literal_string(decorator.args[0]) if decorator.args else None
            if path_value is None:
                continue
            guards = function_guards(node, aliases)
            target = decorator.func.value.id
            if target == "router":
                path_value = f"{router_prefix.rstrip('/')}/{path_value.lstrip('/')}"
                guards.update(router_guards)
            for keyword in decorator.keywords:
                if keyword.arg == "dependencies":
                    guards.update(dependency_guards(keyword.value, aliases))
            key = (decorator.func.attr.upper(), path_value)
            manual = MANUAL_POLICIES.get(key)
            records.append({
                "service": path.parent.name,
                "method": key[0],
                "path": key[1],
                "handler": f"{path.relative_to(ROOT).as_posix()}:{node.name}",
                "guards": sorted(guards),
                "manual_policy": manual,
                "status": "GUARDED" if guards else ("EXPLICIT_MANUAL_POLICY" if manual else "UNCLASSIFIED"),
            })
    return records


def common_role_bundles() -> dict[str, set[str]]:
    tree = ast.parse(COMMON_SOURCE.read_text(encoding="utf-8"), filename=str(COMMON_SOURCE))
    assignment = next((
        node.value for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "ROLE_PERMISSIONS" for target in node.targets)
    ), None)
    result: dict[str, set[str]] = {}
    if isinstance(assignment, ast.Dict):
        for key, value in zip(assignment.keys, assignment.values):
            role = literal_string(key)
            call = value
            values = call.args[0] if isinstance(call, ast.Call) and call_name(call.func) == "frozenset" and call.args else None
            if role and isinstance(values, ast.Set):
                result[role] = {item.value for item in values.elts if isinstance(item, ast.Constant) and isinstance(item.value, str)}
            elif role and isinstance(call, ast.Call) and call_name(call.func) == "frozenset" and not call.args:
                result[role] = set()
    return result


def function_source(path: Path, function_name: str) -> str:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    node = next((item for item in tree.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and item.name == function_name), None)
    return ast.unparse(node) if node is not None else ""


def main() -> int:
    records = sorted(
        (record for path in [*SERVICE_FILES, *SERVICE_ROUTER_FILES] for record in route_records(path)),
        key=lambda record: (record["service"], record["path"], record["method"]),
    )
    by_key = {(record["method"], record["path"]): record for record in records}
    failures: list[str] = []
    for key, expected in REQUIRED_GUARDS.items():
        record = by_key.get(key)
        if record is None:
            failures.append(f"missing route {key[0]} {key[1]}")
            continue
        missing = expected - set(record["guards"])
        if missing:
            failures.append(f"{key[0]} {key[1]} missing {sorted(missing)}")
    for record in records:
        if record["status"] == "UNCLASSIFIED":
            failures.append(f"unclassified route {record['method']} {record['path']} ({record['handler']})")
    actual_manual = {(record["method"], record["path"]) for record in records if not record["guards"]}
    expected_manual = set(MANUAL_POLICIES)
    for method, path in sorted(expected_manual - actual_manual):
        failures.append(f"stale public/manual allowlist entry {method} {path}")
    for method, path in sorted(actual_manual - expected_manual):
        failures.append(f"route needs explicit policy classification {method} {path}")

    role_bundles = common_role_bundles()
    assigned_permissions = set().union(*role_bundles.values()) if role_bundles else set()
    used_permissions = {
        guard.removeprefix("permission:")
        for record in records for guard in record["guards"]
        if guard.startswith("permission:")
    }
    for permission in sorted(used_permissions - assigned_permissions):
        failures.append(f"route uses permission absent from all service role bundles: {permission}")
    if not {"USER", "STAFF", "ADMIN", "RESEARCHER"}.issubset(role_bundles):
        failures.append("shared role bundle map is missing one or more core roles")
    role_contract_checks: list[dict[str, str]] = []
    for expected_role, expected_permissions in PERMISSION_ROLE_CONTRACTS.items():
        actual = role_bundles.get(expected_role, set())
        missing = expected_permissions - actual
        misplaced = {
            permission: sorted(role for role, grants in role_bundles.items()
                               if role != expected_role and permission in grants)
            for permission in expected_permissions
        }
        misplaced = {permission: roles for permission, roles in misplaced.items() if roles}
        status = "PASS" if not missing and not misplaced else "FAIL"
        role_contract_checks.append({
            "role": expected_role,
            "status": status,
            "missing_permissions": ",".join(sorted(missing)),
            "misplaced_permissions": json.dumps(misplaced, sort_keys=True),
        })
        if status != "PASS":
            failures.append(f"role bundle does not match {expected_role} permission contract")
    customer_tree = ast.parse(SERVICE_FILES[1].read_text(encoding="utf-8"), filename=str(SERVICE_FILES[1]))
    issue_session_node = next((
        node for node in customer_tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "issue_session"
    ), None)
    issue_session_source = ast.unparse(issue_session_node) if issue_session_node is not None else ""
    researcher_login_check = {
        "check": "admin portal permits ADMIN or RESEARCHER while shop stays USER-only",
        "status": "PASS" if (
            "bool({'ADMIN', 'RESEARCHER'}.intersection(roles))" in issue_session_source
            and "else 'USER' in roles" in issue_session_source
            and "if not portal_allowed" in issue_session_source
        ) else "FAIL",
    }
    if researcher_login_check["status"] != "PASS":
        failures.append(f"login portal role contract failed: {researcher_login_check['check']}")

    t29_auth_audit_source = T29_AUTH_AUDIT_SOURCE.read_text(encoding="utf-8")
    t29_auth_audit_role_check = {
        "check": "T29 auth audit generator checks additive-role portal and shared guards",
        "status": "PASS" if (
            "g0-t29-auth-rbac-v2" in t29_auth_audit_source
            and 'bool({"ADMIN", "RESEARCHER"}.intersection(roles))' in t29_auth_audit_source
            and 'else "USER" in roles' in t29_auth_audit_source
            and 'if not has_role(claims, "ADMIN"):' in t29_auth_audit_source
            and 'if not has_role(claims, "USER"):' in t29_auth_audit_source
            and 'account["role"] != ("ADMIN" if payload.portal == "admin" else "USER")' not in t29_auth_audit_source
        ) else "FAIL",
    }
    if t29_auth_audit_role_check["status"] != "PASS":
        failures.append(f"T29 auth audit generator contract failed: {t29_auth_audit_role_check['check']}")

    account_claims_source = function_source(SERVICE_FILES[1], "account_claims")
    internal_staff_source = function_source(SERVICE_FILES[1], "internal_staff")
    active_staff_source = function_source(SERVICE_FILES[2], "active_staff")
    identity_status_checks = [
        {
            "check": "Customer identity status is checked for USER in the normalized role union",
            "status": "PASS" if (
                "roles = normalize_account_roles(record)" in account_claims_source
                and "has_user_role = 'USER' in roles" in account_claims_source
                and "if has_user_role else {}" in account_claims_source
                and "if has_user_role else 'ACTIVE'" in account_claims_source
            ) else "FAIL",
        },
        {
            "check": "USER identity status has no ACTIVE fallback and unknown values fail closed",
            "status": "PASS" if (
                "if account_status not in {'ACTIVE', 'BLOCKED'}:" in account_claims_source
                and "raise ApiError(503, 'IDENTITY_STATUS_UNAVAILABLE'" in account_claims_source
            ) else "FAIL",
        },
        {
            "check": "Staff directory uses normalized roles and checks USER profile status when USER is assigned",
            "status": "PASS" if (
                "roles = normalize_account_roles(account)" in internal_staff_source
                and "if 'STAFF' not in roles:" in internal_staff_source
                and "if 'USER' in roles:" in internal_staff_source
                and "if profile.get('account_status') != 'ACTIVE':" in internal_staff_source
            ) else "FAIL",
        },
        {
            "check": "Staff service denies missing or non-ACTIVE identity status",
            "status": "PASS" if (
                "if claims.get('account_status') != 'ACTIVE':" in active_staff_source
            ) else "FAIL",
        },
    ]
    for check in identity_status_checks:
        if check["status"] != "PASS":
            failures.append(f"identity status contract failed: {check['check']}")

    login_page_source = LOGIN_PAGE_SOURCE.read_text(encoding="utf-8")
    app_source = APP_SOURCE.read_text(encoding="utf-8")
    role_guards_source = ROLE_GUARDS_SOURCE.read_text(encoding="utf-8")
    shop_portal_source = SHOP_PORTAL_SOURCE.read_text(encoding="utf-8")
    commerce_storefront_source = COMMERCE_STOREFRONT_SOURCE.read_text(encoding="utf-8")
    storefront_role_access_source = STOREFRONT_ROLE_ACCESS_SOURCE.read_text(encoding="utf-8")
    storefront_checkout_source = STOREFRONT_CHECKOUT_SOURCE.read_text(encoding="utf-8")
    storefront_staff_source = STOREFRONT_STAFF_SOURCE.read_text(encoding="utf-8")
    researcher_navigation_check = {
        "check": "Role-aware login/session navigation and frontend guards match multi-role RBAC",
        "status": "PASS" if (
            "user: AuthUser" in login_page_source
            and "const isResearcher = user.role === 'RESEARCHER' || user.roles?.includes('RESEARCHER') === true" in login_page_source
            and "'/admin/research/analytics/ml-r'" in login_page_source
            and "researchTarget ? !isResearcher : !isAdmin" in login_page_source
            and "resolveSafeRedirect(redirectTarget, result.portal, result.user)" in login_page_source
            and "session.user.roles?.includes('RESEARCHER')" in login_page_source
            and "<RequireAdmin>" in app_source and "<RequireResearcher>" in app_source
            and "const hasAdminRole = session.user.role === 'ADMIN'" in role_guards_source
            and "session.user.roles?.includes('ADMIN') === true" in role_guards_source
            and "if (!hasAdminRole)" in role_guards_source
            and "Mở không gian nghiên cứu" in role_guards_source
            and 'to="/research/analytics/ml-r"' in role_guards_source
        ) else "FAIL",
    }
    if researcher_navigation_check["status"] != "PASS":
        failures.append(f"Researcher portal navigation contract failed: {researcher_navigation_check['check']}")

    shop_role_navigation_check = {
        "check": "Shop portal navigation recognizes ADMIN and RESEARCHER in primary or additive roles",
        "status": "PASS" if (
            "session.user.role === 'ADMIN' || session.user.roles?.includes('ADMIN')" in shop_portal_source
            and "session.user.role === 'RESEARCHER' || session.user.roles?.includes('RESEARCHER')" in shop_portal_source
            and 'to="/research/analytics/ml-r"' in shop_portal_source
        ) else "FAIL",
    }
    if shop_role_navigation_check["status"] != "PASS":
        failures.append(f"Shop portal role navigation contract failed: {shop_role_navigation_check['check']}")

    commerce_storefront_role_navigation_check = {
        "check": "Commerce storefront preserves signed-in state and renders destinations from the full role set",
        "status": "PASS" if (
            "const hasUserRole = hasRole(sessionUser, 'USER')" in commerce_storefront_source
            and "const hasStaffRole = hasRole(sessionUser, 'STAFF')" in commerce_storefront_source
            and "const hasAdminRole = hasRole(sessionUser, 'ADMIN')" in commerce_storefront_source
            and "const hasResearcherRole = hasRole(sessionUser, 'RESEARCHER')" in commerce_storefront_source
            and "{sessionUser ? (" in commerce_storefront_source
            and 'href="/admin/"' in commerce_storefront_source
            and 'href="/admin/research/analytics/ml-r"' in commerce_storefront_source
            and 'to="/staff"' in commerce_storefront_source
        ) else "FAIL",
    }
    if commerce_storefront_role_navigation_check["status"] != "PASS":
        failures.append(f"Commerce storefront role navigation contract failed: {commerce_storefront_role_navigation_check['check']}")

    commerce_storefront_role_access_check = {
        "check": "Commerce storefront shopper, staff, and workspace gates evaluate primary plus additive roles",
        "status": "PASS" if (
            "return user?.role === role || user?.roles?.includes(role) === true" in storefront_role_access_source
            and "hasRole(sessionUser, 'USER')" in commerce_storefront_source
            and "hasRole(sessionUser, 'STAFF')" in commerce_storefront_source
            and "hasRole(sessionUser, 'ADMIN')" in commerce_storefront_source
            and "hasRole(sessionUser, 'RESEARCHER')" in commerce_storefront_source
            and "hasRole(session.data?.user, 'USER')" in commerce_storefront_source
            and "hasRole(session.data.user, 'USER')" in commerce_storefront_source
            and "if (!hasRole(user, 'USER'))" in storefront_checkout_source
            and "if (!hasRole(user, 'STAFF'))" in storefront_staff_source
            and "Chưa có quyền mua hàng" in storefront_checkout_source
            and 'const sessionNeedsLogin = session.error instanceof ApiRequestError && session.error.status === 401' in commerce_storefront_source
        ) else "FAIL",
    }
    if commerce_storefront_role_access_check["status"] != "PASS":
        failures.append(f"Commerce storefront role-access contract failed: {commerce_storefront_role_access_check['check']}")

    if OUTPUT.exists():
        print(f"Output already exists; refusing to overwrite: {OUTPUT}", file=sys.stderr)
        return 2
    OUTPUT.mkdir(parents=True)
    audit = {
        "audit_id": "v6-commerce-service-rbac-route-audit-v14",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "scope": "Static AST inventory of Commerce routes declared in four service main.py files and the two APIRouter modules mounted by Catalog and Order; includes effective router prefixes and router-level dependencies; no service or database access.",
        "route_count": len(records),
        "direct_main_route_count": sum(record["handler"].split(":", 1)[0].endswith("/main.py") for record in records),
        "included_router_route_count": sum(record["handler"].split(":", 1)[0] in {
            "services/catalog/checkout.py", "services/order/risk.py",
        } for record in records),
        "guarded_route_count": sum(record["status"] == "GUARDED" for record in records),
        "explicit_manual_policy_route_count": sum(record["status"] == "EXPLICIT_MANUAL_POLICY" for record in records),
        "unclassified_route_count": sum(record["status"] == "UNCLASSIFIED" for record in records),
        "required_guard_contract_count": len(REQUIRED_GUARDS),
        "role_bundles": {role: sorted(permissions) for role, permissions in sorted(role_bundles.items())},
        "role_contract_checks": role_contract_checks,
        "login_portal_contract_check": researcher_login_check,
        "t29_auth_audit_generator_role_check": t29_auth_audit_role_check,
        "identity_status_contract_checks": identity_status_checks,
        "researcher_navigation_contract_check": researcher_navigation_check,
        "shop_role_navigation_contract_check": shop_role_navigation_check,
        "commerce_storefront_role_navigation_contract_check": commerce_storefront_role_navigation_check,
        "commerce_storefront_role_access_check": commerce_storefront_role_access_check,
        "route_permissions_missing_from_role_bundles": sorted(used_permissions - assigned_permissions),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "failures": failures,
        "routes": records,
        "limitations": [
            "The inventory covers source-declared route dependencies; it does not prove identity, token, MongoDB, gateway, or browser behavior at runtime.",
            "The explicit public/manual policy list needs review when route paths or semantics change.",
            "Inherited /health/live and /health/ready handlers are defined by services/common/commerce.py and are public operational probes.",
        ],
    }
    (OUTPUT / "commerce_service_rbac_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# Commerce service route RBAC · static source audit",
        "",
        f"**Status:** `{audit['status']}`",
        "",
        "**Scope:** AST inventory of route declarations in four Commerce service `main.py` files plus the Catalog checkout and Order risk `APIRouter` modules mounted by those services. Effective router prefixes and router-level dependencies are included. No service, MongoDB, or browser was contacted.",
        "",
        f"- Routes inventoried: {len(records)}",
        f"- Direct service `main.py` routes: {audit['direct_main_route_count']}",
        f"- Routes from mounted Catalog/Order `APIRouter` modules: {audit['included_router_route_count']}",
        f"- Routes with permission, session-role, or service-token guards: {audit['guarded_route_count']}",
        f"- Explicit public/handler-policy routes: {audit['explicit_manual_policy_route_count']}",
        f"- Unclassified routes: {audit['unclassified_route_count']}",
        f"- Sensitive route contracts checked: {len(REQUIRED_GUARDS)}",
        f"- Route permissions missing from shared role bundles: {len(used_permissions - assigned_permissions)}",
        f"- Role-specific permission bundle contracts checked: {len(role_contract_checks)}",
        "- Researcher login portal contract checked: 1",
        "- T29 auth audit generator additive-role compatibility contracts checked: 1",
        f"- Identity-status fail-closed contracts checked: {len(identity_status_checks)}",
        "- Researcher portal navigation contracts checked: 1",
        "- Shop portal additive-role navigation contracts checked: 1",
        "- Deployed Commerce storefront full-role-set navigation contracts checked: 1",
        "- Deployed Commerce storefront role-access contracts checked: 1",
        "",
        "The inventory includes mounted Catalog checkout/reservation service-token routes and Order risk Admin routes, applying APIRouter prefixes and router-level dependencies. Admin product/inventory and audit routes, customer role management, Staff assignment/fulfillment, order ownership, and issuer/scope-bound payment and Customer service calls are included. Role-specific grants for USER, STAFF, ADMIN, and RESEARCHER are checked for both missing and misplaced permissions. Researcher-only login and an existing Researcher session land inside the Researcher-guarded workspace; role-aware redirects do not send that account into Admin-only routes. Frontend Admin guards, Shop Portal navigation, and the deployed Commerce storefront recognize the complete additive role set just as backend role checks do, while each signed-in role retains a visible session/logout state. Storefront cart/order/profile, purchase, and Staff gates use the same primary-plus-additive role union; signed-in non-customer accounts receive an access notice instead of being sent back through shop login. Identity claims and Staff eligibility reject missing or unknown USER account status instead of defaulting it to ACTIVE. Public catalog reads, login/registration/demo entrypoints, stateless or optional-session logout, and the signed provider webhook have explicit policy labels.",
        "",
        "This is source-level evidence only; T29/T40 runtime identity, gateway, token, and Mongo authorization remain `NOT_VERIFIED`.",
        "",
        "See [machine-readable route inventory](commerce_service_rbac_audit.json).",
        "",
    ]
    (OUTPUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    sources = [*SERVICE_FILES, *SERVICE_ROUTER_FILES, COMMON_SOURCE, LOGIN_PAGE_SOURCE, APP_SOURCE, ROLE_GUARDS_SOURCE,
               SHOP_PORTAL_SOURCE, COMMERCE_STOREFRONT_SOURCE, STOREFRONT_ROLE_ACCESS_SOURCE,
               STOREFRONT_CHECKOUT_SOURCE, STOREFRONT_STAFF_SOURCE, T29_AUTH_AUDIT_SOURCE, Path(__file__)]
    (OUTPUT / "manifest.json").write_text(json.dumps({
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "source_sha256": {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in sources},
        "artifact_sha256": {
            name: hashlib.sha256((OUTPUT / name).read_bytes()).hexdigest()
            for name in ("commerce_service_rbac_audit.json", "report.md")
        },
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{audit['status']}: {len(records)} routes, {len(failures)} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
