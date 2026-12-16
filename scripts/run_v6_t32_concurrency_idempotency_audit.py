"""Audit V6 T32 checkout concurrency and idempotency evidence."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
ORDER = ROOT / "services/order/main.py"
CATALOG = ROOT / "services/catalog/checkout.py"
SMOKE = ROOT / "scripts/smoke_commerce_checkout.py"
SPEC = ROOT / "spec/De_Cuong_Nghien_Cuu_Olist_V6.md"
OUTPUT = ROOT / "artifacts/v6/commerce/g0-t32-concurrency-idempotency-v1"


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
        check("customer_scoped_unique_idempotency_and_quote_keys", ORDER, (
            'for field in ("idempotency_key", "quote_id"):',
            'db.orders.create_index([("customer_id", 1), (field, 1)], unique=True,',
            'partialFilterExpression={field: {"$type": "string"}}',
        )),
        check("retry_lookup_and_conflict_handling", ORDER, (
            'keys = [{"idempotency_key": idempotency_key}, {"quote_id": quote_id}]',
            'search = {"customer_id": customer_id, "$or": keys}',
            'if len(matches) != 1 or matches[0]["quote_id"] != quote_id or matches[0]["payment_method"] != payload.payment_method:',
            'return matches[0]',
            'except DuplicateKeyError:',
        )),
        check("reservation_is_transactional_and_checks_available_stock", CATALOG, (
            'row["on_hand"] - row["reserved"] < item["qty"]',
            'with mongo().start_session() as session:',
            'return session.with_transaction(write)',
            'db.inventory.update_one({"_id": item["sku"]}, {"$inc": {"reserved": item["qty"]}}, session=session)',
        )),
        check("checkout_lock_has_database_uniqueness_fallback", ORDER, (
            'except RedisError:',
            'logger.info("Redis checkout lease unavailable; using MongoDB uniqueness")',
            'with checkout_lease(customer_id, quote_id), mongo().start_session() as session:',
        )),
        check("smoke_test_exercises_last_unit_race_and_no_duplicate_replays", SMOKE, (
            'if not args.sku or not args.product_id:',
            'product_id = args.product_id',
            'assert available() == 1',
            'ThreadPoolExecutor(max_workers=2)',
            'sorted(order["status"] for order in finals) == ["CANCELLED", "CONFIRMED"]',
            'finals[1 - winner]["failure_reason"] == "STOCK_UNAVAILABLE"',
            'assert place(account, quote)["order_id"] == order_id',
            'assert place(account, quote, key=alias_key)["order_id"] == order_id',
            'assert customer_order_ids(account) == (1, [order_id])',
            '"SANDBOX_FAILURE", status=409',
        )),
    ]
    failed = [item["check"] for item in checks if item["status"] != "PASS"]
    if failed:
        raise RuntimeError(f"T32 source audit failed: {', '.join(failed)}")

    probe = gateway_probe()
    OUTPUT.mkdir(parents=True)
    log = "\n".join([f"{item['check']}: {item['status']}" for item in checks] + [
        f"gateway_health_probe: {probe['status']}",
        "runtime_smoke: NOT_RUN",
        "fixture_size: 0",
        "scope: source and smoke-scenario inspection only; concurrency fixture was not executed",
    ]) + "\n"
    (OUTPUT / "audit_output.txt").write_text(log, encoding="utf-8")

    audit = {
        "audit_id": "v6-t32-concurrency-idempotency-audit-v1",
        "spec_test_id": "T32",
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
            "concurrency_and_retry_scenarios_present": True,
            "reason": "The local Commerce gateway and isolated one-unit SKU fixture are unavailable.",
        },
        "covered_acceptance_conditions": {
            "two_customers_compete_for_one_unit_no_oversell": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "duplicate_quote_or_idempotency_retry_returns_same_order": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "alternate_key_same_quote_does_not_duplicate_order": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "retry_does_not_increase_owner_order_count": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "mismatched_retry_is_rejected": "SMOKE_SCENARIO_PRESENT_NOT_RUN",
            "inventory_reservation_is_transactional": "IMPLEMENTED_SOURCE_REVIEWED",
        },
        "fixture_size": 0,
        "error_count": 0,
        "limitations": [
            "Smoke-script assertions are not runtime evidence until run against MongoDB, Redis, and the Commerce gateway.",
            "T32 needs a seeded SKU with exactly one available unit and a clean sandbox for repeatable acceptance.",
        ],
    }
    write_json(OUTPUT / "t32_audit.json", audit)
    report = f"""# T32 · Checkout concurrency and idempotency audit

**Result:** `PARTIAL_V6` — transactional controls and a race/retry smoke scenario are present; runtime acceptance was not run.

The source review passed {len(checks)}/{len(checks)} checks. Orders have unique per-customer indexes for idempotency key and quote ID. Retries are resolved against existing orders and conflicting quote/payment-method reuse returns 409. Inventory reservations run inside a Mongo transaction and check `on_hand - reserved`; a Redis checkout lease is an optimization with Mongo uniqueness as fallback.

The smoke script races two registered customers for the one-unit SKU and expects exactly one confirmed order and one stock-unavailable cancellation. It checks inventory reaches zero, same-key and alternate-key retries return the same order ID, the owner's order count remains one, and a mismatched payment-method retry returns 409. The race was not run. The local gateway health probe returned `{probe['status']}`; no fixture was created and fixture size is 0.

T32 remains `NOT_VERIFIED` at runtime until the race and replay scenarios pass against a clean Commerce stack with a dedicated one-unit SKU.

See [machine-readable audit](t32_audit.json), [captured source checks](audit_output.txt), and [checkout smoke script](../../../scripts/smoke_commerce_checkout.py).
"""
    (OUTPUT / "report.md").write_text(report, encoding="utf-8")

    evidence = ["t32_audit.json", "audit_output.txt", "report.md"]
    code_files = [ORDER, CATALOG, SMOKE, SPEC]
    write_json(OUTPUT / "manifest.json", {
        "audit_id": audit["audit_id"],
        "status": audit["status"],
        "audit_code_sha256": sha256(Path(__file__)),
        "code_sha256": {path.relative_to(ROOT).as_posix(): sha256(path) for path in code_files},
        "artifact_sha256": {name: sha256(OUTPUT / name) for name in evidence},
    })
    print(f"T32 {audit['status']}: {len(checks)}/{len(checks)} source checks; runtime {probe['status']} → {OUTPUT}")


if __name__ == "__main__":
    main()
