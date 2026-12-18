"""Orders explorer, facets, streaming CSV export, and nested order detail."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import StreamingResponse
from pymongo.asynchronous.database import AsyncDatabase
import anyio

from app.cache import CacheService
from app.authz import require_permission
from app.config import Settings
from app.deps import get_cache_dep, get_db_dep, get_serving_bundle_dep, get_settings_dep
from app.db import resolve_approved_source_context, source_lineage_filter
from app.ml.predictor import ServingBundle, load_serving_bundle
from app.pseudonym import (
    decode_order_detail_reference,
    order_reference,
    pseudonym_key_id,
    validate_pseudonym_config,
)
from app.schemas.models import (
    OrderDetailResponse,
    OrdersFacetsResponse,
    OrdersListResponse,
)
from app.services.orders_service import (
    SORT_FIELDS,
    get_order_detail,
    get_orders_facets,
    list_orders,
    risk_model_options,
    risk_sort_context,
    stream_orders_csv,
)

router = APIRouter(prefix="/orders", tags=["orders"], dependencies=[Depends(require_permission("research.read"))])


def _order_detail_cache_params(order_id: str, source: str | None, bundle: ServingBundle | None) -> dict[str, str | None]:
    """Bind cached order detail to the exact serving-model lineage."""
    return {
        "order_id": order_id,
        "source": source,
        "model_id": bundle.model_id if bundle is not None else "none",
        "bundle_hash": bundle.bundle_hash if bundle is not None else "none",
        "feature_version": bundle.feature_version if bundle is not None else "none",
        "model_data_version": bundle.data_version if bundle is not None else "none",
    }


def _parse_scores(scores: str | None) -> list[int] | None:
    if not scores:
        return None
    out: list[int] = []
    for part in scores.split(","):
        cleaned = part.strip()
        if cleaned.isdigit():
            val = int(cleaned)
            if 1 <= val <= 5:
                out.append(val)
    return out or None


def _require_research_pseudonym_config(
    settings: Settings, data_version: str | None = None
) -> str:
    try:
        validate_pseudonym_config(
            settings.research_pseudonym_secret,
            settings.research_pseudonym_namespace,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=503,
            detail="Danh sách nghiên cứu chưa được cấu hình bảo vệ mã tham chiếu.",
        ) from exc
    return f"{settings.research_pseudonym_namespace}:{data_version or settings.data_version}"


def _reject_raw_order_id_search(q: str | None) -> None:
    if q and q.strip():
        raise HTTPException(
            status_code=400,
            detail="Tìm kiếm bằng mã đơn Olist gốc đã bị tắt; danh sách chỉ cung cấp mã tham chiếu giả danh.",
        )


@router.get("/facets", response_model=OrdersFacetsResponse)
async def orders_facets(
    source: str | None = Query(default="auto"),
    q: str | None = Query(default=None),
    delivery_status: str | None = Query(default=None, pattern="^(all|late|on_time|missing)$"),
    review_scores: str | None = Query(default=None),
    customer_state: str | None = Query(default=None),
    category: str | None = Query(default=None),
    payment_method: str | None = Query(default=None),
    multi_seller_only: bool = Query(default=False),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    min_distance: float | None = Query(default=None, ge=0),
    max_distance: float | None = Query(default=None, ge=0),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    _reject_raw_order_id_search(q)
    source_context = await resolve_approved_source_context(db, source)
    parsed_scores = _parse_scores(review_scores)
    params = {
        "source": source,
        "source_generation": source_context["cache_identity"],
        "q": q,
        "delivery_status": delivery_status,
        "review_scores": parsed_scores,
        "customer_state": customer_state,
        "category": category,
        "payment_method": payment_method,
        "multi_seller_only": multi_seller_only,
        "from": date_from,
        "to": date_to,
        "min_distance": min_distance,
        "max_distance": max_distance,
    }
    data, hit = await cache.get_or_set(
        "orders_facets",
        params,
        ttl_seconds=3_600,
        loader=lambda: get_orders_facets(
            db,
            source=source,
            max_time_ms=settings.mongo_max_time_ms,
            q=q,
            delivery_status=delivery_status,
            review_scores=parsed_scores,
            customer_state=customer_state,
            category=category,
            payment_method=payment_method,
            multi_seller_only=multi_seller_only,
            date_from=date_from,
            date_to=date_to,
            min_distance=min_distance,
            max_distance=max_distance,
        ),
    )
    return {**data, "cached": hit}


@router.get("/risk-models")
async def orders_risk_models(
    source: str | None = Query(default="auto"),
    db: AsyncDatabase = Depends(get_db_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    source_context = await resolve_approved_source_context(db, source)
    coll_name = source_context["feature_collection"]
    resolved_source = source_context["source"]
    models = await risk_model_options(
        db[coll_name],
        resolved_source,
        settings.mongo_max_time_ms,
        source_filter=source_lineage_filter(source_context, "feature"),
    )
    return {
        "source": resolved_source,
        "source_data_version": source_context["data_version"],
        "models": models,
    }


@router.get("/export", dependencies=[Depends(require_permission("research.export"))])
async def orders_export_csv(
    source: str | None = Query(default="auto"),
    q: str | None = Query(default=None),
    delivery_status: str | None = Query(default=None, pattern="^(all|late|on_time|missing)$"),
    review_scores: str | None = Query(default=None),
    customer_state: str | None = Query(default=None),
    category: str | None = Query(default=None),
    payment_method: str | None = Query(default=None),
    multi_seller_only: bool = Query(default=False),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    min_distance: float | None = Query(default=None, ge=0),
    max_distance: float | None = Query(default=None, ge=0),
    sort_by: str = Query(default="purchase_timestamp"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    risk_model_id: str | None = Query(default=None, min_length=1, max_length=120),
    risk_bundle_hash: str | None = Query(default=None, min_length=64, max_length=64),
    max_rows: int = Query(default=25_000, ge=1, le=100_000),
    db: AsyncDatabase = Depends(get_db_dep),
    settings: Settings = Depends(get_settings_dep),
) -> StreamingResponse:
    _reject_raw_order_id_search(q)
    source_context = await resolve_approved_source_context(db, source)
    if sort_by not in SORT_FIELDS:
        raise HTTPException(status_code=400, detail=f"Invalid sort_by: {sort_by}")
    coll_name = source_context["feature_collection"]
    resolved_source = source_context["source"]
    if sort_by == "risk_score":
        if sort_dir != "desc":
            raise HTTPException(status_code=400, detail="Risk score only supports descending order.")
        try:
            _, risk_model_id, _, _, _, risk_bundle_hash, _, _ = await risk_sort_context(
                db[coll_name], resolved_source, risk_model_id, risk_bundle_hash,
                settings.mongo_max_time_ms,
                source_filter=source_lineage_filter(source_context, "feature"),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    parsed_scores = _parse_scores(review_scores)
    stream = stream_orders_csv(
        db,
        source=source,
        sort_by=sort_by,
        sort_dir=sort_dir,
        risk_model_id=risk_model_id,
        risk_bundle_hash=risk_bundle_hash,
        max_rows=max_rows,
        max_time_ms=settings.mongo_max_time_ms,
        q=q,
        delivery_status=delivery_status,
        review_scores=parsed_scores,
        customer_state=customer_state,
        category=category,
        payment_method=payment_method,
        multi_seller_only=multi_seller_only,
        date_from=date_from,
        date_to=date_to,
        min_distance=min_distance,
        max_distance=max_distance,
    )
    return StreamingResponse(
        stream,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="olist_orders_export.csv"'},
    )


@router.get("", response_model=OrdersListResponse)
async def orders_list(
    source: str | None = Query(default="auto"),
    q: str | None = Query(default=None),
    delivery_status: str | None = Query(default=None, pattern="^(all|late|on_time|missing)$"),
    review_scores: str | None = Query(default=None),
    customer_state: str | None = Query(default=None),
    category: str | None = Query(default=None),
    payment_method: str | None = Query(default=None),
    multi_seller_only: bool = Query(default=False),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    min_distance: float | None = Query(default=None, ge=0),
    max_distance: float | None = Query(default=None, ge=0),
    sort_by: str = Query(default="purchase_timestamp"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    risk_model_id: str | None = Query(default=None, min_length=1, max_length=120),
    risk_bundle_hash: str | None = Query(default=None, min_length=64, max_length=64),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    page: int | None = Query(default=None, ge=1, le=2_147_483_647),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    _reject_raw_order_id_search(q)
    source_context = await resolve_approved_source_context(db, source)
    pseudonym_namespace = _require_research_pseudonym_config(
        settings, source_context["data_version"]
    )
    if sort_by not in SORT_FIELDS:
        raise HTTPException(status_code=400, detail=f"Invalid sort_by: {sort_by}")
    if page is not None and cursor:
        raise HTTPException(status_code=400, detail="Choose either page or cursor.")
    risk_lineage_key = None
    if sort_by == "risk_score":
        if sort_dir != "desc":
            raise HTTPException(status_code=400, detail="Risk score only supports descending order.")
        coll_name = source_context["feature_collection"]
        resolved_source = source_context["source"]
        try:
            (
                _,
                risk_model_id,
                target,
                population_label,
                evidence,
                bundle_hash,
                feature_version,
                risk_data_version,
            ) = await risk_sort_context(
                db[coll_name], resolved_source, risk_model_id, risk_bundle_hash,
                settings.mongo_max_time_ms,
                source_filter=source_lineage_filter(source_context, "feature"),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        risk_lineage_key = {
            "model_id": risk_model_id,
            "target": target,
            "population_label": population_label,
            "evidence": evidence,
            "bundle_hash": bundle_hash,
            "feature_version": feature_version,
            "risk_data_version": risk_data_version,
            "source_data_version": source_context["data_version"],
        }
        risk_bundle_hash = bundle_hash
    parsed_scores = _parse_scores(review_scores)
    params = {
        "source": source,
        "source_generation": source_context["cache_identity"],
        "q": q,
        "delivery_status": delivery_status,
        "review_scores": parsed_scores,
        "customer_state": customer_state,
        "category": category,
        "payment_method": payment_method,
        "multi_seller_only": multi_seller_only,
        "from": date_from,
        "to": date_to,
        "min_distance": min_distance,
        "max_distance": max_distance,
        "sort_by": sort_by,
        "sort_dir": sort_dir,
        "risk_model_id": risk_model_id,
        "risk_bundle_hash": risk_bundle_hash,
        "risk_lineage": risk_lineage_key,
        "source_data_version": source_context["data_version"],
        "pseudonym_namespace": pseudonym_namespace,
        "pseudonym_key_id": pseudonym_key_id(settings.research_pseudonym_secret),
        "order_detail_reference_version": 1,
        "cursor": cursor,
        "limit": limit,
        "page": page,
    }
    try:
        data, hit = await cache.get_or_set(
            "orders_list",
            params,
            ttl_seconds=600,
            loader=lambda: list_orders(
                db,
                source=source,
                limit=limit,
                sort_by=sort_by,
                sort_dir=sort_dir,
                cursor_token=cursor,
                page_number=page,
                risk_model_id=risk_model_id,
                risk_bundle_hash=risk_bundle_hash,
                source_data_version=source_context["data_version"],
                pseudonym_secret=settings.research_pseudonym_secret,
                pseudonym_namespace=pseudonym_namespace,
                detail_reference_key_namespace=settings.research_pseudonym_namespace,
                max_time_ms=settings.mongo_max_time_ms,
                q=q,
                delivery_status=delivery_status,
                review_scores=parsed_scores,
                customer_state=customer_state,
                category=category,
                payment_method=payment_method,
                multi_seller_only=multi_seller_only,
                date_from=date_from,
                date_to=date_to,
                min_distance=min_distance,
                max_distance=max_distance,
            ),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {**data, "cached": hit}


@router.get("/{order_id}", response_model=OrderDetailResponse,
            dependencies=[Depends(require_permission("research.order_detail"))])
async def order_detail(
    order_id: str,
    request: Request,
    source: str | None = Query(default="auto"),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
    bundle: ServingBundle | None = Depends(get_serving_bundle_dep),
) -> dict:
    source_context = await resolve_approved_source_context(db, source)
    active_bundle = bundle
    if active_bundle is None:
        active_bundle = await anyio.to_thread.run_sync(load_serving_bundle, settings.models_dir)
        if active_bundle is not None:
            request.app.state.serving_bundle = active_bundle

    data, hit = await cache.get_or_set(
        "order_detail",
        {
            **_order_detail_cache_params(order_id, source, active_bundle),
            "source_generation": source_context["cache_identity"],
        },
        ttl_seconds=3_600,
        loader=lambda: get_order_detail(
            db,
            order_id=order_id,
            source=source,
            max_time_ms=settings.mongo_max_time_ms,
            serving_bundle=active_bundle,
        ),
    )
    if data is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    pseudonym_namespace = _require_research_pseudonym_config(
        settings, source_context["data_version"]
    )
    return {
        **data,
        "order_id": order_reference(
            order_id,
            source=source_context["source"],
            namespace=pseudonym_namespace,
            secret=settings.research_pseudonym_secret,
        ),
        "cached": hit,
    }


@router.get("/by-reference/{detail_ref}", response_model=OrderDetailResponse,
            dependencies=[Depends(require_permission("research.order_detail"))])
async def order_detail_by_reference(
    request: Request,
    detail_ref: str = Path(min_length=80, max_length=512),
    db: AsyncDatabase = Depends(get_db_dep),
    cache: CacheService = Depends(get_cache_dep),
    settings: Settings = Depends(get_settings_dep),
    bundle: ServingBundle | None = Depends(get_serving_bundle_dep),
) -> dict:
    try:
        reference = decode_order_detail_reference(
            detail_ref,
            key_namespace=settings.research_pseudonym_namespace,
            secret=settings.research_pseudonym_secret,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Order detail reference is invalid or expired.") from exc

    expected_namespace = _require_research_pseudonym_config(settings, reference["data_version"])
    if reference["namespace"] != expected_namespace:
        raise HTTPException(status_code=404, detail="Order detail reference is invalid or expired.")

    source_context = await resolve_approved_source_context(db, reference["source"])
    if source_context["data_version"] != reference["data_version"]:
        raise HTTPException(status_code=404, detail="Order detail reference is invalid or expired.")

    active_bundle = bundle
    if active_bundle is None:
        active_bundle = await anyio.to_thread.run_sync(load_serving_bundle, settings.models_dir)
        if active_bundle is not None:
            request.app.state.serving_bundle = active_bundle

    order_id = reference["order_id"]
    data, hit = await cache.get_or_set(
        "order_detail",
        {
            **_order_detail_cache_params(order_id, reference["source"], active_bundle),
            "source_generation": source_context["cache_identity"],
        },
        ttl_seconds=3_600,
        loader=lambda: get_order_detail(
            db,
            order_id=order_id,
            source=reference["source"],
            max_time_ms=settings.mongo_max_time_ms,
            serving_bundle=active_bundle,
        ),
    )
    if data is None:
        raise HTTPException(status_code=404, detail="Order detail reference is invalid or expired.")
    return {
        **data,
        "order_id": order_reference(
            reference["order_id"],
            source=reference["source"],
            namespace=expected_namespace,
            secret=settings.research_pseudonym_secret,
        ),
        "cached": hit,
    }
