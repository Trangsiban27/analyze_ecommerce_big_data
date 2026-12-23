import { QueryClient, QueryClientProvider, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowRight,
  Copy,
  Image as ImageIcon,
  LogIn,
  LogOut,
  Moon,
  Package,
  Search,
  Share2,
  ShieldCheck,
  ShoppingBag,
  Sun,
  Truck,
  X,
} from 'lucide-react'
import { StrictMode, useEffect, useId, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  BrowserRouter,
  Link,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useParams,
  useSearchParams,
} from 'react-router-dom'
import { ApiRequestError } from '../../web/src/api/client'
import {
  commerceApi,
  commerceLoginUrl,
  logoutCommerce,
  type Address,
  type AddressInput,
  type Category,
  type Listing,
} from '../../web/src/api/commerce'
import { CommerceError, LoadingList, PageControls } from '../../web/src/components/CommerceList'
import { CommerceLoginRedirect } from '../../web/src/components/CommerceLoginRedirect'
import { Badge } from '../../web/src/components/ui/Badge'
import { Button } from '../../web/src/components/ui/Button'
import { Card } from '../../web/src/components/ui/Card'
import { Input } from '../../web/src/components/ui/Input'
import { usePagination } from '../../web/src/hooks/usePagination'
import { applyDocumentTheme, readStoredTheme } from '../../web/src/lib/auth'
import { formatBRLMinor } from '../../web/src/lib/format'
import { hasRole } from './roleAccess'
import { CartPage, CustomerAccessNotice, RegisterPage, ShopCustomer, ShopOrderPage, ShopOrdersPage } from './CheckoutPages'
import { StaffOnly, StaffWorkspace } from './StaffPages'
import './styles.css'

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 15_000 } } })

const FEATURED_CATEGORY_PRIORITY = [
  'bed_bath_table',
  'furniture_decor',
  'kitchen_dining_laundry_garden_furniture',
  'computers_accessories',
  'health_beauty',
  'watches_gifts',
  'sports_leisure',
  'housewares',
]

function stockLabel(quantity: number) {
  if (quantity === 0) return <Badge tone="warning">Hết hàng</Badge>
  return <Badge tone={quantity === 1 ? 'warning' : 'success'}>{quantity === 1 ? 'Chỉ còn 1' : 'Còn hàng'}</Badge>
}

function ProductImagePlaceholder({
  categoryName,
  sku,
  large = false,
}: {
  categoryName: string
  sku?: string
  large?: boolean
}) {
  return (
    <div className={`sh-media-slot h-full w-full flex items-center justify-center ${large ? 'p-6' : 'p-3.5'}`}>
      <div className="sh-media-inner h-full w-full rounded-xl flex flex-col items-center justify-center gap-2 px-4 text-center">
        <span className="inline-flex items-center justify-center rounded-xl border border-[var(--border-color)] bg-[var(--bg-surface)] p-2.5 text-[var(--accent)] shadow-sm">
          <ImageIcon className={large ? 'size-10' : 'size-7'} strokeWidth={1.7} aria-hidden="true" />
        </span>
        <div className="space-y-0.5 min-w-0 max-w-full">
          <div className="text-xs font-bold text-[var(--text-primary)]">
            {large ? 'Khung hình ảnh sản phẩm (4:3)' : 'Hình ảnh sản phẩm'}
          </div>
          <div className="truncate font-mono text-xs text-[var(--text-muted)]">
            {large && sku ? `${categoryName} · ${sku}` : 'Khung hiển thị 4:3'}
          </div>
        </div>
      </div>
    </div>
  )
}

function useSession() {
  return useQuery({ queryKey: ['commerce-session'], queryFn: commerceApi.session })
}

function pickQuickCategories(categories: Category[] | undefined): Category[] {
  if (!categories?.length) return []
  const byId = new Map(categories.map((item) => [item.category_id, item]))
  const picked: Category[] = []
  for (const id of FEATURED_CATEGORY_PRIORITY) {
    const match = byId.get(id)
    if (match) picked.push(match)
  }
  for (const item of categories) {
    if (picked.length >= 7) break
    if (!picked.some((existing) => existing.category_id === item.category_id)) {
      picked.push(item)
    }
  }
  return picked.slice(0, 7)
}

