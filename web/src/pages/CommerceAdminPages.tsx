import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, CalendarClock, CreditCard, MapPin, Package, Plus, ReceiptText, RotateCcw, Search } from 'lucide-react'
import { ApiRequestError } from '../api/client'
import { commerceApi, type AdminListing, type CommerceCatalogAudit, type CommerceRisk } from '../api/commerce'
import { CommerceError, LoadingList, PageControls } from '../components/CommerceList'
import { usePagination } from '../hooks/usePagination'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Badge } from '../components/ui/Badge'
import { Card } from '../components/ui/Card'
import { Input } from '../components/ui/Input'
import { Table, TableBody, TableHeader } from '../components/ui/Table'
import { commerceOrderStatusLabels } from '../lib/labels'
import { formatBRLMinor, formatDateTime } from '../lib/format'
import type { AuthRole } from '../types/api'

function AdminTable({ title, fields, children, busy }: {
  title: string
  fields: string[]
  children: ReactNode
  busy?: boolean
}) {
  const caption = useId()
  return (
    <div tabIndex={0} role="region" aria-labelledby={caption} aria-busy={busy}
         className="table-wrapper overflow-auto rounded-lg border border-[var(--border-color)]">
      <Table>
        <caption id={caption} className="visually-hidden">{title}</caption>
        <TableHeader>
          <tr>{fields.map((field) => <th scope="col" key={field} className="whitespace-nowrap px-4 py-3">{field}</th>)}</tr>
        </TableHeader>
        <TableBody>{children}</TableBody>
      </Table>
    </div>
  )
}

const commerceBatchKpiLabels: Record<string, string> = {
  confirmed_per_placed: 'Xác nhận / đặt',
  payment_succeeded_per_placed: 'Thanh toán thành công / đặt',
  payment_failed_per_placed: 'Thanh toán thất bại / đặt',
  payment_refunded_per_placed: 'Hoàn tiền / đặt',
  shipped_per_placed: 'Đã gửi hàng / đặt',
  delivered_per_placed: 'Đã giao / đặt',
  cancelled_per_placed: 'Đã hủy / đặt',
  reviewed_per_placed: 'Có review / đặt',
}

const commerceInputKindLabels: Record<string, string> = {
  COMMERCE_DEMO: 'Commerce',
  SIMULATED_INPUT: 'Mô phỏng',
  UNKNOWN: 'Không xác định',
}

function commerceInputKindLabel(inputKind: string) {
  return commerceInputKindLabels[inputKind] ?? `Không xác định (${inputKind})`
}

const commerceDriftStatusLabels: Record<string, string> = {
  DESCRIPTIVE_ONLY: 'Mô tả · không phải ngưỡng phát hành',
  EXCLUDED_SIMULATED: 'Loại dữ liệu mô phỏng',
  INSUFFICIENT_N: 'Chưa đủ mẫu',
  PROVENANCE_NOT_APPROVED: 'Chưa duyệt nguồn dữ liệu',
}

type CatalogFilters = {
  query: string
  categoryId: string
  visibility: 'all' | 'visible' | 'hidden'
  stock: 'all' | 'in_stock' | 'out_of_stock'
}

