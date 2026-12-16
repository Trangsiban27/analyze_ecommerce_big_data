"""Inventory API routes and fail when a route has no declared access policy.

This is a source audit only. It does not import the FastAPI app or contact services.
"""

from __future__ import annotations

import ast
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
ROUTERS = ROOT / "api/app/routers"
AUTHZ_SOURCE = ROOT / "api/app/authz.py"
RESEARCH_SCOPE_SOURCE = ROOT / "api/app/research_scope.py"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-api-route-guard-coverage-v3"

# These endpoints intentionally authenticate in their function body, serve health,
# or implement stateless logout. Any new unguarded endpoint must be reviewed here.
MANUAL_POLICIES = {
    ("POST", "/auth/login"): "DEMO_LOGIN_GATED_IN_HANDLER",
    ("POST", "/auth/oidc"): "DEMO_OIDC_GATED_IN_HANDLER",
    ("GET", "/auth/me"): "BEARER_VERIFIED_IN_HANDLER",
    ("POST", "/auth/checkout-check"): "BEARER_VERIFIED_IN_HANDLER",
    ("POST", "/auth/logout"): "STATELESS_LOGOUT",
    ("GET", "/health"): "PUBLIC_HEALTH",
}

REQUIRED_ROUTE_GUARDS = {
    ("GET", "/orders"): {"permission:research.read"},
    ("GET", "/orders/{order_id}"): {
        "permission:research.read", "permission:research.order_detail",
    },
    ("GET", "/orders/export"): {
        "permission:research.read", "permission:research.export",
    },
    ("GET", "/explain/{order_id}"): {
        "permission:research.read", "permission:research.order_detail",
    },
    ("POST", "/predict"): {"permission:research.run"},
    ("GET", "/admin/source-manifests/current"): {
        "permission:research.source.approve",
    },
    ("GET", "/admin/source-manifests/audit"): {"permission:audit.read"},
    ("POST", "/admin/source-manifests/{run_id}/approve"): {
        "permission:research.source.approve",
    },
    ("POST", "/admin/source-manifests/{run_id}/revoke"): {
        "permission:research.source.approve",
    },
    ("POST", "/internal/commerce-risk/score"): {"service_token:risk.score.run"},
    ("GET", "/internal/commerce-risk/status"): {
        "service_token:risk.bundle.status.read",
    },
    ("GET", "/system/cache-stats"): {"permission:order.admin.read"},
    ("GET", "/system/mongo-overview"): {"permission:order.admin.read"},
    ("GET", "/stats/commerce-batch"): {"permission:order.admin.read"},
}


def call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def literal_string(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def guard_from_expr(node: ast.AST) -> set[str]:
    """Extract named Depends(require_permission(...)) style declarations."""
    found: set[str] = set()
    if isinstance(node, ast.Call) and call_name(node.func) == "Depends" and node.args:
        dependency = node.args[0]
        if isinstance(dependency, ast.Call) and dependency.args:
            kind = call_name(dependency.func)
            value = literal_string(dependency.args[0])
            if kind == "require_permission" and value:
                found.add(f"permission:{value}")
            elif kind == "require_service_token" and value:
                found.add(f"service_token:{value}")
    return found


def guards_in_keyword(call: ast.Call, name: str) -> set[str]:
    keyword = next((item for item in call.keywords if item.arg == name), None)
    if keyword is None or not isinstance(keyword.value, (ast.List, ast.Tuple, ast.Set)):
        return set()
    guards: set[str] = set()
    for item in keyword.value.elts:
        guards.update(guard_from_expr(item))
    return guards


def module_router_policy(tree: ast.Module) -> tuple[str, set[str]]:
    for statement in tree.body:
        if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
            continue
        targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
        if not any(isinstance(target, ast.Name) and target.id == "router" for target in targets):
            continue
        value = statement.value
        if not isinstance(value, ast.Call) or call_name(value.func) != "APIRouter":
            continue
        prefix = next((literal_string(item.value) for item in value.keywords if item.arg == "prefix"), "") or ""
        return prefix.rstrip("/"), guards_in_keyword(value, "dependencies")
    return "", set()


def route_records(path: Path) -> list[dict]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    prefix, inherited_guards = module_router_policy(tree)
    records: list[dict] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                continue
            if not isinstance(decorator.func.value, ast.Name) or decorator.func.value.id not in {"router", "app"}:
                continue
            route_path = literal_string(decorator.args[0]) if decorator.args else ""
            if route_path is None:
                continue
            if route_path in {"", "/"}:
                full_path = prefix or "/"
            else:
                full_path = f"{prefix}/{route_path.lstrip('/')}" if prefix else f"/{route_path.lstrip('/')}"
            method = decorator.func.attr.upper()
            guards = set(inherited_guards)
            guards.update(guards_in_keyword(decorator, "dependencies"))
            for argument in node.args.args + node.args.kwonlyargs:
                default_index = argument.arg
                defaults = list(zip(node.args.args[-len(node.args.defaults):], node.args.defaults)) if node.args.defaults else []
                defaults.extend(zip(node.args.kwonlyargs, node.args.kw_defaults))
                for default_argument, default_value in defaults:
                    if default_argument.arg == default_index and default_value is not None:
                        guards.update(guard_from_expr(default_value))
            key = (method, full_path)
            manual_policy = MANUAL_POLICIES.get(key)
            records.append({
                "method": method,
                "path": full_path,
                "handler": f"{path.relative_to(ROOT).as_posix()}:{node.name}",
                "guards": sorted(guards),
                "manual_policy": manual_policy,
                "status": "GUARDED" if guards else ("EXPLICIT_MANUAL_POLICY" if manual_policy else "UNCLASSIFIED"),
            })
    return records


def string_set(node: ast.AST) -> set[str] | None:
    if not isinstance(node, ast.Call) or call_name(node.func) != "frozenset":
        return None
    if not node.args:
        return set()
    values = node.args[0]
    if not isinstance(values, (ast.Set, ast.List, ast.Tuple)):
        return None
    if any(not isinstance(value, ast.Constant) or not isinstance(value.value, str) for value in values.elts):
        return None
    return {value.value for value in values.elts}


def assigned_frozenset(tree: ast.Module, name: str) -> set[str] | None:
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in node.targets
        ):
            return string_set(node.value)
    return None


