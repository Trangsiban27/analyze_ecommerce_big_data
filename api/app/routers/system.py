"""System health, MongoDB inspector (migrated from Streamlit), and cache metrics."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pymongo.asynchronous.database import AsyncDatabase

from app.authz import require_permission
from app.cache import CacheService
from app.config import Settings
from app.deps import get_cache_dep, get_db_dep, get_settings_dep
from app.schemas.models import (
    CacheStatsResponse,
    HealthResponse,
    MongoOverviewResponse,
)
from app.services.mongo_service import fetch_mongo_overview

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
async def health(
    request: Request,
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    db_manager = request.app.state.db_manager
    mongo_ok = await db_manager.ping()
    mongo_security = await db_manager.security_status()
    redis_ok = await cache.ping()
    return {
        "status": "ok" if mongo_ok else "degraded",
        "mongodb": "connected" if mongo_ok else "unreachable",
        "mongo_authenticated": mongo_security["authenticated"],
        "mongo_read_only_principal": mongo_security["read_only_principal"],
        "redis": "connected" if redis_ok else "unavailable",
        "cache_mode": cache.mode,
        "data_version": settings.data_version,
        "read_only": False,
        "source_approval_configured": bool(settings.source_approval_mongo_uri.strip()),
    }


@router.get("/system/cache-stats", response_model=CacheStatsResponse,
            dependencies=[Depends(require_permission("order.admin.read"))])
async def cache_stats(cache: CacheService = Depends(get_cache_dep)) -> dict:
    redis_ok = await cache.ping()
    return {
        "redis_connected": redis_ok,
        **cache.snapshot_stats(),
    }


@router.get("/system/mongo-overview", response_model=MongoOverviewResponse,
            dependencies=[Depends(require_permission("order.admin.read"))])
async def mongo_overview(
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    data, hit = await cache.get_or_set(
        "mongo_overview",
        {"db": settings.mongo_database},
        ttl_seconds=300,
        loader=lambda: fetch_mongo_overview(
            db,
            database_name=settings.mongo_database,
            max_time_ms=settings.mongo_max_time_ms,
        ),
    )
    return {**data, "cached": hit}
