import { useMutation, useQuery } from '@tanstack/react-query'
import type { EChartsOption } from 'echarts'
import { CheckCircle2, Clock, Sparkles } from 'lucide-react'
import { useEffect, useId, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { apiClient } from '../api/client'
import { EChartBox } from '../components/EChartBox'
import { MapReduceTab } from '../components/MapReduceTab'
import { ShapExplanationPanel } from '../components/ShapExplanationPanel'
import { SystemBenchmarksTab } from '../components/SystemBenchmarksTab'
import { Week7ExperimentsTab } from '../components/Week7ExperimentsTab'
import { XaiGlobalTab } from '../components/XaiGlobalTab'
import type { PredictRequest } from '../types/api'

const PAYMENT_OPTIONS = ['credit_card', 'boleto', 'voucher', 'debit_card'] as const

type AnalyticsTabId = 'ml_r' | 'week7' | 'xai' | 'mapreduce' | 'benchmarks' | 'whatif'

const ANALYTICS_TABS: Array<{ id: AnalyticsTabId; label: string }> = [
  { id: 'ml_r', label: 'Thực nghiệm ML & R (E1–E8)' },
  { id: 'week7', label: 'Thí nghiệm Tuần 7 (E3, E4, E6, E7)' },
  { id: 'xai', label: 'XAI Toàn cục & Kiểm chứng (E11)' },
  { id: 'mapreduce', label: 'MapReduce J1–J4 & Hiệu năng (E12)' },
  { id: 'benchmarks', label: 'Hiệu năng Hệ thống (E10, E13)' },
  { id: 'whatif', label: 'Dự đoán thử (What-if)' },
]

export function AnalyticsRoadmapPage() {
  const [activeTab, setActiveTab] = useState<AnalyticsTabId>('ml_r')
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([])
  const mlCapId = useId()
  const rCompCapId = useId()
  const rDelongCapId = useId()
  const rOrCapId = useId()

  const [form, setForm] = useState<PredictRequest>({
    item_count: 1,
    seller_count: 1,
    total_price: 120,
    total_freight: 18,
    max_distance_km: 435,
    est_days: 12,
    same_state_flag: 0,
    customer_state: 'RJ',
    seller_state: 'SP',
    category: 'bed_bath_table',
    main_payment_method: 'credit_card',
    max_installments: 2,
  })

  useEffect(() => {
    document.title = 'Mô hình ML, R & XAI | Olist Analytics'
  }, [])

  const rQuery = useQuery({ queryKey: ['r-stats'], queryFn: apiClient.rStats })
  const expQuery = useQuery({ queryKey: ['experiments'], queryFn: apiClient.experiments })
  const week7Query = useQuery({ queryKey: ['week7-experiments'], queryFn: apiClient.week7Experiments })
  const xaiQuery = useQuery({ queryKey: ['xai-global'], queryFn: apiClient.xaiGlobal })
  const xaiValQuery = useQuery({ queryKey: ['xai-validation'], queryFn: apiClient.xaiValidation })
  const mrQuery = useQuery({ queryKey: ['mr-results'], queryFn: apiClient.mapreduceResults })
  const pipeBenchQuery = useQuery({ queryKey: ['bench-pipeline'], queryFn: apiClient.pipelineBenchmarks })
  const apiBenchQuery = useQuery({ queryKey: ['bench-api-cache'], queryFn: apiClient.apiCacheBenchmarks })

  const predictMutation = useMutation({
    mutationFn: apiClient.predict,
  })

  const updateStates = (nextCustomer: string, nextSeller: string) => {
    const c = nextCustomer.toUpperCase()
    const s = nextSeller.toUpperCase()
    const derivedSame = c.length === 2 && s.length === 2 ? (c === s ? 1 : 0) : 0
    setForm((f) => ({
      ...f,
      customer_state: c,
      seller_state: s,
      same_state_flag: derivedSame,
    }))
  }

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    predictMutation.mutate(form)
  }

  const handleTabSelect = (id: AnalyticsTabId, index: number) => {
    setActiveTab(id)
    tabRefs.current[index]?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }

  const handleTabKeyDown = (e: KeyboardEvent<HTMLButtonElement>, index: number) => {
    let nextIndex: number | null = null
    if (e.key === 'ArrowRight') nextIndex = (index + 1) % ANALYTICS_TABS.length
    else if (e.key === 'ArrowLeft') nextIndex = (index - 1 + ANALYTICS_TABS.length) % ANALYTICS_TABS.length
    else if (e.key === 'Home') nextIndex = 0
    else if (e.key === 'End') nextIndex = ANALYTICS_TABS.length - 1
    if (nextIndex !== null) {
      e.preventDefault()
      const targetTab = ANALYTICS_TABS[nextIndex]
      handleTabSelect(targetTab.id, nextIndex)
      tabRefs.current[nextIndex]?.focus()
    }
  }

  const modules = [
    { title: 'Thống kê ngôn ngữ R (E8)', data: rQuery.data, tab: 'ml_r' as const },
    { title: 'Thực nghiệm ML (E1, E2, E5)', data: expQuery.data, tab: 'ml_r' as const },
    { title: 'Ablation, Rò rỉ, M1 & Hiệu chỉnh (E3–E7)', data: week7Query.data, tab: 'week7' as const },
    { title: 'Giải thích mô hình SHAP (E11)', data: xaiQuery.data, tab: 'xai' as const },
    { title: 'MapReduce & Hiệu năng (J1–J4, E12)', data: mrQuery.data, tab: 'mapreduce' as const },
    {
      title: 'Pipeline & Cache Benchmark (E10, E13)',
      data: apiBenchQuery.data?.available ? apiBenchQuery.data : pipeBenchQuery.data,
      tab: 'benchmarks' as const,
    },
  ]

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

  const prChartOption = useMemo<EChartsOption>(() => {
    const runsWithCurves = experimentRuns
      .filter((r) => Array.isArray(r.pr_curve) && r.pr_curve.length > 0 && r.scenario === 'A')
      .slice(0, 6)
    const fallbackRuns =
      runsWithCurves.length > 0
        ? runsWithCurves
        : experimentRuns.filter((r) => Array.isArray(r.pr_curve) && r.pr_curve.length > 0).slice(0, 6)

    return {
      tooltip: { trigger: 'axis', confine: true },
      legend: {
        top: 0,
        left: 'center',
        type: 'scroll',
        data: fallbackRuns.map((r) => String(r.run_id)),
      },
      grid: { left: 52, right: 24, top: 56, bottom: 48 },
      xAxis: { type: 'value', name: 'Recall_low', nameLocation: 'middle', nameGap: 26, min: 0, max: 1 },
      yAxis: { type: 'value', name: 'Precision_low', min: 0, max: 1 },
      series: fallbackRuns.map((r) => ({
        name: String(r.run_id),
        type: 'line',
        showSymbol: false,
        data: (r.pr_curve as Array<{ recall: number; precision: number }>).map((pt) => [
          pt.recall,
          pt.precision,
        ]),
      })),
    }
  }, [experimentRuns])

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold m-0">Phân tích R, Thực nghiệm ML, XAI & MapReduce</h1>
        <p className="text-sm text-[var(--text-muted)] m-0 mt-1">
          Tổng hợp đầy đủ thống kê R (E8 &amp; DeLong), thực nghiệm ML E1–E7 (bao gồm Ablation, rò rỉ dữ liệu, nhãn M1, hiệu chỉnh Platt/Isotonic), SHAP toàn cục Spark `mapInPandas` (E11), MapReduce J1–J4 (E12), benchmark hệ thống E10/E13 và dự đoán thử What-if.
        </p>
      </div>

      <section aria-label="Trạng thái các phân hệ phân tích" className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {modules.map((mod) => (
          <button
            key={mod.title}
            type="button"
            onClick={() => {
              const idx = ANALYTICS_TABS.findIndex((t) => t.id === mod.tab)
              if (idx >= 0) handleTabSelect(mod.tab, idx)
            }}
            className="surface-card p-4 space-y-2 text-left cursor-pointer"
          >
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold m-0">{mod.title}</h2>
              {mod.data?.available ? (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-300 shrink-0">
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Đã có dữ liệu</span>
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-amber-800 dark:text-amber-300 shrink-0">
                  <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Chờ chạy pipeline</span>
                </span>
              )}
            </div>
            <p className="text-xs text-[var(--text-muted)] m-0">
              {mod.data?.message ?? 'Đang kiểm tra trạng thái từ API…'}
            </p>
          </button>
        ))}
      </section>

      <div className="space-y-4">
        <div role="tablist" aria-label="Nhóm phân tích nâng cao" className="analytics-tablist">
          {ANALYTICS_TABS.map((tab, idx) => {
            const isSelected = activeTab === tab.id
            return (
              <button
                key={tab.id}
                ref={(el) => {
                  tabRefs.current[idx] = el
                }}
                id={`analytics-tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={isSelected}
                tabIndex={isSelected ? 0 : -1}
                onClick={() => handleTabSelect(tab.id, idx)}
                onKeyDown={(e) => handleTabKeyDown(e, idx)}
                className="analytics-tab"
              >
                {tab.label}
              </button>
            )
          })}
        </div>

        <div
          role="tabpanel"
          aria-labelledby="analytics-tab-ml_r"
          hidden={activeTab !== 'ml_r'}
          tabIndex={activeTab === 'ml_r' ? 0 : undefined}
        >
          {activeTab === 'ml_r' && (
            <div className="space-y-6">
              {experimentRuns.length > 0 && (
                <section aria-label="Bảng kết quả thực nghiệm ML" className="space-y-4">
                  <h2 className="text-lg font-semibold m-0">So sánh mô hình học máy (E1, E2, E5)</h2>
                  <div tabIndex={0} role="region" aria-labelledby={mlCapId} className="table-wrapper">
                    <table className="data-table">
                      <caption id={mlCapId} className="p-3 text-left text-sm font-semibold">
                        Chỉ số trên tập test (tính bằng cùng hàm chuẩn hóa) và ngưỡng chọn trên validation
                      </caption>
                      <thead>
                        <tr>
                          <th scope="col">Run ID</th>
                          <th scope="col">Mô hình</th>
                          <th scope="col">Kịch bản</th>
                          <th scope="col">Nhãn</th>
                          <th scope="col">Biến thể</th>
                          <th scope="col">AP_low</th>
                          <th scope="col">F1_low</th>
                          <th scope="col">Precision</th>
                          <th scope="col">Recall</th>
                          <th scope="col">ROC-AUC</th>
                          <th scope="col">Brier</th>
                          <th scope="col">Ngưỡng θ</th>
                          <th scope="col">n_test</th>
                        </tr>
                      </thead>
                      <tbody>
                        {experimentRuns.map((row) => (
                          <tr key={String(row.run_id)}>
                            <th scope="row" className="font-mono text-xs">{String(row.run_id)}</th>
                            <td className="font-semibold text-xs">{String(row.model_name).toUpperCase()}</td>
                            <td>{String(row.scenario)}</td>
                            <td>{String(row.target)}</td>
                            <td>{String(row.variant)}</td>
                            <td className="tabular-nums font-semibold">{Number(row.ap_low ?? 0).toFixed(4)}</td>
                            <td className="tabular-nums">{Number(row.f1_low ?? 0).toFixed(4)}</td>
                            <td className="tabular-nums">{Number(row.precision_low ?? 0).toFixed(4)}</td>
                            <td className="tabular-nums">{Number(row.recall_low ?? 0).toFixed(4)}</td>
                            <td className="tabular-nums">{Number(row.roc_auc ?? 0).toFixed(4)}</td>
                            <td className="tabular-nums">{Number(row.brier ?? 0).toFixed(4)}</td>
                            <td className="tabular-nums">{Number(row.threshold ?? 0.5).toFixed(3)}</td>
                            <td className="tabular-nums">{Number(row.n_test ?? 0).toLocaleString('vi-VN')}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <EChartBox
                    title="Đường Precision–Recall trên tập test"
                    caption="Độ chính xác và độ bao phủ của lớp đánh giá 1–2 sao theo ngưỡng quyết định."
                    option={prChartOption}
                  />
                </section>
              )}

              {rSummary && (
                <section aria-label="Kết quả thống kê R" className="space-y-4">
                  <h2 className="text-lg font-semibold m-0">Kết quả phân tích thống kê R (E8 & Kiểm định DeLong)</h2>

                  {rSummary.delong_comparison && rSummary.delong_comparison.length > 0 && (
                    <div tabIndex={0} role="region" aria-labelledby={rDelongCapId} className="table-wrapper">
                      <table className="data-table">
                        <caption id={rDelongCapId} className="p-3 text-left text-sm font-semibold">
                          Kiểm định DeLong ROC-AUC trên R (`03_r_analysis/model_comparison.R`)
                        </caption>
                        <thead>
                          <tr>
                            <th scope="col">Cặp so sánh</th>
                            <th scope="col">Ngữ cảnh</th>
                            <th scope="col">AUC (A)</th>
                            <th scope="col">AUC (B)</th>
                            <th scope="col">ΔAUC (B−A)</th>
                            <th scope="col">Z-stat</th>
                            <th scope="col">p-value</th>
                            <th scope="col">p-Holm</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rSummary.delong_comparison.map((row) => (
                            <tr key={String(row.comparison_id)}>
                              <th scope="row" className="font-mono text-xs">{String(row.comparison_id)}</th>
                              <td className="text-xs">{String(row.context)}</td>
                              <td className="tabular-nums">{Number(row.auc_a ?? 0).toFixed(4)}</td>
                              <td className="tabular-nums">{Number(row.auc_b ?? 0).toFixed(4)}</td>
                              <td className="tabular-nums font-semibold">
                                {Number(row.auc_diff ?? 0) >= 0 ? '+' : ''}
                                {Number(row.auc_diff ?? 0).toFixed(4)}
                              </td>
                              <td className="tabular-nums">{Number(row.z_stat ?? 0).toFixed(2)}</td>
                              <td className="tabular-nums text-xs">{Number(row.p_value ?? 1).toExponential(2)}</td>
                              <td className="tabular-nums text-xs">{Number(row.p_value_holm ?? 1).toExponential(2)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {rSummary.model_comparison && rSummary.model_comparison.length > 0 && (
                    <div tabIndex={0} role="region" aria-labelledby={rCompCapId} className="table-wrapper">
                      <table className="data-table">
                        <caption id={rCompCapId} className="p-3 text-left text-sm font-semibold">
                          So sánh mô hình giải thích trong R (Kịch bản A vs Kịch bản B)
                        </caption>
                        <thead>
                          <tr>
                            <th scope="col">Mô hình</th>
                            <th scope="col">Nhãn</th>
                            <th scope="col">Kịch bản</th>
                            <th scope="col">Số đơn</th>
                            <th scope="col">AIC</th>
                            <th scope="col">McFadden R²</th>
                            <th scope="col">ROC-AUC</th>
                            <th scope="col">ΔAIC vs A</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rSummary.model_comparison.map((row, idx) => (
                            <tr key={idx}>
                              <th scope="row" className="font-mono text-xs">{String(row.model_family)}</th>
                              <td className="font-mono text-xs">{String(row.target)}</td>
                              <td>{String(row.scenario)}</td>
                              <td className="tabular-nums">{Number(row.n_obs).toLocaleString('vi-VN')}</td>
                              <td className="tabular-nums">{Number(row.aic).toFixed(1)}</td>
                              <td className="tabular-nums">{Number(row.mcfadden_r2).toFixed(4)}</td>
                              <td className="tabular-nums">
                                {row.roc_auc !== null && row.roc_auc !== undefined
                                  ? Number(row.roc_auc).toFixed(4)
                                  : '—'}
                              </td>
                              <td className="tabular-nums">
                                {row.delta_aic_vs_A !== null && row.delta_aic_vs_A !== undefined
                                  ? Number(row.delta_aic_vs_A).toFixed(1)
                                  : '—'}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {rSummary.top_odds_ratios_b && rSummary.top_odds_ratios_b.length > 0 && (
                    <div tabIndex={0} role="region" aria-labelledby={rOrCapId} className="table-wrapper">
                      <table className="data-table">
                        <caption id={rOrCapId} className="p-3 text-left text-sm font-semibold">
                          Odds Ratio hồi quy Logistic (Kịch bản B, nhãn M1)
                        </caption>
                        <thead>
                          <tr>
                            <th scope="col">Biến</th>
                            <th scope="col">Odds Ratio</th>
                            <th scope="col">95% CI</th>
                            <th scope="col">p-value</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rSummary.top_odds_ratios_b.map((row) => (
                            <tr key={String(row.term)}>
                              <th scope="row" className="font-mono text-xs">{String(row.term)}</th>
                              <td className="tabular-nums font-semibold">{Number(row.odds_ratio).toFixed(3)}</td>
                              <td className="tabular-nums text-xs">
                                [{Number(row.or_ci_low_95).toFixed(3)}, {Number(row.or_ci_high_95).toFixed(3)}]
                              </td>
                              <td className="tabular-nums text-xs">{Number(row.p_value).toExponential(2)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
              )}
            </div>
          )}
        </div>

        <div
          role="tabpanel"
          aria-labelledby="analytics-tab-week7"
          hidden={activeTab !== 'week7'}
          tabIndex={activeTab === 'week7' ? 0 : undefined}
        >
          {activeTab === 'week7' && <Week7ExperimentsTab week7Data={week7Query.data} />}
        </div>

        <div
          role="tabpanel"
          aria-labelledby="analytics-tab-xai"
          hidden={activeTab !== 'xai'}
          tabIndex={activeTab === 'xai' ? 0 : undefined}
        >
          {activeTab === 'xai' && (
            <XaiGlobalTab xaiData={xaiQuery.data} validationData={xaiValQuery.data} />
          )}
        </div>

        <div
          role="tabpanel"
          aria-labelledby="analytics-tab-mapreduce"
          hidden={activeTab !== 'mapreduce'}
          tabIndex={activeTab === 'mapreduce' ? 0 : undefined}
        >
          {activeTab === 'mapreduce' && <MapReduceTab mrData={mrQuery.data} />}
        </div>

        <div
          role="tabpanel"
          aria-labelledby="analytics-tab-benchmarks"
          hidden={activeTab !== 'benchmarks'}
          tabIndex={activeTab === 'benchmarks' ? 0 : undefined}
        >
          {activeTab === 'benchmarks' && (
            <SystemBenchmarksTab
              pipelineData={pipeBenchQuery.data}
              apiCacheData={apiBenchQuery.data}
            />
          )}
        </div>

        <div
          role="tabpanel"
          aria-labelledby="analytics-tab-whatif"
          hidden={activeTab !== 'whatif'}
          tabIndex={activeTab === 'whatif' ? 0 : undefined}
        >
          {activeTab === 'whatif' && (
            <section className="surface-card p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Sparkles className="h-5 w-5 text-[var(--accent)]" aria-hidden="true" />
                  <h2 id="whatif-form-heading" className="text-base font-semibold m-0">
                    Dự đoán thử nguy cơ đánh giá thấp (What-if — Kịch bản A trước khi giao)
                  </h2>
                </div>
                <span className="text-xs text-[var(--text-muted)]">
                  {form.same_state_flag === 1 ? 'Giao nội bang (cùng bang)' : 'Giao liên bang (khác bang)'}
                </span>
              </div>

              <form
                aria-labelledby="whatif-form-heading"
                onSubmit={handleSubmit}
                className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 items-end"
              >
                <div className="flex flex-col gap-1">
                  <label htmlFor="wf-distance" className="text-xs font-medium text-[var(--text-muted)]">
                    Khoảng cách tối đa (km)
                  </label>
                  <input
                    id="wf-distance"
                    name="max_distance_km"
                    type="number"
                    min={0}
                    max={6000}
                    step="any"
                    required
                    value={form.max_distance_km}
                    onChange={(e) => setForm((f) => ({ ...f, max_distance_km: Number(e.target.value) }))}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px]"
                  />
                </div>

                <div className="flex flex-col gap-1">
                  <label htmlFor="wf-est" className="text-xs font-medium text-[var(--text-muted)]">
                    Số ngày giao dự kiến
                  </label>
                  <input
                    id="wf-est"
                    name="est_days"
                    type="number"
                    min={1}
                    max={120}
                    step="any"
                    required
                    value={form.est_days}
                    onChange={(e) => setForm((f) => ({ ...f, est_days: Number(e.target.value) }))}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px]"
                  />
                </div>

                <div className="flex flex-col gap-1">
                  <label htmlFor="wf-items" className="text-xs font-medium text-[var(--text-muted)]">
                    Số mặt hàng
                  </label>
                  <input
                    id="wf-items"
                    name="item_count"
                    type="number"
                    min={1}
                    max={50}
                    required
                    value={form.item_count}
                    onChange={(e) => setForm((f) => ({ ...f, item_count: Number(e.target.value) }))}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px]"
                  />
                </div>

                <div className="flex flex-col gap-1">
                  <label htmlFor="wf-sellers" className="text-xs font-medium text-[var(--text-muted)]">
                    Số người bán
                  </label>
                  <input
                    id="wf-sellers"
                    name="seller_count"
                    type="number"
                    min={1}
                    max={20}
                    required
                    value={form.seller_count}
                    onChange={(e) => setForm((f) => ({ ...f, seller_count: Number(e.target.value) }))}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px]"
                  />
                </div>

                <div className="flex flex-col gap-1">
                  <label htmlFor="wf-price" className="text-xs font-medium text-[var(--text-muted)]">
                    Tổng tiền hàng (BRL)
                  </label>
                  <input
                    id="wf-price"
                    name="total_price"
                    type="number"
                    min={0}
                    step="any"
                    required
                    value={form.total_price}
                    onChange={(e) => setForm((f) => ({ ...f, total_price: Number(e.target.value) }))}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px]"
                  />
                </div>

                <div className="flex flex-col gap-1">
                  <label htmlFor="wf-freight" className="text-xs font-medium text-[var(--text-muted)]">
                    Phí vận chuyển (BRL)
                  </label>
                  <input
                    id="wf-freight"
                    name="total_freight"
                    type="number"
                    min={0}
                    step="any"
                    required
                    value={form.total_freight}
                    onChange={(e) => setForm((f) => ({ ...f, total_freight: Number(e.target.value) }))}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px]"
                  />
                </div>

                <div className="flex flex-col gap-1">
                  <label htmlFor="wf-cstate" className="text-xs font-medium text-[var(--text-muted)]">
                    Bang người mua (2 ký tự)
                  </label>
                  <input
                    id="wf-cstate"
                    name="customer_state"
                    type="text"
                    minLength={2}
                    maxLength={2}
                    required
                    autoCorrect="off"
                    spellCheck={false}
                    value={form.customer_state}
                    onChange={(e) => updateStates(e.target.value, form.seller_state)}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px] uppercase"
                  />
                </div>

                <div className="flex flex-col gap-1">
                  <label htmlFor="wf-sstate" className="text-xs font-medium text-[var(--text-muted)]">
                    Bang người bán (2 ký tự)
                  </label>
                  <input
                    id="wf-sstate"
                    name="seller_state"
                    type="text"
                    minLength={2}
                    maxLength={2}
                    required
                    autoCorrect="off"
                    spellCheck={false}
                    value={form.seller_state}
                    onChange={(e) => updateStates(form.customer_state, e.target.value)}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px] uppercase"
                  />
                </div>

                <div className="flex flex-col gap-1">
                  <label htmlFor="wf-cat" className="text-xs font-medium text-[var(--text-muted)]">
                    Danh mục sản phẩm chính
                  </label>
                  <input
                    id="wf-cat"
                    name="category"
                    type="text"
                    required
                    autoCorrect="off"
                    spellCheck={false}
                    value={form.category}
                    onChange={(e) => setForm((f) => ({ ...f, category: e.target.value }))}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px]"
                  />
                </div>

                <div className="flex flex-col gap-1">
                  <label htmlFor="wf-payment" className="text-xs font-medium text-[var(--text-muted)]">
                    Phương thức thanh toán
                  </label>
                  <select
                    id="wf-payment"
                    name="main_payment_method"
                    value={form.main_payment_method}
                    onChange={(e) => setForm((f) => ({ ...f, main_payment_method: e.target.value }))}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px]"
                  >
                    {PAYMENT_OPTIONS.map((opt) => (
                      <option key={opt} value={opt}>
                        {opt}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex flex-col gap-1">
                  <label htmlFor="wf-installments" className="text-xs font-medium text-[var(--text-muted)]">
                    Số kỳ trả góp tối đa
                  </label>
                  <input
                    id="wf-installments"
                    name="max_installments"
                    type="number"
                    min={1}
                    max={24}
                    required
                    value={form.max_installments}
                    onChange={(e) => setForm((f) => ({ ...f, max_installments: Number(e.target.value) }))}
                    className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px]"
                  />
                </div>

                <button
                  type="submit"
                  disabled={predictMutation.isPending}
                  className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-medium text-[var(--accent-text)] min-h-[44px] cursor-pointer border-0"
                >
                  {predictMutation.isPending ? 'Đang tính…' : 'Tính điểm rủi ro'}
                </button>
              </form>

              <div aria-live="polite" className="space-y-3">
                {predictMutation.isError && (
                  <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-700 dark:text-rose-300">
                    {predictMutation.error instanceof Error
                      ? predictMutation.error.message
                      : 'Lỗi gọi /predict'}
                  </div>
                )}

                {predictMutation.data && !predictMutation.data.model_loaded && (
                  <div role="status" className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] p-3 text-xs">
                    {predictMutation.data.message}
                  </div>
                )}

                {predictMutation.data && predictMutation.data.model_loaded && (
                  <ShapExplanationPanel
                    riskScore={predictMutation.data.risk_score}
                    rawRiskScore={predictMutation.data.raw_risk_score}
                    threshold={predictMutation.data.threshold}
                    alert={predictMutation.data.alert}
                    modelId={predictMutation.data.model_id}
                    modelFamily={predictMutation.data.model_family}
                    brierScore={predictMutation.data.brier_score}
                    calibrationNote={predictMutation.data.calibration_note}
                    baseValue={predictMutation.data.base_value}
                    shapSpace={predictMutation.data.shap_space}
                    contributions={predictMutation.data.shap_contributions ?? []}
                    title="Giải thích SHAP cho đơn nhập thử (What-if)"
                  />
                )}
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  )
}
