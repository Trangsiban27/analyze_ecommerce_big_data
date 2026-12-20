import { useQuery } from '@tanstack/react-query'
import type { EChartsOption } from 'echarts'
import { useEffect, useId, useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'
import { apiClient } from '../api/client'
import { EChartBox } from '../components/EChartBox'
import { E3RetrospectivePanel } from '../components/E3RetrospectivePanel'
import { E11SeedStabilityPanel } from '../components/E11SeedStabilityPanel'
import { MapReduceTab } from '../components/MapReduceTab'
import { PredictionDemoWorkbench } from '../components/PredictionDemoWorkbench'
import { SystemBenchmarksTab } from '../components/SystemBenchmarksTab'
import { V6ResearchPanel } from '../components/V6ResearchPanel'
import { Week7ExperimentsTab } from '../components/Week7ExperimentsTab'
import { XaiGlobalTab } from '../components/XaiGlobalTab'
import { formatModelLabel } from '../lib/labels'

type AnalyticsSection = 'ml-r' | 'validation' | 'xai' | 'mapreduce' | 'benchmarks' | 'demo'

const SECTION_META: Record<
  AnalyticsSection,
  { title: string; subtitle: string; docTitle: string }
> = {
  'ml-r': {
    title: 'So sánh mô hình học máy & Thống kê R',
    subtitle: 'Artifact V6 E1/E8 có provenance riêng; các bảng legacy được trình bày tách biệt bên dưới.',
    docTitle: 'So sánh ML & R',
  },
  validation: {
    title: 'Kiểm chứng mô hình & Hiệu chỉnh xác suất',
    subtitle: 'Thí nghiệm loại trừ đặc trưng (E3), rò rỉ dữ liệu (E4), nhãn M1 (E6) và hiệu chỉnh Platt/Isotonic (E7).',
    docTitle: 'Kiểm chứng & Hiệu chỉnh',
  },
  xai: {
    title: 'Giải thích mô hình SHAP toàn cục',
    subtitle: 'Mức độ ảnh hưởng của từng đặc trưng và đối chiếu thứ hạng với hồi quy R (E11).',
    docTitle: 'Giải thích SHAP',
  },
  mapreduce: {
    title: 'Phân tích phân tán MapReduce',
    subtitle: 'So sánh thời gian xử lý và độ đồng nhất kết quả trên 4 tác vụ J1–J4 (E12).',
    docTitle: 'MapReduce',
  },
  benchmarks: {
    title: 'Hiệu năng Pipeline & Cache API',
    subtitle: 'Đo khả năng mở rộng quy mô dữ liệu ×1–×10 (E10) và tăng tốc phản hồi Redis (E13).',
    docTitle: 'Hiệu năng hệ thống',
  },
  demo: {
    title: 'Demo dự đoán rủi ro',
    subtitle: 'Thử nghiệm chấm điểm rủi ro 1–2★ trước khi giao kèm phân rã SHAP.',
    docTitle: 'Demo dự đoán',
  },
}

function formatOptionalMetric(value: unknown, digits = 4): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—'
}

function formatOptionalScientific(value: unknown): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toExponential(2) : '—'
}

function resolveSection(raw: string | undefined): AnalyticsSection {
  if (raw === 'week7') return 'validation'
  if (
    raw === 'ml-r' ||
    raw === 'validation' ||
    raw === 'xai' ||
    raw === 'mapreduce' ||
    raw === 'benchmarks' ||
    raw === 'demo'
  ) {
    return raw
  }
  return 'ml-r'
}

