import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Copy, Info, Package, Search, ShoppingCart, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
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

function shortSku(value: string, head = 6, tail = 4): string {
  if (value.length <= head + tail + 2) return value
  return `${value.slice(0, head)}…${value.slice(-tail)}`
}

function itemMonogram(label: string): string {
  const words = label.trim().split(/\s+/).filter(Boolean)
  if (words.length >= 2) return `${words[0][0] ?? ''}${words[1][0] ?? ''}`.toUpperCase()
  return label.trim().slice(0, 2).toUpperCase() || 'SP'
}

export function CustomerAccessNotice({ user, section }: {
  user: Pick<AuthUser, 'role' | 'roles'>
  section: string
}) {
  const location = useLocation()
  const activeRoles = user.roles?.length ? user.roles.join(', ') : user.role
  return (
    <main className="mx-auto flex min-h-[58vh] max-w-lg items-center px-4 py-10">
      <Card className="w-full p-7 flex flex-col gap-4">
        <div className="flex items-start gap-3">
          <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-sky-500/10 text-sky-700 dark:text-sky-300">
            <Info className="h-5 w-5" aria-hidden="true" />
          </span>
          <div className="flex flex-col gap-1">
            <h1 className="m-0 text-lg font-extrabold">Tài khoản này chưa có quyền mua hàng</h1>
            <p className="m-0 text-xs leading-relaxed text-[var(--text-muted)]">
              Bạn đang đăng nhập với quyền <strong>{activeRoles}</strong>. {section} chỉ dành cho tài khoản có role{' '}
              <code>USER</code> để tách biệt rõ vận hành và mua sắm. Quyền trên máy chủ vẫn được kiểm tra cho từng thao tác.
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <a
            className="sh-btn sh-btn-primary min-block-size-[2.15rem] px-3 text-xs no-underline"
            href={commerceLoginUrl('shop', '/shop' + location.pathname + location.search)}
          >
            Đăng nhập tài khoản mua
          </a>
          <Link className="sh-btn sh-btn-outline min-block-size-[2.15rem] px-3 text-xs no-underline" to="/">
            Về cửa hàng
          </Link>
          {hasRole(user, 'ADMIN') && (
            <a className="sh-btn sh-btn-outline min-block-size-[2.15rem] px-3 text-xs no-underline" href="/admin/dashboard">
              Trang Quản trị
            </a>
          )}
          {hasRole(user, 'RESEARCHER') && (
            <a className="sh-btn sh-btn-outline min-block-size-[2.15rem] px-3 text-xs no-underline" href="/admin/research/analytics/ml-r">
              Không gian nghiên cứu
            </a>
          )}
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
  const cartItems = cart.data?.items ?? []
  const empty = cart.data !== undefined && cartItems.length === 0
  const totalQty = cartItems.reduce((total, item) => total + item.qty, 0)
  const subtotal = cartItems.reduce((total, item) => total + (item.price_minor ?? 0) * item.qty, 0)
  const subtotalComplete = cartItems.every((item) => item.price_minor !== null)
  const addressList = addresses.data ?? []
  const selectedAddress =
    addressList.find((item) => item.address_id === address)?.address_id ??
    addressList[0]?.address_id ??
    ''
  const checkoutBusy = quote.isPending || place.isPending
  const quoteActive = Boolean(snapshot && selectedAddress === snapshot.address.address_id)

  return (
    <main className="mx-auto max-w-[1200px] flex flex-col gap-5">
      {/* Header & 3-step Checkout Indicator */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-1">
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--accent)] no-underline hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Tiếp tục mua sắm</span>
          </Link>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="m-0 text-2xl font-extrabold tracking-tight">Giỏ hàng</h1>
            {cart.data && !empty ? (
              <Badge tone="neutral" className="tabular-nums">
                {totalQty} sản phẩm
              </Badge>
            ) : null}
          </div>
        </div>

        {!empty ? (
          <ol className="m-0 p-0 list-none flex flex-wrap items-center gap-2.5">
            <li className={`sh-step-node ${quoteActive ? 'is-done' : 'is-active'}`}>
              <span className="sh-step-num">1</span>
              <span>Giỏ hàng</span>
            </li>
            <li aria-hidden="true" className="h-px w-6 bg-[var(--border-strong)]" />
            <li className={`sh-step-node ${quoteActive ? 'is-active' : ''}`}>
              <span className="sh-step-num">2</span>
              <span>Báo giá &amp; giao hàng</span>
            </li>
            <li aria-hidden="true" className="h-px w-6 bg-[var(--border-strong)]" />
            <li className="sh-step-node">
              <span className="sh-step-num">3</span>
              <span>Đặt hàng</span>
            </li>
          </ol>
        ) : null}
      </div>

      {cart.isPending ? <LoadingList /> : null}
      {cart.isError ? <CommerceError error={cart.error} retry={() => cart.refetch()} /> : null}
      {change.isError ? <CommerceError error={change.error} /> : null}

      {/* Empty Cart State */}
      {empty ? (
        <div className="mx-auto w-full max-w-lg py-8">
          <Card className="p-8 text-center flex flex-col items-center gap-3">
            <span className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--warm-surface)] text-[var(--accent)]">
              <ShoppingCart className="h-6 w-6" aria-hidden="true" />
            </span>
            <h2 className="m-0 text-xl font-extrabold">Giỏ hàng đang trống</h2>
            <p className="m-0 max-w-sm text-xs text-[var(--text-muted)]">
              Chọn sản phẩm từ danh mục Olist Shop để thêm vào giỏ, tính phí giao hàng theo địa chỉ và đặt đơn nhanh chóng.
            </p>
            <div className="flex flex-wrap justify-center gap-2 pt-1">
              <Link to="/" className="sh-btn sh-btn-primary min-block-size-[2.15rem] px-3.5 text-xs no-underline">
                Khám phá sản phẩm
              </Link>
              <Link to="/orders" className="sh-btn sh-btn-outline min-block-size-[2.15rem] px-3.5 text-xs no-underline">
                Xem đơn đã đặt
              </Link>
            </div>
          </Card>
        </div>
      ) : null}

      {/* Filled Cart: 7/5 Asymmetric Layout */}
      {cart.data && !empty ? (
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Left: Cart Items List */}
          <div className="lg:col-span-7 flex flex-col gap-3">
            <Card className="overflow-hidden p-0 flex flex-col">
              <div className="flex items-center justify-between gap-2 border-b border-[var(--border-color)] bg-[var(--bg-subtle)] px-5 py-3">
                <span className="text-xs font-bold uppercase tracking-wide text-[var(--text-muted)]">
                  Sản phẩm trong giỏ
                </span>
                <span className="text-xs tabular-nums text-[var(--text-muted)]">
                  {cartItems.length} SKU
                </span>
              </div>

              <div className="flex flex-col divide-y divide-[var(--border-color)]">
                {cartItems.map((item) => {
                  const unavailable = item.price_minor === null
                  const outOfStock = item.available <= 0
                  const overStock = !outOfStock && item.qty > item.available
                  const displayName = item.name ?? item.sku
                  const lineTotal = item.price_minor === null ? null : item.price_minor * item.qty
                  return (
                    <article
                      key={item.sku}
                      className="flex flex-wrap sm:flex-nowrap items-center gap-3.5 px-5 py-4"
                    >
                      <span
                        aria-hidden="true"
                        className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-[var(--accent)]/30 bg-[var(--warm-surface)] text-xs font-extrabold text-[var(--accent)]"
                      >
                        {itemMonogram(displayName)}
                      </span>

                      <div className="min-w-0 flex-1 flex flex-col gap-0.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <strong className="text-sm leading-snug">{displayName}</strong>
                          {unavailable ? (
                            <Badge tone="warning" className="px-1.5 py-0 text-[10px]">
                              Không khả dụng
                            </Badge>
                          ) : outOfStock ? (
                            <Badge tone="warning" className="px-1.5 py-0 text-[10px]">
                              Hết hàng
                            </Badge>
                          ) : (
                            <Badge
                              tone={item.available <= 5 ? 'warning' : 'success'}
                              className="px-1.5 py-0 text-[10px]"
                            >
                              Còn {item.available}
                            </Badge>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-2 text-[11px] text-[var(--text-muted)]">
                          <span className="font-mono" title={item.sku}>
                            SKU: {shortSku(item.sku)}
                          </span>
                          <span aria-hidden="true">·</span>
                          <span className="tabular-nums">
                            {item.price_minor === null
                              ? 'Sản phẩm không còn mở bán'
                              : `${formatBRLMinor(item.price_minor)} / SP`}
                          </span>
                        </div>
                        {overStock ? (
                          <span className="text-[11px] font-medium text-[var(--warning)]">
                            Số lượng trong giỏ vượt quá tồn kho hiện tại ({item.available}).
                          </span>
                        ) : null}
                      </div>

                      <div className="flex w-full sm:w-auto shrink-0 items-center justify-between sm:justify-end gap-3">
                        <div className="sh-qty-box" role="group" aria-label={`Số lượng ${displayName}`}>
                          <button
                            type="button"
                            className="sh-qty-btn"
                            aria-label={`Giảm số lượng ${displayName}`}
                            disabled={item.qty <= 1 || change.isPending || checkoutBusy}
                            onClick={() => change.mutate({ sku: item.sku, qty: Math.max(1, item.qty - 1) })}
                          >
                            −
                          </button>
                          <span className="sh-qty-val">{item.qty}</span>
                          <button
                            type="button"
                            className="sh-qty-btn"
                            aria-label={`Tăng số lượng ${displayName}`}
                            disabled={unavailable || outOfStock || item.qty >= Math.min(99, item.available) || change.isPending || checkoutBusy}
                            onClick={() => change.mutate({ sku: item.sku, qty: item.qty + 1 })}
                          >
                            +
                          </button>
                        </div>

                        <div className="min-w-[92px] text-right flex flex-col items-end gap-0.5">
                          <span className="text-sm font-extrabold tabular-nums">
                            {lineTotal === null ? '—' : formatBRLMinor(lineTotal)}
                          </span>
                          <button
                            type="button"
                            disabled={change.isPending || checkoutBusy}
                            onClick={() => change.mutate({ sku: item.sku, qty: 0 })}
                            className="inline-flex items-center gap-1 rounded-md border border-transparent bg-transparent px-1.5 py-0.5 text-[11px] font-semibold text-[var(--error)] cursor-pointer hover:border-[var(--error-border)] hover:bg-[var(--error-bg)] disabled:opacity-40"
                          >
                            <Trash2 className="h-3 w-3" aria-hidden="true" />
                            <span>Xóa</span>
                          </button>
                        </div>
                      </div>
                    </article>
                  )
                })}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-color)] bg-[var(--bg-subtle)] px-5 py-3.5 text-sm">
                <span className="text-[var(--text-muted)]">Tạm tính tiền hàng (chưa gồm phí giao)</span>
                <strong className="text-lg font-extrabold tabular-nums">
                  {subtotalComplete ? formatBRLMinor(subtotal) : 'Chưa thể tính'}
                </strong>
              </div>
            </Card>

            <div className="rounded-xl border border-sky-500/30 bg-sky-500/10 px-4 py-2.5 text-xs text-sky-800 dark:text-sky-200">
              Khi bạn thay đổi số lượng hoặc địa chỉ nhận hàng, hệ thống sẽ yêu cầu{' '}
              <strong>lấy báo giá mới</strong> để chốt chính xác phí vận chuyển.
            </div>
          </div>

          {/* Right: Sticky Quote & Checkout Card */}
          <aside className="lg:col-span-5 lg:sticky lg:top-[84px]">
            <Card className="p-5 flex flex-col gap-4">
              <div className="flex items-center justify-between gap-2">
                <h2 className="m-0 text-base font-extrabold">Báo giá &amp; thanh toán</h2>
                <Badge tone={quoteActive ? 'success' : 'neutral'}>
                  {quoteActive ? 'Đã báo giá' : 'Chưa báo giá'}
                </Badge>
              </div>

              {/* Address Selection Cards */}
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="font-bold">1. Địa chỉ giao hàng</span>
                  <Link to="/account" className="font-semibold text-[var(--accent)] no-underline hover:underline">
                    Quản lý địa chỉ →
                  </Link>
                </div>

                {addresses.isPending ? (
                  <LoadingList />
                ) : addresses.isError ? (
                  <CommerceError error={addresses.error} retry={() => addresses.refetch()} />
                ) : addressList.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-subtle)] p-3.5 text-xs flex flex-col gap-2">
                    <span className="text-[var(--text-muted)]">Bạn chưa có địa chỉ giao hàng nào.</span>
                    <Link to="/account" className="font-semibold text-[var(--accent)] no-underline hover:underline">
                      Thêm địa chỉ giao hàng →
                    </Link>
                  </div>
                ) : (
                  <div className="flex flex-col gap-2">
                    {addressList.map((item) => {
                      const active = item.address_id === selectedAddress
                      return (
                        <label
                          key={item.address_id}
                          className={`sh-choice-card ${active ? 'is-active' : ''}`}
                        >
                          <input
                            type="radio"
                            name="delivery-address"
                            value={item.address_id}
                            checked={active}
                            disabled={checkoutBusy}
                            onChange={() => {
                              setAddress(item.address_id)
                              quote.reset()
                              place.reset()
                            }}
                            className="mt-0.5 h-4 w-4 accent-[var(--accent)] cursor-pointer shrink-0"
                          />
                          <div className="min-w-0 flex flex-col gap-0.5 text-xs">
                            <strong>{item.label}</strong>
                            <span className="text-[var(--text-muted)]">
                              {item.street} {item.number}, {item.city} – {item.state} · CEP {item.zip_code}
                            </span>
                          </div>
                        </label>
                      )
                    })}
                  </div>
                )}
              </div>

              <Button
                type="button"
                variant="outline"
                className="w-full"
                disabled={!selectedAddress || change.isPending || place.isPending}
                isLoading={quote.isPending}
                onClick={() => {
                  place.reset()
                  quote.mutate(selectedAddress)
                }}
              >
                {quoteActive ? 'Cập nhật báo giá giao hàng' : 'Lấy báo giá giao hàng'}
              </Button>

              {quote.isError ? <CommerceError error={quote.error} /> : null}

              {/* Quote Breakdown & Sandbox Payment */}
              {snapshot && quoteActive ? (
                <div className="border-t border-[var(--border-color)] pt-3.5 flex flex-col gap-3.5">
                  <dl className="m-0 rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)] p-3.5 flex flex-col gap-2 text-xs">
                    <div className="flex justify-between gap-2">
                      <dt className="text-[var(--text-muted)]">Tạm tính tiền hàng</dt>
                      <dd className="m-0 font-semibold tabular-nums">
                        {formatBRLMinor(snapshot.items_total_minor)}
                      </dd>
                    </div>
                    <div className="flex justify-between gap-2">
                      <dt className="text-[var(--text-muted)]">Phí giao hàng</dt>
                      <dd className="m-0 font-semibold tabular-nums">
                        {formatBRLMinor(snapshot.shipping_minor)}
                      </dd>
                    </div>
                    <div className="flex justify-between gap-2">
                      <dt className="text-[var(--text-muted)]">Dự kiến giao</dt>
                      <dd className="m-0 font-semibold tabular-nums">
                        {dateFormat.format(new Date(snapshot.estimated_delivery_at))}
                      </dd>
                    </div>
                    <div className="flex justify-between gap-2">
                      <dt className="text-[var(--text-muted)]">Báo giá hiệu lực đến</dt>
                      <dd className="m-0 text-[var(--text-muted)] tabular-nums">
                        {dateFormat.format(new Date(snapshot.expires_at))}
                      </dd>
                    </div>
                    <div className="flex justify-between gap-2 border-t border-[var(--border-color)] pt-2 text-sm font-extrabold">
                      <dt>Tổng thanh toán</dt>
                      <dd className="m-0 text-base tabular-nums text-[var(--accent)]">
                        {formatBRLMinor(snapshot.total_minor)}
                      </dd>
                    </div>
                  </dl>

                  <div className="flex flex-col gap-2">
                    <span className="text-xs font-bold">2. Phương thức thanh toán (mô phỏng sandbox)</span>
                    <label className={`sh-choice-card ${method === 'SANDBOX_SUCCESS' ? 'is-active' : ''}`}>
                      <input
                        type="radio"
                        name="sandbox-payment"
                        value="SANDBOX_SUCCESS"
                        checked={method === 'SANDBOX_SUCCESS'}
                        disabled={place.isPending || place.isError}
                        onChange={() => setMethod('SANDBOX_SUCCESS')}
                        className="mt-0.5 h-4 w-4 accent-[var(--accent)] cursor-pointer shrink-0"
                      />
                      <div className="flex flex-col gap-0.5 text-xs">
                        <strong>Mô phỏng thanh toán thành công</strong>
                        <span className="text-[var(--text-muted)]">
                          Xác nhận đơn ngay (<code>SANDBOX_SUCCESS</code>)
                        </span>
                      </div>
                    </label>
                    <label className={`sh-choice-card ${method === 'SANDBOX_FAILURE' ? 'is-active' : ''}`}>
                      <input
                        type="radio"
                        name="sandbox-payment"
                        value="SANDBOX_FAILURE"
                        checked={method === 'SANDBOX_FAILURE'}
                        disabled={place.isPending || place.isError}
                        onChange={() => setMethod('SANDBOX_FAILURE')}
                        className="mt-0.5 h-4 w-4 accent-[var(--accent)] cursor-pointer shrink-0"
                      />
                      <div className="flex flex-col gap-0.5 text-xs">
                        <strong>Mô phỏng thanh toán thất bại</strong>
                        <span className="text-[var(--text-muted)]">
                          Kiểm thử hoàn tồn kho tự động (<code>SANDBOX_FAILURE</code>)
                        </span>
                      </div>
                    </label>
                  </div>

                  <Button
                    type="button"
                    className="w-full"
                    isLoading={place.isPending}
                    disabled={quote.isPending || change.isPending || !quoteActive}
                    onClick={() => place.mutate({ id: snapshot.quote_id, payment: method })}
                  >
                    {place.isError ? 'Thử lại đơn này' : 'Xác nhận đặt hàng'}
                  </Button>

                  {place.isError ? <CommerceError error={place.error} /> : null}
                </div>
              ) : null}
            </Card>
          </aside>
        </section>
      ) : null}
    </main>
  )
}

