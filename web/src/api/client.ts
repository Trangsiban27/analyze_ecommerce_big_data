import type {
  ApiErrorEnvelope,
  ArtifactStatusResponse,
  AuthSessionResponse,
  AuthTokenResponse,
  CacheStatsResponse,
  GeoGridResponse,
  GeoOverviewResponse,
  HealthResponse,
  MongoOverviewResponse,
  OrderDetailResponse,
  OrderRiskModelsResponse,
  OrdersFacetsResponse,
  OrdersListResponse,
  OverviewKPIResponse,
  PortalTarget,
  PredictRequest,
  PredictResponse,
  QualityProfileResponse,
  QualityRepairLogResponse,
  SellerDetailResponse,
  SellersListResponse,
  SparkHistoryDetailResponse,
  SparkHistoryListResponse,
  SparkSQLBundleResponse,
  SourceManifestAuditResponse,
  SourceManifestCurrentResponse,
  TimeseriesResponse,
  V6ResearchResponse,
} from '../types/api'
import { readStoredSession } from '../lib/auth'

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '/api'
const ADMIN_API_BASE = '/api'
const COMMERCE = import.meta.env.VITE_COMMERCE === 'true'

export class ApiRequestError extends Error {
  status: number
  code: string
  correlationId: string | null
  details?: Record<string, unknown>

  constructor(
    status: number,
    code: string,
    message: string,
    correlationId: string | null = null,
    details?: Record<string, unknown>,
  ) {
    super(message)
    this.name = 'ApiRequestError'
    this.status = status
    this.code = code
    this.correlationId = correlationId
    this.details = details
  }
}

export function buildQueryString(params: Record<string, unknown>): string {
  const sp = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '' || value === false) {
      continue
    }
    sp.set(key, String(value))
  }
  const qs = sp.toString()
  return qs ? `?${qs}` : ''
}

async function fetchJsonFrom<T>(apiBase: string, path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  headers.set('Accept', 'application/json')
  if (!COMMERCE && !headers.has('Authorization')) {
    const session = readStoredSession()
    if (session?.accessToken) headers.set('Authorization', `Bearer ${session.accessToken}`)
  }
  const res = await fetch(`${apiBase}${path}`, {
    ...init,
    headers,
  })
  if (!res.ok) {
    const headerCorr = res.headers.get('X-Correlation-Id')
    const raw = await res.text()
    try {
      const parsed = JSON.parse(raw) as Partial<ApiErrorEnvelope>
      if (parsed?.error?.code) {
        throw new ApiRequestError(
          res.status,
          parsed.error.code,
          parsed.error.message || res.statusText,
          parsed.correlation_id ?? headerCorr,
          parsed.error.details,
        )
      }
    } catch (err) {
      if (err instanceof ApiRequestError) throw err
    }
    throw new ApiRequestError(res.status, `HTTP_${res.status}`, raw || res.statusText, headerCorr)
  }
  return (await res.json()) as T
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  return fetchJsonFrom(API_BASE, path, init)
}

async function fetchAdminJson<T>(path: string, init?: RequestInit): Promise<T> {
  return fetchJsonFrom(ADMIN_API_BASE, path, init)
}

