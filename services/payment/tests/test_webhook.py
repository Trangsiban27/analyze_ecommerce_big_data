from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "services/common"))
spec = importlib.util.spec_from_file_location("commerce_payment_main", ROOT / "services/payment/main.py")
payment = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = payment
spec.loader.exec_module(payment)

SECRET = b"test-webhook-secret-that-is-long-enough-32-bytes"
ORDER_ID = "12345678-1234-5678-1234-567812345678"
EVENT_ID = "provider-event-001"
TRANSACTION_ID = "provider-tx-001"


class FakeCollection:
    def __init__(self, documents=None):
        self.documents = documents or {}
        self.inserted = []

    def find_one(self, query, session=None):
        return self.documents.get(query.get("_id"))

    def update_one(self, query, update, session=None):
        document = self.documents.get(query.get("_id"))
        if not document or (query.get("status") and document.get("status") != query["status"]):
            return SimpleNamespace(matched_count=0)
        document.update(update.get("$set", {}))
        return SimpleNamespace(matched_count=1)

    def insert_one(self, document, session=None):
        self.documents[document["_id"]] = dict(document)
        self.inserted.append(document)
        return SimpleNamespace(inserted_id=document["_id"])


class FakeSession:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def with_transaction(self, callback):
        return callback(self)


class FakeMongo:
    def start_session(self):
        return FakeSession()


class FakeDatabase:
    def __init__(self, *, method="SANDBOX_SUCCESS", total_minor=3500, status="PENDING"):
        self.payments = FakeCollection({ORDER_ID: {
            "_id": ORDER_ID,
            "order_id": ORDER_ID,
            "payment_id": "payment-001",
            "method": method,
            "total_minor": total_minor,
            "currency": "BRL",
            "status": status,
            "provider_transaction_id": TRANSACTION_ID,
            "provider_event_id": EVENT_ID,
        }})
        self.payment_webhook_events = FakeCollection()
        self.webhook_security_events = FakeCollection()


def signed_event(monkeypatch, *, status="SUCCEEDED", total_minor=3500,
                 provider_transaction_id=TRANSACTION_ID):
    monkeypatch.setenv("COMMERCE_PAYMENT_WEBHOOK_SECRET", SECRET.decode())
    event = payment.ProviderWebhook(
        provider_event_id=EVENT_ID,
        order_id=UUID(ORDER_ID),
        status=status,
        total_minor=total_minor,
        currency="BRL",
        provider_transaction_id=provider_transaction_id,
    )
    raw = payment.canonical_webhook(event)
    timestamp = int(time.time())
    signature = payment.sign_webhook(SECRET, timestamp, raw)
    return raw, f"t={timestamp},v1={signature}"


def install_database(monkeypatch, database):
    monkeypatch.setattr(payment, "database", lambda: database)
    monkeypatch.setattr(payment, "mongo", FakeMongo)


def test_signature_accepts_current_hmac_and_rejects_bad_or_stale(monkeypatch):
    raw, valid_header = signed_event(monkeypatch)
    payment.verify_webhook(raw, valid_header)

    current = int(time.time())
    with pytest.raises(payment.ApiError) as invalid:
        payment.verify_webhook(raw, f"t={current},v1=" + "0" * 64)
    assert invalid.value.status == 401
    assert invalid.value.code == "INVALID_WEBHOOK_SIGNATURE"

    timestamp = int(time.time()) - payment.WEBHOOK_TOLERANCE_SECONDS - 1
    stale_signature = payment.sign_webhook(SECRET, timestamp, raw)
    with pytest.raises(payment.ApiError) as stale:
        payment.verify_webhook(raw, f"t={timestamp},v1={stale_signature}")
    assert stale.value.code == "WEBHOOK_EXPIRED"


@pytest.mark.parametrize("field", ["card_number", "cvv", "cvc", "cardholder_name"])
def test_sandbox_payment_contract_rejects_cardholder_data(field):
    with pytest.raises(ValidationError):
        payment.SandboxPayment.model_validate({
            "total_minor": 3500, "currency": "BRL", "method": "SANDBOX_SUCCESS", field: "sensitive",
        })

    event = {
        "provider_event_id": EVENT_ID, "order_id": ORDER_ID, "status": "SUCCEEDED",
        "total_minor": 3500, "currency": "BRL", "provider_transaction_id": TRANSACTION_ID,
        field: "sensitive",
    }
    with pytest.raises(ValidationError):
        payment.ProviderWebhook.model_validate(event)


