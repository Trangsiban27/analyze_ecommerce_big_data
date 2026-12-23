import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ExternalLink, X } from 'lucide-react'
import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import {
  commerceApi,
  type CommerceOrder,
  type CommerceRisk,
} from '../api/commerce'
import {
  DEFAULT_RISK_THRESHOLD,
  ORDER_EVENT_LABELS,
  PAYMENT_STATUS_LABELS,
  RISK_REASONS,
  RISK_STATUS_LABELS,
  defaultExpiryInputValue,
  formatRiskPercent,
  getEffectiveThreshold,
  getRiskTier,
  shortId,
} from '../lib/commerceOrders'
import { formatBRLMinor, formatDateTime } from '../lib/format'
import { commerceOrderStatusLabels } from '../lib/labels'
import { CommerceError, LoadingList } from './CommerceList'
import { Badge } from './ui/Badge'
import { Button } from './ui/Button'
import { Input } from './ui/Input'

export type OrderDrawerTab = 'overview' | 'risk' | 'assignment' | 'timeline'

function orderStatusTone(status: CommerceOrder['status']) {
  if (status === 'DELIVERED') return 'success' as const
  if (status === 'CANCELLED' || status === 'PAYMENT_FAILED' || status === 'CANCELLATION_PENDING') {
    return 'error' as const
  }
  if (status === 'SHIPPED') return 'warning' as const
  return 'accent' as const
}

