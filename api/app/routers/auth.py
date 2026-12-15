"""Dual-role authentication & OIDC demo gateway endpoints for /shop/ (USER) and /admin/ (ADMIN)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse

from app.config import Settings
from app.deps import get_settings_dep
from app.schemas.models import (
    AuthLoginRequest,
    AuthLogoutResponse,
    AuthOidcRequest,
    AuthSessionResponse,
    AuthTokenResponse,
    AuthUser,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_SESSION_TTL_SHORT_SEC = 8 * 3600
_SESSION_TTL_REMEMBER_SEC = 7 * 24 * 3600

_SEEDED_DIRECTORY: dict[str, dict[str, Any]] = {
    "ana.paula@olist.demo": {
        "sub": "cust_ana_paula",
        "email": "ana.paula@olist.demo",
        "name": "Ana Paula",
        "role": "USER",
        "account_status": "ACTIVE",
        "customer_state": "SP",
    },
    "carlos.silva@olist.demo": {
        "sub": "cust_carlos_silva",
        "email": "carlos.silva@olist.demo",
        "name": "Carlos Silva",
        "role": "USER",
        "account_status": "BLOCKED",
        "customer_state": "RJ",
    },
    "admin.ops@olist.demo": {
        "sub": "adm_olist_ops",
        "email": "admin.ops@olist.demo",
        "name": "Quản trị Vận hành Olist",
        "role": "ADMIN",
        "account_status": "ACTIVE",
        "customer_state": "SP",
    },
}


def get_correlation_id(request: Request) -> str:
    existing = getattr(request.state, "correlation_id", None)
    if existing:
        return str(existing)
    incoming = (request.headers.get("X-Correlation-Id") or "").strip()
    cid = incoming or f"req-{secrets.token_hex(4)}"
    request.state.correlation_id = cid
    return cid


def error_envelope(
    status_code: int,
    code: str,
    message: str,
    correlation_id: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    """Return a DESIGN_GUIDELINE.md §5.2 standard error envelope."""
    return JSONResponse(
        status_code=status_code,
        headers={"X-Correlation-Id": correlation_id},
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
            },
            "correlation_id": correlation_id,
        },
    )


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(val: str) -> bytes:
    padding = "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode(val + padding)


def _sign_token(user: AuthUser, ttl_seconds: int, secret: str) -> str:
    now = int(time.time())
    payload = {
        "sub": user.sub,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "account_status": user.account_status,
        "customer_state": user.customer_state,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    encoded_payload = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    )
    sig = hmac.new(
        secret.encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{encoded_payload}.{_b64url_encode(sig)}"


def verify_access_token(token: str, secret: str) -> AuthUser | None:
    if not token or "." not in token:
        return None
    try:
        encoded_payload, encoded_sig = token.split(".", 1)
        expected_sig = hmac.new(
            secret.encode("utf-8"),
            encoded_payload.encode("ascii"),
            hashlib.sha256,
        ).digest()
        provided_sig = _b64url_decode(encoded_sig)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64url_decode(encoded_payload).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return AuthUser(
            sub=str(payload["sub"]),
            email=str(payload["email"]),
            name=str(payload["name"]),
            role=payload["role"],
            account_status=payload.get("account_status", "ACTIVE"),
            customer_state=payload.get("customer_state"),
        )
    except Exception:
        return None


def _verify_demo_password(candidate: str, expected: str) -> bool:
    cand_digest = hashlib.sha256(candidate.encode("utf-8")).digest()
    exp_digest = hashlib.sha256(expected.encode("utf-8")).digest()
    return hmac.compare_digest(cand_digest, exp_digest)


def _issue_portal_session(
    user: AuthUser,
    portal: str,
    remember: bool,
    correlation_id: str,
    settings: Settings,
) -> AuthTokenResponse | JSONResponse:
    if portal == "admin" and user.role != "ADMIN":
        return error_envelope(
            status_code=403,
            code="FORBIDDEN",
            message="Tài khoản này thuộc nhóm Khách mua hàng nên chưa có quyền truy cập trang Quản trị. Vui lòng chuyển sang tab Khách mua hàng hoặc đăng nhập bằng tài khoản Quản trị.",
            correlation_id=correlation_id,
            details={
                "portal": portal,
                "required_role": "ADMIN",
                "actual_role": user.role,
            },
        )

    ttl = _SESSION_TTL_REMEMBER_SEC if remember else _SESSION_TTL_SHORT_SEC
    token = _sign_token(user, ttl, settings.auth_token_secret)
    redirect_to = "/" if portal == "admin" else "/shop"
    return AuthTokenResponse(
        access_token=token,
        expires_in=ttl,
        portal=portal,  # type: ignore[arg-type]
        redirect_to=redirect_to,
        user=user,
        correlation_id=correlation_id,
    )


def _extract_bearer_user(
    authorization: str | None,
    settings: Settings,
) -> AuthUser | None:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return verify_access_token(parts[1].strip(), settings.auth_token_secret)


@router.post("/login", response_model=AuthTokenResponse)
async def auth_login(
    payload: AuthLoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings_dep),
):
    correlation_id = get_correlation_id(request)
    email = payload.email.strip().lower()
    record = _SEEDED_DIRECTORY.get(email)
    if not record or not _verify_demo_password(payload.password, settings.auth_demo_password):
        return error_envelope(
            status_code=401,
            code="UNAUTHORIZED",
            message="Email hoặc mật khẩu chưa đúng. Vui lòng kiểm tra lại hoặc chọn Quên mật khẩu.",
            correlation_id=correlation_id,
            details={"portal": payload.portal},
        )

    user = AuthUser(**record)
    return _issue_portal_session(user, payload.portal, payload.remember, correlation_id, settings)


@router.post("/oidc", response_model=AuthTokenResponse)
async def auth_oidc(
    payload: AuthOidcRequest,
    request: Request,
    settings: Settings = Depends(get_settings_dep),
):
    correlation_id = get_correlation_id(request)
    default_email = "admin.ops@olist.demo" if payload.portal == "admin" else "ana.paula@olist.demo"
    target_email = (payload.hint_email or default_email).strip().lower()
    record = _SEEDED_DIRECTORY.get(target_email)
    if not record:
        return error_envelope(
            status_code=401,
            code="UNAUTHORIZED",
            message="Không tìm thấy phiên OIDC phù hợp cho tài khoản được chọn.",
            correlation_id=correlation_id,
            details={"portal": payload.portal},
        )
    user = AuthUser(**record)
    return _issue_portal_session(user, payload.portal, payload.remember, correlation_id, settings)


@router.get("/me", response_model=AuthSessionResponse)
async def auth_me(
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings_dep),
):
    correlation_id = get_correlation_id(request)
    user = _extract_bearer_user(authorization, settings)
    if not user:
        return error_envelope(
            status_code=401,
            code="UNAUTHORIZED",
            message="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.",
            correlation_id=correlation_id,
        )
    return AuthSessionResponse(user=user, correlation_id=correlation_id)


@router.post("/checkout-check")
async def auth_checkout_check(
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings_dep),
):
    """Verify whether the signed-in customer is allowed to place a new checkout (423 if BLOCKED)."""
    correlation_id = get_correlation_id(request)
    user = _extract_bearer_user(authorization, settings)
    if not user:
        return error_envelope(
            status_code=401,
            code="UNAUTHORIZED",
            message="Vui lòng đăng nhập tài khoản để thực hiện thanh toán.",
            correlation_id=correlation_id,
        )
    if user.account_status == "BLOCKED":
        return error_envelope(
            status_code=423,
            code="CUSTOMER_BLOCKED",
            message="Tài khoản đang tạm giới hạn đặt đơn hàng mới. Bạn vẫn xem được các đơn hàng trước đây hoặc liên hệ bộ phận hỗ trợ để mở lại quyền mua.",
            correlation_id=correlation_id,
            details={"customer_id": user.sub, "account_status": user.account_status},
        )
    return {"allowed": True, "customer_id": user.sub, "correlation_id": correlation_id}


@router.post("/logout", response_model=AuthLogoutResponse)
async def auth_logout(request: Request) -> AuthLogoutResponse:
    return AuthLogoutResponse(ok=True, correlation_id=get_correlation_id(request))
