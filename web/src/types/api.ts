export interface HealthResponse {
  status: string;
  mongodb: string;
  redis: string
  cache_mode?: string
  data_version: string
  read_only: boolean
}

export interface SourceManifestCandidate {
  run_id: string | null
  data_version: string | null
  scope: string | null
  stage_status: string | null
  status: string | null
  approval_status: string | null
  source_manifest_sha256: string | null
  output_collection_counts: Record<string, number> | null
  repair_output_collection_counts: Record<string, number> | null
  repair_run_id: string | null
  repair_code_sha256: string | null
  reviewable: boolean
  integrity_error: string | null
  attempt: {
    action: 'APPROVE' | 'REVOKE'
    reason: string
    started_at: string
    can_resume: boolean
  } | null
}

export interface SourceManifestCurrentResponse {
  available: boolean
  candidate: SourceManifestCandidate | null
  message: string | null
}

export interface SourceManifestAuditItem {
  event_type: string
  action: 'APPROVE' | 'REVOKE'
  run_id: string
  data_version: string
  source_manifest_sha256: string
  repair_run_id?: string | null
  repair_code_sha256?: string | null
  repair_output_collection_counts?: Record<string, number> | null
  scope: string
  stage_status: string
  previous_approval_status: string
  target_approval_status: string
  registry_status_when_decision_recorded: string
  actor_id: string
  actor_roles: string[]
  reason: string
  occurred_at: string
  correlation_id: string
}

export interface SourceManifestAuditResponse {
  items: SourceManifestAuditItem[]
}

export interface CacheStatsResponse {
  redis_connected: boolean
  mode?: string
  data_version: string
  totals: Record<string, number>;
  hit_rate: number;
  by_namespace: Record<string, Record<string, number>>;
}

export interface OverviewKPIResponse {
  source: string;
  feature_collection: string;
  data_version: string;
  source_generation: string;
  order_count: number;
  delivered_count: number;
  revenue: number;
  late_percentage: number | null;
  late_orders: number;
  eligible_orders: number;
  average_score: number | null;
  low_rating_rate_pct: number | null;
  low_rating_count: number;
  review_count: number;
  average_distance_km: number | null;
  distance_order_count: number;
  multi_seller_orders: number;
  multi_seller_pct: number | null;
  cached: boolean;
}

export interface TimeseriesPoint {
  period: string;
  order_count: number;
  revenue: number;
  late_rate_pct: number | null;
  low_rating_rate_pct: number | null;
  average_score: number | null;
}

export interface TimeseriesResponse {
  source: string;
  granularity: string;
  source_generation: string;
  points: TimeseriesPoint[];
  cached: boolean;
}

export interface SparkSQLTimingItem {
  query_name: string;
  target_collection: string;
  purpose: string;
  source_collection: string;
  source_rows: number;
  source_read_ms: number | null;
  result_rows: number;
  execution_ms: number;
  write_ms: number | null;
  total_ms: number | null;
  executed_at: string | null;
}

export interface SparkSQLQueryResult {
  name: string;
  collection: string;
  purpose: string;
  rows: Array<Record<string, unknown>>;
  timing: SparkSQLTimingItem | null;
  suppressed_rows?: number;
  cell_suppression_floor?: number | null;
}

export interface SparkSQLBundleResponse {
  source: string;
  available_sources: string[];
  queries: SparkSQLQueryResult[];
  timings: SparkSQLTimingItem[];
  artifact_id?: string | null;
  source_run_id?: string | null;
  data_version?: string | null;
  source_generation?: string | null;
  cached: boolean;
}

export interface OrderListItem {
  order_ref: string;
  detail_ref?: string | null;
  source_collection: string | null;
  order_status: string | null;
  customer_state: string | null;
  purchase_timestamp: string | null;
  item_count: number;
  seller_count: number;
  total_price: number;
  total_freight: number;
  max_distance_km: number | null;
  most_expensive_item_category: string | null;
  same_state_flag: number | null;
  est_days: number | null;
  delivery_days: number | null;
  delay_days: number | null;
  is_late: number | null;
  review_score: number | null;
  low_score_m0: number | null;
  low_score_m1: number | null;
  main_payment_method: string | null;
  max_installments: number | null;
  risk_score: number | null;
  risk_model_id: string | null;
  risk_bundle_hash: string | null;
  risk_feature_version: string | null;
  risk_data_version: string | null;
  risk_target: string | null;
  risk_population_label: string | null;
  risk_evidence: string | null;
  alert?: boolean | null;
}

