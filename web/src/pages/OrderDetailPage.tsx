import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Calendar, CreditCard, MapPin, Package, UserCheck } from 'lucide-react'
import { useEffect } from 'react'
import { Link, useParams } from 'react-router-dom'
import { apiClient } from '../api/client'
import { ShapExplanationPanel } from '../components/ShapExplanationPanel'
import {
  CacheStatusPill,
  DeliveryStatusBadge,
  ReviewScoreBadge,
} from '../components/StatusBadges'
import { formatBRL, formatDateTime, formatNumber } from '../lib/format'
import type { ShapContributionItem } from '../types/api'

export function OrderDetailPage() {
  const { orderId = '' } = useParams()

  useEffect(() => {
    document.title = `Đơn ${orderId.slice(0, 10)}… | Olist Analytics`
  }, [orderId])

  const detailQuery = useQuery({
    queryKey: ['order-detail', orderId],
    queryFn: () => apiClient.orderDetail(orderId),
    enabled: Boolean(orderId),
  })

  if (detailQuery.isLoading) {
    return <div className="surface-card p-6 text-sm">Đang tải chi tiết đơn hàng…</div>
  }

  if (detailQuery.isError || !detailQuery.data) {
    return (
      <div className="space-y-4">
        <Link to="/orders" className="inline-flex items-center gap-1.5 text-sm text-[var(--accent)]">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          <span>Quay lại danh sách</span>
        </Link>
        <div role="alert" className="surface-card p-6 text-sm text-rose-600 dark:text-rose-300">
          Không tìm thấy đơn hàng `{orderId}`.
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
            to="/orders"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--accent)] no-underline hover:underline mb-2"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Danh sách đơn hàng</span>
          </Link>
          <h1 className="text-xl sm:text-2xl font-bold m-0 font-mono break-all">
            Đơn #{order.order_id}
          </h1>
          <p className="text-xs text-[var(--text-muted)] m-0 mt-1">
            Trạng thái: <strong>{order.order_status ?? '—'}</strong> · Collection `{order.source_collection}`
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <DeliveryStatusBadge isLate={isLate} delayDays={delayDays} />
          <ReviewScoreBadge score={reviewScore} />
          <CacheStatusPill cached={order.cached} />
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
            <span>Đặc trưng giao hàng</span>
          </h2>
          <dl className="text-xs space-y-1 m-0 tabular-nums">
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--text-muted)]">Khoảng cách lớn nhất:</dt>
              <dd className="m-0 font-medium">
                {features?.max_distance_km !== null && features?.max_distance_km !== undefined
                  ? `${formatNumber(Number(features.max_distance_km), 1)} km`
                  : '—'}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--text-muted)]">Dự kiến / Thực tế:</dt>
              <dd className="m-0">
                {formatNumber(features?.est_days as number | null, 1)}d /{' '}
                {formatNumber(features?.delivery_days as number | null, 1)}d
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
            <span>Dòng thời gian (UTC)</span>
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
          <span>Mặt hàng nhúng ({order.items.length})</span>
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
                <th scope="col">Khối lượng (g)</th>
                <th scope="col">Giá hàng</th>
                <th scope="col">Phí vận chuyển</th>
              </tr>
            </thead>
            <tbody>
              {order.items.map((item, index) => (
                <tr key={`${String(item.order_item_id ?? index)}-${String(item.product_id ?? '')}`}>
                  <th scope="row" className="tabular-nums">
                    #{String(item.order_item_id ?? index + 1)}
                  </th>
                  <td>{String(item.category_en ?? item.category_pt ?? 'unknown')}</td>
                  <td className="font-mono text-xs">{String(item.seller_id ?? '—')}</td>
                  <td>
                    {String(item.seller_state ?? '—')} · {String(item.seller_city ?? '—')}
                  </td>
                  <td className="tabular-nums">
                    {formatNumber(item.weight_g as number | null)}
                  </td>
                  <td className="tabular-nums">{formatBRL(item.price as number | null)}</td>
                  <td className="tabular-nums">
                    {formatBRL(item.freight_value as number | null)}
                  </td>
                </tr>
              ))}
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
            {order.payments.map((pay, idx) => (
              <div
                key={idx}
                className="flex items-center justify-between rounded-lg bg-[var(--bg-subtle)] px-3 py-2 text-xs"
              >
                <span>
                  Lần #{String(pay.payment_sequential ?? idx + 1)} ·{' '}
                  <strong>{String(pay.payment_type ?? '—')}</strong> (
                  {String(pay.payment_installments ?? 1)} kỳ)
                </span>
                <span className="font-semibold tabular-nums">
                  {formatBRL(pay.payment_value as number | null)}
                </span>
              </div>
            ))}
          </div>
        </section>

        <section className="surface-card p-4 space-y-3">
          <h2 className="text-base font-semibold m-0">
            Đánh giá của khách hàng ({order.reviews.length})
          </h2>
          {order.reviews.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)] m-0">Đơn hàng không có review.</p>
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
                      Trả lời: {formatDateTime(rev.answer_timestamp as string | null)}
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
                      (Khách hàng không để lại bình luận văn bản)
                    </p>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="surface-card p-4 space-y-3">
        <h2 className="text-base font-semibold m-0">Cảnh báo sớm & Giải thích SHAP</h2>
        {order.prediction || order.shap_explanation ? (
          <ShapExplanationPanel
            riskScore={(order.prediction?.risk_score as number | null | undefined) ?? null}
            threshold={(order.prediction?.threshold as number | null | undefined) ?? null}
            alert={
              (order.prediction?.alert as boolean | null | undefined) ??
              (order.prediction?.y_pred !== undefined && order.prediction?.y_pred !== null
                ? Boolean(order.prediction.y_pred)
                : null)
            }
            modelId={
              (order.prediction?.model_id as string | null | undefined) ??
              (order.prediction?.run_id as string | null | undefined) ??
              null
            }
            modelFamily={(order.prediction?.model_family as string | null | undefined) ?? null}
            brierScore={(order.prediction?.brier_score as number | null | undefined) ?? null}
            baseValue={(order.shap_explanation?.base_value as number | null | undefined) ?? null}
            shapSpace={(order.shap_explanation?.shap_space as string | null | undefined) ?? null}
            contributions={
              (order.shap_explanation?.contributions as ShapContributionItem[] | undefined) ?? []
            }
          />
        ) : (
          <p className="text-xs text-[var(--text-muted)] m-0">
            Chưa có điểm dự đoán / giá trị SHAP cho đơn này trong `predictions` / `shap_values`. Khu vực này sẽ tự động hiển thị điểm rủi ro và biểu đồ SHAP sau khi huấn luyện mô hình Tuần 5–6.
          </p>
        )}
      </section>
    </div>
  )
}
