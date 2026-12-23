import { useQuery } from '@tanstack/react-query'
import {
  ArrowRight,
  Download,
  FolderTree,
  Search,
  Star,
  Store,
  TicketPercent,
} from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { commerceApi } from '../api/commerce'
import { CommerceError, LoadingList, PageControls } from '../components/CommerceList'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { Input } from '../components/ui/Input'
import { usePagination } from '../hooks/usePagination'

function downloadCsv(
  filename: string,
  headers: string[],
  rows: Array<Array<string | number | boolean>>,
) {
  const escapeCell = (val: string | number | boolean) => {
    const str = String(val ?? '')
    return /[",\n]/.test(str) ? `"${str.replace(/"/g, '""')}"` : str
  }
  const csv = [
    headers.map(escapeCell).join(','),
    ...rows.map((r) => r.map(escapeCell).join(',')),
  ].join('\n')
  const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

export function CategoriesAdminPage() {
  const [query, setQuery] = useState('')
  const categories = useQuery({
    queryKey: ['commerce-catalog-categories'],
    queryFn: commerceApi.categories,
    staleTime: 5 * 60_000,
  })

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return (categories.data ?? []).filter(
      (c) => !q || c.name.toLowerCase().includes(q) || c.category_id.toLowerCase().includes(q),
    )
  }, [categories.data, query])

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <nav aria-label="Breadcrumb" className="text-xs text-[var(--text-muted)]">
            Quản trị / <span className="font-semibold text-[var(--text-primary)]">Danh mục ngành hàng</span>
          </nav>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <h1 className="m-0 text-2xl font-bold tracking-tight">Danh mục ngành hàng</h1>
            {categories.data ? (
              <Badge tone="neutral">{categories.data.length} danh mục</Badge>
            ) : null}
          </div>
          <p className="m-0 mt-1 text-sm text-[var(--text-muted)]">
            Dữ liệu trực tiếp từ Catalog Service — bấm vào từng danh mục để lọc nhanh listing tương ứng.
          </p>
        </div>

        <div className="relative w-full sm:w-72">
          <Search
            aria-hidden="true"
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]"
          />
          <Input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Tìm tên hoặc mã danh mục…"
            className="pl-9"
          />
        </div>
      </div>

      {categories.isPending ? (
        <LoadingList />
      ) : categories.isError ? (
        <CommerceError error={categories.error} retry={() => categories.refetch()} />
      ) : filtered.length === 0 ? (
        <Card className="p-8 text-center text-sm text-[var(--text-muted)]">
          Không tìm thấy danh mục phù hợp.
        </Card>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
          {filtered.map((cat) => (
            <Card key={cat.category_id} className="p-4 flex items-center justify-between gap-3">
              <div className="flex items-center gap-3 min-w-0">
                <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[var(--warm-surface)] border border-[var(--border-color)] text-[var(--accent)]">
                  <FolderTree className="h-4 w-4" aria-hidden="true" />
                </span>
                <div className="min-w-0">
                  <div className="font-semibold text-sm truncate" title={cat.name}>
                    {cat.name}
                  </div>
                  <div className="font-mono text-[11px] text-[var(--text-muted)] truncate">
                    {cat.category_id}
                  </div>
                </div>
              </div>
              <Link
                to={`/catalog?category_id=${encodeURIComponent(cat.category_id)}`}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs font-semibold text-[var(--accent)] no-underline hover:bg-[var(--bg-subtle)] shrink-0"
              >
                <span>Xem SKU</span>
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </Card>
          ))}
        </div>
      )}
    </section>
  )
}

export function SellersAdminPage() {
  const [query, setQuery] = useState('')
  const [stateFilter, setStateFilter] = useState('')
  const pagination = usePagination(JSON.stringify([query.trim().toLowerCase(), stateFilter]))
  const { page, limit } = pagination
  const options = useQuery({
    queryKey: ['commerce-admin-product-options'],
    queryFn: commerceApi.adminProductOptions,
    staleTime: 5 * 60_000,
  })

  const sellers = options.data?.sellers ?? []
  const states = useMemo(
    () => Array.from(new Set(sellers.map((s) => s.state))).sort(),
    [sellers],
  )
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return sellers.filter(
      (s) =>
        (!stateFilter || s.state === stateFilter) &&
        (!q || s.seller_id.toLowerCase().includes(q) || s.state.toLowerCase().includes(q)),
    )
  }, [sellers, stateFilter, query])
  const pageSellers = filtered.slice((page - 1) * limit, page * limit)
  const firstRow = filtered.length === 0 ? 0 : (page - 1) * limit + 1
  const lastRow = Math.min(page * limit, filtered.length)

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <nav aria-label="Breadcrumb" className="text-xs text-[var(--text-muted)]">
            Quản trị / <span className="font-semibold text-[var(--text-primary)]">Nhà bán (Sellers)</span>
          </nav>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <h1 className="m-0 text-2xl font-bold tracking-tight">Nhà bán (Sellers)</h1>
            {options.data ? <Badge tone="neutral">{sellers.length} nhà bán mẫu</Badge> : null}
          </div>
          <p className="m-0 mt-1 text-sm text-[var(--text-muted)]">
            Danh bạ nhà bán lấy từ Catalog Options API để lọc nhanh hoặc xuất CSV.
          </p>
        </div>

        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={filtered.length === 0}
          onClick={() =>
            downloadCsv(
              'olist-sellers.csv',
              ['seller_id', 'state'],
              filtered.map((s) => [s.seller_id, s.state]),
            )
          }
        >
          <Download className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Xuất CSV</span>
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-2.5">
        <div className="relative flex-1 min-w-[220px] max-w-md">
          <Search
            aria-hidden="true"
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]"
          />
          <Input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Tìm mã seller…"
            className="pl-9"
          />
        </div>
        <select
          className="sh-input w-auto"
          value={stateFilter}
          onChange={(e) => setStateFilter(e.target.value)}
          aria-label="Lọc theo bang"
        >
          <option value="">Tất cả bang</option>
          {states.map((st) => (
            <option key={st} value={st}>
              {st}
            </option>
          ))}
        </select>
      </div>

      {options.isPending ? (
        <LoadingList />
      ) : options.isError ? (
        <CommerceError error={options.error} retry={() => options.refetch()} />
      ) : (
        <Card className="overflow-hidden">
          <div className="catalog-table-wrap">
            <table className="catalog-grid-table">
              <thead>
                <tr>
                  <th scope="col" className="pl-4">Nhà bán (seller_id)</th>
                  <th scope="col">Bang</th>
                  <th scope="col" className="text-right pr-4">Tra cứu nhanh</th>
                </tr>
              </thead>
              <tbody>
                {pageSellers.map((s) => (
                  <tr key={s.seller_id}>
                    <td className="pl-4">
                      <div className="flex items-center gap-2.5">
                        <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[var(--bg-subtle)] text-[var(--accent)]">
                          <Store className="h-4 w-4" aria-hidden="true" />
                        </span>
                        <span className="font-mono text-xs">{s.seller_id}</span>
                      </div>
                    </td>
                    <td data-label="Bang">
                      <Badge tone="neutral">{s.state}</Badge>
                    </td>
                    <td className="pr-4 text-right">
                      <Link
                        to={`/catalog?q=${encodeURIComponent(s.seller_id)}`}
                        className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-color)] px-2.5 py-1 text-xs font-semibold text-[var(--accent)] no-underline hover:bg-[var(--bg-subtle)]"
                      >
                        <span>Xem listing</span>
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {filtered.length > 0 ? (
            <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-color)] px-4 py-3">
              <p className="m-0 text-xs text-[var(--text-muted)]">
                Đang hiển thị {firstRow.toLocaleString('vi-VN')}–{lastRow.toLocaleString('vi-VN')} trên {filtered.length.toLocaleString('vi-VN')} nhà bán
              </p>
              <PageControls pagination={pagination} total={filtered.length} />
            </footer>
          ) : null}
        </Card>
      )}
    </section>
  )
}

export function ReportsAdminPage() {
  const [statusMsg, setStatusMsg] = useState<string | null>(null)
  const [exporting, setExporting] = useState<string | null>(null)

  const runExport = async (kind: 'catalog' | 'orders' | 'customers') => {
    setExporting(kind)
    setStatusMsg(null)
    try {
      if (kind === 'catalog') {
        const res = await commerceApi.adminProducts(1, 100)
        downloadCsv(
          'olist-catalog-top100.csv',
          ['sku', 'product_id', 'name', 'category_name', 'seller_id', 'seller_state', 'price_minor', 'on_hand', 'reserved', 'available', 'visible'],
          res.items.map((x) => [x.sku, x.product_id, x.name, x.category_name, x.seller_id, x.seller_state, x.price_minor, x.on_hand, x.reserved, x.available, x.visible]),
        )
        setStatusMsg(`Đã xuất ${res.items.length} listing đầu tiên ra CSV.`)
      } else if (kind === 'orders') {
        const res = await commerceApi.adminOrders(1, 100)
        downloadCsv(
          'olist-commerce-orders-top100.csv',
          ['order_id', 'status', 'total_minor', 'created_at'],
          res.items.map((x) => [x.order_id, x.status, x.total_minor, x.created_at]),
        )
        setStatusMsg(`Đã xuất ${res.items.length} đơn hàng gần nhất ra CSV.`)
      } else {
        const res = await commerceApi.customers(1, 100)
        downloadCsv(
          'olist-customers-top100.csv',
          ['customer_id', 'name', 'email', 'account_status', 'roles'],
          res.items.map((x) => [x.customer_id, x.name, x.email, x.account_status, x.roles.join('|')]),
        )
        setStatusMsg(`Đã xuất ${res.items.length} khách hàng ra CSV.`)
      }
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : 'Xuất báo cáo thất bại.')
    } finally {
      setExporting(null)
    }
  }

  return (
    <section className="space-y-4">
      <div>
        <nav aria-label="Breadcrumb" className="text-xs text-[var(--text-muted)]">
          Quản trị / <span className="font-semibold text-[var(--text-primary)]">Báo cáo &amp; Xuất file</span>
        </nav>
        <h1 className="m-0 mt-1 text-2xl font-bold tracking-tight">Báo cáo &amp; Xuất file CSV</h1>
        <p className="m-0 mt-1 text-sm text-[var(--text-muted)]">
          Tải nhanh bản chụp dữ liệu vận hành hiện tại từ Catalog, Order và Customer API.
        </p>
      </div>

      {statusMsg ? (
        <p role="status" className="m-0 rounded-xl border border-[var(--success-border)] bg-[var(--success-bg)] px-4 py-2.5 text-xs font-semibold text-[var(--success)]">
          {statusMsg}
        </p>
      ) : null}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {[
          { key: 'catalog' as const, title: 'Danh mục & Tồn kho', desc: 'Xuất 100 listing đầu tiên kèm giá cent BRL, kho, giữ chỗ và trạng thái.' },
          { key: 'orders' as const, title: 'Đơn hàng Commerce', desc: 'Xuất 100 đơn hàng gần nhất gồm mã đơn, trạng thái và tổng tiền BRL.' },
          { key: 'customers' as const, title: 'Tài khoản & Phân quyền', desc: 'Xuất danh sách tài khoản, trạng thái khóa/hoạt động và role.' },
        ].map((card) => (
          <Card key={card.key} className="p-5 flex flex-col justify-between gap-4">
            <div className="space-y-1.5">
              <h2 className="m-0 text-base font-bold">{card.title}</h2>
              <p className="m-0 text-xs text-[var(--text-muted)] leading-relaxed">{card.desc}</p>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              isLoading={exporting === card.key}
              onClick={() => runExport(card.key)}
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Tải CSV</span>
            </Button>
          </Card>
        ))}
      </div>
    </section>
  )
}

export function PromotionsRoadmapPage() {
  return (
    <section className="space-y-4">
      <Card className="p-6 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <TicketPercent className="h-5 w-5 text-[var(--accent)]" aria-hidden="true" />
          <h1 className="m-0 text-xl font-bold">Khuyến mãi &amp; Voucher</h1>
          <Badge tone="warning">Lộ trình mở rộng</Badge>
        </div>
        <p className="m-0 text-sm text-[var(--text-muted)] max-w-2xl">
          Module này đã được gắn sẵn vị trí trên thanh điều hướng Seller Center (có thể bật/tắt trong <strong>Quản lý module</strong>). Hiện chưa có microservice Voucher/Promotion phía backend nên chưa hiển thị dữ liệu giả.
        </p>
        <div className="pt-1">
          <Link to="/catalog" className="sh-btn sh-btn-outline text-xs no-underline">
            ← Quay lại Sản phẩm &amp; tồn kho
          </Link>
        </div>
      </Card>
    </section>
  )
}

export function ReviewsRoadmapPage() {
  return (
    <section className="space-y-4">
      <Card className="p-6 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <Star className="h-5 w-5 text-[var(--accent)]" aria-hidden="true" />
          <h1 className="m-0 text-xl font-bold">Đánh giá &amp; Khiếu nại</h1>
          <Badge tone="warning">Lộ trình mở rộng</Badge>
        </div>
        <p className="m-0 text-sm text-[var(--text-muted)] max-w-2xl">
          Module tổng hợp đánh giá 1–5 sao và khiếu nại sau giao hiện chưa có API danh sách quản trị riêng. Bạn có thể xem rủi ro đánh giá 1–2 sao theo từng đơn tại mục <strong>Rủi ro đơn Commerce</strong>.
        </p>
        <div className="flex flex-wrap gap-2 pt-1">
          <Link to="/commerce-risk" className="sh-btn sh-btn-primary text-xs no-underline">
            Xem Rủi ro đơn Commerce
          </Link>
          <Link to="/catalog" className="sh-btn sh-btn-outline text-xs no-underline">
            ← Quay lại Sản phẩm &amp; tồn kho
          </Link>
        </div>
      </Card>
    </section>
  )
}
