"""Dashboard KPI, time-series, Spark SQL aggregate, and R output endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo.asynchronous.database import AsyncDatabase

from app.cache import CacheService
from app.authz import require_permission
from app.config import Settings
from app.deps import get_cache_dep, get_db_dep, get_settings_dep
from app.schemas.models import (
    ArtifactStatusResponse,
    OverviewKPIResponse,
    SparkSQLBundleResponse,
    TimeseriesResponse,
)
from app.services.analytics_service import list_commerce_batch_report, list_r_outputs
from app.services.stats_service import (
    fetch_overview_kpis,
    fetch_spark_sql_bundle,
    fetch_timeseries,
)

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/overview", response_model=OverviewKPIResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def stats_overview(
    source: str | None = Query(default="auto"),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    state: str | None = Query(default=None),
    category: str | None = Query(default=None),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    params = {
        "source": source,
        "from": date_from,
        "to": date_to,
        "state": state,
        "category": category,
        # A cached KPI must not be relabeled with a newer data version.
        "data_version": settings.data_version,
    }
    data, hit = await cache.get_or_set(
        "stats_overview",
        params,
        ttl_seconds=86_400,
        loader=lambda: fetch_overview_kpis(
            db,
            source=source,
            date_from=date_from,
            date_to=date_to,
            state=state,
            category=category,
            max_time_ms=settings.mongo_max_time_ms,
        ),
    )
    return {**data, "data_version": settings.data_version, "cached": hit}


@router.get("/timeseries", response_model=TimeseriesResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def stats_timeseries(
    source: str | None = Query(default="auto"),
    granularity: str = Query(default="month", pattern="^(day|week|month)$"),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    state: str | None = Query(default=None),
    category: str | None = Query(default=None),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    params = {
        "source": source,
        "granularity": granularity,
        "from": date_from,
        "to": date_to,
        "state": state,
        "category": category,
    }
    data, hit = await cache.get_or_set(
        "stats_timeseries",
        params,
        ttl_seconds=86_400,
        loader=lambda: fetch_timeseries(
            db,
            source=source,
            granularity=granularity,
            date_from=date_from,
            date_to=date_to,
            state=state,
            category=category,
            max_time_ms=settings.mongo_max_time_ms,
        ),
    )
    return {**data, "cached": hit}


@router.get("/spark-sql", response_model=SparkSQLBundleResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def stats_spark_sql(
    source: str | None = Query(default=None),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    try:
        data, hit = await cache.get_or_set(
            "stats_spark_sql",
            {"source": source},
            ttl_seconds=3_600,
            loader=lambda: fetch_spark_sql_bundle(
                db, requested_source=source, max_time_ms=settings.mongo_max_time_ms
            ),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {**data, "cached": hit}


@router.get("/r", response_model=ArtifactStatusResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def stats_r_overview(
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    return {**list_r_outputs(settings.r_tables_dir), "cached": False}


@router.get("/commerce-batch", dependencies=[Depends(require_permission("order.admin.read"))])
def stats_commerce_batch(
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    """Return aggregate-only output from the latest Commerce Spark/R batch."""
    return list_commerce_batch_report(settings.commerce_batch_output_dir)