export function AnalyticsRoadmapPage() {
  const { section } = useParams<{ section?: string }>()
  const activeSection = resolveSection(section)
  const meta = SECTION_META[activeSection]

  const [scenarioFilter, setScenarioFilter] = useState<'all' | 'A' | 'B'>('all')
  const [splitFilter, setSplitFilter] = useState<'all' | 'stratified' | 'temporal'>('all')

  const mlCapId = useId()
  const rCompCapId = useId()
  const rDelongCapId = useId()
  const rOrCapId = useId()

  useEffect(() => {
    document.title = `${meta.docTitle} | Olist Analytics`
  }, [meta.docTitle])

  const rQuery = useQuery({
    queryKey: ['r-stats'],
    queryFn: apiClient.rStats,
    enabled: activeSection === 'ml-r',
  })
  const expQuery = useQuery({
    queryKey: ['experiments'],
    queryFn: apiClient.experiments,
    enabled: activeSection === 'ml-r',
  })
  const week7Query = useQuery({
    queryKey: ['week7-experiments'],
    queryFn: apiClient.week7Experiments,
    enabled: activeSection === 'validation',
  })
  const e3RetrospectiveQuery = useQuery({
    queryKey: ['e3-retrospective-v6'],
    queryFn: apiClient.e3Retrospective,
    enabled: activeSection === 'validation',
  })
  const xaiQuery = useQuery({
    queryKey: ['xai-global'],
    queryFn: apiClient.xaiGlobal,
    enabled: activeSection === 'xai',
  })
  const xaiValQuery = useQuery({
    queryKey: ['xai-validation'],
    queryFn: apiClient.xaiValidation,
    enabled: activeSection === 'xai',
  })
  const xaiSeedStabilityQuery = useQuery({
    queryKey: ['xai-seed-stability-v6'],
    queryFn: apiClient.xaiSeedStability,
    enabled: activeSection === 'xai',
  })
  const mrQuery = useQuery({
    queryKey: ['mr-results'],
    queryFn: apiClient.mapreduceResults,
    enabled: activeSection === 'mapreduce',
  })
  const pipeBenchQuery = useQuery({
    queryKey: ['bench-pipeline'],
    queryFn: apiClient.pipelineBenchmarks,
    enabled: activeSection === 'benchmarks',
  })
  const apiBenchQuery = useQuery({
    queryKey: ['bench-api-cache'],
    queryFn: apiClient.apiCacheBenchmarks,
    enabled: activeSection === 'benchmarks',
  })

  const rSummary = rQuery.data?.items?.find((item) => item.kind === 'summary') as
    | {
        descriptive_overview?: Record<string, number>
        model_comparison?: Array<Record<string, unknown>>
        delong_comparison?: Array<Record<string, unknown>>
        chisquare?: Array<Record<string, unknown>>
        top_odds_ratios_b?: Array<Record<string, unknown>>
      }
    | undefined

  const experimentRuns = useMemo(
    () => (expQuery.data?.items ?? []).filter((item) => item.kind !== 'pairwise_comparisons' && item.run_id),
    [expQuery.data],
  )

  const filteredRuns = useMemo(
    () =>
      experimentRuns.filter((row) => {
        if (scenarioFilter !== 'all' && String(row.scenario) !== scenarioFilter) return false
        if (splitFilter !== 'all' && String(row.split_mode ?? '') !== splitFilter) return false
        return true
      }),
    [experimentRuns, scenarioFilter, splitFilter],
  )

  const prChartOption = useMemo<EChartsOption>(() => {
    const runsWithCurves = filteredRuns
      .filter((r) => Array.isArray(r.pr_curve) && r.pr_curve.length > 0 && r.scenario === 'A')
      .slice(0, 6)
    const fallbackRuns =
      runsWithCurves.length > 0
        ? runsWithCurves
        : filteredRuns.filter((r) => Array.isArray(r.pr_curve) && r.pr_curve.length > 0).slice(0, 6)

    const labelFor = (r: Record<string, unknown>) =>
      `${formatModelLabel(r.model_name, r.model_family)} (${String(r.scenario)}·${r.variant === 'clean' ? 'Sạch' : 'Gốc'})`

    return {
      tooltip: { trigger: 'axis', confine: true },
      legend: {
        top: 0,
        left: 'center',
        type: 'scroll',
        data: fallbackRuns.map(labelFor),
      },
      grid: { left: 52, right: 24, top: 56, bottom: 48 },
      xAxis: { type: 'value', name: 'Recall', nameLocation: 'middle', nameGap: 26, min: 0, max: 1 },
      yAxis: { type: 'value', name: 'Precision', min: 0, max: 1 },
      series: fallbackRuns.map((r) => ({
        name: labelFor(r),
        type: 'line',
        showSymbol: false,
        data: (r.pr_curve as Array<{ recall: number; precision: number }>).map((pt) => [
          pt.recall,
          pt.precision,
        ]),
      })),
    }
  }, [filteredRuns])

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold m-0">{meta.title}</h1>
        <p className="text-sm text-[var(--text-muted)] m-0 mt-1">{meta.subtitle}</p>
      </div>

      {activeSection === 'demo' && <PredictionDemoWorkbench />}

      {activeSection === 'ml-r' && (
        <div className="space-y-6">
          <V6ResearchPanel />

          {experimentRuns.length > 0 && (
            <section aria-label="Bảng kết quả thực nghiệm ML" className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-lg font-semibold m-0">Kết quả ML đã nạp từ `experiment_results`</h2>
                  <span className="text-xs text-[var(--text-muted)]">
                    {expQuery.data?.message ?? 'Nguồn legacy; xem riêng provenance từng run trong dữ liệu đầu vào.'}
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Lọc theo kịch bản"
                    value={scenarioFilter}
                    onChange={(e) => setScenarioFilter(e.target.value as 'all' | 'A' | 'B')}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs min-h-[36px]"
                  >
                    <option value="all">Tất cả kịch bản</option>
                    <option value="A">Kịch bản A (Trước giao)</option>
                    <option value="B">Kịch bản B (Sau giao)</option>
                  </select>
                  <select
                    aria-label="Lọc theo cách chia tập"
                    value={splitFilter}
                    onChange={(e) => setSplitFilter(e.target.value as 'all' | 'stratified' | 'temporal')}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs min-h-[36px]"
                  >
                    <option value="all">Tất cả cách chia</option>
                    <option value="stratified">Stratified</option>
                    <option value="temporal">Theo thời gian</option>
                  </select>
                </div>
              </div>

              <div tabIndex={0} role="region" aria-labelledby={mlCapId} className="table-wrapper">
                <table className="data-table data-table-compact">
                  <caption id={mlCapId} className="visually-hidden">
                    So sánh mô hình học máy E1, E2, E5
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Mô hình</th>
                      <th scope="col">Kịch bản</th>
                      <th scope="col">Chia tập</th>
                      <th scope="col">Dữ liệu</th>
                      <th scope="col" className="col-num">AP_low</th>
                      <th scope="col" className="col-num">F1_low</th>
                      <th scope="col" className="col-num">Precision</th>
                      <th scope="col" className="col-num">Recall</th>
                      <th scope="col" className="col-num">ROC-AUC</th>
                      <th scope="col" className="col-num">Brier</th>
                      <th scope="col" className="col-num">Ngưỡng θ</th>
                      <th scope="col" className="col-num">Mẫu test</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredRuns.length === 0 ? (
                      <tr>
                        <td colSpan={12} className="text-center py-6 text-xs text-[var(--text-muted)]">
                          Không có mô hình phù hợp với bộ lọc.
                        </td>
                      </tr>
                    ) : (
                      filteredRuns.map((row) => {
                        return (
                          <tr key={String(row.run_id)}>
                            <th scope="row" className="font-semibold text-xs" title={String(row.run_id)}>
                              {formatModelLabel(row.model_name, row.model_family)}
                            </th>
                            <td>{String(row.scenario)}</td>
                            <td className="text-xs">
                              {row.split_mode === 'temporal' ? 'Thời gian' : 'Stratified'}
                            </td>
                            <td className="text-xs">
                              {row.variant === 'clean' ? 'Sạch' : 'Gốc'}
                            </td>
                            <td className="tabular-nums font-semibold col-num">{formatOptionalMetric(row.ap_low)}</td>
                            <td className="tabular-nums col-num">{formatOptionalMetric(row.f1_low)}</td>
                            <td className="tabular-nums col-num">{formatOptionalMetric(row.precision_low)}</td>
                            <td className="tabular-nums col-num">{formatOptionalMetric(row.recall_low)}</td>
                            <td className="tabular-nums col-num">{formatOptionalMetric(row.roc_auc)}</td>
                            <td className="tabular-nums col-num">{formatOptionalMetric(row.brier)}</td>
                            <td className="tabular-nums col-num">{formatOptionalMetric(row.threshold, 3)}</td>
                            <td className="tabular-nums col-num">{typeof row.n_test === 'number' ? row.n_test.toLocaleString('vi-VN') : '—'}</td>
                          </tr>
                        )
                      })
                    )}
                  </tbody>
                </table>
              </div>

              <EChartBox
                title="Đường Precision–Recall trên tập test"
                caption="Lớp mục tiêu: đánh giá 1–2★."
                option={prChartOption}
              />
            </section>
          )}

          {rSummary && (
            <section aria-label="Kết quả thống kê R" className="space-y-4">
              <div>
                <h2 className="text-lg font-semibold m-0">Bảng R đã nạp từ `03_r_analysis/tables`</h2>
                <p className="m-0 mt-1 text-xs text-[var(--text-muted)]">Artifact legacy, lineage chưa xác minh; không dùng làm bằng chứng V6. E8 V6 và CI nằm riêng trong bảng nghiên cứu phía trên.</p>
              </div>

              {rSummary.delong_comparison && rSummary.delong_comparison.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-base font-semibold m-0">Kiểm định DeLong ROC-AUC trong R</h3>
                  <div tabIndex={0} role="region" aria-labelledby={rDelongCapId} className="table-wrapper">
                    <table className="data-table">
                      <caption id={rDelongCapId} className="visually-hidden">
                        Kiểm định DeLong ROC-AUC trong R
                      </caption>
                      <thead>
                        <tr>
                          <th scope="col">Cặp so sánh</th>
                          <th scope="col">Ngữ cảnh</th>
                          <th scope="col" className="col-num">AUC (A)</th>
                          <th scope="col" className="col-num">AUC (B)</th>
                          <th scope="col" className="col-num">ΔAUC (B−A)</th>
                          <th scope="col" className="col-num">Z-stat</th>
                          <th scope="col" className="col-num">p-value</th>
                          <th scope="col" className="col-num">p-Holm</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rSummary.delong_comparison.map((row) => (
                          <tr key={String(row.comparison_id)}>
                            <th scope="row" className="font-mono text-xs">{String(row.comparison_id)}</th>
                            <td className="text-xs">{String(row.context)}</td>
                            <td className="tabular-nums col-num">{formatOptionalMetric(row.auc_a)}</td>
                            <td className="tabular-nums col-num">{formatOptionalMetric(row.auc_b)}</td>
                            <td className="tabular-nums font-semibold col-num">
                              {typeof row.auc_diff === 'number' && row.auc_diff >= 0 ? '+' : ''}
                              {formatOptionalMetric(row.auc_diff)}
                            </td>
                            <td className="tabular-nums col-num">{formatOptionalMetric(row.z_stat, 2)}</td>
                            <td className="tabular-nums text-xs col-num">{formatOptionalScientific(row.p_value)}</td>
                            <td className="tabular-nums text-xs col-num">{formatOptionalScientific(row.p_value_holm)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {rSummary.model_comparison && rSummary.model_comparison.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-base font-semibold m-0">So sánh mô hình hồi quy trong R (Kịch bản A vs B)</h3>
                  <div tabIndex={0} role="region" aria-labelledby={rCompCapId} className="table-wrapper">
                    <table className="data-table">
                      <caption id={rCompCapId} className="visually-hidden">
                        So sánh mô hình hồi quy trong R
                      </caption>
                      <thead>
                        <tr>
                          <th scope="col">Mô hình</th>
                          <th scope="col">Nhãn</th>
                          <th scope="col">Kịch bản</th>
                          <th scope="col" className="col-num">Số đơn</th>
                          <th scope="col" className="col-num">AIC</th>
                          <th scope="col" className="col-num">McFadden R²</th>
                          <th scope="col" className="col-num">ROC-AUC</th>
                          <th scope="col" className="col-num">ΔAIC vs A</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rSummary.model_comparison.map((row, idx) => (
                          <tr key={idx}>
                            <th scope="row" className="font-mono text-xs">{String(row.model_family)}</th>
                            <td className="font-mono text-xs">{String(row.target)}</td>
                            <td>{String(row.scenario)}</td>
                            <td className="tabular-nums col-num">{typeof row.n_obs === 'number' ? row.n_obs.toLocaleString('vi-VN') : '—'}</td>
                            <td className="tabular-nums col-num">{formatOptionalMetric(row.aic, 1)}</td>
                            <td className="tabular-nums col-num">{formatOptionalMetric(row.mcfadden_r2)}</td>
                            <td className="tabular-nums col-num">
                              {row.roc_auc !== null && row.roc_auc !== undefined
                                ? formatOptionalMetric(row.roc_auc)
                                : '—'}
                            </td>
                            <td className="tabular-nums col-num">
                              {row.delta_aic_vs_A !== null && row.delta_aic_vs_A !== undefined
                                ? formatOptionalMetric(row.delta_aic_vs_A, 1)
                                : '—'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {rSummary.top_odds_ratios_b && rSummary.top_odds_ratios_b.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-base font-semibold m-0">Odds Ratio hồi quy Logistic (Kịch bản B, nhãn M1)</h3>
                  <div tabIndex={0} role="region" aria-labelledby={rOrCapId} className="table-wrapper">
                    <table className="data-table">
                      <caption id={rOrCapId} className="visually-hidden">
                        Odds Ratio hồi quy Logistic Kịch bản B nhãn M1
                      </caption>
                      <thead>
                        <tr>
                          <th scope="col">Biến</th>
                          <th scope="col" className="col-num">Odds Ratio</th>
                          <th scope="col" className="col-num">95% CI</th>
                          <th scope="col" className="col-num">p-value</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rSummary.top_odds_ratios_b.map((row) => (
                          <tr key={String(row.term)}>
                            <th scope="row" className="font-mono text-xs">{String(row.term)}</th>
                            <td className="tabular-nums font-semibold col-num">{formatOptionalMetric(row.odds_ratio, 3)}</td>
                            <td className="tabular-nums text-xs col-num">
                              [{formatOptionalMetric(row.or_ci_low_95, 3)}, {formatOptionalMetric(row.or_ci_high_95, 3)}]
                            </td>
                            <td className="tabular-nums text-xs col-num">{formatOptionalScientific(row.p_value)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </section>
          )}
        </div>
      )}

      {activeSection === 'validation' && (
        <div className="space-y-6">
          <E3RetrospectivePanel data={e3RetrospectiveQuery.data} />
          {week7Query.data?.available && <Week7ExperimentsTab week7Data={week7Query.data} />}
        </div>
      )}

      {activeSection === 'xai' && (
        <div className="space-y-6">
          <XaiGlobalTab xaiData={xaiQuery.data} validationData={xaiValQuery.data} />
          <E11SeedStabilityPanel data={xaiSeedStabilityQuery.data} />
        </div>
      )}

      {activeSection === 'mapreduce' && <MapReduceTab mrData={mrQuery.data} />}

      {activeSection === 'benchmarks' && (
        <SystemBenchmarksTab
          pipelineData={pipeBenchQuery.data}
          apiCacheData={apiBenchQuery.data}
        />
      )}
    </div>
  )
}
