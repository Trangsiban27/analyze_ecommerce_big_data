import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { RefreshCw } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiClient } from '../api/client'
import {
  commerceApi,
  type AdminListing,
  type CommerceOrder,
  type CommerceRisk,
} from '../api/commerce'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import {
  getEffectiveThreshold,
  getRiskTier,
  shortId,
} from '../lib/commerceOrders'
import { formatBRLMinor, formatDateTime, formatNumber } from '../lib/format'
import { commerceOrderStatusLabels } from '../lib/labels'

type RangeKey = '7d' | '30d' | 'all'
type ChartMode = 'both' | 'revenue' | 'orders'
type TaskTab = 'all' | 'order' | 'payment' | 'inventory' | 'system'

interface SeriesPoint {
  key: string
  label: string
  orders: number
  revBrl: number
}

interface ActionTask {
  id: string
  type: Exclude<TaskTab, 'all'>
  prio: 'Cao' | 'TB' | 'Thấp'
  prioTone: 'error' | 'warning' | 'accent' | 'neutral'
  group: string
  desc: string
  time: string
  cta: string
  to: string
}

interface UnifiedAuditEntry {
  id: string
  occurredAt: string
  actorRole: string
  actorId: string
  summary: string
  domain: string
  correlationId: string
  dotColor: string
}

function formatClock(msOrIso: number | string | null | undefined): string {
  if (!msOrIso) return '—'
  const date = typeof msOrIso === 'number' ? new Date(msOrIso) : new Date(msOrIso)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('vi-VN', {
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
  }).format(date)
}

function formatShortDay(date: Date): string {
  return new Intl.DateTimeFormat('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    timeZone: 'UTC',
  }).format(date)
}

function dayKeyUtc(date: Date): string {
  return date.toISOString().slice(0, 10)
}

function buildOrderSeries(orders: CommerceOrder[], range: RangeKey): SeriesPoint[] {
  const now = new Date()
  if (range === '7d') {
    const buckets = new Map<string, SeriesPoint>()
    for (let i = 6; i >= 0; i -= 1) {
      const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() - i))
      const key = dayKeyUtc(d)
      buckets.set(key, { key, label: formatShortDay(d), orders: 0, revBrl: 0 })
    }
    for (const order of orders) {
      const d = new Date(order.created_at)
      if (Number.isNaN(d.getTime())) continue
      const b = buckets.get(dayKeyUtc(d))
      if (b) {
        b.orders += 1
        b.revBrl += order.total_minor / 100
      }
    }
    return Array.from(buckets.values())
  }

  if (range === '30d') {
    // 10 buckets of 3 days each for clean readability across 1280px width
    const buckets: Array<SeriesPoint & { startMs: number; endMs: number }> = []
    for (let i = 9; i >= 0; i -= 1) {
      const endD = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() - i * 3))
      const startD = new Date(endD.getTime() - 2 * 86_400_000)
      buckets.push({
        key: `${dayKeyUtc(startD)}_${dayKeyUtc(endD)}`,
        label: formatShortDay(endD),
        orders: 0,
        revBrl: 0,
        startMs: startD.getTime(),
        endMs: endD.getTime() + 86_400_000 - 1,
      })
    }
    for (const order of orders) {
      const t = new Date(order.created_at).getTime()
      if (Number.isNaN(t)) continue
      const bucket = buckets.find((b) => t >= b.startMs && t <= b.endMs)
      if (bucket) {
        bucket.orders += 1
        bucket.revBrl += order.total_minor / 100
      }
    }
    return buckets.map(({ key, label, orders: count, revBrl }) => ({
      key,
      label,
      orders: count,
      revBrl,
    }))
  }

  // All time: group by YYYY-MM (at least last 4 months for chart rhythm)
  const buckets = new Map<string, SeriesPoint>()
  for (let i = 3; i >= 0; i -= 1) {
    const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - i, 1))
    const key = `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}`
    buckets.set(key, { key, label: `T${d.getUTCMonth() + 1}`, orders: 0, revBrl: 0 })
  }
  for (const order of orders) {
    const d = new Date(order.created_at)
    if (Number.isNaN(d.getTime())) continue
    const key = `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}`
    const existing = buckets.get(key)
    if (existing) {
      existing.orders += 1
      existing.revBrl += order.total_minor / 100
    } else {
      buckets.set(key, {
        key,
        label: `T${d.getUTCMonth() + 1}/${String(d.getUTCFullYear()).slice(-2)}`,
        orders: 1,
        revBrl: order.total_minor / 100,
      })
    }
  }
  return Array.from(buckets.values()).sort((a, b) => a.key.localeCompare(b.key))
}

function OrdersRevenueSvg({
  points,
  mode,
}: {
  points: SeriesPoint[]
  mode: ChartMode
}) {
  const [hovered, setHovered] = useState<{
    point: SeriesPoint
    x: number
    y: number
  } | null>(null)

  const w = 680
  const h = 215
  const padL = 48
  const padR = 38
  const padT = 18
  const padB = 34
  const plotW = w - padL - padR
  const plotH = h - padT - padB
  const maxRev = Math.max(100, ...points.map((p) => p.revBrl)) * 1.15
  const maxOrd = Math.max(2, ...points.map((p) => p.orders)) * 1.25
  const step = plotW / Math.max(1, points.length)
  const barW = Math.min(38, step * 0.52)

  const lineCoords = points.map((p, idx) => {
    const cx = padL + step * idx + step / 2
    const cy = padT + plotH - (p.orders / maxOrd) * plotH
    return { cx, cy, p }
  })

  return (
    <div className="relative w-full" style={{ minHeight: 205 }}>
      <svg
        viewBox={`0 0 ${w} ${h}`}
        className="block w-full h-auto"
        role="img"
        aria-label="Biểu đồ kết hợp số đơn hàng và doanh thu theo thời gian"
      >
        {[0, 1, 2, 3, 4].map((i) => {
          const y = padT + (plotH / 4) * i
          const val = Math.round(maxRev * (1 - i / 4))
          return (
            <g key={i}>
              <line
                x1={padL}
                y1={y}
                x2={w - padR}
                y2={y}
                stroke="var(--border-color)"
                strokeDasharray="3 3"
              />
              <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="10" fill="var(--text-muted)">
                {val}
              </text>
            </g>
          )
        })}

        {(mode === 'both' || mode === 'revenue') &&
          points.map((p, idx) => {
            const cx = padL + step * idx + step / 2
            const bh = (p.revBrl / maxRev) * plotH
            const y = padT + plotH - bh
            return (
              <rect
                key={`bar-${p.key}`}
                x={cx - barW / 2}
                y={y}
                width={barW}
                height={Math.max(0, bh)}
                rx="4"
                fill="color-mix(in srgb, var(--accent) 28%, transparent)"
                stroke="var(--accent)"
                strokeWidth="1"
              />
            )
          })}

        {(mode === 'both' || mode === 'orders') && (
          <>
            <polyline
              points={lineCoords.map((c) => `${c.cx},${c.cy}`).join(' ')}
              fill="none"
              stroke="#0284c7"
              strokeWidth="2.2"
              strokeLinejoin="round"
              strokeLinecap="round"
            />
            {lineCoords.map((c) => (
              <circle
                key={`dot-${c.p.key}`}
                cx={c.cx}
                cy={c.cy}
                r="3.5"
                fill="var(--bg-surface)"
                stroke="#0284c7"
                strokeWidth="2"
              />
            ))}
            {[0, 1, 2].map((i) => {
              const y = padT + (plotH / 2) * i
              const val = Math.round(maxOrd * (1 - i / 2))
              return (
                <text
                  key={`ord-tick-${i}`}
                  x={w - padR + 8}
                  y={y + 4}
                  textAnchor="start"
                  fontSize="10"
                  fill="#0284c7"
                >
                  {val}đ
                </text>
              )
            })}
          </>
        )}

        {points.map((p, idx) => {
          const cx = padL + step * idx + step / 2
          return (
            <g key={`hit-${p.key}`}>
              <text x={cx} y={h - 10} textAnchor="middle" fontSize="10" fill="var(--text-muted)">
                {p.label}
              </text>
              <rect
                x={padL + step * idx}
                y={padT}
                width={step}
                height={plotH}
                fill="transparent"
                onPointerEnter={(e) =>
                  setHovered({ point: p, x: e.clientX, y: e.clientY })
                }
                onPointerMove={(e) =>
                  setHovered({ point: p, x: e.clientX, y: e.clientY })
                }
                onPointerLeave={() => setHovered(null)}
              />
            </g>
          )
        })}
      </svg>

      {hovered ? (
        <div
          className="pointer-events-none fixed z-40 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-[11px] font-medium text-[var(--text-primary)] shadow-lg tabular-nums"
          style={{
            left: Math.min(window.innerWidth - 200, hovered.x + 12),
            top: Math.max(12, hovered.y - 38),
          }}
        >
          <strong>{hovered.point.label}</strong> · {hovered.point.orders} đơn ·{' '}
          {formatBRLMinor(Math.round(hovered.point.revBrl * 100))}
        </div>
      ) : null}
    </div>
  )
}