export function CommerceProductsPage() {
  const [createOpen, setCreateOpen] = useState(false)
  const [searchInput, setSearchInput] = useState('')
  const [filters, setFilters] = useState<CatalogFilters>({ query: '', categoryId: '', visibility: 'all', stock: 'all' })
  const filterScope = `${filters.query}\u0000${filters.categoryId}\u0000${filters.visibility}\u0000${filters.stock}`
  const pagination = usePagination(filterScope)
  const { page, limit } = pagination
  const client = useQueryClient()
  const categories = useQuery({
    queryKey: ['commerce-catalog-categories'],
    queryFn: commerceApi.categories,
    staleTime: 5 * 60_000,
  })
  const visibleFilter = filters.visibility === 'all' ? undefined : filters.visibility === 'visible' ? 'true' : 'false'
  const result = useQuery({
    queryKey: ['commerce-products', page, limit, filters.query, filters.categoryId, filters.visibility, filters.stock],
    queryFn: () => commerceApi.adminProducts(page, limit, {
      q: filters.query,
      category_id: filters.categoryId,
      visible: visibleFilter,
      stock_status: filters.stock === 'all' ? undefined : filters.stock,
    }),
    placeholderData: keepPreviousData,
  })
  const items = result.data?.items ?? []
  const refreshCatalog = async () => {
    await Promise.all([
      client.invalidateQueries({ queryKey: ['commerce-products'] }),
      client.invalidateQueries({ queryKey: ['commerce-product-audit'] }),
    ])
  }
  const applySearch = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setFilters((current) => ({ ...current, query: searchInput.trim() }))
  }
  const resetFilters = () => {
    setSearchInput('')
    setFilters({ query: '', categoryId: '', visibility: 'all', stock: 'all' })
  }
  const total = result.data?.total_matching ?? null
  const firstRow = total == null || items.length === 0 ? 0 : (page - 1) * limit + 1
  const lastRow = total == null ? items.length : Math.min(page * limit, total)

  return (
    <section className="space-y-5">
      <nav aria-label="Breadcrumb" className="flex items-center gap-2 text-xs text-[var(--text-muted)]">
        <span>Quản trị</span><span aria-hidden="true">/</span><span className="font-semibold text-[var(--text-secondary)]">Danh mục sản phẩm</span>
      </nav>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="m-0 text-2xl font-bold tracking-tight">Sản phẩm và tồn kho</h1>
          <p className="mb-0 mt-1.5 text-sm text-[var(--text-muted)]">
            Tìm listing, kiểm tra hàng khả dụng và cập nhật giá tại cùng một nơi.
          </p>
        </div>
        <Button type="button" onClick={() => setCreateOpen((open) => !open)} aria-expanded={createOpen}>
          <Plus className="size-4" aria-hidden="true" /> {createOpen ? 'Đóng biểu mẫu' : 'Tạo sản phẩm'}
        </Button>
      </div>
      {createOpen && <CreateProductForm onSuccess={refreshCatalog} />}

      <form onSubmit={applySearch} className="grid gap-3 rounded-xl border border-[var(--border-color)] bg-[var(--bg-surface)] p-3 shadow-sm md:grid-cols-2 xl:grid-cols-[minmax(220px,1.35fr)_minmax(140px,.8fr)_minmax(140px,.8fr)_minmax(130px,.75fr)_auto_auto]">
        <label className="grid min-w-0 gap-1.5 text-xs font-semibold text-[var(--text-secondary)]">
          Tìm kiếm
          <span className="relative block">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-[var(--text-muted)]" aria-hidden="true" />
            <Input value={searchInput} onChange={(event) => setSearchInput(event.target.value)}
              placeholder="Tên sản phẩm, SKU hoặc người bán" className="h-10 pl-9" aria-label="Tìm tên sản phẩm, SKU hoặc người bán" />
          </span>
        </label>
        <label className="grid min-w-0 gap-1.5 text-xs font-semibold text-[var(--text-secondary)]">
          Danh mục
          <select className="sh-input h-10" value={filters.categoryId}
            onChange={(event) => setFilters((current) => ({ ...current, categoryId: event.target.value }))}>
            <option value="">Tất cả danh mục</option>
            {(categories.data ?? []).map((category) => <option key={category.category_id} value={category.category_id}>{category.name}</option>)}
          </select>
        </label>
        <label className="grid min-w-0 gap-1.5 text-xs font-semibold text-[var(--text-secondary)]">
          Trạng thái listing
          <select className="sh-input h-10" value={filters.visibility}
            onChange={(event) => setFilters((current) => ({ ...current, visibility: event.target.value as CatalogFilters['visibility'] }))}>
            <option value="all">Tất cả trạng thái</option>
            <option value="visible">Đang bán</option>
            <option value="hidden">Đã ẩn</option>
          </select>
        </label>
        <label className="grid min-w-0 gap-1.5 text-xs font-semibold text-[var(--text-secondary)]">
          Tình trạng kho
          <select className="sh-input h-10" value={filters.stock}
            onChange={(event) => setFilters((current) => ({ ...current, stock: event.target.value as CatalogFilters['stock'] }))}>
            <option value="all">Tất cả tồn kho</option>
            <option value="in_stock">Còn hàng</option>
            <option value="out_of_stock">Hết hàng</option>
          </select>
        </label>
        <Button type="submit" variant="outline" className="self-end">
          <Search className="size-4" aria-hidden="true" /> Tìm kiếm
        </Button>
        <Button type="button" variant="ghost" className="self-end" onClick={resetFilters}>
          <RotateCcw className="size-4" aria-hidden="true" /> Đặt lại
        </Button>
      </form>

      {result.isPending ? <LoadingList /> : result.isError ? <CommerceError error={result.error} retry={() => result.refetch()} /> : (
        <section aria-labelledby="catalog-list-title" aria-busy={result.isFetching}
          className="overflow-hidden rounded-xl border border-[var(--border-color)] bg-[var(--bg-surface)] shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-color)] px-4 py-3">
            <div>
              <h2 id="catalog-list-title" className="m-0 text-base font-bold">Danh sách listing</h2>
              <p className="m-0 mt-0.5 text-xs text-[var(--text-muted)]">Thông tin sản phẩm, giá bán và tồn kho theo SKU</p>
            </div>
            <p aria-live="polite" className="m-0 text-xs text-[var(--text-muted)]">
              {total == null ? `${items.length} listing` : `${total.toLocaleString('vi-VN')} listing`}
            </p>
          </div>
          {items.length === 0 ? (
            <div className="grid min-h-44 place-items-center p-6 text-center">
              <div>
                <p className="m-0 font-semibold">Không tìm thấy sản phẩm phù hợp</p>
                <p className="mb-3 mt-1 text-sm text-[var(--text-muted)]">Thử đổi từ khóa hoặc bộ lọc danh mục/trạng thái.</p>
                <Button type="button" variant="outline" size="sm" onClick={resetFilters}>Xóa bộ lọc</Button>
              </div>
            </div>
          ) : (
            <div tabIndex={0} role="region" aria-label="Bảng sản phẩm và tồn kho" className="overflow-x-auto">
              <table className="w-full min-w-[1040px] border-separate border-spacing-0 text-left text-sm">
                <caption className="visually-hidden">Danh sách sản phẩm, listing, giá và tồn kho</caption>
                <thead className="bg-[var(--bg-subtle)] text-xs text-[var(--text-muted)]">
                  <tr>
                    {['Sản phẩm', 'SKU', 'Danh mục', 'Người bán', 'Giá', 'Listing', 'Tồn kho', 'Thao tác'].map((heading) => (
                      <th key={heading} scope="col" className="whitespace-nowrap border-b border-[var(--border-color)] px-3 py-3 font-semibold uppercase tracking-wide first:pl-4 last:pr-4">{heading}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {items.map((item, index) => {
                    const firstProductListing = items.findIndex((candidate) => candidate.product_id === item.product_id) === index
                    const stockTone = item.available === 0 ? 'warning' : 'success'
                    const stockLabel = item.available === 0 ? 'Hết hàng' : `${item.available} khả dụng`
                    return (
                      <tr key={item.sku} className="align-middle hover:bg-[var(--bg-subtle)]/60">
                        <td className="min-w-52 border-b border-[var(--border-color)] px-3 py-3 first:pl-4">
                          <p title={item.name} className="m-0 max-w-56 truncate font-semibold text-[var(--text-primary)]">{item.name}</p>
                          {firstProductListing && <div className="mt-1 flex flex-wrap items-center gap-x-1 gap-y-0">
                            <ProductRenameForm item={item} onSuccess={refreshCatalog} />
                            <span aria-hidden="true" className="text-[var(--text-muted)]">·</span>
                            <CatalogAuditPanel productId={item.product_id} />
                          </div>}
                        </td>
                        <td className="border-b border-[var(--border-color)] px-3 py-3">
                          <span title={item.sku} className="block max-w-36 truncate font-mono text-[11px] text-[var(--text-muted)]">{item.sku}</span>
                        </td>
                        <td className="border-b border-[var(--border-color)] px-3 py-3">
                          <span title={item.category_name} className="block max-w-36 truncate">{item.category_name}</span>
                        </td>
                        <td className="border-b border-[var(--border-color)] px-3 py-3">
                          <span title={item.seller_id} className="block max-w-32 truncate font-mono text-[11px] text-[var(--text-muted)]">{item.seller_id}</span>
                        </td>
                        <td className="whitespace-nowrap border-b border-[var(--border-color)] px-3 py-3 font-semibold tabular-nums">{formatBRLMinor(item.price_minor)}</td>
                        <td className="border-b border-[var(--border-color)] px-3 py-3">
                          <Badge tone={item.visible ? 'success' : 'neutral'}>{item.visible ? 'Đang bán' : 'Đã ẩn'}</Badge>
                        </td>
                        <td className="min-w-36 border-b border-[var(--border-color)] px-3 py-3">
                          <div className="whitespace-nowrap text-xs text-[var(--text-secondary)]">Kho <strong>{item.on_hand}</strong><span className="mx-1 text-[var(--text-muted)]">·</span>Giữ <strong>{item.reserved}</strong></div>
                          <div className="mt-1"><Badge tone={stockTone}>{stockLabel}</Badge></div>
                        </td>
                        <td className="min-w-44 border-b border-[var(--border-color)] px-3 py-3 last:pr-4">
                          <div className="grid gap-2">
                            <OfferEditForm key={`${item.sku}-${item.price_version}-${item.visible}`} item={item} onSuccess={refreshCatalog} />
                            <InventoryAdjustmentForm item={item} onSuccess={async () => {
                              await Promise.all([
                                client.invalidateQueries({ queryKey: ['commerce-products'] }),
                                client.invalidateQueries({ queryKey: ['commerce-inventory-audit', item.sku] }),
                              ])
                            }} />
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
          {items.length > 0 && <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-color)] px-4 py-3">
            <p className="m-0 text-xs text-[var(--text-muted)]">
              {total == null ? `Đang hiển thị ${items.length} listing` : `Đang hiển thị ${firstRow.toLocaleString('vi-VN')}–${lastRow.toLocaleString('vi-VN')} trên ${total.toLocaleString('vi-VN')} listing`}
            </p>
            <PageControls pagination={pagination} total={total} />
          </footer>}
        </section>
      )}
    </section>
  )
}

function CreateProductForm({ onSuccess }: { onSuccess: () => void }) {
  const client = useQueryClient()
  const options = useQuery({
    queryKey: ['commerce-admin-product-options'],
    queryFn: commerceApi.adminProductOptions,
    staleTime: 5 * 60_000,
  })
  const create = useMutation({
    mutationFn: commerceApi.createAdminProduct,
    onSuccess: async () => {
      await onSuccess()
      await client.invalidateQueries({ queryKey: ['commerce-admin-product-options'] })
    },
  })
  return (
    <Card className="space-y-3 p-4">
      <div>
        <h2 className="m-0 text-base font-bold">Thông tin sản phẩm mới</h2>
        <p className="mb-0 mt-1 text-xs text-[var(--text-muted)]">Các thay đổi listing và tồn kho sẽ được ghi audit.</p>
      </div>
      {options.isPending ? <LoadingList /> : options.isError
        ? <CommerceError error={options.error} retry={() => options.refetch()} />
        : <form className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" onSubmit={(event) => {
          event.preventDefault()
          const values = new FormData(event.currentTarget)
          create.mutate({
            name: String(values.get('name') ?? '').trim(),
            category_id: String(values.get('category_id') ?? ''),
            seller_id: String(values.get('seller_id') ?? ''),
            price_minor: Math.round(Number(values.get('price_brl')) * 100),
            on_hand: Number(values.get('on_hand')),
            reason: String(values.get('reason') ?? '').trim(),
          })
        }}>
          <label className="grid gap-1 text-sm font-semibold">Tên sản phẩm
            <Input name="name" maxLength={120} required />
          </label>
          <label className="grid gap-1 text-sm font-semibold">Danh mục
            <select className="sh-input" name="category_id" required defaultValue="">
              <option value="" disabled>Chọn danh mục</option>
              {options.data.categories.map((category) => <option key={category.category_id} value={category.category_id}>{category.name}</option>)}
            </select>
          </label>
          <label className="grid gap-1 text-sm font-semibold">Người bán
            <select className="sh-input" name="seller_id" required defaultValue="">
              <option value="" disabled>Chọn mã người bán</option>
              {options.data.sellers.map((seller) => <option key={seller.seller_id} value={seller.seller_id}>
                {seller.seller_id} · {seller.state}
              </option>)}
            </select>
          </label>
          <label className="grid gap-1 text-sm font-semibold">Giá (BRL)
            <Input name="price_brl" type="number" min="0.01" max="1000000000" step="0.01" required />
          </label>
          <label className="grid gap-1 text-sm font-semibold">Tồn ban đầu
            <Input name="on_hand" type="number" min="0" max="1000000" step="1" defaultValue="0" required />
          </label>
          <label className="grid gap-1 text-sm font-semibold sm:col-span-2 xl:col-span-1">Lý do
            <Input name="reason" minLength={8} maxLength={500} required />
          </label>
          {create.isError && <div className="sm:col-span-2 xl:col-span-3"><CommerceError error={create.error} /></div>}
          {create.isSuccess && <p role="status" className="m-0 text-sm text-[var(--success)] sm:col-span-2 xl:col-span-3">
            Đã tạo sản phẩm {create.data.sku}.
          </p>}
          <div className="sm:col-span-2 xl:col-span-3">
            <Button type="submit" disabled={create.isSuccess} isLoading={create.isPending}>Tạo sản phẩm</Button>
          </div>
        </form>}
    </Card>
  )
}

function ProductRenameForm({ item, onSuccess }: { item: AdminListing; onSuccess: () => void }) {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState(item.name)
  const client = useQueryClient()
  useEffect(() => setName(item.name), [item.name])
  const rename = useMutation({
    mutationFn: (payload: { expected_name: string; name: string; reason: string }) =>
      commerceApi.renameAdminProduct(item.product_id, payload),
    onSuccess,
    onError: (error) => {
      if (error instanceof ApiRequestError && error.status === 409) {
        void client.invalidateQueries({ queryKey: ['commerce-products'] })
      }
    },
  })
  return (
    <div>
      <Button type="button" variant="ghost" size="sm" className="min-block-size-0 px-0 py-0 text-[11px] text-[var(--accent)]" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
        {open ? 'Hủy sửa tên' : 'Sửa tên sản phẩm'}
      </Button>
      {open && <form className="mt-2 grid gap-2" onSubmit={(event) => {
        event.preventDefault()
        const values = new FormData(event.currentTarget)
        rename.mutate({ expected_name: item.name, name: String(values.get('name') ?? '').trim(),
          reason: String(values.get('reason') ?? '').trim() })
      }}>
        <Input name="name" aria-label="Tên sản phẩm mới" maxLength={120} value={name} onChange={(event) => setName(event.target.value)} required />
        <Input name="reason" aria-label="Lý do sửa tên" minLength={8} maxLength={500} placeholder="Lý do" required />
        {rename.isError && <CommerceError error={rename.error} />}
        <Button type="submit" size="sm" isLoading={rename.isPending}>Lưu tên</Button>
      </form>}
    </div>
  )
}

function CatalogAuditPanel({ productId }: { productId: string }) {
  const [open, setOpen] = useState(false)
  const panelId = useId()
  const audit = useQuery({
    queryKey: ['commerce-product-audit', productId],
    queryFn: () => commerceApi.adminProductAudit(productId),
    enabled: open,
  })
  return (
    <div>
      <Button type="button" variant="ghost" size="sm" aria-expanded={open} aria-controls={open ? panelId : undefined}
              className="min-block-size-0 px-0 py-0 text-[11px] text-[var(--accent)]" onClick={() => setOpen((value) => !value)}>
        {open ? 'Ẩn lịch sử thay đổi' : 'Xem lịch sử thay đổi'}
      </Button>
      {open && <div id={panelId} className="mt-2 max-w-96">
        {audit.isPending ? <p className="m-0 text-xs text-[var(--text-muted)]">Đang tải lịch sử…</p>
          : audit.isError ? <CommerceError error={audit.error} retry={() => audit.refetch()} />
            : audit.data.length === 0 ? <p className="m-0 text-xs text-[var(--text-muted)]">Chưa có sự kiện tạo hoặc sửa sản phẩm.</p>
              : <ol className="m-0 max-h-64 list-none space-y-2 overflow-auto p-0">
                {audit.data.map((entry) => <li key={entry.audit_id} className="border-l-2 border-[var(--border-color)] pl-2 text-xs">
                  <p className="m-0 font-semibold">{catalogAuditSummary(entry)}</p>
                  <p className="m-0 text-[var(--text-muted)]">{formatDateTime(entry.occurred_at)} · {entry.actor_role} {entry.actor_id}</p>
                  {entry.reason && <p className="m-0 break-words text-[var(--text-muted)]">Lý do: {entry.reason}</p>}
                  <p className="m-0 break-all font-mono text-[10px] text-[var(--text-muted)]">Trace {entry.correlation_id}</p>
                </li>)}
              </ol>}
      </div>}
    </div>
  )
}

function catalogAuditSummary(entry: CommerceCatalogAudit): string {
  if (entry.action === 'catalog.product_created') {
    const details = [
      entry.name,
      entry.sku ? `SKU ${entry.sku}` : null,
      entry.category_id ? `Danh mục ${entry.category_id}` : null,
      entry.seller_id ? `Seller ${entry.seller_id}` : null,
      entry.price_minor != null ? `Giá ${formatBRLMinor(entry.price_minor)}` : null,
      entry.on_hand != null ? `Tồn ban đầu ${entry.on_hand}` : null,
      entry.visible != null ? `Hiển thị ${entry.visible ? 'bật' : 'tắt'}` : null,
      entry.price_version != null ? `phiên bản giá ${entry.price_version}` : null,
    ].filter(Boolean).join(' · ')
    return `Tạo sản phẩm${details ? ` · ${details}` : ''}`
  }
  if (entry.action === 'catalog.product_renamed') {
    return `Đổi tên: ${entry.previous_name ?? '—'} → ${entry.name ?? '—'}`
  }

  const changes = []
  if (entry.previous_price_minor != null && entry.price_minor != null) {
    changes.push(`Giá ${formatBRLMinor(entry.previous_price_minor)} → ${formatBRLMinor(entry.price_minor)}`)
  }
  if (entry.previous_visible != null && entry.visible != null) {
    changes.push(`Hiển thị ${entry.previous_visible ? 'bật' : 'tắt'} → ${entry.visible ? 'bật' : 'tắt'}`)
  }
  if (entry.previous_price_version != null && entry.price_version != null) {
    changes.push(`phiên bản ${entry.previous_price_version} → ${entry.price_version}`)
  }
  const sku = entry.sku ?? entry.resource_id
  return `Cập nhật offer${sku ? ` ${sku}` : ''}${changes.length ? ` · ${changes.join(' · ')}` : ''}`
}

function OfferEditForm({ item, onSuccess }: { item: AdminListing; onSuccess: () => void }) {
  const client = useQueryClient()
  const offer = useMutation({
    mutationFn: (payload: { expected_price_version: number; price_minor: number; visible: boolean; reason: string }) =>
      commerceApi.updateAdminOffer(item.sku, payload),
    onSuccess,
    onError: (error) => {
      if (error instanceof ApiRequestError && error.status === 409) {
        void client.invalidateQueries({ queryKey: ['commerce-products'] })
      }
    },
  })
  return (
    <details className="rounded-md border border-[var(--border-color)] px-2 py-1.5">
      <summary className="cursor-pointer text-xs font-semibold text-[var(--accent)]">Sửa giá / trạng thái bán</summary>
      <form className="mt-2 grid gap-2" onSubmit={(event) => {
        event.preventDefault()
        const values = new FormData(event.currentTarget)
        offer.mutate({
          expected_price_version: item.price_version,
          price_minor: Math.round(Number(values.get('price_brl')) * 100),
          visible: values.get('visible') === 'on',
          reason: String(values.get('reason') ?? '').trim(),
        })
      }}>
        <Input name="price_brl" aria-label={`Giá mới ${item.sku}`} type="number" min="0.01" max="1000000000"
               step="0.01" defaultValue={(item.price_minor / 100).toFixed(2)} required />
        <label className="flex items-center gap-2 text-sm">
          <input name="visible" type="checkbox" defaultChecked={item.visible} /> Listing đang được bán
        </label>
        <Input name="reason" aria-label={`Lý do sửa listing ${item.sku}`} minLength={8} maxLength={500}
               placeholder="Lý do" required />
        {offer.isError && <CommerceError error={offer.error} />}
        {offer.isSuccess && <p role="status" className="m-0 text-xs text-[var(--success)]">Đã cập nhật listing.</p>}
        <Button type="submit" size="sm" isLoading={offer.isPending}>Lưu listing</Button>
      </form>
    </details>
  )
}

function InventoryAdjustmentForm({ item, onSuccess }: { item: AdminListing; onSuccess: () => void }) {
  const client = useQueryClient()
  const adjustment = useMutation({
    mutationFn: (payload: { expected_on_hand: number; delta: number; reason: string }) =>
      commerceApi.adjustInventory(item.sku, payload),
    onSuccess,
    onError: (error) => {
      if (error instanceof ApiRequestError && error.status === 409) {
        void client.invalidateQueries({ queryKey: ['commerce-products'] })
      }
    },
  })
  const minDelta = item.reserved - item.on_hand
  const maxDelta = 1_000_000 - item.on_hand
  const noAdjustmentAvailable = minDelta === 0 && maxDelta === 0
  const defaultDelta = maxDelta >= 1 ? 1 : -1
  return (
    <details className="rounded-md border border-[var(--border-color)] px-2 py-1.5">
      <summary className="cursor-pointer text-xs font-semibold text-[var(--accent)]">Điều chỉnh tồn kho</summary>
      <div className="mt-2 min-w-64 space-y-2">
      <form className="flex flex-wrap items-center gap-2" onSubmit={(event) => {
        event.preventDefault()
        const form = event.currentTarget
        const values = new FormData(form)
        adjustment.mutate({
          expected_on_hand: item.on_hand,
          delta: Number(values.get('delta')),
          reason: String(values.get('reason') ?? '').trim(),
        }, { onSuccess: () => form.reset() })
      }}>
        <Input aria-label={`Số lượng điều chỉnh ${item.sku}`} name="delta" type="number" step="1"
               min={minDelta} max={maxDelta} defaultValue={defaultDelta} required disabled={noAdjustmentAvailable} className="w-24" />
        <Input aria-label={`Lý do điều chỉnh ${item.sku}`} name="reason" minLength={8} maxLength={500}
               placeholder="Lý do (tối thiểu 8 ký tự)" required disabled={noAdjustmentAvailable} className="min-w-40 flex-1" />
        <Button type="submit" size="sm" disabled={noAdjustmentAvailable} isLoading={adjustment.isPending}>Lưu</Button>
      </form>
      {noAdjustmentAvailable && <p className="m-0 text-xs text-[var(--text-muted)]">Tồn kho đang ở giới hạn và toàn bộ số lượng đã được giữ.</p>}
      {adjustment.isError && <CommerceError error={adjustment.error} />}
      {adjustment.isSuccess && <p role="status" className="m-0 text-xs text-[var(--success)]">Đã điều chỉnh tồn kho.</p>}
      <InventoryAuditPanel sku={item.sku} />
      </div>
    </details>
  )
}

function InventoryAuditPanel({ sku }: { sku: string }) {
  const [open, setOpen] = useState(false)
  const audit = useQuery({
    queryKey: ['commerce-inventory-audit', sku],
    queryFn: () => commerceApi.inventoryAudit(sku),
    enabled: open,
  })
  return (
    <div className="space-y-2">
      <Button type="button" variant="ghost" size="sm" aria-expanded={open}
              onClick={() => setOpen((value) => !value)}>
        {open ? 'Ẩn audit' : 'Xem audit'}
      </Button>
      {open && (audit.isPending ? <p className="m-0 text-xs text-[var(--text-muted)]">Đang tải lịch sử…</p>
        : audit.isError ? <CommerceError error={audit.error} retry={() => audit.refetch()} />
          : audit.data.length === 0 ? <p className="m-0 text-xs text-[var(--text-muted)]">Chưa có lần điều chỉnh nào.</p>
            : <ol className="m-0 max-h-48 list-none space-y-2 overflow-auto p-0">
              {audit.data.map((entry) => <li key={entry.audit_id} className="border-l-2 border-[var(--border-color)] pl-2 text-xs">
                <p className="m-0 font-semibold">{entry.previous_on_hand} → {entry.on_hand} ({entry.delta > 0 ? '+' : ''}{entry.delta})</p>
                <p className="m-0 text-[var(--text-muted)]">{formatDateTime(entry.occurred_at)} · {entry.actor_role} {entry.actor_id}</p>
                <p className="m-0 break-words text-[var(--text-muted)]">{entry.reason}</p>
                <p className="m-0 break-all font-mono text-[10px] text-[var(--text-muted)]">Trace {entry.correlation_id}</p>
              </li>)}
            </ol>)}
    </div>
  )
}

export function CommerceCustomersPage() {
  const [status, setStatus] = useState('')
  const pagination = usePagination(status)
  const { page, limit } = pagination
  const result = useQuery({
    queryKey: ['commerce-customers', status, page, limit],
    queryFn: () => commerceApi.customers(page, limit, status),
  })
  const items = result.data?.items ?? []
  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="m-0 text-2xl font-bold">Tài khoản &amp; phân quyền</h1>
        <p className="m-0 text-sm text-[var(--text-muted)]">
          Quản lý trạng thái tài khoản, cấp hoặc thu hồi role (<code>STAFF</code>, <code>RESEARCHER</code>) và tra cứu lịch sử đổi quyền.
        </p>
      </div>
      <label className="block max-w-xs text-sm font-semibold">
        Trạng thái
        <select className="sh-input mt-1" value={status} onChange={(event) => setStatus(event.target.value)}>
          <option value="">Tất cả</option><option value="ACTIVE">Đang hoạt động</option><option value="BLOCKED">Đã khóa</option>
        </select>
      </label>
      {result.isPending ? <LoadingList /> : result.isError ? <CommerceError error={result.error} retry={() => result.refetch()} />
        : items.length === 0 ? <p className="m-0">Chưa có tài khoản phù hợp.</p> :
          <AdminTable title="Danh sách tài khoản" fields={['Tài khoản', 'Email', 'Mã tài khoản', 'Trạng thái', 'Phân quyền']}>
            {items.map((item) => <tr key={item.customer_id}>
              <th scope="row" className="sticky left-0 min-w-40 bg-[var(--bg-surface)] px-4 py-3">{item.name}</th>
              <td className="px-4 py-3">{item.email}</td>
              <td className="px-4 py-3 font-mono text-xs">{item.customer_id}</td>
              <td className="whitespace-nowrap px-4 py-3"><Badge tone={item.account_status === 'ACTIVE' ? 'success' : 'warning'}>
                {item.account_status === 'ACTIVE' ? 'Đang hoạt động' : 'Đã khóa'}
              </Badge></td>
              <td className="min-w-72 px-4 py-3">
                <p className="mb-2 text-xs text-[var(--text-muted)]">
                  {item.identity_account_present
                    ? `Đang có: ${item.roles.join(', ') || 'không có role'}`
                    : 'Thiếu identity account; không thể cấp role.'}
                </p>
                <AccountRoleForm
                  accountId={item.customer_id}
                  roles={item.roles}
                  identityAccountPresent={item.identity_account_present}
                />
              </td>
            </tr>)}
          </AdminTable>}
      <PageControls pagination={pagination} total={result.data?.total_matching} />
    </section>
  )
}

function AccountRoleForm({ accountId, roles, identityAccountPresent }: {
  accountId: string
  roles: AuthRole[]
  identityAccountPresent: boolean
}) {
  const client = useQueryClient()
  const [role, setRole] = useState<'STAFF' | 'RESEARCHER'>('RESEARCHER')
  const [action, setAction] = useState<'grant' | 'revoke'>('grant')
  const [reason, setReason] = useState('')
  const [auditOpen, setAuditOpen] = useState(false)
  const roleAssigned = roles.includes(role)
  const changeWouldApply = action === 'grant' ? !roleAssigned : roleAssigned
  const audit = useQuery({
    queryKey: ['commerce-account-role-audit', accountId],
    queryFn: () => commerceApi.accountRoleAudit(accountId),
    enabled: auditOpen,
  })
  const change = useMutation({
    mutationFn: () => commerceApi.changeAccountRole(accountId, { role, action, reason }),
    onSuccess: async () => {
      setReason('')
      await Promise.all([
        client.invalidateQueries({ queryKey: ['commerce-account-role-audit', accountId] }),
        client.invalidateQueries({ queryKey: ['commerce-customers'] }),
      ])
    },
  })

  return (
    <details className="max-w-sm" onToggle={(event) => setAuditOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer text-sm font-semibold text-[var(--accent)]">Quản lý role</summary>
      <form className="mt-3 space-y-2" onSubmit={(event) => {
        event.preventDefault()
        change.mutate()
      }}>
        <div className="grid grid-cols-2 gap-2">
          <label className="text-xs font-semibold">
            Role
            <select className="sh-input mt-1" value={role} onChange={(event) => setRole(event.target.value as 'STAFF' | 'RESEARCHER')}>
              <option value="RESEARCHER">RESEARCHER</option>
              <option value="STAFF">STAFF</option>
            </select>
          </label>
          <label className="text-xs font-semibold">
            Thao tác
            <select className="sh-input mt-1" value={action} onChange={(event) => setAction(event.target.value as 'grant' | 'revoke')}>
              <option value="grant">Cấp</option>
              <option value="revoke">Thu hồi</option>
            </select>
          </label>
        </div>
        {role === 'RESEARCHER' && <p className="m-0 text-xs text-[var(--text-muted)]">
          Role này cho phép đọc/chạy trong scope Olist đã duyệt dùng chung cho mọi RESEARCHER; hiện chưa có grant riêng theo tài khoản hoặc protocol.
        </p>}
        {identityAccountPresent && !changeWouldApply && <p className="m-0 text-xs text-[var(--text-muted)]">
          {action === 'grant' ? `${role} đã được cấp.` : `${role} chưa được cấp.`} Không có thay đổi để lưu.
        </p>}
        <label className="block text-xs font-semibold">
          Lý do (8–500 ký tự)
          <Input value={reason} onChange={(event) => setReason(event.target.value)} minLength={8} maxLength={500} required />
        </label>
        <Button type="submit" size="sm"
          disabled={!identityAccountPresent || !changeWouldApply || change.isPending || reason.trim().length < 8}>
          {change.isPending ? 'Đang lưu…' : `${action === 'grant' ? 'Cấp' : 'Thu hồi'} ${role}`}
        </Button>
        {change.isError && <p role="alert" className="m-0 text-xs text-rose-700">Không đổi được role. Kiểm tra quyền quản lý role, tài khoản và lý do.</p>}
        {change.data && <p role="status" className="m-0 text-xs text-[var(--success)]">
          {change.data.changed ? 'Đã cập nhật role.' : 'Role không thay đổi.'}
          {change.data.revoked_sessions > 0 && ` Đã thu hồi ${change.data.revoked_sessions} phiên; người dùng cần đăng nhập lại.`}
        </p>}
        <div className="space-y-2 border-t border-[var(--border-color)] pt-2">
          <p className="m-0 text-xs font-semibold">Lịch sử thay đổi role</p>
          {audit.isPending ? <p className="m-0 text-xs text-[var(--text-muted)]">Đang tải audit…</p>
            : audit.isError ? <p role="alert" className="m-0 text-xs text-rose-700">Không tải được audit. Cần permission audit.read.</p>
              : audit.data.items.length === 0 ? <p className="m-0 text-xs text-[var(--text-muted)]">Chưa có thay đổi role.</p>
                : <ol className="m-0 max-h-40 list-none space-y-2 overflow-auto p-0">
                  {audit.data.items.map((entry) => <li key={entry.audit_id} className="border-l-2 border-[var(--border-color)] pl-2 text-xs">
                    <p className="m-0 font-semibold">{entry.action === 'identity.role.grant' ? 'Cấp' : 'Thu hồi'} {entry.role}</p>
                    <p className="m-0 text-[var(--text-muted)]">{formatDateTime(entry.occurred_at)} · {entry.actor_role} {entry.actor_id}</p>
                    <p className="m-0 text-[var(--text-muted)]">{entry.roles_before.join(', ')} → {entry.roles_after.join(', ')}</p>
                    <p className="m-0 break-words text-[var(--text-muted)]">{entry.reason}</p>
                    <p className="m-0 break-all font-mono text-[10px] text-[var(--text-muted)]">Trace {entry.correlation_id}</p>
                  </li>)}
                </ol>}
        </div>
      </form>
    </details>
  )
}

export function CommerceOrdersPage() {
  const pagination = usePagination()
  const { page, limit } = pagination
  const result = useQuery({
    queryKey: ['commerce-admin-orders', page, limit],
    queryFn: () => commerceApi.adminOrders(page, limit),
  })
  return (
    <section className="space-y-4">
      <h1 className="m-0 text-2xl font-bold">Đơn Commerce</h1>
      {result.isPending ? <LoadingList /> : result.isError ? <CommerceError error={result.error} retry={() => result.refetch()} />
        : result.data.items.length ? (
          <AdminTable title="Đơn hàng Commerce" fields={['Đơn hàng', 'Trạng thái', 'Tổng tiền']}>
            {result.data.items.map((item) => <tr key={item.order_id}>
              <th scope="row" className="px-4 py-3"><Link to={item.order_id}>{item.order_id}</Link></th>
              <td className="px-4 py-3">{commerceOrderStatusLabels[item.status]}</td>
              <td className="px-4 py-3">{formatBRLMinor(item.total_minor)}</td>
            </tr>)}
          </AdminTable>
        ) : <Alert tone="info">Chưa có đơn Commerce.</Alert>}
      <PageControls pagination={pagination} total={result.data?.total_matching} />
    </section>
  )
}

const commerceEventLabels: Record<string, string> = {
  OrderCreated: 'Đơn hàng được tạo',
  OrderPlaced: 'Đơn hàng đã được ghi nhận',
  OrderConfirmed: 'Thanh toán thành công, đơn được xác nhận',
  OrderPaymentFailed: 'Thanh toán thất bại',
  PaymentSucceeded: 'Thanh toán thành công',
  PaymentFailed: 'Thanh toán bị từ chối',
  PaymentRefunded: 'Đã hoàn tiền',
  OrderShipped: 'Đơn hàng đã gửi đi',
  OrderDelivered: 'Đơn hàng đã giao',
  OrderCancelled: 'Đơn hàng đã hủy',
  OrderFulfillmentAssigned: 'Đã phân công nhân viên giao hàng',
  OrderFulfillmentReassigned: 'Đã chuyển phân công giao hàng',
  OrderFulfillmentAssignmentRevoked: 'Đã thu hồi phân công giao hàng',
  ReviewSubmitted: 'Khách đã gửi đánh giá',
}

export function CommerceOrderPage() {
  const { orderId = '' } = useParams()
  const client = useQueryClient()
  const result = useQuery({
    queryKey: ['commerce-admin-order', orderId],
    queryFn: () => commerceApi.adminOrder(orderId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status && ['PENDING_RESERVATION', 'PENDING_PAYMENT', 'CANCELLATION_PENDING'].includes(status) ? 1500 : false
    },
  })
  const eventResult = useQuery({
    queryKey: ['commerce-admin-order-events', orderId],
    queryFn: () => commerceApi.adminOrderEvents(orderId),
    refetchInterval: () => {
      const status = result.data?.status
      return status && ['PENDING_RESERVATION', 'PENDING_PAYMENT', 'CANCELLATION_PENDING'].includes(status)
        ? 1500 : false
    },
  })
  const auditResult = useQuery({
    queryKey: ['commerce-admin-order-audit', orderId],
    queryFn: () => commerceApi.adminOrderAudit(orderId),
  })
  const transition = useMutation({
    mutationFn: (action: 'ship' | 'deliver' | 'cancel') => commerceApi.fulfillment(orderId, action),
    onSuccess: (order) => {
      client.setQueryData(['commerce-admin-order', orderId], order)
      void client.invalidateQueries({ queryKey: ['commerce-admin-orders'] })
      void client.invalidateQueries({ queryKey: ['commerce-admin-order-events', orderId] })
      void client.invalidateQueries({ queryKey: ['commerce-admin-order-audit', orderId] })
    },
  })
  const assignment = useMutation({
    mutationFn: (payload: { action: 'assign' | 'revoke'; staff_id?: string; expires_at?: string; reason: string }) =>
      commerceApi.changeOrderAssignment(orderId, payload),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ['commerce-admin-order', orderId] }),
        client.invalidateQueries({ queryKey: ['commerce-admin-order-audit', orderId] }),
        client.invalidateQueries({ queryKey: ['commerce-admin-order-events', orderId] }),
      ])
    },
  })

  if (result.isPending) return <LoadingList />
  if (result.isError) return <CommerceError error={result.error} retry={() => result.refetch()} />
  const order = result.data
  const paymentTone = order.payment_status === 'SUCCEEDED' ? 'success'
    : order.payment_status === 'FAILED' || order.payment_status === 'REFUNDED' ? 'warning' : 'neutral'
  const paymentLabel = {
    PENDING: 'Đang chờ thanh toán', SUCCEEDED: 'Đã thanh toán', FAILED: 'Thanh toán thất bại', REFUNDED: 'Đã hoàn tiền',
  }[order.payment_status]
  return (
    <section className="mx-auto w-full max-w-6xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2">
          <Link to="/commerce-orders" className="inline-flex items-center gap-1.5 text-sm font-semibold text-[var(--accent)] no-underline hover:underline">
            <ArrowLeft className="size-4" aria-hidden="true" /> Danh sách đơn Commerce
          </Link>
          <div>
            <p className="m-0 text-sm font-medium text-[var(--text-muted)]">Vận hành đơn hàng</p>
            <h1 className="m-0 mt-1 text-2xl font-bold sm:text-3xl">Chi tiết đơn Commerce</h1>
            <p className="m-0 mt-2 break-all font-mono text-sm text-[var(--text-muted)]">{order.order_id}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Badge tone={order.status === 'DELIVERED' ? 'success' : order.status === 'CANCELLED' || order.status === 'PAYMENT_FAILED' ? 'warning' : 'accent'}>
              {commerceOrderStatusLabels[order.status]}
            </Badge>
            <Badge tone={paymentTone}>{paymentLabel}</Badge>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {order.status === 'CONFIRMED' && <>
            <Button isLoading={transition.isPending} onClick={() => transition.mutate('ship')}>Bàn giao vận chuyển</Button>
            <Button variant="outline" isLoading={transition.isPending} onClick={() => transition.mutate('cancel')}>Hủy và hoàn tiền</Button>
          </>}
          {order.status === 'SHIPPED' && <Button isLoading={transition.isPending} onClick={() => transition.mutate('deliver')}>Xác nhận đã giao</Button>}
        </div>
      </div>

      {transition.isError && <CommerceError error={transition.error} />}

      <section aria-labelledby="assignment-heading" className="surface-card space-y-3 p-4 sm:p-5">
        <h2 id="assignment-heading" className="m-0 text-lg font-bold">Phân công giao hàng</h2>
        {order.fulfillment_assignment && <p className="m-0 text-sm text-[var(--text-muted)]">
          Nhân viên: <span className="break-all font-mono">{order.fulfillment_assignment.staff_id}</span>
          {' · '}hết hạn {formatDateTime(order.fulfillment_assignment.expires_at)}
          {order.fulfillment_assignment.revoked_at ? ' · đã thu hồi' : ''}
        </p>}
        <form className="grid gap-3 sm:grid-cols-3" onSubmit={(event) => {
          event.preventDefault()
          const values = new FormData(event.currentTarget)
          const submitter = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null
          const reason = String(values.get('reason') ?? '').trim()
          if (submitter?.value === 'revoke') {
            assignment.mutate({ action: 'revoke', reason })
            return
          }
          const expiresAt = new Date(String(values.get('expires_at') ?? ''))
          if (Number.isNaN(expiresAt.getTime())) return
          assignment.mutate({
            action: 'assign', staff_id: String(values.get('staff_id') ?? '').trim(),
            expires_at: expiresAt.toISOString(), reason,
          })
        }}>
          <label className="grid gap-1 text-sm font-semibold">Mã nhân viên có role STAFF
            <Input name="staff_id" autoComplete="off" required maxLength={36} />
          </label>
          <label className="grid gap-1 text-sm font-semibold">Assignment hết hạn
            <Input name="expires_at" type="datetime-local" required />
          </label>
          <label className="grid gap-1 text-sm font-semibold">Lý do
            <Input name="reason" required minLength={8} maxLength={500} />
          </label>
          <div className="flex flex-wrap gap-2 sm:col-span-3">
            <Button type="submit" name="action" value="assign" disabled={!['CONFIRMED', 'SHIPPED'].includes(order.status)}
                    isLoading={assignment.isPending}>Phân công</Button>
            {order.fulfillment_assignment && !order.fulfillment_assignment.revoked_at &&
              <Button type="submit" name="action" value="revoke" formNoValidate variant="outline"
                      isLoading={assignment.isPending}>Thu hồi</Button>}
          </div>
          {assignment.isError && <div className="sm:col-span-3"><CommerceError error={assignment.error} /></div>}
          {assignment.isSuccess && <p role="status" className="m-0 text-sm text-[var(--text-muted)] sm:col-span-3">
            Assignment đã được cập nhật.
          </p>}
        </form>
      </section>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <article className="surface-card space-y-2 p-4">
          <p className="m-0 flex items-center gap-2 text-sm text-[var(--text-muted)]"><ReceiptText className="size-4" aria-hidden="true" /> Tổng thanh toán</p>
          <p className="m-0 text-2xl font-bold tabular-nums">{formatBRLMinor(order.total_minor)}</p>
          <p className="m-0 text-xs text-[var(--text-muted)]">{order.items.length} mặt hàng · {order.currency}</p>
        </article>
        <article className="surface-card space-y-2 p-4">
          <p className="m-0 flex items-center gap-2 text-sm text-[var(--text-muted)]"><CreditCard className="size-4" aria-hidden="true" /> Thanh toán</p>
          <p className="m-0 text-lg font-semibold">{paymentLabel}</p>
          {order.payment_id && <p className="m-0 break-all font-mono text-xs text-[var(--text-muted)]">{order.payment_id}</p>}
          {order.failure_reason && <p className="m-0 text-sm text-[var(--text-muted)]">{order.failure_reason}</p>}
        </article>
        <article className="surface-card space-y-2 p-4">
          <p className="m-0 flex items-center gap-2 text-sm text-[var(--text-muted)]"><CalendarClock className="size-4" aria-hidden="true" /> Đặt lúc</p>
          <p className="m-0 text-lg font-semibold">{formatDateTime(order.created_at)}</p>
          <p className="m-0 text-xs text-[var(--text-muted)]">Dự kiến giao {formatDateTime(order.estimated_delivery_at)}</p>
        </article>
        <article className="surface-card space-y-2 p-4">
          <p className="m-0 flex items-center gap-2 text-sm text-[var(--text-muted)]"><Package className="size-4" aria-hidden="true" /> Theo dõi</p>
          <p className="m-0 text-lg font-semibold">{commerceOrderStatusLabels[order.status]}</p>
          <p className="m-0 text-xs text-[var(--text-muted)]">Cập nhật lần cuối {formatDateTime(order.delivered_at ?? order.placed_at ?? order.created_at)}</p>
        </article>
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(18rem,1fr)]">
        <section aria-labelledby="items-heading" className="surface-card space-y-4 p-4 sm:p-5">
          <div className="flex items-center justify-between gap-3">
            <h2 id="items-heading" className="m-0 flex items-center gap-2 text-lg font-bold"><Package className="size-5 text-[var(--accent)]" aria-hidden="true" /> Sản phẩm trong đơn</h2>
            <span className="text-sm text-[var(--text-muted)]">{order.items.length} mặt hàng</span>
          </div>
          <div className="divide-y divide-[var(--border-color)]">
            {order.items.map((item) => <article key={item.sku} className="flex flex-wrap items-center justify-between gap-3 py-4 first:pt-0 last:pb-0">
              <div className="min-w-0">
                <h3 className="m-0 font-semibold">{item.name}</h3>
                <p className="m-0 mt-1 text-xs text-[var(--text-muted)]">SKU <span className="font-mono">{item.sku}</span> · SL {item.qty}</p>
              </div>
              <div className="text-right">
                <p className="m-0 font-semibold tabular-nums">{formatBRLMinor(item.price_minor * item.qty)}</p>
                <p className="m-0 mt-1 text-xs text-[var(--text-muted)]">{formatBRLMinor(item.price_minor)} / sản phẩm</p>
              </div>
            </article>)}
          </div>
          <dl className="m-0 space-y-2 border-t border-[var(--border-color)] pt-4 text-sm">
            <div className="flex justify-between gap-4"><dt className="text-[var(--text-muted)]">Tiền hàng</dt><dd className="m-0 tabular-nums">{formatBRLMinor(order.items_total_minor)}</dd></div>
            <div className="flex justify-between gap-4"><dt className="text-[var(--text-muted)]">Phí giao hàng</dt><dd className="m-0 tabular-nums">{formatBRLMinor(order.shipping_minor)}</dd></div>
            <div className="flex justify-between gap-4 border-t border-[var(--border-color)] pt-3 text-base font-bold"><dt>Tổng cộng</dt><dd className="m-0 tabular-nums">{formatBRLMinor(order.total_minor)}</dd></div>
          </dl>
        </section>

        <div className="space-y-4">
          <section aria-labelledby="shipping-heading" className="surface-card space-y-3 p-4 sm:p-5">
            <h2 id="shipping-heading" className="m-0 flex items-center gap-2 text-lg font-bold"><MapPin className="size-5 text-[var(--accent)]" aria-hidden="true" /> Địa chỉ giao hàng</h2>
            <p className="m-0 font-semibold">{order.address.label}</p>
            <p className="m-0 text-sm leading-relaxed text-[var(--text-muted)]">
              {order.address.street} {order.address.number}<br />{order.address.city} – {order.address.state}<br />CEP {order.address.zip_code}
            </p>
            {(order.address.recipient_name || order.address.recipient_phone) &&
              <p className="m-0 text-sm">{order.address.recipient_name} · {order.address.recipient_phone}</p>}
            {order.address.delivery_instructions &&
              <p className="m-0 text-sm text-[var(--text-muted)]">Chỉ dẫn: {order.address.delivery_instructions}</p>}
            <p className="m-0 border-t border-[var(--border-color)] pt-3 text-xs text-[var(--text-muted)]">Mã khách hàng <span className="break-all font-mono">{order.customer_id}</span></p>
          </section>

          <section aria-labelledby="history-heading" className="surface-card space-y-3 p-4 sm:p-5">
            <h2 id="history-heading" className="m-0 text-lg font-bold">Lịch sử xử lý</h2>
            {order.history.length ? <ol className="m-0 space-y-3 border-l border-[var(--border-color)] pl-4">
              {order.history.map((entry, index) => <li key={`${entry.status}-${entry.at}-${index}`} className="relative">
                <span aria-hidden="true" className="absolute -left-[1.33rem] top-1.5 size-2 rounded-full bg-[var(--accent)]" />
                <p className="m-0 text-sm font-semibold">{commerceOrderStatusLabels[entry.status]}</p>
                <p className="m-0 mt-0.5 text-xs text-[var(--text-muted)]">{formatDateTime(entry.at)}</p>
              </li>)}
            </ol> : <p className="m-0 text-sm text-[var(--text-muted)]">Chưa có lịch sử trạng thái.</p>}
          </section>
          <section aria-labelledby="events-heading" className="surface-card space-y-3 p-4 sm:p-5">
            <h2 id="events-heading" className="m-0 text-lg font-bold">Truy vết E2E</h2>
            <div>
              <p className="m-0 text-xs text-[var(--text-muted)]">Correlation ID lúc tạo đơn</p>
              <p className="m-0 break-all font-mono text-xs">{order.correlation_id}</p>
            </div>
            {eventResult.isPending ? <LoadingList /> : eventResult.isError
              ? <CommerceError error={eventResult.error} retry={() => eventResult.refetch()} />
              : eventResult.data.length ? <ol className="m-0 space-y-3 border-l border-[var(--border-color)] pl-4">
                {eventResult.data.map((event) => <li key={event.event_id} className="relative">
                  <span aria-hidden="true" className="absolute -left-[1.33rem] top-1.5 size-2 rounded-full bg-[var(--accent)]" />
                  <p className="m-0 text-sm font-semibold" title={event.event_type}>
                    {commerceEventLabels[event.event_type] ?? event.event_type} · v{event.aggregate_version}
                  </p>
                  <p className="m-0 mt-0.5 text-xs text-[var(--text-muted)]">{formatDateTime(event.occurred_at)}</p>
                  <p className="m-0 mt-0.5 break-all font-mono text-[10px] text-[var(--text-muted)]">Event {event.event_id}</p>
                  <p className="m-0 mt-0.5 break-all font-mono text-[10px] text-[var(--text-muted)]">Trace {event.correlation_id}</p>
                </li>)}
              </ol> : <p className="m-0 text-sm text-[var(--text-muted)]">Chưa có event cho đơn này.</p>}
          </section>
          <section aria-labelledby="audit-heading" className="surface-card space-y-3 p-4 sm:p-5">
            <h2 id="audit-heading" className="m-0 text-lg font-bold">Audit thao tác đơn hàng</h2>
            {auditResult.isPending ? <LoadingList /> : auditResult.isError
              ? <CommerceError error={auditResult.error} retry={() => auditResult.refetch()} />
              : auditResult.data.length ? <ol className="m-0 space-y-3 border-l border-[var(--border-color)] pl-4">
                {auditResult.data.map((entry) => <li key={entry.audit_id} className="relative">
                  <span aria-hidden="true" className="absolute -left-[1.33rem] top-1.5 size-2 rounded-full bg-[var(--accent)]" />
                  <p className="m-0 text-sm font-semibold">
                    {entry.action === 'order.status_transition'
                      ? `${commerceOrderStatusLabels[entry.from_status!] ?? entry.from_status} → ${commerceOrderStatusLabels[entry.to_status!] ?? entry.to_status}`
                      : `${entry.previous_staff_id ?? 'Chưa phân công'} → ${entry.assigned_staff_id ?? 'Đã thu hồi'}`}
                  </p>
                  <p className="m-0 mt-0.5 text-xs text-[var(--text-muted)]">{formatDateTime(entry.occurred_at)} · {entry.actor_role}</p>
                  <p className="m-0 mt-0.5 break-all font-mono text-[10px] text-[var(--text-muted)]">Actor {entry.actor_id}</p>
                  {entry.reason && <p className="m-0 mt-0.5 text-xs text-[var(--text-muted)]">Lý do: {entry.reason}</p>}
                  <p className="m-0 mt-0.5 break-all font-mono text-[10px] text-[var(--text-muted)]">Trace {entry.correlation_id}</p>
                </li>)}
              </ol> : <p className="m-0 text-sm text-[var(--text-muted)]">Chưa có thao tác quản trị trên đơn này.</p>}
          </section>
        </div>
      </div>

      {order.review && <section className="surface-card space-y-2 p-4 sm:p-5">
        <h2 className="m-0 text-lg font-bold">Đánh giá của khách</h2>
        <p className="m-0 font-semibold">{order.review.score}/5</p>
        <p className="m-0 text-sm">{order.review.comment || 'Khách không để lại bình luận.'}</p>
        <p className="m-0 text-xs text-[var(--text-muted)]">{formatDateTime(order.review.review_answer_ts)}</p>
      </section>}
      <OrderRisk orderId={order.order_id} />
    </section>
  )
}

