import { useQuery } from '@tanstack/react-query'
import {
  createColumnHelper,
  tableFeatures,
  useTable,
} from '@tanstack/react-table'
import { ArrowDown, ArrowUp, ArrowUpDown, Download, RotateCcw } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiClient } from '../api/client'
import { PageControls } from '../components/CommerceList'
import {
  DeliveryStatusBadge,
  ReviewScoreBadge,
} from '../components/StatusBadges'
import { usePagination } from '../hooks/usePagination'
import { formatBRL, formatDateTime, formatNumber } from '../lib/format'
import { formatPaymentMethod, formatSourceLabel } from '../lib/labels'
import type { OrderListItem } from '../types/api'

const features = tableFeatures({})
const columnHelper = createColumnHelper<typeof features, OrderListItem>()
const EMPTY_ORDERS: OrderListItem[] = []

const ORDERS_COLUMNS = columnHelper.columns([
  columnHelper.accessor('order_id', {
    header: 'Mã đơn hàng',
    cell: (info) => {
      const oid = info.getValue()
      return (
        <Link
          to={`/orders/${oid}`}
          className="font-mono text-xs text-[var(--accent)] hover:underline"
        >
          {oid.slice(0, 12)}…
        </Link>
      )
    },
  }),
  columnHelper.accessor('purchase_timestamp', {
    header: 'Ngày đặt',
    cell: (info) => (
      <span className="tabular-nums text-xs">{formatDateTime(info.getValue())}</span>
    ),
  }),
  columnHelper.accessor('risk_score', {
    header: 'Điểm rủi ro',
    cell: (info) => {
      const row = info.row.original
      const score = info.getValue()
      const hasLineage = Boolean(
        row.risk_model_id && row.risk_bundle_hash && row.risk_feature_version && row.risk_data_version &&
        row.risk_target && row.risk_population_label && row.risk_evidence,
      )
      return hasLineage && score !== null && score !== undefined
        ? <span className="font-semibold tabular-nums" title={`${row.risk_model_id} · ${row.risk_bundle_hash} · ${row.risk_feature_version} · ${row.risk_data_version} · ${row.risk_population_label} · ${row.risk_evidence}`}>{(score * 100).toFixed(1)}%</span>
        : <span className="text-[var(--text-muted)]">—</span>
    },
  }),
  columnHelper.accessor('customer_state', {
    header: 'Bang',
    cell: (info) => <span className="font-semibold">{info.getValue() ?? '—'}</span>,
  }),
  columnHelper.accessor('most_expensive_item_category', {
    header: 'Danh mục chính',
    cell: (info) => {
      const val = info.getValue()
      return (
        <span
          className="text-xs block max-w-[160px] truncate"
          title={val ?? undefined}
        >
          {val ?? 'Chưa phân loại'}
        </span>
      )
    },
  }),
  columnHelper.accessor('seller_count', {
    header: 'SP / Người bán',
    cell: (info) => (
      <span className="tabular-nums text-xs">
        {info.row.original.item_count} / {info.getValue()}
      </span>
    ),
  }),
  columnHelper.accessor('total_price', {
    header: 'Tiền hàng',
    cell: (info) => (
      <span className="tabular-nums">{formatBRL(info.getValue())}</span>
    ),
  }),
  columnHelper.accessor('total_freight', {
    header: 'Phí vận chuyển',
    cell: (info) => (
      <span className="tabular-nums">{formatBRL(info.getValue())}</span>
    ),
  }),
  columnHelper.accessor('max_distance_km', {
    header: 'Khoảng cách',
    cell: (info) => (
      <span className="tabular-nums">
        {info.getValue() !== null && info.getValue() !== undefined
          ? `${formatNumber(info.getValue(), 1)} km`
          : '—'}
      </span>
    ),
  }),
  columnHelper.accessor('delivery_days', {
    header: 'Thời gian giao',
    cell: (info) => (
      <span className="tabular-nums">
        {info.getValue() !== null && info.getValue() !== undefined
          ? `${formatNumber(info.getValue(), 1)} ngày`
          : '—'}
      </span>
    ),
  }),
  columnHelper.accessor('delay_days', {
    header: 'Trạng thái giao',
    cell: (info) => (
      <DeliveryStatusBadge
        isLate={info.row.original.is_late}
        delayDays={info.getValue()}
      />
    ),
  }),
  columnHelper.accessor('review_score', {
    header: 'Đánh giá',
    cell: (info) => <ReviewScoreBadge score={info.getValue()} />,
  }),
  columnHelper.accessor('main_payment_method', {
    header: 'Thanh toán',
    cell: (info) => (
      <span className="text-xs">
        {formatPaymentMethod(info.getValue())}
        {info.row.original.max_installments && info.row.original.max_installments > 1
          ? ` (${info.row.original.max_installments} kỳ)`
          : ''}
      </span>
    ),
  }),
])

