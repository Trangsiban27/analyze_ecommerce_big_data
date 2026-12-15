import type { EChartsOption } from 'echarts'
import { AlertTriangle, CheckCircle2 } from 'lucide-react'
import { useId, useMemo } from 'react'
import type { ShapContributionItem } from '../types/api'
import { EChartBox } from './EChartBox'

interface ShapExplanationPanelProps {
  riskScore: number | null | undefined
  rawRiskScore?: number | null | undefined
  threshold: number | null | undefined
  alert: boolean | null | undefined
  contributions: ShapContributionItem[]
  shapSpace?: string | null
  title?: string
}

export function ShapExplanationPanel({
  riskScore,
  rawRiskScore,
  threshold,
  alert,
  contributions,
  shapSpace,
  title = 'Yếu tố ảnh hưởng chính (SHAP)',
}: ShapExplanationPanelProps) {
  const tableCapId = useId()
  const shapSpaceLabel = shapSpace === 'log_odds'
    ? 'log-odds (raw margin, trước hiệu chỉnh)'
    : shapSpace === 'probability'
      ? 'xác suất đầu ra của mô hình'
      : 'chưa được khai báo'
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
        name: 'Mức tác động SHAP',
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
  }, [topContribs])

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="rounded-xl bg-[var(--bg-subtle)]/55 p-3.5">
          <div className="text-xs text-[var(--text-muted)]">Xác suất rủi ro</div>
          <div className="text-xl font-bold tabular-nums mt-0.5">
            {riskScore !== null && riskScore !== undefined ? `${(riskScore * 100).toFixed(1)}%` : '—'}
          </div>
          {rawRiskScore !== null &&
            rawRiskScore !== undefined &&
            riskScore !== null &&
            riskScore !== undefined &&
            Math.abs(rawRiskScore - riskScore) >= 0.005 && (
              <div className="text-xs text-[var(--text-muted)] tabular-nums">
                Trước hiệu chỉnh: {(rawRiskScore * 100).toFixed(1)}%
              </div>
            )}
        </div>
        <div className="rounded-xl bg-[var(--bg-subtle)]/55 p-3.5">
          <div className="text-xs text-[var(--text-muted)]">Ngưỡng rủi ro</div>
          <div className="text-xl font-bold tabular-nums mt-0.5">
            {threshold !== null && threshold !== undefined ? `${(threshold * 100).toFixed(1)}%` : '—'}
          </div>
        </div>
        <div className="rounded-xl bg-[var(--bg-subtle)]/55 p-3.5">
          <div className="text-xs text-[var(--text-muted)]">Đánh giá</div>
          <div className="mt-1.5">
            {alert === true ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2.5 py-0.5 text-xs font-semibold text-rose-700 dark:text-rose-300">
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Rủi ro cao</span>
              </span>
            ) : alert === false ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Dưới ngưỡng</span>
              </span>
            ) : (
              <span className="inline-flex items-center rounded-full bg-slate-500/10 px-2.5 py-0.5 text-xs font-semibold text-slate-600 dark:text-slate-300">
                Chưa xác định
              </span>
            )}
          </div>
        </div>
      </div>

      {topContribs.length > 0 && (
        <div className="space-y-3">
          <EChartBox
            variant="plain"
            title={title}
            caption={`Không gian SHAP: ${shapSpaceLabel} · Đỏ: tăng rủi ro · Xanh: giảm rủi ro`}
            option={chartOption}
            height={Math.max(260, topContribs.length * 28 + 70)}
          />

          <div tabIndex={0} role="region" aria-labelledby={tableCapId} className="table-wrapper">
            <table className="data-table">
              <caption id={tableCapId} className="visually-hidden">
                Chi tiết tác động SHAP
              </caption>
              <thead>
                <tr>
                  <th scope="col">Đặc trưng</th>
                  <th scope="col">Giá trị đầu vào</th>
                  <th scope="col" className="col-num">Tác động (SHAP)</th>
                  <th scope="col">Hướng ảnh hưởng</th>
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
                    <td className="tabular-nums font-semibold col-num">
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
        </div>
      )}
    </div>
  )
}
