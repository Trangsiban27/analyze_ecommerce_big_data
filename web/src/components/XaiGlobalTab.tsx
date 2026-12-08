import type { EChartsOption } from 'echarts'
import { CheckCircle2, Cpu, ShieldCheck, Sparkles } from 'lucide-react'
import { useId, useMemo, useState } from 'react'
import type { ArtifactStatusResponse } from '../types/api'
import { EChartBox } from './EChartBox'

interface XaiGlobalTabProps {
  xaiData?: ArtifactStatusResponse
  validationData?: ArtifactStatusResponse
}

type JsonRec = Record<string, unknown>

export function XaiGlobalTab({ xaiData, validationData }: XaiGlobalTabProps) {
  const e11CapId = useId()
  const items = useMemo(() => (xaiData?.items ?? []) as JsonRec[], [xaiData])

  const globalDoc = useMemo(() => items.find((d) => d.doc_type === 'global_importance'), [items])
  const depDoc = useMemo(() => items.find((d) => d.doc_type === 'dependence'), [items])
  const outcomeDoc = useMemo(() => items.find((d) => d.doc_type === 'outcome_groups'), [items])
  const timingDoc = useMemo(() => items.find((d) => d.doc_type === 'timing_benchmark'), [items])
  const valDoc = useMemo(
    () =>
      ((validationData?.items?.[0] as JsonRec | undefined) ??
        items.find((d) => d.doc_type === 'validation_e11')),
    [validationData, items],
  )

  const globalFeatures = useMemo(
    () => ((globalDoc?.features as JsonRec[] | undefined) ?? []),
    [globalDoc],
  )

  const depKeys = useMemo(
    () => ((depDoc?.feature_keys as string[] | undefined) ?? []),
    [depDoc],
  )
  const [selectedDepFeature, setSelectedDepFeature] = useState<string>('')
  const activeDepFeature = selectedDepFeature && depKeys.includes(selectedDepFeature)
    ? selectedDepFeature
    : (depKeys[0] ?? '')

  const globalBarOption = useMemo<EChartsOption>(() => {
    const ordered = [...globalFeatures].slice(0, 12).reverse()
    return {
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' } },
      grid: { left: 16, right: 32, top: 18, bottom: 38, containLabel: true },
      xAxis: {
        type: 'value',
        name: 'mean(|SHAP|)',
        nameLocation: 'middle',
        nameGap: 24,
      },
      yAxis: {
        type: 'category',
        data: ordered.map((f) => String(f.label ?? f.feature)),
        axisLabel: { width: 190, overflow: 'truncate' },
      },
      series: [
        {
          name: 'mean(|SHAP|)',
          type: 'bar',
          data: ordered.map((f) => ({
            value: Number(f.mean_abs_shap ?? 0),
            itemStyle: {
              color: Number(f.mean_shap ?? 0) >= 0 ? '#0f766e' : '#0284c7',
              borderRadius: [0, 4, 4, 0],
            },
          })),
        },
      ],
    }
  }, [globalFeatures])

  const depDetail = useMemo(() => {
    const map = depDoc?.features as Record<string, JsonRec> | undefined
    if (!map || !activeDepFeature) return null
    return map[activeDepFeature] ?? null
  }, [depDoc, activeDepFeature])

  const dependenceOption = useMemo<EChartsOption>(() => {
    const points = ((depDetail?.points as JsonRec[] | undefined) ?? [])
    const lowPts = points
      .filter((p) => Number(p.y_true) === 1)
      .map((p) => [Number(p.x), Number(p.shap)])
    const okPts = points
      .filter((p) => Number(p.y_true) === 0)
      .map((p) => [Number(p.x), Number(p.shap)])

    return {
      tooltip: {
        trigger: 'item',
        confine: true,
        formatter: (params: unknown) => {
          const p = params as { seriesName?: string; value?: [number, number] }
          const v = p.value ?? [0, 0]
          return `${p.seriesName ?? ''}<br/>Giá trị: <b>${Number(v[0]).toFixed(2)}</b><br/>SHAP: <b>${Number(v[1]).toFixed(4)}</b>`
        },
      },
      legend: { top: 0, left: 'center' },
      grid: { left: 56, right: 24, top: 44, bottom: 44 },
      xAxis: {
        type: 'value',
        name: String(depDetail?.label ?? activeDepFeature),
        nameLocation: 'middle',
        nameGap: 26,
      },
      yAxis: {
        type: 'value',
        name: 'SHAP (log-odds)',
      },
      series: [
        {
          name: 'Đánh giá 4–5 sao',
          type: 'scatter',
          symbolSize: 6,
          itemStyle: { color: 'rgba(15, 118, 110, 0.55)' },
          data: okPts,
        },
        {
          name: 'Đánh giá 1–2 sao',
          type: 'scatter',
          symbolSize: 7,
          itemStyle: { color: 'rgba(225, 29, 72, 0.72)' },
          data: lowPts,
        },
      ],
    }
  }, [depDetail, activeDepFeature])

  const e11Summary = (valDoc?.e11_summary as JsonRec | undefined) ?? {}
  const h6PerFeature = ((valDoc?.h6_r_logit_alignment as JsonRec | undefined)?.per_feature as JsonRec[] | undefined) ?? []
  const permByFeature = useMemo(() => {
    const permRankings =
      ((valDoc?.permutation_importance as JsonRec | undefined)?.rankings as JsonRec[] | undefined) ?? []
    const out: Record<string, JsonRec> = {}
    for (const row of permRankings) {
      out[String(row.feature)] = row
    }
    return out
  }, [valDoc])

  const outcomeGroups = (outcomeDoc?.groups as Record<string, JsonRec> | undefined) ?? {}
  const additivity = (globalDoc?.additivity as JsonRec | undefined) ?? {}

  if (!xaiData?.available && !valDoc) {
    return (
      <div className="surface-card p-5 text-sm text-[var(--text-muted)]">
        {xaiData?.message ?? 'Chưa có dữ liệu giải thích XAI toàn cục (E11).'}
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <article className="surface-card p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>Spark mapInPandas SHAP</span>
            <Cpu className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
          </div>
          <div className="text-xl font-bold tabular-nums">
            {timingDoc?.speedup ? `${Number(timingDoc.speedup).toFixed(2)}× nhanh hơn` : '—'}
          </div>
          <p className="text-xs text-[var(--text-muted)] m-0 tabular-nums">
            Spark {Number(timingDoc?.spark_elapsed_seconds ?? 0).toFixed(2)}s vs Tuần tự {Number(timingDoc?.sequential_elapsed_seconds ?? 0).toFixed(2)}s ({Number(timingDoc?.n_test ?? 0).toLocaleString('vi-VN')} đơn)
          </p>
        </article>

        <article className="surface-card p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>Kiểm tra cộng tính TreeSHAP</span>
            <ShieldCheck className="h-4 w-4 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
          </div>
          <div className="text-xl font-bold tabular-nums">
            {additivity.verified ? 'Khớp chính xác' : 'Cần kiểm tra'}
          </div>
          <p className="text-xs text-[var(--text-muted)] m-0 tabular-nums">
            Sai số tối đa: {additivity.max_raw_error !== undefined ? Number(additivity.max_raw_error).toExponential(2) : '—'} (log-odds)
          </p>
        </article>

        <article className="surface-card p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>Giả thuyết H6 (SHAP ↔ R OR)</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
          </div>
          <div className="text-xl font-bold tabular-nums">
            Trùng {String(e11Summary.h6_top5_overlap_max ?? '—')}/5 biến đầu
          </div>
          <p className="text-xs text-[var(--text-muted)] m-0 tabular-nums">
            Permutation vs SHAP ρ = {e11Summary.perm_vs_shap_spearman_rho !== undefined ? Number(e11Summary.perm_vs_shap_spearman_rho).toFixed(3) : '—'} (Top 5: {String(e11Summary.perm_vs_shap_top5_overlap ?? '—')}/5)
          </p>
        </article>

        <article className="surface-card p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>Giả thuyết H7 (Ổn định 5 seed)</span>
            <Sparkles className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
          </div>
          <div className="text-xl font-bold tabular-nums">
            ρ tối thiểu = {e11Summary.h7_xgb_min_spearman_rho !== undefined ? Number(e11Summary.h7_xgb_min_spearman_rho).toFixed(3) : '—'}
          </div>
          <p className="text-xs text-[var(--text-muted)] m-0 tabular-nums">
            RF vs XGB Spearman ρ = {e11Summary.h7_rf_vs_xgb_spearman_rho !== undefined ? Number(e11Summary.h7_rf_vs_xgb_spearman_rho).toFixed(3) : '—'}
          </p>
        </article>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {globalFeatures.length > 0 && (
          <EChartBox
            title="Độ quan trọng SHAP toàn cục (Top 12 đặc trưng)"
            caption="Trung bình |SHAP| (log-odds) trên tập test (XGBoost · Kịch bản A · M0)."
            option={globalBarOption}
            height={380}
          />
        )}

        {depKeys.length > 0 && (
          <EChartBox
            title="Biểu đồ phụ thuộc SHAP"
            headerRight={
              <select
                aria-label="Chọn đặc trưng phụ thuộc SHAP"
                value={activeDepFeature}
                onChange={(e) => setSelectedDepFeature(e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs min-h-[36px]"
              >
                {depKeys.map((k) => {
                  const lbl = (depDoc?.features as Record<string, JsonRec> | undefined)?.[k]?.label
                  return (
                    <option key={k} value={k}>
                      {String(lbl ?? k)}
                    </option>
                  )
                })}
              </select>
            }
            caption={`Mẫu ${Number(depDoc?.points_per_feature ?? 0).toLocaleString('vi-VN')} đơn tập test, tô màu theo nhãn thực tế (1–2★ vs 4–5★).`}
            option={dependenceOption}
            height={365}
          />
        )}
      </div>

      {Object.keys(outcomeGroups).length > 0 && (
        <section aria-label="Phân tích SHAP theo nhóm kết quả dự đoán" className="space-y-3">
          <h3 className="text-base font-semibold m-0">
            Đặc trưng chi phối theo nhóm dự đoán (TP / FP / FN / TN tại ngưỡng θ = {String(outcomeDoc?.threshold ?? 0.5)})
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {(['TP', 'FP', 'FN', 'TN'] as const).map((grp) => {
              const info = outcomeGroups[grp]
              if (!info) return null
              const topFeats = ((info.top_features as JsonRec[] | undefined) ?? []).slice(0, 3)
              const labelsMap: Record<string, string> = {
                TP: 'Cảnh báo đúng (TP)',
                FP: 'Cảnh báo nhầm (FP)',
                FN: 'Bỏ sót (FN)',
                TN: 'An toàn đúng (TN)',
              }
              return (
                <article key={grp} className="surface-card p-4 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="text-sm font-semibold m-0">{labelsMap[grp]}</h4>
                    <span className="text-xs font-mono tabular-nums text-[var(--text-muted)]">
                      {Number(info.count ?? 0).toLocaleString('vi-VN')} ({(Number(info.share ?? 0) * 100).toFixed(1)}%)
                    </span>
                  </div>
                  <div className="text-xs text-[var(--text-muted)] tabular-nums">
                    Xác suất rủi ro TB: <strong>{Number(info.mean_risk_score ?? 0).toFixed(3)}</strong>
                  </div>
                  <ul className="m-0 pl-4 space-y-1 text-xs">
                    {topFeats.map((tf) => (
                      <li key={String(tf.feature)} className="tabular-nums">
                        {String(tf.label ?? tf.feature)}:{' '}
                        <span className="font-mono font-medium">
                          {Number(tf.mean_shap ?? 0) >= 0 ? '+' : ''}
                          {Number(tf.mean_shap ?? 0).toFixed(3)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </article>
              )
            })}
          </div>
        </section>
      )}

      {h6PerFeature.length > 0 && (
        <section aria-label="Đối chiếu E11 SHAP với Hồi quy R và Permutation Importance" className="space-y-3">
          <h3 className="text-base font-semibold m-0">
            Kiểm chứng E11: Đối chiếu SHAP với Permutation Importance &amp; Odds Ratio trong R (H6)
          </h3>
          <div tabIndex={0} role="region" aria-labelledby={e11CapId} className="table-wrapper">
            <table className="data-table">
              <caption id={e11CapId} className="visually-hidden">
                Thứ hạng toàn cục giữa SHAP TreeExplainer, Permutation Importance và Hồi quy Logistic trong R
              </caption>
              <thead>
                <tr>
                  <th scope="col">Đặc trưng</th>
                  <th scope="col" className="col-num">Hạng SHAP</th>
                  <th scope="col" className="col-num">mean(|SHAP|)</th>
                  <th scope="col" className="col-num">Hạng Perm</th>
                  <th scope="col" className="col-num">ΔAP_low (Perm)</th>
                  <th scope="col" className="col-num">Hạng R |log(OR)|</th>
                  <th scope="col">Odds Ratio mạnh nhất (R)</th>
                </tr>
              </thead>
              <tbody>
                {h6PerFeature.map((row) => {
                  const feat = String(row.feature)
                  const pInfo = permByFeature[feat]
                  return (
                    <tr key={feat}>
                      <th scope="row" className="text-xs">
                        {String(row.label ?? feat)}
                      </th>
                      <td className="tabular-nums font-semibold col-num">#{String(row.shap_rank)}</td>
                      <td className="tabular-nums col-num">{Number(row.mean_abs_shap ?? 0).toFixed(4)}</td>
                      <td className="tabular-nums col-num">
                        {pInfo?.perm_rank !== undefined ? `#${String(pInfo.perm_rank)}` : '—'}
                      </td>
                      <td className="tabular-nums col-num">
                        {pInfo?.importance_mean !== undefined ? Number(pInfo.importance_mean).toFixed(5) : '—'}
                      </td>
                      <td className="tabular-nums col-num">#{String(row.r_max_rank ?? '—')}</td>
                      <td className="font-mono text-xs tabular-nums">
                        {row.strongest_odds_ratio !== undefined ? Number(row.strongest_odds_ratio).toFixed(3) : '—'}
                        {row.strongest_r_term ? (
                          <span className="text-[var(--text-muted)]"> ({String(row.strongest_r_term)})</span>
                        ) : null}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}