const riskReasons: Record<string, string> = {
  BUNDLE_NOT_CONFIGURED: 'Đơn này được chấm trước khi cấu hình bundle. Assessment cũ không tự chạy lại; hãy tạo đơn mô phỏng mới để kiểm tra fixture kỹ thuật.',
  BUNDLE_MISMATCH: 'Bộ mô hình không khớp cấu hình phát hành V6.',
  MODEL_VERSION_MISMATCH: 'Phiên bản feature của mô hình không khớp snapshot tại thời điểm đặt đơn.',
  SCORER_UNAVAILABLE: 'Dịch vụ chấm điểm đang gián đoạn.',
  INFERENCE_FAILED: 'Bộ mô hình chưa trả được điểm hợp lệ.',
  INVALID_SNAPSHOT: 'Dữ liệu tại thời điểm đặt đơn chưa đủ điều kiện.',
  UNKNOWN_INPUT_KIND: 'Không chấm điểm vì nguồn đầu vào chưa xác định.',
  OOD_CURRENCY: 'Tiền tệ ngoài phạm vi mô hình.',
  OOD_GEO: 'Vùng hoặc mã bưu chính ngoài phạm vi mô hình.',
  OOD_FEATURE_RANGE: 'Giá trị giao dịch ngoài phạm vi mô hình.',
  SIMULATED_INPUT_REQUIRED: 'Bộ mô hình thử nghiệm chỉ dùng dữ liệu mô phỏng.',
}

