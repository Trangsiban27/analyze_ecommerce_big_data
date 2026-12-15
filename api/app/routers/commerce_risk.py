"""Private scoring route for the Order worker."""

from hmac import compare_digest
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

from app.config import Settings
from app.deps import get_settings_dep
from app.ml.commerce_risk import CheckoutSnapshot, score_checkout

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
    data_version: str
    evidence: Literal["EVALUATED_V6", "TECHNICAL_FIXTURE"]
    raw_score: float = Field(ge=0, le=1)
    raw_margin: float
    calibrated_score: float = Field(ge=0, le=1)
    threshold: float = Field(ge=0, le=1)
    shap_space: Literal["log_odds"]
    shap_base_value: float
    shap_contributions: list[ShapContribution]


ScoreResponse = Annotated[ScoreAvailable | ScoreUnavailable, Field(discriminator="status")]


def require_service_token(
    x_service_token: str | None = Security(service_token),
    settings: Settings = Depends(get_settings_dep),
) -> None:
    expected = settings.commerce_service_token
    if not expected or not x_service_token or not compare_digest(expected.encode(), x_service_token.encode()):
        raise HTTPException(403, "This route requires service credentials.")


@router.post("/internal/commerce-risk/score", response_model=ScoreResponse,
             dependencies=[Depends(require_service_token)])
def score(snapshot: CheckoutSnapshot, settings: Settings = Depends(get_settings_dep)) -> dict:
    return score_checkout(snapshot, settings.commerce_risk_bundle_dir, settings.commerce_risk_bundle_sha256)