export function AdminDashboardPage() {
  const client = useQueryClient()
  const [range, setRange] = useState<RangeKey>('30d')
  const [chartMode, setChartMode] = useState<ChartMode>('both')
  const [taskTab, setTaskTab] = useState<TaskTab>('all')
  const [refreshing, setRefreshing] = useState(false)
  const [fallbackNowMs] = useState(() => Date.now())

  const healthQuery = useQuery({
    queryKey: ['health'],
    queryFn: apiClient.health,
    refetchInterval: 30_000,
    retry: 1,
  })
  const monitoringQuery = useQuery({
    queryKey: ['commerce-monitoring'],
    queryFn: commerceApi.adminMonitoring,
    refetchInterval: 30_000,
  })
  const batchQuery = useQuery({
    queryKey: ['commerce-batch-report'],
    queryFn: commerceApi.adminCommerceBatchReport,
    refetchInterval: 60_000,
  })
  const manifestQuery = useQuery({
    queryKey: ['admin-source-manifest-current'],
    queryFn: apiClient.sourceManifestCurrent,
    staleTime: 60_000,
  })
  const manifestAuditQuery = useQuery({
    queryKey: ['admin-dashboard-manifest-audit'],
    queryFn: () => apiClient.sourceManifestAudit(5),
    staleTime: 60_000,
  })
  const ordersQuery = useQuery({
    queryKey: ['admin-dashboard-orders'],
    queryFn: () => commerceApi.adminOrders(1, 50),
    staleTime: 30_000,
  })
  const kpiAllProducts = useQuery({
    queryKey: ['commerce-catalog-kpi', 'all'],
    queryFn: () => commerceApi.adminProducts(1, 1),
    staleTime: 60_000,
  })
  const kpiVisibleProducts = useQuery({
    queryKey: ['commerce-catalog-kpi', 'visible'],
    queryFn: () => commerceApi.adminProducts(1, 1, { visible: 'true' }),
    staleTime: 60_000,
  })
  const kpiHiddenProducts = useQuery({
    queryKey: ['commerce-catalog-kpi', 'hidden'],
    queryFn: () => commerceApi.adminProducts(1, 1, { visible: 'false' }),
    staleTime: 60_000,
  })
  const outOfStockQuery = useQuery({
    queryKey: ['admin-dashboard-oos'],
    queryFn: () => commerceApi.adminProducts(1, 5, { stock_status: 'out_of_stock' }),
    staleTime: 60_000,
  })
  const sampleProductsQuery = useQuery({
    queryKey: ['admin-dashboard-sample-products'],
    queryFn: () => commerceApi.adminProducts(1, 20),
    staleTime: 60_000,
  })
  const optionsQuery = useQuery({
    queryKey: ['commerce-admin-product-options'],
    queryFn: commerceApi.adminProductOptions,
    staleTime: 5 * 60_000,
  })
  const customersQuery = useQuery({
    queryKey: ['admin-dashboard-customers'],
    queryFn: () => commerceApi.customers(1, 50),
    staleTime: 60_000,
  })

  const allOrders = useMemo(() => ordersQuery.data?.items ?? [], [ordersQuery.data?.items])
  const sampleProducts: AdminListing[] = useMemo(
    () => sampleProductsQuery.data?.items ?? [],
    [sampleProductsQuery.data?.items],
  )
  const customers = useMemo(() => customersQuery.data?.items ?? [], [customersQuery.data?.items])

  // Real risk scores for up to 20 most recent orders
  const riskSampleOrders = useMemo(() => allOrders.slice(0, 20), [allOrders])
  const riskMap = useQueries({
    queries: riskSampleOrders.map((order) => ({
      queryKey: ['commerce-order-risk', order.order_id],
      queryFn: () => commerceApi.adminOrderRisk(order.order_id),
      staleTime: 30_000,
    })),
    combine: (results) => {
      const items: Array<{ order: CommerceOrder; risk?: CommerceRisk }> = []
      riskSampleOrders.forEach((order, idx) => {
        items.push({ order, risk: results[idx]?.data })
      })
      return items
    },
  })

  // Real audit snippets from up to 4 accounts, 4 orders, 4 listings
  const roleAuditQueries = useQueries({
    queries: customers.slice(0, 4).map((c) => ({
      queryKey: ['admin-dashboard-role-audit', c.customer_id],
      queryFn: () => commerceApi.accountRoleAudit(c.customer_id, 4),
      staleTime: 60_000,
      retry: 0,
    })),
    combine: (results) => results.flatMap((r) => r.data?.items ?? []),
  })

  const orderAuditQueries = useQueries({
    queries: allOrders.slice(0, 4).map((o) => ({
      queryKey: ['admin-dashboard-order-audit', o.order_id],
      queryFn: () => commerceApi.adminOrderAudit(o.order_id),
      staleTime: 60_000,
      retry: 0,
    })),
    combine: (results) => results.flatMap((r) => r.data ?? []),
  })

  const productAuditQueries = useQueries({
    queries: sampleProducts.slice(0, 3).map((p) => ({
      queryKey: ['admin-dashboard-product-audit', p.product_id],
      queryFn: () => commerceApi.adminProductAudit(p.product_id),
      staleTime: 60_000,
      retry: 0,
    })),
    combine: (results) => results.flatMap((r) => r.data ?? []),
  })

  const inventoryAuditQueries = useQueries({
    queries: sampleProducts.slice(0, 3).map((p) => ({
      queryKey: ['admin-dashboard-inv-audit', p.sku],
      queryFn: () => commerceApi.inventoryAudit(p.sku),
      staleTime: 60_000,
      retry: 0,
    })),
    combine: (results) =>
      results.flatMap((r, idx) => {
        const sku = sampleProducts[idx]?.sku ?? ''
        const name = sampleProducts[idx]?.name ?? sku
        return (r.data ?? []).map((entry) => ({ entry, sku, name }))
      }),
  })

  const referenceNowMs = useMemo(() => {
    const asOf = monitoringQuery.data?.as_of
    if (asOf) {
      const parsed = new Date(asOf).getTime()
      if (!Number.isNaN(parsed)) return parsed
    }
    return fallbackNowMs
  }, [monitoringQuery.data?.as_of, fallbackNowMs])

  const rangeOrders = useMemo(() => {
    if (range === 'all') return allOrders
    const days = range === '7d' ? 7 : 30
    const cutoff = referenceNowMs - days * 86_400_000
    return allOrders.filter((order) => {
      const t = new Date(order.created_at).getTime()
      return !Number.isNaN(t) && t >= cutoff
    })
  }, [allOrders, range, referenceNowMs])

  const rangeMetrics = useMemo(() => {
    let revenueMinor = 0
    let succeeded = 0
    let pending = 0
    let failed = 0
    let refunded = 0
    for (const order of rangeOrders) {
      revenueMinor += order.total_minor
      if (order.payment_status === 'SUCCEEDED') succeeded += 1
      else if (order.payment_status === 'PENDING') pending += 1
      else if (order.payment_status === 'FAILED') failed += 1
      else if (order.payment_status === 'REFUNDED') refunded += 1
    }
    const count = rangeOrders.length
    const successRate = count > 0 ? Math.round((succeeded / count) * 100) : null
    const aovMinor = count > 0 ? Math.round(revenueMinor / count) : null
    return { count, revenueMinor, succeeded, pending, failed, refunded, successRate, aovMinor }
  }, [rangeOrders])

  const series = useMemo(() => buildOrderSeries(rangeOrders, range), [rangeOrders, range])

  const riskSummary = useMemo(() => {
    let high = 0
    let medium = 0
    let low = 0
    let other = 0
    let thresholdPct: number | null = null
    let sampleEvidence: string | null = null
    for (const item of riskMap) {
      const r = item.risk
      if (r?.threshold !== null && r?.threshold !== undefined && thresholdPct === null) {
        thresholdPct = Math.round(getEffectiveThreshold(r) * 100)
      }
      if (r?.evidence && !sampleEvidence) sampleEvidence = r.evidence
      const tier = getRiskTier(r)
      if (tier === 'high') high += 1
      else if (tier === 'medium') medium += 1
      else if (tier === 'low') low += 1
      else other += 1
    }
    const scored = high + medium + low
    return { high, medium, low, other, scored, total: riskMap.length, thresholdPct, sampleEvidence }
  }, [riskMap])

  const accountSummary = useMemo(() => {
    const roles: Record<string, number> = { ADMIN: 0, RESEARCHER: 0, USER: 0, STAFF: 0 }
    let active = 0
    let blocked = 0
    let new7d = 0
    const cutoff = referenceNowMs - 7 * 86_400_000
    for (const c of customers) {
      if (c.account_status === 'ACTIVE') active += 1
      else blocked += 1
      for (const role of c.roles) {
        roles[role] = (roles[role] ?? 0) + 1
      }
      const created = new Date(c.created_at).getTime()
      if (!Number.isNaN(created) && created >= cutoff) new7d += 1
    }
    return { roles, active, blocked, new7d, total: customersQuery.data?.total_matching ?? customers.length }
  }, [customers, customersQuery.data?.total_matching, referenceNowMs])

  const lowStockSample = useMemo(
    () => sampleProducts.filter((p) => p.available > 0 && p.available <= 5),
    [sampleProducts],
  )

  const recentInvMoves = useMemo(
    () =>
      [...inventoryAuditQueries]
        .sort((a, b) => new Date(b.entry.occurred_at).getTime() - new Date(a.entry.occurred_at).getTime())
        .slice(0, 3),
    [inventoryAuditQueries],
  )

  const monitoring = monitoringQuery.data
  const health = healthQuery.data
  const batch = batchQuery.data
  const manifest = manifestQuery.data?.candidate

  const orderStatusCounts = monitoring?.order_status_counts ?? {}
  const confirmedCount = orderStatusCounts.CONFIRMED ?? 0
  const shippedCount = orderStatusCounts.SHIPPED ?? 0
  const deliveredCount = orderStatusCounts.DELIVERED ?? 0
  const pendingCount = (orderStatusCounts.PENDING_RESERVATION ?? 0) + (orderStatusCounts.PENDING_PAYMENT ?? 0)
  const issueCount =
    (orderStatusCounts.PAYMENT_FAILED ?? 0) +
    (orderStatusCounts.CANCELLED ?? 0) +
    (orderStatusCounts.CANCELLATION_PENDING ?? 0)
  const totalGlobalOrders = monitoring?.total_orders ?? allOrders.length
  const totalForBars = Math.max(1, totalGlobalOrders)

  const servicePills = useMemo(() => {
    const mongoOk = health?.mongodb === 'connected'
    const redisVal = health?.redis
    const redisOk = redisVal === 'connected' || redisVal === 'ok'
    const cacheMode = health?.cache_mode ?? 'redis'
    const cacheState = !health
      ? 'neutral'
      : cacheMode === 'redis'
        ? redisOk ? 'ok' : 'err'
        : cacheMode === 'off' ? 'neutral' : 'ok'
    const cacheText = !health
      ? 'Đang kiểm tra'
      : cacheMode === 'memory'
        ? 'RAM (không dùng Redis)'
        : cacheMode === 'off'
          ? 'Tắt'
          : redisOk ? 'Redis OK' : redisVal || 'Chưa kết nối'
    const paymentState = !monitoring
      ? 'neutral'
      : monitoring.payment_webhook_monitoring_status === 'AVAILABLE'
        ? 'ok'
        : 'warn'
    return [
      {
        name: 'Catalog',
        state: kpiAllProducts.isError ? 'err' : kpiAllProducts.data ? 'ok' : 'neutral',
        text: kpiAllProducts.isError ? 'Lỗi' : kpiAllProducts.data ? 'OK' : 'Đang kiểm tra',
      },
      {
        name: 'Order',
        state: ordersQuery.isError ? 'err' : ordersQuery.data ? 'ok' : 'neutral',
        text: ordersQuery.isError ? 'Lỗi' : ordersQuery.data ? 'OK' : 'Đang kiểm tra',
      },
      {
        name: 'Payment',
        state: paymentState,
        text: !monitoring
          ? 'Đang kiểm tra'
          : monitoring.payment_webhook_monitoring_status === 'AVAILABLE'
            ? 'OK'
            : 'Chưa đọc được',
      },
      {
        name: 'Analytics',
        state: healthQuery.isError ? 'err' : health ? 'ok' : 'neutral',
        text: healthQuery.isError ? 'Lỗi' : health ? 'OK' : 'Đang kiểm tra',
      },
      {
        name: 'MongoDB',
        state: healthQuery.isError ? 'err' : health ? (mongoOk ? 'ok' : 'err') : 'neutral',
        text: healthQuery.isError ? 'Mất kết nối' : health ? (mongoOk ? 'Sẵn sàng' : 'Gián đoạn') : 'Đang kiểm tra',
      },
      {
        name: 'Cache Analytics',
        state: cacheState,
        text: cacheText,
      },
    ] as const
  }, [health, healthQuery.isError, monitoring, kpiAllProducts.isError, kpiAllProducts.data, ordersQuery.isError, ordersQuery.data])

  const hasOutage = servicePills.some((s) => s.state === 'err')
  const okServicesCount = servicePills.filter((s) => s.state === 'ok').length

  // Real Action Queue derived strictly from live backend data
  const actionTasks = useMemo<ActionTask[]>(() => {
    const tasks: ActionTask[] = []
    const confirmedOrders = allOrders.filter((o) => o.status === 'CONFIRMED')
    const failedOrders = allOrders.filter(
      (o) => o.payment_status === 'FAILED' || o.status === 'PAYMENT_FAILED',
    )

    if (confirmedOrders.length > 0) {
      const top = confirmedOrders[0]
      tasks.push({
        id: `ord-${top.order_id}`,
        type: 'order',
        prio: confirmedOrders.length >= 5 ? 'Cao' : 'TB',
        prioTone: confirmedOrders.length >= 5 ? 'error' : 'warning',
        group: 'Đơn cần giao',
        desc: `${confirmedOrders.length} đơn đang Đã xác nhận chờ bàn giao (mới nhất: ${shortId(top.order_id, 8, 4)} · ${formatBRLMinor(top.total_minor)}).`,
        time: formatDateTime(top.created_at),
        cta: 'Xử lý đơn',
        to: '/commerce-orders',
      })
    }

    if (failedOrders.length > 0) {
      tasks.push({
        id: 'pay-failed',
        type: 'payment',
        prio: 'Cao',
        prioTone: 'error',
        group: 'TT lỗi / chờ',
        desc: `Có ${failedOrders.length} đơn thanh toán thất bại cần kiểm tra đối soát hoặc hủy hoàn tiền.`,
        time: 'Cần kiểm tra',
        cta: 'Kiểm tra',
        to: '/commerce-orders',
      })
    } else if ((monitoring?.rejected_payment_webhooks_24h ?? 0) > 0) {
      tasks.push({
        id: 'pay-webhook',
        type: 'payment',
        prio: 'TB',
        prioTone: 'warning',
        group: 'TT lỗi / chờ',
        desc: `Có ${monitoring?.rejected_payment_webhooks_24h} webhook thanh toán bị từ chối trong 24 giờ qua.`,
        time: '24 giờ qua',
        cta: 'Giám sát',
        to: '/commerce-monitoring',
      })
    }

    const oosItems = outOfStockQuery.data?.items ?? []
    if (oosItems.length > 0) {
      const first = oosItems[0]
      const oosTotal = outOfStockQuery.data?.total_matching ?? oosItems.length
      tasks.push({
        id: `oos-${first.sku}`,
        type: 'inventory',
        prio: 'Cao',
        prioTone: 'error',
        group: 'Tồn kho',
        desc: `${oosTotal} SKU đang hết hàng (gồm ${first.name} · ${shortId(first.sku, 6, 4)}).`,
        time: 'Hiện tại',
        cta: 'Mở Catalog',
        to: '/catalog',
      })
    }

    if (lowStockSample.length > 0) {
      tasks.push({
        id: 'low-stock',
        type: 'inventory',
        prio: 'TB',
        prioTone: 'warning',
        group: 'Tồn kho',
        desc: `${lowStockSample.length} SKU trong mẫu 20 listing đầu đang tồn thấp (≤ 5 sản phẩm khả dụng).`,
        time: 'Hiện tại',
        cta: 'Xem Catalog',
        to: '/catalog',
      })
    }

    if ((monitoring?.stuck_risk_events ?? 0) > 0) {
      tasks.push({
        id: 'sys-stuck',
        type: 'system',
        prio: 'Cao',
        prioTone: 'error',
        group: 'Hệ thống / AI',
        desc: `Có ${monitoring?.stuck_risk_events} event chấm điểm rủi ro bị kẹt (vượt giới hạn retry).`,
        time: 'Hiện tại',
        cta: 'Giám sát',
        to: '/commerce-monitoring',
      })
    }

    return tasks
  }, [allOrders, monitoring, outOfStockQuery.data, lowStockSample.length])

  const filteredTasks = useMemo(
    () => (taskTab === 'all' ? actionTasks : actionTasks.filter((t) => t.type === taskTab)),
    [actionTasks, taskTab],
  )

  const unifiedAudit = useMemo<UnifiedAuditEntry[]>(() => {
    const entries: UnifiedAuditEntry[] = []

    for (const item of manifestAuditQuery.data?.items ?? []) {
      entries.push({
        id: `manifest-${item.correlation_id}-${item.occurred_at}`,
        occurredAt: item.occurred_at,
        actorRole: item.actor_roles[0] ?? 'ADMIN',
        actorId: item.actor_id,
        summary: `${item.action === 'APPROVE' ? 'Duyệt' : 'Thu hồi'} manifest nguồn Olist (${item.run_id})`,
        domain: 'Source Manifest',
        correlationId: item.correlation_id,
        dotColor: 'var(--accent)',
      })
    }
    for (const item of roleAuditQueries) {
      entries.push({
        id: `role-${item.audit_id}`,
        occurredAt: item.occurred_at,
        actorRole: item.actor_role,
        actorId: item.actor_id,
        summary: `${item.action === 'identity.role.grant' ? 'Cấp' : 'Thu hồi'} role ${item.role} cho ${shortId(item.subject_id, 6, 4)}`,
        domain: 'Identity Role',
        correlationId: item.correlation_id,
        dotColor: '#0284c7',
      })
    }
    for (const item of orderAuditQueries) {
      entries.push({
        id: `order-${item.audit_id}`,
        occurredAt: item.occurred_at,
        actorRole: item.actor_role,
        actorId: item.actor_id,
        summary:
          item.action === 'order.status_transition'
            ? `Chuyển đơn ${commerceOrderStatusLabels[item.from_status!] ?? item.from_status} → ${commerceOrderStatusLabels[item.to_status!] ?? item.to_status}`
            : `Cập nhật phân công giao hàng (${item.assigned_staff_id ? shortId(item.assigned_staff_id, 6, 4) : 'Thu hồi'})`,
        domain: 'Order',
        correlationId: item.correlation_id,
        dotColor: 'var(--success)',
      })
    }
    for (const item of productAuditQueries) {
      entries.push({
        id: `cat-${item.audit_id}`,
        occurredAt: item.occurred_at,
        actorRole: item.actor_role,
        actorId: item.actor_id,
        summary:
          item.action === 'catalog.product_created'
            ? `Tạo sản phẩm ${item.name ?? ''}`
            : item.action === 'catalog.product_renamed'
              ? `Đổi tên sản phẩm → ${item.name ?? ''}`
              : `Cập nhật giá / hiển thị listing ${item.sku ? shortId(item.sku, 6, 4) : ''}`,
        domain: 'Catalog',
        correlationId: item.correlation_id,
        dotColor: 'var(--warning)',
      })
    }
    for (const { entry, sku } of inventoryAuditQueries) {
      entries.push({
        id: `inv-${entry.audit_id}`,
        occurredAt: entry.occurred_at,
        actorRole: entry.actor_role,
        actorId: entry.actor_id,
        summary: `Điều chỉnh tồn kho ${entry.delta > 0 ? `+${entry.delta}` : entry.delta} cho SKU ${shortId(sku, 6, 4)}`,
        domain: 'Inventory',
        correlationId: entry.correlation_id,
        dotColor: 'var(--warning)',
      })
    }

    return entries
      .sort((a, b) => new Date(b.occurredAt).getTime() - new Date(a.occurredAt).getTime())
      .slice(0, 6)
  }, [manifestAuditQuery.data?.items, roleAuditQueries, orderAuditQueries, productAuditQueries, inventoryAuditQueries])

  const handleRefresh = async () => {
    setRefreshing(true)
    await client.invalidateQueries()
    setRefreshing(false)
  }

  const rangeLabel = range === '7d' ? '7 ngày' : range === '30d' ? '30 ngày' : 'Toàn bộ'
  const updatedLabel = formatClock(monitoring?.as_of ?? ordersQuery.dataUpdatedAt)
  const partialOrdersSample = (ordersQuery.data?.total_matching ?? 0) > allOrders.length

  const statusRows = [
    { label: 'Chờ bàn giao', count: confirmedCount, color: '#0284c7' },
    { label: 'Đã giao', count: deliveredCount, color: 'var(--success)' },
    { label: 'Đang giao', count: shippedCount, color: 'var(--warning)' },
    { label: 'Chờ giữ / TT', count: pendingCount, color: 'var(--text-muted)' },
    { label: 'Lỗi TT / Hủy', count: issueCount, color: 'var(--error)' },
  ]

  const countForTab = (key: TaskTab) =>
    key === 'all' ? actionTasks.length : actionTasks.filter((t) => t.type === key).length

  const oosTotal = outOfStockQuery.data?.total_matching ?? null
  const riskScoredTotal = Math.max(1, riskSummary.scored)
  const highPct = Math.round((riskSummary.high / riskScoredTotal) * 100)
  const medPct = Math.round((riskSummary.medium / riskScoredTotal) * 100)
  const lowPct = Math.max(0, 100 - highPct - medPct)

  const invTotalSample = Math.max(1, sampleProducts.length)
  const invOosPct = Math.round((sampleProducts.filter((p) => p.available <= 0).length / invTotalSample) * 100)
  const invLowPct = Math.round((lowStockSample.length / invTotalSample) * 100)
  const invOkPct = Math.max(0, 100 - invOosPct - invLowPct)

  return (
    <section className="flex flex-col gap-4">
      {/* PAGE HEADER */}
      <div className="flex flex-wrap lg:flex-nowrap items-end justify-between gap-3">
        <div className="min-w-0 flex-1 flex flex-col gap-1">
          <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs text-[var(--text-muted)]">
            <span>Quản trị</span>
            <span aria-hidden="true">/</span>
            <span className="font-semibold text-[var(--text-primary)]">Tổng quan</span>
          </nav>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="m-0 text-2xl font-bold tracking-tight">Tổng quan vận hành</h1>
            <Badge tone="neutral" className="tabular-nums">
              Cập nhật: {updatedLabel} UTC
            </Badge>
          </div>
          <p className="m-0 text-sm text-[var(--text-muted)]">
            Điểm điều phối trung tâm cho đơn hàng, tồn kho, dịch vụ microservices, rủi ro AI và audit quản trị.
          </p>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <div className="seg-group" role="group" aria-label="Khoảng thời gian thống kê">
            {([
              ['7d', '7 ngày'],
              ['30d', '30 ngày'],
              ['all', 'Toàn bộ'],
            ] as const).map(([key, label]) => (
              <button
                key={key}
                type="button"
                className="seg-btn"
                aria-pressed={range === key}
                onClick={() => setRange(key)}
              >
                {label}
              </button>
            ))}
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="min-block-size-[2rem] px-2.5"
            isLoading={refreshing}
            onClick={() => void handleRefresh()}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Làm mới</span>
          </Button>
        </div>
      </div>

      {/* (1) TÌNH TRẠNG HỆ THỐNG & CẢNH BÁO */}
      <div className="surface-card p-3 flex flex-col gap-2.5" aria-label="Tình trạng hệ thống">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            {servicePills.map((svc) => (
              <span key={svc.name} className={`svc-pill is-${svc.state}`}>
                <span className="svc-dot" aria-hidden="true" />
                {svc.name}: {svc.text}
              </span>
            ))}
          </div>
          <Link
            to="/commerce-monitoring"
            className="shrink-0 whitespace-nowrap text-xs font-semibold text-[var(--accent)] no-underline hover:underline"
          >
            Giám sát chi tiết →
          </Link>
        </div>

        {hasOutage ? (
          <div className="flex flex-wrap sm:flex-nowrap items-center justify-between gap-2 rounded-lg border border-[var(--error-border)] bg-[var(--error-bg)] px-3 py-2 text-xs text-[var(--error-fg)]">
            <span className="min-w-0">
              <strong>Cảnh báo dịch vụ:</strong> Phát hiện dịch vụ đang lỗi hoặc mất kết nối ({okServicesCount}/6 dịch vụ OK). Vui lòng kiểm tra trạng thái stack.
            </span>
            <Link
              to="/commerce-monitoring"
              className="shrink-0 whitespace-nowrap rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-2.5 py-1 text-[11px] font-semibold text-[var(--text-primary)] no-underline hover:bg-[var(--bg-subtle)]"
            >
              Kiểm tra ngay
            </Link>
          </div>
        ) : null}
      </div>

      {/* (2) 5 THẺ KPI TỔNG QUAN */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-5 gap-3" aria-label="Chỉ số tổng quan">
        <Link to="/commerce-orders" className="kpi-filter-card flex flex-col gap-1 no-underline text-inherit">
          <div className="text-[11px] font-semibold text-[var(--text-muted)]">Số đơn Commerce</div>
          <div className="text-xl font-extrabold tabular-nums">
            {ordersQuery.isPending ? '—' : formatNumber(rangeMetrics.count)}
          </div>
          <div className="text-[11px] font-medium text-[var(--text-primary)]">
            {formatNumber(monitoring?.placed_orders ?? rangeMetrics.count)} đã phát sinh đặt hàng
          </div>
          <div className="text-[10px] text-[var(--text-muted)] tabular-nums">
            {rangeLabel} · {updatedLabel}
          </div>
        </Link>

        <Link to="/commerce-orders" className="kpi-filter-card flex flex-col gap-1 no-underline text-inherit">
          <div className="text-[11px] font-semibold text-[var(--text-muted)]">Doanh thu gộp</div>
          <div className="text-xl font-extrabold tabular-nums">
            {ordersQuery.isPending ? '—' : formatBRLMinor(rangeMetrics.revenueMinor)}
          </div>
          <div className="text-[11px] font-medium text-[var(--text-primary)] tabular-nums">
            TB {rangeMetrics.aovMinor !== null ? formatBRLMinor(rangeMetrics.aovMinor) : '—'} / đơn
          </div>
          <div className="text-[10px] text-[var(--text-muted)] tabular-nums">
            {rangeLabel} · {updatedLabel}
          </div>
        </Link>

        <Link to="/commerce-orders" className="kpi-filter-card flex flex-col gap-1 no-underline text-inherit">
          <div className="text-[11px] font-semibold text-[var(--text-muted)]">Thanh toán thành công</div>
          <div className="text-xl font-extrabold tabular-nums">
            {rangeMetrics.successRate !== null ? `${rangeMetrics.successRate}%` : '—'}
          </div>
          <div className="text-[11px] font-medium text-[var(--text-primary)] tabular-nums">
            {rangeMetrics.succeeded}/{rangeMetrics.count} · {rangeMetrics.failed} lỗi TT
          </div>
          <div className="text-[10px] text-[var(--text-muted)] tabular-nums">
            {rangeLabel} · {updatedLabel}
          </div>
        </Link>

        <Link
          to="/commerce-orders"
          className={`kpi-filter-card flex flex-col gap-1 no-underline text-inherit ${
            confirmedCount > 0 ? 'border-[var(--warning-border)]' : ''
          }`}
        >
          <div className="text-[11px] font-semibold text-[var(--text-muted)]">Đơn cần xử lý</div>
          <div className="text-xl font-extrabold tabular-nums">
            {monitoring ? formatNumber(confirmedCount + issueCount) : '—'}
          </div>
          <div className="text-[11px] font-medium text-[var(--warning)] tabular-nums">
            {confirmedCount} chờ bàn giao · {shippedCount} đang giao
          </div>
          <div className="text-[10px] text-[var(--text-muted)] tabular-nums">
            Hiện tại · {updatedLabel}
          </div>
        </Link>

        <Link
          to="/catalog"
          className={`kpi-filter-card flex flex-col gap-1 no-underline text-inherit ${
            (oosTotal ?? 0) > 0 ? 'border-[var(--error-border)]' : ''
          }`}
        >
          <div className="text-[11px] font-semibold text-[var(--text-muted)]">Sản phẩm hết hàng</div>
          <div className="text-xl font-extrabold tabular-nums text-[var(--error)]">
            {oosTotal !== null ? formatNumber(oosTotal) : '—'}
          </div>
          <div className="text-[11px] font-medium text-[var(--error)] tabular-nums">
            Trên {kpiAllProducts.data?.total_matching !== undefined && kpiAllProducts.data.total_matching !== null
              ? formatNumber(kpiAllProducts.data.total_matching)
              : '—'}{' '}
            listing
          </div>
          <div className="text-[10px] text-[var(--text-muted)] tabular-nums">
            Hiện tại · {updatedLabel}
          </div>
        </Link>
      </div>

      {/* (3) BIỂU ĐỒ ĐƠN HÀNG & DOANH THU + TRẠNG THÁI */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <div className="surface-card p-4 xl:col-span-8 flex flex-col gap-3">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="flex flex-col gap-0.5">
              <h2 className="m-0 text-sm font-bold">Đơn hàng &amp; doanh thu theo thời gian</h2>
              <p className="m-0 text-[11px] text-[var(--text-muted)]">
                Tổng hợp từ dữ liệu đơn thực tế · {rangeLabel} · Tiền tệ BRL
                {partialOrdersSample ? ' (50 đơn mới nhất)' : ''}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <div className="seg-group" role="group" aria-label="Chế độ biểu đồ">
                {([
                  ['both', 'Kết hợp'],
                  ['revenue', 'Doanh thu'],
                  ['orders', 'Số đơn'],
                ] as const).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    className="seg-btn"
                    aria-pressed={chartMode === key}
                    onClick={() => setChartMode(key)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <Link
                to="/commerce-orders"
                className="shrink-0 whitespace-nowrap text-xs font-semibold text-[var(--accent)] no-underline hover:underline"
              >
                Đơn hàng →
              </Link>
            </div>
          </div>

          <OrdersRevenueSvg points={series} mode={chartMode} />

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-color)] pt-2 text-[11px] text-[var(--text-muted)]">
            <div className="flex items-center gap-4">
              <span className="inline-flex items-center gap-1.5">
                <span
                  className="inline-block h-2.5 w-2.5 rounded-sm border border-[var(--accent)]"
                  style={{ background: 'color-mix(in srgb, var(--accent) 28%, transparent)' }}
                />
                Doanh thu (BRL)
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block h-0.5 w-4 rounded-full bg-sky-600" />
                Số đơn hàng
              </span>
            </div>
            <span>
              {partialOrdersSample
                ? 'Đang tính trên 50 đơn mới nhất (chưa có endpoint chuỗi thời gian toàn cục).'
                : `Bao phủ toàn bộ ${allOrders.length} đơn Commerce hiện có.`}
            </span>
          </div>
        </div>

        <div className="surface-card p-4 xl:col-span-4 flex flex-col gap-3">
          <div className="flex items-start justify-between gap-2">
            <div className="flex flex-col gap-0.5">
              <h2 className="m-0 text-sm font-bold">Trạng thái đơn &amp; thanh toán</h2>
              <p className="m-0 text-[11px] text-[var(--text-muted)]">
                Từ <code>order_status_counts</code> (toàn cục)
              </p>
            </div>
            <Link
              to="/commerce-orders"
              className="shrink-0 whitespace-nowrap text-xs font-semibold text-[var(--accent)] no-underline hover:underline"
            >
              Xem list →
            </Link>
          </div>

          <div className="flex flex-col gap-2.5">
            {statusRows.map((row) => {
              const pct = Math.round((row.count / totalForBars) * 100)
              return (
                <div key={row.label} className="flex flex-col gap-1">
                  <div className="flex items-center justify-between text-xs">
                    <span>{row.label}</span>
                    <span className="tabular-nums font-bold">
                      {row.count}{' '}
                      <span className="font-normal text-[var(--text-muted)]">({pct}%)</span>
                    </span>
                  </div>
                  <div className="meter-track" style={{ height: '0.36rem' }}>
                    <div
                      className="meter-seg"
                      style={{ width: `${pct}%`, background: row.color }}
                    />
                  </div>
                </div>
              )
            })}
          </div>

          <div className="mt-auto border-t border-[var(--border-color)] pt-3 flex flex-col gap-2">
            <div className="flex items-center justify-between text-[11px] font-bold uppercase tracking-wide text-[var(--text-muted)]">
              <span>Thanh toán ({rangeLabel})</span>
              <span className="tabular-nums text-[var(--success)]">
                {rangeMetrics.successRate !== null ? `${rangeMetrics.successRate}% thành công` : '—'}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div className="flex items-center justify-between rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 px-2.5 py-1.5">
                <span className="text-[var(--text-muted)]">Thành công</span>
                <Badge tone="success" className="tabular-nums px-2 py-0">{rangeMetrics.succeeded}</Badge>
              </div>
              <div className="flex items-center justify-between rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 px-2.5 py-1.5">
                <span className="text-[var(--text-muted)]">Đang chờ</span>
                <Badge tone="accent" className="tabular-nums px-2 py-0">{rangeMetrics.pending}</Badge>
              </div>
              <div className="flex items-center justify-between rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 px-2.5 py-1.5">
                <span className="text-[var(--text-muted)]">Thất bại</span>
                <Badge tone="error" className="tabular-nums px-2 py-0">{rangeMetrics.failed}</Badge>
              </div>
              <div className="flex items-center justify-between rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 px-2.5 py-1.5">
                <span className="text-[var(--text-muted)]">Hoàn tiền</span>
                <Badge tone="warning" className="tabular-nums px-2 py-0">{rangeMetrics.refunded}</Badge>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* (4) VIỆC CẦN XỬ LÝ */}
      <div className="surface-card overflow-hidden p-0 flex flex-col">
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 pt-3 pb-2">
          <div className="flex items-center gap-2">
            <h2 className="m-0 text-sm font-bold">Việc cần xử lý</h2>
            <Badge tone={actionTasks.some((t) => t.prio === 'Cao') ? 'warning' : 'success'} className="tabular-nums">
              {actionTasks.length} mục
            </Badge>
          </div>
          <span className="text-[11px] text-[var(--text-muted)]">
            Tổng hợp trực tiếp từ đơn chờ bàn giao, thanh toán lỗi, kho hết/thấp và cảnh báo hệ thống
          </span>
        </div>

        <div role="tablist" aria-label="Lọc việc cần xử lý" className="sc-status-tablist border-b border-[var(--border-color)]">
          {([
            ['all', 'Tất cả'],
            ['order', 'Đơn cần giao'],
            ['payment', 'TT lỗi / chờ'],
            ['inventory', 'Tồn kho'],
            ['system', 'Hệ thống / AI'],
          ] as const).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={taskTab === key}
              className="sc-status-tab"
              onClick={() => setTaskTab(key)}
            >
              <span>{label}</span>
              <span
                className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold tabular-nums ${
                  taskTab === key
                    ? 'bg-[var(--warm-accent)] text-[var(--accent)]'
                    : 'bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                }`}
              >
                {countForTab(key)}
              </span>
            </button>
          ))}
        </div>

        {filteredTasks.length === 0 ? (
          <div className="px-4 py-6 text-center text-xs text-[var(--text-muted)]">
            Không có mục cần xử lý trong nhóm này.
          </div>
        ) : (
          <div className="catalog-table-wrap">
            <table className="catalog-grid-table">
              <thead>
                <tr>
                  <th scope="col" className="w-24 pl-4">Mức độ</th>
                  <th scope="col" className="w-32">Nhóm</th>
                  <th scope="col">Nội dung cần xử lý</th>
                  <th scope="col" className="w-36">Thời gian</th>
                  <th scope="col" className="w-32 pr-4 text-right">Hành động</th>
                </tr>
              </thead>
              <tbody>
                {filteredTasks.map((task) => (
                  <tr key={task.id}>
                    <td className="pl-4">
                      <Badge tone={task.prioTone} className="px-2 py-0 text-[10px]">{task.prio}</Badge>
                    </td>
                    <td className="font-semibold whitespace-nowrap">{task.group}</td>
                    <td>{task.desc}</td>
                    <td className="whitespace-nowrap text-xs text-[var(--text-muted)] tabular-nums">{task.time}</td>
                    <td className="pr-4 text-right whitespace-nowrap">
                      <Link
                        to={task.to}
                        className="inline-flex items-center justify-center rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-2.5 py-1 text-xs font-semibold text-[var(--text-primary)] no-underline hover:bg-[var(--bg-subtle)]"
                      >
                        {task.cta}
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* (5) HÀNG 3 CỘT: TỒN KHO · GIÁM SÁT RỦI RO AI · TÀI KHOẢN & NHÀ BÁN */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Module 4: Sản phẩm & tồn kho */}
        <article className="surface-card p-4 flex flex-col gap-3">
          <div className="flex items-start justify-between gap-2">
            <div className="flex flex-col gap-0.5">
              <h2 className="m-0 text-sm font-bold">Sản phẩm &amp; tồn kho</h2>
              <span className="text-[11px] text-[var(--text-muted)]">Từ Catalog Admin API</span>
            </div>
            <Link
              to="/catalog"
              className="shrink-0 whitespace-nowrap text-xs font-semibold text-[var(--accent)] no-underline hover:underline"
            >
              Mở Catalog →
            </Link>
          </div>

          <div className="grid grid-cols-3 gap-2 text-center">
            <div className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 p-2">
              <div className="text-[10px] font-semibold text-[var(--text-muted)]">Đang bán</div>
              <div className="text-base font-extrabold tabular-nums">
                {kpiVisibleProducts.data?.total_matching != null
                  ? formatNumber(kpiVisibleProducts.data.total_matching)
                  : '—'}
              </div>
            </div>
            <div className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 p-2">
              <div className="text-[10px] font-semibold text-[var(--text-muted)]">Đã ẩn</div>
              <div className="text-base font-extrabold tabular-nums">
                {kpiHiddenProducts.data?.total_matching != null
                  ? formatNumber(kpiHiddenProducts.data.total_matching)
                  : '—'}
              </div>
            </div>
            <div className="rounded-lg border border-[var(--error-border)] bg-[var(--error-bg)]/60 p-2">
              <div className="text-[10px] font-semibold text-[var(--error)]">Hết hàng</div>
              <div className="text-base font-extrabold tabular-nums text-[var(--error)]">
                {oosTotal !== null ? formatNumber(oosTotal) : '—'}
              </div>
            </div>
          </div>

          <div className="flex flex-col gap-1.5">
            <div className="flex items-center justify-between gap-2 text-[11px] text-[var(--text-muted)]">
              <span>Phân bố tồn (mẫu 20)</span>
              <span className="font-semibold tabular-nums whitespace-nowrap text-[var(--text-primary)]">
                Tồn thấp ≤5: {lowStockSample.length} SKU
              </span>
            </div>
            <div className="meter-track" aria-label="Phân bố tồn kho mẫu">
              <div className="meter-seg" style={{ width: `${invOkPct}%`, background: 'var(--success)' }} />
              <div className="meter-seg" style={{ width: `${invLowPct}%`, background: 'var(--warning)' }} />
              <div className="meter-seg" style={{ width: `${invOosPct}%`, background: 'var(--error)' }} />
            </div>
          </div>

          <div className="mt-auto border-t border-[var(--border-color)] pt-2.5 flex flex-col gap-1.5">
            <div className="text-[11px] font-bold uppercase tracking-wide text-[var(--text-muted)]">
              Biến động tồn gần đây (mẫu)
            </div>
            {recentInvMoves.length === 0 ? (
              <p className="m-0 text-xs text-[var(--text-muted)]">
                Chưa có điều chỉnh tồn kho nào trên 3 SKU mẫu.
              </p>
            ) : (
              <ul className="m-0 p-0 list-none flex flex-col gap-1.5 text-xs">
                {recentInvMoves.map(({ entry, sku, name }) => (
                  <li key={entry.audit_id} className="flex items-center justify-between gap-2">
                    <span className="truncate">
                      {name} <span className="font-mono text-[10px] text-[var(--text-muted)]">· {shortId(sku, 4, 4)}</span>
                    </span>
                    <Badge tone={entry.delta >= 0 ? 'success' : 'warning'} className="tabular-nums px-1.5 py-0 text-[10px]">
                      {entry.delta > 0 ? `+${entry.delta}` : entry.delta}
                    </Badge>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </article>

        {/* Module 6: Giám sát rủi ro AI */}
        <article className="surface-card p-4 flex flex-col gap-3">
          <div className="flex items-start justify-between gap-2">
            <div className="flex flex-col gap-0.5">
              <h2 className="m-0 text-sm font-bold">Giám sát rủi ro AI</h2>
              <span className="text-[11px] text-[var(--text-muted)]">
                Scenario A · <code>/admin/monitoring</code>
              </span>
            </div>
            <Link
              to="/commerce-risk"
              className="shrink-0 whitespace-nowrap text-xs font-semibold text-[var(--accent)] no-underline hover:underline"
            >
              Xem rủi ro →
            </Link>
          </div>

          <div className="grid grid-cols-2 gap-2 text-xs">
            <div className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 p-2 flex flex-col gap-0.5">
              <span className="text-[10px] text-[var(--text-muted)]">Đã chấm điểm</span>
              <strong className="text-sm tabular-nums">
                {riskSummary.scored} / {riskSummary.total} đơn
              </strong>
              <span className="text-[10px] font-mono text-[var(--text-muted)]">
                Ngưỡng: {riskSummary.thresholdPct !== null ? `${riskSummary.thresholdPct}%` : '—'}
              </span>
            </div>
            <div className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 p-2 flex flex-col gap-0.5">
              <span className="text-[10px] text-[var(--text-muted)]">Chờ / Retry / Stuck</span>
              <strong className="text-sm tabular-nums">
                {monitoring?.pending_risk_events ?? '—'} / {monitoring?.retrying_risk_events ?? '—'} /{' '}
                {monitoring?.stuck_risk_events ?? '—'}
              </strong>
              <span className="text-[10px] text-[var(--text-muted)]">
                Unavailable: {monitoring?.risk_status_counts?.UNAVAILABLE ?? 0}
              </span>
            </div>
          </div>

          <div className="flex flex-col gap-1.5">
            <div className="flex items-center justify-between gap-2 text-[11px]">
              <span className="text-[var(--text-muted)]">
                Phân bố ({riskSummary.total} đơn gần nhất)
              </span>
              <Badge tone="neutral" className="px-1.5 py-0 text-[10px]">
                {monitoring?.scoring_bundle_evidence ?? riskSummary.sampleEvidence ?? 'Chưa nạp'}
              </Badge>
            </div>
            <div className="meter-track" aria-label="Phân bố mức rủi ro">
              <div className="meter-seg" style={{ width: `${highPct}%`, background: 'var(--error)' }} />
              <div className="meter-seg" style={{ width: `${medPct}%`, background: 'var(--warning)' }} />
              <div className="meter-seg" style={{ width: `${lowPct}%`, background: 'var(--success)' }} />
            </div>
            <div className="flex justify-between text-[10.5px] tabular-nums text-[var(--text-muted)]">
              <span><strong className="text-[var(--error)]">Cao: {riskSummary.high}</strong></span>
              <span><strong className="text-[var(--warning)]">TB: {riskSummary.medium}</strong></span>
              <span><strong className="text-[var(--success)]">Thấp: {riskSummary.low}</strong></span>
            </div>
          </div>

          <div className="mt-auto border-t border-[var(--border-color)] pt-2 font-mono text-[10.5px] text-[var(--text-muted)] break-all">
            bundle: {monitoring?.scoring_bundle_model_id ? shortId(monitoring.scoring_bundle_model_id, 18, 8) : monitoring?.scoring_bundle_status ?? '—'}
          </div>
        </article>

        {/* Module 5: Tài khoản & nhà bán */}
        <article className="surface-card p-4 flex flex-col gap-3">
          <div className="flex items-start justify-between gap-2">
            <div className="flex flex-col gap-0.5">
              <h2 className="m-0 text-sm font-bold">Tài khoản &amp; nhà bán</h2>
              <span className="text-[11px] text-[var(--text-muted)]">
                Từ <code>/admin/customers</code> &amp; <code>options</code>
              </span>
            </div>
            <Link
              to="/customers"
              className="shrink-0 whitespace-nowrap text-xs font-semibold text-[var(--accent)] no-underline hover:underline"
            >
              Tài khoản →
            </Link>
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <div className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 p-3 flex flex-col gap-0.5">
              <span className="text-[10.5px] font-semibold text-[var(--text-muted)]">Tổng tài khoản</span>
              <strong className="text-xl tabular-nums">{formatNumber(accountSummary.total)}</strong>
              <span className="text-[10.5px] text-[var(--success)] tabular-nums">
                {accountSummary.active} hoạt động · {accountSummary.blocked} khóa
              </span>
            </div>
            <div className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 p-3 flex flex-col gap-0.5">
              <span className="text-[10.5px] font-semibold text-[var(--text-muted)]">Nhà bán (Sellers)</span>
              <strong className="text-xl tabular-nums">
                {optionsQuery.data ? formatNumber(optionsQuery.data.sellers.length) : '—'}
              </strong>
              <span className="text-[10.5px] text-[var(--text-muted)] tabular-nums">
                {optionsQuery.data ? `${optionsQuery.data.categories.length} ngành hàng` : '—'}
              </span>
            </div>
          </div>

          <div className="flex flex-col gap-1.5 text-xs">
            <div className="text-[11px] font-bold uppercase tracking-wide text-[var(--text-muted)]">
              Phân bố role tài khoản
            </div>
            <div className="flex flex-wrap gap-1.5">
              <Badge tone="accent" className="tabular-nums">ADMIN: {accountSummary.roles.ADMIN ?? 0}</Badge>
              <Badge tone="success" className="tabular-nums">RESEARCHER: {accountSummary.roles.RESEARCHER ?? 0}</Badge>
              <Badge tone="neutral" className="tabular-nums">USER: {accountSummary.roles.USER ?? 0}</Badge>
              <Badge tone="neutral" className="tabular-nums">STAFF: {accountSummary.roles.STAFF ?? 0}</Badge>
            </div>
          </div>

          <div className="mt-auto border-t border-[var(--border-color)] pt-2.5 flex items-center justify-between gap-2 text-xs">
            <span className="text-[var(--text-muted)]">
              Tài khoản mới (7 ngày):{' '}
              <strong className="tabular-nums text-[var(--text-primary)]">{accountSummary.new7d}</strong>
            </span>
            <Link
              to="/sellers"
              className="shrink-0 whitespace-nowrap font-semibold text-[var(--accent)] no-underline hover:underline"
            >
              Nhà bán →
            </Link>
          </div>
        </article>
      </div>

      {/* (6) HÀNG 2 CỘT CUỐI: NGUỒN OLIST/BATCH & AUDIT GẦN ĐÂY */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <article className="surface-card p-4 xl:col-span-5 flex flex-col gap-3">
          <div className="flex items-start justify-between gap-2">
            <div className="flex flex-col gap-0.5">
              <h2 className="m-0 text-sm font-bold">Nguồn Olist &amp; Phân tích batch</h2>
              <span className="text-[11px] text-[var(--text-muted)]">PySpark · R · Kiểm soát provenance</span>
            </div>
            <Link
              to="/source-review"
              className="shrink-0 whitespace-nowrap text-xs font-semibold text-[var(--accent)] no-underline hover:underline"
            >
              Duyệt nguồn →
            </Link>
          </div>

          <dl className="m-0 flex flex-col gap-2 text-xs">
            <div className="flex items-center justify-between gap-2 border-b border-[var(--border-color)] pb-2">
              <dt className="text-[var(--text-muted)]">Trạng thái nguồn Olist</dt>
              <dd className="m-0">
                <Badge
                  tone={
                    manifest?.approval_status === 'APPROVED'
                      ? 'success'
                      : manifest?.integrity_error
                        ? 'error'
                        : 'warning'
                  }
                >
                  {manifest?.approval_status ?? (manifestQuery.data?.available ? 'Chưa rõ' : 'Chưa có manifest')}
                </Badge>
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2 border-b border-[var(--border-color)] pb-2">
              <dt className="text-[var(--text-muted)]">Lần chạy PySpark gần nhất</dt>
              <dd className="m-0 font-mono text-[11px]">
                {batch?.available ? `${shortId(batch.run_id ?? 'run', 12, 4)} · ${formatClock(batch.generated_at)}` : 'Chưa có'}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2 border-b border-[var(--border-color)] pb-2">
              <dt className="text-[var(--text-muted)]">Lỗi đối soát nguồn / snapshot</dt>
              <dd className="m-0 tabular-nums font-semibold">
                {batch?.source_integrity
                  ? `${(batch.source_integrity.invalid_source_system_placed_orders ?? 0) + (batch.source_integrity.ambiguous_order_snapshot_placed_orders ?? 0)} lỗi · ${batch.source_integrity.unknown_input_kind_placed_orders ?? 0} nguồn lạ`
                  : '—'}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-[var(--text-muted)]">Webhook bị từ chối (24h)</dt>
              <dd className="m-0 tabular-nums font-semibold">
                {monitoring?.rejected_payment_webhooks_24h === null ||
                monitoring?.rejected_payment_webhooks_24h === undefined
                  ? '—'
                  : monitoring.rejected_payment_webhooks_24h}
              </dd>
            </div>
          </dl>

          <div className="mt-auto flex flex-wrap gap-2 border-t border-[var(--border-color)] pt-2.5">
            <Link
              to="/commerce-monitoring"
              className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs font-semibold text-[var(--text-primary)] no-underline hover:bg-[var(--bg-subtle)]"
            >
              Báo cáo batch chi tiết
            </Link>
            <Link
              to="/reports"
              className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs font-semibold text-[var(--text-primary)] no-underline hover:bg-[var(--bg-subtle)]"
            >
              Xuất CSV tổng hợp
            </Link>
          </div>
        </article>

        <article className="surface-card p-4 xl:col-span-7 flex flex-col gap-3">
          <div className="flex items-start justify-between gap-2">
            <div className="flex flex-col gap-0.5">
              <h2 className="m-0 text-sm font-bold">Hoạt động Admin gần đây (Audit)</h2>
              <span className="text-[11px] text-[var(--text-muted)]">
                Hợp nhất từ Catalog, Inventory, Order, Role &amp; Source Manifest (các bản ghi mẫu gần nhất)
              </span>
            </div>
            <Link
              to="/source-review"
              className="shrink-0 whitespace-nowrap text-xs font-semibold text-[var(--accent)] no-underline hover:underline"
            >
              Xem audit →
            </Link>
          </div>

          {unifiedAudit.length === 0 ? (
            <p className="m-0 py-6 text-center text-xs text-[var(--text-muted)]">
              Chưa ghi nhận thao tác quản trị nào trong các bản ghi gần nhất.
            </p>
          ) : (
            <ol className="m-0 p-0 list-none flex flex-col gap-2.5 text-xs">
              {unifiedAudit.map((entry, idx) => (
                <li
                  key={entry.id}
                  className={`flex items-start justify-between gap-3 ${
                    idx < unifiedAudit.length - 1 ? 'border-b border-[var(--border-color)] pb-2.5' : ''
                  }`}
                >
                  <div className="flex items-start gap-2.5 min-w-0">
                    <span
                      className="mt-1.5 h-2 w-2 rounded-full shrink-0"
                      style={{ background: entry.dotColor }}
                      aria-hidden="true"
                    />
                    <div className="flex flex-col gap-0.5 min-w-0">
                      <div>
                        <strong>{entry.actorRole}</strong> {entry.summary}
                      </div>
                      <div className="text-[11px] text-[var(--text-muted)]">
                        {shortId(entry.actorId, 6, 4)} · {entry.domain} ·{' '}
                        <span className="font-mono">trace: {shortId(entry.correlationId, 6, 4)}</span>
                      </div>
                    </div>
                  </div>
                  <span className="shrink-0 tabular-nums text-[11px] text-[var(--text-muted)]">
                    {formatDateTime(entry.occurredAt)}
                  </span>
                </li>
              ))}
            </ol>
          )}
        </article>
      </div>
    </section>
  )
}
