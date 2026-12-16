import {
  LogIn,
  LogOut,
  Moon,
  Search,
  ShoppingBag,
  ShoppingCart,
  Sun,
  X,
} from 'lucide-react'
import { useId, useMemo, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiRequestError, apiClient } from '../api/client'
import { Alert } from '../components/ui/Alert'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { useAuth } from '../hooks/useAuth'

type CategoryKey = 'all' | 'home' | 'tech' | 'watch'

interface StoreProduct {
  id: number
  sku: string
  name: string
  category: Exclude<CategoryKey, 'all'>
  seller: string
  rating: string
  reviews: number
  priceMinor: number
  badge: string
  badgeTone: 'success' | 'warning' | 'accent'
}

const STORE_PRODUCTS: StoreProduct[] = [
  {
    id: 1,
    sku: 'SKU-42A1F9-SP',
    name: 'Bộ ga trải giường Cotton Ai Cập 400 sợi',
    category: 'home',
    seller: 'Casa Bella · São Paulo',
    rating: '4.9',
    reviews: 142,
    priceMinor: 12990,
    badge: 'Bán chạy',
    badgeTone: 'accent',
  },
  {
    id: 2,
    sku: 'SKU-88B2C1-RJ',
    name: 'Đồng hồ Chronograph dây da nâu cổ điển',
    category: 'watch',
    seller: 'Relógios Rio · Rio de Janeiro',
    rating: '4.8',
    reviews: 86,
    priceMinor: 34900,
    badge: 'Chỉ còn 1',
    badgeTone: 'warning',
  },
  {
    id: 3,
    sku: 'SKU-17E5A0-MG',
    name: 'Bàn phím cơ không dây 75% Aluminum',
    category: 'tech',
    seller: 'TechSul · Minas Gerais',
    rating: '4.9',
    reviews: 215,
    priceMinor: 27990,
    badge: 'Giao nhanh',
    badgeTone: 'accent',
  },
  {
    id: 4,
    sku: 'SKU-63F4D2-PR',
    name: 'Bộ 4 khăn tắm sợi tre hữu cơ mềm mịn',
    category: 'home',
    seller: 'Linho Verde · Paraná',
    rating: '4.7',
    reviews: 64,
    priceMinor: 7490,
    badge: 'Yêu thích',
    badgeTone: 'success',
  },
]

const CATEGORIES: Array<{ key: CategoryKey; label: string }> = [
  { key: 'all', label: 'Tất cả' },
  { key: 'home', label: 'Nhà cửa & Giường ngủ' },
  { key: 'tech', label: 'Phụ kiện công nghệ' },
  { key: 'watch', label: 'Đồng hồ & Quà tặng' },
]

function formatBrlMinor(minor: number): string {
  return `R$ ${(minor / 100).toLocaleString('vi-VN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`
}

