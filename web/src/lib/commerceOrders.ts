import type {
  CommerceAdminOrderDetail,
  CommerceOrder,
  CommerceRisk,
} from '../api/commerce'

export const DEFAULT_RISK_THRESHOLD = 0.5

export type RiskTier = 'high' | 'medium' | 'low' | 'pending' | 'unavailable' | 'na'

export const RISK_REASONS: Record<string, string> = {
  BUNDLE_NOT_CONFIGURED:
    'Đơn này được chấm trước khi cấu hình bundle. Assessment cũ không tự chạy lại; hãy tạo đơn mô phỏng mới để kiểm tra fixture kỹ thuật.',
  BUNDLE_MISMATCH: 'Bộ mô hình không khớp cấu hình phát hành V6.',
  MODEL_VERSION_MISMATCH:
    'Phiên bản feature của mô hình không khớp snapshot tại thời điểm đặt đơn.',
  SCORER_UNAVAILABLE: 'Dịch vụ chấm điểm đang gián đoạn.',
  INFERENCE_FAILED: 'Bộ mô hình chưa trả được điểm hợp lệ.',
  INVALID_SNAPSHOT: 'Dữ liệu tại thời điểm đặt đơn chưa đủ điều kiện.',
  UNKNOWN_INPUT_KIND: 'Không chấm điểm vì nguồn đầu vào chưa xác định.',
  OOD_CURRENCY: 'Tiền tệ ngoài phạm vi mô hình.',
  OOD_GEO: 'Vùng hoặc mã bưu chính ngoài phạm vi mô hình.',
  OOD_FEATURE_RANGE: 'Giá trị giao dịch ngoài phạm vi mô hình.',
  SIMULATED_INPUT_REQUIRED: 'Bộ mô hình thử nghiệm chỉ dùng dữ liệu mô phỏng.',
}

export const RISK_STATUS_LABELS: Record<CommerceRisk['status'], string> = {
  PENDING: 'Đang chờ chấm điểm',
  NOT_APPLICABLE: 'Chưa có dữ liệu đặt đơn',
  EXPERIMENTAL: 'Tín hiệu thử nghiệm',
  UNAVAILABLE: 'Chưa có điểm',
}

export const PAYMENT_STATUS_LABELS: Record<CommerceOrder['payment_status'], string> = {
  PENDING: 'Đang chờ TT',
  SUCCEEDED: 'Đã thanh toán',
  FAILED: 'TT thất bại',
  REFUNDED: 'Đã hoàn tiền',
}

export const ORDER_EVENT_LABELS: Record<string, string> = {
  OrderCreated: 'Đơn hàng được tạo',
  OrderPlaced: 'Đơn hàng đã được ghi nhận',
  OrderConfirmed: 'Thanh toán thành công, đơn được xác nhận',
  OrderPaymentFailed: 'Thanh toán thất bại',
  PaymentSucceeded: 'Thanh toán thành công',
  PaymentFailed: 'Thanh toán bị từ chối',
  PaymentRefunded: 'Đã hoàn tiền',
  OrderShipped: 'Đơn hàng đã gửi đi',
  OrderDelivered: 'Đơn hàng đã giao',
  OrderCancelled: 'Đơn hàng đã hủy',
  OrderFulfillmentAssigned: 'Đã phân công nhân viên giao hàng',
  OrderFulfillmentReassigned: 'Đã chuyển phân công giao hàng',
  OrderFulfillmentAssignmentRevoked: 'Đã thu hồi phân công giao hàng',
  ReviewSubmitted: 'Khách đã gửi đánh giá',
}

const riskPercentFmt = new Intl.NumberFormat('vi-VN', {
  style: 'percent',
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
})

const riskPercentFineFmt = new Intl.NumberFormat('vi-VN', {
  style: 'percent',
  maximumFractionDigits: 2,
})

export function formatRiskPercent(value: number | null | undefined, fine = false): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return (fine ? riskPercentFineFmt : riskPercentFmt).format(value)
}

export function getEffectiveThreshold(risk: CommerceRisk | null | undefined): number {
  if (risk?.threshold !== null && risk?.threshold !== undefined && !Number.isNaN(risk.threshold)) {
    return risk.threshold
  }
  return DEFAULT_RISK_THRESHOLD
}

