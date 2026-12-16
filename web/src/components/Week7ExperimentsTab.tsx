import type { EChartsOption } from 'echarts'
import { AlertTriangle, CheckCircle2, Gauge, Layers, ShieldAlert } from 'lucide-react'
import { useId, useMemo } from 'react'
import { formatModelLabel } from '../lib/labels'
import type { ArtifactStatusResponse } from '../types/api'
import { EChartBox } from './EChartBox'

interface Week7ExperimentsTabProps {
  week7Data?: ArtifactStatusResponse
}

type JsonRec = Record<string, unknown>

export function Week7ExperimentsTab({ week7Data }: Week7ExperimentsTabProps) {
  const e3CapId = useId()
  const e4CapId = useId()
  const e6M1CapId = useId()
  const e6LitCapId = useId()
  const e7OpsCapId = useId()
  const e7CalCapId = useId()

  const payload = useMemo(
    () => (week7Data?.items?.[0] as JsonRec | undefined) ?? undefined,
    [week7Data],
  )

  const e3 = useMemo(() => (payload?.e3_ablation as JsonRec | undefined) ?? {}, [payload])
  const e4 = useMemo(() => (payload?.e4_leakage_demo as JsonRec | undefined) ?? {}, [payload])
  const e6 = useMemo(() => (payload?.e6_m1_and_literature as JsonRec | undefined) ?? {}, [payload])
  const e7 = useMemo(() => (payload?.e7_threshold_calibration as JsonRec | undefined) ?? {}, [payload])

  const e3Groups = useMemo(() => ((e3.groups as JsonRec[] | undefined) ?? []), [e3])
  const e4Variants = useMemo(() => ((e4.variants as JsonRec[] | undefined) ?? []), [e4])
  const e6M1Runs = useMemo(() => ((e6.m1_runs as JsonRec[] | undefined) ?? []), [e6])
  const e6LitRows = useMemo(() => ((e6.literature_3tier as JsonRec[] | undefined) ?? []), [e6])
  const e7Sweep = useMemo(() => ((e7.sweep_curve as JsonRec[] | undefined) ?? []), [e7])
  const e7Ops = useMemo(() => ((e7.operating_points as JsonRec[] | undefined) ?? []), [e7])
  const e7CalMethods = useMemo(
    () => (((e7.calibration as JsonRec | undefined)?.methods as JsonRec[] | undefined) ?? []),
    [e7],
  )

  const e3Option = useMemo<EChartsOption>(() => {
    const ordered = [...e3Groups].sort((a, b) => Number(a.ap_drop ?? 0) - Number(b.ap_drop ?? 0))
    return {
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' } },
      legend: {
        top: 0,
        left: 'center',
        data: ['Mức giảm AP_low (×1000)', 'Tổng mean(|SHAP|) nhóm'],
      },
      grid: { left: 16, right: 32, top: 86, bottom: 44, containLabel: true },
      xAxis: [
        {
          type: 'value',
          position: 'bottom',
          name: 'ΔAP (×1000)',
          nameLocation: 'middle',
          nameGap: 24,
        },
        {
          type: 'value',
          position: 'top',
          name: 'mean(|SHAP|)',
          nameLocation: 'middle',
          nameGap: 22,
          splitLine: { show: false },
        },
      ],
      yAxis: {
        type: 'category',
        data: ordered.map((g) => String(g.group)),
      },
      series: [
        {
          name: 'Mức giảm AP_low (×1000)',
          type: 'bar',
          xAxisIndex: 0,
          data: ordered.map((g) => Number((Number(g.ap_drop ?? 0) * 1000).toFixed(2))),
          itemStyle: { color: '#0f766e', borderRadius: [0, 4, 4, 0] },
        },
        {
          name: 'Tổng mean(|SHAP|) nhóm',
          type: 'bar',
          xAxisIndex: 1,
          data: ordered.map((g) =>
            g.shap_group_mean_abs == null ? null : Number(Number(g.shap_group_mean_abs).toFixed(4)),
          ),
          itemStyle: { color: '#0284c7', borderRadius: [0, 4, 4, 0] },
        },
      ],
    }
  }, [e3Groups])

  const e4Option = useMemo<EChartsOption>(() => {
    const shortLabels: Record<string, string> = {
      clean_baseline: 'Chuẩn\n(Kịch bản A)',
      leak_review_comment_length: 'Biến\nhậu kiểm',
      leak_seller_leaky_low_rate: 'Rò rỉ\nchia tập',
      leak_combined: 'Cả hai\nrò rỉ',
    }
    return {
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' } },
      legend: { top: 0, left: 'center', data: ['AP_low (PR-AUC)', 'ROC-AUC'] },
      grid: { left: 16, right: 24, top: 48, bottom: 32, containLabel: true },
      xAxis: {
        type: 'category',
        data: e4Variants.map(
          (v) => shortLabels[String(v.variant_id)] ?? String(v.label ?? v.variant_id),
        ),
        axisLabel: { rotate: 0, interval: 0, lineHeight: 16 },
      },
      yAxis: { type: 'value', min: 0, max: 1 },
      series: [
        {
          name: 'AP_low (PR-AUC)',
          type: 'bar',
          data: e4Variants.map((v) => Number(v.ap_low ?? 0)),
          itemStyle: { color: '#e11d48', borderRadius: [4, 4, 0, 0] },
        },
        {
          name: 'ROC-AUC',
          type: 'bar',
          data: e4Variants.map((v) => Number(v.roc_auc ?? 0)),
          itemStyle: { color: '#6366f1', borderRadius: [4, 4, 0, 0] },
        },
      ],
    }
  }, [e4Variants])

  const e7SweepOption = useMemo<EChartsOption>(() => {
    return {
      tooltip: { trigger: 'axis', confine: true },
      legend: {
        top: 0,
        left: 'center',
        data: ['Precision_low', 'Recall_low', 'F1_low', 'Tỷ lệ cảnh báo'],
      },
      grid: { left: 52, right: 24, top: 56, bottom: 42 },
      xAxis: {
        type: 'value',
        name: 'Ngưỡng θ',
        nameLocation: 'middle',
        nameGap: 26,
        min: 0.05,
        max: 0.95,
      },
      yAxis: { type: 'value', min: 0, max: 1 },
      series: [
        {
          name: 'Precision_low',
          type: 'line',
          showSymbol: false,
          data: e7Sweep.map((p) => [Number(p.threshold), Number(p.precision_low)]),
        },
        {
          name: 'Recall_low',
          type: 'line',
          showSymbol: false,
          data: e7Sweep.map((p) => [Number(p.threshold), Number(p.recall_low)]),
        },
        {
          name: 'F1_low',
          type: 'line',
          showSymbol: false,
          lineStyle: { width: 3 },
          data: e7Sweep.map((p) => [Number(p.threshold), Number(p.f1_low)]),
        },
        {
          name: 'Tỷ lệ cảnh báo',
          type: 'line',
          showSymbol: false,
          lineStyle: { type: 'dashed' },
          data: e7Sweep.map((p) => [Number(p.threshold), Number(p.predicted_positive_rate)]),
        },
      ],
    }
  }, [e7Sweep])

  const e7CalOption = useMemo<EChartsOption>(() => {
    const seriesList: EChartsOption['series'] = [
      {
        name: 'y = x (Lý tưởng)',
        type: 'line',
        showSymbol: false,
        lineStyle: { type: 'dashed', color: '#64748b' },
        data: [
          [0, 0],
          [1, 1],
        ],
      },
    ]
    const palette: Record<string, string> = {
      raw: '#e11d48',
      platt: '#0f766e',
      isotonic: '#0284c7',
    }
    const shortLabels: Record<string, string> = {
      raw: 'Raw XGB',
      platt: 'Platt (val)',
      isotonic: 'Isotonic (val)',
    }
    for (const m of e7CalMethods) {
      const methodKey = String(m.method)
      const bins = (m.calibration_bins as JsonRec[] | undefined) ?? []
      seriesList.push({
        name: shortLabels[methodKey] ?? String(m.label ?? m.method),
        type: 'line',
        symbolSize: 7,
        itemStyle: { color: palette[methodKey] ?? '#f59e0b' },
        data: bins.map((b) => [Number(b.mean_pred), Number(b.fraction_pos)]),
      })
    }
    return {
      tooltip: { trigger: 'item', confine: true },
      legend: { top: 0, left: 'center' },
      grid: { left: 52, right: 24, top: 60, bottom: 44 },
      xAxis: {
        type: 'value',
        name: 'Xác suất dự đoán trung bình',
        nameLocation: 'middle',
        nameGap: 26,
        min: 0,
        max: 1,
      },
      yAxis: {
        type: 'value',
        name: 'Tần suất thực tế (1–2 sao)',
        min: 0,
        max: 1,
      },
      series: seriesList,
    }
  }, [e7CalMethods])

  if (!week7Data?.available || !payload) {
    return (
      <div className="surface-card p-5 text-sm text-[var(--text-muted)]">
        {week7Data?.message ?? 'Chưa có dữ liệu thực nghiệm Tuần 7 (E3–E7).'}
      </div>
    )
  }

  const rawCal = e7CalMethods.find((m) => m.method === 'raw')
  const plattCal = e7CalMethods.find((m) => m.method === 'platt')
  const leakCombined = e4Variants.find((v) => v.variant_id === 'leak_combined')
  const m1XgbA = e6M1Runs.find((r) => r.scenario === 'A' && r.model_name === 'xgb')

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <article className="surface-card p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>E3 · Nhóm đặc trưng trọng yếu</span>
            <Layers className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
          </div>
          <div className="text-xl font-bold font-mono">{String(e3.most_critical_group ?? '—')}</div>
          <p className="text-xs text-[var(--text-muted)] m-0 tabular-nums">
            {e3.shap_reference_available
              ? `Spearman vs SHAP: ρ = ${Number(e3.shap_vs_ablation_spearman_rho).toFixed(3)}`
              : 'Chưa có SHAP cùng generation để đối chiếu'}
          </p>
        </article>

        <article className="surface-card p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>E4 · Bẫy rò rỉ dữ liệu</span>
            <ShieldAlert className="h-4 w-4 text-rose-600 dark:text-rose-400" aria-hidden="true" />
          </div>
          <div className="text-xl font-bold tabular-nums text-rose-700 dark:text-rose-300">
            +{Number(leakCombined?.delta_ap_low ?? 0).toFixed(3)} AP
          </div>
          <p className="text-xs text-[var(--text-muted)] m-0">
            Cơ chế chống rò rỉ: {e4.leakage_guard_verified ? 'Đã chặn thành công' : 'Kiểm tra lại'}
          </p>
        </article>

        <article className="surface-card p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>E6 · Nhãn M1 (Kịch bản A)</span>
            <Gauge className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
          </div>
          <div className="text-xl font-bold tabular-nums">
            {Number(m1XgbA?.ap_low ?? 0).toFixed(4)} AP
          </div>
          <p className="text-xs text-[var(--text-muted)] m-0 tabular-nums">
            ROC-AUC {Number(m1XgbA?.roc_auc ?? 0).toFixed(4)} · {e6M1Runs.length} cấu hình M1
          </p>
        </article>

        <article className="surface-card p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>E7 · Hiệu chỉnh ECE (Platt)</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
          </div>
          <div className="text-xl font-bold tabular-nums">
            {Number(plattCal?.ece_10bin ?? 0).toFixed(4)}
          </div>
          <p className="text-xs text-[var(--text-muted)] m-0 tabular-nums">
            Trước hiệu chỉnh: {Number(rawCal?.ece_10bin ?? 0).toFixed(4)} · Brier{' '}
            {Number(plattCal?.brier ?? 0).toFixed(4)}
          </p>
        </article>
      </div>

      {/* E3 Ablation */}
      <section aria-label="E3 Nghiên cứu loại trừ nhóm đặc trưng" className="space-y-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-lg font-semibold m-0">
            E3 · Phân tích loại trừ (Ablation Study) theo 5 nhóm đặc trưng
          </h2>
          <span className="text-xs text-[var(--text-muted)] tabular-nums">
            Kịch bản A · M0: AP_low ={' '}
            {Number((e3.baseline as JsonRec | undefined)?.ap_low ?? 0).toFixed(4)} · ROC-AUC ={' '}
            {Number((e3.baseline as JsonRec | undefined)?.roc_auc ?? 0).toFixed(4)}
          </span>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
          <EChartBox
            title="So sánh mức giảm AP_low (×1000) và SHAP nhóm"
            caption={e3.shap_reference_available
              ? 'Loại bỏ từng nhóm biến trên mô hình chuẩn (Kịch bản A · M0).'
              : 'AP_low theo ablation; SHAP ẩn vì chưa có artifact cùng generation.'}
            option={e3Option}
            height={320}
          />
          <div className="space-y-2">
            <h3 className="text-sm font-semibold m-0">Xếp hạng Ablation vs SHAP</h3>
            <div tabIndex={0} role="region" aria-labelledby={e3CapId} className="table-wrapper">
              <table className="data-table">
                <caption id={e3CapId} className="visually-hidden">
                  Xếp hạng Ablation vs SHAP
                </caption>
              <thead>
                <tr>
                  <th scope="col">Nhóm bỏ</th>
                  <th scope="col">Số cột còn</th>
                  <th scope="col">AP_low</th>
                  <th scope="col">ΔAP_low</th>
                  <th scope="col">ΔAUC</th>
                  <th scope="col">SHAP nhóm</th>
                  <th scope="col">Hạng Abl / SHAP</th>
                </tr>
              </thead>
              <tbody>
                {e3Groups.map((g) => (
                  <tr key={String(g.group)}>
                    <th scope="row" className="font-mono text-xs">{String(g.group)}</th>
                    <td className="tabular-nums">{String(g.remaining_feature_count)}</td>
                    <td className="tabular-nums">{Number(g.ap_low ?? 0).toFixed(4)}</td>
                    <td className="tabular-nums font-semibold">
                      {Number(g.delta_ap_low ?? 0) >= 0 ? '+' : ''}
                      {Number(g.delta_ap_low ?? 0).toFixed(4)}
                    </td>
                    <td className="tabular-nums">
                      {Number(g.delta_roc_auc ?? 0) >= 0 ? '+' : ''}
                      {Number(g.delta_roc_auc ?? 0).toFixed(4)}
                    </td>
                    <td className="tabular-nums">
                      {g.shap_group_mean_abs == null ? '—' : Number(g.shap_group_mean_abs).toFixed(4)}
                    </td>
                    <td className="tabular-nums">
                      #{String(g.ablation_rank)} / {g.shap_rank == null ? '—' : `#${String(g.shap_rank)}`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </div>
        </div>
      </section>

      {/* E4 Leakage Demo */}
      <section aria-label="E4 Thí nghiệm rò rỉ dữ liệu có chủ đích" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold m-0">
            E4 · Thử nghiệm rò rỉ dữ liệu có chủ đích
          </h2>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-500/15 px-3 py-1 text-xs font-medium text-amber-800 dark:text-amber-300">
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Minh họa rò rỉ (đã chặn ở pipeline chính)</span>
          </span>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
          <EChartBox
            title="Sai lệch hiệu năng khi lọt biến hậu kiểm / rò rỉ chia tập"
            caption="So sánh Kịch bản A sạch với biến hậu kiểm (độ dài nhận xét) và biến rò rỉ chia tập (tỷ lệ 1–2★ của người bán)."
            option={e4Option}
            height={320}
          />
          <div className="space-y-2">
            <h3 className="text-sm font-semibold m-0">So sánh các biến thể rò rỉ</h3>
            <div tabIndex={0} role="region" aria-labelledby={e4CapId} className="table-wrapper">
              <table className="data-table">
                <caption id={e4CapId} className="visually-hidden">
                  So sánh các biến thể rò rỉ
                </caption>
              <thead>
                <tr>
                  <th scope="col">Biến thể</th>
                  <th scope="col">AP_low</th>
                  <th scope="col">ΔAP_low</th>
                  <th scope="col">ROC-AUC</th>
                  <th scope="col">F1_low</th>
                  <th scope="col">Brier</th>
                </tr>
              </thead>
              <tbody>
                {e4Variants.map((v) => (
                  <tr key={String(v.variant_id)}>
                    <th scope="row" className="text-xs">{String(v.label)}</th>
                    <td className="tabular-nums font-semibold">{Number(v.ap_low ?? 0).toFixed(4)}</td>
                    <td className="tabular-nums">
                      {Number(v.delta_ap_low ?? 0) >= 0 ? '+' : ''}
                      {Number(v.delta_ap_low ?? 0).toFixed(4)}
                    </td>
                    <td className="tabular-nums">{Number(v.roc_auc ?? 0).toFixed(4)}</td>
                    <td className="tabular-nums">{Number(v.f1_low ?? 0).toFixed(4)}</td>
                    <td className="tabular-nums">{Number(v.brier ?? 0).toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </div>
        </div>
      </section>

      {/* E6 M1 & 3-tier Literature */}
      <section aria-label="E6 Nhãn M1 và Đối chiếu 3 tầng tài liệu" className="space-y-4">
        <h2 className="text-lg font-semibold m-0">
          E6 · Nhãn M1 (1–2★ vs 3–5★) &amp; Đối chiếu 3 tầng
        </h2>

        <div className="space-y-2">
          <h3 className="text-sm font-semibold m-0">Kết quả huấn luyện các mô hình trên nhãn M1</h3>
          <div tabIndex={0} role="region" aria-labelledby={e6M1CapId} className="table-wrapper">
            <table className="data-table">
              <caption id={e6M1CapId} className="visually-hidden">
                Kết quả huấn luyện trên nhãn M1
              </caption>
            <thead>
              <tr>
                <th scope="col">Mô hình</th>
                <th scope="col">Kịch bản</th>
                <th scope="col" className="col-num">AP_low</th>
                <th scope="col" className="col-num">F1_low</th>
                <th scope="col" className="col-num">Precision</th>
                <th scope="col" className="col-num">Recall</th>
                <th scope="col" className="col-num">ROC-AUC</th>
                <th scope="col" className="col-num">Brier</th>
              </tr>
            </thead>
            <tbody>
              {e6M1Runs.map((r) => (
                <tr key={String(r.run_id)}>
                  <th scope="row" className="font-semibold text-xs" title={String(r.run_id)}>
                    {formatModelLabel(r.model_name, r.model_family)}
                  </th>
                  <td>{String(r.scenario)}</td>
                  <td className="tabular-nums font-semibold col-num">{Number(r.ap_low ?? 0).toFixed(4)}</td>
                  <td className="tabular-nums col-num">{Number(r.f1_low ?? 0).toFixed(4)}</td>
                  <td className="tabular-nums col-num">{Number(r.precision_low ?? 0).toFixed(4)}</td>
                  <td className="tabular-nums col-num">{Number(r.recall_low ?? 0).toFixed(4)}</td>
                  <td className="tabular-nums col-num">{Number(r.roc_auc ?? 0).toFixed(4)}</td>
                  <td className="tabular-nums col-num">{Number(r.brier ?? 0).toFixed(4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </div>

        <div className="space-y-2">
          <h3 className="text-sm font-semibold m-0">Tổng hợp đối chiếu với các nghiên cứu công bố</h3>
          <div tabIndex={0} role="region" aria-labelledby={e6LitCapId} className="table-wrapper">
            <table className="data-table">
              <caption id={e6LitCapId} className="visually-hidden">
                Đối chiếu với các nghiên cứu công bố
              </caption>
            <thead>
              <tr>
                <th scope="col">Tầng đối chiếu</th>
                <th scope="col">Nghiên cứu / Cấu hình</th>
                <th scope="col">Nhãn</th>
                <th scope="col">AP_low</th>
                <th scope="col">ROC-AUC</th>
                <th scope="col">Tính tương đương</th>
                <th scope="col">Ghi chú phạm vi &amp; điều kiện</th>
              </tr>
            </thead>
            <tbody>
              {e6LitRows.map((row, idx) => (
                <tr key={idx}>
                  <th scope="row" className="text-xs font-semibold">{String(row.tier)}</th>
                  <td className="text-xs">{String(row.benchmark)}</td>
                  <td className="text-xs">{String(row.target)}</td>
                  <td className="tabular-nums">
                    {row.ap_low !== null && row.ap_low !== undefined ? Number(row.ap_low).toFixed(4) : '—'}
                  </td>
                  <td className="tabular-nums">
                    {row.roc_auc !== null && row.roc_auc !== undefined ? Number(row.roc_auc).toFixed(4) : '—'}
                  </td>
                  <td className="text-xs">
                    {row.direct_apples_to_apples ? 'Trực tiếp (cùng split)' : 'Có điều kiện (khác phạm vi)'}
                  </td>
                  <td className="text-xs whitespace-normal min-w-[260px]">
                    {String(row.reported_scope_summary ? `${row.reported_scope_summary} ` : '')}
                    {String(row.comparability_note ?? '')}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </div>
      </section>

      {/* E7 Threshold & Calibration */}
      <section aria-label="E7 Quét ngưỡng quyết định và Hiệu chỉnh xác suất" className="space-y-4">
        <h2 className="text-lg font-semibold m-0">
          E7 · Quét ngưỡng quyết định θ ∈ [0.05..0.95] &amp; Hiệu chỉnh xác suất (Raw / Platt / Isotonic)
        </h2>

        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
          <EChartBox
            title="Đánh đổi Precision–Recall–F1 theo ngưỡng θ"
            caption="Biến thiên chỉ số theo ngưỡng θ (Kịch bản A · M0)."
            option={e7SweepOption}
            height={340}
          />
          <EChartBox
            title="Biểu đồ độ tin cậy (Reliability Diagram — 10 bins)"
            caption="Hiệu chỉnh trên tập validation và đánh giá trên tập test."
            option={e7CalOption}
            height={340}
          />
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
          <div className="space-y-2">
            <h3 className="text-sm font-semibold m-0">Điểm vận hành đề xuất theo ngưỡng θ</h3>
            <div tabIndex={0} role="region" aria-labelledby={e7OpsCapId} className="table-wrapper">
              <table className="data-table">
                <caption id={e7OpsCapId} className="visually-hidden">
                  Điểm vận hành đề xuất theo ngưỡng θ
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Điểm vận hành</th>
                    <th scope="col" className="col-num">Ngưỡng θ</th>
                    <th scope="col" className="col-num">Precision</th>
                    <th scope="col" className="col-num">Recall</th>
                    <th scope="col" className="col-num">F1_low</th>
                    <th scope="col" className="col-num">Tỷ lệ cảnh báo</th>
                  </tr>
                </thead>
                <tbody>
                  {e7Ops.map((op) => (
                    <tr key={String(op.name)}>
                      <th scope="row" className="text-xs">{String(op.name)}</th>
                      <td className="tabular-nums font-semibold col-num">{Number(op.threshold ?? 0).toFixed(4)}</td>
                      <td className="tabular-nums col-num">{Number(op.precision_low ?? 0).toFixed(4)}</td>
                      <td className="tabular-nums col-num">{Number(op.recall_low ?? 0).toFixed(4)}</td>
                      <td className="tabular-nums col-num">{Number(op.f1_low ?? 0).toFixed(4)}</td>
                      <td className="tabular-nums col-num">{(Number(op.predicted_positive_rate ?? 0) * 100).toFixed(1)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="space-y-2">
            <h3 className="text-sm font-semibold m-0">Sai số hiệu chỉnh ECE (10-bin) &amp; Brier trên tập test</h3>
            <div tabIndex={0} role="region" aria-labelledby={e7CalCapId} className="table-wrapper">
              <table className="data-table">
                <caption id={e7CalCapId} className="visually-hidden">
                  Sai số hiệu chỉnh ECE và Brier trên tập test
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Phương pháp</th>
                    <th scope="col" className="col-num">ECE (10-bin)</th>
                    <th scope="col" className="col-num">Brier</th>
                    <th scope="col" className="col-num">Xác suất TB</th>
                    <th scope="col" className="col-num">Tỷ lệ thực</th>
                    <th scope="col" className="col-num">AP_low</th>
                  </tr>
                </thead>
                <tbody>
                  {e7CalMethods.map((m) => (
                    <tr key={String(m.method)}>
                      <th scope="row" className="text-xs">{String(m.label)}</th>
                      <td className="tabular-nums font-semibold col-num">{Number(m.ece_10bin ?? 0).toFixed(4)}</td>
                      <td className="tabular-nums col-num">{Number(m.brier ?? 0).toFixed(4)}</td>
                      <td className="tabular-nums col-num">{Number(m.mean_pred_prob ?? 0).toFixed(4)}</td>
                      <td className="tabular-nums col-num">{Number(m.true_prevalence ?? 0).toFixed(4)}</td>
                      <td className="tabular-nums col-num">{Number(m.ap_low ?? 0).toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>
    </div>
  )
}