type OrderFilterTab = 'all' | 'CONFIRMED' | 'SHIPPED' | 'DELIVERED' | 'ISSUE'
type OrderSort = 'newest' | 'total_desc'

function orderStatusBadgeTone(status: string) {
  if (status === 'DELIVERED') return 'success' as const
  if (status === 'SHIPPED') return 'warning' as const
  if (status === 'PAYMENT_FAILED' || status === 'CANCELLED' || status === 'CANCELLATION_PENDING') {
    return 'error' as const
  }
  return 'accent' as const
}

function orderProgressStep(status: string): number {
  if (status === 'DELIVERED') return 3
  if (status === 'SHIPPED') return 2
  if (status === 'CONFIRMED') return 1
  return 0
}

function paymentBadgeTone(status: string) {
  if (status === 'SUCCEEDED') return 'success' as const
  if (status === 'FAILED') return 'error' as const
  if (status === 'REFUNDED') return 'warning' as const
  return 'neutral' as const
}

export function ShopOrdersPage() {
  const pagination = usePagination()
  const { page, limit } = pagination
  const [tab, setTab] = useState<OrderFilterTab>('all')
  const [searchQuery, setSearchQuery] = useState('')
  const [sort, setSort] = useState<OrderSort>('newest')
  const [toast, setToast] = useState<string | null>(null)

  useEffect(() => {
    if (!toast) return
    const timer = window.setTimeout(() => setToast(null), 2400)
    return () => window.clearTimeout(timer)
  }, [toast])

  const result = useQuery({
    queryKey: ['commerce-orders', page, limit],
    queryFn: () => commerceApi.orders(page, limit),
  })

  const pageItems = useMemo(() => result.data?.items ?? [], [result.data?.items])
  const totalMatching = result.data?.total_matching ?? null
  const partialScope = totalMatching !== null && totalMatching > pageItems.length

  const counts = useMemo(() => {
    let confirmed = 0
    let shipped = 0
    let delivered = 0
    let issue = 0
    for (const order of pageItems) {
      if (order.status === 'CONFIRMED') confirmed += 1
      else if (order.status === 'SHIPPED') shipped += 1
      else if (order.status === 'DELIVERED') delivered += 1
      else if (
        order.status === 'PAYMENT_FAILED' ||
        order.status === 'CANCELLED' ||
        order.status === 'CANCELLATION_PENDING'
      ) {
        issue += 1
      }
    }
    return { all: pageItems.length, confirmed, shipped, delivered, issue }
  }, [pageItems])

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    const list = pageItems.filter((order) => {
      if (tab === 'ISSUE') {
        if (
          order.status !== 'PAYMENT_FAILED' &&
          order.status !== 'CANCELLED' &&
          order.status !== 'CANCELLATION_PENDING'
        ) {
          return false
        }
      } else if (tab !== 'all' && order.status !== tab) {
        return false
      }
      if (q) {
        const hay = `${order.order_id} ${order.items.map((item) => item.name).join(' ')}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
    const sorted = [...list]
    if (sort === 'total_desc') {
      sorted.sort((a, b) => b.total_minor - a.total_minor)
    } else {
      sorted.sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
    }
    return sorted
  }, [pageItems, tab, searchQuery, sort])

  const kpis: Array<{ key: OrderFilterTab; label: string; count: number; note: string }> = [
    { key: 'all', label: 'Tất cả đơn', count: counts.all, note: partialScope ? `Trang ${page}` : 'Tổng đơn hiện có' },
    { key: 'CONFIRMED', label: 'Chờ bàn giao', count: counts.confirmed, note: 'Shop đang chuẩn bị' },
    { key: 'SHIPPED', label: 'Đang giao', count: counts.shipped, note: 'Theo dõi hành trình' },
    { key: 'DELIVERED', label: 'Đã giao', count: counts.delivered, note: 'Có thể đánh giá' },
  ]

  const tabs: Array<{ key: OrderFilterTab; label: string; count: number }> = [
    { key: 'all', label: 'Tất cả', count: counts.all },
    { key: 'CONFIRMED', label: 'Đã xác nhận', count: counts.confirmed },
    { key: 'SHIPPED', label: 'Đang giao', count: counts.shipped },
    { key: 'DELIVERED', label: 'Đã giao', count: counts.delivered },
    { key: 'ISSUE', label: 'Lỗi TT / Hủy', count: counts.issue },
  ]

  return (
    <main className="mx-auto max-w-[1120px] flex flex-col gap-4">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--accent)] no-underline hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Tiếp tục mua sắm</span>
          </Link>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="m-0 text-2xl font-extrabold tracking-tight">Đơn mua của tôi</h1>
            {result.data ? (
              <Badge tone="neutral" className="tabular-nums">
                {totalMatching ?? pageItems.length} đơn
              </Badge>
            ) : null}
          </div>
          <p className="m-0 text-xs text-[var(--text-muted)]">
            Theo dõi trạng thái giao hàng, kiểm tra thanh toán và đánh giá sau khi nhận đơn.
          </p>
        </div>

        <Link
          to="/cart"
          className="sh-btn sh-btn-outline min-block-size-[2rem] px-3 text-xs no-underline"
        >
          Xem giỏ hàng
        </Link>
      </div>

      {result.isPending ? (
        <LoadingList />
      ) : result.isError ? (
        <CommerceError error={result.error} retry={() => result.refetch()} />
      ) : pageItems.length === 0 ? (
        <div className="mx-auto w-full max-w-lg py-8">
          <Card className="p-8 text-center flex flex-col items-center gap-3">
            <span className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--warm-surface)] text-[var(--accent)]">
              <Package className="h-6 w-6" aria-hidden="true" />
            </span>
            <h2 className="m-0 text-xl font-extrabold">Bạn chưa có đơn mua nào</h2>
            <p className="m-0 max-w-sm text-xs text-[var(--text-muted)]">
              Khám phá danh mục sản phẩm Olist Shop để đặt đơn đầu tiên và theo dõi hành trình giao hàng tại đây.
            </p>
            <Link to="/" className="sh-btn sh-btn-primary min-block-size-[2.15rem] px-3.5 text-xs no-underline">
              Khám phá sản phẩm
            </Link>
          </Card>
        </div>
      ) : (
        <>
          {/* 4 Quick KPI Filter Cards */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {kpis.map((k) => (
              <button
                key={k.key}
                type="button"
                className="kpi-filter-card flex flex-col gap-0.5 text-left"
                aria-pressed={tab === k.key}
                onClick={() => setTab(k.key)}
              >
                <span className="text-[11px] font-semibold text-[var(--text-muted)]">{k.label}</span>
                <strong className="text-2xl font-extrabold tabular-nums">{k.count}</strong>
                <span className="text-[11px] text-[var(--text-muted)]">{k.note}</span>
              </button>
            ))}
          </div>

          {/* Filter Bar */}
          <Card className="overflow-hidden p-0">
            <div role="tablist" aria-label="Lọc trạng thái đơn mua" className="sc-status-tablist border-b border-[var(--border-color)]">
              {tabs.map((item) => (
                <button
                  key={item.key}
                  type="button"
                  role="tab"
                  aria-selected={tab === item.key}
                  className="sc-status-tab"
                  onClick={() => setTab(item.key)}
                >
                  <span>{item.label}</span>
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold tabular-nums ${
                      tab === item.key
                        ? 'bg-[var(--warm-accent)] text-[var(--accent)]'
                        : 'bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                    }`}
                  >
                    {item.count}
                  </span>
                </button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2 bg-[var(--bg-subtle)]/60 px-4 py-3">
              <div className="relative flex-1 min-w-[200px]">
                <Search
                  aria-hidden="true"
                  className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]"
                />
                <input
                  type="search"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Tìm theo mã đơn hoặc tên sản phẩm…"
                  aria-label="Tìm kiếm đơn mua"
                  className="sh-input min-block-size-[2.15rem] w-full pl-8 pr-3 text-xs"
                />
              </div>
              <select
                value={sort}
                onChange={(e) => setSort(e.target.value as OrderSort)}
                aria-label="Sắp xếp đơn mua"
                className="sh-input min-block-size-[2.15rem] w-auto pr-7 text-xs"
              >
                <option value="newest">Mới nhất</option>
                <option value="total_desc">Giá trị cao nhất</option>
              </select>
            </div>
            {partialScope ? (
              <div className="border-t border-[var(--border-color)] bg-[var(--warning-bg)]/60 px-4 py-1.5 text-[11px] text-[var(--warning)]">
                Thẻ đếm &amp; bộ lọc đang áp dụng trên trang {page} ({pageItems.length}/{totalMatching} đơn).
              </div>
            ) : null}
          </Card>

          {/* Order Cards */}
          {filteredItems.length === 0 ? (
            <Card className="p-8 text-center text-xs text-[var(--text-muted)]">
              Không có đơn mua nào khớp bộ lọc hiện tại.
            </Card>
          ) : (
            <div className="flex flex-col gap-3">
              {filteredItems.map((order) => {
                const shownItems = order.items.slice(0, 2)
                const extra = order.items.length - shownItems.length
                const firstItem = order.items[0]
                const step = orderProgressStep(order.status)

                return (
                  <Card key={order.order_id} className="overflow-hidden p-0 flex flex-col">
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-color)] bg-[var(--bg-subtle)]/70 px-5 py-2.5">
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <button
                          type="button"
                          className="sh-chip-copy py-0.5 px-2 text-[11px]"
                          title={order.order_id}
                          onClick={() => {
                            void navigator.clipboard?.writeText(order.order_id)
                            setToast(`Đã sao chép mã đơn ${shortSku(order.order_id, 8, 4)}.`)
                          }}
                        >
                          <span>{shortSku(order.order_id, 8, 4)}</span>
                          <Copy className="h-3 w-3" aria-hidden="true" />
                        </button>
                        <span className="tabular-nums text-[var(--text-muted)]">
                          {dateFormat.format(new Date(order.created_at))}
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge tone={orderStatusBadgeTone(order.status)}>
                          {commerceOrderStatusLabels[order.status]}
                        </Badge>
                        <Badge tone={paymentBadgeTone(order.payment_status)}>
                          {paymentStatusLabels[order.payment_status]}
                        </Badge>
                      </div>
                    </div>

                    <div className="px-5 py-3.5 flex flex-col gap-2.5">
                      {shownItems.map((item) => (
                        <div key={item.sku} className="flex items-center gap-3">
                          <span
                            aria-hidden="true"
                            className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[var(--accent)]/30 bg-[var(--warm-surface)] text-[11px] font-extrabold text-[var(--accent)]"
                          >
                            {itemMonogram(item.name)}
                          </span>
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-sm font-bold">{item.name}</div>
                            <div className="tabular-nums text-[11px] text-[var(--text-muted)]">
                              SL {item.qty} × {formatBRLMinor(item.price_minor)}
                            </div>
                          </div>
                          <div className="shrink-0 tabular-nums text-sm font-semibold">
                            {formatBRLMinor(item.price_minor * item.qty)}
                          </div>
                        </div>
                      ))}
                      {extra > 0 ? (
                        <div className="text-[11px] font-medium text-[var(--text-muted)]">
                          + {extra} sản phẩm khác trong đơn
                        </div>
                      ) : null}
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-color)] bg-[var(--bg-subtle)]/70 px-5 py-3">
                      {step > 0 ? (
                        <div className="sh-mini-track" aria-label="Tiến độ đơn hàng">
                          <span className={`sh-mini-dot ${step >= 1 ? 'is-done' : ''}`} />
                          <span>Xác nhận</span>
                          <span className={`sh-mini-line ${step >= 2 ? 'is-done' : ''}`} />
                          <span className={`sh-mini-dot ${step >= 2 ? 'is-done' : ''}`} />
                          <span>Đang giao</span>
                          <span className={`sh-mini-line ${step >= 3 ? 'is-done' : ''}`} />
                          <span className={`sh-mini-dot ${step >= 3 ? 'is-done' : ''}`} />
                          <span>Đã giao</span>
                        </div>
                      ) : (
                        <span className="text-[11px] font-medium text-[var(--error)]">
                          {order.status === 'PAYMENT_FAILED'
                            ? 'Thanh toán thất bại · Hàng đã hoàn kho'
                            : 'Đơn đã hủy hoặc đang xử lý hủy'}
                        </span>
                      )}

                      <div className="flex flex-wrap items-center gap-3">
                        <div className="text-xs text-[var(--text-muted)]">
                          Tổng cộng:{' '}
                          <strong className="text-base font-extrabold tabular-nums text-[var(--accent)]">
                            {formatBRLMinor(order.total_minor)}
                          </strong>
                        </div>
                        <div className="flex items-center gap-1.5">
                          {order.status === 'DELIVERED' ? (
                            <Link
                              to={order.order_id}
                              className="sh-btn sh-btn-primary min-block-size-[1.95rem] px-2.5 text-xs no-underline"
                            >
                              Đánh giá
                            </Link>
                          ) : null}
                          {firstItem && order.status !== 'PAYMENT_FAILED' ? (
                            <Link
                              to={`/products/${firstItem.product_id}?sku=${encodeURIComponent(firstItem.sku)}`}
                              className="sh-btn sh-btn-outline min-block-size-[1.95rem] px-2.5 text-xs no-underline"
                            >
                              Mua lại
                            </Link>
                          ) : null}
                          <Link
                            to={order.order_id}
                            className={`sh-btn min-block-size-[1.95rem] px-2.5 text-xs no-underline ${
                              order.status === 'DELIVERED' ? 'sh-btn-outline' : 'sh-btn-primary'
                            }`}
                          >
                            Xem chi tiết →
                          </Link>
                        </div>
                      </div>
                    </div>
                  </Card>
                )
              })}
            </div>
          )}

          <PageControls pagination={pagination} total={totalMatching} />
        </>
      )}

      {toast ? (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-5 right-5 z-50 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-surface)] px-4 py-2.5 text-xs font-semibold text-[var(--text-primary)] shadow-lg"
        >
          {toast}
        </div>
      ) : null}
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
