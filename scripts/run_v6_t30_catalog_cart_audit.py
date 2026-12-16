"""Audit V6 T30 catalog, stock, price, and cart validation evidence."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "services/catalog/main.py"
CHECKOUT = ROOT / "services/catalog/checkout.py"
ORDER = ROOT / "services/order/main.py"
ORDER_SMOKE = ROOT / "scripts/smoke_commerce_checkout.py"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t30-catalog-cart-v1"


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
        check("catalog_stock_and_public_product_integrity", CATALOG, (
            'max(row["on_hand"] - row["reserved"], 0)',
            'stock.get(item["sku"], 0)',
            'if not product or not offers:',
            'raise ApiError(404, "NOT_FOUND", "Sản phẩm hiện không có trong cửa hàng.")',
            'return {**doc, "offers": add_stock(doc["offers"])}',
        )),
        check("cart_sku_quantity_and_stock_guards", ORDER, (
            r'Sku = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,100}$")]'.replace("\\\"", "\""),
            "qty: int = Field(ge=1, le=99, strict=True)",
            'offer = offers_for((sku,), request).get(sku)',
            'if not offer or offer["available"] < payload.qty:',
            'raise ApiError(409, "STOCK_UNAVAILABLE", "Số lượng vượt quá tồn kho khả dụng.")',
        )),
        check("internal_offer_uses_active_listing_and_authoritative_price", CHECKOUT, (
            'db.offers.find({"_id": {"$in": payload.skus}, "visible": True})',
            '"price_minor": doc["price_minor"]',
            '"available": max(stock[doc["_id"]]["on_hand"] - stock[doc["_id"]]["reserved"], 0)',
            'if doc["_id"] in stock else 0',
        )),
        check("checkout_quote_rechecks_stock_and_snapshots_price", ORDER, (
            'if not offer or offer["available"] < qty:',
            '"price_minor", "price_version"',
            '"currency": "BRL"',
        )),
        check("smoke_test_covers_invalid_and_valid_catalog_cart_paths", ORDER_SMOKE, (
            'assert offer["available"] == 1 and offer["price_minor"] > 0',
            '"/api/user/catalog/products/nonexistent-product-for-smoke", 404',
            'for qty in (0, -1):',
            'error["error"]["code"] == "VALIDATION_ERROR"',
            '"/api/user/cart/items/nonexistent-sku-for-smoke", 409',
            '"error"]["code"] == "STOCK_UNAVAILABLE"',
            'offer["available"] + 1',
            'cart["items"][0]["price_minor"] > 0',
        )),
    ]

    failed = [item["check"] for item in checks if item["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T30 source audit failed: {', '.join(failed)}")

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
        "audit_id": "v6-t30-catalog-cart-audit-v1",
        "spec_test_id": "T30",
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
            "public_product_detail_and_missing_product": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "catalog_stock_and_positive_price": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "zero_and_negative_cart_quantity_rejected": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "unknown_sku_rejected": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "quantity_above_available_stock_rejected": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "cart_price_and_availability_come_from_catalog_service": "IMPLEMENTED_SOURCE_REVIEWED",
        },
        "fixture_size": 0,
        "error_count": 0,
        "limitations": [
            "Source inspection and smoke-script coverage do not prove the deployed service behavior.",
            "Catalog/cart runtime acceptance remains pending a running Commerce stack and seeded one-unit SKU.",
        ],
    }
    write_json(OUTPUT / "t30_audit.json", audit)
    report = f"""# T30 · Catalog, stock, price, and cart audit

**Result:** `PARTIAL_V6` — implementation guards and boundary smoke scenarios are present; runtime acceptance was not run.

The source review passed {len(checks)}/{len(checks)} checks. Product detail returns 404 when the product has no visible listing. Public availability is calculated as `max(on_hand - reserved, 0)`, with absent stock treated as zero. Cart quantities must be integers from 1 through 99; the endpoint resolves the SKU through the catalog service and rejects unknown offers or quantities above availability. Checkout quotes recheck stock and snapshot server-side `price_minor`/`price_version` in BRL.

The checkout smoke script now covers a valid one-unit SKU and positive price, missing product, zero and negative quantities, a syntactically valid but unknown SKU, and a request exceeding available stock. It also asserts the cart returns the SKU, current availability, and positive server-provided price. These cases were not executed. The local gateway health probe returned `{probe['status']}`; fixture size is 0.

T30 remains `NOT_VERIFIED` at runtime until the smoke script passes against a seeded Commerce stack. Source presence alone is not a runtime PASS.

See [machine-readable audit](t30_audit.json), [captured source checks](audit_output.txt), and [checkout smoke script](../../../scripts/smoke_commerce_checkout.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = ["t30_audit.json", "audit_output.txt", "report.md"]
    code_files = [CATALOG, CHECKOUT, ORDER, ORDER_SMOKE, SPEC]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "audit_code_sha256": sha256(Path(__file__)),
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T30 {audit['status']}: {len(checks)}/{len(checks)} source checks; runtime {probe['status']} → {OUTPUT}")


if __name__ == "__main__":
    main()
