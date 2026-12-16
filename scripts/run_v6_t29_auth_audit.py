"""Audit V6 T29 authentication, role guards, and order ownership evidence."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
CUSTOMER = ROOT / "services/customer/main.py"
COMMON = ROOT / "services/common/commerce.py"
ORDER = ROOT / "services/order/main.py"
AUTH_SMOKE = ROOT / "scripts/smoke_commerce.py"
ORDER_SMOKE = ROOT / "scripts/smoke_commerce_checkout.py"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t29-auth-rbac-v2"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_source(name: str, path: Path, required: tuple[str, ...]) -> dict:
    source = path.read_text(encoding="utf-8")
    missing = [fragment for fragment in required if fragment not in source]
    return {
        "check": name,
        "status": "PASS" if not missing else "FAIL",
        "file": path.relative_to(ROOT).as_posix(),
        "required_fragments": len(required),
        "missing_fragments": missing,
    }


def check_smoke_coverage(name: str, path: Path, required: tuple[str, ...]) -> dict:
    source = path.read_text(encoding="utf-8")
    missing = [fragment for fragment in required if fragment not in source]
    return {
        "check": name,
        "status": "PASS" if not missing else "FAIL",
        "file": path.relative_to(ROOT).as_posix(),
        "required_scenarios": len(required),
        "missing_scenarios": missing,
    }


def gateway_probe() -> dict:
    settings = ROOT / ".env.commerce"
    origin = "http://127.0.0.1:8088"
    if settings.is_file():
        for line in settings.read_text(encoding="utf-8").splitlines():
            if line.startswith("COMMERCE_ORIGIN="):
                origin = line.split("=", 1)[1].strip()
                break
    parsed = urlsplit(origin)
    target = f"{parsed.scheme}://{parsed.netloc}/health"
    try:
        with urlopen(target, timeout=2) as response:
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

    checks = [
        check_source("registration_validation_and_unique_email", CUSTOMER, (
            "class Registration(BaseModel):",
            "password: SecretStr = Field(min_length=12, max_length=256)",
            'db.accounts.create_index("email", unique=True)',
            '"email": payload.email.lower()',
            '"password_hash": PASSWORDS.hash(payload.password.get_secret_value())',
            "session.with_transaction(create)",
        )),
        check_source("login_and_server_side_session", CUSTOMER, (
            "PASSWORDS.verify(digest, password)",
            "new_token = secrets.token_urlsafe(32)",
            '"_id": session_key(new_token), "account_id": account["_id"]',
            'db.sessions.find_one({"_id": session_key(token), "expires_at": {"$gt": now()}})',
            'response.set_cookie(SESSION_COOKIE, new_token,',
            "httponly=True",
            "secure=secure_cookie()",
            'samesite="lax"',
        )),
        check_source("role_enforcement_and_logout_revocation", CUSTOMER, (
            'bool({"ADMIN", "RESEARCHER"}.intersection(roles))',
            'else "USER" in roles',
            "if not portal_allowed:",
            'db.sessions.delete_one({"_id": session_key(token)})',
            "response.delete_cookie(SESSION_COOKIE",
            'app.get("/internal/auth/admin", dependencies=[Depends(admin)])',
        )),
        check_source("shared_role_guards", COMMON, (
            'if not has_role(claims, "ADMIN"):',
            'if not has_role(claims, "USER"):',
        )),
        check_source("order_list_and_detail_ownership", ORDER, (
            'return list_orders("user_orders", {"customer_id": claims["sub"]}, limit, cursor, page)',
            'return find_order(order_id, claims["sub"])',
            'filters["customer_id"] = customer_id',
            'dependencies=[Depends(admin)]',
        )),
        check_smoke_coverage("auth_smoke_login_rbac_logout", AUTH_SMOKE, (
            '"/api/auth/login", 401',
            '"/api/admin/products", 403',
            '"/api/auth/logout", method="POST"',
            '"/api/auth/me", 401',
            'The previous session must be invalid after logout',
        )),
        check_smoke_coverage("order_smoke_cross_customer_ownership", ORDER_SMOKE, (
            '"/api/auth/register", 201',
            '"/api/auth/login", method="POST"',
            'smoke.api(first, "/api/admin/orders", 403)',
            'f"/api/user/orders/{order_id}", 404',
        )),
    ]

    failed = [check["check"] for check in checks if check["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T29 source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    log_lines = [f"{check['check']}: {check['status']}" for check in checks]
    log_lines.extend([
        f"gateway_health_probe: {probe['status']}",
        "runtime_smoke: NOT_RUN",
        "scope: source and smoke-scenario inspection only; no HTTP acceptance claimed",
    ])
    test_output = "\n".join(log_lines) + "\n"
    (OUTPUT / "audit_output.txt").write_text(test_output, encoding="utf-8")

    audit = {
        "audit_id": "v6-t29-auth-rbac-audit-v2",
        "spec_test_id": "T29",
        "priority": "P0-C",
        "status": "PARTIAL_V6",
        "implementation_review": {
            "status": "PASS",
            "checks_passed": len(checks),
            "checks_failed": 0,
            "checks": checks,
        },
        "runtime_acceptance": "NOT_VERIFIED",
        "runtime_smoke": {
            "status": "NOT_RUN",
            "gateway_health_probe": probe,
            "smoke_scenarios_present": True,
            "reason": "Authenticated smoke workflows and database fixture operations were not run by this audit.",
        },
        "covered_acceptance_conditions": {
            "registration_and_password_hashing": "IMPLEMENTED_SOURCE_REVIEWED",
            "login_and_revocable_http_only_session": "IMPLEMENTED_SOURCE_REVIEWED",
            "customer_cannot_read_another_customers_order": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "admin_route_requires_admin_role": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "logout_invalidates_previous_session": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
        },
        "limitations": [
            "Source inspection and smoke-script coverage do not prove the deployed service behavior.",
            "T29 runtime acceptance remains pending a running Commerce stack and its configured test data.",
        ],
        "fixture_size": 0,
        "error_count": 0,
    }
    write_json(OUTPUT / "t29_audit.json", audit)

    report = f"""# T29 · Registration, login, RBAC, and ownership audit

