"""Server-side role and permission checks for Olist research API routes."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from uuid import uuid4

import httpx
from fastapi import Depends, HTTPException, Request

from app.config import Settings
from app.deps import get_settings_dep
from app.routers.auth import verify_access_token
from app.research_scope import RESEARCH_NAMESPACE, RESEARCHER_SCOPES


COMMERCE_SESSION_COOKIE = "olist_commerce_session"
ROLE_PERMISSIONS = {
    "USER": frozenset(),
    "STAFF": frozenset({
        "order.read_assigned", "fulfillment.transition_assigned", "risk.read_assigned_summary",
    }),
    "ADMIN": frozenset({
        "catalog.manage", "inventory.manage", "order.admin.read", "fulfillment.admin.transition",
        "risk.read_full", "audit.read", "identity.roles.manage", "research.source.approve",
    }),
    "RESEARCHER": frozenset({"research.read", "research.run", "research.order_detail"}),
}
RESEARCH_PERMISSIONS = frozenset({
    "research.read", "research.run", "research.order_detail", "research.export",
})


def roles_from_claims(claims: dict) -> frozenset[str]:
    roles = claims.get("roles")
    normalized = {role for role in roles if isinstance(role, str)} if isinstance(roles, list) else set()
    role = claims.get("role")
    if isinstance(role, str):
        normalized.add(role)
    return frozenset(normalized)


def research_scopes_from_claims(claims: dict) -> frozenset[str]:
    return RESEARCHER_SCOPES if "RESEARCHER" in roles_from_claims(claims) else frozenset()


def has_permission(claims: dict, permission: str) -> bool:
    if permission in RESEARCH_PERMISSIONS:
        scopes = claims.get("research_scopes")
        if not isinstance(scopes, (list, tuple, set, frozenset)) or RESEARCH_NAMESPACE not in scopes:
            return False
    return any(permission in ROLE_PERMISSIONS.get(role, ()) for role in roles_from_claims(claims))


def _session_token(request: Request) -> str | None:
    authorization = request.headers.get("authorization", "")
    scheme, _, credential = authorization.partition(" ")
    if scheme.lower() == "bearer" and credential.strip():
        return credential.strip()
    return request.cookies.get(COMMERCE_SESSION_COOKIE)


def _demo_auth_enabled(settings: Settings) -> bool:
    return settings.auth_demo_enabled and settings.app_environment in {"development", "test"}


def _customer_session_service_token(settings: Settings, session_token: str) -> str:
    secret = settings.commerce_analytics_customer_token_secret.encode()
    if len(secret) < 32:
        raise HTTPException(status_code=503, detail="Dịch vụ identity chưa được cấu hình.")
    issued_at = int(time.time())
    claims = {
        "iss": "analytics", "sub": "analytics", "aud": "customer",
        "scope": "customer.session.resolve", "iat": issued_at,
        "exp": issued_at + 60, "jti": str(uuid4()),
        "resource": {"session_token_sha256": hashlib.sha256(session_token.encode("ascii")).hexdigest()},
    }
    body = base64.urlsafe_b64encode(
        json.dumps(claims, sort_keys=True, separators=(",", ":")).encode()
    ).decode().rstrip("=")
    signature = hmac.digest(secret, body.encode("ascii"), "sha256")
    encoded_signature = base64.urlsafe_b64encode(signature).decode().rstrip("=")
    return f"{body}.{encoded_signature}"


async def research_principal(
    request: Request,
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    token = _session_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập để tiếp tục.")

    if settings.commerce_auth_internal_url:
        if len(token) != 43 or not token.isascii():
            raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.")
        service_token = _customer_session_service_token(settings, token)
        try:
            async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
                response = await client.get(
                    f"{settings.commerce_auth_internal_url}/internal/auth/session",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "X-Service-Token": service_token,
                        "X-Correlation-Id": str(getattr(request.state, "correlation_id", "")),
                    },
                )
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=503, detail="Dịch vụ identity đang gián đoạn.") from exc
        if response.status_code == 401:
            raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.")
        if response.status_code != 200:
            raise HTTPException(status_code=503, detail="Không thể xác minh phiên với dịch vụ identity.")
        try:
            claims = response.json()
        except ValueError as exc:
            raise HTTPException(status_code=503, detail="Dịch vụ identity trả về dữ liệu không hợp lệ.") from exc
        if not isinstance(claims, dict) or not isinstance(claims.get("sub"), str):
            raise HTTPException(status_code=503, detail="Dịch vụ identity trả về dữ liệu không hợp lệ.")
    else:
        # Standalone API demo auth is opt-in and restricted to development/test.
        # When a Commerce identity URL is configured, never fall back to this token path.
        if not _demo_auth_enabled(settings):
            raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.")
        user = verify_access_token(token, settings.auth_token_secret)
        if user is None:
            raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.")
        claims = user.model_dump()

    account_status = claims.get("account_status")
    if account_status == "BLOCKED":
        raise HTTPException(status_code=403, detail="Tài khoản đang bị khóa.")
    if account_status != "ACTIVE":
        raise HTTPException(status_code=503, detail="Dịch vụ identity trả về trạng thái tài khoản không hợp lệ.")
    claims = {**claims, "research_scopes": sorted(research_scopes_from_claims(claims))}
    return claims


def require_permission(permission: str):
    async def guard(claims: dict = Depends(research_principal)) -> dict:
        if not has_permission(claims, permission):
            raise HTTPException(status_code=403, detail="Tài khoản không có permission phù hợp.")
        return claims

    return guard
