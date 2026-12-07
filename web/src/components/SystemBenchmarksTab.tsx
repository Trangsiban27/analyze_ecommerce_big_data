import type { EChartsOption } from 'echarts'
import { CheckCircle2, Cpu, Gauge, Server, Zap } from 'lucide-react'
import { useId, useMemo } from 'react'
import type { ArtifactStatusResponse } from '../types/api'
import { EChartBox } from './EChartBox'

interface SystemBenchmarksTabProps {
  pipelineData?: ArtifactStatusResponse
  apiCacheData?: ArtifactStatusResponse
}

type JsonRec = Record<string, unknown>

export function SystemBenchmarksTab({
  pipelineData,
  apiCacheData,
}: SystemBenchmarksTabProps) {
  const e10CapId = useId()
  const e13CapId = useId()

  const e10Doc = useMemo(
    () => (pipelineData?.items?.[0] as JsonRec | undefined) ?? undefined,
    [pipelineData],
  )
  const e13Doc = useMemo(
    () => (apiCacheData?.items?.[0] as JsonRec | undefined) ?? undefined,
    [apiCacheData],
  )

  const e10Summary = (e10Doc?.summary as JsonRec | undefined) ?? {}
  const e10Runs = useMemo(() => ((e10Doc?.runs as JsonRec[] | undefined) ?? []), [e10Doc])
  const e13Summary = (e13Doc?.summary as JsonRec | undefined) ?? {}
  const e13Runs = useMemo(() => ((e13Doc?.runs as JsonRec[] | undefined) ?? []), [e13Doc])

  const e10LatencyOption = useMemo<EChartsOption>(() => {
    const scales = Array.from(new Set(e10Runs.map((r) => Number(r.scale)))).sort((a, b) => a - b)
    const seriesFor = (pipelineId: string, name: string, color: string) => ({
      name,
      type: 'line' as const,
      symbolSize: 7,
      itemStyle: { color },
      data: scales.map((s) => {
        const match = e10Runs.find((r) => Number(r.scale) === s && r.pipeline === pipelineId)
        return match ? Number(match.median_ms ?? 0) : 0
      }),
    })
    return {
      tooltip: { trigger: 'axis', confine: true },
      legend: {
        top: 0,
        left: 'center',
        type: 'scroll',
        data: ['P1 Spark DF', 'P2 MongoDB Agg', 'P3 PyMongo + pandas'],
      },
      grid: { left: 62, right: 24, top: 52, bottom: 44 },
      xAxis: {
        type: 'category',
        data: scales.map((s) => `×${s}`),
        name: 'Hệ số nhân bản dữ liệu',
        nameLocation: 'middle',
        nameGap: 26,
      },
      yAxis: { type: 'value', name: 'Thời gian trung vị (ms)' },
      series: [
        seriesFor('P1', 'P1 Spark DF', '#0284c7'),
        seriesFor('P2', 'P2 MongoDB Agg', '#0f766e'),
        seriesFor('P3', 'P3 PyMongo + pandas', '#e11d48'),
      ],
    }
  }, [e10Runs])

  const e10RamOption = useMemo<EChartsOption>(() => {
    const scales = Array.from(new Set(e10Runs.map((r) => Number(r.scale)))).sort((a, b) => a - b)
    const seriesFor = (pipelineId: string, name: string, color: string) => ({
      name,
      type: 'bar' as const,
      itemStyle: { color, borderRadius: [4, 4, 0, 0] },
      data: scales.map((s) => {
        const match = e10Runs.find((r) => Number(r.scale) === s && r.pipeline === pipelineId)
        return match ? Number(match.python_peak_mb ?? 0) : 0
      }),
    })
    return {
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' } },
      legend: {
        top: 0,
        left: 'center',
        type: 'scroll',
        data: ['P1 Spark Driver (Py)', 'P2 MongoDB Push-down', 'P3 pandas In-Memory'],
      },
      grid: { left: 62, right: 24, top: 52, bottom: 44 },
      xAxis: {
        type: 'category',
        data: scales.map((s) => `×${s}`),
        name: 'Hệ số nhân bản dữ liệu',
        nameLocation: 'middle',
        nameGap: 26,
      },
      yAxis: { type: 'value', name: 'Đỉnh RAM Python (MB)' },
      series: [
        seriesFor('P1', 'P1 Spark Driver (Py)', '#0284c7'),
        seriesFor('P2', 'P2 MongoDB Push-down', '#0f766e'),
        seriesFor('P3', 'P3 pandas In-Memory', '#e11d48'),
      ],
    }
  }, [e10Runs])

  const e13RpsOption = useMemo<EChartsOption>(() => {
    const users = Array.from(new Set(e13Runs.map((r) => Number(r.concurrent_users)))).sort(
      (a, b) => a - b,
    )
    const regimes: Array<[string, string, string]> = [
      ['C0_off', 'C0 No Cache (off)', '#e11d48'],
      ['C1_memory', 'C1 LRU Memory', '#0284c7'],
      ['C2_redis_cold', 'C2 Redis Cold', '#f59e0b'],
      ['C2_redis_warm', 'C2 Redis Warm', '#0f766e'],
    ]
    return {
      tooltip: { trigger: 'axis', confine: true },
      legend: { top: 0, left: 'center', type: 'scroll' },
      grid: { left: 56, right: 24, top: 52, bottom: 44 },
      xAxis: {
        type: 'category',
        data: users.map((u) => `${u} users`),
        name: 'Người dùng đồng thời',
        nameLocation: 'middle',
        nameGap: 26,
      },
      yAxis: { type: 'value', name: 'Thông lượng (RPS)' },
      series: regimes.map(([id, name, color]) => ({
        name,
        type: 'line',
        symbolSize: 7,
        itemStyle: { color },
        data: users.map((u) => {
          const m = e13Runs.find((r) => Number(r.concurrent_users) === u && r.regime === id)
          return m ? Number(m.rps ?? 0) : 0
        }),
      })),
    }
  }, [e13Runs])

  const e13P95Option = useMemo<EChartsOption>(() => {
    const users = Array.from(new Set(e13Runs.map((r) => Number(r.concurrent_users)))).sort(
      (a, b) => a - b,
    )
    const regimes: Array<[string, string, string]> = [
      ['C0_off', 'C0 No Cache (off)', '#e11d48'],
      ['C1_memory', 'C1 LRU Memory', '#0284c7'],
      ['C2_redis_cold', 'C2 Redis Cold', '#f59e0b'],
      ['C2_redis_warm', 'C2 Redis Warm', '#0f766e'],
    ]
    return {
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' } },
      legend: { top: 0, left: 'center', type: 'scroll' },
      grid: { left: 56, right: 24, top: 52, bottom: 44 },
      xAxis: {
        type: 'category',
        data: users.map((u) => `${u} users`),
        name: 'Người dùng đồng thời',
        nameLocation: 'middle',
        nameGap: 26,
      },
      yAxis: { type: 'value', name: 'p95 Latency (ms)' },
      series: regimes.map(([id, name, color]) => ({
        name,
        type: 'bar',
        itemStyle: { color, borderRadius: [4, 4, 0, 0] },
        data: users.map((u) => {
          const m = e13Runs.find((r) => Number(r.concurrent_users) === u && r.regime === id)
          return m ? Number(m.p95_ms ?? 0) : 0
        }),
      })),
    }
  }, [e13Runs])

  if (!pipelineData?.available && !apiCacheData?.available) {
    return (
      <div className="surface-card p-5 text-sm text-[var(--text-muted)]">
        Chưa có kết quả benchmark E10 / E13 (chạy `benchmarks/e10_pipeline_scale.py --write-mongo` và
        `benchmarks/e13_api_cache_bench.py --write-mongo`).
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <article className="surface-card p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>H5 · P2 vs P3 (×10)</span>
            <Cpu className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
          </div>
          <div className="text-xl font-bold tabular-nums">
            {Number(e10Summary.p2_speedup_vs_p3_at_max_scale ?? 0).toFixed(2)}×
          </div>
          <p className="text-xs text-[var(--text-muted)] m-0">
            {e10Summary.h5_passed ? 'H5 Đạt: P2 nhanh hơn & ít RAM hơn' : 'Đang đánh giá H5'}
          </p>
        </article>

        <article className="surface-card p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>E10 · Tiết kiệm RAM Python</span>
            <Server className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
          </div>
          <div className="text-xl font-bold tabular-nums">
            {Number(e10Summary.p2_python_ram_max_mb ?? 0).toFixed(1)} vs{' '}
            {Number(e10Summary.p3_python_ram_max_mb ?? 0).toFixed(1)} MB
          </div>
          <p className="text-xs text-[var(--text-muted)] m-0">
            Parity nhóm: {e10Summary.parity_all_scales_passed ? 'Khớp 100%' : 'Cần kiểm tra'}
          </p>
        </article>

        <article className="surface-card p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>H9 · Tăng tốc C2 Redis (Warm)</span>
            <Zap className="h-4 w-4 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
          </div>
          <div className="text-xl font-bold tabular-nums">
            {Number(e13Summary.speedup_c2_warm_vs_c0_rps ?? 0).toFixed(2)}× RPS
          </div>
          <p className="text-xs text-[var(--text-muted)] m-0 tabular-nums">
            {Number(e13Summary.c2_warm_rps_at_max ?? 0).toFixed(1)} vs{' '}
            {Number(e13Summary.c0_rps_at_max ?? 0).toFixed(1)} RPS ({String(e13Summary.max_concurrency ?? 100)} users)
          </p>
        </article>

        <article className="surface-card p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>E13 · Giảm p95 Latency</span>
            <Gauge className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
          </div>
          <div className="text-xl font-bold tabular-nums">
            -{Number(e13Summary.p95_latency_reduction_c2_vs_c0_pct ?? 0).toFixed(1)}%
          </div>
          <p className="text-xs text-[var(--text-muted)] m-0 tabular-nums">
            {Number(e13Summary.c2_warm_p95_ms_at_max ?? 0).toFixed(1)} ms vs{' '}
            {Number(e13Summary.c0_p95_ms_at_max ?? 0).toFixed(1)} ms (C0)
          </p>
        </article>
      </div>

      {/* E10 Pipeline Scale */}
      {e10Runs.length > 0 && (
        <section aria-label="E10 Hiệu năng mở rộng Pipeline P1 vs P2 vs P3" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold m-0">
              E10 (H5) · So sánh Pipeline P1 (Spark DF) vs P2 (MongoDB Agg) vs P3 (PyMongo + pandas)
            </h2>
            {e10Summary.h5_passed ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-3 py-1 text-xs font-medium text-emerald-700 dark:text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>H5 Đạt</span>
              </span>
            ) : null}
          </div>
          {e10Summary.h5_conclusion ? (
            <p className="text-xs text-[var(--text-muted)] m-0">{String(e10Summary.h5_conclusion)}</p>
          ) : null}

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <EChartBox
              title="Thời gian thực thi trung vị theo quy mô dữ liệu (×1..×10)"
              caption="Trung vị 3 lượt đo sau warm-up cho bài toán tổng hợp doanh thu, giao trễ và đánh giá theo bang × tháng."
              option={e10LatencyOption}
              height={320}
            />
            <EChartBox
              title="Mức tiêu thụ đỉnh RAM Python (`tracemalloc`) theo quy mô"
              caption="P3 phải kéo toàn bộ bản ghi về Python DataFrame trong khi P2 tổng hợp push-down ngay trong MongoDB."
              option={e10RamOption}
              height={320}
            />
          </div>

          <div tabIndex={0} role="region" aria-labelledby={e10CapId} className="table-wrapper">
            <table className="data-table">
              <caption id={e10CapId} className="p-3 text-left text-sm font-semibold">
                Số liệu chi tiết E10 theo từng hệ số nhân bản
              </caption>
              <thead>
                <tr>
                  <th scope="col">Scale</th>
                  <th scope="col">Số dòng</th>
                  <th scope="col">Pipeline</th>
                  <th scope="col">Median (ms)</th>
                  <th scope="col">p95 (ms)</th>
                  <th scope="col">Min / Max (ms)</th>
                  <th scope="col">Py RAM (MB)</th>
                  <th scope="col">JVM Heap (MB)</th>
                  <th scope="col">Số nhóm</th>
                </tr>
              </thead>
              <tbody>
                {e10Runs.map((r, idx) => (
                  <tr key={`${r.scale}-${r.pipeline}-${idx}`}>
                    <th scope="row" className="font-mono text-xs">×{String(r.scale)}</th>
                    <td className="tabular-nums">{Number(r.row_count ?? 0).toLocaleString('vi-VN')}</td>
                    <td className="text-xs font-semibold">{String(r.pipeline)} — {String(r.label)}</td>
                    <td className="tabular-nums font-semibold">{Number(r.median_ms ?? 0).toFixed(1)}</td>
                    <td className="tabular-nums">{Number(r.p95_ms ?? 0).toFixed(1)}</td>
                    <td className="tabular-nums text-xs">
                      {Number(r.min_ms ?? 0).toFixed(1)} / {Number(r.max_ms ?? 0).toFixed(1)}
                    </td>
                    <td className="tabular-nums">{Number(r.python_peak_mb ?? 0).toFixed(2)}</td>
                    <td className="tabular-nums">{Number(r.jvm_used_mb ?? 0).toFixed(1)}</td>
                    <td className="tabular-nums">{Number(r.result_groups ?? 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* E13 API Cache */}
      {e13Runs.length > 0 && (
        <section aria-label="E13 Benchmark API Cache C0 C1 C2" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold m-0">
              E13 (H9) · Benchmark FastAPI Cache (`C0 off` vs `C1 LRU memory` vs `C2 Redis`)
            </h2>
            {e13Summary.h9_passed ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-3 py-1 text-xs font-medium text-emerald-700 dark:text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>H9 Đạt</span>
              </span>
            ) : null}
          </div>
          {e13Summary.h9_conclusion ? (
            <p className="text-xs text-[var(--text-muted)] m-0">{String(e13Summary.h9_conclusion)}</p>
          ) : null}

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <EChartBox
              title="Thông lượng API (RPS) ở 10 / 50 / 100 người dùng đồng thời"
              caption="Đo trực tiếp trên tải hỗn hợp đọc `/stats/*`, `/geo/*`, `/orders`, `/sellers`."
              option={e13RpsOption}
              height={320}
            />
            <EChartBox
              title="Độ trễ p95 (ms) theo chế độ Cache"
              caption="So sánh truy vấn thẳng MongoDB (C0), LRU RAM nội bộ (C1), Redis lạnh (C2 cold) và Redis ấm (C2 warm)."
              option={e13P95Option}
              height={320}
            />
          </div>

          <div tabIndex={0} role="region" aria-labelledby={e13CapId} className="table-wrapper">
            <table className="data-table">
              <caption id={e13CapId} className="p-3 text-left text-sm font-semibold">
                Bảng chi tiết hiệu năng E13 API Cache
              </caption>
              <thead>
                <tr>
                  <th scope="col">Chế độ</th>
                  <th scope="col">Users</th>
                  <th scope="col">RPS</th>
                  <th scope="col">p50 (ms)</th>
                  <th scope="col">p95 (ms)</th>
                  <th scope="col">p99 (ms)</th>
                  <th scope="col">Cache Hit</th>
                  <th scope="col">Lỗi (%)</th>
                  <th scope="col">Tăng tốc vs C0</th>
                </tr>
              </thead>
              <tbody>
                {e13Runs.map((r, idx) => (
                  <tr key={`${r.regime}-${r.concurrent_users}-${idx}`}>
                    <th scope="row" className="text-xs font-mono">{String(r.regime)}</th>
                    <td className="tabular-nums">{String(r.concurrent_users)}</td>
                    <td className="tabular-nums font-semibold">{Number(r.rps ?? 0).toFixed(1)}</td>
                    <td className="tabular-nums">{Number(r.p50_ms ?? 0).toFixed(1)}</td>
                    <td className="tabular-nums">{Number(r.p95_ms ?? 0).toFixed(1)}</td>
                    <td className="tabular-nums">{Number(r.p99_ms ?? 0).toFixed(1)}</td>
                    <td className="tabular-nums">{(Number(r.cache_hit_rate ?? 0) * 100).toFixed(1)}%</td>
                    <td className="tabular-nums">{Number(r.error_rate_pct ?? 0).toFixed(2)}%</td>
                    <td className="tabular-nums font-semibold">
                      {r.speedup_vs_c0_rps !== null && r.speedup_vs_c0_rps !== undefined
                        ? `${Number(r.speedup_vs_c0_rps).toFixed(2)}×`
                        : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}
