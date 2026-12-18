"""Verify the public payment webhook against a dedicated local Compose project."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import os
import subprocess
import sys
from pathlib import Path
from time import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = dict(
    line.split("=", 1) for line in (ROOT / ".env.commerce").read_text().splitlines()
    if line and "=" in line and not line.startswith("#")
)
SAFE_AUDIT_KEYS = {"_id", "occurred_at", "correlation_id", "actor_role", "action", "reason_code", "body_size_bytes"}


def run_payment_python(project: str, source: str) -> dict:
    command = [
        "docker", "compose", "--env-file", str(ROOT / ".env.commerce"),
        "-f", str(ROOT / "compose.commerce.yml"), "-p", project,
        "exec", "-T", "payment", "python", "-",
    ]
    result = subprocess.run(command, input=source, text=True, capture_output=True, timeout=45)
    if result.returncode:
        detail = next((line.strip() for line in reversed(result.stderr.splitlines()) if line.strip()), "unknown error")
        detail = re.sub(r"mongodb://[^\s]+", "mongodb://[REDACTED]", detail)
        detail = re.sub(r"(?i)(password|secret|token)(\s*[:=]\s*)[^\s,}\"]+", r"\1\2[REDACTED]", detail)
        raise RuntimeError(f"isolated payment Mongo fixture operation failed: {detail[:180]}")
    marker = "WEBHOOK_SMOKE_JSON:"
    for line in result.stdout.splitlines():
        if line.startswith(marker):
            return json.loads(line[len(marker):])
    raise RuntimeError("isolated payment Mongo fixture returned no result")


def verify_project_gateway(project: str, origin: str) -> None:
    parsed = urlsplit(origin)
    env = {**os.environ, "COMMERCE_PORT": str(parsed.port), "COMMERCE_ORIGIN": origin.rstrip("/")}
    command = [
        "docker", "compose", "--env-file", str(ROOT / ".env.commerce"),
        "-f", str(ROOT / "compose.commerce.yml"), "-p", project,
        "port", "gateway", "80",
    ]
    result = subprocess.run(command, cwd=ROOT, env=env, check=True, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20)
    binding = urlsplit("http://" + result.stdout.strip())
    if binding.hostname not in {"127.0.0.1", "localhost"} or binding.port != parsed.port:
        raise RuntimeError("origin does not match the dedicated Compose gateway binding")


def canonical(event: dict) -> bytes:
    return json.dumps(event, sort_keys=True, separators=(",", ":")).encode()


def call_webhook(origin: str, secret: bytes, event: dict, *, valid_signature: bool = True) -> tuple[int, dict, str]:
    timestamp = int(time())
    body = canonical(event)
    signature = hmac.new(secret, str(timestamp).encode() + b"." + body, hashlib.sha256).hexdigest()
    if not valid_signature:
        signature = "0" * 64
    correlation_id = str(uuid4())
    req = Request(
        origin + "/payments/webhooks/provider", data=body, method="POST",
        headers={"Content-Type": "application/json", "X-Sandbox-Signature": f"t={timestamp},v1={signature}",
                 "X-Correlation-Id": correlation_id},
    )
    try:
        response = build_opener(ProxyHandler({})).open(req, timeout=15)
    except HTTPError as exc:
        response = exc
    with response:
        payload = json.loads(response.read())
        return response.status, payload, correlation_id


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="Dedicated isolated project: olist-mvp-acceptance-webhook-YYYYMMDD")
    parser.add_argument("--origin", required=True, help="Loopback gateway origin for that project")
    parser.add_argument("--report-dir", help="Optional report parent directory")
    args = parser.parse_args()
    if not re.fullmatch(r"olist-mvp-acceptance-webhook-[0-9]{8}", args.project):
        parser.error("--project must use the dedicated olist-mvp-acceptance-webhook-YYYYMMDD name")
    parts = urlsplit(args.origin)
    if parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "localhost"} or not parts.port:
        parser.error("--origin must be an explicit http://127.0.0.1:<port> or localhost origin")
    secret_text = SETTINGS.get("COMMERCE_PAYMENT_WEBHOOK_SECRET", "")
    if len(secret_text) < 32:
        parser.error("configured webhook key is unavailable")
    secret = secret_text.encode()

    run_id = str(uuid4())
    report_root = Path(args.report_dir) if args.report_dir else ROOT / "artifacts/v6/commerce/t33-webhook-smoke-runs"
    run_dir = report_root / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, text=True,
                                capture_output=True).stdout.strip()
    except Exception as exc:
        raise RuntimeError("could not identify source commit") from exc

    report = {
        "test_id": "T33-public-webhook-route",
        "run_id": run_id,
        "source_commit": commit,
        "project": args.project,
        "gateway_origin": args.origin.rstrip("/"),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "result": "FAIL",
        "checks": [],
    }
    try:
        verify_project_gateway(args.project, args.origin)
        ids = {name: str(uuid4()) for name in ("success", "amount", "provider", "invalid")}
        event_ids = {name: str(uuid4()) for name in ("success", "amount", "provider", "invalid")}
        tx_ids = {name: str(uuid4()) for name in ids}
        fixture_time = datetime.now(timezone.utc)
        fixture_time = fixture_time.replace(microsecond=(fixture_time.microsecond // 1000) * 1000)
        orders = {
            name: {"_id": ids[name], "order_id": ids[name], "payment_id": str(uuid4()),
                   "total_minor": amount, "currency": "BRL", "method": "SANDBOX_SUCCESS",
                   "provider": "sandbox", "sandbox": True, "provider_transaction_id": tx_ids[name],
                   "provider_event_id": None, "status": "PENDING", "updated_at": fixture_time}
            for name, amount in (("success", 15700), ("amount", 8300), ("provider", 9900), ("invalid", 12300))
        }
        fixture_json = json.dumps(list(orders.values()), default=lambda value: value.isoformat())
        id_filter = repr({"_id": {"$in": list(ids.values())}})
        projection = repr({"_id": 1, "updated_at": 1})
        seed_code = (
            "import json, os\nfrom datetime import datetime\nfrom pymongo import MongoClient\n"
            f"fixtures = json.loads({fixture_json!r})\n"
            "client=MongoClient(os.environ['MONGO_URI'], serverSelectionTimeoutMS=10000)\n"
            "db=client.get_default_database(); client.admin.command('ping')\n"
            "preexisting={name:db[name].count_documents({}) for name in ('payments','payment_webhook_events','outbox_events','webhook_security_events')}\n"
            "if any(preexisting.values()): raise RuntimeError('dedicated test database is not empty')\n"
            "db.payments.insert_many([{**row, 'updated_at': datetime.fromisoformat(row['updated_at'])} for row in fixtures])\n"
            f"saved=list(db.payments.find({id_filter}, {projection}))\n"
            "print('WEBHOOK_SMOKE_JSON:'+json.dumps({'seeded':len(fixtures),'updated_at':{x['_id']:x['updated_at'].isoformat() for x in saved}}))\n"
        )
        seeded = run_payment_python(args.project, seed_code)
        if seeded.get("seeded") != 4:
            raise AssertionError("isolated payment fixture count mismatch")
        report["checks"].append({"name": "isolated_pending_fixtures", "result": "PASS", "count": 4})

        def make_event(name: str, *, event_id: str | None = None, total: int | None = None, transaction: str | None = None) -> dict:
            return {"provider_event_id": event_id or event_ids[name], "order_id": ids[name], "status": "SUCCEEDED",
                    "total_minor": total if total is not None else orders[name]["total_minor"], "currency": "BRL",
                    "provider_transaction_id": transaction or tx_ids[name]}

        success_event = make_event("success")
        status, receipt, success_correlation = call_webhook(args.origin.rstrip("/"), secret, success_event)
        assert status == 200 and receipt.get("duplicate") is False and receipt.get("status") == "SUCCEEDED"
        report["checks"].append({"name": "signed_success_via_gateway", "result": "PASS", "http_status": status})

        status, replay, replay_correlation = call_webhook(args.origin.rstrip("/"), secret, success_event)
        assert status == 200 and replay.get("duplicate") is True and replay.get("status") == "SUCCEEDED"
        report["checks"].append({"name": "exact_replay_idempotency", "result": "PASS", "http_status": status})

        cases = [
            ("changed_event_payload_conflict", make_event("success", total=orders["success"]["total_minor"] + 1), "WEBHOOK_EVENT_CONFLICT"),
            ("amount_conflict", make_event("amount", total=orders["amount"]["total_minor"] + 1), "PAYMENT_AMOUNT_CONFLICT"),
            ("provider_transaction_conflict", make_event("provider", transaction=str(uuid4())), "PAYMENT_PROVIDER_CONFLICT"),
        ]
        rejection_correlations = {"INVALID_WEBHOOK_SIGNATURE": None}
        for name, event, expected_code in cases:
            status, body, correlation_id = call_webhook(args.origin.rstrip("/"), secret, event)
            code = body.get("error", {}).get("code")
            assert status == 409 and code == expected_code
            rejection_correlations[expected_code] = correlation_id
            report["checks"].append({"name": name, "result": "PASS", "http_status": status, "error_code": code})

        invalid_event = make_event("invalid")
        status, body, invalid_correlation = call_webhook(args.origin.rstrip("/"), secret, invalid_event, valid_signature=False)
        code = body.get("error", {}).get("code")
        assert status == 401 and code == "INVALID_WEBHOOK_SIGNATURE"
        rejection_correlations["INVALID_WEBHOOK_SIGNATURE"] = invalid_correlation
        report["checks"].append({"name": "invalid_signature_rejected", "result": "PASS", "http_status": status, "error_code": code})

        snapshot_code = (
            "import json, os\nfrom pymongo import MongoClient\n"
            f"orders = json.loads({json.dumps(list(ids.values()))!r})\n"
            f"events = json.loads({json.dumps(list(event_ids.values()))!r})\n"
            f"correlations = json.loads({json.dumps(list(rejection_correlations.values()))!r})\n"
            "client=MongoClient(os.environ['MONGO_URI'], serverSelectionTimeoutMS=10000); db=client.get_default_database()\n"
            "payments=list(db.payments.find({'_id': {'$in': orders}}, {'_id':1,'status':1,'provider_event_id':1,'updated_at':1,'webhook_received_at':1,'total_minor':1,'provider_transaction_id':1}))\n"
            "for p in payments:\n p['updated_at']=p['updated_at'].isoformat() if hasattr(p.get('updated_at'),'isoformat') else p.get('updated_at')\n p['webhook_received_at']=p['webhook_received_at'].isoformat() if hasattr(p.get('webhook_received_at'),'isoformat') else p.get('webhook_received_at')\n"
            "webhook_events=list(db.payment_webhook_events.find({'_id': {'$in': events}}, {'_id':1,'order_id':1,'status':1}))\n"
            "security=list(db.webhook_security_events.find({'correlation_id': {'$in': correlations}}))\n"
            "security_summary=[{'correlation_id':x.get('correlation_id'),'actor_role':x.get('actor_role'),'action':x.get('action'),'reason_code':x.get('reason_code'),'body_size_bytes':x.get('body_size_bytes'),'keys':sorted(x.keys())} for x in security]\n"
            "outbox=list(db.outbox_events.find({'order_id': {'$in': orders}}, {'_id':0,'order_id':1,'event_type':1,'correlation_id':1}))\n"
            "print('WEBHOOK_SMOKE_JSON:'+json.dumps({'payments':payments,'webhook_events':webhook_events,'security_events':security_summary,'outbox_events':outbox}))\n"
        )
        actual = run_payment_python(args.project, snapshot_code)
        by_order = {row["_id"]: row for row in actual["payments"]}
        assert set(by_order) == set(ids.values())
        assert by_order[ids["success"]]["status"] == "SUCCEEDED"
        assert by_order[ids["success"]]["provider_event_id"] == event_ids["success"]
        assert by_order[ids["success"]].get("webhook_received_at")
        for name in ("amount", "provider", "invalid"):
            row = by_order[ids[name]]
            assert row["status"] == "PENDING" and row.get("provider_event_id") is None
            assert row.get("webhook_received_at") is None
            assert row["updated_at"] == seeded["updated_at"][ids[name]]
        assert len(actual["webhook_events"]) == 1
        assert actual["webhook_events"][0]["_id"] == event_ids["success"]
        assert len(actual["outbox_events"]) == 1 and actual["outbox_events"][0]["order_id"] == ids["success"]
        security_by_correlation = {row["correlation_id"]: row for row in actual["security_events"]}
        expected_security = {value: key for key, value in rejection_correlations.items()}
        assert set(security_by_correlation) == set(expected_security)
        for correlation_id, reason in expected_security.items():
            event = security_by_correlation[correlation_id]
            assert event["actor_role"] == "UNVERIFIED_PROVIDER" and event["action"] == "payment.webhook.rejected"
            assert event["reason_code"] == reason and event["body_size_bytes"] > 0
            assert set(event["keys"]) <= SAFE_AUDIT_KEYS
        report["checks"].append({"name": "rejections_are_non_mutating_and_audited_safely", "result": "PASS",
                                 "unchanged_payments": 3, "webhook_events_created": 1, "security_rejections": len(actual["security_events"])})
        report["result"] = "PASS"
        report["fixture"] = {"order_ids": ids, "event_ids": event_ids}
        print(f"PASS: public payment webhook route ({run_id})")
    except Exception as exc:
        detail = re.sub(r"mongodb://[^\s]+", "mongodb://[REDACTED]", str(exc))
        detail = re.sub(r"(?i)(password|secret|token)(\s*[:=]\s*)[^\s,}\"]+", r"\1\2[REDACTED]", detail)
        report["error"] = f"{type(exc).__name__}: {detail[:220]}"
        print(f"FAIL: public payment webhook route ({type(exc).__name__}: {detail[:160]})", file=sys.stderr)
        raise
    finally:
        report["completed_at"] = datetime.now(timezone.utc).isoformat()
        (run_dir / "test_report_v1.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
