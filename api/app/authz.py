"""Server-side role and permission checks for Olist research API routes."""

from __future__ import annotations

import httpx
from fastapi import Depends, HTTPException, Request

from app.config import Settings
from app.deps import get_settings_dep
from app.routers.auth import verify_access_token


COMMERCE_SESSION_COOKIE = "olist_commerce_session"
ROLE_PERMISSIONS = {
    "USER": frozenset(),
    "STAFF": frozenset({
        "order.read_assigned", "fulfillment.transition_assigned", "risk.read_assigned_summary",
    }),
    "ADMIN": frozenset({
        "catalog.manage", "inventory.manage", "order.admin.read", "fulfillment.admin.transition",
        "risk.read_full", "audit.read", "identity.roles.manage",
    }),
    "RESEARCHER": frozenset({"research.read", "research.run"}),
}


def roles_from_claims(claims: dict) -> frozenset[str]:
    roles = claims.get("roles")
    normalized = {role for role in roles if isinstance(role, str)} if isinstance(roles, list) else set()
    role = claims.get("role")
    if isinstance(role, str):
        normalized.add(role)
    return frozenset(normalized)


def has_permission(claims: dict, permission: str) -> bool:
    return any(permission in ROLE_PERMISSIONS.get(role, ()) for role in roles_from_claims(claims))


def _session_token(request: Request) -> str | None:
    authorization = request.headers.get("authorization", "")
    scheme, _, credential = authorization.partition(" ")
    if scheme.lower() == "bearer" and credential.strip():
        return credential.strip()
    return request.cookies.get(COMMERCE_SESSION_COOKIE)


def _demo_auth_enabled(settings: Settings) -> bool:
    return settings.auth_demo_enabled and settings.app_environment in {"development", "test"}


async def research_principal(
    request: Request,
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    token = _session_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập để tiếp tục.")

    if settings.commerce_auth_internal_url:
        if not settings.commerce_service_token:
            raise HTTPException(status_code=503, detail="Dịch vụ identity chưa được cấu hình.")
        try:
            async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
                response = await client.get(
                    f"{settings.commerce_auth_internal_url}/internal/auth/session",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "X-Service-Token": settings.commerce_service_token,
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

    if claims.get("account_status") == "BLOCKED":
        raise HTTPException(status_code=403, detail="Tài khoản đang bị khóa.")
    return claims


def require_permission(permission: str):
    async def guard(claims: dict = Depends(research_principal)) -> dict:
        if not has_permission(claims, permission):
            raise HTTPException(status_code=403, detail="Tài khoản không có permission phù hợp.")
        return claims

    return guard
