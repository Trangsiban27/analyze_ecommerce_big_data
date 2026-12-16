"""Audit V6 T31 server-side checkout price and total integrity evidence."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
ORDER = ROOT / "services/order/main.py"
SMOKE = ROOT / "scripts/smoke_commerce_checkout.py"
WORKFLOW = ROOT / "services/order/workflow.py"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t31-checkout-integrity-v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(name: str, path: Path, fragments: tuple[str, ...]) -> dict:
    source = path.read_text(encoding="utf-8")
    missing = [fragment for fragment in fragments if fragment not in source]
    return {
        "check": name,
        "status": "PASS" if not missing else "FAIL",
        "file": path.relative_to(ROOT).as_posix(),
        "required_fragments": len(fragments),
        "missing_fragments": missing,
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

    checks = [
        check("checkout_request_rejects_client_price_fields", ORDER, (
            'model_config = ConfigDict(extra="forbid")',
            "class CheckoutRequest(InputModel):",
            "quote_id: UUID",
            'payment_method: PaymentMethod',
        )),
        check("quote_prices_items_and_shipping_on_server", ORDER, (
            'line = {key: offer[key] for key in ("sku", "name", "product_id", "seller_id", "price_minor", "price_version")}',
            'subtotal = sum(item["qty"] * item["price_minor"] for item in snapshot)',
            'freight = 1200 if same_state else 2200',
            '"currency": "BRL", "items_total_minor": subtotal',
            '"shipping_minor": freight, "total_minor": subtotal + freight',
        )),
        check("quote_bound_to_owner_cart_version_and_expiry", ORDER, (
            '"customer_id": customer_id, "cart_version": contents["version"]',
            '"expires_at": timestamp + timedelta(minutes=10)',
            'db.quotes.find_one({"_id": quote_id, "customer_id": customer_id}, session=session)',
            'if current_quote["expires_at"] <= timestamp:',
            'db.carts.update_one({"_id": customer_id, "version": current_quote["cart_version"]}',
        )),
        check("order_persists_whitelisted_server_quote_snapshot", ORDER, (
            'doc = {key: current_quote[key] for key in ("quote_id", "items", "address", "currency", "items_total_minor",',
            '"shipping_minor", "total_minor", "estimated_delivery_at")}',
            '"payment_method": payload.payment_method',
        )),
        check("payment_uses_persisted_order_amount", WORKFLOW, (
            '"items_total_minor": order["items_total_minor"]',
            '"shipping_minor": order["shipping_minor"]',
            '"total_minor": order["total_minor"]',
        )),
        check("smoke_test_rejects_repricing_and_reconciles_quote_order", SMOKE, (
            '"items_total_minor": 1, "shipping_minor": 0, "total_minor": 1',
            'error["error"]["code"] == "VALIDATION_ERROR"',
            'assert cart["items"] and cart["items"][0]["sku"] == quote["items"][0]["sku"]',
            'assert quote["items_total_minor"] == sum(item["qty"] * item["price_minor"] for item in quote["items"])',
            'assert order["total_minor"] == quote["total_minor"]',
            'assert sum(item["qty"] * item["price_minor"] for item in order["items"]) == quote["items_total_minor"]',
        )),
    ]

    failed = [item["check"] for item in checks if item["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T31 source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    log = "\n".join([f"{item['check']}: {item['status']}" for item in checks] + [
        f"gateway_health_probe: {probe['status']}",
        "runtime_smoke: NOT_RUN",
        "fixture_size: 0",
        "scope: source and smoke-scenario inspection only; no HTTP acceptance claimed",
    ]) + "\n"
    (OUTPUT / "audit_output.txt").write_text(log, encoding="utf-8")

    audit = {
        "audit_id": "v6-t31-checkout-integrity-audit-v1",
        "spec_test_id": "T31",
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
            "scenarios_present": True,
            "reason": "The local Commerce gateway is unavailable in this environment.",
        },
        "covered_acceptance_conditions": {
            "quote_uses_server_catalog_price": "IMPLEMENTED_SOURCE_REVIEWED",
            "shipping_and_total_calculated_server_side": "IMPLEMENTED_SOURCE_REVIEWED",
            "client_cannot_submit_price_or_total": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "order_matches_server_quote_snapshot": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "quote_bound_to_owner_and_cart_revision": "IMPLEMENTED_SOURCE_REVIEWED",
        },
        "fixture_size": 0,
        "error_count": 0,
        "limitations": [
            "Source inspection and smoke-script coverage do not prove deployed transaction behavior.",
            "Runtime price-tampering and quote-to-order reconciliation remain pending a running Commerce stack.",
        ],
    }
    write_json(OUTPUT / "t31_audit.json", audit)
    report = f"""# T31 · Checkout price and total integrity audit

**Result:** `PARTIAL_V6` — server-side quote/order controls and tampering smoke scenarios are present; runtime acceptance was not run.

The source review passed {len(checks)}/{len(checks)} checks. Checkout accepts only `quote_id` and a sandbox payment method; the request model forbids extra fields. The server reads current catalog offers, snapshots unit prices and versions, calculates item subtotal and shipping, and stores the quote in BRL with an owner, cart revision, and expiry. Order creation looks up that quote by both ID and authenticated customer, checks expiry and cart version, then copies a fixed list of server quote fields into the persisted order. Payment uses the persisted order amounts.

The checkout smoke script now sends client-supplied item prices, subtotal, shipping, and total and expects a 400 validation error while confirming the cart remains available. It reconciles the quote line sum and compares the resulting order's currency and monetary fields to the quote. These cases were not executed. The local gateway health probe returned `{probe['status']}`; fixture size is 0.

T31 remains `NOT_VERIFIED` at runtime until the smoke script passes against a running Commerce stack. Source presence alone is not a runtime PASS.

See [machine-readable audit](t31_audit.json), [captured source checks](audit_output.txt), and [checkout smoke script](../../../scripts/smoke_commerce_checkout.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = ["t31_audit.json", "audit_output.txt", "report.md"]
    code_files = [ORDER, WORKFLOW, SMOKE, SPEC]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "audit_code_sha256": sha256(Path(__file__)),
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T31 {audit['status']}: {len(checks)}/{len(checks)} source checks; runtime {probe['status']} → {OUTPUT}")


if __name__ == "__main__":
    main()