function Storefront() {
  const [theme, setTheme] = useState(readStoredTheme)
  const session = useSession()
  const logoutAction = useMutation({ mutationFn: logoutCommerce, onSuccess: () => window.location.replace('/shop/') })
  const location = useLocation()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const searchInputId = useId()

  const isCatalogRoute = location.pathname === '/'
  const isStaffRoute = location.pathname === '/staff' || location.pathname.startsWith('/staff/')
  const sessionUser = session.data?.user
  const hasUserRole = hasRole(sessionUser, 'USER')
  const hasStaffRole = hasRole(sessionUser, 'STAFF')
  const hasAdminRole = hasRole(sessionUser, 'ADMIN')
  const hasResearcherRole = hasRole(sessionUser, 'RESEARCHER')
  const urlQuery = isCatalogRoute ? (params.get('q') ?? '') : ''
  const [search, setSearch] = useState(urlQuery)
  const [prevUrlQuery, setPrevUrlQuery] = useState(urlQuery)
  if (urlQuery !== prevUrlQuery) {
    setPrevUrlQuery(urlQuery)
    setSearch(urlQuery)
  }

  useEffect(() => { applyDocumentTheme(theme) }, [theme])

  useEffect(() => {
    if (!isCatalogRoute) return
    const timer = window.setTimeout(() => {
      const trimmed = search.trim()
      if (trimmed === urlQuery) return
      setParams((current) => {
        const next = new URLSearchParams(current)
        if (trimmed) {
          next.set('q', trimmed)
          next.delete('price_band')
        } else next.delete('q')
        return next
      }, { replace: true })
    }, 300)
    return () => window.clearTimeout(timer)
  }, [search, urlQuery, isCatalogRoute, setParams])

  const commitSearch = (raw: string) => {
    const trimmed = raw.trim()
    setSearch(raw)
    if (!isCatalogRoute) {
      navigate(trimmed ? `/?q=${encodeURIComponent(trimmed)}` : '/')
      return
    }
    setParams((current) => {
      const next = new URLSearchParams(current)
      if (trimmed) {
        next.set('q', trimmed)
        next.delete('price_band')
      } else next.delete('q')
      return next
    }, { replace: true })
  }

  const isDark = theme === 'dark'

  if (isStaffRoute) return (
    <StaffOnly>
      <Routes>
        <Route path="staff" element={<StaffWorkspace />} />
        <Route path="staff/:orderId" element={<StaffWorkspace />} />
        <Route path="*" element={<Navigate to="/staff" replace />} />
      </Routes>
    </StaffOnly>
  )

  return (
    <div className="min-h-dvh flex flex-col bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <a href="#shop-main" className="skip-link visually-hidden">Chuyển đến nội dung chính</a>

      <header className="sh-store-header sticky top-0 z-30 px-4 py-3 sm:px-6">
        <nav aria-label="Cửa hàng" className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3">
          <Link to="/" className="flex items-center gap-2.5 text-[var(--text-primary)] no-underline shrink-0">
            <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--accent)] text-[var(--accent-text)] shadow-sm">
              <ShoppingBag className="size-5" aria-hidden="true" />
            </span>
            <div className="leading-tight">
              <span className="block text-lg font-extrabold tracking-tight">Olist Shop</span>
              <span className="hidden sm:block text-xs text-[var(--text-muted)]">34.400+ SKU chính hãng</span>
            </div>
          </Link>

          <search className="order-3 sm:order-2 w-full sm:flex-1 sm:max-w-md">
            <form
              method="GET"
              action="/shop/"
              onSubmit={(event) => {
                event.preventDefault()
                commitSearch(search)
              }}
              className="relative"
            >
              <label htmlFor={searchInputId} className="visually-hidden">
                Tìm sản phẩm theo tên
              </label>
              <span className="pointer-events-none absolute inset-y-0 left-0 flex w-10 items-center justify-center text-[var(--text-muted)]">
                <Search className="size-4" aria-hidden="true" />
              </span>
              <input
                id={searchInputId}
                name="q"
                type="search"
                maxLength={100}
                value={search}
                enterKeyHint="search"
                placeholder="Tìm tên sản phẩm..."
                onChange={(event) => setSearch(event.target.value)}
                className="sh-input-ctl w-full min-h-[42px] rounded-full pl-10 pr-9 py-2 text-sm"
              />
              {search ? (
                <button
                  type="button"
                  aria-label="Xóa từ khóa tìm kiếm"
                  onClick={() => commitSearch('')}
                  className="absolute inset-y-0 right-1.5 my-auto inline-flex h-7 w-7 items-center justify-center rounded-full border-0 bg-transparent text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <X className="size-3.5" aria-hidden="true" />
                </button>
              ) : null}
            </form>
          </search>

          <div className="order-2 sm:order-3 flex max-w-full flex-wrap items-center justify-end gap-2 shrink-0">
            <button
              type="button"
              aria-pressed={isDark}
              aria-label={isDark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
              onClick={() => setTheme(isDark ? 'light' : 'dark')}
              className="inline-flex items-center justify-center gap-1.5 rounded-full border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-semibold text-[var(--text-primary)] min-h-[38px] cursor-pointer hover:bg-[var(--bg-subtle)]"
            >
              {isDark ? <Sun className="size-4" aria-hidden="true" /> : <Moon className="size-4" aria-hidden="true" />}
              <span className="hidden md:inline">{isDark ? 'Sáng' : 'Tối'}</span>
            </button>

            {sessionUser ? (
              <>
                {hasUserRole && <Link to="/cart" className="sh-btn sh-btn-outline"><ShoppingBag className="size-4" aria-hidden="true" /> Giỏ hàng</Link>}
                {hasUserRole && <Link to="/orders" className="sh-btn sh-btn-outline">Đơn mua</Link>}
                {hasStaffRole && <Link to="/staff" className="sh-btn sh-btn-outline">Giao hàng</Link>}
                {hasAdminRole && <a href="/admin/" className="sh-btn sh-btn-outline no-underline">Quản trị</a>}
                {hasResearcherRole && <a href="/admin/research/analytics/ml-r" className="sh-btn sh-btn-outline no-underline">Không gian nghiên cứu</a>}
                {hasUserRole && (
                  <Link
                    to="/account"
                    className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 py-1.5 text-xs font-bold text-[var(--text-primary)] no-underline min-h-[38px] hover:bg-[var(--bg-subtle)]"
                  >
                    <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-[var(--accent)] text-[var(--accent-text)] text-xs font-bold">
                      {sessionUser.name.slice(0, 1).toUpperCase()}
                    </span>
                    <span>Hồ sơ</span>
                  </Link>
                )}
                <Button variant="ghost" size="sm" onClick={() => logoutAction.mutate()} isLoading={logoutAction.isPending}>
                  <LogOut className="size-4" aria-hidden="true" />
                  <span className="hidden sm:inline">Đăng xuất</span>
                </Button>
              </>
            ) : !session.isPending && (<>
              <Link to="/register" className="sh-btn sh-btn-outline">Đăng ký</Link>
              <a
                href={commerceLoginUrl('shop', '/shop' + location.pathname + location.search)}
                className="inline-flex items-center gap-1.5 rounded-full bg-[var(--accent)] text-[var(--accent-text)] px-4 py-2 text-xs font-bold no-underline min-h-[38px] shadow-sm hover:bg-[var(--accent-hover)]"
              >
                <LogIn className="size-4" aria-hidden="true" />
                <span>Đăng nhập</span>
              </a>
            </>)}
          </div>
        </nav>
      </header>

      <div id="shop-main" tabIndex={-1} className="flex-1 mx-auto w-full max-w-7xl px-4 py-6 sm:px-6">
        {logoutAction.isError && <CommerceError error={logoutAction.error} retry={() => logoutAction.mutate()} />}
        <Routes>
          <Route index element={<Catalog />} />
          <Route path="products/:productId" element={<ProductPage />} />
          <Route path="register" element={<RegisterPage />} />
          <Route path="cart" element={<ShopCustomer><CartPage /></ShopCustomer>} />
          <Route path="orders" element={<ShopCustomer><ShopOrdersPage /></ShopCustomer>} />
          <Route path="orders/:orderId" element={<ShopCustomer><ShopOrderPage /></ShopCustomer>} />
          <Route path="account" element={<Account />} />
          <Route path="login" element={<CommerceLoginRedirect to={commerceLoginUrl('shop')} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </div>

      <footer className="border-t border-[var(--border-color)] bg-[var(--bg-surface)] px-4 py-4 sm:px-6 text-xs text-[var(--text-muted)]">
        <div className="mx-auto max-w-7xl flex flex-wrap items-center justify-between gap-2">
          <span>Olist Shop · Danh mục hạt giống 34.448 SKU (BRL)</span>
          <span>Duyệt công khai · Đăng nhập để lưu hồ sơ &amp; sổ địa chỉ</span>
        </div>
      </footer>
    </div>
  )
}

