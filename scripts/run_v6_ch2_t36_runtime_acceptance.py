"""Exercise T36 risk-attempt persistence against the isolated Commerce stack."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import smoke_commerce as smoke

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "olist-mvp-acceptance-order-webhook-20261218"
ORIGIN = "http://127.0.0.1:8091"
RUN_ID = str(uuid4())
OUTPUT = ROOT / "artifacts/v6/commerce/t36-risk-attempt-runtime-runs" / RUN_ID


def compose(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", "compose", "--env-file", str(ROOT / ".env.commerce"),
         "-f", str(ROOT / "compose.commerce.yml"), "-p", PROJECT, *args],
        cwd=ROOT, env=env, text=True, capture_output=True, timeout=45,
    )


def db_read(order_id: str) -> dict:
    payload = json.dumps(order_id)
    script = (
        "import json, os\nfrom pymongo import MongoClient\n"
        f"order_id=json.loads({payload!r})\n"
        "client=MongoClient(os.environ['MONGO_URI'], serverSelectionTimeoutMS=10000)\n"
        "db=client.get_default_database()\n"
        "attempts=list(db.risk_assessments.find({'order_id':order_id,'source_system':'commerce_demo'},"
        "{'_id':1,'attempt_id':1,'event_id':1,'attempt_count':1,'status':1,'decision_status':1,"
        "'reason_code':1,'as_of':1,'assessed_at':1,'next_retry_at':1,'feature_version':1,"
        "'model_id':1,'bundle_hash':1,'raw_score':1,'calibrated_score':1,'shap_contributions':1})"
        ".sort('attempt_count',1))\n"
        "event=db.outbox_events.find_one({'order_id':order_id,'event_type':'OrderPlaced'},"
        "{'_id':1,'event_id':1,'risk_attempts':1,'risk_done_at':1,'risk_next_at':1})\n"
        "print('T36_RUNTIME_DB:'+json.dumps({'attempts':attempts,'event':event},default=str))\n"
    )
    # Pass the small read-only query as stdin; it never mutates MongoDB.
    result = subprocess.run(
        ["docker", "compose", "--env-file", str(ROOT / ".env.commerce"), "-f",
         str(ROOT / "compose.commerce.yml"), "-p", PROJECT, "exec", "-T", "order", "python", "-"],
        cwd=ROOT, input=script, text=True, capture_output=True, timeout=30,
    )
    if result.returncode:
        raise RuntimeError("read-only runtime inspection failed")
    marker = "T36_RUNTIME_DB:"
    for line in result.stdout.splitlines():
        if line.startswith(marker):
            return json.loads(line[len(marker):])
    raise RuntimeError("runtime inspection returned no marker")


def available_sku() -> tuple[str, str]:
    anonymous = smoke.client()
    path = "/api/user/catalog/products?limit=100"
    for _ in range(50):
        page, _ = smoke.api(anonymous, path, origin=ORIGIN)
        for item in page.get("items", []):
            if item.get("available", 0) > 0:
                product, _ = smoke.api(
                    anonymous, f"/api/user/catalog/products/{item['product_id']}", origin=ORIGIN,
                )
                offer = next((row for row in product.get("offers", [])
                              if row.get("sku") == item.get("sku") and row.get("available", 0) > 0), None)
                if offer:
                    return str(item["product_id"]), str(item["sku"])
        if not page.get("next_cursor"):
            break
        path = "/api/user/catalog/products?" + urlencode({"limit": 100, "cursor": page["next_cursor"]})
    raise AssertionError("isolated seed has no available product")


def wait_attempts(order_id: str, timeout: int = 50) -> dict:
    deadline = monotonic() + timeout
    last = {"attempts": [], "event": None}
    while monotonic() < deadline:
        last = db_read(order_id)
        if (len(last["attempts"]) >= 3 and last.get("event")
                and last["event"].get("risk_done_at") is not None):
            return last
        sleep(1)
    raise AssertionError(
        f"risk retry did not finish within {timeout}s; observed {len(last['attempts'])} attempts"
    )


def main() -> int:
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    gateway = compose("port", "gateway", "80", env={
        **os.environ, "COMMERCE_PORT": "8091", "COMMERCE_ORIGIN": ORIGIN,
    })
    if gateway.returncode or urlsplit("http://" + gateway.stdout.strip()).port != 8091:
        raise RuntimeError("refusing to test without the isolated loopback gateway on port 8091")
    smoke.ORIGIN = ORIGIN
    response, _ = smoke.api(smoke.client(), "/health")
    if response.get("status") != "ok":
        raise RuntimeError("isolated gateway is unhealthy")

    report = {
        "test_id": "T36-risk-attempt-history-runtime",
        "run_id": RUN_ID,
        "project": PROJECT,
        "gateway_origin": ORIGIN,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "result": "FAIL",
        "shared_commerce_db_accessed": False,
        "checks": [],
    }
    stopped = False
    try:
        product_id, sku = available_sku()
        result = compose("stop", "analytics-api")
        if result.returncode:
            raise RuntimeError("could not stop scorer in isolated acceptance project")
        stopped = True

        customer = smoke.client()
        email = f"t36-attempt-{uuid4().hex}@example.test"
        password = uuid4().hex + "aA1!"
        smoke.api(customer, "/api/auth/register", 201, method="POST", origin=ORIGIN,
                  payload={"email": email, "password": password, "name": "T36 isolated acceptance"})
        smoke.api(customer, "/api/auth/login", method="POST", origin=ORIGIN,
                  payload={"email": email, "password": password, "portal": "shop"})
        address, _ = smoke.api(customer, "/api/user/me/addresses", 201, method="POST", origin=ORIGIN,
            payload={"label": "T36", "recipient_name": "Test", "recipient_phone": "+5511999990000",
                     "street": "Rua Demo", "number": "1", "city": "São Paulo", "state": "SP",
                     "zip_code": "01001-000"})
        smoke.api(customer, f"/api/user/cart/items/{sku}", method="PUT", origin=ORIGIN,
                  payload={"qty": 1})
        quote, _ = smoke.api(customer, "/api/user/checkout/quote", 201, method="POST", origin=ORIGIN,
                             payload={"address_id": address["address_id"]})
        placed, _ = smoke.api(customer, "/api/user/orders", 202, method="POST", origin=ORIGIN,
            payload={"quote_id": quote["quote_id"], "payment_method": "SANDBOX_SUCCESS"},
            headers={"Idempotency-Key": quote["quote_id"]})
        order_id = placed["order_id"]
        report["checks"].append({
            "name": "checkout_committed_while_scorer_stopped",
            "result": "PASS",
            "order_id": order_id,
            "product_id": product_id,
        })

        observed = wait_attempts(order_id)
        attempts = observed["attempts"]
        event = observed["event"]
        attempts.sort(key=lambda row: row.get("attempt_count", 0))
        required_ordinals = [1, 2, 3]
        if [row.get("attempt_count") for row in attempts] != required_ordinals:
            raise AssertionError("attempt ordinals are not exactly 1, 2, 3")
        for row in attempts:
            if (row.get("attempt_id") != f"{row.get('event_id')}:{row.get('attempt_count')}"
                    or row.get("status") != "UNAVAILABLE"
                    or row.get("decision_status") != "UNAVAILABLE"
                    or row.get("reason_code") != "SCORER_UNAVAILABLE"
                    or row.get("as_of") is None or row.get("assessed_at") is None
                    or row.get("feature_version") != "A_CORE_CHECKOUT_V1"
                    or any(row.get(key) is not None for key in
                           ("model_id", "bundle_hash", "raw_score", "calibrated_score", "shap_contributions"))):
                raise AssertionError("attempt row is missing lineage or exposes a score for unavailable inference")
        if event.get("risk_attempts") != 3 or event.get("risk_done_at") is None:
            raise AssertionError("risk outbox did not reach bounded terminal state")
        report["checks"].append({
            "name": "mongo_persists_three_immutable_attempt_rows_and_terminal_event",
            "result": "PASS",
            "attempt_ids": [row["attempt_id"] for row in attempts],
            "attempt_statuses": [row["decision_status"] for row in attempts],
            "attempts_persisted": len(attempts),
            "outbox_attempt_count": event["risk_attempts"],
            "terminal": True,
            "scores_and_shap_absent": True,
        })

        admin = smoke.client()
        smoke.api(admin, "/api/auth/login", method="POST", origin=ORIGIN,
                  payload={"email": "admin.ops@olist.demo",
                           "password": smoke.SETTINGS["COMMERCE_ADMIN_PASSWORD"], "portal": "admin"})
        detail, _ = smoke.api(admin, f"/api/admin/orders/{order_id}/risk")
        if detail.get("attempt_count") != 3 or detail.get("decision_status") != "UNAVAILABLE":
            raise AssertionError("Admin order risk detail does not resolve the latest attempt")
        matching = []
        total = None
        for page_number in range(1, 101):
            page, _ = smoke.api(admin, "/api/admin/risk-assessments?" + urlencode({
                "status": "UNAVAILABLE", "page": page_number, "limit": 100,
            }))
            total = page["total_matching"]
            matching.extend(row for row in page["items"] if row.get("order_id") == order_id)
            if page_number * 100 >= total:
                break
        if {row.get("attempt_id") for row in matching} != {row["attempt_id"] for row in attempts}:
            raise AssertionError("Admin attempt-history listing does not expose all three retry rows")
        report["checks"].append({
            "name": "admin_detail_latest_and_history_lists_each_attempt",
            "result": "PASS",
            "latest_attempt_count": detail["attempt_count"],
            "history_rows_for_order": len(matching),
            "total_unavailable_attempt_rows": total,
        })
        report["result"] = "PASS"
        print(f"PASS: T36 attempt-history runtime acceptance ({RUN_ID})")
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: acceptance assertion failed"
        print(f"FAIL: T36 runtime acceptance ({type(exc).__name__})", file=sys.stderr)
        raise
    finally:
        restore_failed = False
        if stopped:
            restored = compose("start", "analytics-api")
            report["scorer_restored"] = restored.returncode == 0
            restore_failed = restored.returncode != 0
            if restore_failed and report["result"] == "PASS":
                report["result"] = "FAIL"
        report["completed_at"] = datetime.now(timezone.utc).isoformat()
        OUTPUT.mkdir(parents=True, exist_ok=False)
        report_path = OUTPUT / "acceptance.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        manifest = {
            "artifact_id": "v6-ch2-t36-risk-attempt-history-runtime-v1",
            "run_id": RUN_ID,
            "result": report["result"],
            "project": PROJECT,
            "shared_commerce_db_accessed": False,
            "runner": str(Path(__file__).relative_to(ROOT)),
            "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "source_sha256": {
                "services/order/risk.py": hashlib.sha256((ROOT / "services/order/risk.py").read_bytes()).hexdigest(),
                "services/order/main.py": hashlib.sha256((ROOT / "services/order/main.py").read_bytes()).hexdigest(),
            },
            "artifact_sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(),
        }
        (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if restore_failed:
            raise RuntimeError("runtime acceptance finished but the scorer service could not be restored")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
