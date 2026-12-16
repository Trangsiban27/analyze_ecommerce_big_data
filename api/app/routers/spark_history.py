"""Spark History Server & Event Log inspection endpoints (Option 2)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.authz import require_permission
from app.config import Settings
from app.deps import get_settings_dep
from app.schemas.models import SparkHistoryDetailResponse, SparkHistoryListResponse
from app.services.spark_history_service import (
    fetch_spark_history_detail,
    fetch_spark_history_list,
)

router = APIRouter(prefix="/spark", tags=["spark-history"], dependencies=[Depends(require_permission("research.read"))])


@router.get("/history", response_model=SparkHistoryListResponse)
async def spark_history_list(
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    return await fetch_spark_history_list(
        settings.spark_events_dir,
        history_url=settings.spark_history_url,
        history_public_url=settings.spark_history_public_url,
    )


@router.get("/history/{app_id}", response_model=SparkHistoryDetailResponse)
async def spark_history_detail(
    app_id: str,
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    result = await fetch_spark_history_detail(
        settings.spark_events_dir,
        app_id,
        history_url=settings.spark_history_url,
        history_public_url=settings.spark_history_public_url,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy Spark application `{app_id}` trong `{settings.spark_events_dir}`.",
        )
    return result