const riskLabels: Record<CommerceRisk['status'], string> = {
  PENDING: 'Đang chờ chấm điểm', NOT_APPLICABLE: 'Chưa có dữ liệu đặt đơn',
  EXPERIMENTAL: 'Tín hiệu thử nghiệm', UNAVAILABLE: 'Chưa có điểm',
}

const riskScoreFormat = new Intl.NumberFormat('vi-VN', { style: 'percent', maximumFractionDigits: 2 })

function RiskStatus({ assessment }: { assessment: CommerceRisk }) {
  return <div className="flex flex-wrap gap-2">
    <Badge tone={assessment.status === 'EXPERIMENTAL' ? 'accent' : 'neutral'}>{riskLabels[assessment.status]}</Badge>
    {assessment.input_kind === 'SIMULATED_INPUT' && <Badge tone="warning">Dữ liệu mô phỏng</Badge>}
    {assessment.input_kind === 'UNKNOWN' && <Badge tone="warning">Nguồn không xác định</Badge>}
    {assessment.evidence === 'TECHNICAL_FIXTURE' && <Badge tone="warning">Fixture kỹ thuật · chưa nghiệm thu</Badge>}
  </div>
}

function riskScore(value: number | null) {
  return value === null ? '—' : riskScoreFormat.format(value)
}

