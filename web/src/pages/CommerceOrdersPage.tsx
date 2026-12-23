import {
  keepPreviousData,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import {
  AlertTriangle,
  Download,
  MoreHorizontal,
  RefreshCw,
  Search,
} from 'lucide-react'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  commerceApi,
  type CommerceAdminOrderDetail,
  type CommerceOrder,
  type CommerceRisk,
} from '../api/commerce'
import { CommerceError, LoadingList, PageControls } from '../components/CommerceList'
import {
  BulkAssignModal,
  OrderDetailDrawer,
  RiskLegendModal,
  type OrderDrawerTab,
} from '../components/OrderDrawers'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { usePagination } from '../hooks/usePagination'
import {
  PAYMENT_STATUS_LABELS,
  describeDeliveryEta,
  exportOrdersCsv,
  formatRiskPercent,
  formatShortDateTime,
  getEffectiveThreshold,
  getRiskTier,
  shortId,
} from '../lib/commerceOrders'
import { formatBRLMinor } from '../lib/format'
import { commerceOrderStatusLabels } from '../lib/labels'

type StatusTab = 'all' | 'CONFIRMED' | 'SHIPPED' | 'DELIVERED' | 'PENDING' | 'ISSUES'
type RiskFilter = '' | 'high' | 'medium' | 'low' | 'pending'
type SortMode = 'newest' | 'risk_desc' | 'total_desc'

function orderMatchesTab(order: CommerceOrder, tab: StatusTab): boolean {
  if (tab === 'all') return true
  if (tab === 'CONFIRMED') return order.status === 'CONFIRMED'
  if (tab === 'SHIPPED') return order.status === 'SHIPPED'
  if (tab === 'DELIVERED') return order.status === 'DELIVERED'
  if (tab === 'PENDING') {
    return order.status === 'PENDING_RESERVATION' || order.status === 'PENDING_PAYMENT'
  }
  return (
    order.status === 'PAYMENT_FAILED' ||
    order.status === 'CANCELLED' ||
    order.status === 'CANCELLATION_PENDING'
  )
}

function orderStatusTone(status: CommerceOrder['status']) {
  if (status === 'DELIVERED') return 'success' as const
  if (status === 'CANCELLED' || status === 'PAYMENT_FAILED' || status === 'CANCELLATION_PENDING') {
    return 'error' as const
  }
  if (status === 'SHIPPED') return 'warning' as const
  return 'accent' as const
}

function paymentTextClass(status: CommerceOrder['payment_status']): string {
  if (status === 'SUCCEEDED') return 'text-[var(--success)]'
  if (status === 'FAILED') return 'text-[var(--error)]'
  if (status === 'REFUNDED') return 'text-[var(--warning)]'
  return 'text-[var(--text-muted)]'
}