export interface OrdersListResponse {
  source: string;
  collection: string;
  limit: number;
  sort_by: string;
  sort_dir: 'asc' | 'desc';
  risk_model_id: string | null;
  risk_bundle_hash: string | null;
  risk_feature_version: string | null;
  risk_data_version: string | null;
  risk_source_data_version: string | null;
  risk_target: string | null;
  risk_population_label: string | null;
  risk_evidence: string | null;
  risk_scored_matching: number | null;
  next_cursor: string | null;
  has_more: boolean;
  total_matching: number | null;
  total_is_estimate: boolean;
  items: OrderListItem[];
  cached: boolean;
}

export interface OrderRiskModelOption {
  model_id: string;
  bundle_hash: string | null;
  feature_version: string | null;
  data_version: string | null;
  target: string | null;
  population_label: string | null;
  evidence: string | null;
  scored_count: number;
  selectable: boolean;
}

export interface OrderRiskModelsResponse {
  source: string;
  source_data_version: string;
  models: OrderRiskModelOption[];
}

export interface FacetBucket {
  value: string;
  count: number;
}

export interface OrdersFacetsResponse {
  source: string;
  customer_states: FacetBucket[];
  categories: FacetBucket[];
  payment_methods: FacetBucket[];
  delivery_statuses: FacetBucket[];
  review_scores: FacetBucket[];
  cached: boolean;
}

export interface OrderDetailResponse {
  order_id: string;
  source_collection: string;
  order_status: string | null;
  customer: Record<string, unknown> | null;
  items: Array<Record<string, unknown>>;
  payments: Array<Record<string, unknown>>;
  reviews: Array<Record<string, unknown>>;
  timestamps: Record<string, string | null>;
  features: Record<string, unknown> | null;
  prediction: Record<string, unknown> | null;
  shap_explanation: Record<string, unknown> | null;
  cached: boolean;
}

export interface SellerSummaryItem {
  seller_id: string;
  seller_state: string | null;
  seller_city: string | null;
  order_count: number;
  item_count: number;
  gross_revenue: number;
  avg_review_score: number | null;
  low_rating_rate_pct: number | null;
  late_rate_pct: number | null;
  avg_delivery_days: number | null;
}

export interface SellersListResponse {
  source: string;
  total_sellers: number;
  min_orders: number;
  sort_by: string;
  next_cursor: string | null;
  has_more: boolean;
  items: SellerSummaryItem[];
  cached: boolean;
}

export interface SellerDetailResponse {
  summary: SellerSummaryItem;
  top_categories: Array<{ category: string; product_count: number }>;
  cached: boolean;
}

export interface GeoStateSummary {
  state: string;
  zip_count: number;
  lat: number | null;
  lng: number | null;
  order_count: number;
  late_rate_pct: number | null;
  low_rating_rate_pct: number | null;
  avg_delivery_days: number | null;
  avg_freight: number | null;
}

export interface RouteMatrixItem {
  seller_state: string;
  customer_state: string;
  order_count: number;
  avg_delivery_days: number | null;
  late_rate_pct: number | null;
  low_rating_rate_pct: number | null;
}

export interface GeoOverviewResponse {
  source: string;
  states: GeoStateSummary[];
  routes: RouteMatrixItem[];
  cached: boolean;
}

export interface GeoGridCell {
  lat_bin: number;
  lng_bin: number;
  lat_center: number;
  lng_center: number;
  dominant_state: string | null;
  order_count: number;
  total_price: number;
  total_revenue: number;
  avg_review_score: number | null;
  low_rating_rate_pct: number | null;
  late_rate_pct: number | null;
  avg_delivery_days: number | null;
}

