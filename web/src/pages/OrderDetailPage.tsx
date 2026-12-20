import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Calendar, CreditCard, MapPin, Package, UserCheck } from 'lucide-react'
import { useEffect } from 'react'
import { Link, useParams } from 'react-router-dom'
import { apiClient } from '../api/client'
import { ShapExplanationPanel } from '../components/ShapExplanationPanel'
import {
  DeliveryStatusBadge,
  ReviewScoreBadge,
} from '../components/StatusBadges'
import { formatBRL, formatDateTime, formatNumber } from '../lib/format'
import { formatOrderStatus, formatPaymentMethod } from '../lib/labels'
import type { ShapContributionItem } from '../types/api'

export function OrderDetailPage({ detailReference = false }: { detailReference?: boolean }) {
  const { orderId = '' } = useParams()
  const backToOrders = detailReference ? '/research/orders' : '/orders'

  useEffect(() => {
    document.title = `Đơn ${orderId.slice(0, 10)}… | Olist Analytics`
  }, [orderId])

  const detailQuery = useQuery({
    queryKey: ['order-detail', orderId],
    queryFn: () => detailReference
      ? apiClient.orderDetailByReference(orderId)
      : apiClient.orderDetail(orderId),
    enabled: Boolean(orderId),
  })

  if (detailQuery.isLoading) {
    return <div className="surface-card p-6 text-sm">Đang tải chi tiết đơn hàng…</div>
  }

  if (detailQuery.isError || !detailQuery.data) {
    return (
      <div className="space-y-4">
        <Link to={backToOrders} className="inline-flex items-center gap-1.5 text-sm text-[var(--accent)]">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          <span>Quay lại danh sách</span>
        </Link>
        <div role="alert" className="surface-card p-6 text-sm text-rose-600 dark:text-rose-300">
          Không tìm thấy đơn hàng <span className="font-mono">{orderId}</span>.
        </div>
      </div>
    )
  }

  const order = detailQuery.data
  const features = order.features as Record<string, unknown> | null
  const customer = order.customer as Record<string, unknown> | null
  const isLate = (features?.is_late as number | null | undefined) ?? null
  const delayDays = (features?.delay_days as number | null | undefined) ?? null
  const reviewScore = (features?.review_score as number | null | undefined) ?? null
  const shapStatus = order.shap_explanation?.status
  const shapStatusMessage = shapStatus === 'MODEL_VERSION_MISMATCH'
    ? 'Điểm và lời giải thích thuộc các phiên bản mô hình khác nhau. Đã ẩn SHAP để tránh ghép sai.'
    : shapStatus === 'MODEL_LINEAGE_UNVERIFIED'
      ? 'Không đủ thông tin phiên bản để xác nhận SHAP thuộc về điểm này. Lời giải thích đã được ẩn.'
      : shapStatus === 'SHAP_UNAVAILABLE'
        ? 'Không có lời giải thích từ cùng phiên bản mô hình với điểm rủi ro.'
        : null

  const milestones = [
    { key: 'purchase', label: 'Đặt hàng' },
    { key: 'approved', label: 'Duyệt đơn' },
    { key: 'delivered_carrier', label: 'Giao vận chuyển' },
    { key: 'delivered_customer', label: 'Khách nhận hàng' },
    { key: 'estimated_delivery', label: 'Dự kiến giao' },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link
            to={backToOrders}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--accent)] no-underline hover:underline mb-2"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Danh sách đơn hàng</span>
          </Link>
          <h1 className="text-xl sm:text-2xl font-bold m-0 font-mono break-all">
            Đơn #{order.order_id}
          </h1>
          <p className="text-xs text-[var(--text-muted)] m-0 mt-1">
            Trạng thái: <strong>{formatOrderStatus(order.order_status)}</strong>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <DeliveryStatusBadge isLate={isLate} delayDays={delayDays} />
          <ReviewScoreBadge score={reviewScore} />
        </div>
      </div>

      <section aria-label="Tóm tắt vận chuyển và khách hàng" className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <article className="surface-card p-4 space-y-2">
          <h2 className="text-sm font-semibold m-0 flex items-center gap-1.5">
            <UserCheck className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
            <span>Khách hàng</span>
          </h2>
          <dl className="text-xs space-y-1 m-0">
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--text-muted)]">Bang / Thành phố:</dt>
              <dd className="m-0 font-medium">
                {String(customer?.state ?? '—')} · {String(customer?.city ?? '—')}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--text-muted)]">Mã bưu chính:</dt>
              <dd className="m-0 font-mono">{String(customer?.zip_code_prefix ?? '—')}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--text-muted)]">Cùng bang:</dt>
              <dd className="m-0">
                {features?.same_state_flag === 1
                  ? 'Có (nội bang)'
                  : features?.same_state_flag === 0
                    ? 'Không (liên bang)'
                    : '—'}
              </dd>
            </div>
          </dl>
        </article>

        <article className="surface-card p-4 space-y-2">
          <h2 className="text-sm font-semibold m-0 flex items-center gap-1.5">
            <MapPin className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
            <span>Thông tin giao hàng</span>
          </h2>
          <dl className="text-xs space-y-1 m-0 tabular-nums">
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--text-muted)]">Khoảng cách giao:</dt>
              <dd className="m-0 font-medium">
                {features?.max_distance_km !== null && features?.max_distance_km !== undefined
                  ? `${formatNumber(Number(features.max_distance_km), 1)} km`
                  : '—'}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--text-muted)]">Dự kiến / Thực tế:</dt>
              <dd className="m-0">
                {formatNumber(features?.est_days as number | null, 1)} /{' '}
                {formatNumber(features?.delivery_days as number | null, 1)} ngày
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--text-muted)]">Số mặt hàng / Người bán:</dt>
              <dd className="m-0">
                {String(features?.item_count ?? order.items.length)} /{' '}
                {String(features?.seller_count ?? '—')}
              </dd>
            </div>
          </dl>
        </article>

        <article className="surface-card p-4 space-y-2">
          <h2 className="text-sm font-semibold m-0 flex items-center gap-1.5">
            <Calendar className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
            <span>Mốc thời gian</span>
          </h2>
          <dl className="text-xs space-y-1 m-0 tabular-nums">
            {milestones.map((m) => (
              <div key={m.key} className="flex justify-between gap-2">
                <dt className="text-[var(--text-muted)]">{m.label}:</dt>
                <dd className="m-0">{formatDateTime(order.timestamps[m.key])}</dd>
              </div>
            ))}
          </dl>
        </article>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold m-0 flex items-center gap-2">
          <Package className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
          <span>Sản phẩm trong đơn ({order.items.length})</span>
        </h2>
        <div tabIndex={0} role="region" aria-labelledby="items-caption" className="table-wrapper">
          <table className="data-table">
            <caption id="items-caption" className="visually-hidden">
              Danh sách mặt hàng trong đơn
            </caption>
            <thead>
              <tr>
                <th scope="col">STT</th>
                <th scope="col">Danh mục</th>
                <th scope="col">Người bán</th>
                <th scope="col">Vị trí người bán</th>
                <th scope="col" className="col-num">Khối lượng (g)</th>
                <th scope="col" className="col-num">Giá hàng</th>
                <th scope="col" className="col-num">Phí vận chuyển</th>
              </tr>
            </thead>
            <tbody>
              {order.items.map((item, index) => {
                const sellerId = item.seller_id ? String(item.seller_id) : ''
                return (
                  <tr key={`${String(item.order_item_id ?? index)}-${String(item.product_id ?? '')}`}>
                    <th scope="row" className="tabular-nums">
                      {String(item.order_item_id ?? index + 1)}
                    </th>
                    <td>{String(item.category_en ?? item.category_pt ?? 'Chưa phân loại')}</td>
                    <td className="font-mono text-xs" title={sellerId || undefined}>
                      {sellerId ? `${sellerId.slice(0, 12)}…` : '—'}
                    </td>
                    <td>
                      {String(item.seller_state ?? '—')} · {String(item.seller_city ?? '—')}
                    </td>
                    <td className="tabular-nums col-num">
                      {formatNumber(item.weight_g as number | null)}
                    </td>
                    <td className="tabular-nums col-num">{formatBRL(item.price as number | null)}</td>
                    <td className="tabular-nums col-num">
                      {formatBRL(item.freight_value as number | null)}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="surface-card p-4 space-y-3">
          <h2 className="text-base font-semibold m-0 flex items-center gap-2">
            <CreditCard className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
            <span>Thanh toán ({order.payments.length})</span>
          </h2>
          <div className="space-y-2 text-sm">
            {order.payments.map((pay, idx) => {
              const installments = Number(pay.payment_installments ?? 1)
              return (
                <div
                  key={idx}
                  className="flex items-center justify-between rounded-lg bg-[var(--bg-subtle)] px-3 py-2 text-xs"
                >
                  <span>
                    {order.payments.length > 1
                      ? `Lần ${String(pay.payment_sequential ?? idx + 1)} · `
                      : ''}
                    <strong>{formatPaymentMethod(pay.payment_type as string | null)}</strong>
                    {installments > 1 ? ` (${installments} kỳ)` : ''}
                  </span>
                  <span className="font-semibold tabular-nums">
                    {formatBRL(pay.payment_value as number | null)}
                  </span>
                </div>
              )
            })}
          </div>
        </section>

        <section className="surface-card p-4 space-y-3">
          <h2 className="text-base font-semibold m-0">
            Đánh giá của khách hàng ({order.reviews.length})
          </h2>
          {order.reviews.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)] m-0">Chưa có đánh giá.</p>
          ) : (
            <div className="space-y-3">
              {order.reviews.map((rev, idx) => (
                <article
                  key={String(rev.review_id ?? idx)}
                  className="rounded-lg border border-[var(--border-color)] p-3 space-y-1.5 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <ReviewScoreBadge score={rev.review_score as number | null} />
                    <span className="text-[var(--text-muted)]">
                      Cập nhật: {formatDateTime(rev.answer_timestamp as string | null)}
                    </span>
                  </div>
                  {rev.comment_title ? (
                    <div className="font-semibold" lang="pt">
                      {String(rev.comment_title)}
                    </div>
                  ) : null}
                  {rev.comment_message ? (
                    <p className="m-0 text-[var(--text-primary)]" lang="pt">
                      {String(rev.comment_message)}
                    </p>
                  ) : (
                    <p className="m-0 text-[var(--text-muted)] italic">
                      Không có nhận xét kèm theo.
                    </p>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="surface-card p-4 space-y-3">
        <h2 className="text-base font-semibold m-0">Rủi ro đánh giá thấp (SHAP)</h2>
        {order.prediction || order.shap_explanation ? (
          <>
            {shapStatusMessage && (
              <div role="alert" className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
                {shapStatusMessage}
              </div>
            )}
            <ShapExplanationPanel
              riskScore={(order.prediction?.risk_score as number | null | undefined) ?? null}
              rawRiskScore={(order.prediction?.raw_risk_score as number | null | undefined) ?? null}
              threshold={(order.prediction?.threshold as number | null | undefined) ?? null}
              alert={
                (order.prediction?.alert as boolean | null | undefined) ??
                (order.prediction?.y_pred !== undefined && order.prediction?.y_pred !== null
                  ? Boolean(order.prediction.y_pred)
                  : null)
              }
              contributions={
                shapStatusMessage
                  ? []
                  : (order.shap_explanation?.contributions as ShapContributionItem[] | undefined) ?? []
              }
              shapSpace={
                typeof order.shap_explanation?.shap_space === 'string'
                  ? order.shap_explanation.shap_space
                  : null
              }
            />
            {typeof order.prediction?.model_id === 'string' && (
              <dl className="grid gap-2 text-xs sm:grid-cols-2">
                <div>
                  <dt className="text-[var(--text-muted)]">Model ID</dt>
                  <dd className="m-0 break-all font-mono">{order.prediction.model_id}</dd>
                </div>
                {typeof order.prediction.bundle_hash === 'string' && (
                  <div>
                    <dt className="text-[var(--text-muted)]">Bundle SHA-256</dt>
                    <dd className="m-0 break-all font-mono">{order.prediction.bundle_hash}</dd>
                  </div>
                )}
                {typeof order.prediction.feature_version === 'string' && (
                  <div>
                    <dt className="text-[var(--text-muted)]">Phiên bản đặc trưng</dt>
                    <dd className="m-0 break-all font-mono">{order.prediction.feature_version}</dd>
                  </div>
                )}
                {typeof order.prediction.data_version === 'string' && (
                  <div>
                    <dt className="text-[var(--text-muted)]">Phiên bản dữ liệu mô hình</dt>
                    <dd className="m-0 break-all font-mono">{order.prediction.data_version}</dd>
                  </div>
                )}
              </dl>
            )}
          </>
        ) : (
          <p className="text-xs text-[var(--text-muted)] m-0">
            Chưa có dữ liệu dự báo rủi ro cho đơn hàng này.
          </p>
        )}
      </section>
    </div>
  )
}
