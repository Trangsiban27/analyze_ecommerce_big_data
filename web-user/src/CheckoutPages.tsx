import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { commerceApi, commerceLoginUrl } from '../../web/src/api/commerce'
import { ApiRequestError } from '../../web/src/api/client'
import type { AuthUser } from '../../web/src/types/api'
import { CommerceError, LoadingList, PageControls } from '../../web/src/components/CommerceList'
import { CommerceLoginRedirect } from '../../web/src/components/CommerceLoginRedirect'
import { Alert } from '../../web/src/components/ui/Alert'
import { Badge } from '../../web/src/components/ui/Badge'
import { Button } from '../../web/src/components/ui/Button'
import { Card } from '../../web/src/components/ui/Card'
import { Input } from '../../web/src/components/ui/Input'
import { usePagination } from '../../web/src/hooks/usePagination'
import { formatBRLMinor } from '../../web/src/lib/format'
import { commerceOrderStatusLabels } from '../../web/src/lib/labels'
import { hasRole } from './roleAccess'

const dateFormat = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'medium', timeStyle: 'short' })
const paymentStatusLabels = {
  PENDING: 'Đang chờ thanh toán',
  SUCCEEDED: 'Đã thanh toán',
  FAILED: 'Thanh toán thất bại',
  REFUNDED: 'Đã hoàn tiền',
}

export function ShopCustomer({ children }: { children: React.ReactNode }) {
  const session = useQuery({ queryKey: ['commerce-session'], queryFn: commerceApi.session })
  const location = useLocation()
  if (session.isPending) return <LoadingList />
  if (session.error && !(session.error instanceof ApiRequestError && session.error.status === 401)) {
    return <CommerceError error={session.error} retry={() => session.refetch()} />
  }
  const user = session.data?.user
  if (!user) return <CommerceLoginRedirect to={commerceLoginUrl('shop', '/shop' + location.pathname + location.search)} />
  if (!hasRole(user, 'USER')) return <CustomerAccessNotice user={user} section="Giỏ hàng và đơn mua" />
  return <>{children}</>
}

export function CustomerAccessNotice({ user, section }: {
  user: Pick<AuthUser, 'role' | 'roles'>
  section: string
}) {
  return (
    <main className="mx-auto flex min-h-[55vh] max-w-xl items-center px-4 py-10">
      <Card className="w-full space-y-4 p-6">
        <h1 className="m-0 text-xl font-bold">Chưa có quyền mua hàng</h1>
        <p className="m-0 text-sm text-[var(--text-muted)]">
          {section} chỉ dành cho tài khoản có role USER. Quyền trên máy chủ vẫn được kiểm tra cho từng thao tác.
        </p>
        <div className="flex flex-wrap gap-2">
          <Link className="sh-btn sh-btn-outline no-underline" to="/">Về cửa hàng</Link>
          {hasRole(user, 'ADMIN') && <a className="sh-btn sh-btn-outline no-underline" href="/admin/">Trang Quản trị</a>}
          {hasRole(user, 'RESEARCHER') && <a className="sh-btn sh-btn-outline no-underline" href="/admin/research/analytics/ml-r">Không gian nghiên cứu</a>}
        </div>
      </Card>
    </main>
  )
}

export function RegisterPage() {
  const registration = useMutation({ mutationFn: commerceApi.register })
  return (
    <main className="mx-auto max-w-lg">
      <Card className="space-y-4 p-5">
        <h1 className="m-0 text-2xl font-bold">Tạo tài khoản</h1>
        {registration.isSuccess ? (
          <>
            <Alert tone="info">Tài khoản đã được tạo.</Alert>
            <a className="sh-btn sh-btn-primary" href={commerceLoginUrl('shop')}>Đăng nhập</a>
          </>
        ) : (
          <form className="grid gap-3" onSubmit={(event) => {
            event.preventDefault()
            const values = new FormData(event.currentTarget)
            registration.mutate({
              name: String(values.get('name')), email: String(values.get('email')), password: String(values.get('password')),
            })
          }}>
            <label className="grid gap-1">Họ tên<Input name="name" autoComplete="name" maxLength={120} required /></label>
            <label className="grid gap-1">Email<Input name="email" type="email" autoComplete="email" maxLength={254} required /></label>
            <label className="grid gap-1">Mật khẩu (ít nhất 12 ký tự)<Input name="password" type="password" autoComplete="new-password" minLength={12} maxLength={256} required /></label>
            {registration.isError && <CommerceError error={registration.error} />}
            <Button type="submit" isLoading={registration.isPending}>Tạo tài khoản</Button>
          </form>
        )}
      </Card>
    </main>
  )
}

