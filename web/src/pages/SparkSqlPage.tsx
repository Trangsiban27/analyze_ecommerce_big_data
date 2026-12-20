import { useQuery } from '@tanstack/react-query'
import type { EChartsOption } from 'echarts'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiClient } from '../api/client'
import { PageControls } from '../components/CommerceList'
import { EChartBox } from '../components/EChartBox'
import { usePagination } from '../hooks/usePagination'
import { formatBRL, formatNumber, formatPct } from '../lib/format'
import { formatSourceLabel } from '../lib/labels'

type TabId = 'queries' | 'routes' | 'sellers'

const SPARK_COLUMN_LABELS: Record<string, string> = {
  order_year_month: 'Tháng',
  order_month: 'Tháng',
  year_month: 'Tháng',
  month: 'Tháng',
  revenue: 'Doanh thu (BRL)',
  order_count: 'Số đơn',
  customer_state: 'Bang khách hàng',
  seller_state: 'Bang người bán',
  late_order_count: 'Số đơn trễ',
  eligible_order_count: 'Số đơn hợp lệ',
  late_rate_pct: 'Tỷ lệ trễ (%)',
  delivery_group: 'Nhóm giao hàng',
  reviewed_order_count: 'Số đơn có đánh giá',
  average_review_score: 'Điểm đánh giá TB',
  category_name_en: 'Danh mục',
  category: 'Danh mục',
  low_rating_count: 'Số đơn 1–2★',
  low_rating_rate_pct: 'Tỷ lệ 1–2★ (%)',
  distance_band: 'Khoảng cách',
  average_max_distance_km: 'Khoảng cách TB (km)',
  average_delivery_days: 'Ngày giao TB',
  main_payment_method: 'Thanh toán',
  payment_type: 'Thanh toán',
  max_installments: 'Số kỳ trả góp',
  payment_segment: 'Phân khúc thanh toán',
  share_pct: 'Tỷ trọng (%)',
  state_group: 'Tuyến giao hàng',
  average_total_freight: 'Phí vận chuyển TB',
  seller_count: 'Số người bán',
}

function formatSparkColumn(col: string): string {
  return SPARK_COLUMN_LABELS[col] ?? col
}

