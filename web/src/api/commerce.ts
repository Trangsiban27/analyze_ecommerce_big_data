import { ApiRequestError, buildQueryString } from './client'
import type { AuthRole, AuthUser, PortalTarget } from '../types/api'

export const COMMERCE = import.meta.env.VITE_COMMERCE === 'true'

export interface Listing {
  sku: string
  product_id: string
  seller_id: string
  seller_state: string
  category_id: string
  category_name: string
  name: string
  price_minor: number
  available: number
}

export interface AdminListing extends Listing {
  on_hand: number
  reserved: number
  price_version: number
  visible: boolean
}

export interface AdminProductOptions {
  categories: Category[]
  sellers: { seller_id: string; state: string }[]
}

export interface CommerceCatalogAudit {
  audit_id: string
  occurred_at: string
  correlation_id: string
  actor_id: string
  actor_role: 'ADMIN'
  action: 'catalog.product_created' | 'catalog.product_renamed' | 'catalog.offer_updated'
  resource_type: 'product' | 'offer'
  resource_id: string
  product_id: string | null
  sku: string | null
  category_id: string | null
  seller_id: string | null
  name: string | null
  previous_name: string | null
  price_minor: number | null
  previous_price_minor: number | null
  on_hand: number | null
  visible: boolean | null
  previous_visible: boolean | null
  price_version: number | null
  previous_price_version: number | null
  reason: string | null
}

export interface CommerceInventoryAudit {
  audit_id: string
  occurred_at: string
  correlation_id: string
  actor_id: string
  actor_role: 'ADMIN'
  action: 'inventory.adjustment'
  delta: number
  previous_on_hand: number
  on_hand: number
  reserved: number
  reason: string
}

export interface IdentityRoleAuditEntry {
  audit_id: string
  actor_id: string
  actor_role: AuthRole
  subject_id: string
  role: 'STAFF' | 'RESEARCHER' | 'ADMIN'
  action: 'identity.role.grant' | 'identity.role.revoke'
  roles_before: AuthRole[]
  roles_after: AuthRole[]
  reason: string
  occurred_at: string
  correlation_id: string
}

export interface Category {
  category_id: string
  name: string
}

export interface Product {
  product_id: string
  name: string
  category_name: string
  offers: Listing[]
}

export interface Page<T> {
  items: T[]
  next_cursor: string | null
  has_more: boolean
  total_matching: number | null
}

export interface CommerceRisk {
  attempt_id: string | null
  order_id: string
  source_system: 'commerce_demo'
  status: 'PENDING' | 'NOT_APPLICABLE' | 'EXPERIMENTAL' | 'UNAVAILABLE'
  decision_status: 'PENDING' | 'NOT_APPLICABLE' | 'EXPERIMENTAL' | 'UNAVAILABLE' | null
  input_kind: 'COMMERCE_DEMO' | 'SIMULATED_INPUT' | 'UNKNOWN'
  as_of: string | null
  assessed_at: string | null
  attempt_count: number | null
  next_retry_at: string | null
  feature_version: string | null
  reason_code: string | null
  model_id: string | null
  bundle_hash: string | null
  data_version: string | null
  evidence: 'EVALUATED_V6' | 'TECHNICAL_FIXTURE' | null
  raw_score: number | null
  raw_margin: number | null
  calibrated_score: number | null
  threshold: number | null
  shap_space: 'log_odds' | null
  shap_base_value: number | null
  shap_contributions: Array<{
    feature: string
    label: string
    display_value: unknown
    shap_value: number
    abs_shap: number
    direction: 'increase_risk' | 'decrease_risk'
  }> | null
}

