from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import time
from datetime import datetime, timezone
from functools import lru_cache
from typing import Annotated, Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from starlette.exceptions import HTTPException

SESSION_COOKIE = "olist_commerce_session"
session_cookie = APIKeyCookie(name=SESSION_COOKIE, auto_error=False)
bearer_token = HTTPBearer(auto_error=False)
PageNumber = Annotated[int | None, Query(ge=1, le=2_147_483_647)]
PAYMENT_SERVICE_SCOPES = frozenset({
    "payment.status.read", "payment.intent.write", "payment.refund",
    "payment.events.read", "payment.webhook_monitor.read",
})
CUSTOMER_SERVICE_SCOPES = frozenset({
    "customer.address.read", "customer.staff.read", "customer.session.resolve",
})
CATALOG_SERVICE_SCOPES = frozenset({
    "catalog.checkout.offers.read",
    "catalog.inventory.reservation.create",
    "catalog.inventory.reservation.consume",
    "catalog.inventory.reservation.release",
    "catalog.inventory.reservation.restore",
})
RISK_SERVICE_SCOPES = frozenset({"risk.score.run", "risk.bundle.status.read"})
SERVICE_SCOPES = {
    "payment": PAYMENT_SERVICE_SCOPES,
    "customer": CUSTOMER_SERVICE_SCOPES,
    "catalog": CATALOG_SERVICE_SCOPES,
    "risk": RISK_SERVICE_SCOPES,
}
SERVICE_ISSUER_SCOPES = {
    "order": {
        "payment": PAYMENT_SERVICE_SCOPES,
        "customer": frozenset({
            "customer.address.read", "customer.staff.read", "customer.session.resolve",
        }),
        "catalog": CATALOG_SERVICE_SCOPES,
        "risk": RISK_SERVICE_SCOPES,
    },
    "analytics": {"customer": frozenset({"customer.session.resolve"})},
    "catalog": {"customer": frozenset({"customer.session.resolve"})},
}
SERVICE_RESOURCE_FIELDS = {
    ("customer", "customer.address.read"): ("customer_id", "address_id"),
    ("customer", "customer.staff.read"): ("account_id",),
    ("customer", "customer.session.resolve"): ("session_token_sha256",),
    ("payment", "payment.status.read"): ("order_id",),
    ("payment", "payment.intent.write"): ("order_id", "body_sha256"),
    ("payment", "payment.refund"): ("order_id",),
    ("payment", "payment.events.read"): ("order_id",),
    ("catalog", "catalog.checkout.offers.read"): ("skus_sha256",),
    ("catalog", "catalog.inventory.reservation.create"): ("order_id", "items_sha256"),
    ("catalog", "catalog.inventory.reservation.consume"): ("order_id",),
    ("catalog", "catalog.inventory.reservation.release"): ("order_id",),
    ("catalog", "catalog.inventory.reservation.restore"): ("order_id",),
    ("risk", "risk.score.run"): ("body_sha256",),
}
SERVICE_TOKEN_TTL_SECONDS = 60

ROLE_PERMISSIONS = {
    "USER": frozenset({
        "catalog.read_public", "cart.read_own", "cart.write_own", "order.create_own",
        "order.read_own", "review.create_own_delivered",
    }),
    "STAFF": frozenset({
        "order.read_assigned", "fulfillment.transition_assigned", "risk.read_assigned_summary",
    }),
    "ADMIN": frozenset({
        "catalog.manage", "inventory.manage", "order.admin.read", "fulfillment.admin.transition",
        "fulfillment.assignment.manage", "risk.read_full", "audit.read", "identity.roles.manage",
    }),
    "RESEARCHER": frozenset({"research.read", "research.run"}),
}
KNOWN_ROLES = frozenset(ROLE_PERMISSIONS)
MANAGED_ROLES = frozenset({"STAFF", "RESEARCHER"})


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.code = code
        self.message = message


def now() -> datetime:
    return datetime.now(timezone.utc)


