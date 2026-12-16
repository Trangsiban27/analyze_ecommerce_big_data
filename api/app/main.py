"""FastAPI entrypoint for Olist analytics and scoped source-review controls."""

from __future__ import annotations

from contextlib import asynccontextmanager

import secrets

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.cache import CacheService
from app.config import Settings, get_settings
from app.db import DatabaseManager
from app.ml.predictor import load_serving_bundle
from app.routers import (
    analytics,
    auth,
    commerce_risk,
    geo,
    orders,
    quality,
    sellers,
    spark_history,
    source_manifests,
    stats,
    system,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = app.state.settings
    db_manager = DatabaseManager(settings.mongo_uri, settings.mongo_database)
    source_approval_db_manager = (
        DatabaseManager(settings.source_approval_mongo_uri, settings.mongo_database)
        if settings.source_approval_mongo_uri.strip() else None
    )
    cache = CacheService(
        settings.redis_url,
        data_version=settings.data_version,
        mode=settings.cache_mode,
        memory_maxsize=settings.cache_memory_max_items,
    )
    await db_manager.connect()
    if source_approval_db_manager is not None:
        await source_approval_db_manager.connect()
    await cache.connect()
    app.state.db_manager = db_manager
    app.state.source_approval_db_manager = source_approval_db_manager
    app.state.cache = cache
    app.state.serving_bundle = load_serving_bundle(settings.models_dir)
    try:
        yield
    finally:
        app.state.serving_bundle = None
        if source_approval_db_manager is not None:
            await source_approval_db_manager.close()
        await cache.close()
        await db_manager.close()


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or get_settings()
    app = FastAPI(
        title=resolved.app_name,
        version=resolved.app_version,
        description="Read-only Olist research API with RBAC-gated source-manifest approval controls.",
        lifespan=lifespan,
    )
    app.state.settings = resolved

    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Correlation-Id"],
    )

    @app.middleware("http")
    async def attach_correlation_id(request: Request, call_next):
        cid = (request.headers.get("X-Correlation-Id") or "").strip() or f"req-{secrets.token_hex(4)}"
        request.state.correlation_id = cid
        response = await call_next(request)
        response.headers.setdefault("X-Correlation-Id", cid)
        return response

    app.include_router(auth.router)
    app.include_router(source_manifests.router)
    app.include_router(commerce_risk.router)
    app.include_router(system.router)
    app.include_router(stats.router)
    app.include_router(orders.router)
    app.include_router(sellers.router)
    app.include_router(geo.router)
    app.include_router(quality.router)
    app.include_router(analytics.router)
    app.include_router(spark_history.router)
    return app


app = create_app()