export function CartPage() {
  const client = useQueryClient()
  const navigate = useNavigate()
  const cart = useQuery({ queryKey: ['commerce-cart'], queryFn: commerceApi.cart })
  const addresses = useQuery({ queryKey: ['commerce-addresses'], queryFn: commerceApi.addresses })
  const [address, setAddress] = useState('')
  const [method, setMethod] = useState<'SANDBOX_SUCCESS' | 'SANDBOX_FAILURE'>('SANDBOX_SUCCESS')
  const quote = useMutation({ mutationFn: commerceApi.quote })
  const place = useMutation({
    mutationFn: ({ id, payment }: { id: string; payment: typeof method }) => commerceApi.placeOrder(id, payment),
    onSuccess: (order) => {
      void client.invalidateQueries({ queryKey: ['commerce-cart'] })
      void client.invalidateQueries({ queryKey: ['commerce-orders'] })
      navigate('/orders/' + order.order_id)
    },
  })
  const change = useMutation({
    mutationFn: async ({ sku, qty }: { sku: string; qty: number }) => {
      if (qty) await commerceApi.saveCartItem(sku, qty)
      else await commerceApi.removeCartItem(sku)
    },
    onSuccess: () => {
      quote.reset()
      place.reset()
      void client.invalidateQueries({ queryKey: ['commerce-cart'] })
    },
  })
  const snapshot = quote.data
  const empty = cart.data?.items.length === 0
  const subtotal = cart.data?.items.reduce((total, item) => total + (item.price_minor ?? 0) * item.qty, 0)
  const subtotalComplete = cart.data?.items.every((item) => item.price_minor !== null) ?? false
  const addressList = addresses.data ?? []
  const selectedAddress = addressList.find((item) => item.address_id === address)?.address_id ?? addressList[0]?.address_id ?? ''
  const checkoutBusy = quote.isPending || place.isPending

  return (
    <main className="mx-auto max-w-4xl space-y-5">
      <h1 className="m-0 text-2xl font-bold">Giỏ hàng</h1>
      {cart.isPending && <LoadingList />}
      {cart.isError && <CommerceError error={cart.error} retry={() => cart.refetch()} />}
      {change.isError && <CommerceError error={change.error} />}
      {empty && <Alert tone="info">Giỏ hàng trống. <Link to="/">Xem danh mục</Link> hoặc <Link to="/orders">xem đơn hàng</Link>.</Alert>}
      {cart.data && !empty && (
        <div className="grid gap-4 md:grid-cols-2">
          <Card className="space-y-4 p-5">
            {cart.data.items.map((item) => (
              <form key={item.sku + ':' + item.qty} className="space-y-2 border-b border-[var(--border-color)] pb-3" onSubmit={(event) => {
                event.preventDefault()
                change.mutate({ sku: item.sku, qty: Number(new FormData(event.currentTarget).get('qty')) })
              }}>
                <p className="m-0 font-semibold">{item.name ?? item.sku}</p>
                <p className="m-0 text-sm">{item.price_minor === null ? 'Sản phẩm không còn khả dụng' : formatBRLMinor(item.price_minor)}</p>
                <div className="flex flex-wrap items-end gap-2">
                  <label className="grid w-24 gap-1 text-sm">Số lượng<Input name="qty" type="number" min={1} max={99} defaultValue={item.qty} required /></label>
                  <Button size="sm" variant="outline" type="submit" disabled={!item.available || change.isPending || checkoutBusy}>Cập nhật</Button>
                  <Button size="sm" variant="ghost" type="button" disabled={change.isPending || checkoutBusy}
                          onClick={() => change.mutate({ sku: item.sku, qty: 0 })}>Xóa</Button>
                </div>
              </form>
            ))}
            <p className="m-0 font-semibold">
              Tạm tính: {subtotalComplete ? formatBRLMinor(subtotal ?? 0) : 'Chưa thể tính'}
            </p>
          </Card>
          <Card className="space-y-4 p-5">
            <h2 className="m-0 text-lg font-bold">Báo giá và giao hàng</h2>
            {addresses.isPending ? <LoadingList />
              : addresses.isError ? <CommerceError error={addresses.error} retry={() => addresses.refetch()} />
                : addressList.length === 0 ? <Link to="/account">Thêm địa chỉ giao hàng</Link>
                  : <label className="grid gap-1 text-sm">Địa chỉ
                      <select className="sh-input" value={selectedAddress} disabled={checkoutBusy} onChange={(event) => {
                        setAddress(event.target.value)
                        quote.reset()
                        place.reset()
                      }}>
                        {addressList.map((item) => <option key={item.address_id} value={item.address_id}>{item.label} · {item.city}, {item.state}</option>)}
                      </select>
                    </label>}
            <Button type="button" variant="outline" disabled={!selectedAddress || change.isPending || place.isPending}
                    isLoading={quote.isPending} onClick={() => { place.reset(); quote.mutate(selectedAddress) }}>Lấy báo giá</Button>
            {quote.isError && <CommerceError error={quote.error} />}
            {snapshot && <>
              <p className="m-0 text-sm">Phí giao: {formatBRLMinor(snapshot.shipping_minor)} · Dự kiến {dateFormat.format(new Date(snapshot.estimated_delivery_at))}</p>
              <p className="m-0 text-sm">Báo giá đến {dateFormat.format(new Date(snapshot.expires_at))}</p>
              <p className="m-0 font-bold">Tổng thanh toán: {formatBRLMinor(snapshot.total_minor)}</p>
              <label className="grid gap-1 text-sm">Thanh toán mô phỏng
                <select className="sh-input" value={method} disabled={place.isPending || place.isError}
                        onChange={(event) => setMethod(event.target.value === 'SANDBOX_FAILURE' ? 'SANDBOX_FAILURE' : 'SANDBOX_SUCCESS')}>
                  <option value="SANDBOX_SUCCESS">Mô phỏng thanh toán thành công</option>
                  <option value="SANDBOX_FAILURE">Mô phỏng thanh toán thất bại</option>
                </select>
              </label>
              <Button type="button" isLoading={place.isPending}
                      disabled={quote.isPending || change.isPending || selectedAddress !== snapshot.address.address_id}
                      onClick={() => place.mutate({ id: snapshot.quote_id, payment: method })}>
                {place.isError ? 'Thử lại đơn này' : 'Đặt hàng'}
              </Button>
              {place.isError && <CommerceError error={place.error} />}
            </>}
          </Card>
        </div>
      )}
    </main>
  )
}

