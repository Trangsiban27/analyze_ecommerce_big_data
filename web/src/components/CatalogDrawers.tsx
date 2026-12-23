import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { ApiRequestError } from '../api/client'
import {
  commerceApi,
  type AdminListing,
  type CommerceCatalogAudit,
} from '../api/commerce'
import { CommerceError, LoadingList } from './CommerceList'
import { formatBRLMinor, formatDateTime } from '../lib/format'
import { Badge } from './ui/Badge'
import { Button } from './ui/Button'
import { Input } from './ui/Input'

export type DrawerTab = 'price' | 'stock' | 'audit'

function summarizeCatalogAudit(entry: CommerceCatalogAudit): string {
  if (entry.action === 'catalog.product_created') {
    const details = [
      entry.name,
      entry.price_minor != null ? `Giá ${formatBRLMinor(entry.price_minor)}` : null,
      entry.on_hand != null ? `Tồn đầu ${entry.on_hand}` : null,
      entry.price_version != null ? `v${entry.price_version}` : null,
    ]
      .filter(Boolean)
      .join(' · ')
    return `Tạo sản phẩm${details ? ` · ${details}` : ''}`
  }
  if (entry.action === 'catalog.product_renamed') {
    return `Đổi tên: ${entry.previous_name ?? '—'} → ${entry.name ?? '—'}`
  }
  const changes: string[] = []
  if (entry.previous_price_minor != null && entry.price_minor != null) {
    changes.push(`Giá ${formatBRLMinor(entry.previous_price_minor)} → ${formatBRLMinor(entry.price_minor)}`)
  }
  if (entry.previous_visible != null && entry.visible != null) {
    changes.push(`Hiển thị ${entry.previous_visible ? 'bật' : 'tắt'} → ${entry.visible ? 'bật' : 'tắt'}`)
  }
  if (entry.previous_price_version != null && entry.price_version != null) {
    changes.push(`v${entry.previous_price_version} → v${entry.price_version}`)
  }
  return `Cập nhật offer${changes.length ? ` · ${changes.join(' · ')}` : ''}`
}

