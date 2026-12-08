import { useMutation } from '@tanstack/react-query'
import type { EChartsOption } from 'echarts'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Sparkles,
} from 'lucide-react'
import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { apiClient } from '../api/client'
import { PAYMENT_OPTIONS } from '../lib/labels'
import type { PredictRequest } from '../types/api'
import { EChartBox } from './EChartBox'

const CATEGORY_SUGGESTIONS = [
  'bed_bath_table',
  'health_beauty',
  'sports_leisure',
  'furniture_decor',
  'computers_accessories',
  'housewares',
  'watches_gifts',
  'telephony',
  'auto',
  'electronics',
  'office_furniture',
] as const

interface DemoPreset {
  id: 'default' | 'high_risk' | 'safe'
  label: string
  payload: PredictRequest
}

const DEMO_PRESETS: readonly DemoPreset[] = [
  {
    id: 'default',
    label: 'Đơn chuẩn (SP → RJ)',
    payload: {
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
    },
  },
  {
    id: 'high_risk',
    label: 'Rủi ro cao (Xa · Nhiều người bán)',
    payload: {
      item_count: 3,
      seller_count: 2,
      total_price: 320,
      total_freight: 68,
      max_distance_km: 1850,
      est_days: 24,
      same_state_flag: 0,
      customer_state: 'BA',
      seller_state: 'SP',
      category: 'office_furniture',
      main_payment_method: 'boleto',
      max_installments: 1,
    },
  },
  {
    id: 'safe',
    label: 'An toàn (Nội bang SP)',
    payload: {
      item_count: 1,
      seller_count: 1,
      total_price: 95,
      total_freight: 11,
      max_distance_km: 18,
      est_days: 6,
      same_state_flag: 1,
      customer_state: 'SP',
      seller_state: 'SP',
      category: 'health_beauty',
      main_payment_method: 'credit_card',
      max_installments: 2,
    },
  },
] as const

interface PredictionDemoWorkbenchProps {
  subtitle?: string
  showAnalyticsLink?: boolean
  showShapTableDefault?: boolean
}