export function CommerceOrdersPage() {
  const client = useQueryClient()
  const pagination = usePagination('')
  const { page, limit } = pagination

  const [activeTab, setActiveTab] = useState<StatusTab>('all')
  const [searchQuery, setSearchQuery] = useState('')
  const [riskFilter, setRiskFilter] = useState<RiskFilter>('')
  const [paymentFilter, setPaymentFilter] = useState('')
  const [sortMode, setSortMode] = useState<SortMode>('newest')
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [drawerState, setDrawerState] = useState<{
    order: CommerceOrder
    tab: OrderDrawerTab
  } | null>(null)
  const [assignModalOrders, setAssignModalOrders] = useState<CommerceOrder[] | null>(null)
  const [legendOpen, setLegendOpen] = useState(false)
  const [bulkShipping, setBulkShipping] = useState(false)
  const [toast, setToast] = useState<string | null>(null)
  const [menuOrder, setMenuOrder] = useState<CommerceOrder | null>(null)

  const toastTimerRef = useRef<number | null>(null)
  const menuPopoverRef = useRef<HTMLUListElement>(null)
  const menuId = useId()
  const tableCaptionId = useId()

  useEffect(() => {
    return () => {
      if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current)
    }
  }, [])

  const showToast = (msg: string) => {
    setToast(msg)
    if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current)
    toastTimerRef.current = window.setTimeout(() => setToast(null), 3200)
  }

  const ordersQuery = useQuery({
    queryKey: ['commerce-admin-orders', page, limit],
    queryFn: () => commerceApi.adminOrders(page, limit),
    placeholderData: keepPreviousData,
  })

  const pageItems = useMemo(() => ordersQuery.data?.items ?? [], [ordersQuery.data?.items])
  const totalMatching = ordersQuery.data?.total_matching ?? null

  // Fetch exact per-order risk assessments and details for the visible page rows
  const riskById = useQueries({
    queries: pageItems.map((order) => ({
      queryKey: ['commerce-order-risk', order.order_id],
      queryFn: () => commerceApi.adminOrderRisk(order.order_id),
      staleTime: 30_000,
    })),
    combine: (results) => {
      const map = new Map<string, { data: CommerceRisk | undefined; loading: boolean; error: boolean }>()
      pageItems.forEach((order, index) => {
        const q = results[index]
        map.set(order.order_id, {
          data: q?.data,
          loading: Boolean(q?.isPending),
          error: Boolean(q?.isError),
        })
      })
      return map
    },
  })

  const detailById = useQueries({
    queries: pageItems.map((order) => ({
      queryKey: ['commerce-admin-order', order.order_id],
      queryFn: () => commerceApi.adminOrder(order.order_id),
      staleTime: 30_000,
    })),
    combine: (results) => {
      const map = new Map<string, CommerceAdminOrderDetail | undefined>()
      pageItems.forEach((order, index) => {
        map.set(order.order_id, results[index]?.data)
      })
      return map
    },
  })

  const rowTransition = useMutation({
    mutationFn: ({ orderId, action }: { orderId: string; action: 'ship' | 'deliver' | 'cancel' }) =>
      commerceApi.fulfillment(orderId, action),
    onSuccess: async (updated, vars) => {
      client.setQueryData(['commerce-admin-order', vars.orderId], updated)
      await Promise.all([
        client.invalidateQueries({ queryKey: ['commerce-admin-orders'] }),
        client.invalidateQueries({ queryKey: ['commerce-order-risk', vars.orderId] }),
        client.invalidateQueries({ queryKey: ['commerce-admin-order-events', vars.orderId] }),
        client.invalidateQueries({ queryKey: ['commerce-admin-order-audit', vars.orderId] }),
      ])
      const text =
        vars.action === 'ship'
          ? 'Đã bàn giao vận chuyển'
          : vars.action === 'deliver'
            ? 'Đã xác nhận giao hàng'
            : 'Đã hủy & hoàn tiền'
      showToast(`${text}: ${shortId(vars.orderId)}.`)
    },
    onError: () => {
      showToast('Không cập nhật được trạng thái đơn. Vui lòng thử lại.')
    },
  })

  // Page-scoped counts (honestly labeled when totalMatching > pageItems.length)
  const counts = useMemo(() => {
    let confirmed = 0
    let shipped = 0
    let delivered = 0
    let pending = 0
    let issues = 0
    let highRisk = 0
    let sumMinor = 0

    for (const order of pageItems) {
      sumMinor += order.total_minor
      if (order.status === 'CONFIRMED') confirmed += 1
      else if (order.status === 'SHIPPED') shipped += 1
      else if (order.status === 'DELIVERED') delivered += 1
      else if (order.status === 'PENDING_RESERVATION' || order.status === 'PENDING_PAYMENT') pending += 1
      else issues += 1

      const risk = riskById.get(order.order_id)?.data
      if (getRiskTier(risk) === 'high') highRisk += 1
    }

    return { confirmed, shipped, delivered, pending, issues, highRisk, sumMinor }
  }, [pageItems, riskById])

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    const list = pageItems.filter((order) => {
      if (!orderMatchesTab(order, activeTab)) return false
      if (paymentFilter && order.payment_status !== paymentFilter) return false

      if (riskFilter) {
        const tier = getRiskTier(riskById.get(order.order_id)?.data)
        if (riskFilter === 'pending') {
          if (tier !== 'pending' && tier !== 'unavailable' && tier !== 'na') return false
        } else if (tier !== riskFilter) {
          return false
        }
      }

      if (q) {
        const detail = detailById.get(order.order_id)
        const haystack = [
          order.order_id,
          order.customer_id,
          detail?.address.recipient_name ?? '',
          detail?.address.state ?? '',
          ...order.items.map((item) => `${item.name} ${item.sku}`),
        ]
          .join(' ')
          .toLowerCase()
        if (!haystack.includes(q)) return false
      }
      return true
    })

    const sorted = [...list]
    if (sortMode === 'risk_desc') {
      sorted.sort((a, b) => {
        const sa = riskById.get(a.order_id)?.data?.calibrated_score ?? -1
        const sb = riskById.get(b.order_id)?.data?.calibrated_score ?? -1
        return sb - sa
      })
    } else if (sortMode === 'total_desc') {
      sorted.sort((a, b) => b.total_minor - a.total_minor)
    } else {
      sorted.sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
    }
    return sorted
  }, [pageItems, activeTab, paymentFilter, riskFilter, searchQuery, sortMode, riskById, detailById])

  const hasActiveFilter =
    activeTab !== 'all' || Boolean(searchQuery.trim()) || Boolean(riskFilter) || Boolean(paymentFilter) || sortMode !== 'newest'

  const selectedOrders = useMemo(
    () => filteredItems.filter((order) => selectedIds.has(order.order_id)),
    [filteredItems, selectedIds],
  )
  const allVisibleSelected = filteredItems.length > 0 && selectedOrders.length === filteredItems.length

  const resetFilters = () => {
    setActiveTab('all')
    setSearchQuery('')
    setRiskFilter('')
    setPaymentFilter('')
    setSortMode('newest')
    setSelectedIds(new Set())
  }

  const toggleHighRiskOnly = () => {
    if (riskFilter === 'high') {
      setRiskFilter('')
    } else {
      setActiveTab('all')
      setRiskFilter('high')
    }
    setSelectedIds(new Set())
  }

  const toggleSelect = (orderId: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(orderId)) next.delete(orderId)
      else next.add(orderId)
      return next
    })
  }

  const toggleSelectAll = () => {
    if (allVisibleSelected) setSelectedIds(new Set())
    else setSelectedIds(new Set(filteredItems.map((order) => order.order_id)))
  }

  const refreshAll = async () => {
    await Promise.all([
      client.invalidateQueries({ queryKey: ['commerce-admin-orders'] }),
      client.invalidateQueries({ queryKey: ['commerce-order-risk'] }),
      client.invalidateQueries({ queryKey: ['commerce-admin-order'] }),
    ])
    showToast('Đã làm mới danh sách đơn hàng.')
  }

  const handleBulkShip = async () => {
    const eligible = selectedOrders.filter((order) => order.status === 'CONFIRMED')
    if (!eligible.length) {
      showToast('Chỉ bàn giao được các đơn đang ở trạng thái Đã xác nhận.')
      return
    }
    setBulkShipping(true)
    const results = await Promise.allSettled(
      eligible.map((order) => commerceApi.fulfillment(order.order_id, 'ship')),
    )
    const ok = results.filter((r) => r.status === 'fulfilled').length
    const fail = results.length - ok
    await Promise.all([
      client.invalidateQueries({ queryKey: ['commerce-admin-orders'] }),
      ...eligible.map((o) =>
        client.invalidateQueries({ queryKey: ['commerce-admin-order', o.order_id] }),
      ),
    ])
    setBulkShipping(false)
    setSelectedIds(new Set())
    showToast(
      fail === 0
        ? `Đã bàn giao vận chuyển ${ok} đơn hàng.`
        : `Bàn giao xong: ${ok} thành công, ${fail} thất bại.`,
    )
  }

  const handleExport = (subset?: CommerceOrder[]) => {
    const source = subset && subset.length > 0 ? subset : filteredItems
    if (!source.length) {
      showToast('Không có dòng nào để xuất CSV.')
      return
    }
    exportOrdersCsv(
      `olist-commerce-orders-p${page}.csv`,
      source.map((order) => ({
        order,
        detail: detailById.get(order.order_id) ?? null,
        risk: riskById.get(order.order_id)?.data ?? null,
      })),
    )
    showToast(`Đã xuất ${source.length} đơn ra tệp CSV.`)
  }

  const openMenu = (order: CommerceOrder, trigger: HTMLButtonElement) => {
    setMenuOrder(order)
    const pop = menuPopoverRef.current
    if (!pop) return
    const rect = trigger.getBoundingClientRect()
    pop.style.position = 'fixed'
    pop.style.top = `${Math.min(window.innerHeight - 230, rect.bottom + 6)}px`
    pop.style.left = `${Math.max(12, Math.min(window.innerWidth - 220, rect.right - 208))}px`
    if (typeof pop.showPopover === 'function') pop.showPopover()
  }

  const closeMenu = () => {
    const pop = menuPopoverRef.current
    if (pop && typeof pop.hidePopover === 'function' && pop.matches(':popover-open')) {
      pop.hidePopover()
    }
  }

  const firstRow = totalMatching == null || filteredItems.length === 0 ? 0 : (page - 1) * limit + 1
  const lastRow =
    totalMatching == null
      ? filteredItems.length
      : Math.min((page - 1) * limit + filteredItems.length, totalMatching)

  const partialScope = totalMatching !== null && totalMatching > pageItems.length

  const tabs: Array<{ key: StatusTab; label: string; count: number }> = [
    { key: 'all', label: 'Tất cả', count: pageItems.length },
    { key: 'CONFIRMED', label: 'Chờ bàn giao', count: counts.confirmed },
    { key: 'SHIPPED', label: 'Đang giao', count: counts.shipped },
    { key: 'DELIVERED', label: 'Đã giao', count: counts.delivered },
    { key: 'PENDING', label: 'Chờ giữ/TT', count: counts.pending },
    { key: 'ISSUES', label: 'Hủy / Lỗi TT', count: counts.issues },
  ]

  return (
    <section className="flex flex-col gap-4">
      {/* SINGLE-ROW PAGE HEADER */}
      <div className="flex flex-wrap lg:flex-nowrap items-end justify-between gap-3">
        <div className="min-w-0 flex-1 flex flex-col gap-1">
          <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs text-[var(--text-muted)]">
            <span>Quản trị</span>
            <span aria-hidden="true">/</span>
            <span className="font-semibold text-[var(--text-primary)]">Đơn Commerce</span>
          </nav>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="m-0 text-2xl font-bold tracking-tight">Đơn Commerce</h1>
            <Badge tone="neutral" className="tabular-nums">
              {totalMatching ?? pageItems.length} đơn
            </Badge>
          </div>
          <p className="m-0 text-sm text-[var(--text-muted)]">
            Theo dõi thanh toán, giao vận và rủi ro đánh giá 1–2★ ngay trên danh sách.
          </p>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-pressed={riskFilter === 'high'}
            className={`min-block-size-[2rem] px-2.5 ${
              riskFilter === 'high'
                ? 'border-[var(--error)] bg-[var(--error-bg)] text-[var(--error-fg)]'
                : 'border-[var(--error-border)] text-[var(--error-fg)] hover:bg-[var(--error-bg)]'
            }`}
            onClick={toggleHighRiskOnly}
          >
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Lọc rủi ro cao ({counts.highRisk})</span>
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="min-block-size-[2rem] px-2.5"
            onClick={() => handleExport()}
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Xuất CSV</span>
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="min-block-size-[2rem] px-2.5"
            onClick={() => void refreshAll()}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Làm mới</span>
          </Button>
        </div>
      </div>

      {/* 5 CLICKABLE KPI SUMMARY CARDS */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <button
          type="button"
          className="kpi-filter-card"
          aria-pressed={activeTab === 'all' && !riskFilter}
          onClick={resetFilters}
        >
          <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-muted)]">
            <span>Tổng đơn</span>
            <span className="h-2 w-2 rounded-full bg-[var(--accent)]" aria-hidden="true" />
          </div>
          <div className="mt-1 text-2xl font-extrabold tabular-nums">
            {totalMatching ?? pageItems.length}
          </div>
          <div className="mt-0.5 text-[11px] font-medium text-[var(--text-muted)] tabular-nums">
            {formatBRLMinor(counts.sumMinor)}
            {partialScope ? ' (trang này)' : ''}
          </div>
        </button>

        <button
          type="button"
          className="kpi-filter-card"
          aria-pressed={activeTab === 'CONFIRMED' && !riskFilter}
          onClick={() => {
            setRiskFilter('')
            setActiveTab('CONFIRMED')
            setSelectedIds(new Set())
          }}
        >
          <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-muted)]">
            <span>Chờ bàn giao</span>
            <span className="h-2 w-2 rounded-full bg-sky-500" aria-hidden="true" />
          </div>
          <div className="mt-1 text-2xl font-extrabold tabular-nums">{counts.confirmed}</div>
          <div className="mt-0.5 text-[11px] font-medium text-sky-700 dark:text-sky-300">
            Cần giao &amp; phân công
          </div>
        </button>

        <button
          type="button"
          className="kpi-filter-card"
          aria-pressed={activeTab === 'SHIPPED' && !riskFilter}
          onClick={() => {
            setRiskFilter('')
            setActiveTab('SHIPPED')
            setSelectedIds(new Set())
          }}
        >
          <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-muted)]">
            <span>Đang giao</span>
            <span className="h-2 w-2 rounded-full bg-[var(--warning)]" aria-hidden="true" />
          </div>
          <div className="mt-1 text-2xl font-extrabold tabular-nums">{counts.shipped}</div>
          <div className="mt-0.5 text-[11px] font-medium text-[var(--warning)]">
            Theo dõi nhận hàng
          </div>
        </button>

        <button
          type="button"
          className="kpi-filter-card is-risk"
          aria-pressed={riskFilter === 'high'}
          onClick={toggleHighRiskOnly}
        >
          <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-muted)]">
            <span>Rủi ro 1–2★ cao</span>
            <span className="h-2 w-2 rounded-full bg-[var(--error)]" aria-hidden="true" />
          </div>
          <div className="mt-1 text-2xl font-extrabold tabular-nums text-[var(--error)]">
            {counts.highRisk}
          </div>
          <div className="mt-0.5 text-[11px] font-medium text-[var(--error)]">
            Điểm ≥ ngưỡng (ưu tiên)
          </div>
        </button>

        <button
          type="button"
          className="kpi-filter-card"
          aria-pressed={activeTab === 'ISSUES' && !riskFilter}
          onClick={() => {
            setRiskFilter('')
            setActiveTab('ISSUES')
            setSelectedIds(new Set())
          }}
        >
          <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-muted)]">
            <span>Lỗi TT / Hủy</span>
            <span className="h-2 w-2 rounded-full bg-[var(--text-muted)]" aria-hidden="true" />
          </div>
          <div className="mt-1 text-2xl font-extrabold tabular-nums">{counts.issues}</div>
          <div className="mt-0.5 text-[11px] font-medium text-[var(--text-muted)]">
            Kiểm tra hoàn tiền
          </div>
        </button>
      </div>

      {/* UNIFIED ORDERS WORKSPACE CARD */}
      <div className="surface-card overflow-hidden p-0">
        {/* Status Tabs */}
        <div
          role="tablist"
          aria-label="Lọc trạng thái đơn hàng"
          className="sc-status-tablist border-b border-[var(--border-color)]"
        >
          {tabs.map((tab) => (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={activeTab === tab.key}
              className="sc-status-tab"
              onClick={() => {
                setActiveTab(tab.key)
                setSelectedIds(new Set())
              }}
            >
              <span>{tab.label}</span>
              <span
                className={`rounded-full px-1.5 py-0.5 text-[11px] font-bold tabular-nums ${
                  activeTab === tab.key
                    ? 'bg-[var(--warm-accent)] text-[var(--accent)]'
                    : 'bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                }`}
              >
                {tab.count}
              </span>
            </button>
          ))}
        </div>

        {/* Single-row Filter Toolbar */}
        <div className="flex flex-wrap items-center gap-2 border-b border-[var(--border-color)] bg-[var(--bg-subtle)]/50 px-4 py-2.5">
          <div className="relative flex-1 min-w-[200px]">
            <Search
              aria-hidden="true"
              className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]"
            />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Tìm mã đơn, khách hàng, sản phẩm…"
              aria-label="Tìm kiếm đơn hàng trên trang hiện tại"
              className="sh-input min-block-size-[2.15rem] w-full pl-8 pr-3 text-xs"
            />
          </div>

          <select
            value={riskFilter}
            onChange={(e) => setRiskFilter(e.target.value as RiskFilter)}
            aria-label="Lọc mức độ rủi ro 1-2 sao"
            className="sh-input min-block-size-[2.15rem] w-auto pr-7 text-xs"
          >
            <option value="">Mọi mức rủi ro</option>
            <option value="high">Cao (≥ ngưỡng)</option>
            <option value="medium">Trung bình (cận ngưỡng)</option>
            <option value="low">Thấp (dưới cận ngưỡng)</option>
            <option value="pending">Chờ chấm / Chưa có</option>
          </select>

          <select
            value={paymentFilter}
            onChange={(e) => setPaymentFilter(e.target.value)}
            aria-label="Lọc trạng thái thanh toán"
            className="sh-input min-block-size-[2.15rem] w-auto pr-7 text-xs"
          >
            <option value="">Mọi thanh toán</option>
            <option value="SUCCEEDED">Đã thanh toán</option>
            <option value="PENDING">Đang chờ TT</option>
            <option value="FAILED">TT thất bại</option>
            <option value="REFUNDED">Đã hoàn tiền</option>
          </select>

          <select
            value={sortMode}
            onChange={(e) => setSortMode(e.target.value as SortMode)}
            aria-label="Sắp xếp đơn hàng"
            className="sh-input min-block-size-[2.15rem] w-auto pr-7 text-xs"
          >
            <option value="newest">Mới nhất</option>
            <option value="risk_desc">Rủi ro cao nhất</option>
            <option value="total_desc">Giá trị cao nhất</option>
          </select>

          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="min-block-size-[2.15rem] px-2.5 text-xs"
            onClick={resetFilters}
            disabled={!hasActiveFilter}
          >
            Đặt lại
          </Button>
        </div>

        {/* Multi-select Bulk Bar */}
        {selectedOrders.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--accent)]/25 bg-[var(--warm-surface)] px-4 py-2 text-xs">
            <span className="font-semibold text-[var(--accent)]">
              Đã chọn <strong className="tabular-nums">{selectedOrders.length}</strong> đơn hàng
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="min-block-size-[1.95rem] px-2.5"
                isLoading={bulkShipping}
                onClick={() => void handleBulkShip()}
              >
                Bàn giao đã chọn
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="min-block-size-[1.95rem] px-2.5"
                onClick={() => setAssignModalOrders(selectedOrders)}
              >
                Phân công NV giao
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="min-block-size-[1.95rem] px-2.5"
                onClick={() => handleExport(selectedOrders)}
              >
                Xuất CSV
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="min-block-size-[1.95rem] px-2.5"
                onClick={() => setSelectedIds(new Set())}
              >
                Bỏ chọn
              </Button>
            </div>
          </div>
        )}

        {/* Single-row Scientific Integrity Notice Strip */}
        <div className="flex flex-wrap sm:flex-nowrap items-center justify-between gap-3 border-b border-[var(--border-color)] bg-[var(--warning-bg)]/60 px-4 py-1.5 text-[11px] text-[var(--warning)]">
          <span className="min-w-0">
            <strong>Rủi ro 1–2★ (Scenario A):</strong> Cảnh báo sớm khi xử lý đơn; nhãn{' '}
            <span className="font-mono font-bold">Thử nghiệm</span> dùng fixture kỹ thuật.
            {partialScope ? (
              <span className="ml-1 font-medium">
                (Thẻ KPI &amp; lọc tính trên trang {page}: {pageItems.length}/{totalMatching} đơn)
              </span>
            ) : null}
          </span>
          <button
            type="button"
            onClick={() => setLegendOpen(true)}
            className="shrink-0 whitespace-nowrap underline font-semibold bg-transparent border-0 p-0 cursor-pointer text-inherit"
          >
            Quy ước ngưỡng
          </button>
        </div>

        {/* Table Content */}
        {ordersQuery.isPending ? (
          <div className="px-4 py-6">
            <LoadingList />
          </div>
        ) : ordersQuery.isError ? (
          <div className="p-4">
            <CommerceError error={ordersQuery.error} retry={() => ordersQuery.refetch()} />
          </div>
        ) : filteredItems.length === 0 ? (
          <div className="flex flex-col items-center gap-2 px-4 py-12 text-center">
            <p className="m-0 text-sm font-semibold text-[var(--text-primary)]">
              {pageItems.length === 0
                ? 'Chưa có đơn hàng Commerce nào.'
                : 'Không có đơn hàng khớp bộ lọc hiện tại.'}
            </p>
            {hasActiveFilter ? (
              <Button type="button" variant="outline" size="sm" onClick={resetFilters}>
                Xóa bộ lọc
              </Button>
            ) : null}
          </div>
        ) : (
          <div
            tabIndex={0}
            role="region"
            aria-labelledby={tableCaptionId}
            className="catalog-table-wrap"
          >
            <table className="catalog-grid-table orders-grid-table">
              <caption id={tableCaptionId} className="visually-hidden">
                Danh sách đơn hàng Commerce kèm trạng thái, thanh toán, rủi ro đánh giá 1–2 sao và
                thao tác nhanh
              </caption>
              <thead>
                <tr>
                  <th scope="col" className="w-9 pl-4">
                    <input
                      type="checkbox"
                      checked={allVisibleSelected}
                      onChange={toggleSelectAll}
                      aria-label="Chọn tất cả đơn đang hiển thị"
                      className="h-4 w-4 cursor-pointer rounded"
                    />
                  </th>
                  <th scope="col">Đơn hàng &amp; Khách</th>
                  <th scope="col" className="text-right">Tổng tiền</th>
                  <th scope="col">Trạng thái</th>
                  <th scope="col">Rủi ro 1–2★</th>
                  <th scope="col">Dự kiến giao</th>
                  <th scope="col" className="text-right pr-4">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {filteredItems.map((order) => {
                  const isSelected = selectedIds.has(order.order_id)
                  const riskEntry = riskById.get(order.order_id)
                  const risk = riskEntry?.data
                  const detail = detailById.get(order.order_id)
                  const tier = getRiskTier(risk)
                  const threshold = getEffectiveThreshold(risk)
                  const score = risk?.calibrated_score
                  const qty = order.items.reduce((sum, item) => sum + item.qty, 0)
                  const firstName = order.items[0]?.name ?? 'Sản phẩm'
                  const assignment =
                    detail?.fulfillment_assignment && !detail.fulfillment_assignment.revoked_at
                      ? detail.fulfillment_assignment
                      : null
                  const eta = describeDeliveryEta(order, detail?.estimated_delivery_at)

                  const riskLabel =
                    tier === 'high'
                      ? 'Cao'
                      : tier === 'medium'
                        ? 'TB'
                        : tier === 'low'
                          ? 'Thấp'
                          : tier === 'pending'
                            ? 'Chờ chấm'
                            : 'Chưa có'
                  const riskBadgeTone =
                    tier === 'high'
                      ? 'error'
                      : tier === 'medium'
                        ? 'warning'
                        : tier === 'low'
                          ? 'success'
                          : 'neutral'
                  const meterFill =
                    tier === 'high'
                      ? 'bg-[var(--error)]'
                      : tier === 'medium'
                        ? 'bg-[var(--warning)]'
                        : 'bg-[var(--success)]'

                  const riskSub =
                    score !== null && score !== undefined
                      ? `${risk?.evidence === 'TECHNICAL_FIXTURE' ? 'Thử nghiệm' : 'Evaluated'} · ≥${Math.round(threshold * 100)}%`
                      : risk?.status === 'NOT_APPLICABLE'
                        ? 'Chưa có snapshot'
                        : risk?.reason_code === 'BUNDLE_NOT_CONFIGURED'
                          ? 'Chưa cấu hình bundle'
                          : riskEntry?.loading
                            ? 'Đang tải…'
                            : 'Chưa có điểm'

                  return (
                    <tr key={order.order_id} className={isSelected ? 'is-selected' : undefined}>
                      <td className="pl-4">
                        <input
                          type="checkbox"
                          checked={isSelected}
                          onChange={() => toggleSelect(order.order_id)}
                          aria-label={`Chọn đơn ${order.order_id}`}
                          className="h-4 w-4 cursor-pointer rounded"
                        />
                      </td>

                      <td data-label="Đơn hàng" className="min-w-[200px] max-w-[250px]">
                        <div className="space-y-0.5">
                          <div className="flex items-center gap-1.5 text-[11px]">
                            <button
                              type="button"
                              onClick={() => setDrawerState({ order, tab: 'overview' })}
                              title={order.order_id}
                              className="bg-transparent border-0 p-0 font-mono font-semibold text-[var(--accent)] cursor-pointer hover:underline"
                            >
                              {shortId(order.order_id, 8, 4)}
                            </button>
                            <span className="text-[var(--text-muted)] tabular-nums">
                              · {formatShortDateTime(order.created_at)}
                            </span>
                          </div>
                          <div className="truncate text-[13px] font-semibold text-[var(--text-primary)]">
                            {detail?.address.recipient_name
                              ? `${detail.address.recipient_name}${detail.address.state ? ` · ${detail.address.state}` : ''}`
                              : `Khách ${shortId(order.customer_id, 6, 4)}`}
                          </div>
                          <div className="truncate text-[11px] text-[var(--text-muted)]">
                            {qty} SP · {firstName}
                          </div>
                        </div>
                      </td>

                      <td data-label="Tổng tiền" className="text-right whitespace-nowrap">
                        <div className="text-[13px] font-bold tabular-nums text-[var(--text-primary)]">
                          {formatBRLMinor(order.total_minor)}
                        </div>
                        <div className={`text-[11px] font-medium ${paymentTextClass(order.payment_status)}`}>
                          {PAYMENT_STATUS_LABELS[order.payment_status]}
                        </div>
                      </td>

                      <td data-label="Trạng thái" className="whitespace-nowrap">
                        <div className="space-y-1">
                          <Badge tone={orderStatusTone(order.status)}>
                            {commerceOrderStatusLabels[order.status]}
                          </Badge>
                          <div className="text-[11px] text-[var(--text-muted)] font-mono">
                            {assignment
                              ? `NV: ${shortId(assignment.staff_id, 6, 4)}`
                              : order.status === 'CONFIRMED' || order.status === 'SHIPPED'
                                ? 'Chưa gán NV'
                                : ''}
                          </div>
                        </div>
                      </td>

                      <td data-label="Rủi ro 1–2★" className="min-w-[140px] max-w-[162px]">
                        <button
                          type="button"
                          onClick={() => setDrawerState({ order, tab: 'risk' })}
                          className="w-full text-left bg-transparent border-0 p-1 -m-1 rounded-lg cursor-pointer hover:bg-[var(--bg-subtle)] space-y-1"
                          title="Mở chi tiết điểm rủi ro và giải thích SHAP"
                        >
                          <div className="flex items-center justify-between gap-1.5">
                            <Badge tone={riskBadgeTone} className="px-1.5 py-0 text-[10px]">
                              {riskLabel}
                            </Badge>
                            <span className="text-xs font-bold tabular-nums text-[var(--text-primary)]">
                              {score !== null && score !== undefined ? formatRiskPercent(score) : '—'}
                            </span>
                          </div>
                          {score !== null && score !== undefined ? (
                            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)] border border-[var(--border-color)]/60">
                              <div
                                className={`h-full rounded-full ${meterFill}`}
                                style={{
                                  width: `${Math.max(5, Math.min(100, Math.round(score * 100)))}%`,
                                }}
                              />
                            </div>
                          ) : null}
                          <div className="truncate text-[10px] text-[var(--text-muted)]">
                            {riskSub}
                          </div>
                        </button>
                      </td>

                      <td data-label="Dự kiến giao" className="whitespace-nowrap">
                        <div className="text-xs font-semibold tabular-nums text-[var(--text-primary)]">
                          {eta.dayLabel}
                        </div>
                        <div
                          className={`text-[11px] font-medium ${
                            eta.urgent ? 'text-[var(--error)]' : 'text-[var(--text-muted)]'
                          }`}
                        >
                          {eta.note}
                        </div>
                      </td>

                      <td data-label="Thao tác" className="text-right pr-4 whitespace-nowrap">
                        <div className="inline-flex items-center justify-end gap-1.5">
                          {order.status === 'CONFIRMED' ? (
                            <Button
                              type="button"
                              size="sm"
                              className="min-block-size-[1.9rem] px-2.5 text-xs"
                              isLoading={
                                rowTransition.isPending &&
                                rowTransition.variables?.orderId === order.order_id
                              }
                              onClick={() =>
                                rowTransition.mutate({ orderId: order.order_id, action: 'ship' })
                              }
                            >
                              Bàn giao
                            </Button>
                          ) : order.status === 'SHIPPED' ? (
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="min-block-size-[1.9rem] px-2.5 text-xs"
                              isLoading={
                                rowTransition.isPending &&
                                rowTransition.variables?.orderId === order.order_id
                              }
                              onClick={() =>
                                rowTransition.mutate({ orderId: order.order_id, action: 'deliver' })
                              }
                            >
                              Đã giao
                            </Button>
                          ) : (
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="min-block-size-[1.9rem] px-2.5 text-xs"
                              onClick={() => setDrawerState({ order, tab: 'overview' })}
                            >
                              Chi tiết
                            </Button>
                          )}

                          <button
                            type="button"
                            aria-label={`Thêm thao tác cho đơn ${order.order_id}`}
                            aria-haspopup="menu"
                            onClick={(e) => openMenu(order, e.currentTarget)}
                            className="inline-flex h-[1.9rem] w-[1.9rem] items-center justify-center rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--text-primary)] cursor-pointer hover:bg-[var(--bg-subtle)]"
                          >
                            <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination Footer */}
        <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-color)] px-4 py-3 text-xs text-[var(--text-muted)]">
          <div>
            Đang hiển thị{' '}
            <strong className="text-[var(--text-primary)] tabular-nums">
              {firstRow}–{lastRow}
            </strong>{' '}
            trên{' '}
            <strong className="text-[var(--text-primary)] tabular-nums">
              {totalMatching ?? pageItems.length}
            </strong>{' '}
            đơn Commerce
          </div>
          <PageControls pagination={pagination} total={totalMatching} />
        </footer>
      </div>

      {/* Row Action Popover Menu */}
      <ul
        ref={menuPopoverRef}
        id={menuId}
        popover="auto"
        role="menu"
        className="sc-action-menu list-none text-xs"
      >
        {menuOrder ? (
          <>
            <li role="none">
              <button
                type="button"
                role="menuitem"
                className="w-full rounded-md px-2.5 py-2 text-left bg-transparent border-0 text-[var(--text-primary)] cursor-pointer hover:bg-[var(--bg-subtle)]"
                onClick={() => {
                  closeMenu()
                  setDrawerState({ order: menuOrder, tab: 'overview' })
                }}
              >
                Xem chi tiết
              </button>
            </li>
            <li role="none">
              <button
                type="button"
                role="menuitem"
                className="w-full rounded-md px-2.5 py-2 text-left bg-transparent border-0 text-[var(--text-primary)] cursor-pointer hover:bg-[var(--bg-subtle)]"
                onClick={() => {
                  closeMenu()
                  setDrawerState({ order: menuOrder, tab: 'risk' })
                }}
              >
                Rủi ro 1–2★ &amp; SHAP
              </button>
            </li>
            {(menuOrder.status === 'CONFIRMED' || menuOrder.status === 'SHIPPED') && (
              <li role="none">
                <button
                  type="button"
                  role="menuitem"
                  className="w-full rounded-md px-2.5 py-2 text-left bg-transparent border-0 text-[var(--text-primary)] cursor-pointer hover:bg-[var(--bg-subtle)]"
                  onClick={() => {
                    closeMenu()
                    setDrawerState({ order: menuOrder, tab: 'assignment' })
                  }}
                >
                  Phân công nhân viên
                </button>
              </li>
            )}
            <li role="none">
              <button
                type="button"
                role="menuitem"
                className="w-full rounded-md px-2.5 py-2 text-left bg-transparent border-0 text-[var(--text-primary)] cursor-pointer hover:bg-[var(--bg-subtle)]"
                onClick={() => {
                  closeMenu()
                  setDrawerState({ order: menuOrder, tab: 'timeline' })
                }}
              >
                Lịch sử &amp; Timeline
              </button>
            </li>
            <li role="none">
              <Link
                to={`/commerce-orders/${menuOrder.order_id}`}
                role="menuitem"
                onClick={closeMenu}
                className="block rounded-md px-2.5 py-2 text-[var(--text-primary)] no-underline hover:bg-[var(--bg-subtle)]"
              >
                Mở trang chi tiết đầy đủ
              </Link>
            </li>
            <li role="none">
              <button
                type="button"
                role="menuitem"
                className="w-full rounded-md px-2.5 py-2 text-left bg-transparent border-0 text-[var(--text-primary)] cursor-pointer hover:bg-[var(--bg-subtle)]"
                onClick={() => {
                  closeMenu()
                  void navigator.clipboard?.writeText(menuOrder.order_id)
                  showToast(`Đã sao chép mã đơn ${shortId(menuOrder.order_id)}.`)
                }}
              >
                Sao chép mã đơn
              </button>
            </li>
            {menuOrder.status === 'CONFIRMED' && (
              <li role="none" className="mt-1 border-t border-[var(--border-color)] pt-1">
                <button
                  type="button"
                  role="menuitem"
                  className="w-full rounded-md px-2.5 py-2 text-left bg-transparent border-0 text-[var(--error)] font-semibold cursor-pointer hover:bg-[var(--error-bg)]"
                  onClick={() => {
                    closeMenu()
                    rowTransition.mutate({ orderId: menuOrder.order_id, action: 'cancel' })
                  }}
                >
                  Hủy &amp; hoàn tiền
                </button>
              </li>
            )}
          </>
        ) : null}
      </ul>

      {/* Slide-over Drawer (key forces fresh tab/form state when order or initialTab changes) */}
      <OrderDetailDrawer
        key={drawerState ? `${drawerState.order.order_id}:${drawerState.tab}` : 'closed'}
        orderSummary={drawerState?.order ?? null}
        initialTab={drawerState?.tab ?? 'overview'}
        onClose={() => setDrawerState(null)}
        onChanged={showToast}
      />

      <BulkAssignModal
        orders={assignModalOrders}
        onClose={() => setAssignModalOrders(null)}
        onDone={(summary) => {
          setSelectedIds(new Set())
          showToast(summary)
        }}
      />

      <RiskLegendModal open={legendOpen} onClose={() => setLegendOpen(false)} />

      {/* Toast Notification */}
      {toast ? (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-5 right-5 z-50 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-surface)] px-4 py-2.5 text-xs font-semibold text-[var(--text-primary)] shadow-lg"
        >
          {toast}
        </div>
      ) : null}
    </section>
  )
}
