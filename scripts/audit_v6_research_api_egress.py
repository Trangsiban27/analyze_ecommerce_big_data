"""Inventory configured HTTP egress from the Research API source tree."""

from __future__ import annotations

from datetime import UTC, datetime
import ast
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "api/app"
AUTHZ = ROOT / "api/app/authz.py"
SPARK_HISTORY = ROOT / "api/app/services/spark_history_service.py"
ROUTER = ROOT / "api/app/routers/spark_history.py"
CONFIG = ROOT / "api/app/config.py"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-research-api-egress-v1"
EXPECTED_HTTPX_CLIENTS = {
    "api/app/authz.py": 1,
    "api/app/services/spark_history_service.py": 1,
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def httpx_client_inventory() -> tuple[dict[str, int], list[dict[str, str]]]:
    inventory: dict[str, int] = {}
    syntax_errors = []
    for path in sorted(APP.rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=path.as_posix())
        except SyntaxError as exc:
            syntax_errors.append({
                "file": path.relative_to(ROOT).as_posix(),
                "error": f"{exc.msg} at line {exc.lineno}",
            })
            continue
        count = sum(
            1
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "httpx"
            and node.func.attr in {"AsyncClient", "Client"}
        )
        if count:
            inventory[path.relative_to(ROOT).as_posix()] = count
    return inventory, syntax_errors


def main() -> int:
    inventory, syntax_errors = httpx_client_inventory()
    checks = []

    def add_check(name: str, passed: bool, details: dict) -> None:
        checks.append({
            "check": name,
            "status": "PASS" if passed else "FAIL",
            **details,
        })

    add_check(
        "Research API has only the reviewed pair of direct HTTPX client constructors",
        inventory == EXPECTED_HTTPX_CLIENTS,
        {"expected": EXPECTED_HTTPX_CLIENTS, "observed": inventory},
    )
    add_check(
        "All discovered API files parse for the inventory scan",
        not syntax_errors,
        {"syntax_errors": syntax_errors},
    )

    authz = AUTHZ.read_text(encoding="utf-8")
    add_check(
        "Identity bridge disables environment proxies and sends only to configured Customer base plus fixed path",
        all(fragment in authz for fragment in (
            "httpx.AsyncClient(timeout=2.0, trust_env=False)",
            'f"{settings.commerce_auth_internal_url}/internal/auth/session"',
            '"Authorization": f"Bearer {token}"',
        )),
        {"file": AUTHZ.relative_to(ROOT).as_posix()},
    )

    spark_history = SPARK_HISTORY.read_text(encoding="utf-8")
    add_check(
        "Spark History probe disables environment proxies and requests a fixed list endpoint",
        all(fragment in spark_history for fragment in (
            "httpx.AsyncClient(trust_env=False, timeout=1.5)",
            'api_url = f"{history_url}/api/v1/applications"',
            "resp = await client.get(api_url)",
        )),
        {"file": SPARK_HISTORY.relative_to(ROOT).as_posix()},
    )
    add_check(
        "History UI links are sanitized to HTTP(S) host/path without credentials, query, or fragment",
        all(fragment in spark_history for fragment in (
            'parts.scheme not in {"http", "https"}',
            "if parts.port is not None:",
            'urlunsplit((parts.scheme, host, parts.path.rstrip("/"), "", ""))',
        )),
        {"file": SPARK_HISTORY.relative_to(ROOT).as_posix()},
    )

    config = CONFIG.read_text(encoding="utf-8")
    add_check(
        "Outbound bases come from explicit service configuration",
        all(fragment in config for fragment in (
            'commerce_auth_internal_url: str = os.getenv("COMMERCE_AUTH_INTERNAL_URL", "").rstrip("/")',
            'spark_history_url: str = os.getenv(',
            'spark_history_public_url: str = os.getenv(',
        )),
        {"file": CONFIG.relative_to(ROOT).as_posix()},
    )
    add_check(
        "API route provides configured History Server addresses rather than request-selected targets",
        all(fragment in ROUTER.read_text(encoding="utf-8") for fragment in (
            "history_url=settings.spark_history_url",
            "history_public_url=settings.spark_history_public_url",
        )),
        {"file": ROUTER.relative_to(ROOT).as_posix()},
    )
    spec = SPEC.read_text(encoding="utf-8")
    add_check(
        "V6 spec links this source inventory and retains runtime limitation",
        all(fragment in spec for fragment in (
            "Research API outbound HTTP review",
            "g0-research-api-egress-v1/report.md",
            "Không thực hiện request outbound",
        )),
        {"file": SPEC.relative_to(ROOT).as_posix()},
    )

    failures = [item for item in checks if item["status"] != "PASS"]
    if OUTPUT.exists():
        print(f"Output already exists; refusing to overwrite: {OUTPUT}", file=sys.stderr)
        return 2
    OUTPUT.mkdir(parents=True)
    sources = sorted({AUTHZ, SPARK_HISTORY, ROUTER, CONFIG, SPEC, Path(__file__)}
                     | {path for path in APP.rglob("*.py")})
    audit = {
        "audit_id": "v6-research-api-egress-source-audit-v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "scope": "Static AST inventory and source-contract review of outbound HTTP clients in api/app. No request, DNS lookup, API, database, test, build, or browser was run.",
        "httpx_client_inventory": inventory,
        "expected_httpx_client_inventory": EXPECTED_HTTPX_CLIENTS,
        "checks_passed": len(checks) - len(failures),
        "checks_failed": len(failures),
        "checks": checks,
        "limitations": [
            "The inventory identifies direct calls named httpx.Client/AsyncClient; it is not a general Python or container firewall audit.",
            "Configured base URLs are operator-controlled and are not host-allowlisted in application source.",
            "trust_env=False disables ambient proxy configuration but does not restrict network destinations or DNS resolution.",
            "Service-to-service network policy, DNS, TLS, and runtime destinations remain NOT_VERIFIED.",
        ],
    }
    audit_path = OUTPUT / "research_api_egress_audit.json"
    report_path = OUTPUT / "report.md"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = [
        "# Research API outbound HTTP · source audit",
        "",
        f"**Status:** `{audit['status']}`",
        "",
        f"- Direct HTTPX client constructors: {sum(inventory.values())}",
        f"- Source contracts passed: {audit['checks_passed']}/{len(checks)}",
        f"- Source contracts failed: {audit['checks_failed']}",
        "",
        "The AST inventory found two direct HTTPX clients in `api/app`: the Analytics-to-Customer session bridge and the Spark History probe. Both set `trust_env=False`. Their destinations are configured service base URLs; the bridge appends a fixed internal session path and the History probe appends a fixed application-list path. The browser-facing History URL is sanitized separately.",
        "",
        "This review does not enforce a host/network allowlist. Environment configuration remains operator-controlled, and runtime DNS, TLS, service networking, and actual destinations were not checked. No outbound request was made.",
        "",
        "See [machine-readable checks](research_api_egress_audit.json).",
        "",
    ]
    report_path.write_text("\n".join(report), encoding="utf-8")
    manifest = {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "source_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in sources},
        "artifact_sha256": {
            audit_path.name: sha256(audit_path),
            report_path.name: sha256(report_path),
        },
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
    print(f"{audit['status']}: {audit['checks_passed']} egress contracts, {audit['checks_failed']} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