export function CatalogEditDrawer({
  item,
  initialTab,
  onClose,
  onSaved,
}: {
  item: AdminListing | null
  initialTab: DrawerTab
  onClose: () => void
  onSaved: (message: string) => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const [activeTab, setActiveTab] = useState<DrawerTab>(initialTab)

  const [name, setName] = useState(item?.name ?? '')
  const [priceBrl, setPriceBrl] = useState(item ? (item.price_minor / 100).toFixed(2) : '')
  const [visible, setVisible] = useState(item?.visible ?? true)
  const [priceReason, setPriceReason] = useState('')

  const [delta, setDelta] = useState(item && item.reserved < item.on_hand ? 1 : 0)
  const [stockReason, setStockReason] = useState('')

  const client = useQueryClient()

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (item && !dlg.open) dlg.showModal()
    if (!item && dlg.open) dlg.close()
  }, [item])

  const productAudit = useQuery({
    queryKey: ['commerce-product-audit', item?.product_id],
    queryFn: () => commerceApi.adminProductAudit(item!.product_id),
    enabled: Boolean(item) && activeTab === 'audit',
  })

  const inventoryAudit = useQuery({
    queryKey: ['commerce-inventory-audit', item?.sku],
    queryFn: () => commerceApi.inventoryAudit(item!.sku),
    enabled: Boolean(item) && activeTab === 'audit',
  })

  const refreshAll = async (sku: string, productId: string) => {
    await Promise.all([
      client.invalidateQueries({ queryKey: ['commerce-products'] }),
      client.invalidateQueries({ queryKey: ['commerce-catalog-kpi'] }),
      client.invalidateQueries({ queryKey: ['commerce-product-audit', productId] }),
      client.invalidateQueries({ queryKey: ['commerce-inventory-audit', sku] }),
    ])
  }

  const saveOfferAndName = useMutation({
    mutationFn: async () => {
      if (!item) throw new Error('Chưa chọn listing')
      const trimmedName = name.trim()
      const trimmedReason = priceReason.trim()
      const nextMinor = Math.round(Number(priceBrl) * 100)
      const nameChanged = trimmedName !== item.name
      const offerChanged = nextMinor !== item.price_minor || visible !== item.visible

      if (!nameChanged && !offerChanged) {
        return { changed: false }
      }
      if (trimmedReason.length < 8) {
        throw new Error('Vui lòng nhập lý do thay đổi (tối thiểu 8 ký tự).')
      }
      if (nameChanged) {
        await commerceApi.renameAdminProduct(item.product_id, {
          expected_name: item.name,
          name: trimmedName,
          reason: trimmedReason,
        })
      }
      if (offerChanged) {
        await commerceApi.updateAdminOffer(item.sku, {
          expected_price_version: item.price_version,
          price_minor: nextMinor,
          visible,
          reason: trimmedReason,
        })
      }
      return { changed: true }
    },
    onSuccess: async (res) => {
      if (!item) return
      if (!res.changed) {
        onSaved('Không có thay đổi nào cần lưu.')
        onClose()
        return
      }
      await refreshAll(item.sku, item.product_id)
      onSaved(`Đã cập nhật thông tin & giá cho "${name.trim()}"`)
      onClose()
    },
    onError: (err) => {
      if (err instanceof ApiRequestError && err.status === 409) {
        void client.invalidateQueries({ queryKey: ['commerce-products'] })
      }
    },
  })

  const saveStock = useMutation({
    mutationFn: async () => {
      if (!item) throw new Error('Chưa chọn listing')
      const trimmedReason = stockReason.trim()
      if (delta === 0) throw new Error('Số lượng điều chỉnh phải khác 0.')
      if (trimmedReason.length < 8) {
        throw new Error('Vui lòng nhập lý do điều chỉnh kho (tối thiểu 8 ký tự).')
      }
      return commerceApi.adjustInventory(item.sku, {
        expected_on_hand: item.on_hand,
        delta,
        reason: trimmedReason,
      })
    },
    onSuccess: async (res) => {
      if (!item) return
      await refreshAll(item.sku, item.product_id)
      onSaved(`Đã điều chỉnh tồn kho ${item.sku.slice(0, 8)}… → ${res.available} khả dụng`)
      onClose()
    },
    onError: (err) => {
      if (err instanceof ApiRequestError && err.status === 409) {
        void client.invalidateQueries({ queryKey: ['commerce-products'] })
      }
    },
  })

  const minDelta = item ? item.reserved - item.on_hand : 0
  const maxDelta = item ? 1_000_000 - item.on_hand : 0
  const afterAvail = item ? Math.max(0, item.on_hand + delta - item.reserved) : 0
  const isBusy = saveOfferAndName.isPending || saveStock.isPending

  const handlePriceSubmit = (e: FormEvent) => {
    e.preventDefault()
    saveOfferAndName.mutate()
  }

  const handleStockSubmit = (e: FormEvent) => {
    e.preventDefault()
    saveStock.mutate()
  }

  return (
    <dialog
      ref={dialogRef}
      className="sc-drawer"
      aria-labelledby={titleId}
      onClose={onClose}
      onClick={(e) => {
        if (e.target === dialogRef.current) onClose()
      }}
    >
      {item ? (
        <>
          <div className="flex items-start justify-between gap-3 border-b border-[var(--border-color)] p-4">
            <div className="min-w-0">
              <div className="font-mono text-[11px] text-[var(--text-muted)] truncate">
                SKU: {item.sku}
              </div>
              <h2 id={titleId} className="m-0 mt-0.5 text-base font-bold truncate">
                {item.name}
              </h2>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Đóng bảng chỉnh sửa"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] cursor-pointer"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          <div
            role="tablist"
            aria-label="Chi tiết chỉnh sửa"
            className="sc-status-tablist border-b border-[var(--border-color)] bg-[var(--bg-subtle)]/50"
          >
            {(
              [
                ['price', 'Giá & Hiển thị'],
                ['stock', 'Điều chỉnh tồn'],
                ['audit', 'Lịch sử Audit'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                className="sc-status-tab"
                aria-selected={activeTab === key}
                onClick={() => setActiveTab(key)}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {activeTab === 'price' && (
              <form id="drawer-offer-form" onSubmit={handlePriceSubmit} className="space-y-4">
                <label className="grid gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
                  <span>Tên sản phẩm</span>
                  <Input
                    value={name}
                    maxLength={120}
                    required
                    onChange={(e) => setName(e.target.value)}
                  />
                </label>

                <div className="grid grid-cols-2 gap-3">
                  <label className="grid gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
                    <span>Giá bán (BRL)</span>
                    <Input
                      type="number"
                      step="0.01"
                      min="0.01"
                      max="1000000000"
                      required
                      value={priceBrl}
                      onChange={(e) => setPriceBrl(e.target.value)}
                      className="tabular-nums"
                    />
                  </label>

                  <div className="grid gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
                    <span>Phiên bản giá</span>
                    <div className="flex min-block-size-[2.875rem] items-center rounded-[0.625rem] border border-[var(--border-color)] bg-[var(--bg-subtle)] px-3 text-xs font-mono text-[var(--text-muted)]">
                      v{item.price_version} · {item.seller_state}
                    </div>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-3 rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)]/50 p-3">
                  <div>
                    <div className="text-xs font-bold text-[var(--text-primary)]">
                      Hiển thị trên cửa hàng (/shop/)
                    </div>
                    <div className="text-xs text-[var(--text-muted)]">
                      Tắt để tạm ẩn khỏi danh mục công khai (giữ nguyên đơn cũ).
                    </div>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={visible}
                    aria-label="Bật hoặc tắt hiển thị listing"
                    className="sc-switch"
                    onClick={() => setVisible((v) => !v)}
                  />
                </div>

                <label className="grid gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
                  <span>
                    Lý do thay đổi <span className="text-[var(--error)]">*</span>
                  </span>
                  <Input
                    value={priceReason}
                    minLength={8}
                    maxLength={500}
                    placeholder="Tối thiểu 8 ký tự (VD: Cập nhật giá khuyến mãi)"
                    required
                    onChange={(e) => setPriceReason(e.target.value)}
                  />
                </label>

                {saveOfferAndName.isError && (
                  <CommerceError error={saveOfferAndName.error} />
                )}
              </form>
            )}

            {activeTab === 'stock' && (
              <form id="drawer-stock-form" onSubmit={handleStockSubmit} className="space-y-4">
                <div className="grid grid-cols-3 gap-2.5 text-center">
                  <div className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 p-3">
                    <div className="text-[11px] font-semibold text-[var(--text-muted)]">
                      Tồn thực tế
                    </div>
                    <div className="mt-1 text-xl font-extrabold tabular-nums">
                      {item.on_hand}
                    </div>
                  </div>
                  <div className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)]/60 p-3">
                    <div className="text-[11px] font-semibold text-[var(--text-muted)]">
                      Đang giữ
                    </div>
                    <div className="mt-1 text-xl font-extrabold tabular-nums">
                      {item.reserved}
                    </div>
                  </div>
                  <div className="rounded-xl border border-[var(--success-border)] bg-[var(--success-bg)] p-3">
                    <div className="text-[11px] font-semibold text-[var(--success)]">
                      Khả dụng
                    </div>
                    <div className="mt-1 text-xl font-extrabold tabular-nums text-[var(--success)]">
                      {item.available}
                    </div>
                  </div>
                </div>

                <div className="space-y-2">
                  <span className="block text-xs font-semibold text-[var(--text-primary)]">
                    Điều chỉnh số lượng (+/-)
                  </span>
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setDelta((d) => Math.max(minDelta, d - 5))}
                    >
                      −5
                    </Button>
                    <Input
                      type="number"
                      step={1}
                      min={minDelta}
                      max={maxDelta}
                      value={delta}
                      onChange={(e) => setDelta(Number(e.target.value || 0))}
                      className="flex-1 text-center font-bold tabular-nums"
                      aria-label="Số lượng điều chỉnh"
                    />
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setDelta((d) => Math.min(maxDelta, d + 10))}
                    >
                      +10
                    </Button>
                  </div>
                  <div className="text-xs text-[var(--text-muted)]">
                    Sau điều chỉnh:{' '}
                    <strong className="text-[var(--text-primary)] tabular-nums">
                      {afterAvail} khả dụng
                    </strong>{' '}
                    (biên độ hợp lệ: {minDelta} đến +{maxDelta}).
                  </div>
                </div>

                <label className="grid gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
                  <span>
                    Lý do điều chỉnh kho <span className="text-[var(--error)]">*</span>
                  </span>
                  <Input
                    value={stockReason}
                    minLength={8}
                    maxLength={500}
                    placeholder="VD: Nhập thêm hàng từ nhà cung cấp"
                    required
                    onChange={(e) => setStockReason(e.target.value)}
                  />
                </label>

                {saveStock.isError && <CommerceError error={saveStock.error} />}
              </form>
            )}

            {activeTab === 'audit' && (
              <div className="space-y-4">
                <div className="space-y-2">
                  <h3 className="m-0 text-xs font-bold uppercase tracking-wider text-[var(--text-muted)]">
                    Thay đổi sản phẩm &amp; giá
                  </h3>
                  {productAudit.isPending ? (
                    <LoadingList />
                  ) : productAudit.isError ? (
                    <CommerceError
                      error={productAudit.error}
                      retry={() => productAudit.refetch()}
                    />
                  ) : productAudit.data.length === 0 ? (
                    <p className="m-0 rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)]/40 p-3 text-xs text-[var(--text-muted)]">
                      Chưa có sự kiện tạo hoặc sửa sản phẩm.
                    </p>
                  ) : (
                    <ol className="m-0 list-none space-y-2 p-0">
                      {productAudit.data.map((entry) => (
                        <li
                          key={entry.audit_id}
                          className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)]/40 p-3 text-xs space-y-1"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <Badge tone="accent" className="px-1.5 py-0 text-[10px]">
                              {entry.actor_role}
                            </Badge>
                            <span className="font-mono text-[11px] text-[var(--text-muted)]">
                              {formatDateTime(entry.occurred_at)}
                            </span>
                          </div>
                          <p className="m-0 font-semibold text-[var(--text-primary)]">
                            {summarizeCatalogAudit(entry)}
                          </p>
                          {entry.reason ? (
                            <p className="m-0 text-[var(--text-muted)]">Lý do: {entry.reason}</p>
                          ) : null}
                          <p className="m-0 break-all font-mono text-[10px] text-[var(--text-muted)]">
                            Trace {entry.correlation_id}
                          </p>
                        </li>
                      ))}
                    </ol>
                  )}
                </div>

                <div className="space-y-2 border-t border-[var(--border-color)] pt-3">
                  <h3 className="m-0 text-xs font-bold uppercase tracking-wider text-[var(--text-muted)]">
                    Nhật ký điều chỉnh tồn kho
                  </h3>
                  {inventoryAudit.isPending ? (
                    <LoadingList />
                  ) : inventoryAudit.isError ? (
                    <CommerceError
                      error={inventoryAudit.error}
                      retry={() => inventoryAudit.refetch()}
                    />
                  ) : inventoryAudit.data.length === 0 ? (
                    <p className="m-0 rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)]/40 p-3 text-xs text-[var(--text-muted)]">
                      Chưa có lần điều chỉnh tồn kho nào.
                    </p>
                  ) : (
                    <ol className="m-0 list-none space-y-2 p-0">
                      {inventoryAudit.data.map((entry) => (
                        <li
                          key={entry.audit_id}
                          className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)]/40 p-3 text-xs space-y-1"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-bold tabular-nums">
                              {entry.previous_on_hand} → {entry.on_hand} ({entry.delta > 0 ? '+' : ''}
                              {entry.delta})
                            </span>
                            <span className="font-mono text-[11px] text-[var(--text-muted)]">
                              {formatDateTime(entry.occurred_at)}
                            </span>
                          </div>
                          <p className="m-0 text-[var(--text-muted)]">{entry.reason}</p>
                          <p className="m-0 break-all font-mono text-[10px] text-[var(--text-muted)]">
                            Trace {entry.correlation_id}
                          </p>
                        </li>
                      ))}
                    </ol>
                  )}
                </div>
              </div>
            )}
          </div>

          <div className="flex items-center justify-end gap-2 border-t border-[var(--border-color)] bg-[var(--bg-subtle)]/40 p-4">
            <Button type="button" variant="outline" size="sm" onClick={onClose}>
              {activeTab === 'audit' ? 'Đóng' : 'Hủy'}
            </Button>
            {activeTab === 'price' && (
              <Button
                type="submit"
                form="drawer-offer-form"
                variant="default"
                size="sm"
                isLoading={isBusy}
              >
                Lưu thay đổi
              </Button>
            )}
            {activeTab === 'stock' && (
              <Button
                type="submit"
                form="drawer-stock-form"
                variant="default"
                size="sm"
                isLoading={isBusy}
              >
                Lưu tồn kho
              </Button>
            )}
          </div>
        </>
      ) : null}
    </dialog>
  )
}

