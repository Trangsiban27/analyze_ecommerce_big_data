import { useQuery } from '@tanstack/react-query'
import type { EChartsOption } from 'echarts'
import { MapPin, PackageCheck, ShoppingBag, Star, Truck, UsersRound, Wallet } from 'lucide-react'
import { useEffect, useMemo } from 'react'
import { apiClient } from '../api/client'
import { EChartBox } from '../components/EChartBox'
import { formatBRL, formatNumber, formatPct } from '../lib/format'
import { formatSourceLabel } from '../lib/labels'

export function ResearchOverviewPage() {
  useEffect(() => {
    document.title = 'Tổng quan Olist | Olist Analytics'
  }, [])

  const overviewQuery = useQuery({
    queryKey: ['research-overview', 'orders'],
    queryFn: () => apiClient.overview({ source: 'orders' }),
    refetchInterval: 30_000,
  })
  const timeseriesQuery = useQuery({
    queryKey: ['research-overview-timeseries', 'orders', 'month'],
    queryFn: () => apiClient.timeseries({ source: 'orders', granularity: 'month' }),
    refetchInterval: 30_000,
  })

  const overview = overviewQuery.data
  const timeseries = timeseriesQuery.data
  const points = timeseriesQuery.data?.points ?? []
  const generationMismatch = Boolean(
    overview?.source_generation
    && timeseries?.source_generation
    && overview.source_generation !== timeseries.source_generation,
  )

  useEffect(() => {
    if (!generationMismatch) return undefined
    const timer = window.setTimeout(() => {
      void overviewQuery.refetch()
      void timeseriesQuery.refetch()
    }, 1_000)
    return () => window.clearTimeout(timer)
  }, [generationMismatch, overviewQuery.refetch, timeseriesQuery.refetch])

  const trendOption = useMemo<EChartsOption>(() => ({
    tooltip: { trigger: 'axis', confine: true },
    legend: { top: 0, data: ['Số đơn', 'Giao trễ', 'Đánh giá 1–2★'] },
    grid: { left: 58, right: 60, top: 48, bottom: 38 },
    xAxis: { type: 'category', data: points.map((point) => point.period), axisLabel: { hideOverlap: true } },
    yAxis: [
      { type: 'value', name: 'Đơn' },
      { type: 'value', name: '%', min: 0, max: 100 },
    ],
    series: [
      {
        name: 'Số đơn',
        type: 'bar',
        data: points.map((point) => point.order_count),
        itemStyle: { color: '#0f766e', borderRadius: [4, 4, 0, 0] },
      },
      {
        name: 'Giao trễ',
        type: 'line',
        yAxisIndex: 1,
        connectNulls: false,
        data: points.map((point) => point.late_rate_pct),
        itemStyle: { color: '#e11d48' },
      },
      {
        name: 'Đánh giá 1–2★',
        type: 'line',
        yAxisIndex: 1,
        connectNulls: false,
        data: points.map((point) => point.low_rating_rate_pct),
        itemStyle: { color: '#6366f1' },
      },
    ],
  }), [points])

  const cards = [
    {
      title: 'Tổng đơn hàng',
      value: formatNumber(overview?.order_count),
      detail: `${formatNumber(overview?.delivered_count)} đơn đã giao`,
      icon: ShoppingBag,
    },
    {
      title: 'Tổng giá trị thanh toán',
      value: formatBRL(overview?.revenue),
      detail: `Trên ${formatNumber(overview?.order_count)} đơn`,
      icon: Wallet,
    },
    {
      title: 'Giao trễ',
      value: formatPct(overview?.late_percentage),
      detail: `${formatNumber(overview?.late_orders)} / ${formatNumber(overview?.eligible_orders)} đơn đủ điều kiện`,
      icon: Truck,
    },
    {
      title: 'Đánh giá trung bình',
      value: overview?.average_score == null ? '—' : `${formatNumber(overview.average_score, 2)} / 5`,
      detail: `${formatPct(overview?.low_rating_rate_pct)} đánh giá 1–2★ · ${formatNumber(overview?.low_rating_count)} / ${formatNumber(overview?.review_count)} lượt`,
      icon: Star,
    },
    {
      title: 'Khoảng cách giao hàng TB',
      value: overview?.average_distance_km == null ? '—' : `${formatNumber(overview.average_distance_km, 1)} km`,
      detail: `Trên ${formatNumber(overview?.distance_order_count)} đơn có khoảng cách`,
      icon: MapPin,
    },
    {
      title: 'Đơn nhiều người bán',
      value: formatPct(overview?.multi_seller_pct),
      detail: `${formatNumber(overview?.multi_seller_orders)} / ${formatNumber(overview?.delivered_count)} đơn đã giao`,
      icon: UsersRound,
    },
  ]

  return (
    <main className="space-y-6">
      <header>
        <p className="text-sm text-[var(--text-muted)] m-0">Không gian nghiên cứu · Olist Brazil</p>
        <h1 className="text-2xl font-bold m-0 mt-1">Tổng quan Olist</h1>
        <p className="text-sm text-[var(--text-muted)] m-0 mt-2 max-w-3xl">
          Các chỉ số mô tả trên snapshot nguồn Olist đã duyệt. Đây là dữ liệu lịch sử, không phải giám sát đơn Commerce trực tiếp hay dự đoán rủi ro.
        </p>
      </header>

      {overview && (
        <section className="surface-card flex flex-wrap gap-x-5 gap-y-2 px-4 py-3 text-xs text-[var(--text-muted)]" aria-label="Nguồn và phiên bản dữ liệu">
          <span>Nguồn: <strong className="font-medium text-[var(--text-primary)]">{formatSourceLabel(overview.source)} ({overview.source})</strong></span>
          <span>Bảng feature: <code className="font-mono text-[var(--text-primary)]">{overview.feature_collection}</code></span>
          <span>Phiên bản dữ liệu: <code className="font-mono text-[var(--text-primary)]">{overview.data_version}</code></span>
          <span className="break-all">Generation nguồn: <code className="font-mono text-[var(--text-primary)]">{overview.source_generation}</code></span>
          <span>{overview.cached ? 'Đọc từ cache cùng phiên bản nguồn' : 'Đọc từ nguồn hiện hành'}</span>
          <span role="status" aria-live="polite">
            {generationMismatch
              ? 'Generation vừa đổi; đang đồng bộ KPI và biểu đồ…'
              : overviewQuery.isFetching || timeseriesQuery.isFetching
              ? 'Đang kiểm tra snapshot nguồn…'
              : 'Tự kiểm tra generation mỗi 30 giây khi trang đang hoạt động'}
          </span>
        </section>
      )}

      {overviewQuery.isError && (
        <div className="surface-card border-rose-500/40 bg-rose-500/10 p-4 text-sm" role="alert">
          <p className="m-0">Không tải được tổng quan Olist. Kiểm tra quyền đọc nguồn đã duyệt và kết nối API.</p>
          <button type="button" className="mt-3 rounded-lg border border-[var(--border-color)] px-3 py-2 font-medium" onClick={() => void overviewQuery.refetch()}>
            Thử lại
          </button>
        </div>
      )}

      <section aria-label="Chỉ số tổng quan Olist" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {cards.map(({ title, value, detail, icon: Icon }) => (
          <article className="surface-card p-4" key={title}>
            <div className="flex items-center justify-between gap-3 text-xs text-[var(--text-muted)]">
              <span>{title}</span><Icon className="h-4 w-4" aria-hidden="true" />
            </div>
            <div className="mt-2 text-xl font-bold tabular-nums tracking-tight">{overviewQuery.isLoading ? '…' : value}</div>
            <p className="mt-1 mb-0 text-xs text-[var(--text-muted)]">{detail}</p>
          </article>
        ))}
      </section>

      {timeseriesQuery.isError ? (
        <div className="surface-card p-4 text-sm text-[var(--text-muted)]" role="status">
          Chưa tải được chuỗi thời gian; các KPI tổng quan vẫn được hiển thị khi API overview sẵn sàng.
        </div>
      ) : points.length > 0 ? (
        <EChartBox
          title="Đơn hàng và chất lượng theo tháng"
          option={trendOption}
          height={340}
          caption="Tỷ lệ giao trễ và đánh giá 1–2★ giữ mẫu số của từng tháng; nhóm không có mẫu số được để trống."
          headerRight={timeseriesQuery.isFetching ? <span className="text-xs text-[var(--text-muted)]">Đang cập nhật…</span> : undefined}
        />
      ) : overviewQuery.isLoading || timeseriesQuery.isLoading ? (
        <div className="surface-card p-4 text-sm text-[var(--text-muted)]" role="status">Đang tải xu hướng theo tháng…</div>
      ) : null}

      <aside className="surface-card flex items-start gap-3 p-4 text-sm text-[var(--text-muted)]">
        <PackageCheck className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <p className="m-0">
          Mẫu số được trình bày cùng từng tỷ lệ: giao trễ / đơn đủ điều kiện, đánh giá 1–2★ / lượt review, khoảng cách / đơn có khoảng cách. Kết quả R và đánh giá mô hình nằm trong mục “So sánh ML & R”.
        </p>
      </aside>
    </main>
  )
}
