"""Static contract audit for the standalone Research API demo login."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
AUTH = ROOT / "api/app/routers/auth.py"
CONFIG = ROOT / "api/app/config.py"
COMPOSE = ROOT / "docker-compose.yml"
ENV_EXAMPLE = ROOT / ".env.example"
LOGIN_UI = ROOT / "web/src/pages/LoginPage.tsx"
README = ROOT / "README.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-local-research-auth-v3"


def function_by_name(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    return None


def has_call(node: ast.AST, function_name: str) -> bool:
    return any(
        isinstance(child, ast.Call)
        and (isinstance(child.func, ast.Name) and child.func.id == function_name
             or isinstance(child.func, ast.Attribute) and child.func.attr == function_name)
        for child in ast.walk(node)
    )


def check(name: str, condition: bool, detail: str) -> dict[str, str]:
    return {"check": name, "status": "PASS" if condition else "FAIL", "detail": detail}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    auth_source = AUTH.read_text(encoding="utf-8")
    auth_tree = ast.parse(auth_source, filename=str(AUTH))
    login = function_by_name(auth_tree, "auth_login")
    oidc = function_by_name(auth_tree, "auth_oidc")
    issue_session = function_by_name(auth_tree, "_issue_portal_session")
    demo_envs = next((node.value for node in auth_tree.body
                      if isinstance(node, ast.Assign)
                      and any(isinstance(target, ast.Name) and target.id == "_DEMO_ENVIRONMENTS"
                              for target in node.targets)), None)
    demo_env_values = ({item.value for item in demo_envs.elts
                        if isinstance(item, ast.Constant) and isinstance(item.value, str)}
                       if isinstance(demo_envs, ast.Set) else set())

    config = CONFIG.read_text(encoding="utf-8")
    compose = COMPOSE.read_text(encoding="utf-8")
    env_example = ENV_EXAMPLE.read_text(encoding="utf-8")
    login_ui = LOGIN_UI.read_text(encoding="utf-8")
    readme = README.read_text(encoding="utf-8")

    checks = [
        check("demo auth is restricted to development/test",
              demo_env_values == {"development", "test"}
              and 'return settings.auth_demo_enabled and settings.app_environment in _DEMO_ENVIRONMENTS' in auth_source,
              "The seeded API login gate requires both explicit opt-in and a development/test environment."),
        check("login and OIDC handlers apply the demo gate",
              login is not None and oidc is not None
              and has_call(login, "_demo_auth_enabled")
              and has_call(oidc, "_demo_auth_enabled"),
              "Both token-issuing entry points check the same environment gate."),
        check("signed sessions require configured password and 32-byte token secret",
              issue_session is not None
              and "len(settings.auth_token_secret.encode(\"utf-8\")) < 32" in auth_source
              and "not settings.auth_demo_password" in auth_source,
              "No seeded API session is issued with a missing password or a short signing secret."),
        check("standalone Compose defaults fail closed",
              "AUTH_DEMO_ENABLED: ${AUTH_DEMO_ENABLED:-false}" in compose
              and "AUTH_TOKEN_SECRET: ${AUTH_TOKEN_SECRET:-}" in compose
              and "AUTH_DEMO_PASSWORD: ${AUTH_DEMO_PASSWORD:-}" in compose
              and "APP_ENV: ${APP_ENV:-production}" in compose,
              "Compose keeps demo auth disabled and the secrets empty unless the operator configures them."),
        check("environment template keeps demo auth disabled",
              "AUTH_DEMO_ENABLED=false" in env_example,
              "The checked-in local environment template does not enable demo login."),
        check("Research login UI has no seeded password and no fake reset flow",
              "OlistDemo#2026" not in login_ui
              and "setPassword('')" in login_ui
              and "Đã gửi liên kết" not in login_ui
              and "Gửi liên kết" not in login_ui
              and "chưa có dịch vụ khôi" in login_ui,
              "The UI only fills the seed email, requests the configured password, and states that reset email is unavailable."),
        check("README documents opt-in and seed accounts",
              "AUTH_DEMO_ENABLED=true" in readme
              and "APP_ENV=development" in readme
              and "AUTH_TOKEN_SECRET" in readme
              and "AUTH_DEMO_PASSWORD" in readme
              and "development`/`test" in readme
              and "32 byte" in readme
              and "ana.paula@olist.demo" in readme
              and "admin.ops@olist.demo" in readme,
              "Local setup instructions describe the required settings and account identities."),
    ]
    failures = [item for item in checks if item["status"] != "PASS"]
    if OUTPUT.exists():
        print(f"Output already exists; refusing to overwrite: {OUTPUT}", file=sys.stderr)
        return 2

    OUTPUT.mkdir(parents=True)
    audit = {
        "audit_id": "v6-local-research-auth-v3",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "scope": "Static source review of standalone Research demo authentication configuration and login UI; no app, service, or network was used.",
        "checks_passed": len(checks) - len(failures),
        "checks_failed": len(failures),
        "checks": checks,
        "limitations": [
            "This audit does not verify a running Compose environment, credential values, session behavior, or browser rendering.",
            "Demo credentials are shared by seeded accounts and are intended only for an isolated local development/test stack.",
        ],
    }
    (OUTPUT / "local_research_auth_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    report = [
        "# Standalone Research demo authentication · static source audit",
        "",
        f"**Status:** `{audit['status']}`",
        "",
        f"- Source contracts passed: {audit['checks_passed']}/{len(checks)}",
        f"- Source contracts failed: {audit['checks_failed']}",
        "",
        "The standalone API's seeded login remains opt-in and is restricted to development/test. Commerce-integrated login continues to use Customer Service. The local Research login UI no longer contains a seeded password or claims to send a password-reset email.",
        "",
        "This is source evidence only. Compose, browser, session, and runtime authentication remain `NOT_VERIFIED`.",
        "",
        "See [machine-readable audit](local_research_auth_audit.json).",
        "",
    ]
    (OUTPUT / "report.md").write_text("\n".join(report), encoding="utf-8")
    sources = [AUTH, CONFIG, COMPOSE, ENV_EXAMPLE, LOGIN_UI, README, Path(__file__)]
    (OUTPUT / "manifest.json").write_text(json.dumps({
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "source_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in sources},
        "artifact_sha256": {
            name: sha256(OUTPUT / name)
            for name in ("local_research_auth_audit.json", "report.md")
        },
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{audit['status']}: {len(checks)} contracts, {len(failures)} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
