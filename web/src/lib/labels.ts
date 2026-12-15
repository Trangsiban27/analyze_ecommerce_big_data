export const SOURCE_LABELS: Record<string, string> = {
  auto: 'Tự động (ưu tiên dữ liệu sạch)',
  orders: 'Dữ liệu gốc',
  clean_orders: 'Dữ liệu đã làm sạch',
}

export function formatSourceLabel(source: string): string {
  return SOURCE_LABELS[source] ?? source
}

export const PAYMENT_LABELS: Record<string, string> = {
  credit_card: 'Thẻ tín dụng',
  boleto: 'Boleto',
  voucher: 'Voucher',
  debit_card: 'Thẻ ghi nợ',
  not_defined: 'Chưa xác định',
}

export const PAYMENT_OPTIONS: Array<{ value: string; label: string }> = [
  { value: 'credit_card', label: PAYMENT_LABELS.credit_card },
  { value: 'boleto', label: PAYMENT_LABELS.boleto },
  { value: 'voucher', label: PAYMENT_LABELS.voucher },
  { value: 'debit_card', label: PAYMENT_LABELS.debit_card },
]

export function formatPaymentMethod(method: string | null | undefined): string {
  if (!method) return '—'
  return PAYMENT_LABELS[method] ?? method
}

export const ORDER_STATUS_LABELS: Record<string, string> = {
  delivered: 'Đã giao',
  shipped: 'Đang vận chuyển',
  canceled: 'Đã hủy',
  unavailable: 'Không khả dụng',
  invoiced: 'Đã xuất hóa đơn',
  processing: 'Đang xử lý',
  created: 'Mới tạo',
  approved: 'Đã duyệt',
}

export function formatOrderStatus(status: string | null | undefined): string {
  if (!status) return '—'
  return ORDER_STATUS_LABELS[status] ?? status
}

export function formatModelLabel(
  modelName: unknown,
  modelFamily?: unknown,
): string {
  const key = String(modelName ?? '').trim().toLowerCase()
  const fam = String(modelFamily ?? '').trim().toLowerCase()

  switch (key) {
    case 'b0':
      return 'B0 · Baseline tỷ lệ'
    case 'b1':
      return 'B1 · Logistic Regression'
    case 'b2':
      return 'B2 · Linear SVM (Platt)'
    case 'b3':
      return fam === 'hist_gradient_boosting'
        ? 'B3 · HistGradientBoosting'
        : 'B3 · Spark GBT'
    case 'rf':
      return 'RF · Random Forest'
    case 'xgb':
      return 'XGB · XGBoost'
    case 'mlp':
      return 'MLP · Mạng nơ-ron'
    default:
      return key ? key.toUpperCase() : '—'
  }
}

export const commerceOrderStatusLabels = {
  PENDING_RESERVATION: 'Đang giữ hàng',
  PENDING_PAYMENT: 'Đang xử lý thanh toán',
  CONFIRMED: 'Đã xác nhận',
  PAYMENT_FAILED: 'Thanh toán thất bại',
  SHIPPED: 'Đang giao',
  DELIVERED: 'Đã giao',
  CANCELLATION_PENDING: 'Đang xử lý hủy',
  CANCELLED: 'Đã hủy',
}
