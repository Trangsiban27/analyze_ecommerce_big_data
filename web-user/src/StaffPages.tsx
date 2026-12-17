import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, MapPin, PackageCheck, ShieldAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ApiRequestError } from '../../web/src/api/client'
import { commerceApi, commerceLoginUrl, logoutCommerce, type StaffOrderSummary } from '../../web/src/api/commerce'
import { CommerceError, LoadingList, PageControls } from '../../web/src/components/CommerceList'
import { CommerceLoginRedirect } from '../../web/src/components/CommerceLoginRedirect'
import { Alert } from '../../web/src/components/ui/Alert'
import { Badge } from '../../web/src/components/ui/Badge'
import { Button } from '../../web/src/components/ui/Button'
import { Card } from '../../web/src/components/ui/Card'
import { usePagination } from '../../web/src/hooks/usePagination'
import { commerceOrderStatusLabels } from '../../web/src/lib/labels'
import { formatDateTime } from '../../web/src/lib/format'
import { hasRole } from './roleAccess'

const riskStatusLabels = {
  PENDING: 'Đang chờ đánh giá',
  NOT_APPLICABLE: 'Chưa có đánh giá',
  EXPERIMENTAL: 'Đánh giá thử nghiệm',
  UNAVAILABLE: 'Đánh giá tạm thời không khả dụng',
}

export function StaffOnly({ children }: { children: ReactNode }) {
  const session = useQuery({ queryKey: ['commerce-session'], queryFn: commerceApi.session })
  const location = useLocation()

  if (session.isPending) return <LoadingList />
  if (session.error && !(session.error instanceof ApiRequestError && session.error.status === 401)) {
    return <CommerceError error={session.error} retry={() => session.refetch()} />
  }
  if (session.error instanceof ApiRequestError && session.error.status === 401) {
    return <CommerceLoginRedirect to={commerceLoginUrl('shop', '/shop' + location.pathname + location.search)} />
  }

  const user = session.data?.user
  if (!hasRole(user, 'STAFF')) {
    return (
      <main className="mx-auto flex min-h-dvh max-w-xl items-center px-4 py-10">
        <Card className="w-full space-y-4 p-6">
          <h1 className="m-0 flex items-center gap-2 text-xl font-bold">
            <ShieldAlert className="size-5 text-[var(--warning)]" aria-hidden="true" />
            Chưa có quyền Staff
          </h1>
          <p className="m-0 text-sm text-[var(--text-muted)]">
            Khu vực này dành cho tài khoản được cấp role Staff. Quyền trên máy chủ vẫn được kiểm tra cho từng đơn.
          </p>
          <Link className="sh-btn sh-btn-outline w-fit no-underline" to="/">Về cửa hàng</Link>
        </Card>
      </main>
    )
  }

  return <>{children}</>
}

export function StaffWorkspace() {
  const { orderId } = useParams()
  const navigate = useNavigate()
  const client = useQueryClient()
  const logout = useMutation({
    mutationFn: logoutCommerce,
    onSuccess: () => window.location.replace(commerceLoginUrl('shop')),
  })

  return (
    <div className="min-h-dvh bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <header className="sh-store-header sticky top-0 z-30 px-4 py-3 sm:px-6">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3">
          <Link to="/staff" className="flex items-center gap-3 text-inherit no-underline">
            <span className="inline-flex size-10 items-center justify-center rounded-xl bg-[var(--accent)] font-bold text-[var(--accent-text)]">OL</span>
            <span>
              <span className="block text-base font-bold">Olist · Giao hàng</span>
              <span className="block text-xs text-[var(--text-muted)]">Đơn được phân công cho bạn</span>
            </span>
          </Link>
          <div className="flex items-center gap-2">
            <Link to="/" className="sh-btn sh-btn-outline no-underline">Cửa hàng</Link>
            <Button type="button" variant="outline" size="sm" isLoading={logout.isPending} onClick={() => logout.mutate()}>
              Đăng xuất
            </Button>
          </div>
        </div>
      </header>
      <main id="shop-main" className="mx-auto w-full max-w-6xl space-y-5 px-4 py-6 sm:px-6">
        {logout.isError && <CommerceError error={logout.error} retry={() => logout.mutate()} />}
        {orderId ? <StaffOrderPage orderId={orderId} onDelivered={() => navigate('/staff')} /> : <StaffOrdersPage />}
      </main>
    </div>
  )
}

