from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "services/common"))
from commerce import application  # noqa: E402


def test_request_log_contains_correlation_metadata_without_query_body_or_secrets(caplog):
    app = application("security-log-test")

    @app.post("/api/auth/login")
    def login():
        return {"ok": True}

    email = "private@example.test"
    password = "never-log-this-password"
    bearer = "never-log-this-bearer-token"
    cookie = "never-log-this-session-cookie"
    card = "4111111111111111"
    with caplog.at_level("INFO", logger="uvicorn.error"):
        response = TestClient(app).post(
            f"/api/auth/login?email={email}&password={password}",
            json={"email": email, "password": password, "card_number": card},
            headers={"Authorization": f"Bearer {bearer}", "Cookie": f"session={cookie}"},
        )

    assert response.status_code == 200
    records = [record.getMessage() for record in caplog.records if "security-log-test" in record.getMessage()]
    assert len(records) == 1
    record = records[0]
    assert '"route": "/api/auth/login"' in record
    assert '"status": 200' in record
    for secret in (email, password, bearer, cookie, card, "?email=", "Authorization", "Cookie"):
        assert secret not in record


def test_mongo_runtime_roles_make_audit_collections_append_only_and_sync_existing_users():
    source = (ROOT / "infra/commerce/users.js").read_text(encoding="utf-8")

    assert '{resource: {db: "commerce_orders", collection: "audit_events"}, actions: ["find", "insert", "createIndex", "createCollection"]}' in source
    assert '{resource: {db: "commerce_payments", collection: "payment_webhook_events"}, actions: ["find", "insert", "createIndex", "createCollection"]}' in source
    assert '{resource: {db: "commerce_payments", collection: "webhook_security_events"}, actions: ["find", "insert", "createIndex", "createCollection"]}' in source
    assert '"order_service", "commerce_orders", process.env.ORDER_DB_PASSWORD, "readWrite", "order_service_runtime"' in source
    assert '"payment_service", "commerce_payments", process.env.PAYMENT_DB_PASSWORD, "readWrite", "payment_service_runtime"' in source
    assert 'const assignedRoles = customRole ? [{role: customRole, db: database}]' in source
    assert 'target.updateUser(username, {roles: assignedRoles})' in source
