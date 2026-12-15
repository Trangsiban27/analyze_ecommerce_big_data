import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Fragment, useEffect, useState } from 'react'
import { ApiRequestError } from '../api/client'
import { PAGE_SIZES, type usePagination } from '../hooks/usePagination'
import { formatNumber } from '../lib/format'
import { Alert } from './ui/Alert'
import { Button } from './ui/Button'

function visiblePages(page: number, last: number) {
  if (last <= 5) return Array.from({ length: last }, (_, index) => index + 1)

  const start = Math.max(2, Math.min(page - 1, last - 2))
  const end = Math.min(last - 1, Math.max(page + 1, 3))
  return [1, ...Array.from({ length: end - start + 1 }, (_, index) => start + index), last]
}

export function PageControls({ pagination, total }: {
  pagination: ReturnType<typeof usePagination>
  total?: number | null
}) {
  const { scope, page, limit, setPage, setLimit } = pagination
  const [lastResult, setLastResult] = useState({ scope, total })
  if (lastResult.scope !== scope || (total != null && lastResult.total !== total)) {
    setLastResult({ scope, total })
  }

  const rowCount = total ?? (lastResult.scope === scope ? lastResult.total : undefined)
  const pageCount = rowCount == null ? undefined : Math.max(1, Math.ceil(rowCount / limit))
  const pages = pageCount === undefined ? [page] : visiblePages(Math.min(page, pageCount), pageCount)

  useEffect(() => {
    if (pageCount !== undefined && page > pageCount) setPage(pageCount)
  }, [page, pageCount, setPage])

  return (
    <nav aria-label="Phân trang" className="flex flex-wrap items-center justify-between gap-3 text-sm">
      <label className="flex items-center gap-2">
        Dòng mỗi trang
        <select className="sh-input w-auto" value={limit} onChange={(event) => setLimit(Number(event.target.value))}>
          {PAGE_SIZES.map((size) => <option key={size} value={size}>{size}</option>)}
        </select>
      </label>
      <div className="flex flex-wrap items-center gap-1.5">
        <Button type="button" variant="outline" size="sm" className="min-w-9 px-2"
                aria-label="Trang trước" disabled={page <= 1} onClick={() => setPage(page - 1)}>
          <ChevronLeft className="size-4" aria-hidden="true" />
        </Button>
        {pages.map((number, index) => (
          <Fragment key={number}>
            {index > 0 && number - pages[index - 1] > 1 && (
              <span className="px-0.5 text-[var(--text-muted)]" aria-hidden="true">…</span>
            )}
            <Button type="button" variant={number === page ? 'default' : 'outline'} size="sm"
                    className="min-w-9 px-2 tabular-nums" aria-label={`Trang ${formatNumber(number)}`}
                    aria-current={number === page ? 'page' : undefined} onClick={() => setPage(number)}>
              {formatNumber(number)}
            </Button>
          </Fragment>
        ))}
        <Button type="button" variant="outline" size="sm" className="min-w-9 px-2"
                aria-label="Trang tiếp" disabled={pageCount === undefined || page >= pageCount}
                onClick={() => setPage(page + 1)}>
          <ChevronRight className="size-4" aria-hidden="true" />
        </Button>
      </div>
    </nav>
  )
}

export function CommerceError({ error, retry }: { error: unknown; retry?: () => void }) {
  return (
    <Alert title="Không tải được dữ liệu"
      description={error instanceof ApiRequestError ? error.message : 'Vui lòng kiểm tra kết nối và thử lại.'}
      correlationId={error instanceof ApiRequestError ? error.correlationId : undefined}>
      {retry && <Button type="button" variant="outline" size="sm" onClick={retry}>Thử lại</Button>}
    </Alert>
  )
}

export function LoadingList() {
  return <div role="status" className="space-y-3 py-4">
    <span>Đang tải dữ liệu…</span>
    <div aria-hidden="true" className="h-12 rounded bg-[var(--bg-subtle)] motion-safe:animate-pulse" />
    <div aria-hidden="true" className="h-12 rounded bg-[var(--bg-subtle)] motion-safe:animate-pulse" />
  </div>
}