export interface CommerceMonitoring {
  as_of: string
  horizon_days: number
  total_orders: number
  placed_orders: number
  order_status_counts: Record<string, number>
  placed_input_kind_counts: Record<string, number>
  risk_status_counts: Record<string, number>
  risk_input_kind_counts: Record<string, number>
  experimental_by_input_kind_counts: Record<string, number>
  risk_evidence_counts: Record<string, number>
  scoring_bundle_status: 'NOT_CONFIGURED' | 'INVALID' | 'CONFIGURED' | 'UNAVAILABLE'
  scoring_bundle_model_id: string | null
  scoring_bundle_hash: string | null
  scoring_bundle_feature_version: string | null
  scoring_bundle_data_version: string | null
  scoring_bundle_evidence: 'EVALUATED_V6' | 'TECHNICAL_FIXTURE' | null
  pending_risk_events: number
  retrying_risk_events: number
  stuck_risk_events: number
  oldest_pending_age_seconds: number | null
  pending_order_work_count: number
  retrying_order_work_count: number
  due_order_work_count: number
  oldest_pending_order_age_seconds: number | null
  rejected_payment_webhooks_24h: number | null
  recent_payment_webhook_rejections: Array<{
    occurred_at: string
    correlation_id: string
    reason_code: string
    body_size_bytes: number
  }>
  payment_webhook_monitoring_status: 'AVAILABLE' | 'UNAVAILABLE'
  matured_commerce_orders: number
  review_labels_eligible_in_horizon: number
  matured_commerce_orders_without_eligible_review: number
  online_quality_status: 'NOT_EVALUABLE_YET'
}

export interface CommerceBatchReport {
  available: boolean
  message: string
  run_id: string | null
  generated_at: string | null
  cohort_month_timezone: string | null
  source_integrity: {
    invalid_source_system_placed_orders: number | null
    ambiguous_order_snapshot_placed_orders: number | null
    invalid_placed_timestamp_orders: number | null
    unknown_input_kind_placed_orders: number | null
  } | null
  online_quality_status: 'NOT_EVALUABLE_YET'
  risk_coverage: {
    commerce_placed_orders: number | null
    assessed_orders: number | null
    unassessed_orders: number | null
    experimental_scored_orders: number | null
    unavailable_orders: number | null
    score_coverage: number | null
    evidence_counts: Record<string, number> | null
    scope_input_kind: string | null
    by_input_kind: Array<{
      input_kind: string
      commerce_placed_orders: number
      assessed_orders: number
      unassessed_orders: number
      experimental_scored_orders: number
      unavailable_orders: number
      score_coverage: number | null
      evidence_counts: Record<string, number>
    }> | null
  } | null
  label_maturity: {
    as_of: string | null
    horizon_days: number | null
    commerce_placed_orders: number | null
    matured_orders: number | null
    eligible_review_labels: number | null
    matured_without_eligible_review: number | null
    not_yet_matured_orders: number | null
    scope_input_kind: string | null
    excluded_technical_fixture_labels: number | null
    by_input_kind: Array<{
      input_kind: string
      commerce_placed_orders: number
      matured_orders: number
      eligible_review_labels: number
      matured_without_eligible_review: number
      not_yet_matured_orders: number
      excluded_technical_fixture_labels: number
    }> | null
  } | null
  drift_protocol: {
    version: string | null
    status: string | null
    cohort_month_timezone: string | null
    minimum_complete_cohort_n: number | null
    reference_provenance_status: 'APPROVED' | 'LEGACY_LINEAGE_UNAVAILABLE' | 'LEGACY_TIMEZONE_UNSPECIFIED' | 'INVALID'
    approved_input_kinds: string[]
    approval_record: {
      approval_id: string; reviewed_at: string; sha256: string; reference_sha256?: string
      protocol_version?: string; cohort_month_timezone?: string
    } | null
    reference_id: string | null
    reference_status: string | null
    reference_sha256: string | null
    reference_source_lineage: {
      source_run_id: string
      source_data_version: string
      source_manifest_sha256: string
      source_scope: string
      source_stage_status: string
      source_approval_status: string
    } | null
  } | null
  monthly_kpis: Array<{
    period: string
    input_kind: string
    metric: string
    numerator: number | null
    denominator: number | null
    rate: number | null
    interpretation: string
  }>
  feature_coverage_by_month: Array<{
    placed_month: string
    input_kind: string
    placed_orders: number | null
    complete_core_snapshots: number | null
    missing_or_invalid_zip_prefix: number | null
    unsupported_customer_state: number | null
    unsupported_currency: number | null
    invalid_delivery_estimate: number | null
    outside_reference_range_orders: number | null
    reference_baseline: string | null
    complete_snapshot_rate: number | null
    coverage_interpretation: string
    drift_status: string
  }>
  feature_drift_by_month: Array<{
    placed_month: string
    input_kind: string
    cohort_month_timezone: string
    reference_baseline: string
    reference_status: string
    protocol_version: string
    feature: string
    feature_type: 'NUMERIC' | 'CATEGORICAL'
    metric_status: string
    eligibility_reason: string
    n_cohort: number | null
    n_reference: number | null
    psi: number | null
    smd: number | null
    smd_status: string
    bin_count: number | null
    smoothing_alpha: number | null
    interpretation: string
  }>
  score_operations_by_month: Array<{
    placed_month: string
    input_kind: string
    placed_orders: number | null
    assessed_orders: number | null
    scored_orders: number | null
    unavailable_orders: number | null
    latency_observed_orders: number | null
    mean_order_to_assessment_seconds: number | null
    median_order_to_assessment_seconds: number | null
    p90_order_to_assessment_seconds: number | null
    score_coverage: number | null
    availability_interpretation: string
    latency_interpretation: string
  }>
  review_delay_by_month: Array<{
    placed_month: string
    input_kind: string
    valid_review_delay_orders: number | null
    reviews_within_horizon: number | null
    mean_review_delay_days: number | null
    median_review_delay_days: number | null
    p90_review_delay_days: number | null
    interpretation: string
  }>
  r_report_available: boolean
}

