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
OUTPUT = ROOT / "artifacts/v6/commerce/g0-api-route-guard-coverage-v1"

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

    if OUTPUT.exists():
        print(f"Output already exists; refusing to overwrite: {OUTPUT}", file=sys.stderr)
        return 2
    OUTPUT.mkdir(parents=True)
    audit = {
        "audit_id": "v6-api-route-guard-coverage-v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "scope": "Static AST inventory of api/app/routers; no FastAPI import, service call, or runtime claim.",
        "route_count": len(records),
        "guarded_route_count": sum(record["status"] == "GUARDED" for record in records),
        "explicit_manual_policy_route_count": sum(record["status"] == "EXPLICIT_MANUAL_POLICY" for record in records),
        "unclassified_route_count": sum(record["status"] == "UNCLASSIFIED" for record in records),
        "required_contract_count": len(REQUIRED_ROUTE_GUARDS),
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
        "**Scope:** AST inventory of FastAPI route declarations in `api/app/routers/`; no service, database, or browser was contacted.",
        "",
        f"- Routes inventoried: {len(records)}",
        f"- Routes with declared permission/service-token dependency: {audit['guarded_route_count']}",
        f"- Explicit handler/public policy entries: {audit['explicit_manual_policy_route_count']}",
        f"- Unclassified routes: {audit['unclassified_route_count']}",
        f"- Sensitive route contracts checked: {len(REQUIRED_ROUTE_GUARDS)}",
        "",
        "Sensitive route contracts include research order listing/detail/export, order explanation, prediction, source-manifest approval/audit, risk scoring/status, and Admin diagnostics. Research detail/export are separately guarded and remain absent from all role permission bundles.",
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
            for path in sorted(ROUTERS.glob("*.py"))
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
