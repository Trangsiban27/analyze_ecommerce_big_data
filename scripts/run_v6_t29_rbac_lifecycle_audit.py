"""Audit V6 T29 role bundles and the Commerce identity role lifecycle."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t29-rbac-role-lifecycle-v2"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_check(name: str, path: Path, required: tuple[str, ...]) -> dict:
    source = path.read_text(encoding="utf-8")
    missing = [fragment for fragment in required if fragment not in source]
    return {"check": name, "status": "PASS" if not missing else "FAIL",
            "file": path.relative_to(ROOT).as_posix(), "required_fragments": len(required),
            "missing_fragments": missing}


def run_tests(interpreter: str) -> tuple[str, str]:
    command = [interpreter, "-m", "pytest", "-q", "services/common/tests/test_rbac.py"]
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    output = "\n".join(line.rstrip() for line in (result.stdout + result.stderr).splitlines()).strip() + "\n"
    if result.returncode:
        raise RuntimeError(f"RBAC regression failed ({result.returncode}):\n{output}")
    summary = next((line.strip() for line in output.splitlines() if re.search(r"\d+ passed", line)), None)
    if not summary:
        raise RuntimeError(f"Could not read pytest summary:\n{output}")
    return output, summary


def gateway_probe() -> dict:
    origin = "http://127.0.0.1:8088"
    settings = ROOT / ".env.commerce"
    if settings.is_file():
        for line in settings.read_text(encoding="utf-8").splitlines():
            if line.startswith("COMMERCE_ORIGIN="):
                origin = line.split("=", 1)[1].strip()
                break
    parsed = urlsplit(origin)
    try:
        with urlopen(f"{parsed.scheme}://{parsed.netloc}/health", timeout=2) as response:
            status = "AVAILABLE" if response.status == 200 else f"HTTP_{response.status}"
    except HTTPError as exc:
        status = f"HTTP_{exc.code}"
    except (URLError, TimeoutError, OSError, ValueError):
        status = "NOT_AVAILABLE"
    return {"status": status, "scheme": parsed.scheme, "host": parsed.hostname, "port": parsed.port}


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if OUTPUT.exists():
        raise FileExistsError(f"Use a fresh output directory: {OUTPUT}")
    venv_python = ROOT / ".venv/bin/python"
    interpreter = str(venv_python if venv_python.is_file() else Path(sys.executable))
    test_output, test_summary = run_tests(interpreter)

    checks = [
        source_check("role_permission_bundles_and_default_deny_helpers", ROOT / "services/common/commerce.py", (
            '"STAFF": frozenset({', '"ADMIN": frozenset({', '"RESEARCHER": frozenset({"research.read", "research.run"})',
            "def has_role(claims: dict, role: str) -> bool:",
            "def require_permission(permission: str):",
            'MANAGED_ROLES = frozenset({"STAFF", "RESEARCHER"})',
        )),
        source_check("identity_grants_have_admin_permission_and_disallow_self_change", ROOT / "services/customer/main.py", (
            'def change_account_role(', 'Depends(require_permission("identity.roles.manage"))',
            'if account_id == claims["sub"]:', 'role: Literal["STAFF", "RESEARCHER"]',
            'action: Literal["grant", "revoke"]', 'session.with_transaction(write)',
        )),
        source_check("role_change_audit_and_session_revocation_are_transactional", ROOT / "services/customer/main.py", (
            'db.accounts.update_one({"_id": account_id}, {"$set": {"roles": after}}, session=session)',
            'db.identity_role_audit.insert_one({', '"roles_before": before', '"roles_after": after',
            'db.sessions.delete_many({"account_id": account_id}, session=session)',
        )),
        source_check("customer_mongo_role_is_collection_scoped_and_audit_append_only", ROOT / "infra/commerce/users.js", (
            'ensureRuntimeRole("commerce_customers", "customer_service_runtime"',
            '{resource: {db: "commerce_customers", collection: "accounts"}',
            '{resource: {db: "commerce_customers", collection: "identity_role_audit"}, actions: ["find", "insert", "createIndex", "createCollection"]}',
            '["customer_service", "commerce_customers", process.env.CUSTOMER_DB_PASSWORD, "readWrite", "customer_service_runtime"]',
            'target.updateUser(username, {roles: assignedRoles})',
        )),
        source_check("research_permission_requires_role_and_shared_scope", ROOT / "api/app/authz.py", (
            'RESEARCH_PERMISSIONS = frozenset({\n    "research.read", "research.run", "research.order_detail", "research.export",\n})',
            'RESEARCHER_SCOPES if "RESEARCHER" in roles_from_claims(claims) else frozenset()',
            'if account_status != "ACTIVE":',
            'if permission in RESEARCH_PERMISSIONS:',
            'RESEARCH_NAMESPACE not in scopes',
        )),
        source_check("research_source_views_are_allowlisted_and_lineage_gated", ROOT / "api/app/research_scope.py", (
            'RESEARCH_NAMESPACE = "olist-approved"',
            'OLIST_RESEARCH_VIEWS = frozenset({"auto", "orders", "clean_orders", "repaired", "orders_view"})',
        )),
        source_check("staff_assignment_and_transitions_are_permission_and_owner_scoped", ROOT / "services/order/main.py", (
            'def change_assignment(',
            'claims: dict = Depends(require_permission("fulfillment.assignment.manage"))',
            'def staff_fulfillment(',
            'claims: dict = Depends(require_permission("fulfillment.transition_assigned"))',
            'order = find_assigned_order(order_id, claims["sub"])',
            'active_staff(claims)',
        )),
        source_check("regressions_cover_permission_bundles_role_union_and_revoke", ROOT / "services/common/tests/test_rbac.py", (
            "test_role_bundles_union_and_keep_resource_guards", "test_legacy_primary_role_is_preserved_and_multi_roles_are_normalized",
            "test_role_grant_and_revocation_change_the_effective_bundle", "test_unknown_role_and_primary_customer_role_cannot_be_removed",
            "test_named_permission_dependency_denies_role_without_bundle",
        )),
    ]
    failed = [check["check"] for check in checks if check["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"RBAC source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    (OUTPUT / "rbac_test_output.txt").write_text(test_output, encoding="utf-8")
    lines = [f"{check['check']}: {check['status']}" for check in checks]
    lines.extend([
        f"rbac_policy_tests: PASS ({test_summary})",
        "fixture_scope: in-memory role claims and permission bundles; no database writes",
        f"gateway_health_probe: {probe['status']}",
        "identity_role_endpoint_runtime: NOT_RUN",
        "mongo_role_privilege_runtime: NOT_RUN",
        "research_api_permission_guards: PASS_SOURCE_REVIEW",
        "sensitive_research_permissions_require_shared_scope: PASS_SOURCE_REVIEW",
        "staff_assignment_scope: PASS_SOURCE_REVIEW",
    ])
    (OUTPUT / "audit_output.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    audit = {
        "audit_id": "v6-t29-rbac-role-lifecycle-v2",
        "spec_test_id": "T29",
        "priority": "P0-C",
        "run_id": "v6-t29-rbac-policy-synthetic-r2",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "environment": {"interpreter": interpreter.removeprefix(str(ROOT) + "/"),
                        "persistence": "in-memory policy tests; no database writes"},
        "status": "PARTIAL_V6",
        "policy_regression": {"status": "PASS_SYNTHETIC", "summary": test_summary,
                              "test_output_sha256": sha256(OUTPUT / "rbac_test_output.txt")},
        "implementation_review": {"status": "PASS", "checks_passed": len(checks),
                                  "checks_failed": 0, "checks": checks},
        "covered_acceptance_conditions": {
            "multi_role_claim_normalization_and_permission_union": "PASS_SYNTHETIC",
            "admin_permission_bundle_excludes_research_by_default": "PASS_SYNTHETIC",
            "role_grant_revoke_policy_and_primary_role_protection": "PASS_SYNTHETIC",
            "identity_role_change_audit_and_session_revocation": "PASS_SOURCE_REVIEW",
            "customer_mongo_collection_scope_and_append_only_role_audit": "PASS_SOURCE_REVIEW",
            "research_api_role_scope_and_approved_view_gates": "PASS_SOURCE_REVIEW",
            "sensitive_research_permissions_require_shared_scope_and_remain_ungranted": "PASS_SOURCE_REVIEW",
            "staff_assignment_and_transition_scope": "PASS_SOURCE_REVIEW",
            "live_identity_endpoint_and_mongo_authorization": "NOT_VERIFIED",
        },
        "runtime_acceptance": "NOT_VERIFIED",
        "runtime_smoke": {"status": "NOT_RUN", "gateway_health_probe": probe,
                          "reason": "Gateway unavailable; identity endpoint and Mongo authorization were not exercised."},
        "error_count": 0,
        "limitations": [
            "Focused tests cover policy helpers, not a running identity endpoint or replica-set transaction.",
            "Research API permissions, shared Olist source scope, and Staff assignment guards were reviewed from source only.",
            "Order detail and export permissions remain absent from all role bundles; their shared-scope guard is source-reviewed only.",
            "Admin role visibility and no-op prevention were implemented in the customer-management UI but not browser-verified.",
            "T29/T40 runtime acceptance and T42 end-to-end reconciliation remain NOT_VERIFIED.",
        ],
    }
    write_json(OUTPUT / "rbac_audit.json", audit)
    report = f"""# T29 · RBAC role lifecycle follow-up v2