export function ShopPortalPage() {
  const navigate = useNavigate()
  const { session, theme, toggleTheme, logout } = useAuth()
  const [searchQuery, setSearchQuery] = useState('')
  const [activeCategory, setActiveCategory] = useState<CategoryKey>('all')
  const [cart, setCart] = useState<StoreProduct[]>([STORE_PRODUCTS[0], STORE_PRODUCTS[3]])
  const [checkoutFeedback, setCheckoutFeedback] = useState<{
    tone: 'error' | 'info'
    title: string
    description: string
    correlationId?: string | null
  } | null>(null)
  const [checkingOut, setCheckingOut] = useState(false)
  const [toast, setToast] = useState<string | null>(null)

  const cartDialogRef = useRef<HTMLDialogElement>(null)
  const catalogSectionRef = useRef<HTMLElement>(null)
  const toastTimerRef = useRef<number | null>(null)
  const uid = useId()
  const searchInputId = `${uid}-shop-search`
  const cartTitleId = `${uid}-cart-title`

  const showToast = (msg: string) => {
    setToast(msg)
    if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current)
    toastTimerRef.current = window.setTimeout(() => setToast(null), 2600)
  }

  const visibleProducts = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    return STORE_PRODUCTS.filter((p) => {
      const catOk = activeCategory === 'all' || p.category === activeCategory
      const queryOk = !q || p.name.toLowerCase().includes(q) || p.seller.toLowerCase().includes(q)
      return catOk && queryOk
    })
  }, [activeCategory, searchQuery])

  const cartSubtotalMinor = useMemo(
    () => cart.reduce((sum, item) => sum + item.priceMinor, 0),
    [cart],
  )

  const addToCart = (item: StoreProduct) => {
    setCart((prev) => [...prev, item])
    showToast(`Đã thêm "${item.name}" vào giỏ hàng`)
  }

  const removeFromCart = (index: number) => {
    setCart((prev) => prev.filter((_, idx) => idx !== index))
  }

  const handleCheckout = async () => {
    if (!session) {
      cartDialogRef.current?.close()
      navigate('/login?portal=shop&redirect=/shop')
      return
    }
    setCheckingOut(true)
    setCheckoutFeedback(null)
    try {
      const res = await apiClient.authCheckoutCheck(session.accessToken)
      setCheckoutFeedback({
        tone: 'info',
        title: 'Sẵn sàng đặt hàng',
        description: `Đơn hàng cho ${session.user.name} đã được kiểm tra tồn kho và đủ điều kiện thanh toán.`,
        correlationId: res.correlation_id,
      })
    } catch (err) {
      if (err instanceof ApiRequestError) {
        setCheckoutFeedback({
          tone: 'error',
          title:
            err.code === 'CUSTOMER_BLOCKED'
              ? 'Tài khoản đang tạm giới hạn đặt hàng'
              : 'Chưa thể tiến hành đặt hàng',
          description: err.message,
          correlationId: err.correlationId,
        })
      }
    } finally {
      setCheckingOut(false)
    }
  }

  const isDark = theme === 'dark'

  return (
    <div className="min-h-dvh flex flex-col bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      {/* Clean Real Storefront Header */}
      <header className="sticky top-0 z-30 border-b border-[var(--border-color)] bg-[var(--bg-surface)]/95 backdrop-blur px-4 py-3 sm:px-8">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3">
          <Link to="/shop" className="flex items-center gap-2.5 no-underline text-[var(--text-primary)] shrink-0">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-[var(--accent)] text-[var(--accent-text)]">
              <ShoppingBag className="h-[18px] w-[18px]" aria-hidden="true" />
            </span>
            <span className="text-lg font-extrabold tracking-tight">Olist</span>
          </Link>

          {/* Search Input */}
          <search className="hidden md:block flex-1 max-w-lg mx-3">
            <form
              onSubmit={(e) => e.preventDefault()}
              className="relative flex items-center"
            >
              <label htmlFor={searchInputId} className="visually-hidden">
                Tìm kiếm sản phẩm
              </label>
              <input
                id={searchInputId}
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Tìm chăn ga, đồng hồ, phụ kiện công nghệ..."
                className="sh-input !min-block-size-[2.5rem] !rounded-full pl-4 pr-11 text-sm"
              />
              <button
                type="submit"
                aria-label="Tìm kiếm"
                className="absolute right-1.5 inline-flex h-8 w-8 items-center justify-center rounded-full bg-[var(--accent)] text-[var(--accent-text)] border-0 cursor-pointer"
              >
                <Search className="h-4 w-4" aria-hidden="true" />
              </button>
            </form>
          </search>

          {/* Actions: User / Login + Cart + Theme */}
          <div className="flex items-center gap-2 shrink-0">
            {session ? (
              <div className="flex items-center gap-2">
                {session.user.role === 'ADMIN' || session.user.roles?.includes('ADMIN') ? (
                  <Link
                    to="/"
                    className="hidden sm:inline-flex items-center rounded-full border border-[var(--border-color)] bg-[var(--bg-subtle)] px-3 py-1.5 text-xs font-semibold text-[var(--text-primary)] no-underline hover:opacity-90"
                  >
                    Trang Quản trị
                  </Link>
                ) : null}
                {session.user.role === 'RESEARCHER' || session.user.roles?.includes('RESEARCHER') ? (
                  <Link
                    to="/research/analytics/ml-r"
                    className="hidden sm:inline-flex items-center rounded-full border border-[var(--border-color)] bg-[var(--bg-subtle)] px-3 py-1.5 text-xs font-semibold text-[var(--text-primary)] no-underline hover:opacity-90"
                  >
                    Không gian nghiên cứu
                  </Link>
                ) : null}
                <span className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-semibold">
                  <span className="h-5 w-5 rounded-full bg-[var(--warm-accent)] text-[var(--accent)] inline-flex items-center justify-center font-bold">
                    {session.user.name.slice(0, 1).toUpperCase()}
                  </span>
                  <span>{session.user.name}</span>
                </span>
                <button
                  type="button"
                  onClick={async () => {
                    await logout()
                    navigate('/login?portal=shop')
                  }}
                  aria-label="Đăng xuất"
                  className="inline-flex items-center gap-1 rounded-full border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-semibold text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                  <span className="hidden sm:inline">Đăng xuất</span>
                </button>
              </div>
            ) : (
              <Link
                to="/login?portal=shop&redirect=/shop"
                className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 py-1.5 text-xs font-semibold text-[var(--text-primary)] no-underline hover:bg-[var(--bg-subtle)]"
              >
                <LogIn className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Đăng nhập</span>
              </Link>
            )}

            <button
              type="button"
              onClick={() => {
                setCheckoutFeedback(null)
                cartDialogRef.current?.showModal()
              }}
              className="inline-flex items-center gap-1.5 rounded-full bg-[var(--accent)] text-[var(--accent-text)] px-3.5 py-2 text-xs font-bold border-0 cursor-pointer hover:bg-[var(--accent-hover)]"
            >
              <ShoppingCart className="h-4 w-4" aria-hidden="true" />
              <span>Giỏ hàng</span>
              <span className="rounded-full bg-white text-[#0f766e] px-1.5 py-0.5 text-xs font-extrabold tabular-nums leading-none">
                {cart.length}
              </span>
            </button>

            <button
              type="button"
              onClick={toggleTheme}
              aria-pressed={isDark}
              aria-label={isDark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
              className="inline-flex items-center justify-center rounded-full border border-[var(--border-color)] bg-[var(--bg-surface)] h-9 w-9 cursor-pointer hover:bg-[var(--bg-subtle)]"
            >
              {isDark ? <Sun className="h-4 w-4" aria-hidden="true" /> : <Moon className="h-4 w-4" aria-hidden="true" />}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 space-y-8 px-4 py-6 sm:px-8">
        {/* Polite Account Restriction Notice (only if restricted user logged in) */}
        {session?.user.account_status === 'BLOCKED' ? (
          <Alert
            tone="warning"
            title="Lưu ý về trạng thái tài khoản"
            description="Tài khoản của bạn hiện đang tạm giới hạn đặt đơn hàng mới. Bạn vẫn có thể xem sản phẩm và lịch sử đơn hàng trước đây."
          />
        ) : null}

        {/* Editorial Hero Banner */}
        <section className="rounded-2xl border border-[var(--border-color)] bg-[var(--warm-surface)] p-6 sm:p-8 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-6">
          <div className="space-y-2 max-w-xl">
            <span className="inline-block rounded-full bg-[var(--bg-surface)] border border-[var(--border-color)] px-3 py-1 text-xs font-bold text-[var(--accent)]">
              Bộ sưu tập Nhà cửa &amp; Đời sống
            </span>
            <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight m-0 text-[var(--text-primary)]">
              Nâng tầm không gian sống với mức giá tốt từ nhà bán uy tín
            </h1>
            <p className="prose-copy text-sm text-[var(--text-muted)] m-0">
              Chọn sản phẩm từ nhà bán gần khu vực của bạn để rút ngắn thời gian nhận hàng.
            </p>
          </div>
          <Button
            type="button"
            variant="default"
            onClick={() => catalogSectionRef.current?.scrollIntoView({ behavior: 'smooth' })}
          >
            Khám phá sản phẩm
          </Button>
        </section>

        {/* Mobile Search + Category Filters */}
        <section ref={catalogSectionRef} aria-label="Danh sách sản phẩm" className="space-y-5">
          <div className="md:hidden">
            <label htmlFor={`${searchInputId}-mob`} className="visually-hidden">
              Tìm kiếm sản phẩm
            </label>
            <input
              id={`${searchInputId}-mob`}
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Tìm kiếm sản phẩm..."
              className="sh-input"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Danh mục sản phẩm">
              {CATEGORIES.map((cat) => {
                const selected = activeCategory === cat.key
                return (
                  <button
                    key={cat.key}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => setActiveCategory(cat.key)}
                    className={`rounded-lg border px-3 py-1.5 text-xs font-semibold cursor-pointer ${
                      selected
                        ? 'border-[var(--accent)] bg-[var(--accent)] text-[var(--accent-text)]'
                        : 'border-[var(--border-color)] bg-[var(--bg-surface)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    {cat.label}
                  </button>
                )
              })}
            </div>
            <span className="text-xs font-medium text-[var(--text-muted)]">
              {visibleProducts.length} sản phẩm
            </span>
          </div>

          {/* Product Grid */}
          {visibleProducts.length === 0 ? (
            <Card className="p-8 text-center space-y-2">
              <p className="text-sm font-semibold m-0">Không tìm thấy sản phẩm phù hợp.</p>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setSearchQuery('')
                  setActiveCategory('all')
                }}
              >
                Xem tất cả sản phẩm
              </Button>
            </Card>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
              {visibleProducts.map((item) => (
                <Card key={item.id} className="p-3.5 flex flex-col justify-between gap-3">
                  <div className="space-y-3">
                    <div className="relative aspect-[4/3] rounded-xl bg-[var(--warm-surface)] border border-[var(--border-color)] flex items-center justify-center">
                      <ShoppingBag
                        className="h-11 w-11 text-[var(--accent)]"
                        strokeWidth={1.5}
                        aria-hidden="true"
                      />
                      <span className="absolute top-2.5 left-2.5">
                        <Badge tone={item.badgeTone}>{item.badge}</Badge>
                      </span>
                    </div>
                    <div className="space-y-1">
                      <div className="text-xs text-[var(--text-muted)]">{item.seller}</div>
                      <h2 className="text-sm font-bold leading-snug m-0 text-[var(--text-primary)]">
                        {item.name}
                      </h2>
                      <div className="text-xs font-semibold text-[var(--amber)]">
                        ★ {item.rating}{' '}
                        <span className="font-normal text-[var(--text-muted)]">({item.reviews})</span>
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center justify-between gap-2 border-t border-[var(--border-color)] pt-3">
                    <span className="text-base font-extrabold text-[var(--text-primary)] tabular-nums">
                      {formatBrlMinor(item.priceMinor)}
                    </span>
                    <button
                      type="button"
                      onClick={() => addToCart(item)}
                      className="rounded-lg bg-[var(--accent)] text-[var(--accent-text)] px-3 py-1.5 text-xs font-bold border-0 cursor-pointer hover:bg-[var(--accent-hover)]"
                    >
                      + Thêm vào giỏ
                    </button>
                  </div>
                </Card>
              ))}
            </div>
          )}
        </section>
      </main>

      {/* Live Toast */}
      {toast ? (
        <div
          role="status"
          aria-live="polite"
          aria-atomic="true"
          className="fixed bottom-4 right-4 z-50 rounded-xl border border-[var(--border-color)] bg-[var(--bg-surface)] px-4 py-3 text-xs font-semibold text-[var(--text-primary)] shadow-xl"
        >
          {toast}
        </div>
      ) : null}

      {/* Native Accessible Cart Dialog */}
      <dialog
        ref={cartDialogRef}
        className="sh-dialog"
        aria-labelledby={cartTitleId}
        onClick={(e) => {
          if (e.target === cartDialogRef.current) cartDialogRef.current.close()
        }}
      >
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 id={cartTitleId} className="text-lg font-bold m-0">
              Giỏ hàng của bạn ({cart.length})
            </h2>
            <button
              type="button"
              onClick={() => cartDialogRef.current?.close()}
              aria-label="Đóng giỏ hàng"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] text-[var(--text-primary)] cursor-pointer"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          {checkoutFeedback ? (
            <Alert
              tone={checkoutFeedback.tone}
              title={checkoutFeedback.title}
              description={checkoutFeedback.description}
              correlationId={checkoutFeedback.correlationId}
            />
          ) : null}

          <div className="max-h-64 overflow-y-auto space-y-2.5">
            {cart.length === 0 ? (
              <p className="text-sm text-[var(--text-muted)] m-0 py-3">
                Giỏ hàng đang trống. Hãy chọn thêm sản phẩm nhé.
              </p>
            ) : (
              cart.map((item, idx) => (
                <div
                  key={`${item.sku}-${idx}`}
                  className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border-color)] p-3"
                >
                  <div className="min-w-0">
                    <div className="text-xs font-bold truncate">{item.name}</div>
                    <div className="text-xs font-semibold text-[var(--accent)] tabular-nums">
                      {formatBrlMinor(item.priceMinor)}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => removeFromCart(idx)}
                    className="text-xs font-semibold text-[var(--error)] bg-transparent border-0 cursor-pointer shrink-0"
                  >
                    Xóa
                  </button>
                </div>
              ))
            )}
          </div>

          <div className="border-t border-[var(--border-color)] pt-3 flex items-center justify-between font-bold">
            <span className="text-sm">Tổng tạm tính</span>
            <span className="text-lg text-[var(--accent)] tabular-nums">
              {formatBrlMinor(cartSubtotalMinor)}
            </span>
          </div>

          <Button
            type="button"
            variant="default"
            className="w-full"
            disabled={cart.length === 0}
            isLoading={checkingOut}
            onClick={handleCheckout}
          >
            {session ? 'Tiến hành đặt hàng' : 'Đăng nhập để đặt hàng'}
          </Button>
        </div>
      </dialog>
    </div>
  )
}
