import { useQuery } from '@tanstack/react-query'
import type { EChartsOption } from 'echarts'
import {
  Activity,
  CheckCircle2,
  Clock,
  ExternalLink,
  RefreshCw,
} from 'lucide-react'
import { useEffect, useId, useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'
import { apiClient } from '../api/client'
import { EChartBox } from '../components/EChartBox'
import {
  formatBytes,
  formatDurationMs,
  formatEpochMsUtc,
  formatNumber,
} from '../lib/format'
import type { SparkApplicationDetail } from '../types/api'

type DetailTab = 'stages' | 'jobs' | 'sql' | 'config'

function SparkStatusBadge({ status }: { status: string }) {
  if (status === 'Completed' || status === 'Succeeded') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        <span>{status === 'Completed' ? 'Hoàn tất' : 'Thành công'}</span>
      </span>
    )
  }
  if (status === 'In Progress' || status === 'Running') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-amber-800 dark:text-amber-300">
        <Clock className="h-3.5 w-3.5" aria-hidden="true" />
        <span>Đang chạy</span>
      </span>
    )
  }
  if (status === 'Skipped') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-[var(--bg-subtle)] px-2.5 py-0.5 text-xs font-medium text-[var(--text-muted)] border border-[var(--border-color)]">
        <span>Bỏ qua (AQE/Cache)</span>
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2.5 py-0.5 text-xs font-medium text-rose-700 dark:text-rose-300">
      <span>{status}</span>
    </span>
  )
}

