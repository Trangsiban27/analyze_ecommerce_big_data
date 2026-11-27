import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { apiClient } from '../api/client'
import { CacheStatusPill } from '../components/StatusBadges'
import { formatNumber } from '../lib/format'

type QualityTab = 'profile' | 'mongodb' | 'cache'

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

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold m-0">Chất lượng dữ liệu, MongoDB & Redis Cache</h1>
          <p className="text-sm text-[var(--text-muted)] m-0 mt-1">
            Kết hợp báo cáo profiling CSV, nhật ký sửa dữ liệu (`repair_log`) và trình kiểm tra MongoDB từ Streamlit
          </p>
        </div>
        <CacheStatusPill cached={profileQuery.data?.cached || mongoQuery.data?.cached} />
      </div>

      <div role="tablist" aria-label="Phân hệ chất lượng và hệ thống" className="flex border-b border-[var(--border-color)] gap-1">
        {(
          [
            ['profile', 'Profiling & Repair Log'],
            ['mongodb', 'MongoDB Inspector'],
            ['cache', 'Redis Cache Metrics'],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={`px-4 py-2.5 text-sm font-medium border-0 bg-transparent cursor-pointer border-b-2 ${
              tab === id
                ? 'border-[var(--accent)] text-[var(--accent)] font-semibold'
                : 'border-transparent text-[var(--text-muted)]'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'profile' && (
        <div role="tabpanel" className="space-y-5">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {Object.entries(profileQuery.data?.summary_counts ?? {}).map(([k, v]) => (
              <div key={k} className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)] uppercase">{k}</div>
                <div className="text-xl font-bold tabular-nums">{formatNumber(v)}</div>
              </div>
            ))}
          </div>

          <section className="surface-card p-4 space-y-3">
            <h2 className="text-base font-semibold m-0">
              Nhật ký sửa dữ liệu (R1 — `repair_log`, {repairQuery.data?.rules.length ?? 0} quy tắc)
            </h2>
            {repairQuery.data?.available ? (
              <div tabIndex={0} role="region" aria-labelledby="repair-cap" className="table-wrapper">
                <table className="data-table">
                  <caption id="repair-cap" className="visually-hidden">
                    Nhật ký 14 quy tắc sửa dữ liệu tầng R1
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Mã</th>
                      <th scope="col">Collection</th>
                      <th scope="col">Hành động</th>
                      <th scope="col">Bản ghi ảnh hưởng</th>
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
                        <td className="tabular-nums font-semibold">
                          {formatNumber(Number(rule.affected ?? 0))}
                        </td>
                        <td className="text-xs">{String(rule.description ?? '')}</td>
                        <td className="text-xs text-[var(--text-muted)]">
                          {String(rule.details ?? '')}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-xs text-[var(--text-muted)] m-0">
                Collection `repair_log` chưa được tạo (bước tiếp theo P1: viết `02_spark/repair.py` và chạy tầng R1).
              </p>
            )}
          </section>

          <div className="flex items-center justify-between gap-3">
            <h2 className="text-base font-semibold m-0">
              Báo cáo Profiling dữ liệu gốc (`profile_report.csv`)
            </h2>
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
                <option value="anomaly">Bất thường (anomaly)</option>
                <option value="ok">Hợp lệ (ok)</option>
                <option value="info">Thông tin (info)</option>
                <option value="not_configured">Chưa cấu hình</option>
              </select>
            </div>
          </div>

          <div tabIndex={0} role="region" aria-labelledby="profile-cap" className="table-wrapper">
            <table className="data-table">
              <caption id="profile-cap" className="visually-hidden">
                Kết quả kiểm tra profiling dữ liệu gốc Olist
              </caption>
              <thead>
                <tr>
                  <th scope="col">Bảng</th>
                  <th scope="col">Loại kiểm tra</th>
                  <th scope="col">Mô tả</th>
                  <th scope="col">Cột</th>
                  <th scope="col">Giá trị</th>
                  <th scope="col">Tỷ lệ (%)</th>
                  <th scope="col">Trạng thái</th>
                </tr>
              </thead>
              <tbody>
                {checks.map((c, idx) => (
                  <tr key={`${c.table}-${c.metric}-${c.column ?? ''}-${idx}`}>
                    <th scope="row" className="font-mono text-xs">
                      {c.table}
                    </th>
                    <td className="text-xs">{c.check_type}</td>
                    <td>{c.description}</td>
                    <td className="font-mono text-xs">{c.column ?? '—'}</td>
                    <td className="tabular-nums">{formatNumber(c.value)}</td>
                    <td className="tabular-nums">
                      {c.percentage !== null ? `${c.percentage}%` : '—'}
                    </td>
                    <td>
                      <span
                        className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium border ${
                          c.status === 'anomaly'
                            ? 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30'
                            : c.status === 'ok'
                              ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
                              : 'bg-slate-500/15 text-slate-700 dark:text-slate-300 border-slate-500/30'
                        }`}
                      >
                        {c.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'mongodb' && (
        <div role="tabpanel" className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div tabIndex={0} role="region" aria-labelledby="coll-cap" className="table-wrapper">
              <table className="data-table">
                <caption id="coll-cap" className="p-3 text-left text-sm font-semibold">
                  Số document theo collection ({mongoQuery.data?.database ?? 'olist'})
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Collection</th>
                    <th scope="col">Số document</th>
                  </tr>
                </thead>
                <tbody>
                  {(mongoQuery.data?.collections ?? []).map((c) => (
                    <tr key={c.collection}>
                      <th scope="row" className="font-mono text-xs">
                        {c.collection}
                      </th>
                      <td className="tabular-nums">{formatNumber(c.document_count)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div tabIndex={0} role="region" aria-labelledby="idx-cap" className="table-wrapper">
              <table className="data-table">
                <caption id="idx-cap" className="p-3 text-left text-sm font-semibold">
                  Index MongoDB
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Collection</th>
                    <th scope="col">Tên Index</th>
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
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <section className="surface-card p-4 space-y-2">
              <h2 className="text-base font-semibold m-0">Document mẫu trong `orders`</h2>
              <pre className="code-surface m-0">
                {mongoQuery.data?.sample_order
                  ? JSON.stringify(mongoQuery.data.sample_order, null, 2)
                  : 'Chưa có document mẫu.'}
              </pre>
            </section>

            <div tabIndex={0} role="region" aria-labelledby="schema-cap" className="table-wrapper">
              <table className="data-table">
                <caption id="schema-cap" className="p-3 text-left text-sm font-semibold">
                  Schema BSON suy ra từ document mẫu
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Đường dẫn trường</th>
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
          </div>
        </div>
      )}

      {tab === 'cache' && (
        <div role="tabpanel" className="space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
            <div className="surface-card p-3">
              <div className="text-xs text-[var(--text-muted)]">Trạng thái Redis</div>
              <div className="text-lg font-bold">
                {cacheQuery.data?.redis_connected ? 'Đang bật' : 'Tắt (Fallback DB)'}
              </div>
            </div>
            <div className="surface-card p-3">
              <div className="text-xs text-[var(--text-muted)]">Tỷ lệ trúng (Hit rate)</div>
              <div className="text-lg font-bold tabular-nums">
                {((cacheQuery.data?.hit_rate ?? 0) * 100).toFixed(1)}%
              </div>
            </div>
            {Object.entries(cacheQuery.data?.totals ?? {}).map(([k, v]) => (
              <div key={k} className="surface-card p-3">
                <div className="text-xs text-[var(--text-muted)] uppercase">{k}</div>
                <div className="text-lg font-bold tabular-nums">{formatNumber(v)}</div>
              </div>
            ))}
          </div>

          <div tabIndex={0} role="region" aria-labelledby="cache-ns-cap" className="table-wrapper">
            <table className="data-table">
              <caption id="cache-ns-cap" className="visually-hidden">
                Thống kê hit/miss cache theo nhóm endpoint
              </caption>
              <thead>
                <tr>
                  <th scope="col">Nhóm Endpoint</th>
                  <th scope="col">Hits</th>
                  <th scope="col">Misses</th>
                  <th scope="col">Bypassed</th>
                  <th scope="col">Errors</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(cacheQuery.data?.by_namespace ?? {}).map(([ns, counts]) => (
                  <tr key={ns}>
                    <th scope="row" className="font-mono text-xs">
                      {ns}
                    </th>
                    <td className="tabular-nums">{formatNumber(counts.hits)}</td>
                    <td className="tabular-nums">{formatNumber(counts.misses)}</td>
                    <td className="tabular-nums">{formatNumber(counts.bypassed)}</td>
                    <td className="tabular-nums">{formatNumber(counts.errors)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
