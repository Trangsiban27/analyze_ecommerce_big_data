import type { EChartsOption } from 'echarts'
import { CheckCircle2, Gauge, Layers } from 'lucide-react'
import { useId, useMemo, useState } from 'react'
import type { ArtifactStatusResponse } from '../types/api'
import { EChartBox } from './EChartBox'

interface MapReduceTabProps {
  mrData?: ArtifactStatusResponse
}

type JsonRec = Record<string, unknown>

const MR_ENGINE_LABELS: Record<string, string> = {
  DF: 'Spark DF',
  'MR-Py': 'MR-Py (1 luồng)',
  'MR-MP': 'MR-MP (4 tiến trình)',
  'MR-RDD': 'MR-RDD (4 lõi)',
}

export function MapReduceTab({ mrData }: MapReduceTabProps) {
  const routesCapId = useId()
  const trendsCapId = useId()
  const [selectedJob, setSelectedJob] = useState<'J1' | 'J2' | 'J3' | 'J4'>('J1')

  const items = useMemo(() => (mrData?.items ?? []) as JsonRec[], [mrData])
  const benchSummary = useMemo(() => items.find((it) => it.kind === 'summary'), [items])
  const jobsEnvelope = useMemo(() => items.find((it) => it.kind === 'mapreduce_jobs'), [items])
  const jobs = useMemo(() => ((jobsEnvelope?.jobs as JsonRec[] | undefined) ?? []), [jobsEnvelope])

  const comparisonMatrix = useMemo(
    () => ((benchSummary?.comparison_matrix as JsonRec[] | undefined) ?? []),
    [benchSummary],
  )
  const engineSummary = (benchSummary?.engine_summary as Record<string, JsonRec> | undefined) ?? {}

  const scalingOption = useMemo<EChartsOption>(() => {
    const rows = comparisonMatrix
      .filter((r) => String(r.job) === selectedJob)
      .sort((a, b) => Number(a.scale) - Number(b.scale))

    return {
      tooltip: { trigger: 'axis', confine: true },
      legend: {
        top: 0,
        left: 'center',
        type: 'scroll',
        data: ['MR-Py (1 luồng)', 'MR-MP (4 tiến trình)', 'MR-RDD (4 lõi)', 'Spark DF (4 lõi)'],
      },
      grid: { left: 62, right: 24, top: 68, bottom: 44 },
      xAxis: {
        type: 'category',
        data: rows.map((r) => `×${String(r.scale)}`),
        name: 'Hệ số nhân bản dữ liệu',
        nameLocation: 'middle',
        nameGap: 26,
      },
      yAxis: {
        type: 'value',
        name: 'Thời gian (ms)',
        nameGap: 14,
      },
      series: [
        {
          name: 'MR-Py (1 luồng)',
          type: 'line',
          data: rows.map((r) => Number(r.mr_py_ms ?? 0)),
        },
        {
          name: 'MR-MP (4 tiến trình)',
          type: 'line',
          data: rows.map((r) => Number(r.mr_mp_w4_ms ?? 0)),
        },
        {
          name: 'MR-RDD (4 lõi)',
          type: 'line',
          data: rows.map((r) => Number(r.mr_rdd_w4_ms ?? 0)),
        },
        {
          name: 'Spark DF (4 lõi)',
          type: 'line',
          lineStyle: { width: 3 },
          data: rows.map((r) => Number(r.df_w4_ms ?? 0)),
        },
      ],
    }
  }, [comparisonMatrix, selectedJob])

  const j2Doc = useMemo(() => jobs.find((j) => j.job === 'J2'), [jobs])
  const j3Doc = useMemo(() => jobs.find((j) => j.job === 'J3'), [jobs])
  const j4Doc = useMemo(() => jobs.find((j) => j.job === 'J4'), [jobs])

  const j3Distinctive = useMemo(
    () => ((j3Doc?.distinctive_complaint_words as JsonRec[] | undefined) ?? []).slice(0, 12),
    [j3Doc],
  )
  const j3ChartOption = useMemo<EChartsOption>(() => {
    const ordered = [...j3Distinctive].reverse()
    return {
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' } },
      grid: { left: 16, right: 28, top: 16, bottom: 38, containLabel: true },
      xAxis: {
        type: 'value',
        name: 'Tỷ suất tần suất (1–2 sao / 4–5 sao)',
        nameLocation: 'middle',
        nameGap: 24,
      },
      yAxis: {
        type: 'category',
        data: ordered.map((w) => String(w.word)),
      },
      series: [
        {
          name: 'Độ đặc trưng khiếu nại',
          type: 'bar',
          itemStyle: { color: '#e11d48', borderRadius: [0, 4, 4, 0] },
          data: ordered.map((w) => Number(w.low_vs_high_share_ratio ?? 0)),
        },
      ],
    }
  }, [j3Distinctive])

  const topRoutes = useMemo(
    () => ((j2Doc?.top_routes_by_volume as JsonRec[] | undefined) ?? []).slice(0, 10),
    [j2Doc],
  )
  const topCategoryMonths = useMemo(
    () => ((j4Doc?.top_category_months_by_low_rate as JsonRec[] | undefined) ?? []).slice(0, 10),
    [j4Doc],
  )

  if (!mrData?.available) {
    return (
      <div className="surface-card p-5 text-sm text-[var(--text-muted)]">
        {mrData?.message ?? 'Chưa có kết quả MapReduce (J1–J4, E12).'}
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {benchSummary && (
        <div className="surface-card p-4 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
              <span className="text-sm font-semibold">
                Kiểm chứng đồng nhất 4 phương án (MR-Py, MR-MP, MR-RDD, DF) trên J1–J4:{' '}
                {benchSummary.parity_all_passed ? 'Đạt 100%' : 'Cần kiểm tra'}
              </span>
            </div>
            <span className="text-xs font-mono text-[var(--text-muted)] tabular-nums">
              Sai lệch tối đa: {String(benchSummary.max_int_diff ?? 0)} (số nguyên) ·{' '}
              {benchSummary.max_float_diff !== undefined
                ? Number(benchSummary.max_float_diff).toExponential(2)
                : '0'}{' '}
              (số thực)
            </span>
          </div>
          {benchSummary.h8_conclusion ? (
            <p className="text-xs text-[var(--text-muted)] m-0">{String(benchSummary.h8_conclusion)}</p>
          ) : null}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {(['DF', 'MR-Py', 'MR-MP', 'MR-RDD'] as const).map((eng) => {
          const info = engineSummary[eng]
          if (!info) return null
          return (
            <article key={eng} className="surface-card p-4 space-y-1">
              <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
                <span className="font-semibold">{MR_ENGINE_LABELS[eng] ?? eng}</span>
                {eng === 'DF' ? (
                  <Layers className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
                ) : (
                  <Gauge className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
                )}
              </div>
              <div className="text-xl font-bold tabular-nums">
                {Number(info.mean_elapsed_ms ?? 0).toFixed(1)} ms
              </div>
              <p className="text-xs text-[var(--text-muted)] m-0 tabular-nums">
                Tăng tốc tối đa: <strong>{Number(info.max_speedup_vs_mr_py ?? 1).toFixed(2)}×</strong> · RAM TB:{' '}
                {Number(info.mean_peak_memory_mb ?? 0).toFixed(1)} MB
              </p>
            </article>
          )
        })}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {comparisonMatrix.length > 0 && (
          <EChartBox
            title="Hiệu năng mở rộng E12 theo hệ số dữ liệu"
            headerRight={
              <select
                aria-label="Chọn bài toán MapReduce E12"
                value={selectedJob}
                onChange={(e) => setSelectedJob(e.target.value as 'J1' | 'J2' | 'J3' | 'J4')}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs min-h-[36px]"
              >
                <option value="J1">J1 — Gom 1 triệu tọa độ theo ZIP</option>
                <option value="J2">J2 — Ma trận tuyến giao hàng</option>
                <option value="J3">J3 — Đếm từ bình luận theo nhóm sao</option>
                <option value="J4">J4 — Tỷ lệ 1–2★ Danh mục × Tháng</option>
              </select>
            }
            caption="Thời gian thực thi trung vị (ms) theo từng hệ số dữ liệu."
            option={scalingOption}
            height={365}
          />
        )}

        {j3Distinctive.length > 0 && (
          <EChartBox
            title="Từ khóa đặc trưng bình luận 1–2★ (MapReduce J3)"
            caption={`${Number((j3Doc?.stats as JsonRec | undefined)?.unique_group_word_pairs ?? 0).toLocaleString('vi-VN')} cặp từ phân tích (1–2★ so với 4–5★).`}
            option={j3ChartOption}
            height={380}
          />
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {topRoutes.length > 0 && (
          <section aria-label="Tuyến giao hàng trọng điểm J2" className="space-y-2">
            <h3 className="text-base font-semibold m-0">Top tuyến vận chuyển theo sản lượng (MapReduce J2)</h3>
            <div tabIndex={0} role="region" aria-labelledby={routesCapId} className="table-wrapper">
              <table className="data-table">
                <caption id={routesCapId} className="visually-hidden">
                  Top tuyến bang người bán đến bang người mua tính bằng MapReduce J2
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Tuyến</th>
                    <th scope="col" className="col-num">Số đơn</th>
                    <th scope="col" className="col-num">Ngày giao TB</th>
                    <th scope="col" className="col-num">Tỷ lệ trễ</th>
                    <th scope="col" className="col-num">Tỷ lệ 1–2★</th>
                  </tr>
                </thead>
                <tbody>
                  {topRoutes.map((r, idx) => (
                    <tr key={idx}>
                      <th scope="row" className="font-mono text-xs">
                        {String(r.seller_state)} → {String(r.customer_state)}
                      </th>
                      <td className="tabular-nums col-num">{Number(r.order_count ?? 0).toLocaleString('vi-VN')}</td>
                      <td className="tabular-nums col-num">{Number(r.avg_delivery_days ?? 0).toFixed(1)} ngày</td>
                      <td className="tabular-nums col-num">{Number(r.late_rate_pct ?? 0).toFixed(2)}%</td>
                      <td className="tabular-nums font-semibold col-num">{Number(r.low_rate_pct ?? 0).toFixed(2)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {topCategoryMonths.length > 0 && (
          <section aria-label="Danh mục theo tháng có tỷ lệ thấp cao J4" className="space-y-2">
            <h3 className="text-base font-semibold m-0">Điểm nóng Danh mục × Tháng (MapReduce J4)</h3>
            <div tabIndex={0} role="region" aria-labelledby={trendsCapId} className="table-wrapper">
              <table className="data-table">
                <caption id={trendsCapId} className="visually-hidden">
                  Các cặp danh mục và tháng có tỷ lệ đánh giá 1-2 sao cao nhất từ MapReduce J4
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Danh mục</th>
                    <th scope="col">Tháng</th>
                    <th scope="col" className="col-num">Số đơn</th>
                    <th scope="col" className="col-num">Tỷ lệ 1–2★</th>
                  </tr>
                </thead>
                <tbody>
                  {topCategoryMonths.map((r, idx) => (
                    <tr key={idx}>
                      <th scope="row" className="text-xs font-mono">
                        {String(r.most_expensive_item_category)}
                      </th>
                      <td className="tabular-nums font-mono text-xs">{String(r.order_year_month)}</td>
                      <td className="tabular-nums col-num">{Number(r.order_count ?? 0).toLocaleString('vi-VN')}</td>
                      <td className="tabular-nums font-semibold text-rose-700 dark:text-rose-300 col-num">
                        {Number(r.low_rate_pct ?? 0).toFixed(2)}%
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </div>
    </div>
  )
}