def b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def unb64url(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def service_resource_digest(value: Any) -> str:
    return hashlib.sha256(json_bytes(jsonable_encoder(value))).hexdigest()


def encode_cursor(value: dict) -> str:
    body = b64url(json_bytes(value))
    signature = hmac.digest(os.environ["CURSOR_SECRET"].encode(), body.encode(), "sha256")
    return f"{body}.{b64url(signature)}"


def decode_cursor(token: str) -> dict:
    try:
        body, signature = token.split(".", 1)
        expected = hmac.digest(os.environ["CURSOR_SECRET"].encode(), body.encode(), "sha256")
        if not hmac.compare_digest(expected, unb64url(signature)):
            raise ValueError
        value = json.loads(unb64url(body))
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (ValueError, TypeError) as exc:
        raise ApiError(400, "INVALID_CURSOR", "Con trỏ phân trang không hợp lệ.") from exc


def page_offset(page: int | None, limit: int, cursor: str) -> int:
    if page is None:
        return 0
    if cursor:
        raise ApiError(400, "INVALID_PAGINATION", "Hãy chọn số trang hoặc con trỏ phân trang.")
    return (page - 1) * limit


@lru_cache
def mongo() -> MongoClient:
    return MongoClient(os.environ["MONGO_URI"], tz_aware=True, serverSelectionTimeoutMS=2500)


def database():
    return mongo().get_default_database()


def read_session_token(cookie: str | None = Depends(session_cookie),
                       bearer: HTTPAuthorizationCredentials | None = Depends(bearer_token)) -> str | None:
    token = bearer.credentials if bearer else cookie
    # 32 bytes from token_urlsafe produce exactly 43 ASCII characters.
    return token if token and len(token) == 43 and token.isascii() else None


def unauthenticated() -> ApiError:
    return ApiError(401, "UNAUTHORIZED", "Vui lòng đăng nhập để tiếp tục.")


def principal_roles(claims: dict) -> frozenset[str]:
    roles = claims.get("roles")
    normalized = {role for role in roles if isinstance(role, str)} if isinstance(
        roles, (list, tuple, set, frozenset)
    ) else set()
    role = claims.get("role")
    if isinstance(role, str):
        normalized.add(role)
    return frozenset(normalized)


def normalize_account_roles(record: dict) -> list[str]:
    """Normalize persisted multi-role claims and include legacy primary-role records."""
    stored = record.get("roles")
    roles = list(dict.fromkeys(
        role for role in stored if isinstance(role, str) and role in KNOWN_ROLES
    )) if isinstance(stored, list) else []
    primary = record.get("role")
    if isinstance(primary, str) and primary in KNOWN_ROLES and primary not in roles:
        roles.insert(0, primary)
    return roles


def apply_role_change(roles: list[str], role: str, action: str) -> tuple[list[str], bool]:
    updated = list(roles)
    if action == "grant" and role in MANAGED_ROLES and role not in updated:
        updated.append(role)
    elif action == "revoke" and role in MANAGED_ROLES and role in updated:
        updated.remove(role)
    return updated, updated != roles


def has_role(claims: dict, role: str) -> bool:
    return role in principal_roles(claims)


def has_permission(claims: dict, permission: str) -> bool:
    return any(permission in ROLE_PERMISSIONS.get(role, ()) for role in principal_roles(claims))


@lru_cache
def session_client() -> httpx.Client:
    return httpx.Client(timeout=2.0, trust_env=False)


def principal(request: Request, token: str | None = Depends(read_session_token)) -> dict:
    if not token:
        raise unauthenticated()
    try:
        service_id = os.environ.get("COMMERCE_SERVICE_ID", "")
        if service_id not in {"order", "catalog"}:
            raise ApiError(503, "SERVICE_AUTH_UNAVAILABLE", "Định danh dịch vụ chưa được cấu hình.")
        service_token = issue_service_token(
            "customer", "customer.session.resolve", issuer=service_id,
            resource={"session_token_sha256": hashlib.sha256(token.encode("ascii")).hexdigest()},
        )
        result = session_client().get(
            f'{os.environ["COMMERCE_AUTH_INTERNAL_URL"]}/internal/auth/session',
            headers={"Authorization": f"Bearer {token}",
                     "X-Service-Token": service_token,
                     "X-Correlation-Id": request.state.correlation_id},
        )
        if result.status_code == 401:
            raise unauthenticated()
        result.raise_for_status()
        claims = result.json()
        if not isinstance(claims, dict):
            raise ValueError("Invalid identity response.")
        request.state.actor_id = claims.get("sub")
        request.state.actor_role = claims.get("role")
        return claims
    except (httpx.HTTPError, ValueError) as exc:
        raise ApiError(503, "IDENTITY_UNAVAILABLE", "Dịch vụ đăng nhập đang gián đoạn.") from exc


def admin(claims: dict = Depends(principal)) -> dict:
    if not has_role(claims, "ADMIN"):
        raise ApiError(403, "FORBIDDEN", "Trang này dành cho quản trị viên.")
    return claims


def customer(claims: dict = Depends(principal)) -> dict:
    if not has_role(claims, "USER"):
        raise ApiError(403, "FORBIDDEN", "Vui lòng đăng nhập bằng tài khoản mua hàng.")
    return claims


def require_permission(permission: str):
    def guard(claims: dict = Depends(principal)) -> dict:
        if not has_permission(claims, permission):
            raise ApiError(403, "FORBIDDEN", "Tài khoản không có quyền thực hiện thao tác này.")
        return claims

    return guard


def expected_origin(request: Request, *, loopback_only: bool = False) -> str | None:
    configured = os.environ["COMMERCE_ORIGIN"]
    origin = urlsplit(configured)
    loopback_hosts = {"localhost", "127.0.0.1", "::1"}
    default_port = {"http": 80, "https": 443}.get(origin.scheme)
    if default_port is None or origin.hostname not in loopback_hosts:
        return None if loopback_only else configured

    port = "" if origin.port in {None, default_port} else f":{origin.port}"
    host = request.headers.get("host", "").lower()
    valid_hosts = {f"[{alias}]{port}" if ":" in alias else alias + port for alias in loopback_hosts}
    return f"{origin.scheme}://{host}" if host in valid_hosts else None


def mutation_origin(request: Request):
    if (origin := request.headers.get("origin")) and origin != expected_origin(request):
        raise ApiError(403, "FORBIDDEN", "Nguồn yêu cầu không hợp lệ.")


def order_payment_token_secret() -> bytes:
    return service_token_secret("payment")


def service_token_secret(audience: str, issuer: str = "order") -> bytes:
    secret_names = {
        "order": {
            "payment": "COMMERCE_ORDER_PAYMENT_TOKEN_SECRET",
            "customer": "COMMERCE_ORDER_CUSTOMER_TOKEN_SECRET",
            "catalog": "COMMERCE_ORDER_CATALOG_TOKEN_SECRET",
            "risk": "COMMERCE_ORDER_RISK_TOKEN_SECRET",
        },
        "analytics": {"customer": "COMMERCE_ANALYTICS_CUSTOMER_TOKEN_SECRET"},
        "catalog": {"customer": "COMMERCE_CATALOG_CUSTOMER_TOKEN_SECRET"},
    }
    env_name = secret_names.get(issuer, {}).get(audience)
    if env_name is None:
        raise ApiError(500, "SERVICE_SCOPE_INVALID", "Phạm vi gọi dịch vụ nội bộ không hợp lệ.")
    secret = os.environ.get(env_name, "").encode("utf-8")
    if len(secret) < 32:
        raise ApiError(503, "SERVICE_AUTH_UNAVAILABLE", "Định danh dịch vụ nội bộ chưa được cấu hình.")
    return secret


def issue_service_token(audience: str, scope: str, issuer: str = "order",
                        resource: dict[str, str] | None = None) -> str:
    if scope not in SERVICE_ISSUER_SCOPES.get(issuer, {}).get(audience, ()):
        raise ApiError(500, "SERVICE_SCOPE_INVALID", "Phạm vi gọi dịch vụ nội bộ không hợp lệ.")
    resource_fields = SERVICE_RESOURCE_FIELDS.get((audience, scope))
    if resource_fields:
        if (not isinstance(resource, dict) or set(resource) != set(resource_fields)
                or any(not isinstance(value, str) or not value or not value.isascii() or len(value) > 100
                       for value in resource.values())):
            raise ApiError(500, "SERVICE_RESOURCE_REQUIRED", "Thiếu phạm vi tài nguyên của token.")
    elif resource is not None:
        raise ApiError(500, "SERVICE_RESOURCE_INVALID", "Phạm vi tài nguyên không hợp lệ.")
    issued_at = int(time.time())
    claims = {
        "iss": issuer, "sub": issuer, "aud": audience, "scope": scope,
        "iat": issued_at, "exp": issued_at + SERVICE_TOKEN_TTL_SECONDS,
        "jti": str(uuid4()),
    }
    if resource is not None:
        claims["resource"] = dict(resource)
    body = b64url(json_bytes(claims))
    signature = hmac.digest(service_token_secret(audience, issuer), body.encode("ascii"), "sha256")
    return f"{body}.{b64url(signature)}"


def require_service_auth(audience: str, scope: str, issuer: str = "order"):
    if scope not in SERVICE_ISSUER_SCOPES.get(issuer, {}).get(audience, ()):
        raise ValueError("Unsupported service audience or scope.")

    def guard(x_service_token: str = Header(default="")):
        try:
            if not x_service_token or len(x_service_token) > 2048 or not x_service_token.isascii():
                raise ValueError("Malformed token.")
            body, supplied_signature = x_service_token.split(".", 1)
            supplied = unb64url(supplied_signature)
            payload = unb64url(body)
            if b64url(supplied) != supplied_signature or b64url(payload) != body:
                raise ValueError("Noncanonical token encoding.")
            expected = hmac.digest(service_token_secret(audience, issuer), body.encode("ascii"), "sha256")
            if not hmac.compare_digest(expected, supplied):
                raise ValueError("Signature mismatch.")
            claims = json.loads(payload)
            if not isinstance(claims, dict):
                raise ValueError("Invalid token claims.")
            issued_at, expires_at = claims.get("iat"), claims.get("exp")
            resource_fields = SERVICE_RESOURCE_FIELDS.get((audience, scope))
            resource_claim = claims.get("resource")
            if resource_fields:
                if (not isinstance(resource_claim, dict) or set(resource_claim) != set(resource_fields)
                        or any(not isinstance(value, str) or not value or not value.isascii() or len(value) > 100
                               for value in resource_claim.values())):
                    raise ValueError("Missing or invalid resource binding.")
            elif resource_claim is not None:
                raise ValueError("Unexpected resource binding.")
            timestamp = int(time.time())
            if (not isinstance(claims, dict) or claims.get("iss") != issuer or claims.get("sub") != issuer
                    or claims.get("aud") != audience or claims.get("scope") != scope
                    or not isinstance(issued_at, int) or isinstance(issued_at, bool)
                    or not isinstance(expires_at, int) or isinstance(expires_at, bool)
                    or issued_at > timestamp + 5 or expires_at <= timestamp
                    or expires_at <= issued_at
                    or expires_at - issued_at > SERVICE_TOKEN_TTL_SECONDS
                    or not isinstance(claims.get("jti"), str)):
                raise ValueError("Claims mismatch or token expired.")
            UUID(claims["jti"])
            return claims
        except (ValueError, TypeError, UnicodeError, binascii.Error, json.JSONDecodeError):
            raise ApiError(403, "FORBIDDEN", "Token dịch vụ không hợp lệ hoặc hết hạn.")

    return guard


def require_service_auth_bound_to_path(audience: str, scope: str, issuer: str,
                                       resource_fields: tuple[str, ...] | None = None):
    scoped_guard = require_service_auth(audience, scope, issuer)
    resource_fields = resource_fields or SERVICE_RESOURCE_FIELDS.get((audience, scope))
    if not resource_fields:
        raise ValueError("This service scope has no path resource binding.")

    def guard(request: Request, x_service_token: str = Header(default="")):
        claims = scoped_guard(x_service_token)
        expected_resource = {field: str(request.path_params.get(field, "")) for field in resource_fields}
        if claims.get("resource") != expected_resource:
            raise ApiError(403, "FORBIDDEN", "Token dịch vụ không được cấp cho tài nguyên này.")
        return claims

    return guard


def require_service_auth_bound_to_path_and_body(audience: str, scope: str, issuer: str,
                                                path_fields: tuple[str, ...]):
    scoped_guard = require_service_auth(audience, scope, issuer)
    resource_fields = SERVICE_RESOURCE_FIELDS.get((audience, scope), ())
    if ("body_sha256" not in resource_fields or not path_fields
            or not set(path_fields).issubset(resource_fields)):
        raise ValueError("This service scope has no matching path and body resource binding.")

    async def guard(request: Request, x_service_token: str = Header(default="")):
        claims = scoped_guard(x_service_token)
        resource = claims["resource"]
        expected_path = {field: str(request.path_params.get(field, "")) for field in path_fields}
        body = await request.body()
        body_digest = hashlib.sha256(body).hexdigest()
        if (any(resource.get(field) != value for field, value in expected_path.items())
                or not hmac.compare_digest(resource.get("body_sha256", ""), body_digest)):
            raise ApiError(403, "FORBIDDEN", "Token dịch vụ không được cấp cho nội dung này.")
        return claims

    return guard


def verify_service_resource_claims(claims: dict, expected_resource: dict[str, str]):
    if claims.get("resource") != expected_resource:
        raise ApiError(403, "FORBIDDEN", "Token dịch vụ không được cấp cho tài nguyên này.")


def require_service_auth_from_issuers(audience: str, scope: str, issuers: tuple[str, ...]):
    issuer_names = (issuers,) if isinstance(issuers, str) else issuers
    scoped_guards = tuple(require_service_auth(audience, scope, issuer) for issuer in issuer_names)

    def guard(x_service_token: str = Header(default=""),
              session_token: str | None = Depends(read_session_token)):
        for scoped_guard in scoped_guards:
            try:
                claims = scoped_guard(x_service_token)
                expected = hashlib.sha256(session_token.encode("ascii")).hexdigest() if session_token else ""
                supplied = claims.get("resource", {}).get("session_token_sha256", "")
                if not session_token or not hmac.compare_digest(supplied, expected):
                    raise ApiError(403, "FORBIDDEN", "Token dịch vụ không được cấp cho phiên này.")
                return claims
            except ApiError as exc:
                if exc.status != 403:
                    raise
        raise ApiError(403, "FORBIDDEN", "Token dịch vụ không hợp lệ hoặc hết hạn.")

    return guard


def service_request(service: str, method: str, path: str, correlation_id: str, *, payload=None,
                    action: str | None = None, resource: dict[str, str] | None = None):
    url = os.environ[f"COMMERCE_{service.upper()}_INTERNAL_URL"]
    if service in SERVICE_SCOPES:
        if action not in SERVICE_ISSUER_SCOPES["order"].get(service, ()):
            raise ApiError(500, "SERVICE_SCOPE_REQUIRED", "Thiếu phạm vi gọi dịch vụ nội bộ.")
        service_token = issue_service_token(service, action, resource=resource)
    else:
        raise ApiError(500, "SERVICE_SCOPE_INVALID", "Dịch vụ nội bộ chưa có phạm vi được cấp.")
    signed_body = None
    if "body_sha256" in SERVICE_RESOURCE_FIELDS.get((service, action), ()):
        signed_body = json_bytes(jsonable_encoder(payload))
        if resource.get("body_sha256") != hashlib.sha256(signed_body).hexdigest():
            raise ApiError(500, "SERVICE_RESOURCE_INVALID", "Digest tài nguyên của token không khớp nội dung gửi.")
    try:
        headers = {
            "X-Service-Token": service_token,
            "X-Correlation-Id": correlation_id,
        }
        if signed_body is not None:
            headers["Content-Type"] = "application/json"
            response = session_client().request(method, url + path, content=signed_body, headers=headers)
        else:
            response = session_client().request(method, url + path, json=payload, headers=headers)
        data = response.json()
        if response.is_success:
            return data
        if response.status_code in (404, 409, 422):
            error = data.get("error", {})
            raise ApiError(response.status_code, error.get("code", "REQUEST_FAILED"),
                           error.get("message", "Yêu cầu nghiệp vụ chưa hoàn tất."))
    except (httpx.HTTPError, ValueError) as exc:
        raise ApiError(503, "SERVICE_UNAVAILABLE", "Dịch vụ xử lý đơn đang gián đoạn.") from exc
    raise ApiError(503, "SERVICE_UNAVAILABLE", "Dịch vụ xử lý đơn đang gián đoạn.")


def write_order_event(db, session, event_type: str, order_id: str, version: int, correlation_id: str, payload: dict):
    event_id = str(uuid4())
    db.outbox_events.insert_one({
        "_id": event_id, "event_id": event_id, "event_type": event_type, "schema_version": 1,
        "aggregate_version": version, "occurred_at": now().isoformat(), "correlation_id": correlation_id,
        "order_id": order_id, "payload": payload, "published_at": None,
    }, session=session)


def application(name: str) -> FastAPI:
    version = os.getenv("APP_VERSION", "week1")
    app = FastAPI(title=f"Olist {name}", version=version)
    logger = logging.getLogger("uvicorn.error")

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        try:
            request.state.correlation_id = str(UUID(request.headers["X-Correlation-Id"]))
        except (KeyError, ValueError):
            request.state.correlation_id = str(uuid4())
        started = time.monotonic()
        response = await call_next(request)
        response.headers["X-Correlation-Id"] = request.state.correlation_id
        if request.url.path.startswith(("/api/auth/", "/api/admin/", "/internal/")) or (
            request.url.path.startswith("/api/user/") and not request.url.path.startswith("/api/user/catalog/")
        ):
            response.headers["Cache-Control"] = "no-store"
        if not request.url.path.startswith("/health/"):
            logger.info(json.dumps({
                "timestamp": now().isoformat(), "service": name, "version": version,
                "level": "INFO", "event": request.method, "route": request.url.path,
                "correlation_id": request.state.correlation_id, "status": response.status_code,
                "actor_id": getattr(request.state, "actor_id", None),
                "actor_role": getattr(request.state, "actor_role", None),
                "duration_ms": round((time.monotonic() - started) * 1000),
            }))
        return response

    def error(request: Request, status: int, code: str, message: str, details: dict | None = None):
        return JSONResponse(status_code=status, content={
            "error": {"code": code, "message": message, "details": details or {}},
            "correlation_id": request.state.correlation_id,
        })

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        return error(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        fields = [".".join(map(str, item["loc"])) for item in exc.errors()]
        return error(request, 400, "VALIDATION_ERROR", "Vui lòng kiểm tra dữ liệu nhập.", {"fields": fields})

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        code = "NOT_FOUND" if exc.status_code == 404 else f"HTTP_{exc.status_code}"
        return error(request, exc.status_code, code, str(exc.detail))

    @app.exception_handler(PyMongoError)
    async def mongo_error(request: Request, exc: PyMongoError):
        logger.warning("%s database error: %s", name, type(exc).__name__)
        return error(request, 503, "DATABASE_UNAVAILABLE", "Dữ liệu đang gián đoạn. Vui lòng thử lại.")

    @app.get("/health/live", tags=["health"])
    def live():
        return {"status": "ok", "service": name, "version": version}

    @app.get("/health/ready", tags=["health"])
    def ready():
        db = database()
        db.command("ping")
        collections = {"catalog": "catalog_meta", "customer": "customers", "order": "orders", "payment": "payments"}
        if name in collections:
            db[collections[name]].find_one({}, {"_id": 1})
        return {"status": "ready", "service": name, "version": version}

    generate_openapi = app.openapi

    def openapi():
        contract = generate_openapi()
        schemas = contract.setdefault("components", {}).setdefault("schemas", {})
        schemas["ErrorEnvelope"] = {
            "type": "object", "required": ["error", "correlation_id"],
            "properties": {
                "error": {
                    "type": "object", "required": ["code", "message", "details"],
                    "properties": {"code": {"type": "string"}, "message": {"type": "string"},
                                   "details": {"type": "object"}},
                },
                "correlation_id": {"type": "string", "format": "uuid"},
            },
        }
        for route in contract["paths"].values():
            for operation in route.values():
                if not isinstance(operation, dict) or "responses" not in operation:
                    continue
                responses = operation["responses"]
                codes = {"503": "Dependency unavailable"}
                if responses.pop("422", None) is not None or "400" in responses:
                    codes["400"] = "Invalid request"
                if operation.get("security"):
                    codes.update({"401": "Authentication required", "403": "Access denied"})
                for code, description in codes.items():
                    responses[code] = {"description": description, "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}},
                    }}
        return contract

    app.openapi = openapi
    return app


def public(doc: dict) -> dict:
    return jsonable_encoder({key: value for key, value in doc.items() if key != "_id"})
