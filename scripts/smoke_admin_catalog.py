"""Exercise Admin catalog and inventory mutations through an isolated gateway."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import smoke_commerce as smoke

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="Isolated local Commerce gateway origin")
    parser.add_argument("--report-dir", help="Optional report parent directory")
    args = parser.parse_args()
    if not args.origin.startswith(("http://127.0.0.1:", "http://localhost:")):
        parser.error("--origin must point to a loopback gateway")

    smoke.ORIGIN = args.origin.rstrip("/")
    report_id = str(uuid4())
    report_dir = Path(args.report_dir) if args.report_dir else ROOT / "artifacts/v6/commerce/admin-catalog-smoke-runs"
    run_dir = report_dir / report_id
    run_dir.mkdir(parents=True, exist_ok=False)
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ).stdout.strip()
    checks: list[dict] = []
    report: dict = {
        "run_id": report_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "source_commit": commit,
        "origin": smoke.ORIGIN,
        "result": "FAIL",
        "checks": checks,
    }
    try:
        admin = smoke.client()
        smoke.login(admin, "admin", "admin.ops@olist.demo", "COMMERCE_ADMIN_PASSWORD")
        session, _ = smoke.api(admin, "/api/auth/me")
        assert session["user"]["role"] == "ADMIN"
        checks.append({"name": "admin_login", "result": "PASS"})

        options, _ = smoke.api(admin, "/api/admin/products/options")
        assert options["categories"] and options["sellers"]
        category = options["categories"][0]
        seller = options["sellers"][0]
        checks.append({"name": "catalog_options", "result": "PASS", "categories": len(options["categories"]), "sellers": len(options["sellers"])})

        suffix = uuid4().hex[:12]
        original_name = f"MVP acceptance {suffix}"
        product, _ = smoke.api(admin, "/api/admin/products", method="POST", origin=smoke.ORIGIN,
            payload={"name": original_name, "category_id": category["category_id"],
                     "seller_id": seller["seller_id"], "price_minor": 1299,
                     "on_hand": 4, "reason": "Isolated MVP acceptance fixture"})
        product_id, sku = product["product_id"], product["sku"]
        assert product["name"] == original_name and product["on_hand"] == 4 and product["price_version"] == 1
        checks.append({"name": "product_create", "result": "PASS", "product_id": product_id, "sku": sku})

        renamed = f"{original_name} updated"
        rename, _ = smoke.api(admin, f"/api/admin/products/{product_id}", method="PATCH", origin=smoke.ORIGIN,
            payload={"expected_name": original_name, "name": renamed, "reason": "Verify product rename"})
        assert rename["name"] == renamed and rename["changed"] is True
        stale_rename, _ = smoke.api(admin, f"/api/admin/products/{product_id}", 409, method="PATCH", origin=smoke.ORIGIN,
            payload={"expected_name": original_name, "name": "Stale rename attempt", "reason": "Verify stale rename"})
        assert stale_rename["error"]["code"] == "PRODUCT_CHANGED"
        checks.append({"name": "product_rename_and_stale_write", "result": "PASS", "stale_code": stale_rename["error"]["code"]})

        offer, _ = smoke.api(admin, f"/api/admin/products/offers/{sku}", method="PATCH", origin=smoke.ORIGIN,
            payload={"expected_price_version": 1, "price_minor": 1599, "visible": False,
                     "reason": "Verify offer version update"})
        assert offer["price_minor"] == 1599 and offer["visible"] is False and offer["price_version"] == 2
        stale_offer, _ = smoke.api(admin, f"/api/admin/products/offers/{sku}", 409, method="PATCH", origin=smoke.ORIGIN,
            payload={"expected_price_version": 1, "price_minor": 1799,
                     "reason": "Verify stale price version"})
        assert stale_offer["error"]["code"] == "OFFER_CHANGED"
        checks.append({"name": "offer_update_and_stale_version", "result": "PASS", "stale_code": stale_offer["error"]["code"]})

        stock, _ = smoke.api(admin, f"/api/admin/inventory/{sku}", method="PATCH", origin=smoke.ORIGIN,
            payload={"expected_on_hand": 4, "delta": 3, "reason": "Verify inventory adjustment"})
        assert stock["previous_on_hand"] == 4 and stock["on_hand"] == 7 and stock["available"] == 7
        stale_stock, _ = smoke.api(admin, f"/api/admin/inventory/{sku}", 409, method="PATCH", origin=smoke.ORIGIN,
            payload={"expected_on_hand": 4, "delta": 1, "reason": "Verify stale stock guard"})
        assert stale_stock["error"]["code"] == "INVENTORY_CHANGED"
        checks.append({"name": "inventory_adjustment_and_stale_write", "result": "PASS", "stale_code": stale_stock["error"]["code"]})

        catalog_audit, _ = smoke.api(admin, f"/api/admin/products/{product_id}/audit")
        catalog_actions = {row["action"] for row in catalog_audit}
        assert {"catalog.product_created", "catalog.product_renamed", "catalog.offer_updated"} <= catalog_actions
        inventory_audit, _ = smoke.api(admin, f"/api/admin/inventory/{sku}/audit")
        assert any(row["action"] == "inventory.adjustment" and row["delta"] == 3 for row in inventory_audit)
        checks.append({"name": "catalog_and_inventory_audit", "result": "PASS", "catalog_events": len(catalog_audit), "inventory_events": len(inventory_audit)})
        report["result"] = "PASS"
        report["fixture"] = {"product_id": product_id, "sku": sku, "final_name": renamed,
                             "price_minor": offer["price_minor"], "price_version": offer["price_version"],
                             "on_hand": stock["on_hand"]}
        print(f"PASS: Admin catalog and inventory acceptance ({report_id})")
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        print(f"FAIL: Admin catalog and inventory acceptance ({type(exc).__name__})", file=sys.stderr)
        raise
    finally:
        report["completed_at"] = datetime.now(timezone.utc).isoformat()
        (run_dir / "test_report_v1.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