export interface GeoGridResponse {
  source: string;
  total_cells: number;
  cells: GeoGridCell[];
  cached: boolean;
}

export interface ProfileCheckItem {
  generated_at: string | null;
  table: string;
  check_type: string;
  metric: string;
  description: string;
  column: string | null;
  value: number | null;
  denominator: number | null;
  percentage: number | null;
  status: string;
  details: string | null;
}

export interface QualityProfileResponse {
  report_path: string;
  available: boolean;
  provenance_status: 'LEGACY_UNVERIFIED';
  summary_counts: Record<string, number>;
  checks: ProfileCheckItem[];
  cached: boolean;
}

export interface QualityRepairLogResponse {
  available: boolean;
  rules: Array<Record<string, unknown>>;
  cached: boolean;
}

export interface MongoOverviewResponse {
  database: string;
  sample_order: Record<string, unknown> | null;
  inferred_schema: Array<{ field: string; bson_type: string }>;
  collections: Array<{ collection: string; document_count: number }>;
  indexes: Array<{
    collection: string;
    index: string;
    keys: string;
    unique: boolean;
  }>;
  cached: boolean;
}

export interface ArtifactStatusResponse {
  module: string;
  available: boolean;
  message: string;
  items: Array<Record<string, unknown>>;
  cached: boolean;
}

export interface V6ResearchMetric {
  model: string;
  model_id: string | null;
  n_test: number | null;
  n_positive: number | null;
  prevalence: number | null;
  ap_calibrated: number | null;
  roc_auc: number | null;
  precision_at_5pct: number | null;
  recall_at_5pct: number | null;
  top_k_count: number | null;
  brier_calibrated: number | null;
  threshold: number | null;
  precision_low: number | null;
  recall_low: number | null;
  confusion_matrix: {
    true_positive: number | null;
    false_positive: number | null;
    false_negative: number | null;
    true_negative: number | null;
  };
}

export interface V6ResearchDashboardItem {
  kind: 'v6_research_dashboard';
  run_id: string;
  e8_evaluation_run_id: string;
  evaluation_status: string;
  analysis_scope: string;
  formal_protocol_lock_status: string;
  test_independence_status: string;
  input_hashes_verified: boolean;
  evaluation_protocol_sha256: string;
  bundle_sha256: string;
  h_primary_days: number;
  split: string;
  dataset_slice: string;
  observation_end: string;
  label_policy: string;
  population: string;
  created_on: string | null;
  e1_run_timestamp: string | null;
  e8_generated_at_utc: string | null;
  sample: Record<string, unknown>;
  metrics: V6ResearchMetric[];
  paired_ci: Array<Record<string, unknown>>;
  r_associations: Array<Record<string, unknown>>;
  r_spearman: Array<Record<string, unknown>>;
  missing_r_artifacts: string[];
  artifact_paths: string[];
  spark_feature_bridge?: {
    status: string;
    source_run_id: string;
    source_data_version: string;
    source_manifest_sha256: string;
    repair_run_id: string;
    feature_run_id: string;
    feature_artifact_sha256: string;
    xgb_bundle_sha256: string;
    xgboost_raw_score_max_abs_difference: number;
    xgboost_calibrated_score_max_abs_difference: number;
    xgboost_rows_compared: number;
    frozen_xgboost_replay_passed: boolean;
    evaluation_run_id: string;
    n_labeled: number;
    n_clusters: number;
    r_output_matches_e8_reference: boolean;
    artifact_paths: string[];
  } | null;
}

export interface V6ResearchResponse {
  module: string;
  available: boolean;
  message: string;
  items: V6ResearchDashboardItem[];
  cached: boolean;
}

export interface ShapContributionItem {
  feature: string;
  label?: string;
  display_value?: unknown;
  shap_value: number;
  abs_shap?: number;
  direction?: 'increase_risk' | 'decrease_risk' | string;
}

export interface PredictRequest {
  item_count: number;
  seller_count: number;
  total_price: number;
  total_freight: number;
  max_distance_km: number;
  est_days: number;
  same_state_flag?: number | null;
  customer_state: string;
  seller_state: string;
  category: string;
  main_payment_method: string;
  max_installments: number;
}

