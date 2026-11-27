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
import {
  CacheStatusPill,
  DeliveryStatusBadge,
  ReviewScoreBadge,
} from '../components/StatusBadges'
import { formatBRL, formatDateTime, formatNumber } from '../lib/format'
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
    header: 'Ngày đặt (UTC)',
    cell: (info) => (
      <span className="tabular-nums text-xs">{formatDateTime(info.getValue())}</span>
    ),
  }),
  columnHelper.accessor('customer_state', {
    header: 'Bang',
    cell: (info) => <span className="font-semibold">{info.getValue() ?? '—'}</span>,
  }),
  columnHelper.accessor('most_expensive_item_category', {
    header: 'Danh mục chính',
    cell: (info) => (
      <span className="text-xs">{info.getValue() ?? 'unknown'}</span>
    ),
  }),
  columnHelper.accessor('seller_count', {
    header: 'SP / NB',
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
    header: 'Phí ship',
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
    header: 'Ngày giao',
    cell: (info) => (
      <span className="tabular-nums">
        {info.getValue() !== null && info.getValue() !== undefined
          ? `${formatNumber(info.getValue(), 1)}d`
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
        {info.getValue() ?? '—'}
        {info.row.original.max_installments
          ? ` (${info.row.original.max_installments} kỳ)`
          : ''}
      </span>
    ),
  }),
])

const SORTABLE_COLUMNS = new Set([
  'order_id',
  'purchase_timestamp',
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
  const [limit, setLimit] = useState(50)
  const [cursorStack, setCursorStack] = useState<Array<string | null>>([null])

  useEffect(() => {
    document.title = 'Khám phá đơn hàng | Olist Analytics'
  }, [])

  const currentCursor = cursorStack[cursorStack.length - 1] ?? undefined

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

  const queryParams = useMemo(
    () => ({
      ...filterParams,
      sort_by: sortBy,
      sort_dir: sortDir,
      cursor: currentCursor,
      limit,
    }),
    [filterParams, sortBy, sortDir, currentCursor, limit],
  )

  const ordersQuery = useQuery({
    queryKey: ['orders', queryParams],
    queryFn: () => apiClient.orders(queryParams),
  })

  const facetsQuery = useQuery({
    queryKey: ['orders-facets', filterParams],
    queryFn: () => apiClient.ordersFacets(filterParams),
  })

  const resetPaging = () => setCursorStack([null])

  const handleSort = (colId: string) => {
    if (!SORTABLE_COLUMNS.has(colId)) return
    resetPaging()
    if (sortBy === colId) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortBy(colId)
      setSortDir('desc')
    }
  }

  const toggleScore = (score: number) => {
    resetPaging()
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
    setCursorStack([null])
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
  })

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold m-0">Khám phá đơn hàng</h1>
          <p className="text-sm text-[var(--text-muted)] m-0 mt-1">
            Phân trang theo con trỏ keyset (không dùng skip), lọc đa chiều kèm facet và xuất CSV dạng luồng
          </p>
        </div>
        <div className="flex items-center gap-2">
          <CacheStatusPill cached={data?.cached} />
          <a
            href={exportUrl}
            download="olist_orders_export.csv"
            className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 py-2 text-sm font-medium text-[var(--accent-text)] no-underline min-h-[40px]"
          >
            <Download className="h-4 w-4" aria-hidden="true" />
            <span>Xuất CSV</span>
          </a>
        </div>
      </div>

      <search>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            resetPaging()
            setSearchTerm(searchInput.trim())
          }}
          className="surface-card p-4 space-y-4"
          aria-label="Bộ lọc tìm kiếm đơn hàng"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
            <div className="flex flex-col gap-1 lg:col-span-2">
              <label htmlFor="order-q" className="text-xs font-medium text-[var(--text-muted)]">
                Tìm theo tiền tố hoặc mã đơn hàng (order_id)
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
                Nguồn bảng đặc trưng
              </label>
              <select
                id="order-source"
                value={source}
                onChange={(e) => {
                  resetPaging()
                  setSource(e.target.value)
                }}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                <option value="auto">Tự động</option>
                <option value="orders">orders</option>
                <option value="clean_orders">clean_orders</option>
              </select>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="order-delivery" className="text-xs font-medium text-[var(--text-muted)]">
                Trạng thái giao
              </label>
              <select
                id="order-delivery"
                value={deliveryStatus}
                onChange={(e) => {
                  resetPaging()
                  setDeliveryStatus(e.target.value)
                }}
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
                onChange={(e) => {
                  resetPaging()
                  setCustomerState(e.target.value)
                }}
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
                onChange={(e) => {
                  resetPaging()
                  setCategory(e.target.value)
                }}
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
                onChange={(e) => {
                  resetPaging()
                  setPaymentMethod(e.target.value)
                }}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                <option value="">Tất cả</option>
                {(facetsQuery.data?.payment_methods ?? []).map((p) => (
                  <option key={p.value} value={p.value}>
                    {p.value} ({formatNumber(p.count)})
                  </option>
                ))}
              </select>
            </div>

            <fieldset className="border-0 p-0 m-0">
              <legend className="text-xs font-medium text-[var(--text-muted)] mb-1">
                Lọc theo điểm sao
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
                  onChange={(e) => {
                    resetPaging()
                    setMultiSellerOnly(e.target.checked)
                  }}
                />
                <span>≥ 2 người bán</span>
              </label>

              <button
                type="button"
                onClick={resetAll}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-color)] px-3 py-2 text-xs font-medium min-h-[36px] cursor-pointer hover:bg-[var(--bg-subtle)]"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Xóa lọc</span>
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
            ? 'Đang truy vấn MongoDB…'
            : data
              ? `${data.total_is_estimate ? 'Ước lượng ' : ''}${formatNumber(data.total_matching)} đơn phù hợp · Trang ${cursorStack.length} · Collection \`${data.collection}\``
              : ''}
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="orders-limit">Dòng/trang:</label>
          <select
            id="orders-limit"
            value={limit}
            onChange={(e) => {
              resetPaging()
              setLimit(Number(e.target.value))
            }}
            className="rounded border border-[var(--border-color)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
          >
            <option value={25}>25</option>
            <option value={50}>50</option>
            <option value={100}>100</option>
          </select>
        </div>
      </div>

      <div
        tabIndex={0}
        role="region"
        aria-labelledby="orders-table-caption"
        className="table-wrapper"
      >
        <table className="data-table">
          <caption id="orders-table-caption" className="visually-hidden">
            Danh sách đơn hàng Olist đã phân trang theo con trỏ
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

      <div className="flex items-center justify-between gap-3">
        <button
          type="button"
          disabled={cursorStack.length <= 1 || ordersQuery.isFetching}
          onClick={() => setCursorStack((prev) => prev.slice(0, -1))}
          className="rounded-lg border border-[var(--border-color)] px-4 py-2 text-sm font-medium min-h-[40px] cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
        >
          ← Trang trước
        </button>

        <span className="text-xs text-[var(--text-muted)] tabular-nums">
          Trang {cursorStack.length}
        </span>

        <button
          type="button"
          disabled={!data?.has_more || !data?.next_cursor || ordersQuery.isFetching}
          onClick={() => {
            if (data?.next_cursor) {
              setCursorStack((prev) => [...prev, data.next_cursor])
            }
          }}
          className="rounded-lg border border-[var(--border-color)] px-4 py-2 text-sm font-medium min-h-[40px] cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
        >
          Trang tiếp →
        </button>
      </div>
    </div>
  )
}
