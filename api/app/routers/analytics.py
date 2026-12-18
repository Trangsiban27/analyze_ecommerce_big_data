"""Endpoints for ML experiments, SHAP XAI, MapReduce, and /predict."""

from __future__ import annotations

import anyio
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pymongo.asynchronous.database import AsyncDatabase

from app.authz import require_permission
from app.cache import CacheService
from app.config import Settings
from app.deps import get_cache_dep, get_db_dep, get_serving_bundle_dep, get_settings_dep
from app.db import resolve_approved_source_context
from app.ml.predictor import (
    ServingBundle,
    load_serving_bundle,
    serving_bundle_matches_source,
    serving_bundle_shap_filter,
)
from app.schemas.models import (
    ArtifactStatusResponse,
    PredictRequest,
    PredictResponse,
    V6ResearchCollectionResponse,
)
from app.services.analytics_service import (
    explain_single_order,
    fetch_api_cache_benchmarks,
    fetch_collection_items,
    fetch_experiments_overview,
    fetch_mapreduce_overview,
    fetch_pipeline_benchmarks,
    fetch_v6_research_dashboard,
    fetch_v6_research_collection,
    fetch_v6_e3_retrospective,
    fetch_v6_e11_seed_stability,
    fetch_week7_experiments,
    fetch_xai_global,
    fetch_xai_validation,
    predict_what_if,
)

router = APIRouter(tags=["analytics"])


async def _active_shap_bundle_context(
    db: AsyncDatabase,
    settings: Settings,
    request: Request,
    bundle: ServingBundle | None,
) -> tuple[ServingBundle | None, dict | None, dict | None]:
    active_bundle = bundle
    if active_bundle is None:
        active_bundle = await anyio.to_thread.run_sync(load_serving_bundle, settings.models_dir)
        if active_bundle is not None:
            request.app.state.serving_bundle = active_bundle
    if active_bundle is None:
        return None, None, None
    variant = str(active_bundle.metadata.get("variant", "")).strip().lower()
    source_name = "orders" if variant == "raw" else "clean_orders"
    source = await resolve_approved_source_context(
        db, source_name, require_feature=True, require_repaired=True
    )
    return active_bundle, source, serving_bundle_shap_filter(active_bundle, source)


def _unavailable_prediction(message: str) -> dict[str, object]:
    return {
        "model_loaded": False,
        "model_id": None,
        "bundle_hash": None,
        "feature_version": None,
        "data_version": None,
        "model_family": None,
        "risk_score": None,
        "raw_risk_score": None,
        "alert": None,
        "threshold": None,
        "brier_score": None,
        "calibration_note": None,
        "base_value": None,
        "raw_output": None,
        "shap_space": None,
        "message": message,
        "shap_contributions": [],
    }


