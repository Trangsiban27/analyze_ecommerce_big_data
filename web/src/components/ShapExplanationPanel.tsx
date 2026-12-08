import type { EChartsOption } from 'echarts'
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronUp } from 'lucide-react'
import { useId, useMemo, useState } from 'react'
import type { ShapContributionItem } from '../types/api'
import { EChartBox } from './EChartBox'

interface ShapExplanationPanelProps {
  riskScore: number | null | undefined
  rawRiskScore?: number | null | undefined
  threshold: number | null | undefined
  alert: boolean | null | undefined
  contributions: ShapContributionItem[]
  title?: string
}

export function ShapExplanationPanel({
  riskScore,
  rawRiskScore,
  threshold,
  alert,
  contributions,
  title = 'Yếu tố ảnh hưởng chính (SHAP)',
}: ShapExplanationPanelProps) {
  const tableCapId = useId()
  const [showTable, setShowTable] = useState(false)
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
            {alert ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2.5 py-0.5 text-xs font-semibold text-rose-700 dark:text-rose-300">
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Rủi ro cao</span>
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Dưới ngưỡng</span>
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
            caption="Đỏ: tăng rủi ro · Xanh: giảm rủi ro"
            option={chartOption}
            height={Math.max(260, topContribs.length * 28 + 70)}
          />

          <div className="flex items-center justify-end">
            <button
              type="button"
              aria-expanded={showTable}
              onClick={() => setShowTable((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium min-h-[36px] cursor-pointer hover:bg-[var(--bg-subtle)]"
            >
              {showTable ? (
                <>
                  <ChevronUp className="h-4 w-4" aria-hidden="true" />
                  <span>Ẩn bảng số liệu</span>
                </>
              ) : (
                <>
                  <ChevronDown className="h-4 w-4" aria-hidden="true" />
                  <span>Xem bảng số liệu ({topContribs.length})</span>
                </>
              )}
            </button>
          </div>

          {showTable && (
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
          )}
        </div>
      )}
    </div>
  )
}