export function ShopOrdersPage() {
  const pagination = usePagination()
  const { page, limit } = pagination
  const result = useQuery({ queryKey: ['commerce-orders', page, limit], queryFn: () => commerceApi.orders(page, limit) })
  return (
    <main className="mx-auto max-w-3xl space-y-4">
      <h1 className="m-0 text-2xl font-bold">Đơn mua</h1>
      {result.isPending ? <LoadingList /> : result.isError ? <CommerceError error={result.error} retry={() => result.refetch()} />
        : result.data.items.length ? result.data.items.map((order) => (
          <Card key={order.order_id} className="space-y-2 p-4">
            <Link to={order.order_id} className="font-semibold">{order.items.map((item) => item.name).join(', ')}</Link>
            <p className="m-0 text-sm">{commerceOrderStatusLabels[order.status]} · {formatBRLMinor(order.total_minor)} · {dateFormat.format(new Date(order.created_at))}</p>
          </Card>
        )) : <Alert tone="info">Bạn chưa đặt đơn hàng.</Alert>}
      <PageControls pagination={pagination} total={result.data?.total_matching} />
    </main>
  )
}

export function ShopOrderPage() {
  const { orderId = '' } = useParams()
  const client = useQueryClient()
  const result = useQuery({
    queryKey: ['commerce-order', orderId],
    queryFn: () => commerceApi.order(orderId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      if (status && ['PENDING_RESERVATION', 'PENDING_PAYMENT', 'CANCELLATION_PENDING'].includes(status)) return 1500
      return status === 'CONFIRMED' || status === 'SHIPPED' ? 5000 : false
    },
  })
  const review = useMutation({
    mutationFn: ({ score, comment }: { score: number; comment: string }) => commerceApi.review(orderId, score, comment),
    onSuccess: () => void client.invalidateQueries({ queryKey: ['commerce-order', orderId] }),
  })
  const order = result.data
  return (
    <main className="mx-auto max-w-3xl space-y-4">
      <Link to="/orders">Đơn mua</Link>
      <h1 className="m-0 text-2xl font-bold">Chi tiết đơn hàng</h1>
      {result.isPending ? <LoadingList /> : result.isError ? <CommerceError error={result.error} retry={() => result.refetch()} />
        : order && (
          <>
            <Card className="space-y-5 p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <p className="m-0 text-sm text-[var(--text-muted)]">Mã đơn hàng</p>
                  <p className="m-0 break-all font-mono text-sm">{order.order_id}</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Badge tone={order.status === 'DELIVERED' ? 'success' : order.status === 'CANCELLED' || order.status === 'PAYMENT_FAILED' ? 'warning' : 'accent'}>
                    {commerceOrderStatusLabels[order.status]}
                  </Badge>
                  <Badge tone={order.payment_status === 'SUCCEEDED' ? 'success' : order.payment_status === 'FAILED' || order.payment_status === 'REFUNDED' ? 'warning' : 'neutral'}>
                    {paymentStatusLabels[order.payment_status]}
                  </Badge>
                </div>
              </div>
              {(order.status === 'PAYMENT_FAILED' || order.failure_reason) && <Alert tone="warning">
                {order.failure_reason === 'OFFER_CHANGED' ? 'Giá hoặc sản phẩm đã thay đổi. Vui lòng tạo báo giá mới.'
                  : order.failure_reason === 'STOCK_UNAVAILABLE' ? 'Một mặt hàng không còn đủ tồn để giữ.'
                    : 'Thanh toán mô phỏng thất bại. Hàng đã được trả về kho.'}
              </Alert>}
              <dl className="m-0 grid gap-3 border-y border-[var(--border-color)] py-3 text-sm sm:grid-cols-2">
                <div><dt className="text-[var(--text-muted)]">Đặt lúc</dt><dd className="m-0 font-medium">{dateFormat.format(new Date(order.created_at))}</dd></div>
                <div><dt className="text-[var(--text-muted)]">Dự kiến giao</dt><dd className="m-0 font-medium">{dateFormat.format(new Date(order.estimated_delivery_at))}</dd></div>
                <div className="sm:col-span-2">
                  <dt className="text-[var(--text-muted)]">Địa chỉ nhận hàng</dt>
                  <dd className="m-0 mt-0.5">{order.address.street} {order.address.number}, {order.address.city} – {order.address.state} · CEP {order.address.zip_code}</dd>
                </div>
                {order.payment_id && <div className="sm:col-span-2">
                  <dt className="text-[var(--text-muted)]">Mã giao dịch sandbox</dt>
                  <dd className="m-0 break-all font-mono text-xs">{order.payment_id}</dd>
                </div>}
              </dl>

              <section aria-labelledby="receipt-items-heading" className="space-y-3">
                <h2 id="receipt-items-heading" className="m-0 text-base font-bold">Sản phẩm ({order.items.length})</h2>
                <div className="divide-y divide-[var(--border-color)]">
                  {order.items.map((item) => <article key={item.sku} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                    <div className="min-w-0">
                      <p className="m-0 font-semibold">{item.name}</p>
                      <p className="m-0 mt-1 text-xs text-[var(--text-muted)]">SKU <span className="font-mono">{item.sku}</span> · {formatBRLMinor(item.price_minor)} × {item.qty}</p>
                    </div>
                    <p className="m-0 font-semibold tabular-nums">{formatBRLMinor(item.price_minor * item.qty)}</p>
                  </article>)}
                </div>
                <dl className="m-0 space-y-2 border-t border-[var(--border-color)] pt-3 text-sm">
                  <div className="flex justify-between gap-3"><dt className="text-[var(--text-muted)]">Tiền hàng</dt><dd className="m-0 tabular-nums">{formatBRLMinor(order.items_total_minor)}</dd></div>
                  <div className="flex justify-between gap-3"><dt className="text-[var(--text-muted)]">Phí giao hàng</dt><dd className="m-0 tabular-nums">{formatBRLMinor(order.shipping_minor)}</dd></div>
                  <div className="flex justify-between gap-3 border-t border-[var(--border-color)] pt-3 text-base font-bold"><dt>Tổng thanh toán</dt><dd className="m-0 tabular-nums">{formatBRLMinor(order.total_minor)}</dd></div>
                </dl>
              </section>
            </Card>
            <Card className="p-5">
              <h2 className="m-0 text-lg font-bold">Lịch sử</h2>
              <ol className="space-y-1">{order.history.map((entry, index) =>
                <li key={entry.status + index}>{commerceOrderStatusLabels[entry.status]} · {dateFormat.format(new Date(entry.at))}</li>)}</ol>
            </Card>
            {order.status === 'DELIVERED' && <Card className="space-y-3 p-5">
              <h2 className="m-0 text-lg font-bold">Đánh giá</h2>
              {order.review ? <p>{order.review.score}/5 {order.review.comment}</p> : <form className="grid gap-2" onSubmit={(event) => {
                event.preventDefault()
                const data = new FormData(event.currentTarget)
                review.mutate({ score: Number(data.get('score')), comment: String(data.get('comment')) })
              }}>
                <label className="grid w-32 gap-1">Số sao<Input name="score" type="number" min={1} max={5} defaultValue={5} required /></label>
                <label className="grid gap-1">Nhận xét<textarea name="comment" className="sh-input" maxLength={1000} /></label>
                {review.isError && <CommerceError error={review.error} />}
                {review.isSuccess && <Alert tone="info">Đã gửi đánh giá cho đơn hàng.</Alert>}
                <Button isLoading={review.isPending} type="submit">Gửi đánh giá</Button>
              </form>}
            </Card>}
          </>
        )}
    </main>
  )
}