export interface PredictResponse {
  model_loaded: boolean;
  model_id?: string | null;
  bundle_hash?: string | null;
  data_version?: string | null;
  model_family?: string | null;
  risk_score: number | null;
  raw_risk_score?: number | null;
  alert: boolean | null;
  threshold: number | null;
  brier_score?: number | null;
  calibration_note?: string | null;
  base_value?: number | null;
  raw_output?: number | null;
  shap_space?: string | null;
  cached?: boolean;
  message: string;
  shap_contributions: ShapContributionItem[];
}

export interface SparkHistoryServerInfo {
  reachable: boolean;
  url: string;
  app_count: number | null;
  source_mode: string;
}

export interface SparkStageItem {
  stage_id: number;
  attempt_id: number;
  name: string;
  status: string;
  num_tasks: number;
  tasks_completed: number;
  tasks_succeeded: number;
  tasks_failed: number;
  submission_time_ms: number | null;
  completion_time_ms: number | null;
  duration_ms: number | null;
  executor_run_time_ms: number;
  input_bytes: number;
  input_records: number;
  output_bytes: number;
  output_records: number;
  shuffle_read_bytes: number;
  shuffle_read_records: number;
  shuffle_write_bytes: number;
  shuffle_write_records: number;
  memory_spilled_bytes: number;
  disk_spilled_bytes: number;
}

export interface SparkJobItem {
  job_id: number;
  status: string;
  submission_time_ms: number | null;
  completion_time_ms: number | null;
  duration_ms: number | null;
  num_stages: number;
  stage_ids: number[];
  num_tasks: number;
}

export interface SparkSQLExecutionItem {
  execution_id: number;
  description: string;
  start_time_ms: number | null;
  end_time_ms: number | null;
  duration_ms: number | null;
  operators: string[];
}

export interface SparkApplicationSummary {
  app_id: string;
  app_name: string;
  spark_version: string | null;
  status: string;
  start_time_ms: number | null;
  end_time_ms: number | null;
  duration_ms: number | null;
  job_count: number;
  stage_count: number;
  sql_count: number;
  task_count: number;
  input_bytes: number;
  output_bytes: number;
  shuffle_read_bytes: number;
  shuffle_write_bytes: number;
  history_ui_url: string;
}

export interface SparkApplicationDetail extends SparkApplicationSummary {
  jobs: SparkJobItem[];
  stages: SparkStageItem[];
  sql_executions: SparkSQLExecutionItem[];
  spark_properties: Record<string, string>;
}

export interface SparkHistoryOverviewSummary {
  app_count: number;
  completed_count: number;
  in_progress_count: number;
  total_jobs: number;
  total_stages: number;
  total_sql_executions: number;
  total_input_bytes: number;
  total_shuffle_bytes: number;
}

export interface SparkHistoryListResponse {
  available: boolean;
  provenance_status: 'OPERATIONAL_UNSCOPED';
  history_server: SparkHistoryServerInfo;
  summary: SparkHistoryOverviewSummary;
  applications: SparkApplicationSummary[];
  latest_detail: SparkApplicationDetail | null;
  cached: boolean;
}

export interface SparkHistoryDetailResponse {
  provenance_status: 'OPERATIONAL_UNSCOPED';
  history_server: SparkHistoryServerInfo;
  application: SparkApplicationDetail;
  cached: boolean;
}

export type AuthRole = "USER" | "STAFF" | "ADMIN" | "RESEARCHER";
export type PortalTarget = "shop" | "admin";
export type AccountStatus = "ACTIVE" | "BLOCKED";

export interface AuthUser {
  sub: string;
  email: string;
  name: string;
  role: AuthRole;
  roles?: AuthRole[];
  account_status: AccountStatus;
  customer_state?: string | null;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  portal: PortalTarget;
  redirect_to: string;
  user: AuthUser;
  correlation_id: string;
}

export interface AuthSessionResponse {
  user: AuthUser;
  correlation_id: string;
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
  correlation_id?: string;
}