function StaffOrdersPage() {
  const pagination = usePagination()
  const { page, limit } = pagination
  const orders = useQuery({
    queryKey: ['staff-orders', page, limit],
    queryFn: () => commerceApi.staffOrders(page, limit),
    placeholderData: keepPreviousData,
  })

  if (orders.isPending) return <LoadingList />
  if (orders.isError) return <CommerceError error={orders.error} retry={() => orders.refetch()} />

  return (
    <section className="space-y-4" aria-labelledby="staff-orders-heading">
      <div>
        <p className="m-0 text-sm text-[var(--text-muted)]">Vận hành giao hàng</p>
        <h1 id="staff-orders-heading" className="mb-0 mt-1 text-2xl font-bold">Đơn hàng được giao</h1>
      </div>
      {orders.data.items.length === 0 ? (
        <Card className="p-6 text-sm text-[var(--text-muted)]">Hiện không có đơn hàng nào được phân công còn hiệu lực.</Card>
      ) : (
        <ul className="m-0 grid list-none gap-3 p-0 md:grid-cols-2">
          {orders.data.items.map((order) => <StaffOrderCard key={order.order_id} order={order} />)}
        </ul>
      )}
      <PageControls pagination={pagination} total={orders.data.total_matching} />
    </section>
  )
}

function StaffOrderCard({ order }: { order: StaffOrderSummary }) {
  return (
    <li>
      <Link to={'/staff/' + encodeURIComponent(order.order_id)} className="sh-card block space-y-3 p-4 text-inherit no-underline transition hover:border-[var(--accent)]">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <span className="break-all font-mono text-sm font-semibold">{order.order_id}</span>
          <Badge tone={order.status === 'SHIPPED' ? 'success' : 'accent'}>{commerceOrderStatusLabels[order.status]}</Badge>
        </div>
        <div className="grid gap-1 text-sm text-[var(--text-muted)] sm:grid-cols-2">
          <span>Đơn tạo: {formatDateTime(order.created_at)}</span>
          <span>Hẹn giao: {formatDateTime(order.estimated_delivery_at)}</span>
          <span>{order.item_count} dòng sản phẩm</span>
          <span>Assignment đến: {formatDateTime(order.assignment_expires_at)}</span>
        </div>
        <span className="inline-flex items-center gap-1 text-sm font-semibold text-[var(--accent)]">Mở thông tin giao hàng <ArrowLeft className="size-4 rotate-180" aria-hidden="true" /></span>
      </Link>
    </li>
  )
}