interface PriceFacet {
  price_band: string
  min_price_minor: number
  max_price_minor: number | null
  count: number
}

interface CatalogPage extends Page<Listing> {
  price_facets: PriceFacet[]
}

export interface Profile {
  customer_id: string
  name: string
  email: string
  account_status: 'ACTIVE' | 'BLOCKED'
  created_at: string
}

export interface AdminCustomer extends Profile {
  roles: AuthRole[]
  identity_account_present: boolean
}

export interface AddressInput {
  label: string
  recipient_name: string
  recipient_phone: string
  street: string
  number: string
  city: string
  state: string
  zip_code: string
  delivery_instructions: string
}

export interface Address extends Omit<AddressInput, 'recipient_name' | 'recipient_phone' | 'delivery_instructions'> {
  address_id: string
  recipient_name?: string | null
  recipient_phone?: string | null
  delivery_instructions?: string
}

export interface CartLine {
  sku: string
  qty: number
  name: string | null
  price_minor: number | null
  available: number
}

interface OrderLine {
  sku: string
  product_id: string
  seller_id: string
  name: string
  qty: number
  price_minor: number
}

type PaymentMethod = 'SANDBOX_SUCCESS' | 'SANDBOX_FAILURE'
export type OrderState = 'PENDING_RESERVATION' | 'PENDING_PAYMENT' | 'CONFIRMED' | 'PAYMENT_FAILED'
  | 'SHIPPED' | 'DELIVERED' | 'CANCELLATION_PENDING' | 'CANCELLED'

export interface CheckoutQuote {
  quote_id: string
  items: OrderLine[]
  address: Address
  items_total_minor: number
  shipping_minor: number
  total_minor: number
  estimated_delivery_at: string
  expires_at: string
}

export interface CommerceOrder {
  order_id: string
  customer_id: string
  status: OrderState
  payment_status: 'PENDING' | 'SUCCEEDED' | 'FAILED' | 'REFUNDED'
  total_minor: number
  currency: 'BRL'
  created_at: string
  items: OrderLine[]
}

