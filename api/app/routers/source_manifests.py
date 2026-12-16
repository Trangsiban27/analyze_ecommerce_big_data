"""Admin-only Olist source-manifest review and append-only audit endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pymongo.asynchronous.database import AsyncDatabase

from app.authz import require_permission, roles_from_claims
from app.deps import get_source_approval_db_dep
from app.routers.auth import get_correlation_id
from app.schemas.models import SourceManifestReviewRequest
from app.services.source_manifest_service import (
    current_source_manifest,
    list_source_manifest_audit,
    review_source_manifest,
)


router = APIRouter(prefix="/admin/source-manifests", tags=["source-manifests"])


@router.get("/current")
async def get_current_source_manifest(
    claims: dict = Depends(require_permission("research.source.approve")),
    db: AsyncDatabase = Depends(get_source_approval_db_dep),
) -> dict[str, Any]:
    return await current_source_manifest(db, str(claims["sub"]))


@router.get("/audit", dependencies=[Depends(require_permission("audit.read"))])
async def get_source_manifest_audit(
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncDatabase = Depends(get_source_approval_db_dep),
) -> dict[str, Any]:
    return {"items": await list_source_manifest_audit(db, limit)}


async def _review(
    action: str,
    run_id: str,
    payload: SourceManifestReviewRequest,
    request: Request,
    claims: dict,
    db: AsyncDatabase,
) -> dict[str, Any]:
    reason = payload.reason.strip()
    if len(reason) < 10:
        raise HTTPException(status_code=422, detail="Lý do phải có ít nhất 10 ký tự.")
    return await review_source_manifest(
        db,
        action=action,
        run_id=run_id,
        expected_digest=payload.expected_source_manifest_sha256,
        reason=reason,
        actor_id=str(claims["sub"]),
        actor_roles=sorted(roles_from_claims(claims)),
        correlation_id=get_correlation_id(request),
    )


@router.post("/{run_id}/approve")
async def approve_source_manifest(
    run_id: str,
    payload: SourceManifestReviewRequest,
    request: Request,
    claims: dict = Depends(require_permission("research.source.approve")),
    db: AsyncDatabase = Depends(get_source_approval_db_dep),
) -> dict[str, Any]:
    return await _review("APPROVE", run_id, payload, request, claims, db)


@router.post("/{run_id}/revoke")
async def revoke_source_manifest(
    run_id: str,
    payload: SourceManifestReviewRequest,
    request: Request,
    claims: dict = Depends(require_permission("research.source.approve")),
    db: AsyncDatabase = Depends(get_source_approval_db_dep),
) -> dict[str, Any]:
    return await _review("REVOKE", run_id, payload, request, claims, db)