export function SparkSqlPage() {
  const [activeTab, setActiveTab] = useState<TabId>('queries')
  const [source, setSource] = useState<string | undefined>(undefined)
  const [selectedQueryName, setSelectedQueryName] = useState('monthly_revenue')

  const [minOrders, setMinOrders] = useState(20)
  const [sellerState, setSellerState] = useState('')
  const [sellerSort, setSellerSort] = useState('order_count')
  const [gridMetric, setGridMetric] = useState<'low_rating_rate_pct' | 'late_rate_pct' | 'avg_review_score'>('low_rating_rate_pct')
  const [gridState, setGridState] = useState('')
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

  const geoGridQuery = useQuery({
    queryKey: ['geo-grid', gridState],
    queryFn: () =>
      apiClient.geoGrid({
        limit: 1500,
        state: gridState || undefined,
      }),
    enabled: activeTab === 'routes',
  })

  const sellerPagination = usePagination(JSON.stringify([minOrders, sellerState, sellerSort]))
  const { page, limit } = sellerPagination
  const sellersQuery = useQuery({
    queryKey: ['sellers', { minOrders, sellerState, sellerSort, page, limit }],
    queryFn: () =>
      apiClient.sellers({
        min_orders: minOrders,
        state: sellerState || undefined,
        sort_by: sellerSort,
        sort_dir: 'desc',
        page,
        limit,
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

    const metricLabel = formatSparkColumn(metricKey)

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
        name: metricLabel,
        nameGap: 12,
        nameTextStyle: { align: 'left' },
      },
      series: [
        {
          name: metricLabel,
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
        data: ['Đọc MongoDB', 'Spark SQL', 'Ghi MongoDB'],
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
          name: 'Đọc MongoDB',
          type: 'bar',
          stack: 'total',
          data: timings.map((t) => t.source_read_ms),
          itemStyle: { color: '#64748b' },
        },
        {
          name: 'Spark SQL',
          type: 'bar',
          stack: 'total',
          data: timings.map((t) => t.execution_ms),
          itemStyle: { color: '#0f766e' },
        },
        {
          name: 'Ghi MongoDB',
          type: 'bar',
          stack: 'total',
          data: timings.map((t) => t.write_ms),
          itemStyle: { color: '#f59e0b' },
        },
      ],
    }
  }, [bundle])

  const geoGridOption = useMemo<EChartsOption>(() => {
    const cells = geoGridQuery.data?.cells ?? []
    const metricLabel =
      gridMetric === 'low_rating_rate_pct'
        ? 'Tỷ lệ 1–2★ (%)'
        : gridMetric === 'late_rate_pct'
          ? 'Tỷ lệ giao trễ (%)'
          : 'Điểm đánh giá TB'
    const points = cells.map((c) => {
      const val =
        gridMetric === 'low_rating_rate_pct'
          ? (c.low_rating_rate_pct ?? 0)
          : gridMetric === 'late_rate_pct'
            ? (c.late_rate_pct ?? 0)
            : (c.avg_review_score ?? 0)
      return [
        c.lng_center,
        c.lat_center,
        Number(val),
        c.order_count,
        c.dominant_state ?? '—',
        c.total_revenue,
        c.low_rating_rate_pct ?? 0,
        c.late_rate_pct ?? 0,
        c.avg_delivery_days ?? 0,
      ]
    })

    const maxMetric =
      gridMetric === 'avg_review_score'
        ? 5
        : Math.max(25, ...points.map((p) => Number(p[2])))
    const minMetric = gridMetric === 'avg_review_score' ? 1 : 0
    const colors =
      gridMetric === 'avg_review_score'
        ? ['#e11d48', '#f59e0b', '#0f766e']
        : ['#0f766e', '#f59e0b', '#e11d48']

    return {
      tooltip: {
        trigger: 'item',
        confine: true,
        formatter: (params: unknown) => {
          const p = params as { value?: Array<number | string> }
          const v = p.value ?? []
          return [
            `<b>Ô lưới (${Number(v[1]).toFixed(2)}°, ${Number(v[0]).toFixed(2)}°) · Bang ${String(v[4])}</b>`,
            `Số đơn: <b>${Number(v[3]).toLocaleString('vi-VN')}</b>`,
            `Doanh thu: <b>${formatBRL(Number(v[5]))}</b>`,
            `Tỷ lệ 1–2★: <b>${Number(v[6]).toFixed(2)}%</b> · Trễ: <b>${Number(v[7]).toFixed(2)}%</b>`,
            `Giao TB: <b>${Number(v[8]).toFixed(1)} ngày</b>`,
          ].join('<br/>')
        },
      },
      grid: { left: 56, right: 120, top: 28, bottom: 44 },
      xAxis: {
        type: 'value',
        name: 'Kinh độ',
        nameLocation: 'middle',
        nameGap: 26,
        min: -74,
        max: -34,
      },
      yAxis: {
        type: 'value',
        name: 'Vĩ độ',
        min: -34,
        max: 6,
      },
      visualMap: {
        min: minMetric,
        max: maxMetric,
        dimension: 2,
        orient: 'vertical',
        right: 8,
        top: 'center',
        itemHeight: 150,
        textGap: 14,
        text: [metricLabel, ''],
        calculable: true,
        inRange: { color: colors },
      },
      series: [
        {
          name: 'Ô lưới 0.5°',
          type: 'scatter',
          data: points,
          symbolSize: (val: Array<number>) =>
            Math.max(6, Math.min(34, Math.sqrt(Number(val[3] ?? 1)) * 0.45)),
          itemStyle: { opacity: 0.78 },
        },
      ],
    }
  }, [geoGridQuery.data, gridMetric])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold m-0">Phân tích Spark SQL, Tuyến giao &amp; Người bán</h1>
        <Link
          to="/spark-ui"
          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-semibold no-underline text-[var(--accent)] hover:bg-[var(--bg-subtle)]"
        >
          <span>Mở Spark History UI →</span>
        </Link>
      </div>

      <div
        role="tablist"
        aria-label="Phân hệ Spark SQL và tuyến giao"
        className="analytics-tablist"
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
              className="analytics-tab"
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
                Nguồn dữ liệu
              </label>
              <select
                id="spark-source"
                value={bundle?.source ?? source ?? 'orders'}
                onChange={(e) => setSource(e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                {(bundle?.available_sources ?? ['orders']).map((s) => (
                  <option key={s} value={s}>
                    {formatSourceLabel(s)}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="spark-query-select" className="text-xs font-medium text-[var(--text-muted)]">
                Truy vấn
              </label>
              <select
                id="spark-query-select"
                value={currentQuery?.name ?? selectedQueryName}
                onChange={(e) => setSelectedQueryName(e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                {(bundle?.queries ?? []).map((q) => (
                  <option key={q.name} value={q.name}>
                    {q.purpose}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {bundle?.artifact_id && (
            <div className="surface-card px-4 py-3 text-xs text-[var(--text-muted)]">
              Kết quả Spark đã xác minh: <strong>{formatSourceLabel(bundle.source)}</strong>
              {' · '}run <code>{bundle.source_run_id ?? '—'}</code>
              {' · '}data version <code>{bundle.data_version ?? '—'}</code>
              {' · '}artifact <code>{bundle.artifact_id}</code>
            </div>
          )}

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

          {currentQuery && (currentQuery.suppressed_rows ?? 0) > 0 && (
            <div className="surface-card px-4 py-3 text-xs text-[var(--text-muted)]">
              Đã ẩn {formatNumber(currentQuery.suppressed_rows)} nhóm có số đếm dưới ngưỡng tối thiểu {formatNumber(currentQuery.cell_suppression_floor)}.
            </div>
          )}

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <EChartBox
              title={currentQuery?.purpose ?? 'Kết quả Spark SQL'}
              option={queryChartOption}
            />
            <EChartBox
              title="Thời gian thực thi 7 truy vấn"
              option={timingsOption}
            />
          </div>
          {bundle?.artifact_id && (
            <p className="m-0 text-xs text-[var(--text-muted)]">
              Run Q1–Q7 chỉ ghi nhận thời gian Spark collect. Artifact không có số đo riêng cho đọc MongoDB hoặc ghi MongoDB; các trường đó được để trống.
            </p>
          )}

          {currentQuery && currentQuery.rows.length > 0 && (() => {
            const visibleCols = Object.keys(currentQuery.rows[0]).filter(
              (col) => col !== 'source_collection' && col !== '_id',
            )
            return (
              <div tabIndex={0} role="region" aria-labelledby="spark-table-cap" className="table-wrapper">
                <table className="data-table">
                  <caption id="spark-table-cap" className="visually-hidden">
                    Bảng kết quả truy vấn Spark SQL
                  </caption>
                  <thead>
                    <tr>
                      {visibleCols.map((col) => (
                        <th
                          key={col}
                          scope="col"
                          className={typeof currentQuery.rows[0][col] === 'number' ? 'col-num' : ''}
                        >
                          {formatSparkColumn(col)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {currentQuery.rows.map((row, idx) => (
                      <tr key={idx}>
                        {visibleCols.map((col, cIdx) => {
                          const val = row[col]
                          const text =
                            typeof val === 'number' ? formatNumber(val, Number.isInteger(val) ? 0 : 2) : String(val ?? '—')
                          return cIdx === 0 ? (
                            <th key={col} scope="row">
                              {text}
                            </th>
                          ) : (
                            <td key={col} className={typeof val === 'number' ? 'tabular-nums col-num' : ''}>
                              {text}
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          })()}
        </div>
      )}

      {activeTab === 'routes' && (
        <div role="tabpanel" className="space-y-5">
          <h2 className="text-lg font-semibold m-0">
            Phân bố đơn hàng theo không gian (lưới 0.5°)
          </h2>

          <div className="surface-card p-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="flex flex-col gap-1">
              <label htmlFor="geo-grid-metric" className="text-xs font-medium text-[var(--text-muted)]">
                Chỉ số hiển thị
              </label>
              <select
                id="geo-grid-metric"
                value={gridMetric}
                onChange={(e) =>
                  setGridMetric(
                    e.target.value as 'low_rating_rate_pct' | 'late_rate_pct' | 'avg_review_score',
                  )
                }
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                <option value="low_rating_rate_pct">Tỷ lệ 1–2★ (%)</option>
                <option value="late_rate_pct">Tỷ lệ giao trễ (%)</option>
                <option value="avg_review_score">Điểm đánh giá TB</option>
              </select>
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="geo-grid-state" className="text-xs font-medium text-[var(--text-muted)]">
                Bang chủ đạo
              </label>
              <select
                id="geo-grid-state"
                value={gridState}
                onChange={(e) => setGridState(e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                <option value="">Tất cả</option>
                {(geoQuery.data?.states ?? []).map((st) => (
                  <option key={st.state} value={st.state}>
                    {st.state} ({formatNumber(st.order_count)} đơn)
                  </option>
                ))}
              </select>
            </div>
          </div>

          <EChartBox
            title="Mật độ &amp; chất lượng giao hàng theo tọa độ"
            caption={`${formatNumber(geoGridQuery.data?.total_cells)} ô lưới · Kích thước: số đơn · Màu: theo chỉ số đang chọn`}
            option={geoGridOption}
            height={380}
          />

          {(geoGridQuery.data?.cells ?? []).length > 0 && (
            <section className="space-y-2">
              <h3 className="text-base font-semibold m-0">Top 15 ô lưới nhiều đơn nhất</h3>
              <div tabIndex={0} role="region" aria-labelledby="geo-grid-cap" className="table-wrapper">
                <table className="data-table">
                  <caption id="geo-grid-cap" className="visually-hidden">
                    Top 15 ô lưới nhiều đơn nhất
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Tọa độ (Vĩ, Kinh)</th>
                      <th scope="col">Bang chủ đạo</th>
                      <th scope="col" className="col-num">Số đơn</th>
                      <th scope="col" className="col-num">Doanh thu</th>
                      <th scope="col" className="col-num">Tỷ lệ 1–2★</th>
                      <th scope="col" className="col-num">Tỷ lệ trễ</th>
                      <th scope="col" className="col-num">Giao TB</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(geoGridQuery.data?.cells ?? []).slice(0, 15).map((c) => (
                      <tr key={`${c.lat_bin}_${c.lng_bin}`}>
                        <th scope="row" className="font-mono text-xs tabular-nums">
                          {c.lat_center.toFixed(2)}, {c.lng_center.toFixed(2)}
                        </th>
                        <td className="font-semibold">{c.dominant_state ?? '—'}</td>
                        <td className="tabular-nums col-num">{formatNumber(c.order_count)}</td>
                        <td className="tabular-nums col-num">{formatBRL(c.total_revenue)}</td>
                        <td className="tabular-nums col-num">{formatPct(c.low_rating_rate_pct)}</td>
                        <td className="tabular-nums col-num">{formatPct(c.late_rate_pct)}</td>
                        <td className="tabular-nums col-num">{formatNumber(c.avg_delivery_days, 1)} ngày</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <h2 className="text-lg font-semibold m-0">
            Tuyến giao hàng theo bang (Top 150)
          </h2>
          <div tabIndex={0} role="region" aria-labelledby="routes-cap" className="table-wrapper">
            <table className="data-table">
              <caption id="routes-cap" className="visually-hidden">
                Thống kê các tuyến vận chuyển giữa bang người bán và bang người mua
              </caption>
              <thead>
                <tr>
                  <th scope="col">Bang người bán</th>
                  <th scope="col">Bang người mua</th>
                  <th scope="col" className="col-num">Số đơn</th>
                  <th scope="col" className="col-num">Ngày giao TB</th>
                  <th scope="col" className="col-num">Tỷ lệ trễ</th>
                  <th scope="col" className="col-num">Tỷ lệ 1–2★</th>
                </tr>
              </thead>
              <tbody>
                {(geoQuery.data?.routes ?? []).map((r, idx) => (
                  <tr key={`${r.seller_state}-${r.customer_state}-${idx}`}>
                    <th scope="row">{r.seller_state}</th>
                    <td>{r.customer_state}</td>
                    <td className="tabular-nums col-num">{formatNumber(r.order_count)}</td>
                    <td className="tabular-nums col-num">{formatNumber(r.avg_delivery_days, 1)} ngày</td>
                    <td className="tabular-nums col-num">{formatPct(r.late_rate_pct)}</td>
                    <td className="tabular-nums col-num">{formatPct(r.low_rating_rate_pct)}</td>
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
                min={10}
                max={500}
                value={minOrders}
                onChange={(e) => setMinOrders(Math.max(10, Number(e.target.value) || 10))}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="seller-state" className="text-xs font-medium text-[var(--text-muted)]">
                Bang người bán
              </label>
              <input
                id="seller-state"
                type="text"
                maxLength={2}
                value={sellerState}
                onChange={(e) => setSellerState(e.target.value.toUpperCase())}
                placeholder="Tất cả (VD: SP, RJ)"
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="seller-sort" className="text-xs font-medium text-[var(--text-muted)]">
                Sắp xếp theo
              </label>
              <select
                id="seller-sort"
                value={sellerSort}
                onChange={(e) => setSellerSort(e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
              >
                <option value="order_count">Số đơn</option>
                <option value="gross_revenue">Doanh thu</option>
                <option value="low_rating_rate_pct">Tỷ lệ 1–2★</option>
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
                  <th scope="col">Mã người bán</th>
                  <th scope="col">Bang / Thành phố</th>
                  <th scope="col" className="col-num">Số đơn</th>
                  <th scope="col" className="col-num">Số SP</th>
                  <th scope="col" className="col-num">Doanh thu</th>
                  <th scope="col" className="col-num">Điểm TB</th>
                  <th scope="col" className="col-num">Tỷ lệ 1–2★</th>
                  <th scope="col" className="col-num">Tỷ lệ trễ</th>
                  <th scope="col" className="col-num">Giao TB</th>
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
                    <td className="tabular-nums col-num">{formatNumber(s.order_count)}</td>
                    <td className="tabular-nums col-num">{formatNumber(s.item_count)}</td>
                    <td className="tabular-nums col-num">{formatBRL(s.gross_revenue)}</td>
                    <td className="tabular-nums col-num">{formatNumber(s.avg_review_score, 2)}</td>
                    <td className="tabular-nums col-num">{formatPct(s.low_rating_rate_pct)}</td>
                    <td className="tabular-nums col-num">{formatPct(s.late_rate_pct)}</td>
                    <td className="tabular-nums col-num">{formatNumber(s.avg_delivery_days, 1)} ngày</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <p className="m-0 text-xs text-[var(--text-muted)]" role="status">
            {sellersQuery.isPending ? 'Đang tải…' : `${formatNumber(sellersQuery.data?.total_sellers)} người bán phù hợp`}
          </p>
          <PageControls pagination={sellerPagination} total={sellersQuery.data?.total_sellers} />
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
            <h2 id="seller-modal-title" className="text-lg font-bold m-0">
              Người bán <span className="font-mono">{activeSellerId}</span>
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
            <p className="text-xs text-[var(--text-muted)] m-0">
              Số liệu chi tiết được tổng hợp từ tối đa 200 đơn giao gần nhất; không hiển thị từng đơn.
            </p>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              <div className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">Đơn trong mẫu</div>
                <strong>{formatNumber(sellerDetailQuery.data.summary.order_count)}</strong>
              </div>
              <div className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">Sản phẩm</div>
                <strong>{formatNumber(sellerDetailQuery.data.summary.item_count)}</strong>
              </div>
              <div className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">Doanh thu mẫu</div>
                <strong>{formatBRL(sellerDetailQuery.data.summary.gross_revenue)}</strong>
              </div>
              <div className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">Điểm trung bình</div>
                <strong>{formatNumber(sellerDetailQuery.data.summary.avg_review_score, 2)}</strong>
              </div>
              <div className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">Tỷ lệ 1–2★</div>
                <strong>{formatPct(sellerDetailQuery.data.summary.low_rating_rate_pct)}</strong>
              </div>
              <div className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">Tỷ lệ giao trễ</div>
                <strong>{formatPct(sellerDetailQuery.data.summary.late_rate_pct)}</strong>
              </div>
            </div>
            <div>
              <h3 className="text-xs font-semibold uppercase text-[var(--text-muted)] mb-2">
                Danh mục phổ biến trong mẫu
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
          </div>
        ) : null}
      </dialog>
    </div>
  )
}