export function PredictionDemoWorkbench({
  subtitle,
  showAnalyticsLink = false,
  showShapTableDefault = false,
}: PredictionDemoWorkbenchProps) {
  const uid = useId()
  const catListId = `${uid}-categories`
  const tableCapId = `${uid}-shap-cap`
  const headingId = `${uid}-heading`

  const [activePreset, setActivePreset] = useState<'default' | 'high_risk' | 'safe' | 'custom'>(
    'default',
  )
  const [form, setForm] = useState<PredictRequest>(() => ({ ...DEMO_PRESETS[0].payload }))
  const [showTable, setShowTable] = useState(showShapTableDefault)
  const didAutoRunRef = useRef(false)

  const predictMutation = useMutation({
    mutationFn: apiClient.predict,
  })
  const { mutate: triggerPredict } = predictMutation

  useEffect(() => {
    if (!didAutoRunRef.current) {
      didAutoRunRef.current = true
      triggerPredict(DEMO_PRESETS[0].payload)
    }
  }, [triggerPredict])

  const updateField = <K extends keyof PredictRequest>(key: K, value: PredictRequest[K]) => {
    setActivePreset('custom')
    setForm((f) => ({ ...f, [key]: value }))
  }

  const updateStates = (nextCustomer: string, nextSeller: string) => {
    setActivePreset('custom')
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

  const applyPreset = (preset: DemoPreset) => {
    setActivePreset(preset.id)
    const next = { ...preset.payload }
    setForm(next)
    triggerPredict(next)
  }

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    triggerPredict(form)
  }

  const result = predictMutation.data
  const topContribs = useMemo(
    () =>
      [...(result?.shap_contributions ?? [])]
        .sort((a, b) => Math.abs(b.shap_value) - Math.abs(a.shap_value))
        .slice(0, 10),
    [result?.shap_contributions],
  )

  const shapChartOption = useMemo<EChartsOption>(() => {
    const ordered = [...topContribs].reverse()
    return {
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' } },
      grid: { left: 8, right: 20, top: 14, bottom: 38, containLabel: true },
      xAxis: {
        type: 'value',
        name: 'Mức tác động SHAP',
        nameLocation: 'middle',
        nameGap: 22,
        splitNumber: 3,
        axisLabel: { hideOverlap: true },
      },
      yAxis: {
        type: 'category',
        data: ordered.map(
          (item) =>
            `${item.label ?? item.feature}${
              item.display_value !== undefined && item.display_value !== null
                ? ` = ${String(item.display_value)}`
                : ''
            }`,
        ),
        axisLabel: { width: 115, overflow: 'truncate' },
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

  const riskScore = result?.risk_score ?? null
  const threshold = result?.threshold ?? null
  const isAlert = Boolean(result?.alert)
  const scaleMax = useMemo(() => {
    const peak = Math.max(riskScore ?? 0, threshold ?? 0.16)
    return Math.min(1, Math.max(0.5, Math.ceil((peak + 0.1) * 10) / 10))
  }, [riskScore, threshold])

  const barWidthPct =
    riskScore !== null ? Math.min(100, Math.max(2, (riskScore / scaleMax) * 100)) : 0
  const thresholdMarkerPct =
    threshold !== null ? Math.min(98, Math.max(2, (threshold / scaleMax) * 100)) : null

  return (
    <article
      aria-labelledby={headingId}
      className="hero-workbench-shell surface-card p-4 sm:p-5 space-y-5"
    >
      <header className="flex flex-wrap items-start justify-between gap-3 pb-3 border-b border-[var(--border-color)]">
        <div className="space-y-1.5 min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--accent)] px-2.5 py-0.5 text-xs font-semibold text-[var(--accent-text)]">
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Trước khi giao</span>
            </span>
            {showAnalyticsLink && (
              <Link
                to="/analytics"
                className="text-xs font-medium text-[var(--accent)] hover:underline"
              >
                Chi tiết mô hình →
              </Link>
            )}
          </div>
          <h2 id={headingId} className="text-lg sm:text-xl font-bold m-0">
            Dự đoán rủi ro đánh giá thấp (1–2★)
          </h2>
          {subtitle && (
            <p className="text-xs text-[var(--text-muted)] m-0">{subtitle}</p>
          )}
        </div>

        <div className="space-y-1">
          <div className="text-xs font-medium text-[var(--text-muted)]">Mẫu thử:</div>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Mẫu đơn hàng thử nhanh">
            {DEMO_PRESETS.map((preset) => {
              const selected = activePreset === preset.id
              return (
                <button
                  key={preset.id}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => applyPreset(preset)}
                  className="preset-pill inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium min-h-[44px] cursor-pointer"
                >
                  {selected && <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />}
                  <span>{preset.label}</span>
                </button>
              )
            })}
          </div>
        </div>
      </header>

      <div className="hero-workbench">
        {/* Cột trái: Form thông số gọn */}
        <form
          onSubmit={handleSubmit}
          aria-label="Nhập thông số đơn hàng dự đoán"
          className="rounded-xl bg-[var(--bg-subtle)]/55 p-4 space-y-3 min-w-0"
        >
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold m-0">Thông số đơn hàng</h3>
            <span className="text-xs font-medium text-[var(--text-muted)]">
              {form.same_state_flag === 1 ? 'Giao nội bang' : 'Giao liên bang'} (
              {form.seller_state || '—'} → {form.customer_state || '—'})
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="flex flex-col gap-1">
              <label htmlFor={`${uid}-dist`} className="text-xs font-medium text-[var(--text-muted)]">
                Khoảng cách (km)
              </label>
              <input
                id={`${uid}-dist`}
                name="max_distance_km"
                type="number"
                min={0}
                max={6000}
                step="any"
                required
                value={form.max_distance_km}
                onChange={(e) => updateField('max_distance_km', Number(e.target.value))}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px] tabular-nums"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor={`${uid}-est`} className="text-xs font-medium text-[var(--text-muted)]">
                Số ngày dự kiến
              </label>
              <input
                id={`${uid}-est`}
                name="est_days"
                type="number"
                min={1}
                max={120}
                step="any"
                required
                value={form.est_days}
                onChange={(e) => updateField('est_days', Number(e.target.value))}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px] tabular-nums"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor={`${uid}-items`} className="text-xs font-medium text-[var(--text-muted)]">
                Số mặt hàng
              </label>
              <input
                id={`${uid}-items`}
                name="item_count"
                type="number"
                min={1}
                max={50}
                required
                value={form.item_count}
                onChange={(e) => updateField('item_count', Number(e.target.value))}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px] tabular-nums"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor={`${uid}-sellers`} className="text-xs font-medium text-[var(--text-muted)]">
                Số người bán
              </label>
              <input
                id={`${uid}-sellers`}
                name="seller_count"
                type="number"
                min={1}
                max={20}
                required
                value={form.seller_count}
                onChange={(e) => updateField('seller_count', Number(e.target.value))}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px] tabular-nums"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor={`${uid}-price`} className="text-xs font-medium text-[var(--text-muted)]">
                Tiền hàng (BRL)
              </label>
              <input
                id={`${uid}-price`}
                name="total_price"
                type="number"
                min={0}
                step="any"
                required
                value={form.total_price}
                onChange={(e) => updateField('total_price', Number(e.target.value))}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px] tabular-nums"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor={`${uid}-freight`} className="text-xs font-medium text-[var(--text-muted)]">
                Phí vận chuyển (BRL)
              </label>
              <input
                id={`${uid}-freight`}
                name="total_freight"
                type="number"
                min={0}
                step="any"
                required
                value={form.total_freight}
                onChange={(e) => updateField('total_freight', Number(e.target.value))}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px] tabular-nums"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor={`${uid}-cstate`} className="text-xs font-medium text-[var(--text-muted)]">
                Bang người mua
              </label>
              <input
                id={`${uid}-cstate`}
                name="customer_state"
                type="text"
                minLength={2}
                maxLength={2}
                required
                autoCorrect="off"
                spellCheck={false}
                value={form.customer_state}
                onChange={(e) => updateStates(e.target.value, form.seller_state)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px] uppercase font-mono"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor={`${uid}-sstate`} className="text-xs font-medium text-[var(--text-muted)]">
                Bang người bán
              </label>
              <input
                id={`${uid}-sstate`}
                name="seller_state"
                type="text"
                minLength={2}
                maxLength={2}
                required
                autoCorrect="off"
                spellCheck={false}
                value={form.seller_state}
                onChange={(e) => updateStates(form.customer_state, e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px] uppercase font-mono"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor={`${uid}-pay`} className="text-xs font-medium text-[var(--text-muted)]">
                Thanh toán chính
              </label>
              <select
                id={`${uid}-pay`}
                name="main_payment_method"
                value={form.main_payment_method}
                onChange={(e) => updateField('main_payment_method', e.target.value)}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px]"
              >
                {PAYMENT_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor={`${uid}-inst`} className="text-xs font-medium text-[var(--text-muted)]">
                Số kỳ trả góp
              </label>
              <input
                id={`${uid}-inst`}
                name="max_installments"
                type="number"
                min={1}
                max={24}
                required
                value={form.max_installments}
                onChange={(e) => updateField('max_installments', Number(e.target.value))}
                className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px] tabular-nums"
              />
            </div>
          </div>

          <div className="flex flex-col gap-1">
            <label htmlFor={`${uid}-cat`} className="text-xs font-medium text-[var(--text-muted)]">
              Danh mục sản phẩm chính
            </label>
            <input
              id={`${uid}-cat`}
              name="category"
              list={catListId}
              type="text"
              required
              autoCorrect="off"
              spellCheck={false}
              value={form.category}
              onChange={(e) => updateField('category', e.target.value)}
              className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-2 text-sm min-h-[44px]"
            />
            <datalist id={catListId}>
              {CATEGORY_SUGGESTIONS.map((c) => (
                <option key={c} value={c} />
              ))}
            </datalist>
          </div>

          <button
            type="submit"
            disabled={predictMutation.isPending}
            className="w-full rounded-lg bg-[var(--accent)] px-4 py-2.5 text-sm font-semibold text-[var(--accent-text)] min-h-[44px] cursor-pointer border-0"
          >
            {predictMutation.isPending ? 'Đang dự đoán…' : 'Dự đoán rủi ro'}
          </button>
        </form>

        <div aria-live="polite" className="space-y-4 min-w-0">
          {predictMutation.isError && (
            <div
              role="alert"
              className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-700 dark:text-rose-300"
            >
              {predictMutation.error instanceof Error
                ? predictMutation.error.message
                : 'Không thể kết nối dịch vụ dự đoán.'}
            </div>
          )}

          {predictMutation.isPending && !result && (
            <div role="status" className="rounded-xl bg-[var(--bg-subtle)]/55 p-5 text-sm text-[var(--text-muted)]">
              Đang tính mức độ rủi ro…
            </div>
          )}

          {result && !result.model_loaded && (
            <div role="status" className="rounded-xl bg-[var(--bg-subtle)]/55 p-4 text-xs text-[var(--text-muted)]">
              {result.message}
            </div>
          )}

          {result && result.model_loaded && (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="rounded-xl bg-[var(--bg-subtle)]/55 p-3.5">
                  <div className="text-xs text-[var(--text-muted)]">Xác suất rủi ro</div>
                  <div className="text-2xl font-bold tabular-nums mt-0.5">
                    {riskScore !== null ? `${(riskScore * 100).toFixed(1)}%` : '—'}
                  </div>
                </div>

                <div className="rounded-xl bg-[var(--bg-subtle)]/55 p-3.5">
                  <div className="text-xs text-[var(--text-muted)]">Ngưỡng rủi ro</div>
                  <div className="text-2xl font-bold tabular-nums mt-0.5">
                    {threshold !== null ? `${(threshold * 100).toFixed(1)}%` : '—'}
                  </div>
                </div>

                <div className="rounded-xl bg-[var(--bg-subtle)]/55 p-3.5">
                  <div className="text-xs text-[var(--text-muted)]">Đánh giá</div>
                  <div className="mt-1.5">
                    {isAlert ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2.5 py-0.5 text-xs font-semibold text-rose-700 dark:text-rose-300">
                        <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        <span>Rủi ro cao</span>
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
                        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        <span>Dưới ngưỡng</span>
                      </span>
                    )}
                  </div>
                </div>
              </div>

              {riskScore !== null && (
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-muted)]">
                    <span>Thang rủi ro (0–{Math.round(scaleMax * 100)}%)</span>
                    {threshold !== null && (
                      <span className="tabular-nums font-medium">
                        {riskScore >= threshold ? 'Cao hơn' : 'Thấp hơn'} ngưỡng{' '}
                        {Math.abs((riskScore - threshold) * 100).toFixed(1)}%
                      </span>
                    )}
                  </div>
                  <div className="relative h-3 rounded-full bg-[var(--bg-subtle)] border border-[var(--border-color)] overflow-hidden">
                    <div
                      className={`h-full transition-all duration-300 ${
                        isAlert ? 'bg-rose-500' : 'bg-emerald-500'
                      }`}
                      style={{ width: `${barWidthPct}%` }}
                    />
                    {thresholdMarkerPct !== null && (
                      <div
                        title={`Ngưỡng rủi ro ${(threshold! * 100).toFixed(1)}%`}
                        className="absolute inset-y-0 w-0.5 bg-[var(--text-primary)]"
                        style={{ left: `${thresholdMarkerPct}%` }}
                      />
                    )}
                  </div>
                </div>
              )}

              {topContribs.length > 0 && (
                <div className="space-y-3">
                  <EChartBox
                    variant="plain"
                    title="Yếu tố ảnh hưởng chính (SHAP)"
                    caption="Đỏ: tăng rủi ro · Xanh: giảm rủi ro"
                    option={shapChartOption}
                    height={Math.max(250, topContribs.length * 26 + 56)}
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
                          Bảng đóng góp SHAP cho đơn hàng dự đoán thử
                        </caption>
                        <thead>
                          <tr>
                            <th scope="col">Đặc trưng</th>
                            <th scope="col">Giá trị đầu vào</th>
                            <th scope="col">Tác động (SHAP)</th>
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
                              <td className="tabular-nums font-semibold">
                                {item.shap_value >= 0
                                  ? `+${item.shap_value.toFixed(4)}`
                                  : item.shap_value.toFixed(4)}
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
            </>
          )}
        </div>
      </div>
    </article>
  )
}