def role_bundle_audit() -> tuple[dict[str, list[str]], set[str] | None, list[dict[str, str]]]:
    source = AUTHZ_SOURCE.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(AUTHZ_SOURCE))
    role_bundles: dict[str, list[str]] = {}
    role_node = next((
        node.value for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "ROLE_PERMISSIONS" for target in node.targets)
    ), None)
    if isinstance(role_node, ast.Dict):
        for key, value in zip(role_node.keys, role_node.values):
            role = literal_string(key)
            permissions = string_set(value)
            if role is not None and permissions is not None:
                role_bundles[role] = sorted(permissions)
    research_permissions = assigned_frozenset(tree, "RESEARCH_PERMISSIONS")
    bundle_sets = {role: set(permissions) for role, permissions in role_bundles.items()}
    all_granted = set().union(*bundle_sets.values()) if bundle_sets else set()
    checks = [
        {
            "check": "RESEARCHER receives only base research read/run permissions",
            "status": "PASS" if (
                bundle_sets.get("RESEARCHER", set()) == {"research.read", "research.run"}
                and all(not ({"research.read", "research.run"} & bundle_sets.get(role, set()))
                        for role in ("USER", "STAFF", "ADMIN"))
            ) else "FAIL",
        },
        {
            "check": "order detail and export are scope-bound but ungranted by every role",
            "status": "PASS" if (
                research_permissions is not None
                and {"research.order_detail", "research.export"}.issubset(research_permissions)
                and not ({"research.order_detail", "research.export"} & all_granted)
            ) else "FAIL",
        },
        {
            "check": "source approval is granted only to ADMIN",
            "status": "PASS" if (
                "research.source.approve" in bundle_sets.get("ADMIN", set())
                and all("research.source.approve" not in bundle_sets.get(role, set())
                        for role in ("USER", "STAFF", "RESEARCHER"))
            ) else "FAIL",
        },
        {
            "check": "research permission evaluation requires the approved namespace",
            "status": "PASS" if (
                'RESEARCHER_SCOPES if "RESEARCHER" in roles_from_claims(claims) else frozenset()' in source
                and "if permission in RESEARCH_PERMISSIONS:" in source
                and "RESEARCH_NAMESPACE not in scopes" in source
            ) else "FAIL",
        },
        {
            "check": "identity status must equal ACTIVE before deriving research scope",
            "status": "PASS" if (
                'account_status = claims.get("account_status")' in source
                and 'if account_status != "ACTIVE":' in source
            ) else "FAIL",
        },
        {
            "check": "the shared Researcher namespace is the selected Olist MVP scope",
            "status": "PASS" if (
                'RESEARCH_NAMESPACE = "olist-approved"' in RESEARCH_SCOPE_SOURCE.read_text(encoding="utf-8")
                and 'RESEARCHER_SCOPES = frozenset({RESEARCH_NAMESPACE})'
                in RESEARCH_SCOPE_SOURCE.read_text(encoding="utf-8")
            ) else "FAIL",
        },
    ]
    return role_bundles, research_permissions, checks


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    records = sorted(
        (record for path in sorted(ROUTERS.glob("*.py")) for record in route_records(path)),
        key=lambda record: (record["path"], record["method"]),
    )
    by_key = {(record["method"], record["path"]): record for record in records}
    failures: list[str] = []
    for key, required in REQUIRED_ROUTE_GUARDS.items():
        record = by_key.get(key)
        if record is None:
            failures.append(f"missing route {key[0]} {key[1]}")
            continue
        missing = required - set(record["guards"])
        if missing:
            failures.append(f"{key[0]} {key[1]} missing guards {sorted(missing)}")
    for record in records:
        if record["status"] == "UNCLASSIFIED":
            failures.append(f"unclassified route {record['method']} {record['path']} ({record['handler']})")
    actual_manual = {
        (record["method"], record["path"])
        for record in records
        if not record["guards"]
    }
    expected_manual = set(MANUAL_POLICIES)
    for method, path in sorted(expected_manual - actual_manual):
        failures.append(f"stale manual-policy entry {method} {path}")
    for method, path in sorted(actual_manual - expected_manual):
        failures.append(f"unguarded route is missing manual-policy entry {method} {path}")
    role_bundles, research_permissions, rbac_checks = role_bundle_audit()
    failures.extend(
        f"RBAC contract failed: {check['check']}"
        for check in rbac_checks if check["status"] != "PASS"
    )

    if OUTPUT.exists():
        print(f"Output already exists; refusing to overwrite: {OUTPUT}", file=sys.stderr)
        return 2
    OUTPUT.mkdir(parents=True)
    audit = {
        "audit_id": "v6-api-route-guard-coverage-v3",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "scope": "Static AST inventory of api/app/routers; no FastAPI import, service call, or runtime claim.",
        "route_count": len(records),
        "guarded_route_count": sum(record["status"] == "GUARDED" for record in records),
        "explicit_manual_policy_route_count": sum(record["status"] == "EXPLICIT_MANUAL_POLICY" for record in records),
        "unclassified_route_count": sum(record["status"] == "UNCLASSIFIED" for record in records),
        "required_contract_count": len(REQUIRED_ROUTE_GUARDS),
        "role_bundles": role_bundles,
        "research_permissions": sorted(research_permissions or set()),
        "rbac_contract_checks": rbac_checks,
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "failures": failures,
        "routes": records,
        "limitations": [
            "Source declarations do not prove FastAPI dependency execution, identity-service behavior, or database authorization at runtime.",
            "The manual-policy allowlist requires human review when endpoints are added or their semantics change.",
        ],
    }
    (OUTPUT / "route_guard_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    summary = "\n".join([
        "# API route guard coverage · static source audit",
        "",
        "**Status:** `" + audit["status"] + "`",
        "",
        "**Scope:** AST inventory of FastAPI route declarations in `api/app/routers/`; no service, database, or browser was contacted.",
        "",
        f"- Routes inventoried: {len(records)}",
        f"- Routes with declared permission/service-token dependency: {audit['guarded_route_count']}",
        f"- Explicit handler/public policy entries: {audit['explicit_manual_policy_route_count']}",
        f"- Unclassified routes: {audit['unclassified_route_count']}",
        f"- Sensitive route contracts checked: {len(REQUIRED_ROUTE_GUARDS)}",
        f"- RBAC permission/scope contracts checked: {len(rbac_checks)}",
        "",
        "Researcher receives only `research.read` and `research.run`; Admin, Staff, and User do not receive either permission. Order detail/export remain scope-bound but ungranted to every role. Source approval is Admin-only, and the research scope is the shared `olist-approved` namespace. Sensitive route contracts include order listing/detail/export, explanation, prediction, source-manifest approval/audit, risk scoring/status, and Admin diagnostics.",
        "",
        "The source audit does not establish live identity, session, MongoDB, or route acceptance. T29/T40 runtime status remains `NOT_VERIFIED`.",
        "",
        "See [machine-readable route inventory](route_guard_audit.json).",
        "",
    ])
    (OUTPUT / "report.md").write_text(summary, encoding="utf-8")
    (OUTPUT / "manifest.json").write_text(json.dumps({
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "source_sha256": {
            path.relative_to(ROOT).as_posix(): sha256(path)
            for path in [*sorted(ROUTERS.glob("*.py")), AUTHZ_SOURCE, RESEARCH_SCOPE_SOURCE]
        } | {Path(__file__).relative_to(ROOT).as_posix(): sha256(Path(__file__))},
        "artifact_sha256": {
            name: sha256(OUTPUT / name)
            for name in ("route_guard_audit.json", "report.md")
        },
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{audit['status']}: {len(records)} routes, {len(failures)} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