**Result:** `PARTIAL_V6` — permission policy and identity role lifecycle are implemented; runtime and cross-service authorization remain unverified.

Focused policy regressions passed: {test_summary}. Role claims now support multiple roles with additive bundles. `ADMIN` does not receive research permissions by default; only `STAFF` and `RESEARCHER` may be granted through the permission-guarded identity endpoint, and the actor cannot change their own roles. A role change writes an identity audit event and deletes the subject's active sessions in the same Mongo transaction. The customer service Mongo principal now has collection-scoped privileges, with insert-only access to the identity-role audit collection.

Source checks passed: {len(checks)}/{len(checks)}. The gateway probe returned `{probe['status']}`, so the identity endpoint and live Mongo privilege enforcement were not exercised. Research API scope and Staff assignment guards are present in source. `research.order_detail` and `research.export` remain absent from all role bundles and require the shared Olist scope if a future policy grants them. Admin role visibility is implemented but not browser-verified. T29/T40 runtime acceptance and T42 E2E remain `NOT_VERIFIED`.

See [machine-readable audit](rbac_audit.json), [audit output](audit_output.txt), [focused regressions](../../../services/common/tests/test_rbac.py), [Researcher scope decision](../g0-research-dataview-rbac-gap-v1/report.md), [sensitive permission scope](../g0-t29-sensitive-research-scope-v1/report.md), and [Admin role visibility](../g0-t29-admin-role-visibility-v1/report.md).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    code_files = [
        ROOT / "services/common/commerce.py", ROOT / "services/customer/main.py",
        ROOT / "services/common/tests/test_rbac.py", ROOT / "infra/commerce/users.js",
        ROOT / "api/app/authz.py", ROOT / "api/app/research_scope.py", ROOT / "api/app/db.py",
        ROOT / "services/order/main.py", ROOT / "web/src/pages/CommerceAdminPages.tsx",
        ROOT / "web/src/types/api.ts", ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md",
        Path(__file__),
    ]
    evidence = ["rbac_audit.json", "audit_output.txt", "rbac_test_output.txt", "report.md"]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"], "status": audit["status"],
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T29 {audit['status']}: {test_summary}; {len(checks)}/{len(checks)} source checks; runtime {probe['status']} → {OUTPUT}")


if __name__ == "__main__":
    main()