export interface CommerceOrderDetail extends CommerceOrder {
  address: Address
  items_total_minor: number
  shipping_minor: number
  estimated_delivery_at: string
  placed_at: string | null
  delivered_at: string | null
  payment_id: string | null
  failure_reason: string | null
  history: { status: OrderState; at: string }[]
  review: { review_id: string; score: number; comment: string; review_answer_ts: string } | null
}

export interface CommerceAdminOrderDetail extends CommerceOrderDetail {
  correlation_id: string
  fulfillment_assignment?: CommerceFulfillmentAssignment | null
}

export interface CommerceOrderEvent {
  event_id: string
  event_type: string
  aggregate_version: number
  occurred_at: string
  correlation_id: string
}

export interface CommerceOrderAudit {
  audit_id: string
  occurred_at: string
  correlation_id: string
  actor_id: string
  actor_role: 'ADMIN' | 'STAFF'
  action: 'order.status_transition' | 'order.fulfillment_assignment'
  from_status?: OrderState | null
  to_status?: OrderState | null
  previous_staff_id?: string | null
  assigned_staff_id?: string | null
  reason?: string | null
}

export interface CommerceFulfillmentAssignment {
  staff_id: string
  assigned_by: string
  assigned_at: string
  expires_at: string
  revoked_at: string | null
  revoked_by: string | null
}

export interface StaffOrderSummary {
  order_id: string
  status: OrderState
  created_at: string
  estimated_delivery_at: string
  item_count: number
  assignment_expires_at: string
}

export interface StaffOrderDetail extends StaffOrderSummary {
  address: {
    recipient_name: string | null
    recipient_phone: string | null
    street: string
    number: string
    city: string
    state: string
    zip_code: string
    delivery_instructions: string
  }
  items: { sku: string; name: string; qty: number }[]
}

export interface StaffRiskSummary {
  order_id: string
  risk_status: 'PENDING' | 'NOT_APPLICABLE' | 'EXPERIMENTAL' | 'UNAVAILABLE'
  reason_code: string | null
  assessed_at: string | null
}

export async function commerceFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  headers.set('Accept', 'application/json')
  headers.set('X-Correlation-Id', globalThis.crypto.randomUUID())
  if (init?.body) headers.set('Content-Type', 'application/json')
  const response = await fetch(`/api${path}`, { ...init, headers, credentials: 'same-origin' })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new ApiRequestError(response.status, body?.error?.code ?? 'REQUEST_FAILED',
      body?.error?.message ?? 'Dịch vụ đang gián đoạn. Vui lòng thử lại.',
      body?.correlation_id ?? response.headers.get('X-Correlation-Id'))
  }
  return (response.status === 204 ? undefined : await response.json()) as T
}

export function commerceLoginUrl(portal: PortalTarget, redirect?: string, error?: string) {
  return '/login' + buildQueryString({ portal, redirect, error })
}

export async function logoutCommerce() {
  await commerceFetch<{ ok: boolean }>('/auth/logout', { method: 'POST' })
}

