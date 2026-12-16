"""Geolocation states and seller-to-buyer routes endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pymongo.asynchronous.database import AsyncDatabase

from app.authz import require_permission
from app.cache import CacheService
from app.config import Settings
from app.deps import get_cache_dep, get_db_dep, get_settings_dep
from app.db import resolve_approved_source_context
from app.schemas.models import GeoGridResponse, GeoOverviewResponse
from app.services.geo_service import fetch_geo_grid, fetch_geo_overview

router = APIRouter(tags=["geo"], dependencies=[Depends(require_permission("research.read"))])


@router.get("/geo/overview", response_model=GeoOverviewResponse)
async def geo_overview(
    source: str | None = Query(default="auto"),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    source_context = await resolve_approved_source_context(db, source)
    data, hit = await cache.get_or_set(
        "geo_overview",
        {"source": source, "source_generation": source_context["cache_identity"]},
        ttl_seconds=86_400,
        loader=lambda: fetch_geo_overview(
            db, source=source, max_time_ms=settings.mongo_max_time_ms
        ),
    )
    return {**data, "cached": hit}


@router.get("/geo/grid", response_model=GeoGridResponse)
async def geo_grid(
    min_orders: int = Query(default=20, ge=20),
    state: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=2000),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    norm_state = state.strip().upper() if state and state.strip() else None
    source_context = await resolve_approved_source_context(
        db, "orders_view", require_precompute=True
    )
    data, hit = await cache.get_or_set(
        "geo_grid",
        {
            "min_orders": min_orders,
            "state": norm_state,
            "limit": limit,
            "source_generation": source_context["cache_identity"],
        },
        ttl_seconds=86_400,
        loader=lambda: fetch_geo_grid(
            db,
            min_orders=min_orders,
            state=norm_state,
            limit=limit,
            max_time_ms=settings.mongo_max_time_ms,
            source_context=source_context,
        ),
    )
    return {**data, "cached": hit}