@router.get("/research/v6", response_model=ArtifactStatusResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def research_v6_dashboard(
    db: AsyncDatabase = Depends(get_db_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    """Return curated, read-only E1/E8 V6 artifacts for the research dashboard."""
    source = await resolve_approved_source_context(db, "auto", require_feature=False)
    source_lineage = {
        "source_run_id": source["run_id"],
        "source_data_version": source["data_version"],
        "source_manifest_sha256": source["source_manifest_sha256"],
        "source_scope": "RAW_DATASET",
        "source_stage_status": source["stage_status"],
        "source_approval_status": "APPROVED",
    }
    return fetch_v6_research_dashboard(settings.v6_research_dir, source_lineage)


@router.get(
    "/research/v6/collections/{collection_name}",
    response_model=V6ResearchCollectionResponse,
    dependencies=[Depends(require_permission("research.read"))],
)
async def research_v6_collection(
    collection_name: str,
    snapshot_id: str | None = Query(default=None, min_length=1, max_length=240),
    page_size: int = Query(default=50, ge=1, le=200),
    after_order_id: str | None = Query(default=None, min_length=1, max_length=128),
    split: str | None = Query(default=None, pattern="^(train|val_tune|val_calibrate|test|excluded)$"),
    scenario: str | None = Query(default=None, pattern="^(primary|cutoff_minus_7_days|source_partition)$"),
    db: AsyncDatabase = Depends(get_db_dep),
) -> dict:
    """Read a bounded page from a complete, approved, immutable V6 snapshot."""
    if collection_name not in {
        "v6_labels", "v6_split_membership", "v6_quality_reports"
    }:
        raise HTTPException(status_code=404, detail="Unknown V6 Research collection.")
    source = await resolve_approved_source_context(
        db, "auto", require_feature=False, require_repaired=True
    )
    source_lineage = {
        "source_run_id": source["run_id"],
        "source_data_version": source["data_version"],
        "source_manifest_sha256": source["source_manifest_sha256"],
        "source_scope": "RAW_DATASET",
        "source_stage_status": source["stage_status"],
        "source_approval_status": "APPROVED",
    }
    try:
        return await fetch_v6_research_collection(
            db,
            collection_name=collection_name,
            source_lineage=source_lineage,
            repair_run_id=source["repair_run_id"],
            snapshot_id=snapshot_id,
            page_size=page_size,
            after_order_id=after_order_id,
            split=split,
            scenario=scenario,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/experiments", response_model=ArtifactStatusResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def experiments_list(
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    clean_source = await resolve_approved_source_context(
        db, "clean_orders", require_feature=True, require_repaired=True
    )
    raw_source = await resolve_approved_source_context(
        db, "orders", require_feature=True, require_repaired=True
    )
    if any(
        raw_source[key] != clean_source[key]
        for key in ("run_id", "data_version", "source_manifest_sha256", "stage_status", "repair_run_id")
    ):
        raise HTTPException(status_code=503, detail="Lineage raw/clean không cùng một nguồn Olist đã duyệt.")
    source = clean_source
    source_lineage = {
        "source_run_id": source["run_id"],
        "source_data_version": source["data_version"],
        "source_manifest_sha256": source["source_manifest_sha256"],
        "source_scope": "RAW_DATASET",
        "source_stage_status": source["stage_status"],
        "source_approval_status": "APPROVED",
    }
    feature_run_ids = {
        "raw": raw_source["feature_run_id"],
        "clean": clean_source["feature_run_id"],
    }
    data, hit = await cache.get_or_set(
        "experiments_v2",
        {
            "source_generations": {
                "raw": raw_source["cache_identity"],
                "clean": clean_source["cache_identity"],
            },
            "repair_run_id": source["repair_run_id"],
        },
        ttl_seconds=3_600,
        loader=lambda: fetch_experiments_overview(
            db,
            settings.ml_output_dir,
            models_dir=settings.models_dir,
            max_time_ms=settings.mongo_max_time_ms,
            source_lineage=source_lineage,
            feature_run_ids=feature_run_ids,
            repair_run_id=source["repair_run_id"],
        ),
    )
    return {**data, "cached": hit}


@router.get("/experiments/week7", response_model=ArtifactStatusResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def experiments_week7(
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    source = await resolve_approved_source_context(
        db, "clean_orders", require_feature=True, require_repaired=True
    )
    source_lineage = {
        "source_run_id": source["run_id"],
        "source_data_version": source["data_version"],
        "source_manifest_sha256": source["source_manifest_sha256"],
        "source_scope": "RAW_DATASET",
        "source_stage_status": source["stage_status"],
        "source_approval_status": "APPROVED",
    }
    data, hit = await cache.get_or_set(
        "experiments_week7_v2",
        {
            "source_generation": source["cache_identity"],
            "repair_run_id": source["repair_run_id"],
        },
        ttl_seconds=3_600,
        loader=lambda: fetch_week7_experiments(
            db,
            settings.ml_output_dir,
            max_time_ms=settings.mongo_max_time_ms,
            source_lineage=source_lineage,
            feature_run_id=source["feature_run_id"],
            repair_run_id=source["repair_run_id"],
        ),
    )
    return {**data, "cached": hit}


@router.get("/experiments/e3-retrospective", response_model=ArtifactStatusResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def experiments_e3_retrospective(
    db: AsyncDatabase = Depends(get_db_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    source = await resolve_approved_source_context(
        db, "clean_orders", require_feature=True, require_repaired=True
    )
    source_lineage = {
        "source_run_id": source["run_id"],
        "source_data_version": source["data_version"],
        "source_manifest_sha256": source["source_manifest_sha256"],
        "source_scope": "RAW_DATASET",
        "source_stage_status": source["stage_status"],
        "source_approval_status": "APPROVED",
    }
    return fetch_v6_e3_retrospective(settings.v6_research_dir, source_lineage)


@router.get("/benchmarks/pipeline", response_model=ArtifactStatusResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def benchmarks_pipeline(
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    source = await resolve_approved_source_context(
        db, "clean_orders", require_feature=True, require_repaired=True
    )
    source_lineage = {
        "source_run_id": source["run_id"],
        "source_data_version": source["data_version"],
        "source_manifest_sha256": source["source_manifest_sha256"],
        "source_scope": "RAW_DATASET",
        "source_stage_status": source["stage_status"],
        "source_approval_status": "APPROVED",
    }
    data, hit = await cache.get_or_set(
        "benchmarks_pipeline_v2",
        {
            "source_generation": source["cache_identity"],
            "repair_run_id": source["repair_run_id"],
        },
        ttl_seconds=3_600,
        loader=lambda: fetch_pipeline_benchmarks(
            db,
            settings.ml_output_dir,
            max_time_ms=settings.mongo_max_time_ms,
            source_lineage=source_lineage,
            feature_run_id=source["feature_run_id"],
            repair_run_id=source["repair_run_id"],
        ),
    )
    return {**data, "cached": hit}


@router.get("/benchmarks/api-cache", response_model=ArtifactStatusResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def benchmarks_api_cache(
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    data, hit = await cache.get_or_set(
        "benchmarks_api_cache",
        {},
        ttl_seconds=3_600,
        loader=lambda: fetch_api_cache_benchmarks(
            db,
            settings.ml_output_dir,
            max_time_ms=settings.mongo_max_time_ms,
        ),
    )
    return {**data, "cached": hit}


@router.get("/xai/seed-stability", response_model=ArtifactStatusResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def xai_seed_stability(
    db: AsyncDatabase = Depends(get_db_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    source = await resolve_approved_source_context(
        db, "clean_orders", require_feature=True, require_repaired=True
    )
    source_lineage = {
        "source_run_id": source["run_id"],
        "source_data_version": source["data_version"],
        "source_manifest_sha256": source["source_manifest_sha256"],
        "source_scope": "RAW_DATASET",
        "source_stage_status": source["stage_status"],
        "source_approval_status": "APPROVED",
    }
    return fetch_v6_e11_seed_stability(settings.v6_research_dir, source_lineage)


@router.get("/xai/global", response_model=ArtifactStatusResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def xai_global(
    request: Request,
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
    bundle: ServingBundle | None = Depends(get_serving_bundle_dep),
) -> dict:
    active_bundle, source, bundle_filter = await _active_shap_bundle_context(
        db, settings, request, bundle
    )
    if active_bundle is None or source is None or bundle_filter is None:
        return {
            "module": "xai",
            "available": False,
            "message": "Chưa có model bundle SHAP khớp source/feature/repair generation đang được duyệt.",
            "items": [],
        }
    data, hit = await cache.get_or_set(
        "xai_global_v4",
        {
            "source_generation": source["cache_identity"],
            "bundle_hash": active_bundle.bundle_hash,
            "feature_version": active_bundle.feature_version,
        },
        ttl_seconds=3_600,
        loader=lambda: fetch_xai_global(
            db,
            settings.ml_output_dir,
            max_time_ms=settings.mongo_max_time_ms,
            bundle_filter=bundle_filter,
        ),
    )
    return {**data, "cached": hit}


@router.get("/xai/validation", response_model=ArtifactStatusResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def xai_validation(
    request: Request,
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
    bundle: ServingBundle | None = Depends(get_serving_bundle_dep),
) -> dict:
    active_bundle, source, bundle_filter = await _active_shap_bundle_context(
        db, settings, request, bundle
    )
    if active_bundle is None or source is None or bundle_filter is None:
        return {
            "module": "xai_validation",
            "available": False,
            "message": "Chưa có model bundle SHAP khớp source/feature/repair generation đang được duyệt.",
            "items": [],
        }
    data, hit = await cache.get_or_set(
        "xai_validation_v3",
        {
            "source_generation": source["cache_identity"],
            "bundle_hash": active_bundle.bundle_hash,
            "feature_version": active_bundle.feature_version,
        },
        ttl_seconds=3_600,
        loader=lambda: fetch_xai_validation(
            db,
            settings.ml_output_dir,
            max_time_ms=settings.mongo_max_time_ms,
            bundle_filter=bundle_filter,
        ),
    )
    return {**data, "cached": hit}


@router.get("/explain/{order_id}", response_model=ArtifactStatusResponse,
            dependencies=[Depends(require_permission("research.read")),
                          Depends(require_permission("research.order_detail"))])
async def explain_order_endpoint(
    order_id: str,
    request: Request,
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
    bundle: ServingBundle | None = Depends(get_serving_bundle_dep),
) -> dict:
    source_context = await resolve_approved_source_context(db, "auto")
    active_bundle = bundle
    if active_bundle is None:
        active_bundle = await anyio.to_thread.run_sync(load_serving_bundle, settings.models_dir)
        if active_bundle is not None:
            request.app.state.serving_bundle = active_bundle

    model_key = active_bundle.model_id if active_bundle is not None else "untrained"
    if active_bundle is None:
        data = await explain_single_order(
            db,
            order_id,
            settings.models_dir,
            bundle=None,
            max_time_ms=settings.mongo_max_time_ms,
            source_context=source_context,
        )
        return {**data, "cached": False}

    data, hit = await cache.get_or_set(
        "explain_order",
        {
            "order_id": order_id,
            "model_id": model_key,
            "bundle_hash": active_bundle.bundle_hash,
            "feature_version": active_bundle.feature_version,
            "source_generation": source_context["cache_identity"],
        },
        ttl_seconds=86_400,
        loader=lambda: explain_single_order(
            db,
            order_id,
            settings.models_dir,
            bundle=active_bundle,
            max_time_ms=settings.mongo_max_time_ms,
            source_context=source_context,
        ),
    )
    return {**data, "cached": hit}


@router.get("/mapreduce/results", response_model=ArtifactStatusResponse,
            dependencies=[Depends(require_permission("research.read"))])
async def mapreduce_results(
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    source = await resolve_approved_source_context(
        db, "clean_orders", require_feature=True, require_repaired=True
    )
    source_lineage = {
        "source_run_id": source["run_id"],
        "source_data_version": source["data_version"],
        "source_manifest_sha256": source["source_manifest_sha256"],
        "source_scope": "RAW_DATASET",
        "source_stage_status": source["stage_status"],
        "source_approval_status": "APPROVED",
    }
    data, hit = await cache.get_or_set(
        "mapreduce_results_v2",
        {
            "source_generation": source["cache_identity"],
            "repair_run_id": source["repair_run_id"],
        },
        ttl_seconds=3_600,
        loader=lambda: fetch_mapreduce_overview(
            db,
            settings.ml_output_dir,
            max_time_ms=settings.mongo_max_time_ms,
            source_lineage=source_lineage,
            feature_run_id=source["feature_run_id"],
            repair_run_id=source["repair_run_id"],
        ),
    )
    return {**data, "cached": hit}


@router.post("/predict", response_model=PredictResponse,
             dependencies=[Depends(require_permission("research.run"))])
async def predict_endpoint(
    payload: PredictRequest,
    request: Request,
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
    bundle: ServingBundle | None = Depends(get_serving_bundle_dep),
) -> dict:
    active_bundle = bundle
    if active_bundle is None:
        active_bundle = await anyio.to_thread.run_sync(load_serving_bundle, settings.models_dir)
        if active_bundle is not None:
            request.app.state.serving_bundle = active_bundle

    bundle_variant = (
        str(active_bundle.metadata.get("variant", "")).strip().lower()
        if active_bundle is not None else "clean"
    )
    source_name = "orders" if bundle_variant == "raw" else "clean_orders"
    source_context = await resolve_approved_source_context(
        db, source_name, require_feature=True, require_repaired=True
    )
    if active_bundle is not None and not serving_bundle_matches_source(active_bundle, source_context):
        return _unavailable_prediction(
            "Mô hình chưa được gắn với source, feature và repair generation đang được duyệt."
        )

    if active_bundle is None:
        return _unavailable_prediction(
            "Chưa có model bundle phục vụ gắn với source Olist và feature generation đang được duyệt."
        )

    async def _compute() -> dict:
        return await anyio.to_thread.run_sync(
            predict_what_if,
            settings.models_dir,
            payload,
            active_bundle,
        )

    data, hit = await cache.get_or_set(
        "predict",
        {
            "model_id": active_bundle.model_id,
            "source_generation": source_context["cache_identity"],
            **payload.model_dump(),
        },
        ttl_seconds=3_600,
        loader=_compute,
    )
    return {**data, "cached": hit}
