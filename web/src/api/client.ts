import type {
  ArtifactStatusResponse,
  CacheStatsResponse,
  GeoGridResponse,
  GeoOverviewResponse,
  HealthResponse,
  MongoOverviewResponse,
  OrderDetailResponse,
  OrdersFacetsResponse,
  OrdersListResponse,
  OverviewKPIResponse,
  PredictRequest,
  PredictResponse,
  QualityProfileResponse,
  QualityRepairLogResponse,
  SellerDetailResponse,
  SellersListResponse,
  SparkHistoryDetailResponse,
  SparkHistoryListResponse,
  SparkSQLBundleResponse,
  TimeseriesResponse,
} from '../types/api'

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '/api'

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

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...(init?.headers ?? {}),
    },
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(`API ${res.status}: ${text || res.statusText}`)
  }
  return (await res.json()) as T
}

export const apiClient = {
  health: () => fetchJson<HealthResponse>('/health'),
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

  ordersFacets: (params: Record<string, unknown>) =>
    fetchJson<OrdersFacetsResponse>(`/orders/facets${buildQueryString(params)}`),

  ordersExportUrl: (params: Record<string, unknown>) =>
    `${API_BASE}/orders/export${buildQueryString(params)}`,

  orderDetail: (orderId: string, source = 'auto') =>
    fetchJson<OrderDetailResponse>(
      `/orders/${encodeURIComponent(orderId)}${buildQueryString({ source })}`,
    ),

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
  experiments: () => fetchJson<ArtifactStatusResponse>('/experiments'),
  week7Experiments: () => fetchJson<ArtifactStatusResponse>('/experiments/week7'),
  pipelineBenchmarks: () => fetchJson<ArtifactStatusResponse>('/benchmarks/pipeline'),
  apiCacheBenchmarks: () => fetchJson<ArtifactStatusResponse>('/benchmarks/api-cache'),
  xaiGlobal: () => fetchJson<ArtifactStatusResponse>('/xai/global'),
  xaiValidation: () => fetchJson<ArtifactStatusResponse>('/xai/validation'),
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
}