export function SparkHistoryPage() {
  const { appId: routeAppId } = useParams<{ appId?: string }>()
  const [selectedAppId, setSelectedAppId] = useState<string | null>(
    routeAppId ?? null,
  )
  const [detailTab, setDetailTab] = useState<DetailTab>('stages')
  const [configFilter, setConfigFilter] = useState('')
  const [showSkippedStages, setShowSkippedStages] = useState(false)

  const appsCapId = useId()
  const stagesCapId = useId()
  const jobsCapId = useId()
  const configCapId = useId()

  useEffect(() => {
    document.title = 'Spark History UI | Olist Analytics'
  }, [])

  const listQuery = useQuery({
    queryKey: ['spark-history'],
    queryFn: apiClient.sparkHistory,
    staleTime: 10_000,
  })

  const applications = listQuery.data?.applications ?? []
  const effectiveAppId =
    selectedAppId && applications.some((a) => a.app_id === selectedAppId)
      ? selectedAppId
      : (applications[0]?.app_id ?? null)

  const latestDetail = listQuery.data?.latest_detail
  const needsDetailFetch =
    Boolean(effectiveAppId) && latestDetail?.app_id !== effectiveAppId

  const detailQuery = useQuery({
    queryKey: ['spark-history-detail', effectiveAppId],
    queryFn: () => apiClient.sparkHistoryDetail(effectiveAppId ?? ''),
    enabled: needsDetailFetch,
    staleTime: 15_000,
  })

  const activeDetail: SparkApplicationDetail | null =
    latestDetail && latestDetail.app_id === effectiveAppId
      ? latestDetail
      : (detailQuery.data?.application ?? null)

  const historyServer = listQuery.data?.history_server
  const summary = listQuery.data?.summary
  const nativeUiUrl =
    activeDetail?.history_ui_url ?? historyServer?.url ?? 'http://127.0.0.1:18080'

  const executedStages = useMemo(
    () => (activeDetail?.stages ?? []).filter((s) => s.status !== 'Skipped'),
    [activeDetail],
  )
  const skippedStageCount = (activeDetail?.stages.length ?? 0) - executedStages.length
  const visibleStages = showSkippedStages ? (activeDetail?.stages ?? []) : executedStages

  const stageChartOption = useMemo<EChartsOption>(() => {
    const stages = executedStages.slice(0, 32)
    if (!stages.length) return { series: [] }
    const categories = stages.map((s) => `S${s.stage_id}`)
    return {
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' } },
      legend: {
        top: 0,
        left: 'center',
        data: ['Thời lượng (ms)', 'Input (MiB)', 'Shuffle Read (MiB)', 'Shuffle Write (MiB)'],
      },
      grid: { left: 16, right: 24, top: 56, bottom: 20, containLabel: true },
      xAxis: {
        type: 'category',
        data: categories,
        axisLabel: { hideOverlap: true },
      },
      yAxis: [
        { type: 'value', name: 'ms', nameGap: 10 },
        { type: 'value', name: 'MiB', nameGap: 10 },
      ],
      series: [
        {
          name: 'Thời lượng (ms)',
          type: 'bar',
          yAxisIndex: 0,
          data: stages.map((s) => s.duration_ms ?? 0),
          itemStyle: { color: '#0f766e', borderRadius: [4, 4, 0, 0] },
        },
        {
          name: 'Input (MiB)',
          type: 'bar',
          yAxisIndex: 1,
          data: stages.map((s) => Number((s.input_bytes / (1024 * 1024)).toFixed(2))),
          itemStyle: { color: '#0284c7', borderRadius: [4, 4, 0, 0] },
        },
        {
          name: 'Shuffle Read (MiB)',
          type: 'bar',
          yAxisIndex: 1,
          data: stages.map((s) =>
            Number((s.shuffle_read_bytes / (1024 * 1024)).toFixed(2)),
          ),
          itemStyle: { color: '#f59e0b', borderRadius: [4, 4, 0, 0] },
        },
        {
          name: 'Shuffle Write (MiB)',
          type: 'bar',
          yAxisIndex: 1,
          data: stages.map((s) =>
            Number((s.shuffle_write_bytes / (1024 * 1024)).toFixed(2)),
          ),
          itemStyle: { color: '#8b5cf6', borderRadius: [4, 4, 0, 0] },
        },
      ],
    }
  }, [executedStages])

  const filteredProps = useMemo(() => {
    const entries = Object.entries(activeDetail?.spark_properties ?? {})
    const q = configFilter.trim().toLowerCase()
    if (!q) return entries
    return entries.filter(
      ([k, v]) => k.toLowerCase().includes(q) || v.toLowerCase().includes(q),
    )
  }, [activeDetail, configFilter])

  const handleRefresh = () => {
    void listQuery.refetch()
    if (needsDetailFetch) {
      void detailQuery.refetch()
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Activity className="h-6 w-6 text-[var(--accent)]" aria-hidden="true" />
          <h1 className="text-2xl font-bold m-0">Spark History UI</h1>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium border ${
              historyServer?.reachable
                ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
                : 'bg-[var(--bg-subtle)] text-[var(--text-muted)] border-[var(--border-color)]'
            }`}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                historyServer?.reachable ? 'bg-emerald-500' : 'bg-amber-500'
              }`}
              aria-hidden="true"
            />
            <span>
              {historyServer?.reachable
                ? 'History Server (:18080): Đang bật'
                : 'Event Log cục bộ (:18080 chưa bật)'}
            </span>
          </span>

          <button
            type="button"
            onClick={handleRefresh}
            disabled={listQuery.isFetching}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium min-h-[36px] cursor-pointer hover:bg-[var(--bg-subtle)] disabled:opacity-60"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${listQuery.isFetching ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
            <span>Làm mới</span>
          </button>

          <a
            href={nativeUiUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent)] text-[var(--accent-text)] px-3.5 py-1.5 text-xs font-semibold min-h-[36px] no-underline hover:opacity-95"
          >
            <span>Mở Spark History Server (:18080)</span>
            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
          </a>
        </div>
      </div>

      {listQuery.data?.provenance_status === 'OPERATIONAL_UNSCOPED' && (
        <p role="note" className="rounded-xl border border-amber-300 bg-amber-500/10 p-4 text-sm text-amber-900 dark:border-amber-800 dark:text-amber-200">
          Đây là telemetry vận hành từ thư mục Event Log dùng chung, không gắn lineage hay namespace của nguồn Olist được duyệt. Không dùng số liệu này làm bằng chứng cohort nghiên cứu; SQL và physical plan chi tiết đã bị lược bỏ.
        </p>
      )}

      {historyServer && !historyServer.reachable && (
        <div className="surface-card px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="text-[var(--text-muted)]">
            Bảng bên dưới đọc trực tiếp từ thư mục Event Log. Để mở thêm giao diện Apache Spark gốc tại{' '}
            <code className="font-mono">{historyServer.url}</code>, chạy:
          </span>
          <code className="font-mono rounded bg-[var(--bg-subtle)] px-2.5 py-1 border border-[var(--border-color)]">
            .venv/bin/python 02_spark/history_server.py
          </code>
        </div>
      )}

      {summary && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="surface-card p-3.5">
            <div className="text-xs text-[var(--text-muted)]">Ứng dụng đã ghi log</div>
            <div className="text-xl font-bold tabular-nums mt-0.5">
              {formatNumber(summary.app_count)}
            </div>
            <div className="text-xs text-[var(--text-muted)] mt-0.5 tabular-nums">
              {summary.completed_count} hoàn tất
              {summary.in_progress_count > 0 ? ` · ${summary.in_progress_count} đang chạy` : ''}
            </div>
          </div>

          <div className="surface-card p-3.5">
            <div className="text-xs text-[var(--text-muted)]">Tổng Jobs / Stages</div>
            <div className="text-xl font-bold tabular-nums mt-0.5">
              {formatNumber(summary.total_jobs)} / {formatNumber(summary.total_stages)}
            </div>
            <div className="text-xs text-[var(--text-muted)] mt-0.5">
              Lưu vết thực thi từ PySpark
            </div>
          </div>

          <div className="surface-card p-3.5">
            <div className="text-xs text-[var(--text-muted)]">Truy vấn SQL / DataFrame</div>
            <div className="text-xl font-bold tabular-nums mt-0.5">
              {formatNumber(summary.total_sql_executions)}
            </div>
            <div className="text-xs text-[var(--text-muted)] mt-0.5">
              Kèm kế hoạch thực thi vật lý
            </div>
          </div>

          <div className="surface-card p-3.5">
            <div className="text-xs text-[var(--text-muted)]">Tổng Input / Shuffle I/O</div>
            <div className="text-xl font-bold tabular-nums mt-0.5">
              {formatBytes(summary.total_input_bytes)} / {formatBytes(summary.total_shuffle_bytes)}
            </div>
            <div className="text-xs text-[var(--text-muted)] mt-0.5">
              Qua tất cả các lần chạy
            </div>
          </div>
        </div>
      )}

      {listQuery.isLoading ? (
        <div className="surface-card p-6 text-sm text-[var(--text-muted)]">
          Đang đọc danh sách Event Log Spark…
        </div>
      ) : listQuery.isError ? (
        <div className="surface-card p-6 text-sm text-rose-700 dark:text-rose-300">
          Không thể tải dữ liệu Spark History. Vui lòng kiểm tra dịch vụ API.
        </div>
      ) : applications.length === 0 ? (
        <div className="surface-card p-6 space-y-2">
          <h2 className="text-base font-semibold m-0">Chưa có Spark Event Log nào được ghi</h2>
          <p className="text-sm text-[var(--text-muted)] m-0">
            Chạy bất kỳ job PySpark nào trong thư mục <code className="font-mono">02_spark/</code> để ghi log vào{' '}
            <code className="font-mono">./spark-events</code>, ví dụ:
          </p>
          <pre className="code-surface m-0">.venv/bin/python 02_spark/queries.py --source clean_orders</pre>
        </div>
      ) : (
        <>
          <section className="space-y-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-base font-semibold m-0">
                Danh sách lần chạy Spark ({applications.length})
              </h2>
              <span className="text-xs text-[var(--text-muted)]">
                Chọn một dòng để xem Stages, Jobs, Physical Plan và cấu hình
              </span>
            </div>

            <div tabIndex={0} role="region" aria-labelledby={appsCapId} className="table-wrapper">
              <table className="data-table">
                <caption id={appsCapId} className="visually-hidden">
                  Danh sách các ứng dụng Spark được lưu trong Event Log
                </caption>
                <thead>
                  <tr>
                    <th scope="col">App ID</th>
                    <th scope="col">Tên ứng dụng</th>
                    <th scope="col">Bắt đầu (UTC)</th>
                    <th scope="col" className="col-num">Thời lượng</th>
                    <th scope="col" className="col-num">Jobs / Stages</th>
                    <th scope="col" className="col-num">Input</th>
                    <th scope="col" className="col-num">Shuffle R/W</th>
                    <th scope="col">Trạng thái</th>
                  </tr>
                </thead>
                <tbody>
                  {applications.map((app) => {
                    const isSelected = app.app_id === effectiveAppId
                    return (
                      <tr
                        key={app.app_id}
                        className={isSelected ? 'bg-[var(--bg-subtle)]' : undefined}
                      >
                        <th scope="row">
                          <button
                            type="button"
                            aria-current={isSelected ? 'true' : undefined}
                            onClick={() => setSelectedAppId(app.app_id)}
                            className={`inline-flex items-center gap-2 font-mono text-xs bg-transparent border-0 p-0 cursor-pointer text-left hover:underline ${
                              isSelected
                                ? 'text-[var(--accent)] font-bold'
                                : 'text-[var(--text-primary)] font-medium'
                            }`}
                          >
                            <span>{app.app_id}</span>
                            {isSelected && (
                              <span className="rounded bg-[var(--accent)] text-[var(--accent-text)] px-1.5 py-0.5 text-xs font-sans font-semibold">
                                Đang xem
                              </span>
                            )}
                          </button>
                        </th>
                        <td className="font-semibold">{app.app_name}</td>
                        <td className="tabular-nums text-xs text-[var(--text-muted)]">
                          {formatEpochMsUtc(app.start_time_ms)}
                        </td>
                        <td className="tabular-nums col-num font-semibold">
                          {formatDurationMs(app.duration_ms)}
                        </td>
                        <td className="tabular-nums col-num">
                          {app.job_count} / {app.stage_count}
                        </td>
                        <td className="tabular-nums col-num">{formatBytes(app.input_bytes)}</td>
                        <td className="tabular-nums col-num">
                          {formatBytes(app.shuffle_read_bytes + app.shuffle_write_bytes)}
                        </td>
                        <td>
                          <SparkStatusBadge status={app.status} />
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>

          {activeDetail && (
            <section className="surface-card p-5 space-y-5">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-color)] pb-4">
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-lg font-bold m-0">{activeDetail.app_name}</h2>
                    {activeDetail.spark_version && (
                      <span className="rounded-md bg-[var(--bg-subtle)] border border-[var(--border-color)] px-2 py-0.5 text-xs font-mono">
                        Spark {activeDetail.spark_version}
                      </span>
                    )}
                    <SparkStatusBadge status={activeDetail.status} />
                  </div>
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[var(--text-muted)]">
                    <span className="font-mono">ID: {activeDetail.app_id}</span>
                    <span>
                      Thời lượng:{' '}
                      <strong className="text-[var(--text-primary)] tabular-nums">
                        {formatDurationMs(activeDetail.duration_ms)}
                      </strong>
                    </span>
                    <span>
                      Tasks: <strong className="text-[var(--text-primary)] tabular-nums">{formatNumber(activeDetail.task_count)}</strong>
                    </span>
                  </div>
                </div>

                <a
                  href={activeDetail.history_ui_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-semibold no-underline text-[var(--text-primary)] hover:bg-[var(--bg-subtle)]"
                >
                  <span>Xem app trên :18080</span>
                  <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                </a>
              </div>

              <div
                role="tablist"
                aria-label="Chi tiết lần chạy Spark"
                className="analytics-tablist"
              >
                {(
                  [
                    ['stages', `Stages & I/O (${activeDetail.stages.length})`],
                    ['jobs', `Jobs (${activeDetail.jobs.length})`],
                    ['sql', `SQL & Operators (${activeDetail.sql_executions.length})`],
                    ['config', `Cấu hình Spark (${Object.keys(activeDetail.spark_properties).length})`],
                  ] as const
                ).map(([tabId, label]) => (
                  <button
                    key={tabId}
                    type="button"
                    role="tab"
                    aria-selected={detailTab === tabId}
                    onClick={() => setDetailTab(tabId)}
                    className="analytics-tab"
                  >
                    {label}
                  </button>
                ))}
              </div>

              {detailQuery.isFetching && needsDetailFetch ? (
                <div className="text-sm text-[var(--text-muted)]">Đang nạp chi tiết app…</div>
              ) : null}

              {detailTab === 'stages' && (
                <div role="tabpanel" className="space-y-5">
                  {executedStages.length > 0 && (
                    <EChartBox
                      title="Thời lượng & lưu lượng I/O các Stage thực thi"
                      caption={
                        executedStages.length > 32
                          ? `Hiển thị 32/${executedStages.length} Stage thực thi đầu tiên`
                          : `${executedStages.length} Stage thực thi`
                      }
                      option={stageChartOption}
                      height={320}
                    />
                  )}

                  {activeDetail.stages.length > 0 && (
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="text-[var(--text-muted)] tabular-nums">
                        {executedStages.length} stage thực thi
                        {skippedStageCount > 0 ? ` · ${skippedStageCount} stage bỏ qua do cache/AQE` : ''}
                      </span>
                      {skippedStageCount > 0 && (
                        <label className="inline-flex items-center gap-2 cursor-pointer select-none">
                          <input
                            type="checkbox"
                            checked={showSkippedStages}
                            onChange={(e) => setShowSkippedStages(e.target.checked)}
                            className="h-4 w-4 accent-[var(--accent)]"
                          />
                          <span>Hiện cả stage bỏ qua ({skippedStageCount})</span>
                        </label>
                      )}
                    </div>
                  )}

                  {visibleStages.length === 0 ? (
                    <p className="text-sm text-[var(--text-muted)] m-0">
                      Ứng dụng này chưa ghi nhận Stage thực thi nào.
                    </p>
                  ) : (
                    <div
                      tabIndex={0}
                      role="region"
                      aria-labelledby={stagesCapId}
                      className="table-wrapper"
                    >
                      <table className="data-table">
                        <caption id={stagesCapId} className="visually-hidden">
                          Chi tiết các Spark Stages
                        </caption>
                        <thead>
                          <tr>
                            <th scope="col">Stage</th>
                            <th scope="col">Mô tả bước xử lý</th>
                            <th scope="col" className="col-num">Tasks</th>
                            <th scope="col" className="col-num">Thời lượng</th>
                            <th scope="col" className="col-num">Input</th>
                            <th scope="col" className="col-num">Shuffle Read</th>
                            <th scope="col" className="col-num">Shuffle Write</th>
                            <th scope="col" className="col-num">Spill (Mem/Disk)</th>
                            <th scope="col">Trạng thái</th>
                          </tr>
                        </thead>
                        <tbody>
                          {visibleStages.map((st) => (
                            <tr key={`${st.stage_id}-${st.attempt_id}`}>
                              <th scope="row" className="font-mono">
                                #{st.stage_id}
                                {st.attempt_id > 0 ? `.${st.attempt_id}` : ''}
                              </th>
                              <td className="cell-wrap font-mono text-xs">{st.name}</td>
                              <td className="tabular-nums col-num">
                                {st.tasks_succeeded}/{st.num_tasks}
                              </td>
                              <td className="tabular-nums col-num font-semibold">
                                {formatDurationMs(st.duration_ms)}
                              </td>
                              <td className="tabular-nums col-num">{formatBytes(st.input_bytes)}</td>
                              <td className="tabular-nums col-num">
                                {formatBytes(st.shuffle_read_bytes)}
                              </td>
                              <td className="tabular-nums col-num">
                                {formatBytes(st.shuffle_write_bytes)}
                              </td>
                              <td className="tabular-nums col-num">
                                {formatBytes(st.memory_spilled_bytes + st.disk_spilled_bytes)}
                              </td>
                              <td>
                                <SparkStatusBadge status={st.status} />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {detailTab === 'jobs' && (
                <div role="tabpanel">
                  {activeDetail.jobs.length === 0 ? (
                    <p className="text-sm text-[var(--text-muted)] m-0">
                      Ứng dụng này chưa ghi nhận Job nào.
                    </p>
                  ) : (
                    <div
                      tabIndex={0}
                      role="region"
                      aria-labelledby={jobsCapId}
                      className="table-wrapper"
                    >
                      <table className="data-table">
                        <caption id={jobsCapId} className="visually-hidden">
                          Chi tiết các Spark Jobs
                        </caption>
                        <thead>
                          <tr>
                            <th scope="col">Job ID</th>
                            <th scope="col">Stages liên quan</th>
                            <th scope="col" className="col-num">Số Stage</th>
                            <th scope="col" className="col-num">Số Tasks</th>
                            <th scope="col">Bắt đầu (UTC)</th>
                            <th scope="col" className="col-num">Thời lượng</th>
                            <th scope="col">Trạng thái</th>
                          </tr>
                        </thead>
                        <tbody>
                          {activeDetail.jobs.map((job) => (
                            <tr key={job.job_id}>
                              <th scope="row" className="font-mono">
                                Job {job.job_id}
                              </th>
                              <td className="font-mono text-xs">
                                {job.stage_ids.map((id) => `#${id}`).join(', ') || '—'}
                              </td>
                              <td className="tabular-nums col-num">{job.num_stages}</td>
                              <td className="tabular-nums col-num">{formatNumber(job.num_tasks)}</td>
                              <td className="tabular-nums text-xs text-[var(--text-muted)]">
                                {formatEpochMsUtc(job.submission_time_ms)}
                              </td>
                              <td className="tabular-nums col-num font-semibold">
                                {formatDurationMs(job.duration_ms)}
                              </td>
                              <td>
                                <SparkStatusBadge status={job.status} />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {detailTab === 'sql' && (
                <div role="tabpanel" className="space-y-4">
                  <p className="m-0 text-xs text-[var(--text-muted)]">
                    Chỉ hiển thị operator tổng quát và thời lượng; câu SQL và physical plan chi tiết đã được ẩn.
                  </p>
                  {activeDetail.sql_executions.length === 0 ? (
                    <p className="text-sm text-[var(--text-muted)] m-0">
                      Lần chạy này không phát sinh sự kiện Spark SQL Execution (chỉ dùng RDD hoặc khởi tạo session).
                    </p>
                  ) : (
                    activeDetail.sql_executions.map((sq) => (
                      <div
                        key={sq.execution_id}
                        className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-canvas)] p-4 space-y-3"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2 min-w-0">
                            <span className="rounded bg-[var(--bg-surface)] border border-[var(--border-color)] px-2 py-0.5 text-xs font-mono font-semibold">
                              SQL #{sq.execution_id}
                            </span>
                            <span className="text-sm font-semibold truncate max-w-2xl">
                              {sq.description}
                            </span>
                          </div>
                          <span className="text-xs font-semibold tabular-nums">
                            {formatDurationMs(sq.duration_ms)}
                          </span>
                        </div>

                        {sq.operators.length > 0 && (
                          <div className="overflow-x-auto pb-1">
                            <div className="flex items-center gap-1.5 min-w-max text-xs">
                              {sq.operators.map((op, opIdx) => (
                                <span
                                  key={`${sq.execution_id}-op-${opIdx}`}
                                  className="inline-flex items-center gap-1.5"
                                >
                                  <span className="rounded-md border border-[var(--border-color)] bg-[var(--bg-surface)] px-2 py-1 font-mono">
                                    {op}
                                  </span>
                                  {opIdx < sq.operators.length - 1 && (
                                    <span className="text-[var(--text-muted)]" aria-hidden="true">
                                      →
                                    </span>
                                  )}
                                </span>
                              ))}
                            </div>
                          </div>
                        )}

                      </div>
                    ))
                  )}
                </div>
              )}

              {detailTab === 'config' && (
                <div role="tabpanel" className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <label htmlFor="spark-prop-filter" className="text-xs font-medium text-[var(--text-muted)]">
                      Lọc thuộc tính Spark
                    </label>
                    <input
                      id="spark-prop-filter"
                      type="search"
                      value={configFilter}
                      onChange={(e) => setConfigFilter(e.target.value)}
                      placeholder="VD: eventLog, memory, shuffle…"
                      className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-1.5 text-sm min-h-[36px] w-full sm:w-72"
                    />
                  </div>

                  <div
                    tabIndex={0}
                    role="region"
                    aria-labelledby={configCapId}
                    className="table-wrapper"
                  >
                    <table className="data-table">
                      <caption id={configCapId} className="visually-hidden">
                        Thuộc tính cấu hình Spark lúc thực thi
                      </caption>
                      <thead>
                        <tr>
                          <th scope="col">Thuộc tính Spark</th>
                          <th scope="col">Giá trị</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredProps.map(([key, val]) => (
                          <tr key={key}>
                            <th scope="row" className="font-mono text-xs">
                              {key}
                            </th>
                            <td className="cell-wrap font-mono text-xs">{val}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  )
}
