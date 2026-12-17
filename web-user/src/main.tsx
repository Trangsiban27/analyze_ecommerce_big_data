import { QueryClient, QueryClientProvider, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowLeft,
  ArrowRight,
  Image as ImageIcon,
  LogIn,
  LogOut,
  Moon,
  Search,
  ShoppingBag,
  Sun,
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

function ProductPage() {
  const { productId = '' } = useParams()
  const [params] = useSearchParams()
  const requestedSku = params.get('sku')
  const [sku, setSku] = useState(requestedSku)
  useEffect(() => setSku(requestedSku), [productId, requestedSku])
  const result = useQuery({ queryKey: ['product', productId], queryFn: () => commerceApi.detail(productId) })
  const session = useSession()
  const canShop = hasRole(session.data?.user, 'USER')
  const sessionNeedsLogin = session.error instanceof ApiRequestError && session.error.status === 401
  const location = useLocation()
  const query = useQueryClient()
  const add = useMutation({
    mutationFn: async (selectedSku: string) => {
      const cart = await commerceApi.cart()
      const quantity = cart.items.find((item) => item.sku === selectedSku)?.qty ?? 0
      return commerceApi.saveCartItem(selectedSku, quantity + 1)
    },
    onSuccess: () => void query.invalidateQueries({ queryKey: ['commerce-cart'] }),
  })

  const activeOffer = result.data?.offers.find((offer) => offer.sku === (sku ?? result.data?.offers[0]?.sku))
    ?? result.data?.offers[0]

  return (
    <main className="space-y-6">
      <Link
        to="/"
        className="inline-flex items-center gap-2 rounded-full border border-[var(--border-strong)] bg-[var(--bg-surface)] px-4 py-2 text-xs font-bold text-[var(--text-primary)] no-underline hover:border-[var(--accent)] hover:text-[var(--accent)] min-h-[38px]"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        <span>Quay lại danh sách sản phẩm</span>
      </Link>

      {result.isPending ? <LoadingList /> : result.isError ? <CommerceError error={result.error} retry={() => result.refetch()} /> : (
        <section className="grid gap-6 lg:gap-10 md:grid-cols-12 items-start">
          <div className="md:col-span-6 space-y-3">
            <div className="aspect-[4/3] rounded-2xl overflow-hidden border border-[var(--border-color)] bg-[var(--bg-surface)]">
              <ProductImagePlaceholder
                large
                categoryName={result.data.category_name}
                sku={activeOffer?.sku}
              />
            </div>
            <div className="grid grid-cols-3 gap-2.5 text-xs">
              <div className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-surface)] p-3 text-center font-semibold text-[var(--text-muted)]">
                Giá BRL minh bạch
              </div>
              <div className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-surface)] p-3 text-center font-semibold text-[var(--text-muted)]">
                Tồn kho thực tế
              </div>
              <div className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-surface)] p-3 text-center font-semibold text-[var(--text-muted)]">
                Nhiều nhà bán
              </div>
            </div>
          </div>

          <div className="md:col-span-6 space-y-5">
            <div className="space-y-2">
              <span className="inline-flex items-center rounded-full border border-[var(--border-color)] bg-[var(--warm-surface)] px-3 py-1 text-xs font-bold text-[var(--accent)]">
                {result.data.category_name}
              </span>
              <h1 className="m-0 text-2xl sm:text-3xl font-extrabold tracking-tight text-[var(--text-primary)]">
                {result.data.name}
              </h1>
              <p className="m-0 font-mono text-xs text-[var(--text-muted)]">
                Mã sản phẩm: {result.data.product_id}
              </p>
            </div>

            <fieldset className="m-0 grid gap-2.5 border-0 p-0">
              <legend className="mb-2 text-sm font-bold text-[var(--text-primary)]">Chọn nhà bán &amp; mức giá</legend>
              {result.data.offers.map((offer) => (
                <Offer
                  key={offer.sku}
                  item={offer}
                  active={activeOffer?.sku === offer.sku}
                  choose={setSku}
                />
              ))}
            </fieldset>

            {activeOffer && (
              <div className="rounded-2xl border border-[var(--border-color)] bg-[var(--bg-surface)] p-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="text-xs text-[var(--text-muted)]">Giá lựa chọn hiện tại</div>
                  <div className="text-2xl font-extrabold text-[var(--accent)] tabular-nums">
                    {formatBRLMinor(activeOffer.price_minor)}
                  </div>
                </div>
                <span className="text-xs font-mono text-[var(--text-muted)]">
                  SKU: {activeOffer.sku}
                </span>
                {canShop ? (
                  <Button type="button" disabled={!activeOffer.available} isLoading={add.isPending}
                          onClick={() => add.mutate(activeOffer.sku)}>Thêm vào giỏ</Button>
                ) : session.data?.user ? (
                  <span className="text-sm text-[var(--text-muted)]">Tài khoản hiện tại chưa có quyền mua hàng.</span>
                ) : session.error && !sessionNeedsLogin ? (
                  <CommerceError error={session.error} retry={() => session.refetch()} />
                ) : !session.isPending && (
                  <a className="sh-btn sh-btn-primary" href={commerceLoginUrl('shop', '/shop' + location.pathname + location.search)}>Đăng nhập để mua</a>
                )}
                {add.isSuccess && <Link to="/cart" className="text-sm font-semibold">Đã thêm · Xem giỏ hàng</Link>}
                {add.isError && <CommerceError error={add.error} />}
              </div>
            )}
          </div>
        </section>
      )}
    </main>
  )
}

function Offer({ item, active, choose }: { item: Listing; active: boolean; choose: (sku: string) => void }) {
  return (
    <label
      className={`flex items-center gap-3 rounded-xl border p-3.5 cursor-pointer transition-colors ${
        active
          ? 'border-[var(--accent)] bg-[var(--warm-surface)]'
          : 'border-[var(--border-strong)] bg-[var(--bg-surface)] hover:bg-[var(--bg-subtle)]'
      }`}
    >
      <input
        type="radio"
        name="offer"
        checked={active}
        onChange={() => choose(item.sku)}
        className="h-4 w-4 accent-[var(--accent)] cursor-pointer"
      />
      <span className="min-w-0 flex-1">
        <span className="block break-all font-mono text-xs text-[var(--text-muted)]">{item.sku}</span>
        <span className="mt-0.5 block text-sm font-bold tabular-nums text-[var(--text-primary)]">
          {item.seller_state} · {formatBRLMinor(item.price_minor)}
        </span>
      </span>
      {stockLabel(item.available)}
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