function StaffOrderPage({ orderId, onDelivered }: { orderId: string; onDelivered: () => void }) {
  const client = useQueryClient()
  const orderQuery = useQuery({
    queryKey: ['staff-order', orderId],
    queryFn: () => commerceApi.staffOrder(orderId),
  })
  const order = orderQuery.data
  const risk = useQuery({
    queryKey: ['staff-order-risk', orderId],
    queryFn: () => commerceApi.staffOrderRisk(orderId),
    enabled: Boolean(order && order.status !== 'DELIVERED'),
  })
  const transition = useMutation({
    mutationFn: (action: 'ship' | 'deliver') => commerceApi.staffFulfillment(orderId, action),
    onSuccess: async (updated) => {
      client.setQueryData(['staff-order', orderId], updated)
      await client.invalidateQueries({ queryKey: ['staff-orders'] })
      if (updated.status === 'DELIVERED') onDelivered()
    },
  })

  if (orderQuery.isPending) return <LoadingList />
  if (orderQuery.isError) return <CommerceError error={orderQuery.error} retry={() => orderQuery.refetch()} />
  if (!order) {
    return (
      <section className="mx-auto max-w-2xl space-y-4" aria-labelledby="staff-order-missing-heading">
        <Link to="/staff" className="inline-flex items-center gap-1 text-sm font-semibold text-[var(--accent)] no-underline">
          <ArrowLeft className="size-4" aria-hidden="true" /> Danh sách đơn
        </Link>
        <Alert
          tone="warning"
          title="Không tìm thấy đơn được phân công"
          description="Đơn có thể đã được thu hồi hoặc assignment không còn hiệu lực. Tải lại danh sách để kiểm tra các đơn hiện có."
        />
      </section>
    )
  }

  const canShip = order.status === 'CONFIRMED'
  const canDeliver = order.status === 'SHIPPED'
  return (
    <section className="space-y-4" aria-labelledby="staff-order-heading">
      <Link to="/staff" className="inline-flex items-center gap-1 text-sm font-semibold text-[var(--accent)] no-underline">
        <ArrowLeft className="size-4" aria-hidden="true" /> Danh sách đơn
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="m-0 text-sm text-[var(--text-muted)]">Chi tiết đơn giao</p>
          <h1 id="staff-order-heading" className="mb-1 mt-1 text-2xl font-bold">Đơn hàng được phân công</h1>
          <p className="m-0 break-all font-mono text-sm">{order.order_id}</p>
        </div>
        <Badge tone={order.status === 'SHIPPED' ? 'success' : order.status === 'DELIVERED' ? 'neutral' : 'accent'}>
          {commerceOrderStatusLabels[order.status]}
        </Badge>
      </div>

      {transition.isError && <CommerceError error={transition.error} />}
      {transition.isSuccess && <Alert tone="info">Trạng thái giao hàng đã được cập nhật.</Alert>}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="space-y-3 p-5">
          <h2 className="m-0 flex items-center gap-2 text-lg font-bold"><MapPin className="size-5 text-[var(--accent)]" aria-hidden="true" /> Người nhận và địa chỉ</h2>
          <p className="m-0 font-semibold">{order.address.recipient_name || 'Chưa có tên người nhận'}</p>
          <p className="m-0 text-sm">{order.address.recipient_phone || 'Chưa có số điện thoại'}</p>
          <p className="m-0 text-sm leading-relaxed text-[var(--text-muted)]">
            {order.address.street} {order.address.number}<br />{order.address.city} · {order.address.state}<br />CEP {order.address.zip_code}
          </p>
          {order.address.delivery_instructions && (
            <p className="m-0 rounded-lg bg-[var(--bg-subtle)] p-3 text-sm">Chỉ dẫn: {order.address.delivery_instructions}</p>
          )}
        </Card>

        <Card className="space-y-3 p-5">
          <h2 className="m-0 flex items-center gap-2 text-lg font-bold"><PackageCheck className="size-5 text-[var(--accent)]" aria-hidden="true" /> Hàng cần giao</h2>
          <ul className="m-0 list-none divide-y divide-[var(--border-color)] p-0">
            {order.items.map((item, index) => (
              <li key={`${item.sku}-${index}`} className="flex flex-wrap justify-between gap-2 py-2 text-sm">
                <span>{item.name} <span className="font-mono text-xs text-[var(--text-muted)]">{item.sku}</span></span>
                <strong>× {item.qty}</strong>
              </li>
            ))}
          </ul>
          <p className="m-0 text-xs text-[var(--text-muted)]">
            Hẹn giao {formatDateTime(order.estimated_delivery_at)} · phân công đến {formatDateTime(order.assignment_expires_at)}
          </p>
        </Card>
      </div>

      <Card className="space-y-2 p-5">
        <h2 className="m-0 text-lg font-bold">Tín hiệu rủi ro</h2>
        {order.status === 'DELIVERED' ? <p className="m-0 text-sm text-[var(--text-muted)]">Đơn đã giao; quyền xem tín hiệu assignment đã kết thúc.</p>
          : risk.isPending ? <p className="m-0 text-sm text-[var(--text-muted)]">Đang tải tóm tắt…</p>
            : risk.isError ? <CommerceError error={risk.error} retry={() => risk.refetch()} />
              : !risk.data ? <p className="m-0 text-sm text-[var(--text-muted)]">Chưa có dữ liệu tín hiệu rủi ro cho đơn này.</p>
                : <div className="flex flex-wrap items-center gap-2">
                <Badge tone={risk.data.risk_status === 'UNAVAILABLE' ? 'warning' : 'neutral'}>
                  {riskStatusLabels[risk.data.risk_status]}
                </Badge>
                {risk.data.reason_code && <span className="font-mono text-xs text-[var(--text-muted)]">{risk.data.reason_code}</span>}
                {risk.data.assessed_at && <span className="text-xs text-[var(--text-muted)]">Cập nhật {formatDateTime(risk.data.assessed_at)}</span>}
              </div>}
      </Card>

      {order.status === 'DELIVERED' && <Alert tone="info">Đơn này đã hoàn tất và không còn trong danh sách assignment đang hoạt động.</Alert>}
      <div className="flex flex-wrap gap-2">
        {canShip && <Button type="button" isLoading={transition.isPending} onClick={() => transition.mutate('ship')}>Xác nhận đã gửi hàng</Button>}
        {canDeliver && <Button type="button" isLoading={transition.isPending} onClick={() => transition.mutate('deliver')}>Xác nhận đã giao</Button>}
      </div>
      {!canShip && !canDeliver && order.status !== 'DELIVERED' && (
        <p className="m-0 text-sm text-[var(--text-muted)]">Không có thao tác giao hàng nào khả dụng ở trạng thái này.</p>
      )}
    </section>
  )
}