export const apiClient = {
  health: () => fetchJson<HealthResponse>('/health'),
  // Source review is an Admin API; keep it outside the Researcher-only analytics prefix.
  sourceManifestCurrent: () => fetchAdminJson<SourceManifestCurrentResponse>('/admin/source-manifests/current'),
  sourceManifestAudit: (limit = 50) =>
    fetchAdminJson<SourceManifestAuditResponse>(`/admin/source-manifests/audit${buildQueryString({ limit })}`),
  reviewSourceManifest: (
    runId: string,
    action: 'approve' | 'revoke',
    payload: { expected_source_manifest_sha256: string; reason: string },
  ) => fetchAdminJson<Record<string, unknown>>(`/admin/source-manifests/${encodeURIComponent(runId)}/${action}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  }),
  cacheStats: () => fetchJson<CacheStatsResponse>('/system/cache-stats'),
  mongoOverview: () => fetchJson<MongoOverviewResponse>('/system/mongo-overview'),

  overview: (params: Record<string, unknown>) =>
    fetchJson<OverviewKPIResponse>(`/stats/overview${buildQueryString(params)}`),

  timeseries: (params: Record<string, unknown>) =>
    fetchJson<TimeseriesResponse>(`/stats/timeseries${buildQueryString(params)}`),

  sparkSql: (source?: string) =>
    fetchJson<SparkSQLBundleResponse>(`/stats/spark-sql${buildQueryString({ source })}`),

  orders: (params: Record<string, unknown>) =>
    fetchJson<OrdersListResponse>(`/orders${buildQueryString(params)}`),

  orderRiskModels: (source = 'auto') =>
    fetchJson<OrderRiskModelsResponse>(`/orders/risk-models${buildQueryString({ source })}`),

  ordersFacets: (params: Record<string, unknown>) =>
    fetchJson<OrdersFacetsResponse>(`/orders/facets${buildQueryString(params)}`),

  ordersExportUrl: (params: Record<string, unknown>) =>
    `${API_BASE}/orders/export${buildQueryString(params)}`,

  orderDetail: (orderId: string, source = 'auto') =>
    fetchJson<OrderDetailResponse>(
      `/orders/${encodeURIComponent(orderId)}${buildQueryString({ source })}`,
    ),

  orderDetailByReference: (detailRef: string) =>
    fetchJson<OrderDetailResponse>(`/orders/by-reference/${encodeURIComponent(detailRef)}`),

  sellers: (params: Record<string, unknown>) =>
    fetchJson<SellersListResponse>(`/sellers${buildQueryString(params)}`),

  sellerDetail: (sellerId: string, source = 'auto') =>
    fetchJson<SellerDetailResponse>(
      `/sellers/${encodeURIComponent(sellerId)}${buildQueryString({ source })}`,
    ),

  geoOverview: (source = 'auto') =>
    fetchJson<GeoOverviewResponse>(`/geo/overview${buildQueryString({ source })}`),

  geoGrid: (params: Record<string, unknown> = {}) =>
    fetchJson<GeoGridResponse>(`/geo/grid${buildQueryString(params)}`),

  qualityProfile: () => fetchJson<QualityProfileResponse>('/quality/profile'),
  qualityRepairLog: () => fetchJson<QualityRepairLogResponse>('/quality/repair-log'),

  rStats: () => fetchJson<ArtifactStatusResponse>('/stats/r'),
  v6Research: () => fetchJson<V6ResearchResponse>('/research/v6'),
  experiments: () => fetchJson<ArtifactStatusResponse>('/experiments'),
  week7Experiments: () => fetchJson<ArtifactStatusResponse>('/experiments/week7'),
  e3Retrospective: () => fetchJson<ArtifactStatusResponse>('/experiments/e3-retrospective'),
  pipelineBenchmarks: () => fetchJson<ArtifactStatusResponse>('/benchmarks/pipeline'),
  apiCacheBenchmarks: () => fetchJson<ArtifactStatusResponse>('/benchmarks/api-cache'),
  xaiGlobal: () => fetchJson<ArtifactStatusResponse>('/xai/global'),
  xaiValidation: () => fetchJson<ArtifactStatusResponse>('/xai/validation'),
  xaiSeedStability: () => fetchJson<ArtifactStatusResponse>('/xai/seed-stability'),
  explainOrder: (orderId: string) =>
    fetchJson<ArtifactStatusResponse>(`/explain/${encodeURIComponent(orderId)}`),
  mapreduceResults: () => fetchJson<ArtifactStatusResponse>('/mapreduce/results'),

  sparkHistory: () => fetchJson<SparkHistoryListResponse>('/spark/history'),
  sparkHistoryDetail: (appId: string) =>
    fetchJson<SparkHistoryDetailResponse>(`/spark/history/${encodeURIComponent(appId)}`),

  predict: (payload: PredictRequest) =>
    fetchJson<PredictResponse>('/predict', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  authLogin: (payload: {
    email: string
    password: string
    portal: PortalTarget
    remember: boolean
  }) =>
    fetchJson<AuthTokenResponse>('/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  authMe: (accessToken: string) =>
    fetchJson<AuthSessionResponse>('/auth/me', {
      headers: { Authorization: `Bearer ${accessToken}` },
    }),

  authCheckoutCheck: (accessToken: string) =>
    fetchJson<{ allowed: boolean; customer_id: string; correlation_id: string }>(
      '/auth/checkout-check',
      {
        method: 'POST',
        headers: { Authorization: `Bearer ${accessToken}` },
      },
    ),

  authLogout: (accessToken?: string | null) =>
    fetchJson<{ ok: boolean; correlation_id: string }>('/auth/logout', {
      method: 'POST',
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : undefined,
    }),
}
