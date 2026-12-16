"""FastAPI request dependency accessors."""

from __future__ import annotations

from fastapi import HTTPException, Request
from pymongo.asynchronous.database import AsyncDatabase

from app.cache import CacheService
from app.config import Settings
from app.ml.predictor import ServingBundle


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_db_dep(request: Request) -> AsyncDatabase:
    return request.app.state.db_manager.db


def get_source_approval_db_dep(request: Request) -> AsyncDatabase:
    manager = getattr(request.app.state, "source_approval_db_manager", None)
    if manager is None:
        raise HTTPException(status_code=503, detail="Dịch vụ duyệt nguồn chưa được cấu hình.")
    return manager.db


def get_cache_dep(request: Request) -> CacheService:
    return request.app.state.cache


def get_serving_bundle_dep(request: Request) -> ServingBundle | None:
    return getattr(request.app.state, "serving_bundle", None)