function RiskMeterSummary({ assessment }: { assessment: CommerceRisk }) {
  const tier = getRiskTier(assessment)
  const threshold = getEffectiveThreshold(assessment)
  const score = assessment.calibrated_score
  const pct = score !== null && score !== undefined ? Math.max(4, Math.min(100, Math.round(score * 100))) : 0

  const cardTone =
    tier === 'high'
      ? 'border-[var(--error-border)] bg-[var(--error-bg)]/60'
      : tier === 'medium'
        ? 'border-[var(--warning-border)] bg-[var(--warning-bg)]/60'
        : tier === 'low'
          ? 'border-[var(--success-border)] bg-[var(--success-bg)]/60'
          : 'border-[var(--border-color)] bg-[var(--bg-subtle)]'

  const barTone =
    tier === 'high'
      ? 'bg-[var(--error)]'
      : tier === 'medium'
        ? 'bg-[var(--warning)]'
        : 'bg-[var(--success)]'

  return (
    <div className={`flex flex-col gap-2.5 rounded-xl border p-3.5 ${cardTone}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-0.5">
          <div className="text-xs font-bold text-[var(--text-primary)]">
            Xác suất đánh giá 1–2★ (Scenario A)
          </div>
          <div className="text-[11px] text-[var(--text-muted)]">
            {RISK_STATUS_LABELS[assessment.status]}
            {assessment.input_kind === 'SIMULATED_INPUT' ? ' · Dữ liệu mô phỏng' : ''}
            {assessment.input_kind === 'UNKNOWN' ? ' · Nguồn chưa xác định' : ''}
          </div>
        </div>
        {assessment.evidence === 'TECHNICAL_FIXTURE' ? (
          <Badge tone="warning">Fixture kỹ thuật</Badge>
        ) : assessment.evidence === 'EVALUATED_V6' ? (
          <Badge tone="success">Evaluated V6</Badge>
        ) : (
          <Badge tone="neutral">Chưa nghiệm thu</Badge>
        )}
      </div>

      {score !== null && score !== undefined ? (
        <>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-extrabold tabular-nums">
              {formatRiskPercent(score)}
            </span>
            <span className="text-xs text-[var(--text-muted)] tabular-nums">
              / Ngưỡng cảnh báo {formatRiskPercent(threshold)}
            </span>
          </div>
          <div className="relative h-2 w-full overflow-hidden rounded-full bg-[var(--bg-surface)]/80 border border-[var(--border-color)]">
            <div className={`h-full rounded-full ${barTone}`} style={{ width: `${pct}%` }} />
          </div>
        </>
      ) : (
        <p className="m-0 text-sm font-medium text-[var(--text-primary)]">
          {assessment.reason_code
            ? (RISK_REASONS[assessment.reason_code] ?? 'Chưa có kết quả chấm điểm.')
            : 'Chưa có điểm xác suất cho đơn hàng này.'}
        </p>
      )}
    </div>
  )
}

export function OrderDetailDrawer({
  orderSummary,
  initialTab,
  onClose,
  onChanged,
}: {
  orderSummary: CommerceOrder | null
  initialTab: OrderDrawerTab
  onClose: () => void
  onChanged: (message: string) => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const [activeTab, setActiveTab] = useState<OrderDrawerTab>(initialTab)
  const [staffId, setStaffId] = useState('')
  const [expiresAt, setExpiresAt] = useState(() => defaultExpiryInputValue())
  const [reason, setReason] = useState('')
  const [assignMessage, setAssignMessage] = useState<string | null>(null)
  const client = useQueryClient()

  const orderId = orderSummary?.order_id ?? ''

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (orderSummary && !dlg.open) dlg.showModal()
    if (!orderSummary && dlg.open) dlg.close()
  }, [orderSummary])

  const detailQuery = useQuery({
    queryKey: ['commerce-admin-order', orderId],
    queryFn: () => commerceApi.adminOrder(orderId),
    enabled: Boolean(orderId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status && ['PENDING_RESERVATION', 'PENDING_PAYMENT', 'CANCELLATION_PENDING'].includes(status)
        ? 1500
        : false
    },
  })

  const riskQuery = useQuery({
    queryKey: ['commerce-order-risk', orderId],
    queryFn: () => commerceApi.adminOrderRisk(orderId),
    enabled: Boolean(orderId),
    refetchInterval: ({ state }) =>
      state.data?.status === 'PENDING' || state.data?.next_retry_at ? 1500 : false,
  })

  const eventsQuery = useQuery({
    queryKey: ['commerce-admin-order-events', orderId],
    queryFn: () => commerceApi.adminOrderEvents(orderId),
    enabled: Boolean(orderId) && activeTab === 'timeline',
  })

  const auditQuery = useQuery({
    queryKey: ['commerce-admin-order-audit', orderId],
    queryFn: () => commerceApi.adminOrderAudit(orderId),
    enabled: Boolean(orderId) && activeTab === 'timeline',
  })

  const invalidateOrderQueries = async (targetId: string) => {
    await Promise.all([
      client.invalidateQueries({ queryKey: ['commerce-admin-orders'] }),
      client.invalidateQueries({ queryKey: ['commerce-admin-order', targetId] }),
      client.invalidateQueries({ queryKey: ['commerce-order-risk', targetId] }),
      client.invalidateQueries({ queryKey: ['commerce-admin-order-events', targetId] }),
      client.invalidateQueries({ queryKey: ['commerce-admin-order-audit', targetId] }),
    ])
  }

  const transition = useMutation({
    mutationFn: (action: 'ship' | 'deliver' | 'cancel') =>
      commerceApi.fulfillment(orderId, action),
    onSuccess: async (updated, action) => {
      client.setQueryData(['commerce-admin-order', orderId], updated)
      await invalidateOrderQueries(orderId)
      const label =
        action === 'ship'
          ? 'Đã bàn giao vận chuyển'
          : action === 'deliver'
            ? 'Đã xác nhận giao thành công'
            : 'Đã hủy và hoàn tiền'
      onChanged(`${label} cho đơn ${shortId(orderId)}.`)
    },
  })

  const assignmentMutation = useMutation({
    mutationFn: (payload: {
      action: 'assign' | 'revoke'
      staff_id?: string
      expires_at?: string
      reason: string
    }) => commerceApi.changeOrderAssignment(orderId, payload),
    onSuccess: async (_res, vars) => {
      setAssignMessage(
        vars.action === 'assign'
          ? `Đã phân công nhân viên ${vars.staff_id}.`
          : 'Đã thu hồi phân công giao hàng.',
      )
      setReason('')
      await invalidateOrderQueries(orderId)
      onChanged(
        vars.action === 'assign'
          ? `Đã phân công giao hàng cho đơn ${shortId(orderId)}.`
          : `Đã thu hồi phân công của đơn ${shortId(orderId)}.`,
      )
    },
  })

  const order = detailQuery.data ?? orderSummary
  const detail = detailQuery.data
  const activeAssignment =
    detail?.fulfillment_assignment && !detail.fulfillment_assignment.revoked_at
      ? detail.fulfillment_assignment
      : null

  const handleAssignSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setAssignMessage(null)
    const submitter = (e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null
    const trimmedReason = reason.trim()
    if (trimmedReason.length < 8) return
    if (submitter?.value === 'revoke') {
      assignmentMutation.mutate({ action: 'revoke', reason: trimmedReason })
      return
    }
    const parsed = new Date(expiresAt)
    if (Number.isNaN(parsed.getTime())) return
    assignmentMutation.mutate({
      action: 'assign',
      staff_id: staffId.trim(),
      expires_at: parsed.toISOString(),
      reason: trimmedReason,
    })
  }

  const tabs: Array<{ key: OrderDrawerTab; label: string }> = [
    { key: 'overview', label: 'Tổng quan' },
    { key: 'risk', label: 'Rủi ro & SHAP' },
    { key: 'assignment', label: 'Phân công NV' },
    { key: 'timeline', label: 'Timeline' },
  ]

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      className="sc-drawer sc-drawer-wide"
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current) onClose()
      }}
    >
      {order ? (
        <div className="flex h-full flex-col">
          {/* Header */}
          <div className="flex items-start justify-between gap-3 border-b border-[var(--border-color)] px-5 py-4">
            <div className="min-w-0 flex flex-col gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-xs text-[var(--text-muted)]" title={order.order_id}>
                  {shortId(order.order_id, 10, 6)}
                </span>
                <Badge tone={orderStatusTone(order.status)}>
                  {commerceOrderStatusLabels[order.status]}
                </Badge>
              </div>
              <h2 id={titleId} className="m-0 text-base font-bold truncate">
                {detail?.address.recipient_name
                  ? `${detail.address.recipient_name}${detail.address.state ? ` · ${detail.address.state}` : ''}`
                  : `Khách ${shortId(order.customer_id, 8, 4)}`}
              </h2>
              <Link
                to={`/commerce-orders/${order.order_id}`}
                onClick={onClose}
                className="inline-flex items-center gap-1 text-xs font-semibold text-[var(--accent)] no-underline hover:underline"
              >
                <span>Mở trang chi tiết đầy đủ</span>
                <ExternalLink className="h-3 w-3" aria-hidden="true" />
              </Link>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Đóng ngăn kéo chi tiết đơn"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[var(--border-color)] bg-transparent text-[var(--text-primary)] cursor-pointer hover:bg-[var(--bg-subtle)]"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          {/* Tabs */}
          <div
            role="tablist"
            aria-label="Chi tiết đơn hàng"
            className="sc-status-tablist border-b border-[var(--border-color)] shrink-0"
          >
            {tabs.map((tab) => (
              <button
                key={tab.key}
                type="button"
                role="tab"
                aria-selected={activeTab === tab.key}
                className="sc-status-tab"
                onClick={() => setActiveTab(tab.key)}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {/* Body */}
          <div className="flex-1 overflow-y-auto px-5 py-4 flex flex-col gap-4">
            {transition.isError ? <CommerceError error={transition.error} /> : null}

            {activeTab === 'overview' && (
              <div className="flex flex-col gap-4">
                {detailQuery.isPending ? (
                  <LoadingList />
                ) : detailQuery.isError ? (
                  <CommerceError error={detailQuery.error} retry={() => detailQuery.refetch()} />
                ) : detail ? (
                  <>
                    <div className="grid grid-cols-2 gap-2.5">
                      <div className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 p-3">
                        <div className="text-[11px] font-semibold text-[var(--text-muted)]">Tổng tiền</div>
                        <div className="mt-0.5 text-lg font-bold tabular-nums">
                          {formatBRLMinor(detail.total_minor)}
                        </div>
                        <div className="text-[11px] text-[var(--text-muted)]">
                          {PAYMENT_STATUS_LABELS[detail.payment_status]}
                        </div>
                      </div>
                      <div className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 p-3">
                        <div className="text-[11px] font-semibold text-[var(--text-muted)]">Dự kiến giao</div>
                        <div className="mt-0.5 text-sm font-bold tabular-nums">
                          {formatDateTime(detail.estimated_delivery_at)}
                        </div>
                        <div className="text-[11px] text-[var(--text-muted)]">
                          Đặt {formatDateTime(detail.created_at)}
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-col gap-2 rounded-lg border border-[var(--border-color)] p-3.5">
                      <h3 className="m-0 text-xs font-bold uppercase tracking-wide text-[var(--text-muted)]">
                        Địa chỉ giao hàng
                      </h3>
                      <p className="m-0 text-sm font-semibold">{detail.address.label}</p>
                      <p className="m-0 text-xs leading-relaxed text-[var(--text-muted)]">
                        {detail.address.street} {detail.address.number} · {detail.address.city} –{' '}
                        {detail.address.state} · CEP {detail.address.zip_code}
                      </p>
                      {(detail.address.recipient_name || detail.address.recipient_phone) && (
                        <p className="m-0 text-xs text-[var(--text-primary)]">
                          {detail.address.recipient_name}
                          {detail.address.recipient_phone ? ` · ${detail.address.recipient_phone}` : ''}
                        </p>
                      )}
                      {detail.address.delivery_instructions ? (
                        <p className="m-0 text-xs text-[var(--text-muted)]">
                          Chỉ dẫn: {detail.address.delivery_instructions}
                        </p>
                      ) : null}
                      <p className="m-0 border-t border-[var(--border-color)] pt-2 font-mono text-[11px] text-[var(--text-muted)] break-all">
                        customer_id: {detail.customer_id}
                      </p>
                    </div>

                    <div className="flex flex-col gap-2.5 rounded-lg border border-[var(--border-color)] p-3.5">
                      <h3 className="m-0 text-xs font-bold uppercase tracking-wide text-[var(--text-muted)]">
                        Sản phẩm trong đơn ({detail.items.length})
                      </h3>
                      <ul className="m-0 list-none p-0 divide-y divide-[var(--border-color)]">
                        {detail.items.map((line) => (
                          <li key={line.sku} className="flex items-start justify-between gap-3 py-2 first:pt-0 last:pb-0">
                            <div className="min-w-0">
                              <div className="text-xs font-semibold text-[var(--text-primary)]">{line.name}</div>
                              <div className="font-mono text-[11px] text-[var(--text-muted)]">
                                {shortId(line.sku, 8, 6)} · SL {line.qty}
                              </div>
                            </div>
                            <div className="text-right text-xs font-semibold tabular-nums whitespace-nowrap">
                              {formatBRLMinor(line.price_minor * line.qty)}
                            </div>
                          </li>
                        ))}
                      </ul>
                      <dl className="m-0 flex flex-col gap-1 border-t border-[var(--border-color)] pt-2 text-xs">
                        <div className="flex justify-between">
                          <dt className="text-[var(--text-muted)]">Tiền hàng</dt>
                          <dd className="m-0 tabular-nums">{formatBRLMinor(detail.items_total_minor)}</dd>
                        </div>
                        <div className="flex justify-between">
                          <dt className="text-[var(--text-muted)]">Phí vận chuyển</dt>
                          <dd className="m-0 tabular-nums">{formatBRLMinor(detail.shipping_minor)}</dd>
                        </div>
                        <div className="flex justify-between pt-1 text-sm font-bold">
                          <dt>Tổng cộng</dt>
                          <dd className="m-0 tabular-nums">{formatBRLMinor(detail.total_minor)}</dd>
                        </div>
                      </dl>
                    </div>

                    {detail.failure_reason ? (
                      <div className="rounded-lg border border-[var(--error-border)] bg-[var(--error-bg)] p-3 text-xs text-[var(--error-fg)]">
                        Lý do lỗi: {detail.failure_reason}
                      </div>
                    ) : null}

                    {detail.review ? (
                      <div className="flex flex-col gap-1 rounded-lg border border-[var(--border-color)] p-3.5">
                        <div className="text-xs font-bold">Đánh giá của khách: {detail.review.score}/5</div>
                        <p className="m-0 text-xs text-[var(--text-muted)]">
                          {detail.review.comment || 'Khách không để lại bình luận.'}
                        </p>
                      </div>
                    ) : null}
                  </>
                ) : null}
              </div>
            )}

            {activeTab === 'risk' && (
              <div className="flex flex-col gap-4">
                {riskQuery.isPending ? (
                  <LoadingList />
                ) : riskQuery.isError ? (
                  <CommerceError error={riskQuery.error} retry={() => riskQuery.refetch()} />
                ) : riskQuery.data ? (
                  <>
                    <RiskMeterSummary assessment={riskQuery.data} />

                    {riskQuery.data.evidence === 'TECHNICAL_FIXTURE' && (
                      <p
                        role="note"
                        className="m-0 rounded-lg border border-[var(--warning-border)] bg-[var(--warning-bg)] p-3 text-xs text-[var(--warning)]"
                      >
                        Đây là kết quả kiểm tra kỹ thuật từ bundle development, không phải dự báo đã
                        nghiệm thu. Chỉ dùng để minh họa trên dữ liệu mô phỏng.
                      </p>
                    )}

                    {riskQuery.data.shap_contributions?.length ? (
                      <div className="flex flex-col gap-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h3 className="m-0 text-xs font-bold uppercase tracking-wide text-[var(--text-muted)]">
                            Yếu tố đóng góp (SHAP log-odds)
                          </h3>
                          <span className="text-[11px] text-[var(--text-muted)]">
                            Đỏ: tăng rủi ro · Xanh: giảm
                          </span>
                        </div>
                        <ul className="m-0 flex flex-col gap-2 list-none p-0">
                          {(() => {
                            const top = riskQuery.data.shap_contributions!.slice(0, 6)
                            const maxAbs = Math.max(
                              0.01,
                              ...top.map((item) => Math.abs(item.shap_value)),
                            )
                            return top.map((item) => {
                              const increase = item.shap_value > 0
                              const widthPct = Math.max(
                                6,
                                Math.round((Math.abs(item.shap_value) / maxAbs) * 100),
                              )
                              return (
                                <li
                                  key={item.feature}
                                  className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] p-2.5 space-y-1.5"
                                >
                                  <div className="flex items-start justify-between gap-2 text-xs">
                                    <span className="font-semibold text-[var(--text-primary)]">
                                      {item.label}
                                      {item.display_value != null
                                        ? ` · ${String(item.display_value)}`
                                        : ''}
                                    </span>
                                    <strong
                                      className={`tabular-nums shrink-0 ${
                                        increase ? 'text-[var(--error)]' : 'text-[var(--success)]'
                                      }`}
                                    >
                                      {increase ? '+' : ''}
                                      {item.shap_value.toFixed(4)}
                                    </strong>
                                  </div>
                                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                                    <div
                                      className={`h-full rounded-full ${
                                        increase ? 'bg-[var(--error)]' : 'bg-[var(--success)]'
                                      }`}
                                      style={{ width: `${widthPct}%` }}
                                    />
                                  </div>
                                </li>
                              )
                            })
                          })()}
                        </ul>
                      </div>
                    ) : riskQuery.data.status === 'EXPERIMENTAL' ? (
                      <p className="m-0 text-xs text-[var(--text-muted)]">
                        Kết quả này chưa có giải thích SHAP được lưu kèm.
                      </p>
                    ) : null}

                    <dl className="m-0 flex flex-col gap-1 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 p-3 font-mono text-[11px]">
                      <div className="flex justify-between gap-2">
                        <dt className="text-[var(--text-muted)]">model_id:</dt>
                        <dd className="m-0 break-all text-right">
                          {riskQuery.data.model_id ?? '—'}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-2">
                        <dt className="text-[var(--text-muted)]">evidence:</dt>
                        <dd className="m-0 text-right">{riskQuery.data.evidence ?? '—'}</dd>
                      </div>
                      <div className="flex justify-between gap-2">
                        <dt className="text-[var(--text-muted)]">feature_version:</dt>
                        <dd className="m-0 text-right">{riskQuery.data.feature_version ?? '—'}</dd>
                      </div>
                      <div className="flex justify-between gap-2">
                        <dt className="text-[var(--text-muted)]">attempt_count:</dt>
                        <dd className="m-0 text-right">
                          {riskQuery.data.attempt_count === null
                            ? '—'
                            : `${riskQuery.data.attempt_count}/3`}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-2">
                        <dt className="text-[var(--text-muted)]">assessed_at:</dt>
                        <dd className="m-0 text-right">
                          {formatDateTime(riskQuery.data.assessed_at)}
                        </dd>
                      </div>
                      {riskQuery.data.bundle_hash ? (
                        <div className="pt-1 border-t border-[var(--border-color)]">
                          <dt className="text-[var(--text-muted)]">bundle_sha256:</dt>
                          <dd className="m-0 break-all">{riskQuery.data.bundle_hash}</dd>
                        </div>
                      ) : null}
                    </dl>
                  </>
                ) : null}
              </div>
            )}

            {activeTab === 'assignment' && (
              <div className="flex flex-col gap-4">
                <div className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 p-3.5 text-xs space-y-1">
                  <div className="font-bold text-[var(--text-primary)]">Phân công hiện tại</div>
                  {activeAssignment ? (
                    <>
                      <div className="font-mono break-all">NV: {activeAssignment.staff_id}</div>
                      <div className="text-[var(--text-muted)]">
                        Hết hạn: {formatDateTime(activeAssignment.expires_at)}
                      </div>
                    </>
                  ) : (
                    <div className="text-[var(--text-muted)]">
                      {detail?.fulfillment_assignment?.revoked_at
                        ? 'Phân công trước đó đã bị thu hồi.'
                        : 'Đơn này chưa được phân công nhân viên giao hàng.'}
                    </div>
                  )}
                </div>

                <form onSubmit={handleAssignSubmit} className="flex flex-col gap-3">
                  <label className="grid gap-1 text-xs font-semibold">
                    Mã nhân viên có role STAFF
                    <Input
                      name="staff_id"
                      value={staffId}
                      onChange={(e) => setStaffId(e.target.value)}
                      autoComplete="off"
                      required
                      maxLength={36}
                      placeholder="VD: staff_uuid..."
                    />
                  </label>
                  <label className="grid gap-1 text-xs font-semibold">
                    Thời điểm hết hạn phân công
                    <Input
                      name="expires_at"
                      type="datetime-local"
                      value={expiresAt}
                      onChange={(e) => setExpiresAt(e.target.value)}
                      required
                    />
                  </label>
                  <label className="grid gap-1 text-xs font-semibold">
                    Lý do (tối thiểu 8 ký tự)
                    <Input
                      name="reason"
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                      required
                      minLength={8}
                      maxLength={500}
                      placeholder="VD: Ưu tiên giao sớm đơn có rủi ro 1–2★ cao"
                    />
                  </label>

                  {assignmentMutation.isError ? (
                    <CommerceError error={assignmentMutation.error} />
                  ) : null}
                  {assignMessage ? (
                    <p role="status" className="m-0 text-xs font-medium text-[var(--success)]">
                      {assignMessage}
                    </p>
                  ) : null}

                  <div className="flex flex-wrap gap-2 pt-1">
                    <Button
                      type="submit"
                      name="action"
                      value="assign"
                      size="sm"
                      disabled={!['CONFIRMED', 'SHIPPED'].includes(order.status)}
                      isLoading={assignmentMutation.isPending}
                    >
                      Phân công NV
                    </Button>
                    {activeAssignment ? (
                      <Button
                        type="submit"
                        name="action"
                        value="revoke"
                        size="sm"
                        variant="outline"
                        formNoValidate
                        isLoading={assignmentMutation.isPending}
                      >
                        Thu hồi phân công
                      </Button>
                    ) : null}
                  </div>
                  {!['CONFIRMED', 'SHIPPED'].includes(order.status) && (
                    <p className="m-0 text-[11px] text-[var(--text-muted)]">
                      Chỉ phân công nhân viên khi đơn ở trạng thái Đã xác nhận hoặc Đang giao.
                    </p>
                  )}
                </form>
              </div>
            )}

            {activeTab === 'timeline' && (
              <div className="flex flex-col gap-4">
                <div>
                  <h3 className="m-0 mb-2 text-xs font-bold uppercase tracking-wide text-[var(--text-muted)]">
                    Sự kiện đơn hàng (E2E)
                  </h3>
                  {eventsQuery.isPending ? (
                    <LoadingList />
                  ) : eventsQuery.isError ? (
                    <CommerceError error={eventsQuery.error} retry={() => eventsQuery.refetch()} />
                  ) : eventsQuery.data.length ? (
                    <ol className="m-0 flex flex-col gap-3 list-none border-l border-[var(--border-color)] pl-4">
                      {eventsQuery.data.map((ev) => (
                        <li key={ev.event_id} className="relative text-xs">
                          <span
                            aria-hidden="true"
                            className="absolute -left-[1.3rem] top-1.5 h-2 w-2 rounded-full bg-[var(--accent)]"
                          />
                          <div className="font-semibold">
                            {ORDER_EVENT_LABELS[ev.event_type] ?? ev.event_type} · v
                            {ev.aggregate_version}
                          </div>
                          <div className="text-[var(--text-muted)]">
                            {formatDateTime(ev.occurred_at)}
                          </div>
                          <div className="font-mono text-[10px] text-[var(--text-muted)] break-all">
                            Trace: {ev.correlation_id}
                          </div>
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <p className="m-0 text-xs text-[var(--text-muted)]">Chưa có event nào.</p>
                  )}
                </div>

                <div className="border-t border-[var(--border-color)] pt-3">
                  <h3 className="m-0 mb-2 text-xs font-bold uppercase tracking-wide text-[var(--text-muted)]">
                    Audit thao tác quản trị
                  </h3>
                  {auditQuery.isPending ? (
                    <LoadingList />
                  ) : auditQuery.isError ? (
                    <CommerceError error={auditQuery.error} retry={() => auditQuery.refetch()} />
                  ) : auditQuery.data.length ? (
                    <ol className="m-0 flex flex-col gap-3 list-none border-l border-[var(--border-color)] pl-4">
                      {auditQuery.data.map((entry) => (
                        <li key={entry.audit_id} className="relative text-xs">
                          <span
                            aria-hidden="true"
                            className="absolute -left-[1.3rem] top-1.5 h-2 w-2 rounded-full bg-[var(--warning)]"
                          />
                          <div className="font-semibold">
                            {entry.action === 'order.status_transition'
                              ? `${commerceOrderStatusLabels[entry.from_status!] ?? entry.from_status} → ${commerceOrderStatusLabels[entry.to_status!] ?? entry.to_status}`
                              : `${entry.previous_staff_id ?? 'Chưa gán'} → ${entry.assigned_staff_id ?? 'Đã thu hồi'}`}
                          </div>
                          <div className="text-[var(--text-muted)]">
                            {formatDateTime(entry.occurred_at)} · {entry.actor_role} (
                            {shortId(entry.actor_id, 6, 4)})
                          </div>
                          {entry.reason ? (
                            <div className="text-[var(--text-muted)]">Lý do: {entry.reason}</div>
                          ) : null}
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <p className="m-0 text-xs text-[var(--text-muted)]">
                      Chưa có thao tác quản trị nào trên đơn này.
                    </p>
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Sticky Footer Actions */}
          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--border-color)] px-5 py-3">
            <Button type="button" variant="outline" size="sm" onClick={onClose}>
              Đóng
            </Button>
            {order.status === 'CONFIRMED' && (
              <>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="border-[var(--error-border)] text-[var(--error-fg)] hover:bg-[var(--error-bg)]"
                  isLoading={transition.isPending}
                  onClick={() => transition.mutate('cancel')}
                >
                  Hủy &amp; hoàn tiền
                </Button>
                <Button
                  type="button"
                  size="sm"
                  isLoading={transition.isPending}
                  onClick={() => transition.mutate('ship')}
                >
                  Bàn giao vận chuyển
                </Button>
              </>
            )}
            {order.status === 'SHIPPED' && (
              <Button
                type="button"
                size="sm"
                isLoading={transition.isPending}
                onClick={() => transition.mutate('deliver')}
              >
                Xác nhận đã giao
              </Button>
            )}
          </div>
        </div>
      ) : null}
    </dialog>
  )
}

export function BulkAssignModal({
  orders,
  onClose,
  onDone,
}: {
  orders: CommerceOrder[] | null
  onClose: () => void
  onDone: (summary: string) => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const [staffId, setStaffId] = useState('')
  const [expiresAt, setExpiresAt] = useState(() => defaultExpiryInputValue())
  const [reason, setReason] = useState('Phân công hàng loạt ưu tiên xử lý đơn hàng')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const client = useQueryClient()

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (orders && orders.length > 0 && !dlg.open) dlg.showModal()
    if ((!orders || orders.length === 0) && dlg.open) dlg.close()
  }, [orders])

  const eligible = (orders ?? []).filter((o) => o.status === 'CONFIRMED' || o.status === 'SHIPPED')

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setError(null)
    if (!eligible.length) {
      setError('Không có đơn nào ở trạng thái Đã xác nhận hoặc Đang giao để phân công.')
      return
    }
    const parsed = new Date(expiresAt)
    if (Number.isNaN(parsed.getTime())) {
      setError('Thời điểm hết hạn không hợp lệ.')
      return
    }
    setSubmitting(true)
    const results = await Promise.allSettled(
      eligible.map((order) =>
        commerceApi.changeOrderAssignment(order.order_id, {
          action: 'assign',
          staff_id: staffId.trim(),
          expires_at: parsed.toISOString(),
          reason: reason.trim(),
        }),
      ),
    )
    const ok = results.filter((r) => r.status === 'fulfilled').length
    const fail = results.length - ok
    await Promise.all([
      client.invalidateQueries({ queryKey: ['commerce-admin-orders'] }),
      ...eligible.map((o) =>
        client.invalidateQueries({ queryKey: ['commerce-admin-order', o.order_id] }),
      ),
    ])
    setSubmitting(false)
    onDone(
      fail === 0
        ? `Đã phân công nhân viên ${staffId.trim()} cho ${ok} đơn hàng.`
        : `Phân công hoàn tất: ${ok} thành công, ${fail} thất bại.`,
    )
    onClose()
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      className="sc-modal"
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current) onClose()
      }}
    >
      <form onSubmit={handleSubmit} className="flex flex-col gap-4 p-5">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id={titleId} className="m-0 text-base font-bold">
              Phân công NV giao hàng loạt
            </h2>
            <p className="m-0 mt-1 text-xs text-[var(--text-muted)]">
              Áp dụng cho <strong>{eligible.length}</strong> / {orders?.length ?? 0} đơn đã chọn hợp
              lệ (Đã xác nhận hoặc Đang giao).
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng hộp thoại phân công"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border-color)] bg-transparent cursor-pointer hover:bg-[var(--bg-subtle)]"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <label className="grid gap-1 text-xs font-semibold">
          Mã nhân viên (role STAFF)
          <Input
            value={staffId}
            onChange={(e) => setStaffId(e.target.value)}
            required
            maxLength={36}
            placeholder="VD: staff_uuid..."
          />
        </label>
        <label className="grid gap-1 text-xs font-semibold">
          Hết hạn phân công
          <Input
            type="datetime-local"
            value={expiresAt}
            onChange={(e) => setExpiresAt(e.target.value)}
            required
          />
        </label>
        <label className="grid gap-1 text-xs font-semibold">
          Lý do (tối thiểu 8 ký tự)
          <Input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            required
            minLength={8}
            maxLength={500}
          />
        </label>

        {error ? (
          <p role="alert" className="m-0 text-xs font-medium text-[var(--error)]">
            {error}
          </p>
        ) : null}

        <div className="flex justify-end gap-2 pt-1">
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            Hủy
          </Button>
          <Button type="submit" size="sm" isLoading={submitting} disabled={!eligible.length}>
            Xác nhận phân công
          </Button>
        </div>
      </form>
    </dialog>
  )
}

export function RiskLegendModal({
  open,
  onClose,
}: {
  open: boolean
  onClose: () => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (open && !dlg.open) dlg.showModal()
    if (!open && dlg.open) dlg.close()
  }, [open])

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      className="sc-modal"
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current) onClose()
      }}
    >
      <div className="flex flex-col gap-4 p-5">
        <div className="flex items-start justify-between gap-3">
          <h2 id={titleId} className="m-0 text-base font-bold">
            Quy ước ngưỡng rủi ro 1–2★ (Scenario A)
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng quy ước ngưỡng"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border-color)] bg-transparent cursor-pointer hover:bg-[var(--bg-subtle)]"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <p className="m-0 text-xs leading-relaxed text-[var(--text-muted)]">
          Cột <strong>Rủi ro 1–2★</strong> hiển thị xác suất hiệu chỉnh từ API{' '}
          <code>/admin/orders/:id/risk</code> theo từng đơn hàng. Khi mô hình trả kèm{' '}
          <code>threshold</code>, hệ thống dùng ngưỡng đó; mặc định dùng{' '}
          <strong>{formatRiskPercent(DEFAULT_RISK_THRESHOLD)}</strong>.
        </p>

        <ul className="m-0 flex flex-col gap-2 list-none p-0 text-xs">
          <li className="flex items-center justify-between gap-2 rounded-lg border border-[var(--error-border)] bg-[var(--error-bg)]/60 px-3 py-2">
            <Badge tone="error">Cao</Badge>
            <span className="font-medium text-right">Điểm ≥ ngưỡng mô hình (VD: 30% trên fixture hiện tại, mặc định 50%)</span>
          </li>
          <li className="flex items-center justify-between gap-2 rounded-lg border border-[var(--warning-border)] bg-[var(--warning-bg)]/60 px-3 py-2">
            <Badge tone="warning">TB</Badge>
            <span className="font-medium text-right">Từ max(25%, ngưỡng − 20%) đến dưới ngưỡng</span>
          </li>
          <li className="flex items-center justify-between gap-2 rounded-lg border border-[var(--success-border)] bg-[var(--success-bg)]/60 px-3 py-2">
            <Badge tone="success">Thấp</Badge>
            <span className="font-medium text-right">Dưới mức Trung bình · Quy trình chuẩn</span>
          </li>
          <li className="flex items-center justify-between gap-2 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] px-3 py-2">
            <Badge tone="neutral">Chưa có</Badge>
            <span className="font-medium text-right">Đang chờ chấm, chưa cấu hình bundle hoặc ngoài phạm vi</span>
          </li>
        </ul>

        <p className="m-0 rounded-lg border border-[var(--warning-border)] bg-[var(--warning-bg)] p-3 text-xs text-[var(--warning)]">
          <strong>Lưu ý trung thực dữ liệu:</strong> Mọi bản ghi gắn nhãn{' '}
          <code>TECHNICAL_FIXTURE</code> (<em>Thử nghiệm</em>) được sinh từ bundle development trên
          dữ liệu mô phỏng, không phải dự báo sản xuất đã nghiệm thu.
        </p>

        <div className="flex justify-end">
          <Button type="button" size="sm" onClick={onClose}>
            Đã hiểu
          </Button>
        </div>
      </div>
    </dialog>
  )
}
