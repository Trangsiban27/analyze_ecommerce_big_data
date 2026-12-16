from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
COMMON = ROOT / "services" / "common"
if str(COMMON) not in sys.path:
    sys.path.insert(0, str(COMMON))

import commerce


def test_role_bundles_union_and_keep_resource_guards():
    user = {"role": "USER", "roles": ["USER", "STAFF"]}
    admin = {"role": "ADMIN", "roles": ["ADMIN"]}
    admin_researcher = {"role": "ADMIN", "roles": ["ADMIN", "RESEARCHER"]}

    assert commerce.has_role(user, "STAFF")
    assert commerce.has_permission(user, "order.read_assigned")
    assert not commerce.has_permission(user, "order.admin.read")
    assert commerce.has_permission(admin, "identity.roles.manage")
    assert not commerce.has_permission(admin, "research.read")
    assert commerce.has_permission(admin_researcher, "research.run")
    assert not commerce.has_permission({"role": "UNKNOWN"}, "identity.roles.manage")
    assert commerce.has_role({"role": "ADMIN", "roles": ["RESEARCHER"]}, "ADMIN")


def test_legacy_primary_role_is_preserved_and_multi_roles_are_normalized():
    assert commerce.normalize_account_roles({"role": "USER"}) == ["USER"]
    assert commerce.normalize_account_roles({"role": "USER", "roles": ["USER", "STAFF", "STAFF", "ROOT"]}) == [
        "USER", "STAFF",
    ]
    assert commerce.normalize_account_roles({"role": "USER", "roles": ["USER", {"unexpected": "value"}]}) == [
        "USER",
    ]


def test_role_grant_and_revocation_change_the_effective_bundle():
    roles, changed = commerce.apply_role_change(["USER"], "RESEARCHER", "grant")
    assert changed and roles == ["USER", "RESEARCHER"]
    assert commerce.has_permission({"roles": roles}, "research.read")

    roles, changed = commerce.apply_role_change(roles, "RESEARCHER", "revoke")
    assert changed and roles == ["USER"]
    assert not commerce.has_permission({"roles": roles}, "research.read")


def test_unknown_role_and_primary_customer_role_cannot_be_removed():
    roles, changed = commerce.apply_role_change(["USER"], "ROOT", "grant")
    assert not changed and roles == ["USER"]
    roles, changed = commerce.apply_role_change(roles, "USER", "revoke")
    assert not changed and roles == ["USER"]
    roles, changed = commerce.apply_role_change(["ADMIN"], "ADMIN", "revoke")
    assert not changed and roles == ["ADMIN"]


def test_named_permission_dependency_denies_role_without_bundle():
    guard = commerce.require_permission("research.read")
    assert guard({"role": "USER", "roles": ["USER", "RESEARCHER"]})["role"] == "USER"
    for claims in ({"role": "USER"}, {"role": "ADMIN"}):
        try:
            guard(claims)
        except commerce.ApiError as error:
            assert error.status == 403
        else:
            raise AssertionError(f"{claims['role']} without RESEARCHER role must not read research endpoints")
