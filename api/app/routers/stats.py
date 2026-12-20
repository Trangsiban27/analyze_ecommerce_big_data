"""Dashboard KPI, time-series, Spark SQL aggregate, and R output endpoints."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo.asynchronous.database import AsyncDatabase

from app.cache import CacheService
from app.authz import require_permission
from app.config import Settings
from app.deps import get_cache_dep, get_db_dep, get_settings_dep
from app.db import resolve_approved_source_context
from app.schemas.models import (
    ArtifactStatusResponse,
    OverviewKPIResponse,
    SparkSQLBundleResponse,
    TimeseriesResponse,
)
from app.services.analytics_service import list_commerce_batch_report, list_r_outputs
from app.services.stats_service import (
    fetch_overview_kpis,
    fetch_timeseries,
    load_spark_sql_artifact_bundle,
    resolve_spark_sql_artifact,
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
    source_context = await resolve_approved_source_context(db, source)
    params = {
        "source": source,
        "source_generation": source_context["cache_identity"],
        "from": date_from,
        "to": date_to,
        "state": state,
        "category": category,
        # A cached KPI must not be relabeled with a newer data version.
        "data_version": source_context["data_version"],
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
            source_context=source_context,
        ),
    )
    return {
        **data,
        "data_version": source_context["data_version"],
        "source_generation": source_context["cache_identity"],
        "cached": hit,
    }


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
    source_context = await resolve_approved_source_context(db, source)
    params = {
        "source": source,
        "source_generation": source_context["cache_identity"],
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
            source_context=source_context,
        ),
    )
    return {
        **data,
        "source_generation": source_context["cache_identity"],
        "cached": hit,
    }


@router.get("/spark-sql", response_model=SparkSQLBundleResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def stats_spark_sql(
    source: str | None = Query(default=None),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    selected_source = (source or "auto").strip().lower() or "auto"
    allowed_sources = {"auto", "orders", "clean_orders", "repaired", "orders_view"}
    if selected_source not in allowed_sources:
        raise HTTPException(
            status_code=400,
            detail="Nguồn dữ liệu không hợp lệ. Hãy chọn auto, orders, clean_orders, repaired hoặc orders_view.",
        )

    source_context = await resolve_approved_source_context(
        db,
        selected_source,
        require_repaired=True,
    )
    if source_context.get("variant") != "clean":
        raise HTTPException(
            status_code=503,
            detail="Aggregate Spark SQL hiện chỉ có cho lineage đã repair.",
        )
    try:
        artifact = await asyncio.to_thread(
            resolve_spark_sql_artifact,
            settings.v6_research_dir,
            source_context,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=503,
            detail="Chưa có artifact Spark SQL hash-pinned khớp lineage nguồn đang được duyệt.",
        ) from exc

    cache_params = {
        "source": "clean_orders",
        "source_generation": source_context["cache_identity"],
        "artifact_id": artifact["artifact_id"],
        "artifact_acceptance_sha256": artifact["acceptance_sha256"],
    }

    async def load_bundle() -> dict:
        return await asyncio.to_thread(load_spark_sql_artifact_bundle, artifact, source_context)

    try:
        bundle, cache_hit = await cache.get_or_set(
            "stats_spark_sql",
            cache_params,
            ttl_seconds=86_400,
            loader=load_bundle,
        )
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Artifact Spark SQL không hợp lệ hoặc không khớp manifest; dữ liệu được khóa.",
        ) from exc
    return {**bundle, "cached": cache_hit}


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