function Catalog() {
  const [params, setParams] = useSearchParams()
  const q = params.get('q') ?? ''
  const category = params.get('category_id') ?? ''
  const seller = params.get('seller_id') ?? ''
  const sort = params.get('sort') ?? 'newest'
  const categorySelectId = useId()
  const sellerInputId = useId()
  const sortSelectId = useId()
  const categories = useQuery({ queryKey: ['commerce-categories'], queryFn: commerceApi.categories })

  const quickCategories = useMemo(() => pickQuickCategories(categories.data), [categories.data])
  const heroTiles = quickCategories.slice(0, 2)

  const setFilter = (name: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(name, value)
    else next.delete(name)
    if (name === 'category_id' && !value) next.delete('sort')
    if (name === 'category_id' && value !== category) next.delete('price_band')
    setParams(next)
  }

  const resetAllFilters = () => {
    setParams(new URLSearchParams())
  }

  const canPriceSort = Boolean(category && !q)
  const priceBand = canPriceSort ? params.get('price_band') ?? '' : ''
  const hasActiveFilter = Boolean(q || category || seller)
  const activeCategoryName = categories.data?.find((item) => item.category_id === category)?.name

  return (
    <main className="space-y-6">
      {/* Architectural Gradient Hero Banner (auto-hides during search/seller filtering) */}
      {!q && !seller && (
        <section
          aria-label="Giới thiệu bộ sưu tập Olist"
          className="sh-hero-banner relative rounded-[22px] overflow-hidden text-white shadow-lg"
        >
          <div className="relative z-10 p-6 sm:p-8 lg:px-10 lg:py-8 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-6">
            <div className="space-y-3 max-w-2xl">
              <div className="inline-flex items-center gap-2 rounded-full bg-white/15 backdrop-blur-md border border-white/25 px-3 py-1 text-xs font-semibold text-teal-100">
                <span className="h-2 w-2 rounded-full bg-emerald-300" aria-hidden="true" />
                <span>Olist Marketplace · Giá minh bạch theo từng nhà bán (BRL)</span>
              </div>
              <h1 className="text-2xl sm:text-3xl lg:text-[2rem] font-extrabold tracking-tight leading-tight m-0 text-white">
                Chọn sản phẩm chính hãng, so sánh nhiều nhà bán trên toàn Brazil.
              </h1>
              <p className="text-sm sm:text-base text-white/85 m-0 leading-relaxed max-w-[54ch]">
                Hơn <strong className="font-bold text-white tabular-nums">34.448 SKU</strong> từ hàng nghìn nhà cung cấp — xem rõ bang xuất hàng, tồn kho thực tế và lựa chọn giá tốt nhất.
              </p>
            </div>

            {heroTiles.length > 0 && (
              <div className="hidden sm:grid grid-cols-2 gap-3 shrink-0 lg:w-[340px]">
                {heroTiles.map((item, idx) => (
                  <button
                    key={item.category_id}
                    type="button"
                    onClick={() => setFilter('category_id', item.category_id)}
                    className="rounded-2xl bg-white/12 backdrop-blur-md border border-white/25 p-3.5 text-left hover:bg-white/20 transition-colors cursor-pointer"
                  >
                    <div className={`text-xs font-semibold ${idx === 0 ? 'text-teal-200' : 'text-amber-200'}`}>
                      {idx === 0 ? 'Danh mục nổi bật' : 'Phổ biến'}
                    </div>
                    <div className="text-sm font-bold text-white mt-0.5 line-clamp-1">{item.name}</div>
                    <div className="text-xs text-white/80 mt-1">Xem sản phẩm →</div>
                  </button>
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      {/* Category Quick-Pills + Compact Filter Toolbar */}
      <section aria-label="Bộ lọc danh mục và sắp xếp" className="space-y-3">
        {quickCategories.length > 0 && (
          <div role="group" aria-label="Chọn nhanh danh mục" className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              aria-pressed={category === ''}
              onClick={() => setFilter('category_id', '')}
              className="sh-pill rounded-full px-3.5 py-1.5 text-xs font-bold whitespace-nowrap cursor-pointer min-h-[34px]"
            >
              Tất cả
            </button>
            {quickCategories.map((item) => (
              <button
                key={item.category_id}
                type="button"
                aria-pressed={category === item.category_id}
                onClick={() => setFilter('category_id', item.category_id)}
                className="sh-pill min-h-[34px] max-w-full cursor-pointer rounded-full px-3.5 py-1.5 text-xs font-bold wrap-anywhere"
              >
                {item.name}
              </button>
            ))}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--border-color)] bg-[var(--bg-surface)] px-4 py-3">
          <div className="flex flex-wrap items-center gap-2.5 flex-1 min-w-0">
            <div className="flex min-w-0 max-w-full items-center gap-2">
              <label htmlFor={categorySelectId} className="text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap">
                Danh mục:
              </label>
              <select
                id={categorySelectId}
                className="sh-input-ctl min-h-[36px] min-w-0 max-w-[14rem] cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-semibold"
                value={category}
                onChange={(event) => setFilter('category_id', event.target.value)}
              >
                <option value="">Tất cả danh mục</option>
                {categories.data?.map((item) => (
                  <option key={item.category_id} value={item.category_id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-center gap-2">
              <label htmlFor={sellerInputId} className="text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap">
                Người bán:
              </label>
              <input
                id={sellerInputId}
                type="text"
                value={seller}
                maxLength={100}
                placeholder="Mã người bán..."
                onChange={(event) => setFilter('seller_id', event.target.value)}
                className="sh-input-ctl rounded-lg px-2.5 py-1.5 text-xs font-mono min-h-[36px] w-36 sm:w-44"
              />
            </div>

            {hasActiveFilter && (
              <button
                type="button"
                onClick={resetAllFilters}
                className="inline-flex items-center gap-1 rounded-full border border-[var(--border-strong)] bg-[var(--warm-surface)] px-2.5 py-1 text-xs font-bold text-[var(--accent)] cursor-pointer hover:opacity-90"
              >
                <span>Xóa bộ lọc</span>
                <X className="size-3" aria-hidden="true" />
              </button>
            )}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <label htmlFor={sortSelectId} className="text-xs font-semibold text-[var(--text-muted)] whitespace-nowrap">
              Sắp xếp:
            </label>
            <select
              id={sortSelectId}
              className="sh-input-ctl rounded-lg px-2.5 py-1.5 text-xs font-semibold min-h-[36px] cursor-pointer disabled:opacity-55 disabled:cursor-not-allowed"
              value={canPriceSort ? sort : 'newest'}
              disabled={Boolean(q)}
              onChange={(event) => setFilter('sort', event.target.value)}
            >
              <option value="newest">{q ? 'Theo tên' : 'Mới nhất'}</option>
              {canPriceSort && (
                <>
                  <option value="price_asc">Giá tăng dần</option>
                  <option value="price_desc">Giá giảm dần</option>
                </>
              )}
            </select>
          </div>
        </div>

        {!canPriceSort && !q && (
          <p className="m-0 px-1 text-xs text-[var(--text-muted)]">
            Mẹo: Chọn một danh mục ở trên (khi không tìm theo tên) để bật sắp xếp <strong>Giá tăng / giảm dần</strong>.
          </p>
        )}
      </section>

      {categories.isError && <CommerceError error={categories.error} retry={() => categories.refetch()} />}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="m-0 text-lg sm:text-xl font-bold tracking-tight text-[var(--text-primary)]">
          {activeCategoryName ? activeCategoryName : q ? `Kết quả cho "${q}"` : 'Khám phá sản phẩm'}
        </h2>
      </div>

      <CatalogResults
        filters={{ q, category_id: category, seller_id: seller, sort: canPriceSort ? sort : 'newest', price_band: priceBand }}
        hasActiveFilter={hasActiveFilter}
        onSeller={(value) => setFilter('seller_id', value)}
        onPriceBand={(value) => setFilter('price_band', value)}
        onReset={resetAllFilters}
      />
    </main>
  )
}

function CatalogResults({
  filters,
  hasActiveFilter,
  onSeller,
  onPriceBand,
  onReset,
}: {
  filters: Record<string, string>
  hasActiveFilter: boolean
  onSeller: (seller: string) => void
  onPriceBand: (band: string) => void
  onReset: () => void
}) {
  const pagination = usePagination(JSON.stringify(filters))
  const { scope, page, limit } = pagination
  const result = useQuery({
    queryKey: ['catalog', scope, page, limit],
    queryFn: () => commerceApi.list({ ...filters, page, limit }),
    placeholderData: (previous, query) => query?.queryKey[1] === scope ? previous : undefined,
  })

  const items = result.data?.items ?? []
  const priceFacets = result.data?.price_facets ?? []

  return (
    <section aria-label="Kết quả tìm sản phẩm" className="space-y-6">
      <PageControls pagination={pagination} total={result.data?.total_matching} />
      {result.isPending && <LoadingList />}
      {result.isError && <CommerceError error={result.error} retry={() => result.refetch()} />}
      {result.isFetching && !result.isPending && (
        <p role="status" aria-live="polite" className="m-0 text-xs text-[var(--text-muted)]">
          Đang cập nhật danh sách sản phẩm…
        </p>
      )}

      {result.isSuccess && (priceFacets.length > 0 || filters.price_band) && (
        <div role="group" aria-label="Lọc theo khoảng giá" className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            aria-pressed={!filters.price_band}
            onClick={() => onPriceBand('')}
            className="sh-pill rounded-full px-3.5 py-1.5 text-xs font-bold cursor-pointer min-h-[34px]"
          >
            Tất cả khoảng giá
          </button>
          {priceFacets.map((facet) => {
            const lower = formatBRLMinor(facet.min_price_minor)
            const upper = facet.max_price_minor === null ? null : formatBRLMinor(facet.max_price_minor)
            const label = upper === null ? `Từ ${lower}`
              : facet.min_price_minor === 0 ? `Dưới ${upper}` : `${lower} đến dưới ${upper}`
            return (
              <button
                key={facet.price_band}
                type="button"
                aria-pressed={filters.price_band === facet.price_band}
                onClick={() => onPriceBand(facet.price_band)}
                className="sh-pill rounded-full px-3.5 py-1.5 text-xs font-bold cursor-pointer min-h-[34px]"
              >
                {label} · {facet.count.toLocaleString('vi-VN')} SKU
              </button>
            )
          })}
        </div>
      )}

      {result.isSuccess && (!items.length ? (
        <Card className="p-10 text-center space-y-3">
          <div className="text-base font-bold text-[var(--text-primary)]">Chưa tìm thấy sản phẩm phù hợp</div>
          <p className="m-0 text-sm text-[var(--text-muted)]">
            Hãy thử đổi từ khóa hoặc xóa bộ lọc danh mục / người bán hiện tại.
          </p>
          {hasActiveFilter && (
            <Button type="button" variant="default" size="sm" onClick={onReset} className="rounded-full">
              Xem tất cả sản phẩm
            </Button>
          )}
        </Card>
      ) : (
        <div aria-busy={result.isFetching} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {items.map((item) => {
            const detailUrl = `/products/${item.product_id}?sku=${encodeURIComponent(item.sku)}`
            return (
              <article key={item.sku} className="sh-product-card group overflow-hidden flex flex-col min-w-0">
                <Link
                  to={detailUrl}
                  aria-label={`Xem ${item.name}`}
                  className="relative aspect-[4/3] w-full overflow-hidden bg-[var(--bg-subtle)] block no-underline"
                >
                  <ProductImagePlaceholder categoryName={item.category_name} />
                  <span className="sh-cat-badge absolute top-2.5 left-2.5 rounded-full px-2.5 py-0.5 text-xs font-semibold max-w-[60%] truncate">
                    {item.category_name}
                  </span>
                  <div className="absolute top-2.5 right-2.5">
                    {stockLabel(item.available)}
                  </div>
                </Link>

                <div className="p-4 flex flex-col flex-1 gap-3">
                  <div className="space-y-1.5">
                    <Link
                      to={detailUrl}
                      className="line-clamp-2 min-h-[2.5rem] text-sm font-bold text-[var(--text-primary)] no-underline hover:text-[var(--accent)]"
                    >
                      {item.name}
                    </Link>

                    <button
                      type="button"
                      title={`Lọc theo người bán ${item.seller_id}`}
                      onClick={() => onSeller(item.seller_id)}
                      className="inline-flex items-center gap-1.5 rounded-md border-0 bg-[var(--bg-subtle)] px-2 py-1 text-xs text-[var(--text-muted)] hover:text-[var(--accent)] cursor-pointer max-w-full"
                    >
                      <span>Nhà bán</span>
                      <span className="max-w-20 truncate font-mono">{item.seller_id}</span>
                      <span className="font-semibold text-[var(--text-primary)]">· {item.seller_state}</span>
                    </button>
                  </div>

                  <div className="mt-auto pt-2.5 border-t border-[var(--border-color)] flex items-center justify-between gap-2">
                    <strong className="text-lg font-extrabold text-[var(--accent)] tabular-nums">
                      {formatBRLMinor(item.price_minor)}
                    </strong>
                    <Link
                      to={detailUrl}
                      className="inline-flex items-center gap-1 rounded-full border border-[var(--border-color)] bg-[var(--warm-surface)] px-3 py-1.5 text-xs font-bold text-[var(--accent)] no-underline transition-colors group-hover:bg-[var(--accent)] group-hover:text-[var(--accent-text)] group-hover:border-[var(--accent)]"
                    >
                      <span>Xem chi tiết</span>
                      <ArrowRight className="size-3.5" aria-hidden="true" />
                    </Link>
                  </div>
                </div>
              </article>
            )
          })}
        </div>
      ))}
    </section>
  )
}

const BRAZIL_STATES: Record<string, string> = {
  AC: 'Acre', AL: 'Alagoas', AP: 'Amapá', AM: 'Amazonas', BA: 'Bahia',
  CE: 'Ceará', DF: 'Distrito Federal', ES: 'Espírito Santo', GO: 'Goiás',
  MA: 'Maranhão', MT: 'Mato Grosso', MS: 'Mato Grosso do Sul', MG: 'Minas Gerais',
  PA: 'Pará', PB: 'Paraíba', PR: 'Paraná', PE: 'Pernambuco', PI: 'Piauí',
  RJ: 'Rio de Janeiro', RN: 'Rio Grande do Norte', RS: 'Rio Grande do Sul',
  RO: 'Rondônia', RR: 'Roraima', SC: 'Santa Catarina', SP: 'São Paulo',
  SE: 'Sergipe', TO: 'Tocantins',
}

function shortId(value: string, head = 6, tail = 4): string {
  if (value.length <= head + tail + 2) return value
  return `${value.slice(0, head)}…${value.slice(-tail)}`
}

function categoryMonogram(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean)
  if (words.length >= 2) return `${words[0][0] ?? ''}${words[1][0] ?? ''}`.toUpperCase()
  return name.trim().slice(0, 2).toUpperCase() || 'SP'
}

type PdpTab = 'specs' | 'shipping' | 'reviews'

function ProductPage() {
  const { productId = '' } = useParams()
  const [params] = useSearchParams()
  const requestedSku = params.get('sku')
  const [sku, setSku] = useState(requestedSku)
  const [qty, setQty] = useState(1)
  const [activeTab, setActiveTab] = useState<PdpTab>('specs')
  const [toast, setToast] = useState<string | null>(null)
  const navigate = useNavigate()
  const location = useLocation()
  const query = useQueryClient()

  const [prevKey, setPrevKey] = useState(`${productId}:${requestedSku ?? ''}`)
  if (`${productId}:${requestedSku ?? ''}` !== prevKey) {
    setPrevKey(`${productId}:${requestedSku ?? ''}`)
    setSku(requestedSku)
    setQty(1)
  }

  useEffect(() => {
    if (!toast) return
    const timer = window.setTimeout(() => setToast(null), 2600)
    return () => window.clearTimeout(timer)
  }, [toast])

  const result = useQuery({
    queryKey: ['product', productId],
    queryFn: () => commerceApi.detail(productId),
  })
  const session = useSession()
  const canShop = hasRole(session.data?.user, 'USER')
  const isAdmin = hasRole(session.data?.user, 'ADMIN')
  const sessionNeedsLogin = session.error instanceof ApiRequestError && session.error.status === 401

  const activeOffer = result.data?.offers.find(
    (offer) => offer.sku === (sku ?? result.data?.offers[0]?.sku),
  ) ?? result.data?.offers[0]

  const categoryId = activeOffer?.category_id ?? ''
  const relatedQuery = useQuery({
    queryKey: ['related-products', categoryId],
    queryFn: () => commerceApi.list({ category_id: categoryId, limit: 5 }),
    enabled: Boolean(categoryId),
    staleTime: 60_000,
  })
  const relatedItems = useMemo(
    () => (relatedQuery.data?.items ?? []).filter((item) => item.product_id !== productId).slice(0, 4),
    [relatedQuery.data?.items, productId],
  )

  const clampedQty = activeOffer
    ? Math.max(1, Math.min(qty, Math.max(1, activeOffer.available)))
    : 1

  const add = useMutation({
    mutationFn: async ({ selectedSku, count }: { selectedSku: string; count: number; goCart?: boolean }) => {
      const cart = await commerceApi.cart()
      const current = cart.items.find((item) => item.sku === selectedSku)?.qty ?? 0
      const maxAllowed = activeOffer?.available ?? current + count
      const nextQty = Math.min(maxAllowed, current + count)
      return commerceApi.saveCartItem(selectedSku, nextQty)
    },
    onSuccess: (_data, vars) => {
      void query.invalidateQueries({ queryKey: ['commerce-cart'] })
      if (vars.goCart) {
        navigate('/cart')
      } else {
        setToast(`Đã thêm ${vars.count} sản phẩm vào giỏ hàng.`)
      }
    },
  })

  const copyText = (text: string, message: string) => {
    void navigator.clipboard?.writeText(text)
    setToast(message)
  }

  const handleSelectOffer = (nextSku: string) => {
    setSku(nextSku)
    setQty(1)
  }

  return (
    <main className="flex flex-col gap-5">
      {result.isPending ? (
        <LoadingList />
      ) : result.isError ? (
        <CommerceError error={result.error} retry={() => result.refetch()} />
      ) : (
        <>
          {/* Breadcrumb */}
          <nav aria-label="Breadcrumb" className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-muted)]">
            <ol className="m-0 flex flex-wrap items-center gap-1.5 list-none p-0">
              <li>
                <Link to="/" className="text-[var(--text-muted)] no-underline hover:underline">
                  Trang chủ
                </Link>
              </li>
              <li aria-hidden="true">/</li>
              <li>
                <Link
                  to={categoryId ? `/?category_id=${encodeURIComponent(categoryId)}` : '/'}
                  className="text-[var(--text-muted)] no-underline hover:underline"
                >
                  {result.data.category_name}
                </Link>
              </li>
              <li aria-hidden="true">/</li>
              <li className="font-semibold text-[var(--text-primary)]">{result.data.name}</li>
            </ol>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="min-block-size-[2rem] px-2.5 text-xs"
              onClick={() => copyText(window.location.href, 'Đã sao chép liên kết sản phẩm.')}
            >
              <Share2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Chia sẻ liên kết</span>
            </Button>
          </nav>

          {/* Main 12-column image-free layout */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
            {/* Left column (7-8 cols): identity + facts + seller offers + trust */}
            <div className="lg:col-span-7 xl:col-span-8 flex flex-col gap-4">
              <div className="surface-card p-5 flex flex-col gap-4">
                <div className="flex items-start gap-3.5">
                  <span
                    aria-hidden="true"
                    className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-[var(--accent)]/30 bg-[var(--warm-surface)] text-base font-extrabold text-[var(--accent)]"
                  >
                    {categoryMonogram(result.data.category_name)}
                  </span>
                  <div className="min-w-0 flex-1 flex flex-col gap-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone="accent">{result.data.category_name}</Badge>
                      {activeOffer ? (
                        activeOffer.available <= 0 ? (
                          <Badge tone="warning">Hết hàng</Badge>
                        ) : (
                          <Badge tone={activeOffer.available <= 2 ? 'warning' : 'success'}>
                            Còn {activeOffer.available} sản phẩm
                          </Badge>
                        )
                      ) : null}
                    </div>
                    <h1 className="m-0 text-2xl sm:text-[1.75rem] font-extrabold tracking-tight leading-snug text-[var(--text-primary)]">
                      {result.data.name}
                    </h1>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-muted)]">
                      <span>Mã SP:</span>
                      <button
                        type="button"
                        className="sh-chip-copy"
                        title={result.data.product_id}
                        onClick={() => copyText(result.data.product_id, 'Đã sao chép mã sản phẩm.')}
                      >
                        <span>{shortId(result.data.product_id, 6, 4)}</span>
                        <Copy className="h-3 w-3" aria-hidden="true" />
                      </button>
                      <span aria-hidden="true">·</span>
                      <span>Chưa có đánh giá công khai</span>
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                  <div className="sh-fact-tile">
                    <span className="text-[11px] font-semibold text-[var(--text-muted)]">Danh mục</span>
                    <strong className="text-sm">{result.data.category_name}</strong>
                  </div>
                  <div className="sh-fact-tile">
                    <span className="text-[11px] font-semibold text-[var(--text-muted)]">Khu vực gửi hàng</span>
                    <strong className="text-sm">
                      {activeOffer ? `Bang ${activeOffer.seller_state}` : '—'}
                    </strong>
                  </div>
                  <div className="sh-fact-tile">
                    <span className="text-[11px] font-semibold text-[var(--text-muted)]">Tồn khả dụng</span>
                    <strong
                      className={`text-sm tabular-nums ${
                        activeOffer && activeOffer.available > 0 ? 'text-[var(--success)]' : 'text-[var(--warning)]'
                      }`}
                    >
                      {activeOffer ? `${activeOffer.available} sản phẩm` : '—'}
                    </strong>
                  </div>
                  <div className="sh-fact-tile">
                    <span className="text-[11px] font-semibold text-[var(--text-muted)]">Số nhà bán</span>
                    <strong className="text-sm tabular-nums">{result.data.offers.length} lựa chọn</strong>
                  </div>
                  <div className="sh-fact-tile">
                    <span className="text-[11px] font-semibold text-[var(--text-muted)]">Tiền tệ</span>
                    <strong className="text-sm">BRL (Real Brazil)</strong>
                  </div>
                  <div className="sh-fact-tile">
                    <span className="text-[11px] font-semibold text-[var(--text-muted)]">Phí vận chuyển</span>
                    <strong className="text-sm">Tính khi báo giá</strong>
                  </div>
                </div>
              </div>

              <div className="surface-card p-5 flex flex-col gap-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-col gap-0.5">
                    <h2 className="m-0 text-sm font-bold">Nhà bán &amp; mức giá</h2>
                    <span className="text-[11px] text-[var(--text-muted)]">
                      Chọn nhà bán phù hợp về khu vực gửi hàng, tồn kho và giá bán
                    </span>
                  </div>
                  <Badge tone="neutral">{result.data.offers.length} nhà bán</Badge>
                </div>

                <fieldset className="m-0 flex flex-col gap-2.5 border-0 p-0">
                  <legend className="visually-hidden">Chọn nhà bán và mức giá</legend>
                  {result.data.offers.map((offer) => (
                    <Offer
                      key={offer.sku}
                      item={offer}
                      active={activeOffer?.sku === offer.sku}
                      choose={handleSelectOffer}
                    />
                  ))}
                </fieldset>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <div className="surface-card p-3 flex items-center gap-2.5 text-xs">
                  <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[var(--success-bg)] text-[var(--success)]">
                    <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div className="flex flex-col">
                    <strong className="leading-tight">Giá BRL minh bạch</strong>
                    <span className="text-[11px] text-[var(--text-muted)]">Chốt giá khi báo giá</span>
                  </div>
                </div>
                <div className="surface-card p-3 flex items-center gap-2.5 text-xs">
                  <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-sky-500/10 text-sky-700 dark:text-sky-300">
                    <Package className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div className="flex flex-col">
                    <strong className="leading-tight">Tồn kho thực tế</strong>
                    <span className="text-[11px] text-[var(--text-muted)]">Giữ chỗ tự động khi đặt</span>
                  </div>
                </div>
                <div className="surface-card p-3 flex items-center gap-2.5 text-xs">
                  <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[var(--warning-bg)] text-[var(--warning)]">
                    <Truck className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div className="flex flex-col">
                    <strong className="leading-tight">Theo dõi vận đơn</strong>
                    <span className="text-[11px] text-[var(--text-muted)]">Cập nhật từng bước giao</span>
                  </div>
                </div>
              </div>
            </div>

            {/* Right column (4-5 cols): Sticky Purchase Card */}
            {activeOffer ? (
              <aside className="lg:col-span-5 xl:col-span-4 lg:sticky lg:top-[84px]">
                <div className="surface-card p-5 flex flex-col gap-4">
                  <div className="flex flex-col gap-1">
                    <span className="text-[11px] font-semibold text-[var(--text-muted)]">
                      Giá lựa chọn hiện tại
                    </span>
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="text-3xl font-extrabold tabular-nums tracking-tight text-[var(--accent)]">
                        {formatBRLMinor(activeOffer.price_minor)}
                      </span>
                      <Badge tone={activeOffer.available <= 0 ? 'warning' : 'success'}>
                        {activeOffer.available <= 0 ? 'Hết hàng' : `Còn ${activeOffer.available}`}
                      </Badge>
                    </div>
                  </div>

                  <dl className="m-0 rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)] p-3 flex flex-col gap-1.5 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <dt className="text-[var(--text-muted)]">Nhà bán</dt>
                      <dd className="m-0 font-semibold font-mono">
                        {shortId(activeOffer.seller_id, 4, 4)} ({activeOffer.seller_state})
                      </dd>
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <dt className="text-[var(--text-muted)]">SKU</dt>
                      <dd className="m-0">
                        <button
                          type="button"
                          className="sh-chip-copy py-0.5 px-1.5 text-[11px]"
                          title={activeOffer.sku}
                          onClick={() => copyText(activeOffer.sku, 'Đã sao chép SKU.')}
                        >
                          {shortId(activeOffer.sku, 6, 4)}
                        </button>
                      </dd>
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <dt className="text-[var(--text-muted)]">Giao hàng</dt>
                      <dd className="m-0">Tính phí tại Checkout</dd>
                    </div>
                  </dl>

                  <div className="border-t border-[var(--border-color)] pt-3 flex flex-col gap-3">
                    {canShop ? (
                      <>
                        <div className="flex items-center justify-between gap-3">
                          <div className="flex items-center gap-2">
                            <span className="text-xs font-semibold text-[var(--text-muted)]">Số lượng</span>
                            <div className="sh-qty-box" role="group" aria-label="Chọn số lượng">
                              <button
                                type="button"
                                className="sh-qty-btn"
                                disabled={clampedQty <= 1 || activeOffer.available <= 0}
                                aria-label="Giảm số lượng"
                                onClick={() => setQty((prev) => Math.max(1, prev - 1))}
                              >
                                −
                              </button>
                              <span className="sh-qty-val">{activeOffer.available <= 0 ? 0 : clampedQty}</span>
                              <button
                                type="button"
                                className="sh-qty-btn"
                                disabled={clampedQty >= activeOffer.available || activeOffer.available <= 0}
                                aria-label="Tăng số lượng"
                                onClick={() => setQty((prev) => Math.min(activeOffer.available, prev + 1))}
                              >
                                +
                              </button>
                            </div>
                          </div>
                          <div className="text-right">
                            <div className="text-[11px] text-[var(--text-muted)]">Tạm tính</div>
                            <div className="text-sm font-extrabold tabular-nums">
                              {formatBRLMinor(activeOffer.price_minor * (activeOffer.available <= 0 ? 0 : clampedQty))}
                            </div>
                          </div>
                        </div>

                        <div className="flex flex-col gap-2">
                          <Button
                            type="button"
                            className="w-full"
                            disabled={activeOffer.available <= 0}
                            isLoading={add.isPending && Boolean(add.variables?.goCart)}
                            onClick={() => add.mutate({ selectedSku: activeOffer.sku, count: clampedQty, goCart: true })}
                          >
                            Mua ngay
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            className="w-full"
                            disabled={activeOffer.available <= 0}
                            isLoading={add.isPending && !add.variables?.goCart}
                            onClick={() => add.mutate({ selectedSku: activeOffer.sku, count: clampedQty, goCart: false })}
                          >
                            Thêm vào giỏ hàng
                          </Button>
                        </div>

                        {add.isSuccess && !add.variables?.goCart ? (
                          <Link to="/cart" className="text-center text-xs font-semibold text-[var(--accent)] no-underline hover:underline">
                            Đã thêm · Xem giỏ hàng →
                          </Link>
                        ) : null}
                        {add.isError ? <CommerceError error={add.error} /> : null}
                      </>
                    ) : session.data?.user ? (
                      <div className="rounded-xl border border-sky-500/30 bg-sky-500/10 p-3 flex flex-col gap-2.5 text-xs text-sky-800 dark:text-sky-200">
                        <p className="m-0">
                          <strong>Đang xem với tài khoản {isAdmin ? 'Quản trị (ADMIN)' : 'nội bộ'}.</strong> Tài khoản này không tạo đơn trực tiếp trên storefront.
                        </p>
                        <div className="flex flex-col gap-1.5">
                          {isAdmin ? (
                            <a
                              href={`/admin/catalog?q=${encodeURIComponent(activeOffer.sku)}`}
                              className="sh-btn sh-btn-primary min-block-size-[2.1rem] w-full text-xs no-underline"
                            >
                              Sửa trong Admin Catalog
                            </a>
                          ) : null}
                          <a
                            href={commerceLoginUrl('shop', '/shop' + location.pathname + location.search)}
                            className="sh-btn sh-btn-outline min-block-size-[2.1rem] w-full text-xs no-underline"
                          >
                            Chuyển sang tài khoản mua
                          </a>
                        </div>
                      </div>
                    ) : session.error && !sessionNeedsLogin ? (
                      <CommerceError error={session.error} retry={() => session.refetch()} />
                    ) : !session.isPending ? (
                      <div className="flex flex-col gap-2">
                        <a
                          className="sh-btn sh-btn-primary w-full no-underline"
                          href={commerceLoginUrl('shop', '/shop' + location.pathname + location.search)}
                        >
                          Đăng nhập để mua hàng
                        </a>
                        <p className="m-0 text-center text-[11px] text-[var(--text-muted)]">
                          Đăng nhập tài khoản khách hàng để thêm vào giỏ và tính phí giao hàng theo địa chỉ.
                        </p>
                      </div>
                    ) : null}
                  </div>
                </div>
              </aside>
            ) : null}
          </section>

          {/* Below-the-fold Tabbed Details */}
          <section className="surface-card overflow-hidden p-0">
            <div role="tablist" aria-label="Thông tin chi tiết sản phẩm" className="sc-status-tablist border-b border-[var(--border-color)]">
              {([
                ['specs', 'Thông số & mã định danh'],
                ['shipping', 'Vận chuyển & chính sách'],
                ['reviews', 'Đánh giá khách hàng'],
              ] as const).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === key}
                  className="sc-status-tab"
                  onClick={() => setActiveTab(key)}
                >
                  {label}
                </button>
              ))}
            </div>

            {activeTab === 'specs' && (
              <div className="p-5">
                <div className="overflow-hidden rounded-xl border border-[var(--border-color)]">
                  <table className="sh-spec-table">
                    <tbody>
                      <tr>
                        <th scope="row">Danh mục</th>
                        <td>{result.data.category_name}</td>
                      </tr>
                      <tr>
                        <th scope="row">Mã sản phẩm (product_id)</th>
                        <td className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs break-all">{result.data.product_id}</span>
                          <button
                            type="button"
                            className="sh-chip-copy"
                            onClick={() => copyText(result.data.product_id, 'Đã sao chép mã sản phẩm.')}
                          >
                            Sao chép
                          </button>
                        </td>
                      </tr>
                      {activeOffer ? (
                        <>
                          <tr>
                            <th scope="row">SKU đang chọn</th>
                            <td className="flex flex-wrap items-center gap-2">
                              <span className="font-mono text-xs break-all">{activeOffer.sku}</span>
                              <button
                                type="button"
                                className="sh-chip-copy"
                                onClick={() => copyText(activeOffer.sku, 'Đã sao chép SKU.')}
                              >
                                Sao chép
                              </button>
                            </td>
                          </tr>
                          <tr>
                            <th scope="row">Nhà bán (seller_id)</th>
                            <td className="font-mono text-xs break-all">{activeOffer.seller_id}</td>
                          </tr>
                          <tr>
                            <th scope="row">Khu vực gửi hàng</th>
                            <td>
                              Bang {activeOffer.seller_state}
                              {BRAZIL_STATES[activeOffer.seller_state] ? ` (${BRAZIL_STATES[activeOffer.seller_state]})` : ''}
                            </td>
                          </tr>
                          <tr>
                            <th scope="row">Tồn khả dụng</th>
                            <td className={`font-semibold tabular-nums ${activeOffer.available > 0 ? 'text-[var(--success)]' : 'text-[var(--warning)]'}`}>
                              {activeOffer.available} sản phẩm
                            </td>
                          </tr>
                        </>
                      ) : null}
                      <tr>
                        <th scope="row">Mô tả &amp; kích thước đóng gói</th>
                        <td className="text-[var(--text-muted)]">
                          Dataset hiện chưa cung cấp trường mô tả chi tiết, trọng lượng hoặc hình ảnh gốc.
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {activeTab === 'shipping' && (
              <div className="p-5 grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                <div className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)] p-4 flex flex-col gap-1.5">
                  <strong className="text-sm">Tính phí &amp; dự kiến giao</strong>
                  <p className="m-0 text-[var(--text-muted)]">
                    Phí vận chuyển và ngày dự kiến giao được tính theo địa chỉ nhận hàng tại bước báo giá trước khi xác nhận đặt đơn.
                  </p>
                </div>
                <div className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)] p-4 flex flex-col gap-1.5">
                  <strong className="text-sm">Giữ tồn &amp; xác nhận đơn</strong>
                  <p className="m-0 text-[var(--text-muted)]">
                    Hệ thống giữ chỗ số lượng thực tế ngay khi bạn tạo đơn hàng và cập nhật tự động theo trạng thái thanh toán.
                  </p>
                </div>
                <div className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)] p-4 flex flex-col gap-1.5">
                  <strong className="text-sm">Đánh giá sau khi giao</strong>
                  <p className="m-0 text-[var(--text-muted)]">
                    Khách hàng đã nhận hàng có thể gửi đánh giá 1–5★ trực tiếp trong trang chi tiết đơn đã giao.
                  </p>
                </div>
              </div>
            )}

            {activeTab === 'reviews' && (
              <div className="p-5">
                <div className="rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-subtle)] p-5 text-center flex flex-col items-center gap-1.5">
                  <strong className="text-sm">Chưa có đánh giá công khai cho sản phẩm này</strong>
                  <p className="m-0 max-w-md text-xs text-[var(--text-muted)]">
                    Không hiển thị điểm sao giả lập. Hiện API đánh giá chỉ gắn với từng đơn đã giao của người mua.
                  </p>
                </div>
              </div>
            )}
          </section>

          {/* Related Products (compact text-only cards from real catalog API) */}
          {relatedItems.length > 0 ? (
            <section className="flex flex-col gap-3">
              <div className="flex items-end justify-between gap-3">
                <div className="flex flex-col gap-0.5">
                  <h2 className="m-0 text-base font-extrabold tracking-tight">Sản phẩm cùng danh mục</h2>
                  <span className="text-xs text-[var(--text-muted)]">
                    Gợi ý cùng ngành hàng {result.data.category_name}
                  </span>
                </div>
                {categoryId ? (
                  <Link
                    to={`/?category_id=${encodeURIComponent(categoryId)}`}
                    className="whitespace-nowrap text-xs font-bold text-[var(--accent)] no-underline hover:underline"
                  >
                    Xem thêm →
                  </Link>
                ) : null}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                {relatedItems.map((item) => (
                  <Link
                    key={item.sku}
                    to={`/products/${item.product_id}?sku=${encodeURIComponent(item.sku)}`}
                    className="sh-related-card"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <Badge tone="neutral" className="px-2 py-0 text-[10px]">
                        {item.category_name}
                      </Badge>
                      <span className="text-[11px] text-[var(--text-muted)]">Bang {item.seller_state}</span>
                    </div>
                    <strong className="text-sm leading-snug line-clamp-2">{item.name}</strong>
                    <div className="mt-auto flex items-center justify-between gap-2 border-t border-[var(--border-color)] pt-2">
                      <span className="text-sm font-extrabold tabular-nums text-[var(--accent)]">
                        {formatBRLMinor(item.price_minor)}
                      </span>
                      <span className="text-[11px] font-semibold text-[var(--text-muted)]">Xem →</span>
                    </div>
                  </Link>
                ))}
              </div>
            </section>
          ) : null}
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

function Offer({ item, active, choose }: { item: Listing; active: boolean; choose: (sku: string) => void }) {
  return (
    <label
      className={`flex items-center gap-3 rounded-xl border p-3.5 cursor-pointer transition-colors ${
        active
          ? 'border-[var(--accent)] bg-[var(--warm-surface)]'
          : 'border-[var(--border-color)] bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)]'
      }`}
    >
      <input
        type="radio"
        name="offer"
        checked={active}
        onChange={() => choose(item.sku)}
        className="h-4 w-4 accent-[var(--accent)] cursor-pointer shrink-0"
      />
      <div className="min-w-0 flex-1 flex flex-col gap-0.5">
        <div className="flex flex-wrap items-center gap-2">
          <strong className="text-sm">Nhà bán {shortId(item.seller_id, 4, 4)}</strong>
          <Badge tone="neutral" className="px-1.5 py-0 text-[10px]">Bang {item.seller_state}</Badge>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[11px] tabular-nums text-[var(--text-muted)]">
          <span className="font-mono">SKU: {shortId(item.sku, 6, 4)}</span>
          <span aria-hidden="true">·</span>
          <span className={item.available > 0 ? 'font-semibold text-[var(--success)]' : 'font-semibold text-[var(--warning)]'}>
            {item.available > 0 ? `Còn ${item.available} khả dụng` : 'Hết hàng'}
          </span>
        </div>
      </div>
      <div className="shrink-0 text-right">
        <span className="text-base font-extrabold tabular-nums text-[var(--text-primary)]">
          {formatBRLMinor(item.price_minor)}
        </span>
      </div>
    </label>
  )
}

const blankAddress = {
  label: '', recipient_name: '', recipient_phone: '', street: '', number: '', city: '', state: '', zip_code: '',
  delivery_instructions: '',
}
const addressFields = [
  ['label', 'Nhãn địa chỉ'], ['recipient_name', 'Tên người nhận'], ['recipient_phone', 'Số điện thoại người nhận'],
  ['street', 'Đường'], ['number', 'Số nhà'], ['city', 'Thành phố'], ['state', 'Bang'],
  ['zip_code', 'Mã bưu chính'], ['delivery_instructions', 'Chỉ dẫn giao hàng'],
] as const

function Account() {
  const session = useSession()
  if (session.isPending) return <LoadingList />
  if (session.isError && session.error instanceof ApiRequestError && session.error.status === 401) {
    return <CommerceLoginRedirect to={commerceLoginUrl('shop', '/shop/account')} />
  }
  if (session.isError) return <CommerceError error={session.error} retry={() => session.refetch()} />
  if (!hasRole(session.data.user, 'USER')) return <CustomerAccessNotice user={session.data.user} section="Hồ sơ khách hàng" />
  return <main className="max-w-3xl space-y-5"><h1 className="m-0 text-2xl font-bold">Hồ sơ</h1><ProfileForm /><Addresses /></main>
}

function ProfileForm() {
  const client = useQueryClient()
  const profile = useQuery({ queryKey: ['commerce-profile'], queryFn: commerceApi.profile })
  const mutation = useMutation({
    mutationFn: commerceApi.updateProfile,
    onSuccess: (updated) => {
      client.setQueryData(['commerce-profile'], updated)
      void client.invalidateQueries({ queryKey: ['commerce-session'] })
    },
  })
  if (profile.isPending) return <LoadingList />
  if (profile.isError) return <CommerceError error={profile.error} retry={() => profile.refetch()} />
  return (
    <Card className="p-4">
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault()
          mutation.mutate(String(new FormData(event.currentTarget).get('name')))
        }}
      >
        <label className="block text-sm font-semibold">
          Họ tên
          <Input className="mt-1" name="name" defaultValue={profile.data.name} required maxLength={120} />
        </label>
        <p className="text-sm">{profile.data.email}</p>
        {mutation.isError && <CommerceError error={mutation.error} />}
        {mutation.isSuccess && <p role="status" className="text-sm">Đã lưu hồ sơ.</p>}
        <Button type="submit" isLoading={mutation.isPending}>Lưu hồ sơ</Button>
      </form>
    </Card>
  )
}

function Addresses() {
  const client = useQueryClient()
  const [editing, setEditing] = useState<Address | null | undefined>()
  const result = useQuery({ queryKey: ['commerce-addresses'], queryFn: commerceApi.addresses })
  const saved = () => {
    setEditing(undefined)
    void client.invalidateQueries({ queryKey: ['commerce-addresses'] })
  }
  const save = useMutation({
    mutationFn: (address: AddressInput) => commerceApi.saveAddress(address, editing?.address_id),
    onSuccess: saved,
  })
  const remove = useMutation({ mutationFn: commerceApi.deleteAddress, onSuccess: saved })
  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="m-0 text-lg font-bold">Sổ địa chỉ</h2>
        <Button variant="outline" onClick={() => { save.reset(); setEditing(null) }}>Thêm địa chỉ</Button>
      </div>
      {result.isPending ? <LoadingList /> : result.isError ? <CommerceError error={result.error} retry={() => result.refetch()} />
        : result.data.length === 0 ? <p>Chưa có địa chỉ giao hàng.</p> : result.data.map((address) => (
          <Card key={address.address_id} className="space-y-2 p-4">
            <strong>{address.label}</strong>
            <p className="m-0 text-sm">{address.recipient_name || 'Chưa có tên người nhận'} · {address.recipient_phone || 'Chưa có số điện thoại'}</p>
            <p className="m-0 text-sm">{address.street} {address.number}, {address.city} · {address.state} · {address.zip_code}</p>
            <div className="flex gap-2">
              <Button variant="outline" size="sm" onClick={() => { save.reset(); setEditing(address) }}>Sửa</Button>
              <Button variant="ghost" size="sm" disabled={remove.isPending} onClick={() => remove.mutate(address.address_id)}>Xóa</Button>
            </div>
          </Card>
        ))}
      {remove.isError && <CommerceError error={remove.error} />}
      {editing !== undefined && (
        <Card className="p-4">
          <form
            key={editing?.address_id ?? 'new'}
            className="grid gap-3 sm:grid-cols-2"
            onSubmit={(event) => {
              event.preventDefault()
              const values = new FormData(event.currentTarget)
              const draft = Object.fromEntries(addressFields.map(([key]) => [key, String(values.get(key)).trim()])) as unknown as AddressInput
              save.mutate({ ...draft, state: draft.state.toUpperCase() })
            }}
          >
            {addressFields.map(([key, label]) => (
              <label key={key} className="grid gap-1 text-sm font-semibold">
                {label}
                <Input
                  name={key}
                  type={key === 'recipient_phone' ? 'tel' : 'text'}
                  defaultValue={(editing ?? blankAddress)[key] ?? ''}
                  required={key !== 'delivery_instructions'}
                  maxLength={key === 'state' ? 2 : key === 'delivery_instructions' ? 500 : 120}
                />
              </label>
            ))}
            {save.isError && <CommerceError error={save.error} />}
            <div className="flex gap-2 sm:col-span-2">
              <Button type="submit" isLoading={save.isPending}>Lưu địa chỉ</Button>
              <Button type="button" variant="outline" onClick={() => setEditing(undefined)}>Hủy</Button>
            </div>
          </form>
        </Card>
      )}
    </section>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode><QueryClientProvider client={queryClient}><BrowserRouter basename="/shop"><Storefront /></BrowserRouter></QueryClientProvider></StrictMode>,
)