export function getRiskTier(risk: CommerceRisk | null | undefined): RiskTier {
  if (!risk) return 'pending'
  if (risk.calibrated_score !== null && risk.calibrated_score !== undefined) {
    const threshold = getEffectiveThreshold(risk)
    const mediumFloor = Math.max(0.25, threshold - 0.2)
    if (risk.calibrated_score >= threshold) return 'high'
    if (risk.calibrated_score >= mediumFloor) return 'medium'
    return 'low'
  }
  if (risk.status === 'PENDING') return 'pending'
  if (risk.status === 'NOT_APPLICABLE') return 'na'
  return 'unavailable'
}

export function shortId(value: string, head = 6, tail = 4): string {
  if (value.length <= head + tail + 2) return value
  return `${value.slice(0, head)}…${value.slice(-tail)}`
}

export function formatShortDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
  }).format(date)
}

export function formatShortDayMonth(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    timeZone: 'UTC',
  }).format(date)
}

export function describeDeliveryEta(
  order: CommerceOrder,
  estimatedDeliveryAt: string | null | undefined,
): { dayLabel: string; note: string; urgent: boolean } {
  if (!estimatedDeliveryAt) {
    return {
      dayLabel: formatShortDayMonth(order.created_at),
      note: 'Ngày đặt đơn',
      urgent: false,
    }
  }
  const dayLabel = formatShortDayMonth(estimatedDeliveryAt)
  if (order.status === 'DELIVERED') {
    return { dayLabel, note: 'Đã hoàn thành', urgent: false }
  }
  if (order.status === 'CANCELLED' || order.status === 'PAYMENT_FAILED') {
    return { dayLabel, note: 'Đã dừng xử lý', urgent: false }
  }
  const target = new Date(estimatedDeliveryAt)
  if (Number.isNaN(target.getTime())) {
    return { dayLabel: '—', note: 'Chưa rõ hạn giao', urgent: false }
  }
  const diffDays = Math.ceil((target.getTime() - Date.now()) / 86_400_000)
  if (diffDays < 0) {
    return { dayLabel, note: `Quá hạn ${Math.abs(diffDays)} ngày`, urgent: true }
  }
  if (diffDays <= 2) {
    return {
      dayLabel,
      note: order.status === 'CONFIRMED' ? 'Cần bàn giao sớm' : diffDays === 0 ? 'Giao hôm nay' : `Còn ${diffDays} ngày`,
      urgent: true,
    }
  }
  if (diffDays <= 5) {
    return { dayLabel, note: `Còn ${diffDays} ngày`, urgent: false }
  }
  return { dayLabel, note: 'Trong hạn', urgent: false }
}

export function defaultExpiryInputValue(): string {
  const next = new Date(Date.now() + 24 * 60 * 60_000)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${next.getFullYear()}-${pad(next.getMonth() + 1)}-${pad(next.getDate())}T${pad(next.getHours())}:${pad(next.getMinutes())}`
}

export function exportOrdersCsv(
  filename: string,
  rows: Array<{
    order: CommerceOrder
    detail?: CommerceAdminOrderDetail | null
    risk?: CommerceRisk | null
  }>,
) {
  const esc = (v: string | number | boolean | null | undefined) => {
    const s = String(v ?? '')
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
  }
  const headers = [
    'order_id',
    'created_at',
    'customer_id',
    'recipient_name',
    'state',
    'status',
    'payment_status',
    'total_brl',
    'item_count',
    'estimated_delivery_at',
    'assigned_staff_id',
    'risk_status',
    'risk_score_pct',
    'risk_threshold_pct',
    'risk_evidence',
    'risk_model_id',
  ]
  const csv = [
    headers.join(','),
    ...rows.map(({ order, detail, risk }) => {
      const assignment =
        detail?.fulfillment_assignment && !detail.fulfillment_assignment.revoked_at
          ? detail.fulfillment_assignment.staff_id
          : ''
      const qty = order.items.reduce((sum, item) => sum + item.qty, 0)
      return [
        order.order_id,
        order.created_at,
        order.customer_id,
        detail?.address.recipient_name ?? '',
        detail?.address.state ?? '',
        order.status,
        order.payment_status,
        (order.total_minor / 100).toFixed(2),
        qty,
        detail?.estimated_delivery_at ?? '',
        assignment,
        risk?.status ?? 'PENDING',
        risk?.calibrated_score !== null && risk?.calibrated_score !== undefined
          ? (risk.calibrated_score * 100).toFixed(2)
          : '',
        risk?.threshold !== null && risk?.threshold !== undefined
          ? (risk.threshold * 100).toFixed(2)
          : '',
        risk?.evidence ?? '',
        risk?.model_id ?? '',
      ]
        .map(esc)
        .join(',')
    }),
  ].join('\n')
  const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