function OrderRisk({ orderId }: { orderId: string }) {
  const result = useQuery({
    queryKey: ['commerce-order-risk', orderId],
    queryFn: () => commerceApi.adminOrderRisk(orderId),
    refetchInterval: ({ state }) => state.data?.status === 'PENDING' || state.data?.next_retry_at ? 1500 : false,
  })
  const assessment = result.data
  return <section aria-label="Rủi ro tại lúc đặt đơn" className="surface-card space-y-3 p-4">
    <h2 className="m-0 text-lg font-bold">Rủi ro tại lúc đặt đơn</h2>
    {result.isPending && <LoadingList />}
    {result.isError && <CommerceError error={result.error} retry={() => result.refetch()} />}
    {assessment && <>
      <RiskStatus assessment={assessment} />
      {assessment.evidence === 'TECHNICAL_FIXTURE' && <div role="note" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
        Đây là kết quả kiểm tra kỹ thuật từ bundle development, không phải dự báo đã được nghiệm thu. Chỉ dùng với dữ liệu mô phỏng.
      </div>}
      {assessment.reason_code && <p className="m-0 text-sm">{riskReasons[assessment.reason_code] ?? 'Chưa có kết quả chấm điểm.'}</p>}
      {assessment.attempt_count !== null && <p className="m-0 text-sm">Lần thử chấm điểm: {assessment.attempt_count}/3</p>}
      {assessment.next_retry_at && <p className="m-0 text-sm">Đang chờ thử lại.</p>}
      {assessment.assessed_at && <p className="m-0 text-sm">Cập nhật assessment: {formatDateTime(assessment.assessed_at)}</p>}
      {assessment.calibrated_score !== null && <dl className="m-0 grid gap-3 sm:grid-cols-2">
        <div><dt>Điểm thử nghiệm</dt><dd className="m-0 font-semibold">{riskScore(assessment.calibrated_score)}</dd></div>
        <div><dt>Ngưỡng mô hình</dt><dd className="m-0">{riskScore(assessment.threshold)}</dd></div>
        <div><dt>Mô hình</dt><dd className="m-0 break-all font-mono text-sm">{assessment.model_id}</dd></div>
        <div><dt>Phiên bản feature</dt><dd className="m-0 font-mono text-sm">{assessment.feature_version ?? '—'}</dd></div>
        <div><dt>Dữ liệu tại</dt><dd className="m-0">{formatDateTime(assessment.as_of)}</dd></div>
        <div className="sm:col-span-2"><dt>SHA-256 của bundle</dt><dd className="m-0 break-all font-mono text-xs">{assessment.bundle_hash}</dd></div>
      </dl>}
      {assessment.shap_contributions?.length ? <div className="space-y-2">
        <div>
          <h3 className="m-0 text-sm font-semibold">Yếu tố đóng góp vào điểm mô hình (SHAP)</h3>
          <p className="m-0 text-xs text-slate-600">Giải thích trong không gian log-odds; cùng model và bundle ở trên.</p>
        </div>
        <ol className="m-0 space-y-1 pl-5 text-sm">
          {assessment.shap_contributions.slice(0, 5).map((item) => <li key={item.feature} className="flex flex-wrap justify-between gap-x-3">
            <span>{item.label}{item.display_value == null ? '' : ` · ${String(item.display_value)}`}</span>
            <strong className="tabular-nums">{item.shap_value > 0 ? '+' : ''}{item.shap_value.toFixed(4)}</strong>
          </li>)}
        </ol>
      </div> : null}
      {assessment.status === 'EXPERIMENTAL' && !assessment.shap_contributions?.length
        ? <p className="m-0 text-sm text-slate-600">Kết quả này chưa có lời giải thích SHAP được lưu.</p>
        : null}
    </>}
  </section>
}

