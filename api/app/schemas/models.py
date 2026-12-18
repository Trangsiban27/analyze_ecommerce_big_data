"""Pydantic schemas for Olist analytics, source review and Commerce APIs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    mongodb: str
    mongo_authenticated: bool = False
    mongo_read_only_principal: bool = False
    redis: str
    cache_mode: str = "redis"
    data_version: str
    read_only: bool = False


class CacheStatsResponse(BaseModel):
    redis_connected: bool
    mode: str = "redis"
    data_version: str
    totals: dict[str, int]
    hit_rate: float
    by_namespace: dict[str, dict[str, int]]


class SourceManifestReviewRequest(BaseModel):
    expected_source_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reason: str = Field(min_length=10, max_length=500)


class OverviewKPIResponse(BaseModel):
    source: str
    feature_collection: str
    data_version: str
    source_generation: str
    order_count: int
    delivered_count: int
    revenue: float
    late_percentage: float | None = None
    late_orders: int
    eligible_orders: int
    average_score: float | None = None
    low_rating_rate_pct: float | None = None
    low_rating_count: int
    review_count: int
    average_distance_km: float | None = None
    distance_order_count: int
    multi_seller_orders: int
    multi_seller_pct: float | None = None
    cached: bool = False


class TimeseriesPoint(BaseModel):
    period: str
    order_count: int
    revenue: float
    late_rate_pct: float | None = None
    low_rating_rate_pct: float | None = None
    average_score: float | None = None


class TimeseriesResponse(BaseModel):
    source: str
    granularity: str
    source_generation: str
    points: list[TimeseriesPoint]
    cached: bool = False


class SparkSQLTimingItem(BaseModel):
    query_name: str
    target_collection: str
    purpose: str
    source_collection: str
    source_rows: int
    source_read_ms: float | None = None
    result_rows: int
    execution_ms: float
    write_ms: float | None = None
    total_ms: float | None = None
    executed_at: str | None = None


class SparkSQLQueryResult(BaseModel):
    name: str
    collection: str
    purpose: str
    rows: list[dict[str, Any]]
    timing: SparkSQLTimingItem | None = None
    suppressed_rows: int = 0
    cell_suppression_floor: int | None = None


class SparkSQLBundleResponse(BaseModel):
    source: str
    available_sources: list[str]
    queries: list[SparkSQLQueryResult]
    timings: list[SparkSQLTimingItem]
    artifact_id: str | None = None
    source_run_id: str | None = None
    data_version: str | None = None
    source_generation: str | None = None
    cached: bool = False


class OrderListItem(BaseModel):
    order_ref: str
    detail_ref: str | None = None
    source_collection: str | None = None
    order_status: str | None = None
    customer_state: str | None = None
    purchase_timestamp: str | None = None
    item_count: int = 0
    seller_count: int = 0
    total_price: float = 0.0
    total_freight: float = 0.0
    max_distance_km: float | None = None
    most_expensive_item_category: str | None = None
    same_state_flag: int | None = None
    est_days: float | None = None
    delivery_days: float | None = None
    delay_days: int | None = None
    is_late: int | None = None
    review_score: int | None = None
    low_score_m0: int | None = None
    low_score_m1: int | None = None
    main_payment_method: str | None = None
    max_installments: int | None = None
    risk_score: float | None = None
    risk_model_id: str | None = None
    risk_bundle_hash: str | None = None
    risk_feature_version: str | None = None
    risk_data_version: str | None = None
    risk_target: str | None = None
    risk_population_label: str | None = None
    risk_evidence: str | None = None
    alert: bool | None = None


class OrdersListResponse(BaseModel):
    source: str
    collection: str
    limit: int
    sort_by: str
    sort_dir: str
    risk_model_id: str | None = None
    risk_bundle_hash: str | None = None
    risk_feature_version: str | None = None
    risk_data_version: str | None = None
    risk_source_data_version: str | None = None
    risk_target: str | None = None
    risk_population_label: str | None = None
    risk_evidence: str | None = None
    risk_scored_matching: int | None = None
    next_cursor: str | None = None
    has_more: bool
    total_matching: int | None = None
    total_is_estimate: bool = False
    items: list[OrderListItem]
    cached: bool = False


class FacetBucket(BaseModel):
    value: str
    count: int


class OrdersFacetsResponse(BaseModel):
    source: str
    customer_states: list[FacetBucket]
    categories: list[FacetBucket]
    payment_methods: list[FacetBucket]
    delivery_statuses: list[FacetBucket]
    review_scores: list[FacetBucket]
    cached: bool = False


class OrderDetailResponse(BaseModel):
    order_id: str
    source_collection: str
    order_status: str | None = None
    customer: dict[str, Any] | None = None
    items: list[dict[str, Any]] = Field(default_factory=list)
    payments: list[dict[str, Any]] = Field(default_factory=list)
    reviews: list[dict[str, Any]] = Field(default_factory=list)
    timestamps: dict[str, Any] = Field(default_factory=dict)
    features: dict[str, Any] | None = None
    prediction: dict[str, Any] | None = None
    shap_explanation: dict[str, Any] | None = None
    cached: bool = False


class SellerSummaryItem(BaseModel):
    seller_id: str
    seller_state: str | None = None
    seller_city: str | None = None
    order_count: int
    item_count: int
    gross_revenue: float
    avg_review_score: float | None = None
    low_rating_rate_pct: float | None = None
    late_rate_pct: float | None = None
    avg_delivery_days: float | None = None


class SellersListResponse(BaseModel):
    source: str
    total_sellers: int
    min_orders: int
    sort_by: str
    next_cursor: str | None = None
    has_more: bool
    items: list[SellerSummaryItem]
    cached: bool = False


class SellerDetailResponse(BaseModel):
    summary: SellerSummaryItem
    top_categories: list[dict[str, Any]]
    cached: bool = False


class GeoStateSummary(BaseModel):
    state: str
    zip_count: int
    lat: float | None = None
    lng: float | None = None
    order_count: int = 0
    late_rate_pct: float | None = None
    low_rating_rate_pct: float | None = None
    avg_delivery_days: float | None = None
    avg_freight: float | None = None


class RouteMatrixItem(BaseModel):
    seller_state: str
    customer_state: str
    order_count: int
    avg_delivery_days: float | None = None
    late_rate_pct: float | None = None
    low_rating_rate_pct: float | None = None


class GeoOverviewResponse(BaseModel):
    source: str
    states: list[GeoStateSummary]
    routes: list[RouteMatrixItem]
    cached: bool = False


class GeoGridCell(BaseModel):
    lat_bin: float
    lng_bin: float
    lat_center: float
    lng_center: float
    dominant_state: str | None = None
    order_count: int
    total_price: float = 0.0
    total_revenue: float = 0.0
    avg_review_score: float | None = None
    low_rating_rate_pct: float | None = None
    late_rate_pct: float | None = None
    avg_delivery_days: float | None = None


class GeoGridResponse(BaseModel):
    source: str
    total_cells: int
    cells: list[GeoGridCell]
    cached: bool = False


class ProfileCheckItem(BaseModel):
    generated_at: str | None = None
    table: str
    check_type: str
    metric: str
    description: str
    column: str | None = None
    value: float | None = None
    denominator: float | None = None
    percentage: float | None = None
    status: str
    details: str | None = None


class QualityProfileResponse(BaseModel):
    report_path: str
    available: bool
    provenance_status: Literal["LEGACY_UNVERIFIED"] = "LEGACY_UNVERIFIED"
    summary_counts: dict[str, int]
    checks: list[ProfileCheckItem]
    cached: bool = False


class QualityRepairLogResponse(BaseModel):
    available: bool
    rules: list[dict[str, Any]]
    cached: bool = False


class MongoSchemaField(BaseModel):
    field: str
    bson_type: str


class MongoCollectionStat(BaseModel):
    collection: str
    document_count: int


class MongoIndexInfo(BaseModel):
    collection: str
    index: str
    keys: str
    unique: bool


class MongoOverviewResponse(BaseModel):
    database: str
    sample_order: dict[str, Any] | None = None
    inferred_schema: list[MongoSchemaField]
    collections: list[MongoCollectionStat]
    indexes: list[MongoIndexInfo]
    cached: bool = False


class ArtifactStatusResponse(BaseModel):
    module: str
    available: bool
    message: str
    items: list[dict[str, Any]] = Field(default_factory=list)
    cached: bool = False


class V6ResearchCollectionResponse(ArtifactStatusResponse):
    snapshot_id: str | None = None
    page_size: int | None = None
    next_after_order_id: str | None = None


class PredictRequest(BaseModel):
    item_count: int = Field(default=1, ge=1, le=50)
    seller_count: int = Field(default=1, ge=1, le=20)
    total_price: float = Field(default=100.0, ge=0.0)
    total_freight: float = Field(default=18.0, ge=0.0)
    max_distance_km: float = Field(default=435.0, ge=0.0)
    est_days: float = Field(default=12.0, ge=1.0, le=120.0)
    same_state_flag: int | None = Field(default=None, ge=0, le=1)
    customer_state: str = Field(default="SP", min_length=2, max_length=2)
    seller_state: str = Field(default="SP", min_length=2, max_length=2)
    category: str = Field(default="bed_bath_table")
    main_payment_method: str = Field(default="credit_card")
    max_installments: int = Field(default=1, ge=1, le=24)


class PredictResponse(BaseModel):
    model_loaded: bool
    model_id: str | None = None
    bundle_hash: str | None = None
    feature_version: str | None = None
    data_version: str | None = None
    model_family: str | None = None
    risk_score: float | None = None
    raw_risk_score: float | None = None
    alert: bool | None = None
    threshold: float | None = None
    brier_score: float | None = None
    calibration_note: str | None = None
    base_value: float | None = None
    raw_output: float | None = None
    shap_space: str | None = None
    cached: bool = False
    message: str
    shap_contributions: list[dict[str, Any]] = Field(default_factory=list)


class SparkHistoryServerInfo(BaseModel):
    reachable: bool
    url: str
    app_count: int | None = None
    source_mode: str


class SparkStageItem(BaseModel):
    stage_id: int
    attempt_id: int = 0
    name: str
    status: str
    num_tasks: int = 0
    tasks_completed: int = 0
    tasks_succeeded: int = 0
    tasks_failed: int = 0
    submission_time_ms: int | None = None
    completion_time_ms: int | None = None
    duration_ms: int | None = None
    executor_run_time_ms: int = 0
    input_bytes: int = 0
    input_records: int = 0
    output_bytes: int = 0
    output_records: int = 0
    shuffle_read_bytes: int = 0
    shuffle_read_records: int = 0
    shuffle_write_bytes: int = 0
    shuffle_write_records: int = 0
    memory_spilled_bytes: int = 0
    disk_spilled_bytes: int = 0


class SparkJobItem(BaseModel):
    job_id: int
    status: str
    submission_time_ms: int | None = None
    completion_time_ms: int | None = None
    duration_ms: int | None = None
    num_stages: int = 0
    stage_ids: list[int] = Field(default_factory=list)
    num_tasks: int = 0


class SparkSQLExecutionItem(BaseModel):
    execution_id: int
    description: str
    start_time_ms: int | None = None
    end_time_ms: int | None = None
    duration_ms: int | None = None
    operators: list[str] = Field(default_factory=list)


class SparkApplicationSummary(BaseModel):
    app_id: str
    app_name: str
    spark_version: str | None = None
    status: str
    start_time_ms: int | None = None
    end_time_ms: int | None = None
    duration_ms: int | None = None
    job_count: int = 0
    stage_count: int = 0
    sql_count: int = 0
    task_count: int = 0
    input_bytes: int = 0
    output_bytes: int = 0
    shuffle_read_bytes: int = 0
    shuffle_write_bytes: int = 0
    history_ui_url: str


class SparkApplicationDetail(SparkApplicationSummary):
    jobs: list[SparkJobItem] = Field(default_factory=list)
    stages: list[SparkStageItem] = Field(default_factory=list)
    sql_executions: list[SparkSQLExecutionItem] = Field(default_factory=list)
    spark_properties: dict[str, str] = Field(default_factory=dict)


class SparkHistoryOverviewSummary(BaseModel):
    app_count: int = 0
    completed_count: int = 0
    in_progress_count: int = 0
    total_jobs: int = 0
    total_stages: int = 0
    total_sql_executions: int = 0
    total_input_bytes: int = 0
    total_shuffle_bytes: int = 0


class SparkHistoryListResponse(BaseModel):
    available: bool
    provenance_status: Literal["OPERATIONAL_UNSCOPED"]
    history_server: SparkHistoryServerInfo
    summary: SparkHistoryOverviewSummary
    applications: list[SparkApplicationSummary] = Field(default_factory=list)
    latest_detail: SparkApplicationDetail | None = None
    cached: bool = False


class SparkHistoryDetailResponse(BaseModel):
    provenance_status: Literal["OPERATIONAL_UNSCOPED"]
    history_server: SparkHistoryServerInfo
    application: SparkApplicationDetail
    cached: bool = False


AuthRole = Literal["USER", "STAFF", "ADMIN", "RESEARCHER"]
PortalTarget = Literal["shop", "admin"]
AccountStatus = Literal["ACTIVE", "BLOCKED"]


class AuthUser(BaseModel):
    sub: str
    email: str
    name: str
    role: AuthRole
    roles: list[AuthRole] = Field(default_factory=list)
    account_status: AccountStatus = "ACTIVE"
    customer_state: str | None = None


class AuthLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    portal: PortalTarget = "shop"
    remember: bool = False


class AuthOidcRequest(BaseModel):
    portal: PortalTarget = "shop"
    hint_email: str | None = Field(default=None, max_length=254)
    remember: bool = False


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    portal: PortalTarget
    redirect_to: str
    user: AuthUser
    correlation_id: str


class AuthSessionResponse(BaseModel):
    user: AuthUser
    correlation_id: str


class AuthLogoutResponse(BaseModel):
    ok: bool = True
    correlation_id: str

