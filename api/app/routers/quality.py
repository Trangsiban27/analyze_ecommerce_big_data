"""Data quality profiling and repair log endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.cache import CacheService
from app.authz import require_permission
from app.config import Settings
from app.deps import get_cache_dep, get_db_dep, get_settings_dep
from app.db import resolve_approved_source_context
from app.schemas.models import QualityProfileResponse, QualityRepairLogResponse
from app.services.quality_service import fetch_repair_log, read_profile_report

router = APIRouter(prefix="/quality", tags=["quality"], dependencies=[Depends(require_permission("research.read"))])


@router.get("/profile", response_model=QualityProfileResponse)
async def quality_profile(
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    try:
        report_stat = settings.profile_report_path.stat()
        report_revision = {
            "mtime_ns": report_stat.st_mtime_ns,
            "ctime_ns": report_stat.st_ctime_ns,
            "size_bytes": report_stat.st_size,
            "inode": report_stat.st_ino,
        }
    except OSError:
        report_revision = None

    async def _load() -> dict:
        return read_profile_report(settings.profile_report_path)

    data, hit = await cache.get_or_set(
        "quality_profile",
        {"path": str(settings.profile_report_path), "report_revision": report_revision},
        ttl_seconds=86_400,
        loader=_load,
    )
    return {**data, "cached": hit}


@router.get("/repair-log", response_model=QualityRepairLogResponse)
async def quality_repair_log(
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    source_context = await resolve_approved_source_context(
        db, "auto", require_feature=False, require_repaired=True
    )
    data, hit = await cache.get_or_set(
        "quality_repair_log",
        {"source_generation": source_context["cache_identity"]},
        ttl_seconds=3_600,
        loader=lambda: fetch_repair_log(
            db, max_time_ms=settings.mongo_max_time_ms, source_context=source_context
        ),
    )
    return {**data, "cached": hit}
