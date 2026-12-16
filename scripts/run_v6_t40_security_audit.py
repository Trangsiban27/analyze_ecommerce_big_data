"""Run synthetic V6 T40 security, privacy, RBAC, and audit regressions."""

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
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t40-security-audit-v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_check(name: str, path: Path, fragments: tuple[str, ...]) -> dict:
    source = path.read_text(encoding="utf-8")
    missing = [fragment for fragment in fragments if fragment not in source]
    return {
        "check": name,
        "status": "PASS" if not missing else "FAIL",
        "file": path.relative_to(ROOT).as_posix(),
        "required_fragments": len(fragments),
        "missing_fragments": missing,
    }


def run(command: list[str]) -> tuple[str, str]:
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    output = "\n".join(line.rstrip() for line in (result.stdout + result.stderr).splitlines()).strip() + "\n"
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(command)}\n{output}")
    summary = next((line.strip() for line in output.splitlines() if re.search(r"\d+ passed", line)), None)
    if summary is None:
        raise RuntimeError(f"Could not read pytest summary.\n{output}")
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

    python = ROOT / ".venv/bin/python"
    interpreter = str(python if python.is_file() else Path(sys.executable))
    test_groups = {
        "auth_fail_closed": [interpreter, "-m", "pytest", "-q", "api/tests/test_api.py", "-k",
                             "dual_role_auth_endpoints or legacy_demo_auth"],
        "payment_privacy_and_webhooks": [interpreter, "-m", "pytest", "-q",
                                          "services/payment/tests/test_webhook.py",
                                          "services/payment/tests/test_security_logging.py"],
        "order_ownership_and_audit": [interpreter, "-m", "pytest", "-q",
                                       "services/order/tests/test_state_transition.py",
                                       "services/order/tests/test_review_eligibility.py",
                                       "services/order/tests/test_risk_admin.py"],
    }
    tests: dict[str, dict] = {}
    for group, command in test_groups.items():
        output, summary = run(command)
        tests[group] = {"output": output, "summary": summary}

    checks = [
        source_check("sandbox_payment_and_webhook_schemas_reject_card_fields", ROOT / "services/payment/main.py", (
            'class SandboxPayment(BaseModel):', 'model_config = ConfigDict(extra="forbid")',
            'class ProviderWebhook(BaseModel):', 'Literal["SUCCEEDED", "FAILED"]',
        )),
        source_check("webhook_auth_replay_and_size_guards", ROOT / "services/payment/main.py", (
            "WEBHOOK_TOLERANCE_SECONDS = 300", "hmac.compare_digest(expected, supplied)",
            'create_index("provider_event_id", unique=True', 'prior["payload_hash"] != body_hash',
            "if len(raw) > 16_384:",
        )),
        source_check("rejected_webhook_audit_is_metadata_only", ROOT / "services/payment/main.py", (
            '"actor_role": "UNVERIFIED_PROVIDER"', '"action": "payment.webhook.rejected"',
            '"reason_code": exc.code', '"body_size_bytes": len(raw)',
        )),
        source_check("request_logging_is_minimal_and_path_only", ROOT / "services/common/commerce.py", (
            '"route": request.url.path', '"correlation_id": request.state.correlation_id',
            '"actor_role": getattr(request.state, "actor_role", None)',
            '"duration_ms": round((time.monotonic() - started) * 1000)',
        )),
        source_check("mongo_order_and_payment_audit_roles_are_append_only", ROOT / "infra/commerce/users.js", (
            'ensureRuntimeRole("commerce_orders", "order_service_runtime"',
            '{resource: {db: "commerce_orders", collection: "audit_events"}, actions: ["find", "insert", "createIndex", "createCollection"]}',
            '{resource: {db: "commerce_payments", collection: "payment_webhook_events"}, actions: ["find", "insert", "createIndex", "createCollection"]}',
            '{resource: {db: "commerce_payments", collection: "webhook_security_events"}, actions: ["find", "insert", "createIndex", "createCollection"]}',
            'target.updateUser(username, {roles: assignedRoles})',
        )),
        source_check("api_demo_auth_is_explicitly_opt_in_and_requires_strong_secrets", ROOT / "api/app/config.py", (
            'auth_token_secret: str = os.getenv("AUTH_TOKEN_SECRET", "")',
            'auth_demo_password: str = os.getenv("AUTH_DEMO_PASSWORD", "")',
            'os.getenv("AUTH_DEMO_ENABLED", "false").strip().lower() == "true"',
            'os.getenv("APP_ENV", "production").strip().lower()',
        )),
        source_check("research_api_compose_keeps_demo_auth_off_and_defaults_to_production", ROOT / "docker-compose.yml", (
            'AUTH_DEMO_ENABLED: ${AUTH_DEMO_ENABLED:-false}',
            'APP_ENV: ${APP_ENV:-production}',
        )),
        source_check("demo_auth_routes_fail_closed", ROOT / "api/app/routers/auth.py", (
            'if not _demo_auth_enabled(settings):', 'settings.app_environment in _DEMO_ENVIRONMENTS',
            'len(settings.auth_token_secret.encode("utf-8")) < 32',
            'code="AUTH_NOT_CONFIGURED"', 'len(secret.encode("utf-8")) < 32',
        )),
        source_check("commerce_session_and_owner_guards", ROOT / "services/customer/main.py", (
            'PasswordHasher(time_cost=2', 'hashlib.sha256(token.encode("ascii")).hexdigest()',
            'httponly=True', 'samesite="lax"',
            'database().addresses.find({"customer_id": claims["sub"]})',
        )),
        source_check("order_owner_admin_and_internal_route_guards", ROOT / "services/order/main.py", (
            'def orders(limit: Limit = 24', 'list_orders("user_orders", {"customer_id": claims["sub"]}',
            'return find_order(order_id, claims["sub"])',
            'dependencies=[Depends(admin)]',
        )),
        source_check("admin_transition_audit_is_transactional_and_minimized", ROOT / "services/order/workflow.py", (
            'db.audit_events.insert_one({', '"actor_role": "ADMIN"',
            '"action": "order.status_transition"', '"resource_type": "order"',
            '"from_status": order["status"]', '"to_status": status',
            'session.with_transaction(save)',
        )),
        source_check("regressions_cover_redaction_card_rejection_owner_scope_and_role_sync", ROOT / "services/payment/tests/test_security_logging.py", (
            "test_request_log_contains_correlation_metadata_without_query_body_or_secrets",
            "test_mongo_runtime_roles_make_audit_collections_append_only_and_sync_existing_users",
            '"4111111111111111"', 'target.updateUser(username, {roles: assignedRoles})',
        )),
        source_check("regressions_cover_webhook_rejection_card_data_and_cross_owner_access", ROOT / "services/payment/tests/test_webhook.py", (
            "test_sandbox_payment_contract_rejects_cardholder_data",
            "test_rejected_webhook_endpoint_records_only_safe_metadata",
            '"body_size_bytes"', '"card_number"',
        )),
        source_check("foreign_customer_order_detail_is_hidden", ROOT / "services/order/tests/test_review_eligibility.py", (
            "test_order_detail_query_hides_foreign_customer_order",
            '"customer_id": CUSTOMER_ID',
        )),
        source_check("api_demo_default_and_weak_secret_regression_exists", ROOT / "api/tests/test_api.py", (
            "test_legacy_demo_auth_fails_closed_without_opt_in_or_strong_secrets",
            'auth_demo_enabled=False', 'auth_demo_enabled=True', 'app_environment="production"',
            'auth_token_secret="weak"',
        )),
    ]
    failed = [item["check"] for item in checks if item["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T40 source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    for group, result in tests.items():
        (OUTPUT / f"{group}_test_output.txt").write_text(result["output"], encoding="utf-8")
    lines = [f"{item['check']}: {item['status']}" for item in checks]
    lines.extend(f"{group}_regression: PASS ({result['summary']})" for group, result in tests.items())
    lines.extend([
        "fixtures: in-memory webhook/payment/order fakes; log canaries for email/password/token/cookie/card/CVV; no database writes",
        f"fixture_sha256: {sha256(ROOT / 'services/payment/tests/test_webhook.py')}",
        f"gateway_health_probe: {probe['status']}",
        "mongo_role_privilege_runtime_probe: NOT_RUN",
        "commerce_auth_ownership_runtime_smoke: NOT_RUN",
    ])
    (OUTPUT / "audit_output.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    audit = {
        "audit_id": "v6-t40-security-audit-v1",
        "spec_test_id": "T40",
        "priority": "P0-C",
        "run_id": "v6-t40-synthetic-security-r1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "environment": {"interpreter": interpreter.removeprefix(str(ROOT) + "/"), "persistence": "in-memory and temporary fixtures only"},
        "fixtures": {"sensitive_log_canaries": 6, "card_fields_rejected": 4, "webhook_rejection_audit_rows": 1},
        "status": "PARTIAL_V6",
        "regressions": {
            group: {"status": "PASS_SYNTHETIC", "summary": result["summary"],
                    "test_output_sha256": sha256(OUTPUT / f"{group}_test_output.txt")}
            for group, result in tests.items()
        },
        "implementation_review": {"status": "PASS", "checks_passed": len(checks), "checks_failed": 0, "checks": checks},
        "covered_acceptance_conditions": {
            "card_cvv_never_accepted_by_sandbox_contract": "PASS_SYNTHETIC",
            "webhook_hmac_expiry_replay_and_payload_binding": "PASS_SYNTHETIC",
            "rejected_webhook_persists_safe_metadata_only": "PASS_SYNTHETIC",
            "request_logs_omit_query_body_headers_and_sensitive_canaries": "PASS_SYNTHETIC",
            "admin_order_audit_is_transactional_and_metadata_only": "PASS_SYNTHETIC",
            "audit_and_webhook_event_roles_are_append_only_by_policy": "PASS_SOURCE_REVIEW",
            "api_seeded_demo_auth_is_development_only_and_requires_opt_in_and_strong_secret": "PASS_SYNTHETIC",
            "customer_order_and_address_owner_scoping": "PASS_SOURCE_REVIEW",
            "runtime_mongo_privilege_enforcement_and_compose_ownership_smoke": "NOT_VERIFIED",
        },
        "runtime_acceptance": "NOT_VERIFIED",
        "runtime_smoke": {"status": "NOT_RUN", "gateway_health_probe": probe,
                          "reason": "Commerce gateway unavailable; no Compose/Mongo privilege or customer ownership smoke was run."},
        "error_count": 0,
        "limitations": [
            "Append-only Mongo privileges are verified in bootstrap source and regression assertions, not against a live MongoDB authorization engine.",
            "Commerce login/session/order ownership and webhook behavior have not been smoke-tested against a running stack.",
            "The legacy API seeded demo auth is available only in development/test when explicitly enabled with a 32-byte signing secret and a configured demo password.",
        ],
    }
    write_json(OUTPUT / "t40_audit.json", audit)
    summaries = "; ".join(f"{group}: {result['summary']}" for group, result in tests.items())
    report = f"""# T40 · Security and audit audit

**Result:** `PARTIAL_V6` — focused privacy, webhook, ownership and audit regressions pass; live Compose/Mongo security acceptance remains unverified.

Regression groups passed: {summaries}. Sandbox payment and provider webhook schemas reject card number, CVV/CVC and cardholder fields. The rejected-webhook HTTP test verifies that the response and persisted rejection record expose only safe metadata; request-log canaries confirm email, password, bearer token, cookie, card number, body and query values are not logged. Existing webhook checks cover HMAC, the five-minute expiry, duplicate/event-payload conflict and amount/provider mismatch.

Order transition audits are inserted in the same Mongo transaction as the state change and carry actor, action, resource, status transition and correlation metadata. Bootstrap now grants order/payment principals collection-scoped roles: audit and webhook-security collections allow find/insert/index/collection creation, with no update or delete, and existing service users have old roles replaced. The legacy seeded API demo auth no longer has a known default secret/password and is available only in development/test when explicitly enabled with a sufficiently strong signing secret. Customer ownership and Admin access have focused regression/source checks.

The local Commerce gateway health probe returned `{probe['status']}`. Mongo privilege enforcement, deployed auth/session behavior and full ownership smoke remain unverified; T40 stays `PARTIAL_V6` / runtime `NOT_VERIFIED`.

See [machine-readable audit](t40_audit.json), [audit output](audit_output.txt), grouped pytest logs, and [T40 tests](../../../services/payment/tests/test_security_logging.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = ["t40_audit.json", "audit_output.txt", "auth_fail_closed_test_output.txt",
                "payment_privacy_and_webhooks_test_output.txt", "order_ownership_and_audit_test_output.txt", "report.md"]
    code_files = [
        ROOT / "api/app/config.py", ROOT / "api/app/routers/auth.py", ROOT / "api/tests/test_api.py",
        ROOT / "services/common/commerce.py", ROOT / "services/customer/main.py", ROOT / "services/order/main.py",
        ROOT / "services/order/workflow.py", ROOT / "services/order/tests/test_review_eligibility.py",
        ROOT / "services/order/tests/test_state_transition.py", ROOT / "services/order/tests/test_risk_admin.py",
        ROOT / "services/payment/main.py", ROOT / "services/payment/tests/test_webhook.py",
        ROOT / "services/payment/tests/test_security_logging.py", ROOT / "infra/commerce/users.js",
        ROOT / "docker-compose.yml", ROOT / ".env.example", ROOT / "scripts/run_v6_t40_security_audit.py",
        ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md",
    ]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"], "status": audit["status"],
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T40 {audit['status']}: {summaries}; {len(checks)}/{len(checks)} source checks; runtime {probe['status']} → {OUTPUT}")


if __name__ == "__main__":
    main()