export function CreateProductModal({
  open,
  onClose,
  onCreated,
}: {
  open: boolean
  onClose: () => void
  onCreated: (sku: string) => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const client = useQueryClient()

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (open && !dlg.open) dlg.showModal()
    if (!open && dlg.open) dlg.close()
  }, [open])

  const options = useQuery({
    queryKey: ['commerce-admin-product-options'],
    queryFn: commerceApi.adminProductOptions,
    enabled: open,
    staleTime: 5 * 60_000,
  })

  const create = useMutation({
    mutationFn: commerceApi.createAdminProduct,
    onSuccess: async (res) => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ['commerce-products'] }),
        client.invalidateQueries({ queryKey: ['commerce-catalog-kpi'] }),
        client.invalidateQueries({ queryKey: ['commerce-admin-product-options'] }),
      ])
      onCreated(res.sku)
      onClose()
    },
  })

  return (
    <dialog
      ref={dialogRef}
      className="sc-modal"
      aria-labelledby={titleId}
      onClose={onClose}
      onClick={(e) => {
        if (e.target === dialogRef.current) onClose()
      }}
    >
      <div className="flex items-center justify-between border-b border-[var(--border-color)] px-5 py-3.5">
        <div>
          <h2 id={titleId} className="m-0 text-base font-bold">
            Tạo sản phẩm &amp; SKU mới
          </h2>
          <p className="m-0 mt-0.5 text-xs text-[var(--text-muted)]">
            Thay đổi listing và tồn ban đầu sẽ được ghi Audit log đầy đủ.
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Đóng"
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] cursor-pointer"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <div className="p-5">
        {options.isPending ? (
          <LoadingList />
        ) : options.isError ? (
          <CommerceError error={options.error} retry={() => options.refetch()} />
        ) : (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              const values = new FormData(e.currentTarget)
              create.mutate({
                name: String(values.get('name') ?? '').trim(),
                category_id: String(values.get('category_id') ?? ''),
                seller_id: String(values.get('seller_id') ?? ''),
                price_minor: Math.round(Number(values.get('price_brl')) * 100),
                on_hand: Number(values.get('on_hand')),
                reason: String(values.get('reason') ?? '').trim(),
              })
            }}
          >
            <label className="grid gap-1.5 text-xs font-semibold">
              <span>Tên sản phẩm</span>
              <Input name="name" maxLength={120} placeholder="VD: Bàn phím cơ không dây 75%" required />
            </label>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="grid gap-1.5 text-xs font-semibold">
                <span>Danh mục</span>
                <select className="sh-input" name="category_id" required defaultValue="">
                  <option value="" disabled>
                    Chọn danh mục
                  </option>
                  {options.data.categories.map((cat) => (
                    <option key={cat.category_id} value={cat.category_id}>
                      {cat.name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="grid gap-1.5 text-xs font-semibold">
                <span>Người bán</span>
                <select className="sh-input" name="seller_id" required defaultValue="">
                  <option value="" disabled>
                    Chọn nhà bán
                  </option>
                  {options.data.sellers.map((s) => (
                    <option key={s.seller_id} value={s.seller_id}>
                      {s.state} · {s.seller_id.slice(0, 10)}…
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <label className="grid gap-1.5 text-xs font-semibold">
                <span>Giá bán (BRL)</span>
                <Input
                  name="price_brl"
                  type="number"
                  min="0.01"
                  max="1000000000"
                  step="0.01"
                  required
                  className="tabular-nums"
                />
              </label>

              <label className="grid gap-1.5 text-xs font-semibold">
                <span>Tồn ban đầu</span>
                <Input
                  name="on_hand"
                  type="number"
                  min="0"
                  max="1000000"
                  step="1"
                  defaultValue="10"
                  required
                  className="tabular-nums"
                />
              </label>
            </div>

            <label className="grid gap-1.5 text-xs font-semibold">
              <span>Lý do tạo (tối thiểu 8 ký tự)</span>
              <Input
                name="reason"
                minLength={8}
                maxLength={500}
                placeholder="VD: Thêm SKU mới vào danh mục mùa lễ"
                required
              />
            </label>

            {create.isError && <CommerceError error={create.error} />}

            <div className="flex justify-end gap-2 border-t border-[var(--border-color)] pt-3.5">
              <Button type="button" variant="outline" size="sm" onClick={onClose}>
                Hủy
              </Button>
              <Button type="submit" variant="default" size="sm" isLoading={create.isPending}>
                Tạo sản phẩm
              </Button>
            </div>
          </form>
        )}
      </div>
    </dialog>
  )
}

export function BulkCatalogModal({
  mode,
  selectedItems,
  onClose,
  onCompleted,
}: {
  mode: 'hide' | 'show' | 'restock10' | null
  selectedItems: AdminListing[]
  onClose: () => void
  onCompleted: (summary: string) => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const [reason, setReason] = useState('')
  const [errorMsg, setErrorMsg] = useState('')
  const client = useQueryClient()

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (mode && selectedItems.length > 0 && !dlg.open) dlg.showModal()
    if ((!mode || selectedItems.length === 0) && dlg.open) dlg.close()
  }, [mode, selectedItems.length])

  const execute = useMutation({
    mutationFn: async () => {
      const trimmed = reason.trim()
      if (trimmed.length < 8) {
        throw new Error('Vui lòng nhập lý do thao tác hàng loạt (tối thiểu 8 ký tự).')
      }
      const results = await Promise.allSettled(
        selectedItems.map((item) => {
          if (mode === 'restock10') {
            return commerceApi.adjustInventory(item.sku, {
              expected_on_hand: item.on_hand,
              delta: 10,
              reason: trimmed,
            })
          }
          return commerceApi.updateAdminOffer(item.sku, {
            expected_price_version: item.price_version,
            price_minor: item.price_minor,
            visible: mode === 'show',
            reason: trimmed,
          })
        }),
      )
      const ok = results.filter((r) => r.status === 'fulfilled').length
      const failed = results.length - ok
      return { ok, failed }
    },
    onSuccess: async ({ ok, failed }) => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ['commerce-products'] }),
        client.invalidateQueries({ queryKey: ['commerce-catalog-kpi'] }),
      ])
      const actionLabel =
        mode === 'restock10' ? 'cộng +10 tồn kho' : mode === 'show' ? 'mở bán' : 'ẩn'
      onCompleted(
        failed > 0
          ? `Đã ${actionLabel} ${ok} listing (${failed} lỗi xung đột hoặc hết hạn).`
          : `Đã ${actionLabel} thành công ${ok} listing.`,
      )
      onClose()
    },
    onError: (err) => {
      setErrorMsg(err instanceof Error ? err.message : 'Có lỗi xảy ra.')
    },
  })

  const heading =
    mode === 'restock10'
      ? `Cộng +10 tồn kho cho ${selectedItems.length} listing`
      : mode === 'show'
        ? `Mở bán ${selectedItems.length} listing`
        : `Ẩn ${selectedItems.length} listing khỏi cửa hàng`

  return (
    <dialog
      ref={dialogRef}
      className="sc-modal"
      aria-labelledby={titleId}
      onClose={onClose}
      onClick={(e) => {
        if (e.target === dialogRef.current) onClose()
      }}
    >
      <div className="flex items-center justify-between border-b border-[var(--border-color)] px-5 py-3.5">
        <h2 id={titleId} className="m-0 text-base font-bold">
          {heading}
        </h2>
        <button
          type="button"
          onClick={onClose}
          aria-label="Đóng"
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] cursor-pointer"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      <form
        className="space-y-4 p-5"
        onSubmit={(e) => {
          e.preventDefault()
          execute.mutate()
        }}
      >
        <p className="m-0 text-xs text-[var(--text-muted)]">
          Hệ thống sẽ gọi tuần tự cập nhật an toàn từng SKU kèm kiểm tra phiên bản giá/tồn và ghi nhật ký Audit.
        </p>
        <label className="grid gap-1.5 text-xs font-semibold">
          <span>
            Lý do thao tác hàng loạt <span className="text-[var(--error)]">*</span>
          </span>
          <Input
            value={reason}
            minLength={8}
            maxLength={500}
            placeholder="VD: Kiểm kê kho cuối tuần / Tạm ẩn kiểm tra giá"
            required
            onChange={(e) => setReason(e.target.value)}
          />
        </label>
        {errorMsg ? (
          <p role="alert" className="m-0 text-xs font-semibold text-[var(--error)]">
            {errorMsg}
          </p>
        ) : null}
        <div className="flex justify-end gap-2 border-t border-[var(--border-color)] pt-3.5">
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            Hủy
          </Button>
          <Button type="submit" variant="default" size="sm" isLoading={execute.isPending}>
            Xác nhận áp dụng
          </Button>
        </div>
      </form>
    </dialog>
  )
}