export const commerceApi = {
  demoAvailability: () => commerceFetch<{ enabled: boolean }>('/auth/demo'),
  demoLogin: (portal: PortalTarget, remember: boolean) =>
    commerceFetch<{ user: AuthUser; portal: PortalTarget; expires_in: number }>('/auth/demo', {
      method: 'POST', body: JSON.stringify({ portal, remember }),
    }),
  login: (credentials: { email: string; password: string; portal: PortalTarget; remember: boolean }) =>
    commerceFetch<{ user: AuthUser; portal: PortalTarget; expires_in: number }>('/auth/login', {
      method: 'POST', body: JSON.stringify(credentials),
    }),
  register: (details: { email: string; name: string; password: string }) =>
    commerceFetch<Profile>('/auth/register', { method: 'POST', body: JSON.stringify(details) }),
  session: () => commerceFetch<{ user: AuthUser; expires_at: number }>('/auth/me'),
  list: (filters: Record<string, unknown>) => commerceFetch<CatalogPage>('/user/catalog/products' + buildQueryString(filters)),
  categories: () => commerceFetch<Category[]>('/user/catalog/categories'),
  detail: (id: string) => commerceFetch<Product>('/user/catalog/products/' + encodeURIComponent(id)),
  adminProducts: (page: number, limit: number, filters: {
    q?: string; category_id?: string; visible?: 'true' | 'false'; stock_status?: 'in_stock' | 'out_of_stock'
  } = {}) =>
    commerceFetch<Page<AdminListing>>('/admin/products' + buildQueryString({ page, limit, ...filters })),
  adminProductOptions: () => commerceFetch<AdminProductOptions>('/admin/products/options'),
  createAdminProduct: (payload: {
    name: string; category_id: string; seller_id: string; price_minor: number; on_hand: number; reason: string
  }) => commerceFetch<{ product_id: string; sku: string; name: string; category_id: string; category_name: string;
    seller_id: string; seller_state: string; price_minor: number; price_version: number; visible: boolean;
    on_hand: number; reserved: number; available: number }>('/admin/products', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  renameAdminProduct: (productId: string, payload: { expected_name: string; name: string; reason: string }) =>
    commerceFetch<{ product_id: string; name: string; changed: boolean }>(
      '/admin/products/' + encodeURIComponent(productId), { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  updateAdminOffer: (sku: string, payload: {
    expected_price_version: number; price_minor?: number; visible?: boolean; reason: string
  }) => commerceFetch<{ sku: string; product_id: string; price_minor: number; price_version: number;
    visible: boolean; changed: boolean }>('/admin/products/offers/' + encodeURIComponent(sku), {
    method: 'PATCH', body: JSON.stringify(payload),
  }),
  adminProductAudit: (productId: string) => commerceFetch<CommerceCatalogAudit[]>(
    '/admin/products/' + encodeURIComponent(productId) + '/audit',
  ),
  adjustInventory: (sku: string, payload: { expected_on_hand: number; delta: number; reason: string }) =>
    commerceFetch<{ sku: string; previous_on_hand: number; on_hand: number; reserved: number; available: number; version: number }>(
      '/admin/inventory/' + encodeURIComponent(sku), { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  inventoryAudit: (sku: string) => commerceFetch<CommerceInventoryAudit[]>(
    '/admin/inventory/' + encodeURIComponent(sku) + '/audit',
  ),
  customers: (page: number, limit: number, status = '') =>
    commerceFetch<Page<AdminCustomer>>('/admin/customers' + buildQueryString({ page, limit, status })),
  changeAccountRole: (accountId: string, payload: {
    role: 'STAFF' | 'RESEARCHER'; action: 'grant' | 'revoke'; reason: string
  }) => commerceFetch<{
    account_id: string; roles: AuthRole[]; changed: boolean; revoked_sessions: number
  }>('/admin/accounts/' + encodeURIComponent(accountId) + '/roles', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  accountRoleAudit: (accountId: string, limit = 50) => commerceFetch<{ items: IdentityRoleAuditEntry[] }>(
    '/admin/accounts/' + encodeURIComponent(accountId) + '/roles/audit' + buildQueryString({ limit }),
  ),
  profile: () => commerceFetch<Profile>('/user/me'),
  updateProfile: (name: string) => commerceFetch<Profile>('/user/me', { method: 'PATCH', body: JSON.stringify({ name }) }),
  addresses: () => commerceFetch<Address[]>('/user/me/addresses'),
  saveAddress: (address: AddressInput, id?: string) => commerceFetch<Address>(
    '/user/me/addresses' + (id ? '/' + encodeURIComponent(id) : ''),
    { method: id ? 'PATCH' : 'POST', body: JSON.stringify(address) },
  ),
  deleteAddress: (id: string) => commerceFetch<void>('/user/me/addresses/' + encodeURIComponent(id), { method: 'DELETE' }),
  cart: () => commerceFetch<{ items: CartLine[]; currency: 'BRL' }>('/user/cart'),
  saveCartItem: (sku: string, qty: number) => commerceFetch<{ items: CartLine[] }>('/user/cart/items/' + encodeURIComponent(sku), {
    method: 'PUT', body: JSON.stringify({ qty }),
  }),
  removeCartItem: (sku: string) => commerceFetch<void>('/user/cart/items/' + encodeURIComponent(sku), { method: 'DELETE' }),
  quote: (address_id: string) => commerceFetch<CheckoutQuote>('/user/checkout/quote', {
    method: 'POST', body: JSON.stringify({ address_id }),
  }),
  placeOrder: (quote_id: string, payment_method: PaymentMethod) => commerceFetch<CommerceOrderDetail>('/user/orders', {
    method: 'POST', headers: { 'Idempotency-Key': quote_id }, body: JSON.stringify({ quote_id, payment_method }),
  }),
  orders: (page: number, limit: number) =>
    commerceFetch<Page<CommerceOrder>>('/user/orders' + buildQueryString({ page, limit })),
  order: (id: string) => commerceFetch<CommerceOrderDetail>('/user/orders/' + encodeURIComponent(id)),
  review: (id: string, score: number, comment: string) => commerceFetch<CommerceOrderDetail['review']>(
    '/user/orders/' + encodeURIComponent(id) + '/reviews', { method: 'POST', body: JSON.stringify({ score, comment }) },
  ),
  adminOrders: (page: number, limit: number) =>
    commerceFetch<Page<CommerceOrder>>('/admin/orders' + buildQueryString({ page, limit })),
  adminOrder: (id: string) => commerceFetch<CommerceAdminOrderDetail>('/admin/orders/' + encodeURIComponent(id)),
  adminOrderEvents: (id: string) => commerceFetch<CommerceOrderEvent[]>('/admin/orders/' + encodeURIComponent(id) + '/events'),
  adminOrderAudit: (id: string) => commerceFetch<CommerceOrderAudit[]>('/admin/orders/' + encodeURIComponent(id) + '/audit'),
  changeOrderAssignment: (id: string, payload: {
    action: 'assign' | 'revoke'; staff_id?: string; expires_at?: string; reason: string
  }) => commerceFetch<{ order_id: string; assignment: CommerceFulfillmentAssignment | null; changed: boolean }>(
    '/admin/orders/' + encodeURIComponent(id) + '/assignment', { method: 'POST', body: JSON.stringify(payload) },
  ),
  adminOrderRisk: (id: string) => commerceFetch<CommerceRisk>('/admin/orders/' + encodeURIComponent(id) + '/risk'),
  adminRisk: (page: number, limit: number, status: string) =>
    commerceFetch<{ items: CommerceRisk[]; total_matching: number }>('/admin/risk-assessments' + buildQueryString({ page, limit, status })),
  adminMonitoring: () => commerceFetch<CommerceMonitoring>('/admin/monitoring'),
  adminCommerceBatchReport: () => commerceFetch<CommerceBatchReport>('/admin/analytics/stats/commerce-batch'),
  fulfillment: (id: string, action: 'ship' | 'deliver' | 'cancel') => commerceFetch<CommerceAdminOrderDetail>(
    '/admin/orders/' + encodeURIComponent(id) + '/' + action, { method: 'POST' },
  ),
  staffOrders: (page: number, limit: number) =>
    commerceFetch<Page<StaffOrderSummary>>('/staff/orders' + buildQueryString({ page, limit })),
  staffOrder: (id: string) => commerceFetch<StaffOrderDetail>('/staff/orders/' + encodeURIComponent(id)),
  staffOrderRisk: (id: string) => commerceFetch<StaffRiskSummary>(
    '/staff/orders/' + encodeURIComponent(id) + '/risk-summary',
  ),
  staffFulfillment: (id: string, action: 'ship' | 'deliver') => commerceFetch<StaffOrderDetail>(
    '/staff/orders/' + encodeURIComponent(id) + '/' + action, { method: 'POST' },
  ),
}
