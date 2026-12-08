import { useQuery } from '@tanstack/react-query'
import type { EChartsOption } from 'echarts'
import { RotateCcw, ShoppingBag, Truck, Wallet, Star, MapPin } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { apiClient } from '../api/client'
import { EChartBox } from '../components/EChartBox'
import { PredictionDemoWorkbench } from '../components/PredictionDemoWorkbench'
import { CacheStatusPill } from '../components/StatusBadges'
import { formatBRL, formatNumber, formatPct } from '../lib/format'
import type { TimeseriesPoint } from '../types/api'

const EMPTY_POINTS: TimeseriesPoint[] = []

export function DashboardPage() {
  const [source, setSource] = useState('auto')
  const [stateFilter, setStateFilter] = useState('')
  const [categoryFilter, setCategoryFilter] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [granularity, setGranularity] = useState<'month' | 'week' | 'day'>('month')

  useEffect(() => {
    document.title = 'Tổng quan | Olist Analytics'
  }, [])

  const filterParams = useMemo(
    () => ({
      source,
      state: stateFilter || undefined,
      category: categoryFilter || undefined,
      from: dateFrom || undefined,
      to: dateTo || undefined,
    }),
    [source, stateFilter, categoryFilter, dateFrom, dateTo],
  )

  const overviewQuery = useQuery({
    queryKey: ['overview', filterParams],
    queryFn: () => apiClient.overview(filterParams),
  })

  const timeseriesQuery = useQuery({
    queryKey: ['timeseries', { ...filterParams, granularity }],
    queryFn: () => apiClient.timeseries({ ...filterParams, granularity }),
  })

  const facetsQuery = useQuery({
    queryKey: ['orders-facets-dashboard', source],
    queryFn: () => apiClient.ordersFacets({ source }),
  })

  const sparkSqlQuery = useQuery({
    queryKey: ['spark-sql', source === 'clean_orders' ? 'clean_orders' : 'orders'],
    queryFn: () => apiClient.sparkSql(source === 'clean_orders' ? 'clean_orders' : 'orders'),
  })

  const geoQuery = useQuery({
    queryKey: ['geo-overview', source],
    queryFn: () => apiClient.geoOverview(source),
  })

  const kpis = overviewQuery.data
  const points = timeseriesQuery.data?.points ?? EMPTY_POINTS

  const revenueOrdersOption = useMemo<EChartsOption>(
    () => ({
      tooltip: { trigger: 'axis', confine: true },
      legend: {
        top: 0,
        left: 'center',
        itemGap: 18,
        data: ['Doanh thu (BRL)', 'Số đơn'],
      },
      grid: { left: 68, right: 54, top: 58, bottom: 72 },
      dataZoom: [{ type: 'inside' }, { type: 'slider', bottom: 8, height: 22 }],
      xAxis: {
        type: 'category',
        data: points.map((p) => p.period),
        axisLabel: { hideOverlap: true },
      },
      yAxis: [
        { type: 'value', name: 'BRL', nameGap: 12 },
        { type: 'value', name: 'Đơn', nameGap: 12 },
      ],
      series: [
        {
          name: 'Doanh thu (BRL)',
          type: 'bar',
          data: points.map((p) => p.revenue),
          itemStyle: { color: '#0f766e', borderRadius: [4, 4, 0, 0] },
        },
        {
          name: 'Số đơn',
          type: 'line',
          yAxisIndex: 1,
          smooth: true,
          data: points.map((p) => p.order_count),
          itemStyle: { color: '#f59e0b' },
        },
      ],
    }),
    [points],
  )

  const qualityTrendOption = useMemo<EChartsOption>(
    () => ({
      tooltip: { trigger: 'axis', confine: true },
      legend: {
        top: 0,
        left: 'center',
        itemGap: 18,
        data: ['Tỷ lệ giao trễ (%)', 'Tỷ lệ 1–2 sao (%)'],
      },
      grid: { left: 48, right: 24, top: 58, bottom: 42 },
      xAxis: {
        type: 'category',
        data: points.map((p) => p.period),
        axisLabel: { hideOverlap: true },
      },
      yAxis: { type: 'value', name: '%', nameGap: 12 },
      series: [
        {
          name: 'Tỷ lệ giao trễ (%)',
          type: 'line',
          smooth: true,
          data: points.map((p) => p.late_rate_pct),
          itemStyle: { color: '#e11d48' },
        },
        {
          name: 'Tỷ lệ 1–2 sao (%)',
          type: 'line',
          smooth: true,
          data: points.map((p) => p.low_rating_rate_pct),
          itemStyle: { color: '#6366f1' },
        },
      ],
    }),
    [points],
  )

  const stateScatterOption = useMemo<EChartsOption>(() => {
    const states = [...(geoQuery.data?.states ?? [])]
      .filter((s) => s.lat !== null && s.lng !== null)
      .sort((a, b) => b.order_count - a.order_count)
    const eastCoastStates = new Set(['PB', 'PE', 'AL', 'SE', 'ES', 'RJ'])
    const labelOverrides: Record<string, 'left' | 'right' | 'top' | 'bottom'> = {
      SC: 'left',
    }
    return {
      tooltip: {
        trigger: 'item',
        confine: true,
        formatter: (params: unknown) => {
          const item = params as { data?: { raw?: (typeof states)[number] } }
          const s = item.data?.raw
          if (!s) return ''
          return [
            `<strong>Bang ${s.state}</strong>`,
            `Số đơn: ${formatNumber(s.order_count)}`,
            `Tỷ lệ trễ: ${formatPct(s.late_rate_pct)}`,
            `Tỷ lệ 1–2 sao: ${formatPct(s.low_rating_rate_pct)}`,
            `Giao TB: ${formatNumber(s.avg_delivery_days, 1)} ngày`,
          ].join('<br/>')
        },
      },
      grid: { left: 52, right: 24, top: 56, bottom: 52 },
      xAxis: {
        type: 'value',
        name: 'Kinh độ',
        nameLocation: 'middle',
        nameGap: 28,
        min: -75,
        max: -25,
        interval: 10,
      },
      yAxis: {
        type: 'value',
        name: 'Vĩ độ',
        nameGap: 12,
        min: -40,
        max: 10,
        interval: 10,
      },
      visualMap: {
        min: 0,
        max: 25,
        dimension: 2,
        orient: 'horizontal',
        right: 12,
        top: 0,
        text: ['Trễ cao (%)', 'Thấp'],
        inRange: { color: ['#10b981', '#f59e0b', '#e11d48'] },
      },
      series: [
        {
          type: 'scatter',
          label: { show: true, formatter: '{b}', position: 'top', fontSize: 10 },
          labelLayout: { moveOverlap: 'shiftY', hideOverlap: true },
          data: states.map((s) => {
            const pos = labelOverrides[s.state] ?? (eastCoastStates.has(s.state) ? 'right' : undefined)
            return {
              name: s.state,
              value: [s.lng, s.lat, s.late_rate_pct ?? 0, s.order_count],
              symbolSize: Math.max(10, Math.min(44, Math.sqrt(s.order_count) * 0.25)),
              ...(pos ? { label: { position: pos } } : {}),
              raw: s,
            }
          }),
        },
      ],
    }
  }, [geoQuery.data])

  const categoryOption = useMemo<EChartsOption>(() => {
    const catQuery = sparkSqlQuery.data?.queries.find(
      (q) => q.name === 'low_rating_by_category',
    )
    const rows = [...(catQuery?.rows ?? [])].reverse()
    return {
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' } },
      grid: { left: 12, right: 24, top: 16, bottom: 48, containLabel: true },
      xAxis: {
        type: 'value',
        name: '% 1–2 sao',
        nameLocation: 'middle',
        nameGap: 26,
      },
      yAxis: {
        type: 'category',
        data: rows.map((r) => String(r.category_name_en ?? '')),
        axisLabel: { width: 165, overflow: 'truncate' },
      },
      series: [
        {
          name: 'Tỷ lệ 1–2 sao (%)',
          type: 'bar',
          data: rows.map((r) => Number(r.low_rating_rate_pct ?? 0)),
          itemStyle: { color: '#e11d48', borderRadius: [0, 4, 4, 0] },
        },
      ],
    }
  }, [sparkSqlQuery.data])

  const resetFilters = () => {
    setSource('auto')
    setStateFilter('')
    setCategoryFilter('')
    setDateFrom('')
    setDateTo('')
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold m-0">Dashboard tổng quan &amp; Demo Dự đoán Rủi ro</h1>
          <p className="text-sm text-[var(--text-muted)] m-0 mt-1">
            Thử trực tiếp mô hình XGBoost hiệu chỉnh Platt ở đầu trang, kèm theo toàn bộ bộ lọc và KPI tổng quan từ MongoDB &amp; Spark SQL
            {kpis ? ` · nguồn ${kpis.feature_collection}` : ''}
          </p>
        </div>
        <CacheStatusPill cached={kpis?.cached} />
      </div>

      <PredictionDemoWorkbench showAnalyticsLink />

      <div className="flex flex-wrap items-baseline justify-between gap-2 pt-2">
        <h2 className="text-lg font-semibold m-0">Thống kê &amp; Xu hướng hệ thống Olist</h2>
        <span className="text-xs text-[var(--text-muted)]">
          Bộ lọc áp dụng cho 5 thẻ KPI và biểu đồ tổng quan bên dưới
        </span>
      </div>

      <search>
        <form
          onSubmit={(e) => e.preventDefault()}
          className="surface-card p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 items-end"
          aria-label="Bộ lọc dashboard tổng quan"
        >
          <div className="flex flex-col gap-1">
            <label htmlFor="dash-source" className="text-xs font-medium text-[var(--text-muted)]">
              Nguồn dữ liệu
            </label>
            <select
              id="dash-source"
              name="source"
              value={source}
              onChange={(e) => setSource(e.target.value)}
              className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
            >
              <option value="auto">Tự động (mới nhất)</option>
              <option value="orders">orders (Raw)</option>
              <option value="clean_orders">clean_orders (Repaired)</option>
            </select>
          </div>

          <div className="flex flex-col gap-1">
            <label htmlFor="dash-state" className="text-xs font-medium text-[var(--text-muted)]">
              Bang người mua
            </label>
            <select
              id="dash-state"
              name="state"
              value={stateFilter}
              onChange={(e) => setStateFilter(e.target.value)}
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

          <div className="flex flex-col gap-1">
            <label htmlFor="dash-cat" className="text-xs font-medium text-[var(--text-muted)]">
              Danh mục chính
            </label>
            <select
              id="dash-cat"
              name="category"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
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
            <label htmlFor="dash-from" className="text-xs font-medium text-[var(--text-muted)]">
              Từ ngày đặt
            </label>
            <input
              id="dash-from"
              name="from"
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
            />
          </div>

          <div className="flex flex-col gap-1">
            <label htmlFor="dash-to" className="text-xs font-medium text-[var(--text-muted)]">
              Đến ngày đặt
            </label>
            <input
              id="dash-to"
              name="to"
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[40px]"
            />
          </div>

          <button
            type="button"
            onClick={resetFilters}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-[var(--border-color)] px-3 py-2 text-sm font-medium min-h-[40px] cursor-pointer hover:bg-[var(--bg-subtle)]"
          >
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            <span>Đặt lại lọc</span>
          </button>
        </form>
      </search>

      {overviewQuery.isError && (
        <div role="alert" className="surface-card p-4 border-rose-500/40 bg-rose-500/10 text-sm">
          Không tải được dữ liệu từ FastAPI/MongoDB. Hãy đảm bảo MongoDB (`docker compose up -d`) và API đang chạy.
        </div>
      )}

      <section aria-label="Chỉ số KPI chính" className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4">
        <article className="surface-card p-4">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>Tổng đơn hàng</span>
            <ShoppingBag className="h-4 w-4" aria-hidden="true" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums">
            {overviewQuery.isLoading ? '…' : formatNumber(kpis?.order_count)}
          </div>
          <div className="mt-1 text-xs text-[var(--text-muted)]">
            {formatNumber(kpis?.delivered_count)} đơn delivered
          </div>
        </article>

        <article className="surface-card p-4">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>Doanh thu</span>
            <Wallet className="h-4 w-4" aria-hidden="true" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums">
            {overviewQuery.isLoading ? '…' : formatBRL(kpis?.revenue)}
          </div>
          <div className="mt-1 text-xs text-[var(--text-muted)]">
            Tổng payment hoặc giá + ship
          </div>
        </article>

        <article className="surface-card p-4">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>Tỷ lệ giao trễ</span>
            <Truck className="h-4 w-4" aria-hidden="true" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums">
            {overviewQuery.isLoading ? '…' : formatPct(kpis?.late_percentage)}
          </div>
          <div className="mt-1 text-xs text-[var(--text-muted)]">
            {formatNumber(kpis?.late_orders)} / {formatNumber(kpis?.eligible_orders)} đơn
          </div>
        </article>

        <article className="surface-card p-4">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>Điểm review TB</span>
            <Star className="h-4 w-4" aria-hidden="true" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums">
            {overviewQuery.isLoading
              ? '…'
              : kpis?.average_score !== null && kpis?.average_score !== undefined
                ? `${formatNumber(kpis.average_score, 2)} / 5`
                : '—'}
          </div>
          <div className="mt-1 text-xs text-[var(--text-muted)]">
            1–2 sao: {formatPct(kpis?.low_rating_rate_pct)} ({formatNumber(kpis?.review_count)} review)
          </div>
        </article>

        <article className="surface-card p-4">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>Khoảng cách TB</span>
            <MapPin className="h-4 w-4" aria-hidden="true" />
          </div>
          <div className="mt-2 text-2xl font-bold tabular-nums">
            {overviewQuery.isLoading
              ? '…'
              : kpis?.average_distance_km !== null && kpis?.average_distance_km !== undefined
                ? `${formatNumber(kpis.average_distance_km, 1)} km`
                : '—'}
          </div>
          <div className="mt-1 text-xs text-[var(--text-muted)]">
            Đơn ≥2 người bán: {formatPct(kpis?.multi_seller_pct)}
          </div>
        </article>
      </section>

      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h2 className="text-lg font-semibold m-0">Xu hướng theo thời gian</h2>
        <div className="flex items-center gap-2">
          <label htmlFor="granularity-select" className="text-xs text-[var(--text-muted)]">
            Chu kỳ gộp:
          </label>
          <select
            id="granularity-select"
            value={granularity}
            onChange={(e) => setGranularity(e.target.value as 'month' | 'week' | 'day')}
            className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs min-h-[34px]"
          >
            <option value="month">Theo tháng</option>
            <option value="week">Theo tuần</option>
            <option value="day">Theo ngày</option>
          </select>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <EChartBox
          title="Doanh thu và số đơn theo thời gian"
          caption="Kéo thanh dataZoom bên dưới để phóng to giai đoạn cao điểm (ví dụ Black Friday 11/2017)."
          option={revenueOrdersOption}
        />
        <EChartBox
          title="Tỷ lệ giao trễ và đánh giá thấp (1–2 sao)"
          caption="Biến động tỷ lệ giao trễ theo ngày lịch và tỷ lệ review tiêu cực theo thời gian."
          option={qualityTrendOption}
        />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <EChartBox
          title="Phân bố bang theo tọa độ Brazil (từ geo_zip)"
          caption="Kích thước điểm thể hiện số đơn; màu sắc thể hiện tỷ lệ giao trễ (%) tại từng bang."
          option={stateScatterOption}
        />
        <EChartBox
          title="Top 10 danh mục có tỷ lệ 1–2 sao cao nhất (≥ 100 đơn)"
          caption="Kết quả tính sẵn từ Spark SQL (agg_low_rating_by_category) theo mặt hàng đắt nhất của đơn."
          option={categoryOption}
        />
      </div>
    </div>
  )
}
