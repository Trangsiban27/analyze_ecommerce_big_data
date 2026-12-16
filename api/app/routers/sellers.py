"""Sellers ranking and seller detail endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo.asynchronous.database import AsyncDatabase

from app.authz import require_permission
from app.cache import CacheService
from app.config import Settings
from app.deps import get_cache_dep, get_db_dep, get_settings_dep
from app.db import resolve_approved_source_context
from app.pseudonym import pseudonym_key_id, validate_pseudonym_config
from app.schemas.models import SellerDetailResponse, SellersListResponse
from app.services.sellers_service import get_seller_detail, list_sellers

router = APIRouter(prefix="/sellers", tags=["sellers"], dependencies=[Depends(require_permission("research.read"))])


@router.get("", response_model=SellersListResponse)
async def sellers_list(
    source: str | None = Query(default="auto"),
    min_orders: int = Query(default=10, ge=1, le=5000),
    sort_by: str = Query(default="order_count"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    state: str | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=200),
    page: int | None = Query(default=None, ge=1, le=2_147_483_647),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    if page is not None and cursor:
        raise HTTPException(status_code=400, detail="Choose either page or cursor.")
    source_context = await resolve_approved_source_context(db, source)
    params = {
        "source": source,
        "source_generation": source_context["cache_identity"],
        "min_orders": min_orders,
        "sort_by": sort_by,
        "sort_dir": sort_dir,
        "state": state,
        "cursor": cursor,
        "limit": limit,
        "page": page,
    }
    data, hit = await cache.get_or_set(
        "sellers_list",
        params,
        ttl_seconds=3_600,
        loader=lambda: list_sellers(
            db,
            source=source,
            min_orders=min_orders,
            sort_by=sort_by,
            sort_dir=sort_dir,
            state=state,
            cursor_token=cursor,
            limit=limit,
            page_number=page,
            max_time_ms=settings.mongo_max_time_ms,
        ),
    )
    return {**data, "cached": hit}


@router.get("/{seller_id}", response_model=SellerDetailResponse)
async def seller_detail(
    seller_id: str,
    source: str | None = Query(default="auto"),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    try:
        validate_pseudonym_config(
            settings.research_pseudonym_secret,
            settings.research_pseudonym_namespace,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=503,
            detail="Danh sách nghiên cứu chưa được cấu hình bảo vệ mã tham chiếu.",
        ) from exc
    source_context = await resolve_approved_source_context(db, source)
    pseudonym_namespace = (
        f"{settings.research_pseudonym_namespace}:{source_context['data_version']}"
    )
    data, hit = await cache.get_or_set(
        "seller_detail",
        {
            "seller_id": seller_id,
            "source": source,
            "source_generation": source_context["cache_identity"],
            "data_version": source_context["data_version"],
            "pseudonym_namespace": settings.research_pseudonym_namespace,
            "pseudonym_key_id": pseudonym_key_id(settings.research_pseudonym_secret),
        },
        ttl_seconds=3_600,
        loader=lambda: get_seller_detail(
            db,
            seller_id=seller_id,
            source=source,
            pseudonym_secret=settings.research_pseudonym_secret,
            pseudonym_namespace=pseudonym_namespace,
            max_time_ms=settings.mongo_max_time_ms,
        ),
    )
    if data is None:
        raise HTTPException(status_code=404, detail=f"Seller not found: {seller_id}")
    return {**data, "cached": hit}
