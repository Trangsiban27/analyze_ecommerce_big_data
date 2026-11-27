import { useQuery } from '@tanstack/react-query'
import type { EChartsOption } from 'echarts'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiClient } from '../api/client'
import { EChartBox } from '../components/EChartBox'
import { CacheStatusPill } from '../components/StatusBadges'
import { formatBRL, formatNumber, formatPct } from '../lib/format'

type TabId = 'queries' | 'routes' | 'sellers'

export function SparkSqlPage() {
  const [activeTab, setActiveTab] = useState<TabId>('queries')
  const [source, setSource] = useState<string | undefined>(undefined)
  const [selectedQueryName, setSelectedQueryName] = useState('monthly_revenue')

  const [minOrders, setMinOrders] = useState(20)
  const [sellerState, setSellerState] = useState('')
  const [sellerSort, setSellerSort] = useState('order_count')
  const [sellerCursorStack, setSellerCursorStack] = useState<Array<string | null>>([null])
  const [activeSellerId, setActiveSellerId] = useState<string | null>(null)
  const dialogRef = useRef<HTMLDialogElement | null>(null)

  useEffect(() => {
    document.title = 'Spark SQL & Tuyến giao | Olist Analytics'
  }, [])

  const sparkQuery = useQuery({
    queryKey: ['spark-sql', source],
    queryFn: () => apiClient.sparkSql(source),
  })

  const geoQuery = useQuery({
    queryKey: ['geo-overview', 'auto'],
    queryFn: () => apiClient.geoOverview('auto'),
    enabled: activeTab === 'routes',
  })

  const sellerCursor = sellerCursorStack[sellerCursorStack.length - 1] ?? undefined
  const sellersQuery = useQuery({
    queryKey: ['sellers', { minOrders, sellerState, sellerSort, sellerCursor }],
    queryFn: () =>
      apiClient.sellers({
        min_orders: minOrders,
        state: sellerState || undefined,
        sort_by: sellerSort,
        sort_dir: 'desc',
        cursor: sellerCursor,
        limit: 25,
      }),
    enabled: activeTab === 'sellers',
  })

  const sellerDetailQuery = useQuery({
    queryKey: ['seller-detail', activeSellerId],
    queryFn: () => apiClient.sellerDetail(activeSellerId ?? ''),
    enabled: Boolean(activeSellerId),
  })

  useEffect(() => {
    if (activeSellerId && dialogRef.current && !dialogRef.current.open) {
      dialogRef.current.showModal()
    }
  }, [activeSellerId])

  const bundle = sparkQuery.data
  const currentQuery = bundle?.queries.find((q) => q.name === selectedQueryName) ?? bundle?.queries[0]

  const queryChartOption = useMemo<EChartsOption>(() => {
    const rows = currentQuery?.rows ?? []
    if (!rows.length) return { series: [] }

    const keys = Object.keys(rows[0]).filter((k) => k !== 'source_collection')
    const labelKey =
      keys.find((k) => typeof rows[0][k] === 'string') ?? keys[0]
    const metricKey =
      keys.find((k) =>
        ['revenue', 'late_rate_pct', 'low_rating_rate_pct', 'average_review_score', 'average_delivery_days', 'order_count', 'average_total_freight'].includes(k),
      ) ?? keys.find((k) => typeof rows[0][k] === 'number') ?? keys[1]

    return {
      tooltip: { trigger: 'axis', confine: true },
      grid: { left: 16, right: 24, top: 40, bottom: 16, containLabel: true },
      xAxis: {
        type: 'category',
        data: rows.slice(0, 25).map((r) => String(r[labelKey] ?? '')),
        axisLabel: { rotate: 28, hideOverlap: true },
      },
      yAxis: {
        type: 'value',
        name: metricKey,
        nameGap: 12,
        nameTextStyle: { align: 'left' },
      },
      series: [
        {
          name: metricKey,
          type: 'bar',
          data: rows.slice(0, 25).map((r) => Number(r[metricKey] ?? 0)),
          itemStyle: { color: '#0f766e', borderRadius: [4, 4, 0, 0] },
        },
      ],
    }
  }, [currentQuery])

  const timingsOption = useMemo<EChartsOption>(() => {
    const timings = bundle?.timings ?? []
    return {
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' } },
      legend: {
        top: 0,
        left: 'center',
        itemGap: 14,
        data: ['Đọc MongoDB (ms)', 'Spark SQL (ms)', 'Ghi MongoDB (ms)'],
      },
      grid: { left: 16, right: 24, top: 58, bottom: 16, containLabel: true },
      xAxis: {
        type: 'category',
        data: timings.map((t) => t.query_name),
        axisLabel: { rotate: 20, interval: 0 },
      },
      yAxis: { type: 'value', name: 'ms', nameGap: 12 },
      series: [
        {
          name: 'Đọc MongoDB (ms)',
          type: 'bar',
          stack: 'total',
          data: timings.map((t) => t.source_read_ms),
          itemStyle: { color: '#64748b' },
        },
        {
          name: 'Spark SQL (ms)',
          type: 'bar',
          stack: 'total',
          data: timings.map((t) => t.execution_ms),
          itemStyle: { color: '#0f766e' },
        },
        {
          name: 'Ghi MongoDB (ms)',
          type: 'bar',
          stack: 'total',
          data: timings.map((t) => t.write_ms),
          itemStyle: { color: '#f59e0b' },
        },
      ],
    }
  }, [bundle])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold m-0">Phân tích Spark SQL, Tuyến giao & Người bán</h1>
          <p className="text-sm text-[var(--text-muted)] m-0 mt-1">
            Chuyển đổi từ trang Phân tích Spark SQL của Streamlit kèm ma trận tuyến bang × bang và xếp hạng người bán
          </p>
        </div>
        <CacheStatusPill cached={bundle?.cached} />
      </div>

      <div
        role="tablist"
        aria-label="Phân hệ Spark SQL và tuyến giao"
        className="flex border-b border-[var(--border-color)] gap-1 overflow-x-auto"
      >
        {(
          [
            ['queries', '7 Truy vấn Spark SQL'],
            ['routes', 'Bản đồ bang & Tuyến giao'],
            ['sellers', 'Xếp hạng người bán'],
          ] as const
        ).map(([id, label]) => {
          const selected = activeTab === id
          return (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => setActiveTab(id)}
              className={`px-4 py-2.5 text-sm font-medium border-0 bg-transparent cursor-pointer whitespace-nowrap border-b-2 ${
                selected
                  ? 'border-[var(--accent)] text-[var(--accent)] font-semibold'
                  : 'border-transparent text-[var(--text-muted)] hover:text-[var(--text-primary)]'
              }`}
            >
              {label}
            </button>
          )
        })}
      </div>

      {activeTab === 'queries' && (
        <div role="tabpanel" className="space-y-5">
          <div className="surface-card p-4 grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="flex flex-col gap-1">
              <label htmlFor="spark-source" className="text-xs font-medium text-[var(--text-muted)]">
                Nguồn `order_features`
              </label>
              <select
                id="spark-source"
                value={bundle?.source ?? source ?? 'orders'}
                onChange={(e) => setSource(e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                {(bundle?.available_sources ?? ['orders']).map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="spark-query-select" className="text-xs font-medium text-[var(--text-muted)]">
                Chọn truy vấn Spark SQL (Q1–Q7)
              </label>
              <select
                id="spark-query-select"
                value={currentQuery?.name ?? selectedQueryName}
                onChange={(e) => setSelectedQueryName(e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                {(bundle?.queries ?? []).map((q) => (
                  <option key={q.name} value={q.name}>
                    {q.name} — {q.purpose}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {currentQuery?.timing && (
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
              <div className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">Số dòng kết quả</div>
                <div className="text-lg font-bold tabular-nums">
                  {formatNumber(currentQuery.timing.result_rows)}
                </div>
              </div>
              <div className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">Đọc MongoDB</div>
                <div className="text-lg font-bold tabular-nums">
                  {formatNumber(currentQuery.timing.source_read_ms, 2)} ms
                </div>
              </div>
              <div className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">Thực thi Spark SQL</div>
                <div className="text-lg font-bold tabular-nums">
                  {formatNumber(currentQuery.timing.execution_ms, 2)} ms
                </div>
              </div>
              <div className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">Ghi MongoDB</div>
                <div className="text-lg font-bold tabular-nums">
                  {formatNumber(currentQuery.timing.write_ms, 2)} ms
                </div>
              </div>
              <div className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">Tổng thời gian</div>
                <div className="text-lg font-bold tabular-nums">
                  {formatNumber(currentQuery.timing.total_ms, 2)} ms
                </div>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <EChartBox
              title={currentQuery?.purpose ?? 'Kết quả Spark SQL'}
              caption={`Đọc từ collection \`${currentQuery?.collection ?? ''}\`.`}
              option={queryChartOption}
            />
            <EChartBox
              title="Thời gian thực thi 7 truy vấn (query_timings)"
              caption="So sánh thời gian đọc nguồn cache, tính toán Spark SQL và ghi ra MongoDB."
              option={timingsOption}
            />
          </div>

          {currentQuery && currentQuery.rows.length > 0 && (
            <div tabIndex={0} role="region" aria-labelledby="spark-table-cap" className="table-wrapper">
              <table className="data-table">
                <caption id="spark-table-cap" className="visually-hidden">
                  Bảng kết quả truy vấn Spark SQL
                </caption>
                <thead>
                  <tr>
                    {Object.keys(currentQuery.rows[0]).map((col) => (
                      <th key={col} scope="col">
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {currentQuery.rows.map((row, idx) => (
                    <tr key={idx}>
                      {Object.keys(currentQuery.rows[0]).map((col, cIdx) => {
                        const val = row[col]
                        const text =
                          typeof val === 'number' ? formatNumber(val, Number.isInteger(val) ? 0 : 2) : String(val ?? '—')
                        return cIdx === 0 ? (
                          <th key={col} scope="row">
                            {text}
                          </th>
                        ) : (
                          <td key={col} className={typeof val === 'number' ? 'tabular-nums' : ''}>
                            {text}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {activeTab === 'routes' && (
        <div role="tabpanel" className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold m-0">
              Ma trận tuyến bang người bán → bang người mua (Top 150 tuyến)
            </h2>
            <CacheStatusPill cached={geoQuery.data?.cached} />
          </div>
          <div tabIndex={0} role="region" aria-labelledby="routes-cap" className="table-wrapper">
            <table className="data-table">
              <caption id="routes-cap" className="visually-hidden">
                Thống kê các tuyến vận chuyển giữa bang người bán và bang người mua
              </caption>
              <thead>
                <tr>
                  <th scope="col">Bang người bán</th>
                  <th scope="col">Bang người mua</th>
                  <th scope="col">Số đơn</th>
                  <th scope="col">Ngày giao TB</th>
                  <th scope="col">Tỷ lệ trễ</th>
                  <th scope="col">Tỷ lệ 1–2 sao</th>
                </tr>
              </thead>
              <tbody>
                {(geoQuery.data?.routes ?? []).map((r, idx) => (
                  <tr key={`${r.seller_state}-${r.customer_state}-${idx}`}>
                    <th scope="row">{r.seller_state}</th>
                    <td>{r.customer_state}</td>
                    <td className="tabular-nums">{formatNumber(r.order_count)}</td>
                    <td className="tabular-nums">{formatNumber(r.avg_delivery_days, 1)}d</td>
                    <td className="tabular-nums">{formatPct(r.late_rate_pct)}</td>
                    <td className="tabular-nums">{formatPct(r.low_rating_rate_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {activeTab === 'sellers' && (
        <div role="tabpanel" className="space-y-4">
          <div className="surface-card p-4 grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
            <div className="flex flex-col gap-1">
              <label htmlFor="seller-min-orders" className="text-xs font-medium text-[var(--text-muted)]">
                Số đơn tối thiểu
              </label>
              <input
                id="seller-min-orders"
                type="number"
                min={1}
                max={500}
                value={minOrders}
                onChange={(e) => {
                  setSellerCursorStack([null])
                  setMinOrders(Math.max(1, Number(e.target.value) || 1))
                }}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="seller-state" className="text-xs font-medium text-[var(--text-muted)]">
                Bang người bán (ví dụ SP, RJ)
              </label>
              <input
                id="seller-state"
                type="text"
                maxLength={2}
                value={sellerState}
                onChange={(e) => {
                  setSellerCursorStack([null])
                  setSellerState(e.target.value.toUpperCase())
                }}
                placeholder="Tất cả"
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="seller-sort" className="text-xs font-medium text-[var(--text-muted)]">
                Sắp xếp giảm dần theo
              </label>
              <select
                id="seller-sort"
                value={sellerSort}
                onChange={(e) => {
                  setSellerCursorStack([null])
                  setSellerSort(e.target.value)
                }}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                <option value="order_count">Số đơn</option>
                <option value="gross_revenue">Doanh thu</option>
                <option value="low_rating_rate_pct">Tỷ lệ 1–2 sao</option>
                <option value="late_rate_pct">Tỷ lệ giao trễ</option>
                <option value="avg_delivery_days">Ngày giao TB</option>
              </select>
            </div>
          </div>

          <div tabIndex={0} role="region" aria-labelledby="sellers-cap" className="table-wrapper">
            <table className="data-table">
              <caption id="sellers-cap" className="visually-hidden">
                Bảng xếp hạng người bán
              </caption>
              <thead>
                <tr>
                  <th scope="col">Seller ID</th>
                  <th scope="col">Bang / Thành phố</th>
                  <th scope="col">Số đơn</th>
                  <th scope="col">Mặt hàng</th>
                  <th scope="col">Doanh thu</th>
                  <th scope="col">Điểm TB</th>
                  <th scope="col">Tỷ lệ 1–2★</th>
                  <th scope="col">Tỷ lệ trễ</th>
                  <th scope="col">Giao TB</th>
                </tr>
              </thead>
              <tbody>
                {(sellersQuery.data?.items ?? []).map((s) => (
                  <tr key={s.seller_id}>
                    <th scope="row">
                      <button
                        type="button"
                        onClick={() => setActiveSellerId(s.seller_id)}
                        className="font-mono text-xs text-[var(--accent)] bg-transparent border-0 p-0 cursor-pointer hover:underline"
                      >
                        {s.seller_id.slice(0, 12)}…
                      </button>
                    </th>
                    <td>
                      {s.seller_state ?? '—'} · {s.seller_city ?? '—'}
                    </td>
                    <td className="tabular-nums">{formatNumber(s.order_count)}</td>
                    <td className="tabular-nums">{formatNumber(s.item_count)}</td>
                    <td className="tabular-nums">{formatBRL(s.gross_revenue)}</td>
                    <td className="tabular-nums">{formatNumber(s.avg_review_score, 2)}</td>
                    <td className="tabular-nums">{formatPct(s.low_rating_rate_pct)}</td>
                    <td className="tabular-nums">{formatPct(s.late_rate_pct)}</td>
                    <td className="tabular-nums">{formatNumber(s.avg_delivery_days, 1)}d</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between">
            <button
              type="button"
              disabled={sellerCursorStack.length <= 1}
              onClick={() => setSellerCursorStack((p) => p.slice(0, -1))}
              className="rounded-lg border border-[var(--border-color)] px-4 py-2 text-sm cursor-pointer disabled:opacity-40"
            >
              ← Trang trước
            </button>
            <span className="text-xs text-[var(--text-muted)]">
              Tổng {formatNumber(sellersQuery.data?.total_sellers)} người bán thỏa mãn
            </span>
            <button
              type="button"
              disabled={!sellersQuery.data?.has_more || !sellersQuery.data?.next_cursor}
              onClick={() => {
                if (sellersQuery.data?.next_cursor) {
                  setSellerCursorStack((p) => [...p, sellersQuery.data.next_cursor])
                }
              }}
              className="rounded-lg border border-[var(--border-color)] px-4 py-2 text-sm cursor-pointer disabled:opacity-40"
            >
              Trang tiếp →
            </button>
          </div>
        </div>
      )}

      <dialog
        ref={dialogRef}
        aria-labelledby="seller-modal-title"
        onClose={() => setActiveSellerId(null)}
        className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-surface)] text-[var(--text-primary)] p-6 max-w-2xl w-[92vw] backdrop:bg-black/50"
      >
        <div className="flex items-start justify-between gap-4 mb-4">
          <div>
            <h2 id="seller-modal-title" className="text-lg font-bold m-0 font-mono">
              Seller {activeSellerId}
            </h2>
            <p className="text-xs text-[var(--text-muted)] m-0 mt-1">
              {sellerDetailQuery.data?.summary.seller_state ?? '—'} ·{' '}
              {sellerDetailQuery.data?.summary.seller_city ?? '—'}
            </p>
          </div>
          <button
            type="button"
            onClick={() => dialogRef.current?.close()}
            className="rounded-lg border border-[var(--border-color)] px-3 py-1.5 text-xs cursor-pointer"
          >
            Đóng
          </button>
        </div>

        {sellerDetailQuery.isLoading ? (
          <p className="text-sm">Đang tải chi tiết người bán…</p>
        ) : sellerDetailQuery.data ? (
          <div className="space-y-4 text-sm">
            <div>
              <h3 className="text-xs font-semibold uppercase text-[var(--text-muted)] mb-2">
                Danh mục bán nhiều nhất
              </h3>
              <div className="flex flex-wrap gap-2">
                {sellerDetailQuery.data.top_categories.map((c) => (
                  <span
                    key={c.category}
                    className="rounded-md bg-[var(--bg-subtle)] px-2.5 py-1 text-xs border border-[var(--border-color)]"
                  >
                    {c.category} ({c.product_count})
                  </span>
                ))}
              </div>
            </div>

            <div>
              <h3 className="text-xs font-semibold uppercase text-[var(--text-muted)] mb-2">
                Đơn hàng gần đây (tối đa 25)
              </h3>
              <ul className="m-0 list-none p-0 space-y-1.5 max-h-60 overflow-auto">
                {sellerDetailQuery.data.recent_orders.map((o) => (
                  <li
                    key={o.order_id}
                    className="flex items-center justify-between rounded border border-[var(--border-color)] px-3 py-1.5 text-xs"
                  >
                    <Link
                      to={`/orders/${o.order_id}`}
                      onClick={() => dialogRef.current?.close()}
                      className="font-mono text-[var(--accent)]"
                    >
                      {o.order_id.slice(0, 14)}…
                    </Link>
                    <span>{o.customer_state}</span>
                    <span className="tabular-nums">{formatBRL(o.total_price)}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        ) : null}
      </dialog>
    </div>
  )
}