export function CommerceRiskPage() {
  const [status, setStatus] = useState('')
  const pagination = usePagination(status)
  const { page, limit } = pagination
  const result = useQuery({
    queryKey: ['commerce-risk', status, page, limit],
    queryFn: () => commerceApi.adminRisk(page, limit, status),
    refetchInterval: 5000,
  })

  return <section className="space-y-4">
    <h1 className="m-0 text-2xl font-bold">Rủi ro đơn Commerce</h1>
    <label className="block max-w-xs text-sm font-semibold">
      Trạng thái chấm điểm
      <select className="sh-input mt-1" value={status} onChange={(event) => setStatus(event.target.value)}>
        <option value="">Tất cả</option>
        <option value="EXPERIMENTAL">Tín hiệu thử nghiệm</option>
        <option value="UNAVAILABLE">Chưa có điểm</option>
      </select>
    </label>
    {result.isPending ? <LoadingList /> : result.isError ? <CommerceError error={result.error} retry={() => result.refetch()} />
      : result.data.items.length ? (
        <AdminTable title="Kết quả chấm điểm đơn Commerce" fields={['Mã đơn', 'Trạng thái', 'Điểm thử nghiệm', 'Dữ liệu tại', 'Lần thử', 'Cập nhật assessment', 'Lý do']}>
          {result.data.items.map((item) => <tr key={item.attempt_id ?? item.order_id}>
            <th scope="row" className="px-4 py-3"><Link to={`/commerce-orders/${item.order_id}`}>{item.order_id}</Link></th>
            <td className="px-4 py-3"><RiskStatus assessment={item} /></td>
            <td className="px-4 py-3 tabular-nums">{riskScore(item.calibrated_score)}</td>
            <td className="whitespace-nowrap px-4 py-3">{formatDateTime(item.as_of)}</td>
            <td className="px-4 py-3 tabular-nums">{item.attempt_count === null ? '—' : `${item.attempt_count}/3`}</td>
            <td className="whitespace-nowrap px-4 py-3">{formatDateTime(item.assessed_at)}</td>
            <td className="px-4 py-3">{item.reason_code ? riskReasons[item.reason_code] ?? 'Chưa có kết quả' : '—'}</td>
          </tr>)}
        </AdminTable>
      ) : <Alert tone="info">Chưa có kết quả chấm điểm phù hợp.</Alert>}
    <PageControls pagination={pagination} total={result.data?.total_matching} />
  </section>
}

function formatAge(seconds: number | null, emptyLabel = 'Không có event đang chờ') {
  if (seconds === null) return emptyLabel
  if (seconds < 60) return `${seconds} giây`
  const minutes = Math.floor(seconds / 60)
  return minutes < 60 ? `${minutes} phút` : `${Math.floor(minutes / 60)} giờ ${minutes % 60} phút`
}

const webhookRejectionLabels: Record<string, string> = {
  INVALID_WEBHOOK_SIGNATURE: 'Chữ ký không hợp lệ',
  WEBHOOK_EXPIRED: 'Webhook quá thời hạn',
  WEBHOOK_EVENT_CONFLICT: 'Mã event bị dùng lại với nội dung khác',
  PAYMENT_NOT_FOUND: 'Không tìm thấy payment intent',
  PAYMENT_AMOUNT_CONFLICT: 'Số tiền không khớp',
  PAYMENT_PROVIDER_CONFLICT: 'Transaction/kết quả không khớp',
  PAYMENT_ALREADY_FINAL: 'Payment đã có kết quả cuối',
  INVALID_WEBHOOK: 'Dữ liệu webhook không hợp lệ',
  WEBHOOK_TOO_LARGE: 'Body vượt kích thước cho phép',
}