**Result:** `PARTIAL_V6` — implementation guards and runtime smoke scenarios are present; runtime acceptance was not run.

The source review passed {len(checks)}/{len(checks)} checks. Customer registration validates a 12-character minimum password, normalizes email, stores only an Argon2 hash, and relies on a unique email index. Login creates a random server-side session, sends it in an HttpOnly/SameSite cookie, and logout deletes the stored session and expires the cookie. Portal eligibility and shared dependencies evaluate the primary plus additive role set; the shop portal still requires `USER`, while the Admin/Researcher portal accepts either `ADMIN` or `RESEARCHER`. Customer order-list queries include the authenticated `customer_id`; order detail applies the same owner filter and returns 404 for an unmatched order. Admin order endpoints depend on the Admin guard.

Existing smoke scripts cover successful registration/login, customer denial at admin routes (403), previous-session rejection after logout (401), and another customer's order detail denial (404). These scenarios were not executed in this audit. A read-only gateway health probe returned `{probe['status']}`; no authenticated API workflow or database fixture was used, and fixture size is 0.

T29 remains `NOT_VERIFIED` at runtime until the Commerce stack is available and both smoke scripts pass against it. Source presence alone is not a runtime PASS.

See [machine-readable audit](t29_audit.json), [captured source checks](audit_output.txt), [authentication smoke script](../../../scripts/smoke_commerce.py), and [order ownership smoke script](../../../scripts/smoke_commerce_checkout.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = ["t29_audit.json", "audit_output.txt", "report.md"]
    code_files = [CUSTOMER, COMMON, ORDER, AUTH_SMOKE, ORDER_SMOKE, SPEC]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "audit_code_sha256": sha256(Path(__file__)),
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T29 {audit['status']}: {len(checks)}/{len(checks)} source checks; health probe {probe['status']}; runtime smoke NOT_RUN → {OUTPUT}")


if __name__ == "__main__":
    main()
