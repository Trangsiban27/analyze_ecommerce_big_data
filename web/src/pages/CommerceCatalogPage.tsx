import { keepPreviousData, useQuery } from '@tanstack/react-query'
import {
  Copy,
  Download,
  MoreHorizontal,
  Plus,
  RotateCcw,
  Search,
  ShoppingBag,
} from 'lucide-react'
import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { commerceApi, type AdminListing } from '../api/commerce'
import {
  BulkCatalogModal,
  CatalogEditDrawer,
  CreateProductModal,
  type DrawerTab,
} from '../components/CatalogDrawers'
import { CommerceError, LoadingList, PageControls } from '../components/CommerceList'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { usePagination } from '../hooks/usePagination'
import { formatBRLMinor } from '../lib/format'

type QuickTab = 'all' | 'visible' | 'hidden' | 'out_of_stock' | 'in_stock'
type ViewMode = 'table' | 'grid'

function shortHash(value: string): string {
  return value.length > 10 ? `${value.slice(0, 4)}…${value.slice(-4)}` : value
}

function exportListingsCsv(filename: string, items: AdminListing[]) {
  const esc = (v: string | number | boolean) => {
    const s = String(v ?? '')
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
  }
  const headers = [
    'sku',
    'product_id',
    'name',
    'category_name',
    'seller_id',
    'seller_state',
    'price_brl',
    'price_version',
    'on_hand',
    'reserved',
    'available',
    'visible',
  ]
  const csv = [
    headers.join(','),
    ...items.map((item) =>
      [
        item.sku,
        item.product_id,
        item.name,
        item.category_name,
        item.seller_id,
        item.seller_state,
        (item.price_minor / 100).toFixed(2),
        item.price_version,
        item.on_hand,
        item.reserved,
        item.available,
        item.visible,
      ]
        .map(esc)
        .join(','),
    ),
  ].join('\n')
  const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

function getStockBar(item: AdminListing) {
  if (item.available <= 0) {
    return {
      color: 'var(--error)',
      tone: 'error' as const,
      label: 'Hết hàng',
      pct: 0,
    }
  }
  if (item.available <= 5) {
    return {
      color: 'var(--warning)',
      tone: 'warning' as const,
      label: `Còn ${item.available} · Thấp`,
      pct: Math.min(100, item.available * 14),
    }
  }
  return {
    color: 'var(--success)',
    tone: 'success' as const,
    label: `${item.available} khả dụng`,
    pct: Math.min(100, Math.round((item.available / 25) * 100)),
  }
}

const TILE_TONES = [
  'bg-sky-500/10 text-sky-700 dark:text-sky-300 border-sky-500/25',
  'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25',
  'bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/25',
  'bg-teal-500/10 text-teal-700 dark:text-teal-300 border-teal-500/25',
  'bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/25',
]

function tileToneFor(sku: string): string {
  const code = sku.charCodeAt(0) || 0
  return TILE_TONES[code % TILE_TONES.length]
}

export function CommerceProductsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const activeQuery = searchParams.get('q') ?? ''
  const activeCategory = searchParams.get('category_id') ?? ''

  const [searchInput, setSearchInput] = useState(activeQuery)
  const [prevUrlQuery, setPrevUrlQuery] = useState(activeQuery)
  if (activeQuery !== prevUrlQuery) {
    setPrevUrlQuery(activeQuery)
    setSearchInput(activeQuery)
  }
  const [activeTab, setActiveTab] = useState<QuickTab>('all')
  const [viewMode, setViewMode] = useState<ViewMode>('table')
  const [createOpen, setCreateOpen] = useState(false)
  const [drawerState, setDrawerState] = useState<{
    item: AdminListing
    tab: DrawerTab
  } | null>(null)
  const [selectedSkus, setSelectedSkus] = useState<Set<string>>(new Set())
  const [bulkMode, setBulkMode] = useState<'hide' | 'show' | 'restock10' | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [menuItem, setMenuItem] = useState<AdminListing | null>(null)

  const toastTimerRef = useRef<number | null>(null)
  const menuPopoverRef = useRef<HTMLUListElement>(null)
  const menuId = useId()
  const tableTitleId = useId()

  useEffect(() => {
    return () => {
      if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current)
    }
  }, [])

  const showToast = (msg: string) => {
    setToast(msg)
    if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current)
    toastTimerRef.current = window.setTimeout(() => setToast(null), 2800)
  }

  const filterScope = `${activeQuery}\u0000${activeCategory}\u0000${activeTab}`
  const pagination = usePagination(filterScope)
  const { page, limit } = pagination

  const categories = useQuery({
    queryKey: ['commerce-catalog-categories'],
    queryFn: commerceApi.categories,
    staleTime: 5 * 60_000,
  })

  // Lightweight live KPI queries using real MongoDB total_matching counts
  const kpiAll = useQuery({
    queryKey: ['commerce-catalog-kpi', 'all'],
    queryFn: () => commerceApi.adminProducts(1, 1),
    staleTime: 60_000,
  })
  const kpiVisible = useQuery({
    queryKey: ['commerce-catalog-kpi', 'visible'],
    queryFn: () => commerceApi.adminProducts(1, 1, { visible: 'true' }),
    staleTime: 60_000,
  })
  const kpiHidden = useQuery({
    queryKey: ['commerce-catalog-kpi', 'hidden'],
    queryFn: () => commerceApi.adminProducts(1, 1, { visible: 'false' }),
    staleTime: 60_000,
  })
  const kpiOut = useQuery({
    queryKey: ['commerce-catalog-kpi', 'out'],
    queryFn: () => commerceApi.adminProducts(1, 1, { stock_status: 'out_of_stock' }),
    staleTime: 60_000,
  })

  const visibleFilter =
    activeTab === 'visible' ? 'true' : activeTab === 'hidden' ? 'false' : undefined
  const stockFilter =
    activeTab === 'out_of_stock'
      ? 'out_of_stock'
      : activeTab === 'in_stock'
        ? 'in_stock'
        : undefined

  const result = useQuery({
    queryKey: [
      'commerce-products',
      page,
      limit,
      activeQuery,
      activeCategory,
      activeTab,
    ],
    queryFn: () =>
      commerceApi.adminProducts(page, limit, {
        q: activeQuery,
        category_id: activeCategory,
        visible: visibleFilter,
        stock_status: stockFilter,
      }),
    placeholderData: keepPreviousData,
  })

  const items = result.data?.items ?? []
  const total = result.data?.total_matching ?? null
  const firstRow = total == null || items.length === 0 ? 0 : (page - 1) * limit + 1
  const lastRow = total == null ? items.length : Math.min(page * limit, total)

  const selectedItems = useMemo(
    () => items.filter((item) => selectedSkus.has(item.sku)),
    [items, selectedSkus],
  )
  const allVisibleSelected = items.length > 0 && selectedItems.length === items.length

  const updateUrlParams = (nextQ: string, nextCat: string) => {
    const next = new URLSearchParams()
    if (nextQ) next.set('q', nextQ)
    if (nextCat) next.set('category_id', nextCat)
    setSearchParams(next, { replace: true })
  }

  const applySearch = (e: FormEvent) => {
    e.preventDefault()
    const trimmed = searchInput.trim()
    setSelectedSkus(new Set())
    updateUrlParams(trimmed, activeCategory)
  }

  const setQuickTab = (tab: QuickTab) => {
    setSelectedSkus(new Set())
    setActiveTab(tab)
  }

  const resetFilters = () => {
    setSearchInput('')
    setSelectedSkus(new Set())
    setActiveTab('all')
    setSearchParams({}, { replace: true })
  }

  const toggleRow = (sku: string) => {
    setSelectedSkus((prev) => {
      const next = new Set(prev)
      if (next.has(sku)) next.delete(sku)
      else next.add(sku)
      return next
    })
  }

  const toggleAllRows = () => {
    if (allVisibleSelected) setSelectedSkus(new Set())
    else setSelectedSkus(new Set(items.map((x) => x.sku)))
  }

  const copyValue = async (val: string, label: string) => {
    try {
      await navigator.clipboard.writeText(val)
    } catch {
      /* ignore clipboard unavailability */
    }
    showToast(`Đã sao chép ${label}: ${shortHash(val)}`)
  }

  const openActionPopover = (item: AdminListing, triggerEl: HTMLButtonElement) => {
    setMenuItem(item)
    const menuEl = menuPopoverRef.current
    if (!menuEl) return
    const rect = triggerEl.getBoundingClientRect()
    menuEl.style.position = 'fixed'
    menuEl.style.top = `${Math.min(window.innerHeight - 200, rect.bottom + 4)}px`
    menuEl.style.left = `${Math.max(8, rect.right - 200)}px`
    if (typeof menuEl.showPopover === 'function') {
      menuEl.showPopover()
    }
  }

  const closeActionPopover = () => {
    menuPopoverRef.current?.hidePopover?.()
  }

  const kpiCards: Array<{
    tab: QuickTab
    label: string
    value: number | null | undefined
    hint: string
    dotClass: string
    hintClass: string
  }> = [
    {
      tab: 'all',
      label: 'Tổng listing',
      value: kpiAll.data?.total_matching,
      hint: 'Toàn bộ SKU trên Catalog',
      dotClass: 'bg-teal-500',
      hintClass: 'text-[var(--text-muted)]',
    },
    {
      tab: 'visible',
      label: 'Đang bán',
      value: kpiVisible.data?.total_matching,
      hint: 'Đang hiển thị trên /shop/',
      dotClass: 'bg-emerald-500',
      hintClass: 'text-[var(--success)]',
    },
    {
      tab: 'out_of_stock',
      label: 'Hết hàng',
      value: kpiOut.data?.total_matching,
      hint: 'Cần bổ sung tồn kho',
      dotClass: 'bg-rose-500',
      hintClass: 'text-[var(--error)]',
    },
    {
      tab: 'hidden',
      label: 'Đã ẩn',
      value: kpiHidden.data?.total_matching,
      hint: 'Tạm ngưng hiển thị',
      dotClass: 'bg-amber-500',
      hintClass: 'text-[var(--warning)]',
    },
  ]

  const statusTabs: Array<{ key: QuickTab; label: string; count?: number | null }> = [
    { key: 'all', label: 'Tất cả', count: kpiAll.data?.total_matching },
    { key: 'visible', label: 'Đang bán', count: kpiVisible.data?.total_matching },
    { key: 'in_stock', label: 'Còn hàng' },
    { key: 'out_of_stock', label: 'Hết hàng', count: kpiOut.data?.total_matching },
    { key: 'hidden', label: 'Đã ẩn', count: kpiHidden.data?.total_matching },
  ]

  return (
    <section className="space-y-4">
      {/* Header Row */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs text-[var(--text-muted)]">
            <span>Quản trị</span>
            <span aria-hidden="true">/</span>
            <span className="font-semibold text-[var(--text-primary)]">Sản phẩm &amp; tồn kho</span>
          </nav>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="m-0 text-2xl font-bold tracking-tight">Sản phẩm &amp; tồn kho</h1>
            {total != null ? (
              <Badge tone="neutral" className="tabular-nums">
                {total.toLocaleString('vi-VN')} listing
              </Badge>
            ) : null}
          </div>
          <p className="m-0 text-sm text-[var(--text-muted)]">
            Quản lý giá bán, tồn khả dụng, người bán và lịch sử chỉnh sửa gọn trong một bảng.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={items.length === 0}
            onClick={() => {
              exportListingsCsv(`olist-catalog-page-${page}.csv`, items)
              showToast(`Đã xuất ${items.length} listing của trang ${page} ra CSV`)
            }}
          >
            <Download className="h-4 w-4" aria-hidden="true" />
            <span>Xuất CSV</span>
          </Button>
          <Button type="button" variant="default" size="sm" onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>Tạo sản phẩm</span>
          </Button>
        </div>
      </div>

      {/* Live Clickable KPI Summary Cards */}
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-3.5">
        {kpiCards.map((card) => {
          const pressed = activeTab === card.tab
          return (
            <button
              key={card.tab}
              type="button"
              aria-pressed={pressed}
              className="kpi-filter-card"
              onClick={() => setQuickTab(pressed && card.tab !== 'all' ? 'all' : card.tab)}
            >
              <div className="flex items-center justify-between gap-2 text-xs font-semibold text-[var(--text-muted)]">
                <span>{card.label}</span>
                <span className={`h-2 w-2 rounded-full ${card.dotClass}`} aria-hidden="true" />
              </div>
              <div className="mt-1.5 text-2xl font-extrabold tabular-nums text-[var(--text-primary)]">
                {card.value == null ? '—' : card.value.toLocaleString('vi-VN')}
              </div>
              <div className={`mt-0.5 text-xs font-medium ${card.hintClass}`}>{card.hint}</div>
            </button>
          )
        })}
      </div>

      {/* Unified Catalog Panel */}
      <section
        aria-labelledby={tableTitleId}
        aria-busy={result.isFetching}
        className="overflow-hidden rounded-2xl border border-[var(--border-color)] bg-[var(--bg-surface)] shadow-sm"
      >
        <h2 id={tableTitleId} className="visually-hidden">
          Danh sách listing sản phẩm
        </h2>

        {/* Tabs + View Switch */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-color)] pr-4">
          <div role="tablist" aria-label="Lọc nhanh trạng thái listing" className="sc-status-tablist flex-1">
            {statusTabs.map((t) => {
              const selected = activeTab === t.key
              return (
                <button
                  key={t.key}
                  type="button"
                  role="tab"
                  className="sc-status-tab"
                  aria-selected={selected}
                  onClick={() => setQuickTab(t.key)}
                >
                  <span>{t.label}</span>
                  {t.count != null ? (
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold tabular-nums leading-none ${
                        selected
                          ? 'bg-[var(--warm-accent)] text-[var(--accent)]'
                          : 'bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                      }`}
                    >
                      {t.count.toLocaleString('vi-VN')}
                    </span>
                  ) : null}
                </button>
              )
            })}
          </div>

          <div className="hidden sm:flex items-center gap-1 py-2" role="group" aria-label="Kiểu hiển thị">
            {(
              [
                ['table', 'Bảng'],
                ['grid', 'Thẻ'],
              ] as const
            ).map(([mode, label]) => (
              <button
                key={mode}
                type="button"
                aria-pressed={viewMode === mode}
                onClick={() => setViewMode(mode)}
                className={`rounded-md border px-2.5 py-1 text-xs font-semibold cursor-pointer ${
                  viewMode === mode
                    ? 'border-[var(--accent)] bg-[var(--accent)] text-[var(--accent-text)]'
                    : 'border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {/* Single-Row Clean Filter Bar */}
        <form
          onSubmit={applySearch}
          className="flex flex-wrap items-center gap-2.5 border-b border-[var(--border-color)] bg-[var(--bg-subtle)]/45 px-4 py-3"
        >
          <div className="relative flex-1 min-w-[210px]">
            <Search
              aria-hidden="true"
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]"
            />
            <Input
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Tìm tên sản phẩm, SKU hoặc mã người bán…"
              aria-label="Tìm tên sản phẩm, SKU hoặc người bán"
              className="!min-block-size-[2.375rem] pl-9 text-xs"
            />
          </div>

          <select
            className="sh-input !min-block-size-[2.375rem] w-auto min-w-[165px] text-xs"
            value={activeCategory}
            aria-label="Lọc theo danh mục"
            onChange={(e) => {
              const cat = e.target.value
              setSelectedSkus(new Set())
              updateUrlParams(activeQuery, cat)
            }}
          >
            <option value="">Tất cả danh mục</option>
            {(categories.data ?? []).map((cat) => (
              <option key={cat.category_id} value={cat.category_id}>
                {cat.name}
              </option>
            ))}
          </select>

          <Button type="submit" variant="outline" size="sm">
            <Search className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Tìm kiếm</span>
          </Button>

          <Button type="button" variant="ghost" size="sm" onClick={resetFilters}>
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Đặt lại</span>
          </Button>
        </form>

        {/* Contextual Bulk Action Bar */}
        {selectedItems.length > 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-2.5 border-b border-[var(--accent)]/25 bg-[var(--warm-surface)] px-4 py-2.5 text-xs">
            <span className="font-semibold text-[var(--accent)]">
              Đã chọn <strong className="tabular-nums">{selectedItems.length}</strong> listing
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setBulkMode('hide')}>
                Ẩn listing
              </Button>
              <Button type="button" variant="outline" size="sm" onClick={() => setBulkMode('show')}>
                Mở bán
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setBulkMode('restock10')}
              >
                +10 tồn kho
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  exportListingsCsv('olist-selected-listings.csv', selectedItems)
                  showToast(`Đã xuất ${selectedItems.length} listing đã chọn ra CSV`)
                }}
              >
                Xuất đã chọn
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setSelectedSkus(new Set())}
              >
                Bỏ chọn
              </Button>
            </div>
          </div>
        ) : null}

        {/* Data Area */}
        {result.isPending ? (
          <div className="p-4">
            <LoadingList />
          </div>
        ) : result.isError ? (
          <div className="p-4">
            <CommerceError error={result.error} retry={() => result.refetch()} />
          </div>
        ) : items.length === 0 ? (
          <div className="grid min-h-48 place-items-center p-6 text-center">
            <div className="space-y-2">
              <p className="m-0 font-semibold">Không tìm thấy sản phẩm phù hợp</p>
              <p className="m-0 text-sm text-[var(--text-muted)]">
                Thử đổi từ khóa hoặc xóa bộ lọc danh mục/trạng thái.
              </p>
              <Button type="button" variant="outline" size="sm" onClick={resetFilters}>
                Xóa bộ lọc
              </Button>
            </div>
          </div>
        ) : viewMode === 'table' ? (
          <div tabIndex={0} role="region" aria-label="Bảng sản phẩm và tồn kho" className="catalog-table-wrap">
            <table className="catalog-grid-table">
              <caption className="visually-hidden">
                Danh sách sản phẩm, giá bán, tồn kho khả dụng và thao tác chỉnh sửa
              </caption>
              <thead>
                <tr>
                  <th scope="col" className="w-10 pl-4">
                    <input
                      type="checkbox"
                      checked={allVisibleSelected}
                      onChange={toggleAllRows}
                      aria-label="Chọn tất cả listing trên trang"
                      className="h-4 w-4 cursor-pointer rounded accent-[var(--accent)]"
                    />
                  </th>
                  <th scope="col">Sản phẩm &amp; SKU</th>
                  <th scope="col">Người bán</th>
                  <th scope="col" className="text-right">Giá bán</th>
                  <th scope="col">Tồn kho</th>
                  <th scope="col">Trạng thái</th>
                  <th scope="col" className="text-right pr-4">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => {
                  const stock = getStockBar(item)
                  const isSelected = selectedSkus.has(item.sku)
                  return (
                    <tr key={item.sku} className={isSelected ? 'is-selected' : undefined}>
                      <td className="w-10 pl-4">
                        <input
                          type="checkbox"
                          checked={isSelected}
                          onChange={() => toggleRow(item.sku)}
                          aria-label={`Chọn ${item.name}`}
                          className="h-4 w-4 cursor-pointer rounded accent-[var(--accent)]"
                        />
                      </td>
                      <td className="min-w-[205px] max-w-[250px]">
                        <div className="flex items-center gap-2.5 min-w-0">
                          <span
                            className={`inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border ${tileToneFor(item.sku)}`}
                            aria-hidden="true"
                          >
                            <ShoppingBag className="h-[18px] w-[18px]" strokeWidth={1.8} />
                          </span>
                          <div className="min-w-0 space-y-0.5">
                            <div
                              title={item.name}
                              className="truncate font-semibold text-[var(--text-primary)]"
                            >
                              {item.name}
                            </div>
                            <div className="flex items-center gap-1.5 text-[11px] min-w-0">
                              <button
                                type="button"
                                title={`Sao chép SKU: ${item.sku}`}
                                onClick={() => copyValue(item.sku, 'SKU')}
                                className="inline-flex shrink-0 items-center gap-1 rounded bg-[var(--bg-subtle)] px-1.5 py-0.5 font-mono text-[var(--text-muted)] border-0 cursor-pointer hover:text-[var(--text-primary)]"
                              >
                                <span>{shortHash(item.sku)}</span>
                                <Copy className="h-2.5 w-2.5" aria-hidden="true" />
                              </button>
                              <span
                                title={item.category_name}
                                className="min-w-0 truncate text-[var(--text-muted)]"
                              >
                                · {item.category_name}
                              </span>
                            </div>
                          </div>
                        </div>
                      </td>
                      <td data-label="Người bán" className="whitespace-nowrap">
                        <div className="flex items-center gap-1.5">
                          <span className="rounded bg-[var(--bg-subtle)] px-1.5 py-0.5 text-[11px] font-bold text-[var(--text-primary)]">
                            {item.seller_state}
                          </span>
                          <button
                            type="button"
                            title={`Sao chép seller_id: ${item.seller_id}`}
                            onClick={() => copyValue(item.seller_id, 'Seller ID')}
                            className="border-0 bg-transparent p-0 font-mono text-xs text-[var(--text-muted)] cursor-pointer hover:text-[var(--text-primary)]"
                          >
                            {shortHash(item.seller_id)}
                          </button>
                        </div>
                      </td>
                      <td data-label="Giá bán" className="text-right whitespace-nowrap">
                        <div className="font-bold tabular-nums text-[var(--text-primary)]">
                          {formatBRLMinor(item.price_minor)}
                        </div>
                        <div className="text-[11px] text-[var(--text-muted)]">
                          v{item.price_version}
                        </div>
                      </td>
                      <td data-label="Tồn kho" className="min-w-[115px]">
                        <div className="space-y-1">
                          <Badge tone={stock.tone} className="px-2 py-0 text-[11px]">
                            {stock.label}
                          </Badge>
                          <div
                            className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)]"
                            aria-hidden="true"
                          >
                            <div
                              className="h-full rounded-full"
                              style={{ width: `${stock.pct}%`, backgroundColor: stock.color }}
                            />
                          </div>
                          <div className="text-[11px] text-[var(--text-muted)] tabular-nums">
                            Kho {item.on_hand} · Giữ {item.reserved}
                          </div>
                        </div>
                      </td>
                      <td data-label="Trạng thái" className="whitespace-nowrap">
                        <Badge tone={item.visible ? 'success' : 'neutral'}>
                          <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
                          <span>{item.visible ? 'Đang bán' : 'Đã ẩn'}</span>
                        </Badge>
                      </td>
                      <td className="pr-4 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="px-2.5"
                            onClick={() => setDrawerState({ item, tab: 'price' })}
                          >
                            Sửa
                          </Button>
                          <button
                            type="button"
                            aria-label={`Thao tác khác cho ${item.name}`}
                            onClick={(e) => openActionPopover(item, e.currentTarget)}
                            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)] cursor-pointer"
                          >
                            <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 p-4">
            {items.map((item) => {
              const stock = getStockBar(item)
              return (
                <article
                  key={item.sku}
                  className="flex flex-col justify-between gap-3 rounded-xl border border-[var(--border-color)] bg-[var(--bg-surface)] p-4"
                >
                  <div className="space-y-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <span
                        className={`inline-flex h-11 w-11 items-center justify-center rounded-xl border ${tileToneFor(item.sku)}`}
                        aria-hidden="true"
                      >
                        <ShoppingBag className="h-5 w-5" strokeWidth={1.8} />
                      </span>
                      <Badge tone={item.visible ? 'success' : 'neutral'}>
                        {item.visible ? 'Đang bán' : 'Đã ẩn'}
                      </Badge>
                    </div>
                    <div>
                      <div className="text-xs text-[var(--text-muted)]">
                        {item.category_name} · {item.seller_state}
                      </div>
                      <h3 className="m-0 mt-0.5 text-sm font-bold line-clamp-2">{item.name}</h3>
                      <div className="mt-1 font-mono text-[11px] text-[var(--text-muted)]">
                        {shortHash(item.sku)}
                      </div>
                    </div>
                  </div>
                  <div className="space-y-2 border-t border-[var(--border-color)] pt-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-base font-extrabold tabular-nums">
                        {formatBRLMinor(item.price_minor)}
                      </span>
                      <Badge tone={stock.tone}>{stock.label}</Badge>
                    </div>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="w-full"
                      onClick={() => setDrawerState({ item, tab: 'price' })}
                    >
                      Chỉnh sửa giá &amp; tồn kho
                    </Button>
                  </div>
                </article>
              )
            })}
          </div>
        )}

        {/* Pagination Footer */}
        {items.length > 0 ? (
          <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-color)] px-4 py-3">
            <p className="m-0 text-xs text-[var(--text-muted)] tabular-nums">
              {total == null
                ? `Đang hiển thị ${items.length} listing`
                : `Đang hiển thị ${firstRow.toLocaleString('vi-VN')}–${lastRow.toLocaleString('vi-VN')} trên ${total.toLocaleString('vi-VN')} listing`}
            </p>
            <PageControls pagination={pagination} total={total} />
          </footer>
        ) : null}
      </section>

      {/* Native Popover Action Menu (⋯) */}
      <ul
        ref={menuPopoverRef}
        id={menuId}
        {...({ popover: 'auto' } as Record<string, string>)}
        className="sc-action-menu list-none"
      >
        <li>
          <button
            type="button"
            className="w-full rounded-md border-0 bg-transparent px-2.5 py-2 text-left text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] cursor-pointer"
            onClick={() => {
              closeActionPopover()
              if (menuItem) setDrawerState({ item: menuItem, tab: 'price' })
            }}
          >
            Chỉnh sửa giá &amp; tên
          </button>
        </li>
        <li>
          <button
            type="button"
            className="w-full rounded-md border-0 bg-transparent px-2.5 py-2 text-left text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] cursor-pointer"
            onClick={() => {
              closeActionPopover()
              if (menuItem) setDrawerState({ item: menuItem, tab: 'stock' })
            }}
          >
            Điều chỉnh tồn kho
          </button>
        </li>
        <li>
          <button
            type="button"
            className="w-full rounded-md border-0 bg-transparent px-2.5 py-2 text-left text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] cursor-pointer"
            onClick={() => {
              closeActionPopover()
              if (menuItem) setDrawerState({ item: menuItem, tab: 'audit' })
            }}
          >
            Xem lịch sử Audit
          </button>
        </li>
        <li>
          <button
            type="button"
            className="w-full rounded-md border-0 bg-transparent px-2.5 py-2 text-left text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] cursor-pointer"
            onClick={() => {
              closeActionPopover()
              if (menuItem) void copyValue(menuItem.sku, 'SKU')
            }}
          >
            Sao chép SKU đầy đủ
          </button>
        </li>
      </ul>

      {/* Slide-Over Edit Drawer */}
      <CatalogEditDrawer
        key={`${drawerState?.item.sku ?? 'none'}-${drawerState?.item.price_version ?? 0}-${drawerState?.item.on_hand ?? 0}-${drawerState?.tab ?? 'price'}`}
        item={drawerState?.item ?? null}
        initialTab={drawerState?.tab ?? 'price'}
        onClose={() => setDrawerState(null)}
        onSaved={(msg) => showToast(msg)}
      />

      {/* Create Product Modal */}
      <CreateProductModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(sku) => showToast(`Đã tạo sản phẩm mới (SKU ${shortHash(sku)})`)}
      />

      {/* Bulk Action Modal */}
      <BulkCatalogModal
        key={`${bulkMode ?? 'none'}-${selectedItems.length}`}
        mode={bulkMode}
        selectedItems={selectedItems}
        onClose={() => setBulkMode(null)}
        onCompleted={(summary) => {
          setSelectedSkus(new Set())
          showToast(summary)
        }}
      />

      {/* Live Toast */}
      {toast ? (
        <div
          role="status"
          aria-live="polite"
          aria-atomic="true"
          className="fixed bottom-4 right-4 z-50 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-surface)] px-4 py-2.5 text-xs font-semibold text-[var(--text-primary)] shadow-xl"
        >
          {toast}
        </div>
      ) : null}
    </section>
  )
}
