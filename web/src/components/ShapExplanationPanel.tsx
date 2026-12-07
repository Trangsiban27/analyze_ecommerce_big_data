import type { EChartsOption } from 'echarts'
import { AlertTriangle, CheckCircle2 } from 'lucide-react'
import { useId, useMemo } from 'react'
import { EChartBox } from './EChartBox'
import { formatNumber } from '../lib/format'
import type { ShapContributionItem } from '../types/api'

interface ShapExplanationPanelProps {
  riskScore: number | null | undefined
  rawRiskScore?: number | null | undefined
  threshold: number | null | undefined
  alert: boolean | null | undefined
  modelId?: string | null
  modelFamily?: string | null
  brierScore?: number | null
  calibrationNote?: string | null
  baseValue?: number | null
  shapSpace?: string | null
  contributions: ShapContributionItem[]
  title?: string
}

export function ShapExplanationPanel({
  riskScore,
  rawRiskScore,
  threshold,
  alert,
  modelId,
  modelFamily,
  brierScore,
  calibrationNote,
  baseValue,
  shapSpace,
  contributions,
  title = 'Đóng góp SHAP theo từng đặc trưng (cục bộ)',
}: ShapExplanationPanelProps) {
  const tableCapId = useId()
  const topContribs = useMemo(
    () => [...contributions].sort((a, b) => Math.abs(b.shap_value) - Math.abs(a.shap_value)).slice(0, 12),
    [contributions],
  )

  const chartOption = useMemo<EChartsOption>(() => {
    const ordered = [...topContribs].reverse()
    return {
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' } },
      grid: { left: 16, right: 28, top: 18, bottom: 42, containLabel: true },
      xAxis: {
        type: 'value',
        name: shapSpace === 'log_odds' ? 'SHAP (log-odds)' : 'SHAP',
        nameLocation: 'middle',
        nameGap: 24,
      },
      yAxis: {
        type: 'category',
        data: ordered.map(
          (item) =>
            `${item.label ?? item.feature}${item.display_value !== undefined && item.display_value !== null ? ` = ${String(item.display_value)}` : ''}`,
        ),
        axisLabel: { width: 220, overflow: 'truncate' },
      },
      series: [
        {
          name: 'SHAP',
          type: 'bar',
          data: ordered.map((item) => ({
            value: Number(item.shap_value ?? 0),
            itemStyle: {
              color: Number(item.shap_value ?? 0) >= 0 ? '#e11d48' : '#0f766e',
              borderRadius: Number(item.shap_value ?? 0) >= 0 ? [0, 4, 4, 0] : [4, 0, 0, 4],
            },
          })),
        },
      ],
    }
  }, [topContribs, shapSpace])

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
        <div className="surface-card p-3">
          <div className="text-xs text-[var(--text-muted)]">Điểm rủi ro 1–2 sao</div>
          <div className="text-xl font-bold tabular-nums">
            {riskScore !== null && riskScore !== undefined ? `${(riskScore * 100).toFixed(1)}%` : '—'}
          </div>
          {rawRiskScore !== null &&
            rawRiskScore !== undefined &&
            riskScore !== null &&
            riskScore !== undefined &&
            Math.abs(rawRiskScore - riskScore) >= 0.005 && (
              <div className="text-[11px] text-[var(--text-muted)] tabular-nums">
                Điểm thô: {(rawRiskScore * 100).toFixed(1)}%
              </div>
            )}
        </div>
        <div className="surface-card p-3">
          <div className="text-xs text-[var(--text-muted)]">Ngưỡng cảnh báo θ</div>
          <div className="text-xl font-bold tabular-nums">
            {threshold !== null && threshold !== undefined ? `${(threshold * 100).toFixed(1)}%` : '—'}
          </div>
        </div>
        <div className="surface-card p-3">
          <div className="text-xs text-[var(--text-muted)]">Quyết định cảnh báo</div>
          <div className="mt-1">
            {alert ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2.5 py-0.5 text-xs font-semibold text-rose-700 dark:text-rose-300">
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Cảnh báo rủi ro cao</span>
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Dưới ngưỡng cảnh báo</span>
              </span>
            )}
          </div>
        </div>
        <div className="surface-card p-3">
          <div className="text-xs text-[var(--text-muted)]">Mô hình & Brier test</div>
          <div className="text-xs font-mono mt-1 truncate">{modelId ?? modelFamily ?? '—'}</div>
          <div className="text-xs text-[var(--text-muted)] tabular-nums">
            Brier: {brierScore !== null && brierScore !== undefined ? formatNumber(brierScore, 4) : '—'}
          </div>
        </div>
      </div>

      {calibrationNote && (
        <p className="text-xs text-[var(--text-muted)] m-0">
          {calibrationNote}
          {baseValue !== null && baseValue !== undefined
            ? ` · Giá trị nền φ₀ (${shapSpace ?? 'score'}): ${baseValue.toFixed(4)}.`
            : ''}
        </p>
      )}

      {topContribs.length > 0 && (
        <>
          <EChartBox
            title={title}
            caption="Thanh đỏ đẩy điểm rủi ro đánh giá 1–2 sao tăng lên; thanh xanh kéo giảm rủi ro (đã gộp one-hot về biến gốc)."
            option={chartOption}
            height={Math.max(260, topContribs.length * 28 + 70)}
          />

          <div tabIndex={0} role="region" aria-labelledby={tableCapId} className="table-wrapper">
            <table className="data-table">
              <caption id={tableCapId} className="visually-hidden">
                Bảng giá trị đóng góp SHAP cho từng đặc trưng của đơn hàng
              </caption>
              <thead>
                <tr>
                  <th scope="col">Đặc trưng</th>
                  <th scope="col">Giá trị đầu vào</th>
                  <th scope="col">SHAP ({shapSpace ?? 'value'})</th>
                  <th scope="col">Tác động</th>
                </tr>
              </thead>
              <tbody>
                {topContribs.map((item) => (
                  <tr key={item.feature}>
                    <th scope="row" className="text-xs">
                      {item.label ?? item.feature}
                    </th>
                    <td className="font-mono text-xs">
                      {item.display_value !== undefined && item.display_value !== null
                        ? String(item.display_value)
                        : '—'}
                    </td>
                    <td className="tabular-nums font-semibold">
                      {item.shap_value >= 0 ? `+${item.shap_value.toFixed(4)}` : item.shap_value.toFixed(4)}
                    </td>
                    <td className="text-xs">
                      {item.shap_value >= 0 ? 'Tăng rủi ro' : 'Giảm rủi ro'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
