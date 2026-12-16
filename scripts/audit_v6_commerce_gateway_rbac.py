"""Check the Commerce NGINX RBAC routing contract without starting services."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
GATEWAY = ROOT / "infra/commerce/gateway.conf"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-commerce-gateway-rbac-v1"
LOCATION_HEADER_RE = re.compile(
    r"(?m)^[ \t]*location\s+(?:(?P<modifier>=|\^~|~\*|~)\s+)?"
    r"(?P<path>[^\s{]+)\s*\{"
)


def parse_locations(source: str) -> dict[tuple[str, str], str]:
    locations: dict[tuple[str, str], str] = {}
    for match in LOCATION_HEADER_RE.finditer(source):
        key = (match.group("modifier") or "prefix", match.group("path"))
        if key in locations:
            raise ValueError(f"duplicate NGINX location: {key}")
        depth = 1
        quoted = False
        escaped = False
        end = match.end()
        while end < len(source) and depth:
            char = source[end]
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            end += 1
        if depth:
            raise ValueError(f"unterminated NGINX location: {key}")
        locations[key] = source[match.end():end - 1]
    return locations


def directives(body: str) -> list[str]:
    return [re.sub(r"\s+", " ", item.strip()) for item in body.split(";") if item.strip()]


def main() -> int:
    source = GATEWAY.read_text(encoding="utf-8")
    locations = parse_locations(source)
    checks: list[dict[str, str]] = []

    def check(name: str, location: tuple[str, str], required: tuple[str, ...]) -> None:
        body = locations.get(location)
        found = directives(body) if body is not None else []
        missing = [item for item in required if item not in found]
        checks.append({
            "check": name,
            "location": " ".join(location),
            "status": "PASS" if body is not None and not missing else "FAIL",
            "missing_directives": "; ".join(missing),
        })

    for path, upstream in (
        ("/api/admin/analytics/stats/commerce-batch", "http://commerce_analytics/stats/commerce-batch"),
        ("/api/admin/analytics/system/cache-stats", "http://commerce_analytics/system/cache-stats"),
        ("/api/admin/analytics/system/mongo-overview", "http://commerce_analytics/system/mongo-overview"),
    ):
        check(
            "Admin-only analytics exception uses the matching Analytics path",
            ("=", path),
            ("auth_request /_verify_admin", f"proxy_pass {upstream}"),
        )

    check(
        "Source-manifest review uses the Admin session gate and Analytics upstream",
        ("prefix", "/api/admin/source-manifests/"),
        ("auth_request /_verify_admin", "proxy_pass http://commerce_analytics/admin/source-manifests/"),
    )
    check(
        "Research analytics prefix uses Researcher gate and Analytics upstream",
        ("prefix", "/api/admin/analytics/"),
        ("auth_request /_verify_researcher", "proxy_pass http://commerce_analytics/"),
    )
    check(
        "Analytics internal paths are denied before the Researcher proxy",
        ("^~", "/api/admin/analytics/internal/"),
        ("return 404",),
    )
    for name, endpoint in (("Researcher", "/internal/auth/research"), ("Admin", "/internal/auth/admin")):
        location = ("=", f"/_verify_{name.lower()}")
        check(
            f"{name} verification endpoint is NGINX-internal and strips request body",
            location,
            (
                "internal", "proxy_pass_request_body off", 'proxy_set_header Content-Length ""',
                f"proxy_pass http://commerce_customer{endpoint}",
            ),
        )

    # These prefixes rely on the matching FastAPI service's route guards, which are
    # inventoried separately by the Commerce service RBAC source audit.
    for path, upstream in (
        ("/api/admin/accounts/", "http://commerce_customer"),
        ("/api/admin/customers", "http://commerce_customer"),
        ("/api/admin/products", "http://commerce_catalog"),
        ("/api/admin/inventory/", "http://commerce_catalog"),
        ("/api/admin/orders", "http://commerce_order"),
        ("/api/staff/orders", "http://commerce_order"),
        ("/api/user/cart", "http://commerce_order"),
        ("/api/user/checkout/", "http://commerce_order"),
        ("/api/user/orders", "http://commerce_order"),
    ):
        location = ("prefix", path)
        required = (f"proxy_pass {upstream}",)
        if path == "/api/admin/accounts/":
            required = ("auth_request /_verify_admin", f"proxy_pass {upstream}")
        check("Service route prefix maps to its RBAC-enforcing upstream", location, required)

    failures = [item for item in checks if item["status"] != "PASS"]
    if OUTPUT.exists():
        print(f"Output already exists; refusing to overwrite: {OUTPUT}", file=sys.stderr)
        return 2
    OUTPUT.mkdir(parents=True)
    audit = {
        "audit_id": "v6-commerce-gateway-rbac-v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "status": "PASS_SOURCE_AUDIT" if not failures else "FAIL_SOURCE_AUDIT",
        "scope": "Static inspection of NGINX location and upstream directives only; no NGINX parser, container, service, or browser was started.",
        "location_count": len(locations),
        "checks_passed": len(checks) - len(failures),
        "checks_failed": len(failures),
        "checks": checks,
        "limitations": [
            "Exact directive checks do not replace nginx -t or runtime route acceptance.",
            "Backend permission behavior is covered separately by Commerce/API route source audits.",
            "Proxy headers are passed through NGINX defaults; this audit checks only the explicit gate and upstream directives.",
        ],
    }
    (OUTPUT / "gateway_rbac_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    report = [
        "# Commerce gateway RBAC routing · static source audit",
        "",
        f"**Status:** `{audit['status']}`",
        "",
        f"- NGINX locations inventoried: {len(locations)}",
        f"- Routing/auth contracts passed: {audit['checks_passed']}/{len(checks)}",
        f"- Contracts failed: {len(failures)}",
        "",
        "Research analytics uses the Researcher session verifier; Commerce-batch and system diagnostics plus source-manifest review use the Admin verifier. NGINX denies Analytics internal paths. Commerce service prefixes map to the matching backend, whose route-level permission and service-token guards are checked separately.",
        "",
        "This is a source review only. NGINX syntax, Compose networking, identity behavior, and browser/runtime authorization remain unverified.",
        "",
        "See [machine-readable audit](gateway_rbac_audit.json).",
        "",
    ]
    (OUTPUT / "report.md").write_text("\n".join(report), encoding="utf-8")
    sources = (GATEWAY, ROOT / "infra/commerce/proxy-headers.conf", Path(__file__))
    (OUTPUT / "manifest.json").write_text(json.dumps({
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "source_sha256": {
            path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sources
        },
        "artifact_sha256": {
            name: hashlib.sha256((OUTPUT / name).read_bytes()).hexdigest()
            for name in ("gateway_rbac_audit.json", "report.md")
        },
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{audit['status']}: {len(checks)} gateway checks, {len(failures)} failures → {OUTPUT}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