export function CommerceMonitoringPage() {
  const result = useQuery({
    queryKey: ['commerce-monitoring'],
    queryFn: commerceApi.adminMonitoring,
    refetchInterval: 15_000,
  })
  const batchResult = useQuery({
    queryKey: ['commerce-batch-report'],
    queryFn: commerceApi.adminCommerceBatchReport,
    refetchInterval: 60_000,
  })
  const data = result.data

  if (result.isPending) return <LoadingList />
  if (result.isError || !data) return <CommerceError error={result.error} retry={() => result.refetch()} />

  const metrics = [
    ['Tổng số đơn', data.total_orders],
    ['Đã phát sinh OrderPlaced', data.placed_orders],
    ['Order đang chờ worker', data.pending_order_work_count],
    ['Order đang retry', data.retrying_order_work_count],
    ['Order đến hạn xử lý', data.due_order_work_count],
    ['Risk event đang chờ', data.pending_risk_events],
    ['Event đã vào retry', data.retrying_risk_events],
    ['Webhook bị từ chối (24 giờ)', data.rejected_payment_webhooks_24h],
  ] as const

  return <section className="space-y-4">
    <div>
      <h1 className="m-0 text-2xl font-bold">Giám sát Commerce</h1>
      <p className="m-0 mt-1 text-sm text-[var(--text-muted)]">Cập nhật {formatDateTime(data.as_of)} · chỉ số vận hành, không phải đánh giá chất lượng mô hình.</p>
    </div>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {metrics.map(([label, value]) => <article key={label} className="surface-card p-4">
        <p className="m-0 text-sm text-[var(--text-muted)]">{label}</p>
        <strong className="mt-2 block text-2xl tabular-nums">{value === null ? '—' : value.toLocaleString('vi-VN')}</strong>
      </article>)}
    </div>
    {data.payment_webhook_monitoring_status === 'UNAVAILABLE' &&
      <Alert tone="warning">Chưa đọc được số liệu từ chối webhook; dấu “—” không có nghĩa là 0.</Alert>}
    {data.payment_webhook_monitoring_status === 'AVAILABLE' && <section className="surface-card space-y-3 p-4">
      <h2 className="m-0 text-lg font-bold">Webhook thanh toán bị từ chối gần đây</h2>
      {data.recent_payment_webhook_rejections.length ? <AdminTable title="Các webhook thanh toán bị từ chối gần đây"
        fields={['Thời gian', 'Lý do', 'Kích thước body', 'Correlation ID']}>
        {data.recent_payment_webhook_rejections.map((event) => <tr key={`${event.correlation_id}-${event.occurred_at}`}>
          <td className="whitespace-nowrap px-4 py-3">{formatDateTime(event.occurred_at)}</td>
          <td className="px-4 py-3">{webhookRejectionLabels[event.reason_code] ?? event.reason_code}</td>
          <td className="px-4 py-3 tabular-nums">{event.body_size_bytes.toLocaleString('vi-VN')} byte</td>
          <td className="break-all px-4 py-3 font-mono text-xs">{event.correlation_id}</td>
        </tr>)}
      </AdminTable> : <p className="m-0 text-sm text-[var(--text-muted)]">Không có webhook bị từ chối trong 24 giờ qua.</p>}
      <p className="m-0 text-xs text-[var(--text-muted)]">Payload và chữ ký không được lưu hoặc hiển thị.</p>
    </section>}
    {data.stuck_risk_events > 0 && <Alert tone="warning">Có {data.stuck_risk_events} event đã chạm giới hạn retry nhưng vẫn còn trong queue. Cần đối soát worker/outbox.</Alert>}
    <div className="grid gap-4 xl:grid-cols-2">
      <section className="surface-card space-y-3 p-4">
        <h2 className="m-0 text-lg font-bold">Tình trạng xử lý risk</h2>
        <p className="m-0 text-sm text-[var(--text-muted)]">Event cũ nhất đang chờ: {formatAge(data.oldest_pending_age_seconds)}</p>
        <p className="m-0 text-sm text-[var(--text-muted)]">Order chờ lâu nhất ở trạng thái hiện tại: {formatAge(data.oldest_pending_order_age_seconds, 'Không có order đang chờ')}</p>
        <div className="grid gap-3 sm:grid-cols-3">
          <div><span className="block text-xs text-[var(--text-muted)]">Trạng thái assessment</span>
            {Object.entries(data.risk_status_counts).map(([key, value]) => <p key={key} className="m-0 mt-1 flex justify-between gap-4 text-sm"><span>{riskLabels[key as CommerceRisk['status']] ?? key}</span><strong>{value}</strong></p>)}
          </div>
          <div><span className="block text-xs text-[var(--text-muted)]">Đã chấm / OrderPlaced</span>
            {Object.entries(data.placed_input_kind_counts).map(([key, total]) => <p key={key} className="m-0 mt-1 flex justify-between gap-4 text-sm"><span>{commerceInputKindLabel(key)}</span><strong>{data.experimental_by_input_kind_counts[key] ?? 0}/{total}</strong></p>)}
          </div>
          <div><span className="block text-xs text-[var(--text-muted)]">Nguồn assessment</span>
            {Object.entries(data.risk_input_kind_counts).map(([key, value]) => <p key={key} className="m-0 mt-1 flex justify-between gap-4 text-sm"><span>{commerceInputKindLabel(key)}</span><strong>{value}</strong></p>)}
          </div>
        </div>
        <div>
          <span className="block text-xs text-[var(--text-muted)]">Bằng chứng model</span>
          <div className="grid gap-3 sm:grid-cols-3">
            {Object.entries(data.risk_evidence_counts).map(([key, value]) => <p key={key} className="m-0 mt-1 flex justify-between gap-4 text-sm"><span>{key === 'TECHNICAL_FIXTURE' ? 'Fixture kỹ thuật' : key === 'EVALUATED_V6' ? 'Đã đánh giá V6' : 'Không có điểm'}</span><strong>{value}</strong></p>)}
          </div>
        </div>
        <div className="space-y-2 border-t border-[var(--border-color)] pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="m-0 text-sm font-semibold">Bundle đang cấu hình</h3>
            <Badge tone={data.scoring_bundle_status === 'INVALID' ? 'error'
              : data.scoring_bundle_status === 'CONFIGURED' && data.scoring_bundle_evidence === 'TECHNICAL_FIXTURE' ? 'warning'
                : data.scoring_bundle_status === 'CONFIGURED' ? 'accent' : 'neutral'}>
              {data.scoring_bundle_status === 'NOT_CONFIGURED' ? 'Chưa cấu hình'
                : data.scoring_bundle_status === 'INVALID' ? 'Không hợp lệ'
                  : data.scoring_bundle_status === 'UNAVAILABLE' ? 'Không truy vấn được'
                    : data.scoring_bundle_evidence === 'TECHNICAL_FIXTURE' ? 'TECHNICAL_FIXTURE'
                      : data.scoring_bundle_evidence === 'EVALUATED_V6' ? 'EVALUATED_V6' : 'Đã nạp'}
            </Badge>
          </div>
          {data.scoring_bundle_model_id && <p className="m-0 text-sm">Model: <span className="font-mono">{data.scoring_bundle_model_id}</span></p>}
          {data.scoring_bundle_feature_version && <p className="m-0 text-sm">Phiên bản feature: <span className="font-mono">{data.scoring_bundle_feature_version}</span></p>}
          {data.scoring_bundle_data_version && <p className="m-0 text-sm">Phiên bản dữ liệu: <span className="font-mono">{data.scoring_bundle_data_version}</span></p>}
          {data.scoring_bundle_hash && <p className="m-0 break-all text-xs text-[var(--text-muted)]">SHA-256: <span className="font-mono">{data.scoring_bundle_hash}</span></p>}
          {data.scoring_bundle_status === 'CONFIGURED' && <Alert tone={data.scoring_bundle_evidence === 'TECHNICAL_FIXTURE' ? 'warning' : 'info'}>
            Trạng thái bundle và hash không thay thế nghiệm thu luồng E17 (T36–T39), cũng không xác nhận chất lượng dự báo online.
          </Alert>}
        </div>
      </section>
      <section className="surface-card space-y-3 p-4">
        <h2 className="m-0 text-lg font-bold">Trạng thái đơn</h2>
        <div className="grid gap-x-6 sm:grid-cols-2">
          {Object.entries(data.order_status_counts).map(([key, value]) => <p key={key} className="m-0 flex justify-between gap-4 border-b border-[var(--border-color)] py-2 text-sm"><span>{commerceOrderStatusLabels[key as keyof typeof commerceOrderStatusLabels] ?? key}</span><strong>{value}</strong></p>)}
        </div>
      </section>
    </div>
    <section className="surface-card space-y-3 p-4">
      <h2 className="m-0 text-lg font-bold">Theo dõi độ trưởng thành nhãn</h2>
      <p className="m-0 text-sm">Cửa sổ theo dõi: {data.horizon_days} ngày. Chỉ tính đơn COMMERCE_DEMO; đầu vào mô phỏng được tách riêng.</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <div><span className="block text-xs text-[var(--text-muted)]">Đơn đã đủ cửa sổ H</span><strong>{data.matured_commerce_orders}</strong></div>
        <div><span className="block text-xs text-[var(--text-muted)]">Có giao và review hợp lệ trong H</span><strong>{data.review_labels_eligible_in_horizon}</strong></div>
        <div><span className="block text-xs text-[var(--text-muted)]">Chưa đủ điều kiện nhãn</span><strong>{data.matured_commerce_orders_without_eligible_review}</strong></div>
      </div>
      <Alert tone="info">Chất lượng dự báo online: chưa đánh giá. Không tính AP/Brier từ đơn chưa đủ H hoặc thiếu review; các số trên chỉ mô tả độ trưởng thành và độ phủ nhãn.</Alert>
    </section>
    <section className="surface-card space-y-4 p-4">
      <div>
        <h2 className="m-0 text-lg font-bold">Thống kê Commerce từ PySpark và R</h2>
        <p className="m-0 mt-1 text-sm text-[var(--text-muted)]">
          {batchResult.data?.available
            ? `Run ${batchResult.data.run_id} · ${formatDateTime(batchResult.data.generated_at)}`
            : 'Báo cáo batch gần nhất; dữ liệu chỉ gồm thống kê tổng hợp.'}
        </p>
      </div>
      {batchResult.isPending ? <LoadingList />
        : batchResult.isError ? <CommerceError error={batchResult.error} retry={() => batchResult.refetch()} />
          : !batchResult.data?.available ? <Alert tone="info">{batchResult.data?.message ?? 'Chưa có kết quả Commerce batch.'}</Alert>
            : <>
              {!batchResult.data.r_report_available &&
                <Alert tone="warning">{batchResult.data.drift_protocol?.version === 'E19_COMMERCE_DRIFT_V3'
                  && batchResult.data.cohort_month_timezone === 'America/Sao_Paulo'
                  ? 'Run này chưa có bảng R. Hãy chạy bước R sau PySpark để cập nhật thống kê.'
                  : 'Run lịch sử chưa chốt múi giờ cohort theo E19 v3; cần chạy lại PySpark và R trước khi hiển thị bảng tháng. Kết quả cũ được giữ nguyên.'}</Alert>}
              {!batchResult.data.source_integrity &&
                <Alert tone="warning">Run lịch sử chưa có metadata đối soát identity nguồn; các kiểm tra source_system, snapshot và input_kind của phase này chưa được xác nhận.</Alert>}
              {batchResult.data.risk_coverage?.by_input_kind &&
                <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                  {batchResult.data.risk_coverage.by_input_kind.map((row) => <article key={row.input_kind} className="rounded-lg border border-[var(--border-color)] p-3">
                    <p className="m-0 text-xs text-[var(--text-muted)]">Độ phủ scoring · {commerceInputKindLabel(row.input_kind)}</p>
                    <strong className="mt-1 block text-xl tabular-nums">{row.experimental_scored_orders}/{row.commerce_placed_orders} đơn</strong>
                    <p className="m-0 mt-1 text-sm">Assessment: {row.assessed_orders} · Unavailable: {row.unavailable_orders}</p>
                    <p className="m-0 text-sm">Độ phủ: {row.score_coverage == null ? '—' : `${(row.score_coverage * 100).toFixed(1)}%`}</p>
                    <p className="m-0 mt-1 text-xs text-[var(--text-muted)]">Bằng chứng: {Object.entries(row.evidence_counts).map(([key, count]) => `${key} ${count}`).join(', ') || 'chưa có'}</p>
                  </article>)}
                </div>}
              {batchResult.data.source_integrity &&
                <Alert tone="info">
                  Đối soát nguồn: {batchResult.data.source_integrity.invalid_source_system_placed_orders ?? '—'} đơn có source_system thiếu, không hợp lệ hoặc mâu thuẫn, {batchResult.data.source_integrity.ambiguous_order_snapshot_placed_orders ?? '—'} đơn có snapshot đặt hàng mâu thuẫn và {batchResult.data.source_integrity.invalid_placed_timestamp_orders ?? '—'} đơn thiếu thời điểm đặt hợp lệ đã loại khỏi batch Commerce; {batchResult.data.source_integrity.unknown_input_kind_placed_orders ?? '—'} đơn input_kind thiếu, lạ hoặc mâu thuẫn được giữ trong nhóm “Không xác định” và không đủ điều kiện E19.
                </Alert>}
              {batchResult.data.label_maturity?.by_input_kind &&
                <AdminTable title="Độ trưởng thành nhãn theo nguồn (đã loại review từ fixture kỹ thuật)"
                  fields={['Nguồn', 'Đơn đã đặt', 'Đủ cửa sổ H', 'Nhãn review hợp lệ', 'Fixture bị loại', 'Đủ H nhưng chưa có nhãn eligible']}>
                  {batchResult.data.label_maturity.by_input_kind.map((row) => <tr key={row.input_kind}>
                    <td className="whitespace-nowrap px-4 py-3">{commerceInputKindLabel(row.input_kind)}</td>
                    <td className="px-4 py-3 tabular-nums">{row.commerce_placed_orders}</td>
                    <td className="px-4 py-3 tabular-nums">{row.matured_orders}</td>
                    <td className="px-4 py-3 tabular-nums">{row.eligible_review_labels}</td>
                    <td className="px-4 py-3 tabular-nums">{row.excluded_technical_fixture_labels}</td>
                    <td className="px-4 py-3 tabular-nums">{row.matured_without_eligible_review}</td>
                  </tr>)}
                </AdminTable>}
              {batchResult.data.label_maturity?.by_input_kind?.some((row) => row.input_kind === 'UNKNOWN') &&
                <Alert tone="info">Với nguồn “Không xác định”, cột “Đủ H nhưng chưa có nhãn eligible” cũng gồm review không thể gán provenance; không diễn giải số này như số đơn chưa có review.</Alert>}
              {batchResult.data.feature_coverage_by_month.length > 0 && <>
                <AdminTable title="Độ phủ snapshot feature theo tháng"
                  fields={['Tháng / nguồn', 'Snapshot đủ trường', 'Ngoài dải G0 min–max', 'Mã ZIP hợp lệ', 'State ngoài miền', 'Tiền tệ ngoài miền', 'ETA không hợp lệ']}>
                  {batchResult.data.feature_coverage_by_month.map((row) => <tr key={`${row.placed_month}-${row.input_kind}`}>
                    <td className="whitespace-nowrap px-4 py-3">{row.placed_month} · {commerceInputKindLabel(row.input_kind)}</td>
                    <td className="whitespace-nowrap px-4 py-3 tabular-nums">
                      {row.complete_core_snapshots ?? '—'}/{row.placed_orders ?? '—'}
                      {row.complete_snapshot_rate == null ? '' : ` (${(row.complete_snapshot_rate * 100).toFixed(1)}%)`}
                    </td>
                    <td className="px-4 py-3 tabular-nums">{row.outside_reference_range_orders ?? '—'}</td>
                    <td className="px-4 py-3 tabular-nums">{row.missing_or_invalid_zip_prefix ?? '—'}</td>
                    <td className="px-4 py-3 tabular-nums">{row.unsupported_customer_state ?? '—'}</td>
                    <td className="px-4 py-3 tabular-nums">{row.unsupported_currency ?? '—'}</td>
                    <td className="px-4 py-3 tabular-nums">{row.invalid_delivery_estimate ?? '—'}</td>
                  </tr>)}
                </AdminTable>
                <Alert tone="info">Protocol drift yêu cầu tối thiểu 500 snapshot A_core hoàn chỉnh mỗi tháng/nguồn và loại nhóm mô phỏng. PSI/SMD là thống kê mô tả, không có ngưỡng phát hành; baseline {batchResult.data.feature_coverage_by_month[0]?.reference_baseline ?? 'chưa xác thực'} vẫn là bản nháp.</Alert>
                {batchResult.data.drift_protocol && <p className="m-0 break-all text-xs text-[var(--text-muted)]">
                  Protocol {batchResult.data.drift_protocol.version ?? '—'} · tháng cohort: {batchResult.data.drift_protocol.cohort_month_timezone ?? 'chưa ghi'} · provenance: {batchResult.data.drift_protocol.reference_provenance_status === 'APPROVED' ? 'nguồn đã duyệt' : batchResult.data.drift_protocol.reference_provenance_status === 'INVALID' ? 'không hợp lệ, drift đã ẩn' : batchResult.data.drift_protocol.reference_provenance_status === 'LEGACY_TIMEZONE_UNSPECIFIED' ? 'artifact lịch sử chưa chốt timezone, drift đã ẩn' : 'artifact lịch sử chưa có lineage'} · nguồn được duyệt: {batchResult.data.drift_protocol.approved_input_kinds.join(', ') || 'chưa có'} · tham chiếu: {batchResult.data.drift_protocol.reference_id ?? '—'} ({batchResult.data.drift_protocol.reference_status ?? 'chưa rõ'}), SHA-256 {batchResult.data.drift_protocol.reference_sha256 ?? '—'}
                  {batchResult.data.drift_protocol.approval_record && <> · hồ sơ {batchResult.data.drift_protocol.approval_record.approval_id}, SHA-256 hồ sơ {batchResult.data.drift_protocol.approval_record.sha256}, SHA-256 baseline được duyệt {batchResult.data.drift_protocol.approval_record.reference_sha256 ?? '—'}</>}
                  {batchResult.data.drift_protocol.reference_source_lineage && <> · nguồn dữ liệu {batchResult.data.drift_protocol.reference_source_lineage.source_data_version ?? '—'} / {batchResult.data.drift_protocol.reference_source_lineage.source_run_id ?? '—'} ({batchResult.data.drift_protocol.reference_source_lineage.source_approval_status ?? 'chưa rõ'})</>}
                </p>}
              </>}
              {batchResult.data.feature_drift_by_month.length > 0 && <>
                <AdminTable title="Feature drift theo tháng (PSI / SMD)"
                  fields={['Tháng / nguồn', 'Feature', 'n cohort / G0', 'PSI', 'SMD có dấu', 'Trạng thái']}>
                  {batchResult.data.feature_drift_by_month.map((row) => <tr key={`${row.placed_month}-${row.input_kind}-${row.feature}`}>
                    <td className="whitespace-nowrap px-4 py-3">{row.placed_month} · {commerceInputKindLabel(row.input_kind)}</td>
                    <td className="whitespace-nowrap px-4 py-3">{row.feature}</td>
                    <td className="px-4 py-3 tabular-nums">{row.n_cohort ?? '—'} / {row.n_reference?.toLocaleString('vi-VN') ?? '—'}</td>
                    <td className="px-4 py-3 tabular-nums">{row.psi == null ? '—' : row.psi.toFixed(4)}</td>
                    <td className="px-4 py-3 tabular-nums">
                      {row.smd != null ? row.smd.toFixed(3) : row.smd_status === 'NOT_APPLICABLE' ? 'N/A' : '—'}
                    </td>
                    <td className="px-4 py-3" title={row.eligibility_reason}>
                      {commerceDriftStatusLabels[row.metric_status] ?? row.metric_status}
                    </td>
                  </tr>)}
                </AdminTable>
                <Alert tone="info">PSI dùng bin G0 cố định và hiệu chỉnh 0,5; SMD là chênh lệch trung bình đã chuẩn hóa. Các giá trị chỉ mô tả khác biệt phân phối, không chứng minh chất lượng dự báo.</Alert>
              </>}
              {batchResult.data.score_operations_by_month.length > 0 && <AdminTable title="Độ phủ assessment và độ trễ từ lúc đặt hàng"
                fields={['Tháng / nguồn', 'Đã đặt', 'Đã assessment', 'Có điểm', 'Unavailable', 'Mẫu latency', 'Trung bình (giây)', 'P50', 'P90']}>
                {batchResult.data.score_operations_by_month.map((row) => <tr key={`${row.placed_month}-${row.input_kind}`}>
                  <td className="whitespace-nowrap px-4 py-3">{row.placed_month} · {commerceInputKindLabel(row.input_kind)}</td>
                  <td className="px-4 py-3 tabular-nums">{row.placed_orders ?? '—'}</td>
                  <td className="px-4 py-3 tabular-nums">{row.assessed_orders ?? '—'}</td>
                  <td className="px-4 py-3 tabular-nums">{row.scored_orders ?? '—'}</td>
                  <td className="px-4 py-3 tabular-nums">{row.unavailable_orders ?? '—'}</td>
                  <td className="px-4 py-3 tabular-nums">{row.latency_observed_orders ?? '—'}</td>
                  <td className="px-4 py-3 tabular-nums">{row.mean_order_to_assessment_seconds == null ? '—' : row.mean_order_to_assessment_seconds.toFixed(2)}</td>
                  <td className="px-4 py-3 tabular-nums">{row.median_order_to_assessment_seconds == null ? '—' : row.median_order_to_assessment_seconds.toFixed(2)}</td>
                  <td className="px-4 py-3 tabular-nums">{row.p90_order_to_assessment_seconds == null ? '—' : row.p90_order_to_assessment_seconds.toFixed(2)}</td>
                </tr>)}
              </AdminTable>}
              {batchResult.data.monthly_kpis.length > 0 && <AdminTable title="Chỉ số Commerce theo tháng từ R"
                fields={['Tháng', 'Nguồn', 'Chỉ số', 'Tử số / mẫu số', 'Tỷ lệ']}>
                {batchResult.data.monthly_kpis.map((row) => <tr key={`${row.period}-${row.input_kind}-${row.metric}`}>
                  <td className="whitespace-nowrap px-4 py-3">{row.period}</td>
                  <td className="px-4 py-3">{commerceInputKindLabel(row.input_kind)}</td>
                  <td className="whitespace-nowrap px-4 py-3">{commerceBatchKpiLabels[row.metric] ?? row.metric}</td>
                  <td className="whitespace-nowrap px-4 py-3 tabular-nums">{row.numerator ?? '—'} / {row.denominator ?? '—'}</td>
                  <td className="px-4 py-3 tabular-nums">{row.rate == null ? '—' : `${(row.rate * 100).toFixed(1)}%`}</td>
                </tr>)}
              </AdminTable>}
              {batchResult.data.review_delay_by_month.length > 0 && <AdminTable title="Thời gian từ giao hàng đến review theo tháng"
                fields={['Tháng / nguồn', 'Review hợp lệ', 'Có review trong H', 'Trung bình (ngày)', 'Trung vị', 'P90']}>
                {batchResult.data.review_delay_by_month.map((row) => <tr key={`${row.placed_month}-${row.input_kind}`}>
                  <td className="whitespace-nowrap px-4 py-3">{row.placed_month} · {commerceInputKindLabel(row.input_kind)}</td>
                  <td className="px-4 py-3 tabular-nums">{row.valid_review_delay_orders ?? '—'}</td>
                  <td className="px-4 py-3 tabular-nums">{row.reviews_within_horizon ?? '—'}</td>
                  <td className="px-4 py-3 tabular-nums">{row.mean_review_delay_days == null ? '—' : row.mean_review_delay_days.toFixed(2)}</td>
                  <td className="px-4 py-3 tabular-nums">{row.median_review_delay_days == null ? '—' : row.median_review_delay_days.toFixed(2)}</td>
                  <td className="px-4 py-3 tabular-nums">{row.p90_review_delay_days == null ? '—' : row.p90_review_delay_days.toFixed(2)}</td>
                </tr>)}
              </AdminTable>}
              <Alert tone="info">
                Tình trạng chất lượng online: chưa đánh giá. Bảng trên là thống kê mô tả từ batch; không phải AP/Brier hay bằng chứng mô hình hiệu quả.
                {batchResult.data.risk_coverage?.evidence_counts && Object.entries(batchResult.data.risk_coverage.evidence_counts).length > 0 &&
                  <> Bằng chứng điểm: {Object.entries(batchResult.data.risk_coverage.evidence_counts).map(([key, count]) => `${key} ${count}`).join(', ')}.</>}
              </Alert>
            </>}
    </section>
  </section>
}