const SORTABLE_COLUMNS = new Set([
  'order_id',
  'purchase_timestamp',
  'risk_score',
  'total_price',
  'total_freight',
  'max_distance_km',
  'delivery_days',
  'delay_days',
  'review_score',
])

export function OrdersPage() {
  const [source, setSource] = useState('auto')
  const [searchInput, setSearchInput] = useState('')
  const [searchTerm, setSearchTerm] = useState('')
  const [deliveryStatus, setDeliveryStatus] = useState('all')
  const [selectedScores, setSelectedScores] = useState<number[]>([])
  const [customerState, setCustomerState] = useState('')
  const [category, setCategory] = useState('')
  const [paymentMethod, setPaymentMethod] = useState('')
  const [multiSellerOnly, setMultiSellerOnly] = useState(false)
  const [sortBy, setSortBy] = useState('purchase_timestamp')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc')
  const [riskModelId, setRiskModelId] = useState<string | undefined>()
  const [riskBundleHash, setRiskBundleHash] = useState<string | undefined>()

  useEffect(() => {
    document.title = 'Khám phá đơn hàng | Olist Analytics'
  }, [])

  const filterParams = useMemo(
    () => ({
      source,
      q: searchTerm || undefined,
      delivery_status: deliveryStatus !== 'all' ? deliveryStatus : undefined,
      review_scores: selectedScores.length ? selectedScores.join(',') : undefined,
      customer_state: customerState || undefined,
      category: category || undefined,
      payment_method: paymentMethod || undefined,
      multi_seller_only: multiSellerOnly || undefined,
    }),
    [
      source,
      searchTerm,
      deliveryStatus,
      selectedScores,
      customerState,
      category,
      paymentMethod,
      multiSellerOnly,
    ],
  )

  const pagination = usePagination(JSON.stringify([filterParams, sortBy, sortDir, riskModelId, riskBundleHash]))
  const { page, limit } = pagination
  const queryParams = useMemo(
    () => ({
      ...filterParams,
      sort_by: sortBy,
      sort_dir: sortDir,
      risk_model_id: sortBy === 'risk_score' ? riskModelId : undefined,
      risk_bundle_hash: sortBy === 'risk_score' ? riskBundleHash : undefined,
      page,
      limit,
    }),
    [filterParams, sortBy, sortDir, riskModelId, riskBundleHash, page, limit],
  )

  const riskModelsQuery = useQuery({
    queryKey: ['orders-risk-models', source],
    queryFn: () => apiClient.orderRiskModels(source),
    enabled: sortBy === 'risk_score',
    staleTime: 60_000,
  })
  const selectableRiskModels = useMemo(
    () => riskModelsQuery.data?.models.filter((model) => model.selectable) ?? [],
    [riskModelsQuery.data],
  )

  const ordersQuery = useQuery({
    queryKey: [
      'orders',
      queryParams,
      sortBy === 'risk_score' ? riskModelsQuery.data?.source_data_version : undefined,
    ],
    queryFn: () => apiClient.orders(queryParams),
    enabled: sortBy !== 'risk_score' || Boolean(riskModelId && riskBundleHash),
  })

  const facetsQuery = useQuery({
    queryKey: ['orders-facets', filterParams],
    queryFn: () => apiClient.ordersFacets(filterParams),
  })

  useEffect(() => {
    if (sortBy !== 'risk_score' || riskModelsQuery.isLoading || riskModelsQuery.isError) return
    const selected = selectableRiskModels.find((model) => model.model_id === riskModelId)
    if (selected?.bundle_hash) {
      if (selected.bundle_hash !== riskBundleHash) setRiskBundleHash(selected.bundle_hash)
      return
    }
    if (selectableRiskModels.length === 1 && selectableRiskModels[0].bundle_hash) {
      setRiskModelId(selectableRiskModels[0].model_id)
      setRiskBundleHash(selectableRiskModels[0].bundle_hash ?? undefined)
      return
    }
    setRiskModelId(undefined)
    setRiskBundleHash(undefined)
  }, [riskBundleHash, riskModelId, riskModelsQuery.isError, riskModelsQuery.isLoading, selectableRiskModels, sortBy])

  const handleSort = (colId: string) => {
    if (!SORTABLE_COLUMNS.has(colId)) return
    if (colId === 'risk_score') {
      if (source !== 'auto' || sortBy !== colId) {
        setSource('auto')
        setSortBy(colId)
        setSortDir('desc')
        setRiskModelId(undefined)
        setRiskBundleHash(undefined)
      }
      return
    }
    setRiskModelId(undefined)
    setRiskBundleHash(undefined)
    if (sortBy === colId) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortBy(colId)
      setSortDir('desc')
    }
  }

  const toggleScore = (score: number) => {
    setSelectedScores((prev) =>
      prev.includes(score) ? prev.filter((s) => s !== score) : [...prev, score].sort(),
    )
  }

  const resetAll = () => {
    setSource('auto')
    setSearchInput('')
    setSearchTerm('')
    setDeliveryStatus('all')
    setSelectedScores([])
    setCustomerState('')
    setCategory('')
    setPaymentMethod('')
    setMultiSellerOnly(false)
    setSortBy('purchase_timestamp')
    setSortDir('desc')
    setRiskModelId(undefined)
    setRiskBundleHash(undefined)
  }

  const tableData = useMemo(
    () => ordersQuery.data?.items ?? EMPTY_ORDERS,
    [ordersQuery.data],
  )

  const table = useTable({
    features,
    columns: ORDERS_COLUMNS,
    data: tableData,
  })

  const data = ordersQuery.data
  const exportUrl = apiClient.ordersExportUrl({
    ...filterParams,
    sort_by: sortBy,
    sort_dir: sortDir,
    risk_model_id: sortBy === 'risk_score' ? riskModelId : undefined,
    risk_bundle_hash: sortBy === 'risk_score' ? riskBundleHash : undefined,
  })
  const exportDisabled = sortBy === 'risk_score' && (!riskModelId || !riskBundleHash)
  const riskRankingSummary = data?.risk_model_id && data.risk_model_id === riskModelId && data.risk_bundle_hash === riskBundleHash ? (
    <>Xếp hạng giảm dần theo <strong>{data.risk_target}</strong> · {data.risk_population_label} · model <span className="font-mono">{data.risk_model_id}</span>. Bundle <span className="font-mono" title={data.risk_bundle_hash ?? undefined}>{data.risk_bundle_hash?.slice(0, 12)}</span> · feature {data.risk_feature_version} · model data {data.risk_data_version} · source data {data.risk_source_data_version} · {data.risk_evidence}. Mẫu số sau lọc: {formatNumber(data.risk_scored_matching ?? 0)} đơn có điểm / {formatNumber(data.total_matching ?? 0)} đơn đã review. Điểm thiếu lineage được xếp cuối; phiên bản được giữ cố định khi chuyển trang.</>
  ) : null

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold m-0">Khám phá đơn hàng</h1>
        <a
          href={exportUrl}
          download="olist_orders_export.csv"
          aria-disabled={exportDisabled}
          onClick={(event) => { if (exportDisabled) event.preventDefault() }}
          className={`inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 py-2 text-sm font-medium text-[var(--accent-text)] no-underline min-h-[40px] ${exportDisabled ? 'pointer-events-none opacity-50' : ''}`}
        >
          <Download className="h-4 w-4" aria-hidden="true" />
          <span>Xuất CSV</span>
        </a>
      </div>

      <search>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            setSearchTerm(searchInput.trim())
          }}
          className="surface-card p-4 space-y-4"
          aria-label="Bộ lọc tìm kiếm đơn hàng"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
            <div className="flex flex-col gap-1 lg:col-span-2">
              <label htmlFor="order-q" className="text-xs font-medium text-[var(--text-muted)]">
                Mã đơn hàng
              </label>
              <div className="flex gap-2">
                <input
                  id="order-q"
                  name="q"
                  type="search"
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  placeholder="Ví dụ: e481f51c..."
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  className="flex-1 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px] font-mono"
                />
                <button
                  type="submit"
                  className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-medium text-[var(--accent-text)] min-h-[40px] cursor-pointer border-0"
                >
                  Tìm
                </button>
              </div>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="order-source" className="text-xs font-medium text-[var(--text-muted)]">
                Nguồn dữ liệu
              </label>
              <select
                id="order-source"
                value={source}
                onChange={(e) => {
                  setSource(e.target.value)
                  setRiskModelId(undefined)
                  setRiskBundleHash(undefined)
                  if (sortBy === 'risk_score') {
                    setSortBy('purchase_timestamp')
                    setSortDir('desc')
                  }
                }}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                <option value="auto">{formatSourceLabel('auto')}</option>
                <option value="orders">{formatSourceLabel('orders')}</option>
                <option value="clean_orders">{formatSourceLabel('clean_orders')}</option>
              </select>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="order-delivery" className="text-xs font-medium text-[var(--text-muted)]">
                Trạng thái giao
              </label>
              <select
                id="order-delivery"
                value={deliveryStatus}
                onChange={(e) => setDeliveryStatus(e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                <option value="all">Tất cả</option>
                <option value="late">Giao trễ</option>
                <option value="on_time">Đúng hạn / sớm</option>
                <option value="missing">Thiếu ngày</option>
              </select>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="order-state" className="text-xs font-medium text-[var(--text-muted)]">
                Bang khách hàng
              </label>
              <select
                id="order-state"
                value={customerState}
                onChange={(e) => setCustomerState(e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                <option value="">Tất cả bang</option>
                {(facetsQuery.data?.customer_states ?? []).map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.value} ({formatNumber(s.count)})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 items-end">
            <div className="flex flex-col gap-1">
              <label htmlFor="order-category" className="text-xs font-medium text-[var(--text-muted)]">
                Danh mục chính
              </label>
              <select
                id="order-category"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                <option value="">Tất cả danh mục</option>
                {(facetsQuery.data?.categories ?? []).map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.value} ({formatNumber(c.count)})
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="order-payment" className="text-xs font-medium text-[var(--text-muted)]">
                Phương thức thanh toán
              </label>
              <select
                id="order-payment"
                value={paymentMethod}
                onChange={(e) => setPaymentMethod(e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                <option value="">Tất cả</option>
                {(facetsQuery.data?.payment_methods ?? []).map((p) => (
                  <option key={p.value} value={p.value}>
                    {formatPaymentMethod(p.value)} ({formatNumber(p.count)})
                  </option>
                ))}
              </select>
            </div>

            <fieldset className="border-0 p-0 m-0">
              <legend className="text-xs font-medium text-[var(--text-muted)] mb-1">
                Điểm sao
              </legend>
              <div className="flex flex-wrap gap-2">
                {[1, 2, 3, 4, 5].map((s) => {
                  const id = `score-${s}`
                  const checked = selectedScores.includes(s)
                  return (
                    <label
                      key={s}
                      htmlFor={id}
                      className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1.5 text-xs cursor-pointer min-h-[36px] ${
                        checked
                          ? 'border-[var(--accent)] bg-[var(--bg-subtle)] font-semibold'
                          : 'border-[var(--border-color)]'
                      }`}
                    >
                      <input
                        id={id}
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleScore(s)}
                      />
                      <span>{s}★</span>
                    </label>
                  )
                })}
              </div>
            </fieldset>

            <div className="flex items-center justify-between gap-2">
              <label
                htmlFor="multi-seller-check"
                className="inline-flex items-center gap-2 text-xs font-medium cursor-pointer"
              >
                <input
                  id="multi-seller-check"
                  type="checkbox"
                  checked={multiSellerOnly}
                  onChange={(e) => setMultiSellerOnly(e.target.checked)}
                />
                <span>≥ 2 người bán</span>
              </label>

              <button
                type="button"
                onClick={resetAll}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-color)] px-3 py-2 text-xs font-medium min-h-[36px] cursor-pointer hover:bg-[var(--bg-subtle)]"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Đặt lại</span>
              </button>
            </div>
          </div>
        </form>
      </search>

      <div
        role="status"
        aria-live="polite"
        className="flex flex-wrap items-center justify-between gap-3 text-xs text-[var(--text-muted)]"
      >
        <div>
          {ordersQuery.isLoading
            ? 'Đang tải…'
            : data
              ? `${data.total_is_estimate ? 'Khoảng ' : ''}${formatNumber(data.total_matching)} đơn phù hợp`
              : ''}
        </div>
      </div>

      {ordersQuery.isError && (
        <div role="alert" className="rounded-lg border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-800 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-200">
          Không tải được danh sách: {ordersQuery.error instanceof Error ? ordersQuery.error.message : 'Vui lòng thử lại.'}
        </div>
      )}

      {sortBy === 'risk_score' && (
        <div role="status" className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--text-muted)] space-y-2">
          {riskModelsQuery.isLoading
            ? 'Đang nạp các phiên bản mô hình có thể xếp hạng…'
            : riskModelsQuery.isError
              ? `Không tải được lineage mô hình: ${riskModelsQuery.error instanceof Error ? riskModelsQuery.error.message : 'Vui lòng thử lại.'}`
              : selectableRiskModels.length === 0
                ? 'Chưa có risk_score với bundle, feature, data và nhãn nhất quán trong orders_view. Hãy dựng lại orders_view từ bundle có metadata đầy đủ.'
                : selectableRiskModels.length > 1
                  ? <div className="space-y-1">
                    <label className="flex flex-wrap items-center gap-2">Chọn phiên bản để xếp hạng
                      <select value={riskModelId ?? ''} onChange={(event) => {
                        const selected = selectableRiskModels.find((model) => model.model_id === event.target.value)
                        setRiskModelId(selected?.model_id)
                        setRiskBundleHash(selected?.bundle_hash ?? undefined)
                      }} className="rounded-md border border-[var(--border-color)] bg-[var(--bg-surface)] px-2 py-1">
                        <option value="" disabled>Chọn model</option>
                        {selectableRiskModels.map((model) => <option key={model.model_id} value={model.model_id}>{model.model_id} · {model.target} · {model.evidence} · {formatNumber(model.scored_count)} điểm</option>)}
                      </select>
                    </label>
                    {riskModelId && (riskRankingSummary ?? (ordersQuery.isError ? 'Không tải được danh sách xếp hạng.' : 'Đang nạp danh sách theo phiên bản đã chọn…'))}
                  </div>
                  : riskRankingSummary ?? (ordersQuery.isError ? 'Không tải được danh sách xếp hạng.' : 'Đang nạp danh sách theo phiên bản đã chọn…')}
        </div>
      )}

      <div
        tabIndex={0}
        role="region"
        aria-labelledby="orders-table-caption"
        className="table-wrapper"
      >
        <table className="data-table">
          <caption id="orders-table-caption" className="visually-hidden">
            Danh sách đơn hàng
          </caption>
          <thead>
            {table.getHeaderGroups().map((headerGroup) => (
              <tr key={headerGroup.id}>
                {headerGroup.headers.map((header) => {
                  const colId = header.column.id
                  const sortable = SORTABLE_COLUMNS.has(colId)
                  const isSorted = sortBy === colId
                  const ariaSort = isSorted
                    ? sortDir === 'asc'
                      ? 'ascending'
                      : 'descending'
                    : undefined

                  return (
                    <th key={header.id} scope="col" aria-sort={ariaSort}>
                      {sortable ? (
                        <button type="button" onClick={() => handleSort(colId)}>
                          <span>
                            <table.FlexRender header={header} />
                          </span>
                          {isSorted ? (
                            sortDir === 'asc' ? (
                              <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
                            ) : (
                              <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
                            )
                          ) : (
                            <ArrowUpDown
                              className="h-3.5 w-3.5 opacity-45"
                              aria-hidden="true"
                            />
                          )}
                        </button>
                      ) : (
                        <table.FlexRender header={header} />
                      )}
                    </th>
                  )
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.length === 0 ? (
              <tr>
                <td colSpan={ORDERS_COLUMNS.length} className="text-center py-8 text-[var(--text-muted)]">
                  {ordersQuery.isLoading ? 'Đang tải…' : 'Không tìm thấy đơn hàng phù hợp.'}
                </td>
              </tr>
            ) : (
              table.getRowModel().rows.map((row) => (
                <tr key={row.id}>
                  {row.getAllCells().map((cell, idx) =>
                    idx === 0 ? (
                      <th key={cell.id} scope="row">
                        <table.FlexRender cell={cell} />
                      </th>
                    ) : (
                      <td key={cell.id}>
                        <table.FlexRender cell={cell} />
                      </td>
                    ),
                  )}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <PageControls pagination={pagination} total={data?.total_matching} />
    </div>
  )
}