def test_rejected_webhook_endpoint_records_only_safe_metadata(monkeypatch, caplog):
    db = FakeDatabase()
    install_database(monkeypatch, db)
    monkeypatch.setenv("COMMERCE_PAYMENT_WEBHOOK_SECRET", SECRET.decode())
    body = b'{"email":"private@example.test","card_number":"4111111111111111","cvv":"123"}'
    signature = f"t={int(time.time())},v1=" + "0" * 64

    response = TestClient(payment.app).post(
        "/payments/webhooks/provider", content=body,
        headers={"X-Sandbox-Signature": signature},
    )

    assert response.status_code == 401
    assert len(db.webhook_security_events.inserted) == 1
    entry = db.webhook_security_events.inserted[0]
    assert set(entry) == {
        "_id", "occurred_at", "correlation_id", "actor_role", "action", "reason_code", "body_size_bytes",
    }
    assert entry["reason_code"] == "INVALID_WEBHOOK_SIGNATURE"
    assert entry["body_size_bytes"] == len(body)
    assert body.decode() not in str(entry)
    assert signature not in caplog.text
    assert "private@example.test" not in caplog.text
    assert "4111111111111111" not in caplog.text
    assert db.payments.documents[ORDER_ID]["status"] == "PENDING"


@pytest.mark.parametrize(
    ("method", "event_status"),
    [("SANDBOX_SUCCESS", "SUCCEEDED"), ("SANDBOX_FAILURE", "FAILED")],
)
def test_webhook_applies_once_and_duplicate_delivery_is_idempotent(monkeypatch, method, event_status):
    db = FakeDatabase(method=method)
    install_database(monkeypatch, db)
    raw, signature = signed_event(monkeypatch, status=event_status)
    recorded_events = []
    monkeypatch.setattr(payment, "write_order_event", lambda *args, **kwargs: recorded_events.append(args))

    result = payment.apply_webhook(raw, signature, "00000000-0000-4000-8000-000000000001")
    duplicate = payment.apply_webhook(raw, signature, "00000000-0000-4000-8000-000000000002")

    assert result.duplicate is False
    assert result.status == event_status
    assert duplicate.duplicate is True
    assert duplicate.status == event_status
    assert db.payments.documents[ORDER_ID]["status"] == event_status
    assert len(db.payment_webhook_events.inserted) == 1
    assert len(recorded_events) == 1


def test_same_provider_event_id_with_changed_payload_is_rejected(monkeypatch):
    db = FakeDatabase(status="SUCCEEDED")
    db.payment_webhook_events.documents[EVENT_ID] = {"_id": EVENT_ID, "payload_hash": "0" * 64}
    install_database(monkeypatch, db)
    raw, signature = signed_event(monkeypatch)

    with pytest.raises(payment.ApiError) as conflict:
        payment.apply_webhook(raw, signature, "00000000-0000-4000-8000-000000000001")
    assert conflict.value.status == 409
    assert conflict.value.code == "WEBHOOK_EVENT_CONFLICT"


@pytest.mark.parametrize(
    ("event_status", "total_minor", "transaction_id", "expected_code"),
    [
        ("SUCCEEDED", 3501, TRANSACTION_ID, "PAYMENT_AMOUNT_CONFLICT"),
        ("SUCCEEDED", 3500, "different-tx", "PAYMENT_PROVIDER_CONFLICT"),
        ("FAILED", 3500, TRANSACTION_ID, "PAYMENT_PROVIDER_CONFLICT"),
    ],
)
def test_webhook_rejects_amount_or_provider_mismatch(
    monkeypatch, event_status, total_minor, transaction_id, expected_code
):
    db = FakeDatabase()
    install_database(monkeypatch, db)
    raw, signature = signed_event(
        monkeypatch,
        status=event_status,
        total_minor=total_minor,
        provider_transaction_id=transaction_id,
    )

    with pytest.raises(payment.ApiError) as conflict:
        payment.apply_webhook(raw, signature, "00000000-0000-4000-8000-000000000001")
    assert conflict.value.status == 409
    assert conflict.value.code == expected_code
    assert db.payment_webhook_events.inserted == []

