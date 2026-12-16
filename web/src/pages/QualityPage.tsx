import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { apiClient } from '../api/client'
import { formatNumber } from '../lib/format'

type QualityTab = 'profile' | 'mongodb' | 'cache'

const QUALITY_STATUS_LABELS: Record<string, string> = {
  anomaly: 'Bất thường',
  ok: 'Hợp lệ',
  info: 'Thông tin',
  not_configured: 'Chưa cấu hình',
}

const CACHE_TOTAL_LABELS: Record<string, string> = {
  hits: 'Hits',
  misses: 'Misses',
  bypassed: 'Bỏ qua',
  errors: 'Lỗi',
}

export function QualityPage() {
  const [tab, setTab] = useState<QualityTab>('profile')
  const [statusFilter, setStatusFilter] = useState('all')

  useEffect(() => {
    document.title = 'Chất lượng & MongoDB | Olist Analytics'
  }, [])

  const profileQuery = useQuery({
    queryKey: ['quality-profile'],
    queryFn: apiClient.qualityProfile,
  })

  const repairQuery = useQuery({
    queryKey: ['quality-repair'],
    queryFn: apiClient.qualityRepairLog,
  })

  const mongoQuery = useQuery({
    queryKey: ['mongo-overview'],
    queryFn: apiClient.mongoOverview,
    enabled: tab === 'mongodb',
  })

  const cacheQuery = useQuery({
    queryKey: ['cache-stats'],
    queryFn: apiClient.cacheStats,
    enabled: tab === 'cache',
    refetchInterval: tab === 'cache' ? 10_000 : false,
  })

  const checks = (profileQuery.data?.checks ?? []).filter((c) =>
    statusFilter === 'all' ? true : c.status === statusFilter,
  )

  const namespaceEntries = Object.entries(cacheQuery.data?.by_namespace ?? {})

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold m-0">Chất lượng dữ liệu &amp; Hệ thống</h1>
      </div>

      <div role="tablist" aria-label="Phân hệ chất lượng và hệ thống" className="analytics-tablist">
        {(
          [
            ['profile', 'Profiling & Nhật ký sửa'],
            ['mongodb', 'Kiểm tra MongoDB'],
            ['cache', 'Redis Cache'],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className="analytics-tab"
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'profile' && (
        <div role="tabpanel" className="space-y-6">
          {profileQuery.data?.provenance_status === 'LEGACY_UNVERIFIED' && (
            <p role="note" className="rounded-xl border border-amber-300 bg-amber-500/10 p-4 text-sm text-amber-900 dark:border-amber-800 dark:text-amber-200">
              Báo cáo profiling này chưa gắn manifest và lineage của nguồn Olist được duyệt. Dùng để tham khảo dữ liệu legacy; không xem là bằng chứng nghiệm thu V6.
            </p>
          )}

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {Object.entries(profileQuery.data?.summary_counts ?? {}).map(([k, v]) => (
              <div key={k} className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">
                  {QUALITY_STATUS_LABELS[k] ?? k}
                </div>
                <div className="text-xl font-bold tabular-nums">{formatNumber(v)}</div>
              </div>
            ))}
          </div>

          <section className="space-y-3">
            <div className="flex items-baseline justify-between gap-2">
              <h2 className="text-base font-semibold m-0">Nhật ký sửa dữ liệu (R1)</h2>
              <span className="text-xs text-[var(--text-muted)]">
                {repairQuery.data?.rules.length ?? 0} quy tắc
              </span>
            </div>
            {repairQuery.data?.available ? (
              <div tabIndex={0} role="region" aria-labelledby="repair-cap" className="table-wrapper">
                <table className="data-table">
                  <caption id="repair-cap" className="visually-hidden">
                    Nhật ký các quy tắc sửa dữ liệu tầng R1
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Mã</th>
                      <th scope="col">Collection</th>
                      <th scope="col">Hành động</th>
                      <th scope="col" className="col-num">Bản ghi ảnh hưởng</th>
                      <th scope="col">Mô tả</th>
                      <th scope="col">Chi tiết</th>
                    </tr>
                  </thead>
                  <tbody>
                    {repairQuery.data.rules.map((rule) => (
                      <tr key={String(rule.rule_id)}>
                        <th scope="row" className="font-mono text-xs">
                          {String(rule.rule_id ?? '')}
                        </th>
                        <td className="font-mono text-xs">{String(rule.collection ?? '—')}</td>
                        <td className="text-xs">{String(rule.action ?? '—')}</td>
                        <td className="tabular-nums font-semibold col-num">
                          {formatNumber(Number(rule.affected ?? 0))}
                        </td>
                        <td className="text-xs cell-wrap">{String(rule.description ?? '')}</td>
                        <td className="text-xs text-[var(--text-muted)] cell-wrap">
                          {String(rule.details ?? '')}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="surface-card p-4 text-xs text-[var(--text-muted)] m-0">
                Chưa có nhật ký sửa dữ liệu (collection <code className="font-mono">repair_log</code> chưa được khởi tạo).
              </p>
            )}
          </section>

          <section className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-base font-semibold m-0">Báo cáo kiểm tra dữ liệu gốc</h2>
              <div className="flex items-center gap-2">
                <label htmlFor="profile-status-filter" className="text-xs text-[var(--text-muted)]">
                  Trạng thái:
                </label>
                <select
                  id="profile-status-filter"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs"
                >
                  <option value="all">Tất cả ({profileQuery.data?.checks.length ?? 0})</option>
                  <option value="anomaly">Bất thường</option>
                  <option value="ok">Hợp lệ</option>
                  <option value="info">Thông tin</option>
                  <option value="not_configured">Chưa cấu hình</option>
                </select>
              </div>
            </div>

            <div tabIndex={0} role="region" aria-labelledby="profile-cap" className="table-wrapper">
              <table className="data-table">
                <caption id="profile-cap" className="visually-hidden">
                  Kết quả kiểm tra dữ liệu gốc Olist
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Bảng</th>
                    <th scope="col">Loại kiểm tra</th>
                    <th scope="col">Mô tả</th>
                    <th scope="col">Cột</th>
                    <th scope="col" className="col-num">Giá trị</th>
                    <th scope="col" className="col-num">Tỷ lệ (%)</th>
                    <th scope="col">Trạng thái</th>
                  </tr>
                </thead>
                <tbody>
                  {checks.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="text-center py-6 text-xs text-[var(--text-muted)]">
                        {profileQuery.isLoading ? 'Đang tải…' : 'Không có bản ghi phù hợp.'}
                      </td>
                    </tr>
                  ) : (
                    checks.map((c, idx) => (
                      <tr key={`${c.table}-${c.metric}-${c.column ?? ''}-${idx}`}>
                        <th scope="row" className="font-mono text-xs">
                          {c.table}
                        </th>
                        <td className="text-xs">{c.check_type}</td>
                        <td className="cell-wrap">{c.description}</td>
                        <td className="font-mono text-xs">{c.column ?? '—'}</td>
                        <td className="tabular-nums col-num">{formatNumber(c.value)}</td>
                        <td className="tabular-nums col-num">
                          {c.percentage !== null ? `${c.percentage}%` : '—'}
                        </td>
                        <td>
                          <span
                            className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${
                              c.status === 'anomaly'
                                ? 'bg-rose-500/15 text-rose-700 dark:text-rose-300'
                                : c.status === 'ok'
                                  ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                                  : 'bg-slate-500/15 text-slate-700 dark:text-slate-300'
                            }`}
                          >
                            {QUALITY_STATUS_LABELS[c.status] ?? c.status}
                          </span>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {tab === 'mongodb' && (
        <div role="tabpanel" className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <section className="space-y-2">
              <h2 className="text-base font-semibold m-0">
                Số document theo collection ({mongoQuery.data?.database ?? 'olist'})
              </h2>
              <div tabIndex={0} role="region" aria-labelledby="coll-cap" className="table-wrapper">
                <table className="data-table">
                  <caption id="coll-cap" className="visually-hidden">
                    Số document theo collection
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Collection</th>
                      <th scope="col" className="col-num">Số document</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(mongoQuery.data?.collections ?? []).map((c) => (
                      <tr key={c.collection}>
                        <th scope="row" className="font-mono text-xs">
                          {c.collection}
                        </th>
                        <td className="tabular-nums col-num">{formatNumber(c.document_count)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="space-y-2">
              <h2 className="text-base font-semibold m-0">Index MongoDB</h2>
              <div tabIndex={0} role="region" aria-labelledby="idx-cap" className="table-wrapper">
                <table className="data-table">
                  <caption id="idx-cap" className="visually-hidden">
                    Index MongoDB
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Collection</th>
                      <th scope="col">Tên index</th>
                      <th scope="col">Khóa</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(mongoQuery.data?.indexes ?? []).map((idx) => (
                      <tr key={`${idx.collection}-${idx.index}`}>
                        <th scope="row" className="font-mono text-xs">
                          {idx.collection}
                        </th>
                        <td className="font-mono text-xs">{idx.index}</td>
                        <td className="font-mono text-xs">{idx.keys}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <section className="space-y-2">
              <h2 className="text-base font-semibold m-0">
                Document mẫu (<code className="font-mono">orders</code>)
              </h2>
              <div className="surface-card p-3">
                <pre className="code-surface m-0">
                  {mongoQuery.data?.sample_order
                    ? JSON.stringify(mongoQuery.data.sample_order, null, 2)
                    : 'Chưa có document mẫu.'}
                </pre>
              </div>
            </section>

            <section className="space-y-2">
              <h2 className="text-base font-semibold m-0">Cấu trúc BSON (từ mẫu)</h2>
              <div tabIndex={0} role="region" aria-labelledby="schema-cap" className="table-wrapper">
                <table className="data-table">
                  <caption id="schema-cap" className="visually-hidden">
                    Cấu trúc BSON từ document mẫu
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Trường dữ liệu</th>
                      <th scope="col">Kiểu BSON</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(mongoQuery.data?.inferred_schema ?? []).map((f, i) => (
                      <tr key={`${f.field}-${i}`}>
                        <th scope="row" className="font-mono text-xs">
                          {f.field}
                        </th>
                        <td className="font-mono text-xs">{f.bson_type}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </div>
      )}

      {tab === 'cache' && (
        <div role="tabpanel" className="space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-6 gap-3">
            <div className="surface-card p-3">
              <div className="text-xs text-[var(--text-muted)]">Trạng thái Redis</div>
              <div className="text-base font-bold mt-0.5">
                {cacheQuery.data
                  ? cacheQuery.data.redis_connected
                    ? 'Đã kết nối'
                    : 'Ngắt kết nối (dùng DB)'
                  : '—'}
              </div>
            </div>
            <div className="surface-card p-3">
              <div className="text-xs text-[var(--text-muted)]">Tỷ lệ Cache Hit</div>
              <div className="text-lg font-bold tabular-nums mt-0.5">
                {cacheQuery.data ? `${((cacheQuery.data.hit_rate ?? 0) * 100).toFixed(1)}%` : '—'}
              </div>
            </div>
            {Object.entries(cacheQuery.data?.totals ?? {}).map(([k, v]) => (
              <div key={k} className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)]">
                  {CACHE_TOTAL_LABELS[k] ?? k}
                </div>
                <div className="text-lg font-bold tabular-nums mt-0.5">{formatNumber(v)}</div>
              </div>
            ))}
          </div>

          <div tabIndex={0} role="region" aria-labelledby="cache-ns-cap" className="table-wrapper">
            <table className="data-table">
              <caption id="cache-ns-cap" className="visually-hidden">
                Thống kê cache theo nhóm endpoint
              </caption>
              <thead>
                <tr>
                  <th scope="col">Nhóm endpoint</th>
                  <th scope="col" className="col-num">Hits</th>
                  <th scope="col" className="col-num">Misses</th>
                  <th scope="col" className="col-num">Bỏ qua</th>
                  <th scope="col" className="col-num">Lỗi</th>
                </tr>
              </thead>
              <tbody>
                {namespaceEntries.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="text-center py-6 text-xs text-[var(--text-muted)]">
                      {cacheQuery.isLoading ? 'Đang tải…' : 'Chưa có dữ liệu thống kê cache.'}
                    </td>
                  </tr>
                ) : (
                  namespaceEntries.map(([ns, counts]) => (
                    <tr key={ns}>
                      <th scope="row" className="font-mono text-xs">
                        {ns}
                      </th>
                      <td className="tabular-nums col-num">{formatNumber(counts.hits)}</td>
                      <td className="tabular-nums col-num">{formatNumber(counts.misses)}</td>
                      <td className="tabular-nums col-num">{formatNumber(counts.bypassed)}</td>
                      <td className="tabular-nums col-num">{formatNumber(counts.errors)}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
