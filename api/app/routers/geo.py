"""Geolocation states and seller-to-buyer routes endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pymongo.asynchronous.database import AsyncDatabase

from app.cache import CacheService
from app.config import Settings
from app.deps import get_cache_dep, get_db_dep, get_settings_dep
from app.schemas.models import GeoOverviewResponse
from app.services.geo_service import fetch_geo_overview

router = APIRouter(tags=["geo"])


@router.get("/geo/overview", response_model=GeoOverviewResponse)
async def geo_overview(
    source: str | None = Query(default="auto"),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    data, hit = await cache.get_or_set(
        "geo_overview",
        {"source": source},
        ttl_seconds=86_400,
        loader=lambda: fetch_geo_overview(
            db, source=source, max_time_ms=settings.mongo_max_time_ms
        ),
    )
    return {**data, "cached": hit}
