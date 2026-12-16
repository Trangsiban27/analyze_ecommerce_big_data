"""Private scoring route for the Order worker."""

import base64
import binascii
import hashlib
import hmac
import json
import time
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

from app.config import Settings
from app.deps import get_settings_dep
from app.ml.commerce_risk import CheckoutSnapshot, load_risk_bundle, score_checkout

router = APIRouter(tags=["commerce-risk"])
service_token = APIKeyHeader(name="X-Service-Token", scheme_name="CommerceServiceToken", auto_error=False)


class ScoreUnavailable(BaseModel):
    status: Literal["UNAVAILABLE"]
    reason_code: str


class ShapContribution(BaseModel):
    feature: str
    label: str
    display_value: Any = None
    shap_value: float
    abs_shap: float
    direction: Literal["increase_risk", "decrease_risk"]


class ScoreAvailable(BaseModel):
    status: Literal["EXPERIMENTAL"]
    model_id: str
    bundle_hash: str
    feature_version: Literal["A_CORE_CHECKOUT_V1"]
    data_version: str
    evidence: Literal["EVALUATED_V6", "TECHNICAL_FIXTURE"]
    raw_score: float = Field(ge=0, le=1)
    raw_margin: float
    calibrated_score: float = Field(ge=0, le=1)
    threshold: float = Field(ge=0, le=1)
    shap_space: Literal["log_odds"]
    shap_base_value: float
    shap_contributions: list[ShapContribution]


class BundleStatus(BaseModel):
    status: Literal["NOT_CONFIGURED", "INVALID", "CONFIGURED"]
    model_id: str | None = None
    bundle_hash: str | None = None
    feature_version: Literal["A_CORE_CHECKOUT_V1"] | None = None
    data_version: str | None = None
    evidence: Literal["EVALUATED_V6", "TECHNICAL_FIXTURE"] | None = None


ScoreResponse = Annotated[ScoreAvailable | ScoreUnavailable, Field(discriminator="status")]


def require_service_token(scope: str):
    async def guard(
        request: Request,
        x_service_token: str | None = Security(service_token),
        settings: Settings = Depends(get_settings_dep),
    ) -> None:
        try:
            secret = settings.commerce_order_risk_token_secret.encode()
            if len(secret) < 32 or not x_service_token or len(x_service_token) > 2048 or not x_service_token.isascii():
                raise ValueError("Missing or malformed service token.")
            body, supplied_signature = x_service_token.split(".", 1)
            payload = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
            signature = base64.urlsafe_b64decode(supplied_signature + "=" * (-len(supplied_signature) % 4))
            def encode(value: bytes) -> str:
                return base64.urlsafe_b64encode(value).decode().rstrip("=")

            if encode(payload) != body or encode(signature) != supplied_signature:
                raise ValueError("Noncanonical token encoding.")
            expected = hmac.digest(secret, body.encode("ascii"), "sha256")
            if not hmac.compare_digest(expected, signature):
                raise ValueError("Signature mismatch.")
            claims = json.loads(payload)
            issued_at, expires_at = claims.get("iat"), claims.get("exp")
            resource_fields = {"body_sha256"} if scope == "risk.score.run" else set()
            resource_claim = claims.get("resource")
            if resource_fields:
                if not isinstance(resource_claim, dict) or set(resource_claim) != resource_fields:
                    raise ValueError("Missing or invalid request binding.")
            elif resource_claim is not None:
                raise ValueError("Unexpected request binding.")
            timestamp = int(time.time())
            if (not isinstance(claims, dict) or claims.get("iss") != "order" or claims.get("sub") != "order"
                    or claims.get("aud") != "risk" or claims.get("scope") != scope
                    or not isinstance(issued_at, int) or isinstance(issued_at, bool)
                    or not isinstance(expires_at, int) or isinstance(expires_at, bool)
                    or issued_at > timestamp + 5 or expires_at <= timestamp or expires_at <= issued_at
                    or expires_at - issued_at > 60 or not isinstance(claims.get("jti"), str)):
                raise ValueError("Claims mismatch or token expired.")
            UUID(claims["jti"])
            if resource_fields:
                body = await request.body()
                if resource_claim.get("body_sha256") != hashlib.sha256(body).hexdigest():
                    raise ValueError("Request body does not match token binding.")
        except (ValueError, TypeError, AttributeError, UnicodeError, binascii.Error, json.JSONDecodeError):
            raise HTTPException(403, "This route requires a valid scoped service token.")

    return guard


@router.post("/internal/commerce-risk/score", response_model=ScoreResponse,
             dependencies=[Depends(require_service_token("risk.score.run"))])
def score(snapshot: CheckoutSnapshot, settings: Settings = Depends(get_settings_dep)) -> dict:
    return score_checkout(snapshot, settings.commerce_risk_bundle_dir, settings.commerce_risk_bundle_sha256)


@router.get("/internal/commerce-risk/status", response_model=BundleStatus,
            dependencies=[Depends(require_service_token("risk.bundle.status.read"))])
def bundle_status(settings: Settings = Depends(get_settings_dep)) -> dict:
    path = settings.commerce_risk_bundle_dir
    expected = settings.commerce_risk_bundle_sha256
    if path is None and expected is None:
        return {"status": "NOT_CONFIGURED"}
    if path is None or not expected:
        return {"status": "INVALID"}
    try:
        _, release = load_risk_bundle(path, expected)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RuntimeError):
        return {"status": "INVALID"}
    return {
        "status": "CONFIGURED",
        "model_id": release.model_id,
        "bundle_hash": expected,
        "feature_version": release.feature_version,
        "data_version": release.data_version,
        "evidence": release.evidence,
    }
