import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { apiClient } from '../api/client'
import type { V6ResearchDashboardItem, V6ResearchMetric } from '../types/api'
import { formatModelLabel } from '../lib/labels'

function formatNumber(value: unknown, digits = 0): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'
  return value.toLocaleString('vi-VN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}

function formatPct(value: unknown): string {
  return typeof value === 'number' && Number.isFinite(value)
    ? `${(value * 100).toLocaleString('vi-VN', { maximumFractionDigits: 2 })}%`
    : '—'
}

function formatPrevalence(value: unknown, positive: unknown, total: unknown): string {
  if (typeof value === 'number' && Number.isFinite(value)) return formatPct(value)
  if (
    typeof positive === 'number' && Number.isFinite(positive) && positive >= 0 &&
    typeof total === 'number' && Number.isFinite(total) && total > 0 && positive <= total
  ) {
    return `${formatPct(positive / total)}†`
  }
  return '—'
}

function formatCi(row: Record<string, unknown>): string {
  if (typeof row.ci95_lower !== 'number' || typeof row.ci95_upper !== 'number') return '—'
  return `[${formatNumber(row.ci95_lower, 4)}, ${formatNumber(row.ci95_upper, 4)}]`
}

function metricLabel(metric: unknown): string {
  if (metric === 'ap_calibrated') return 'Δ AP hiệu chỉnh (XGBoost − Logistic)'
  if (metric === 'recall_at_5pct') return 'Δ Recall@5% (XGBoost − Logistic)'
  return String(metric ?? '—')
}

function StatusChip({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center rounded-full border border-[var(--border-color)] bg-[var(--bg-subtle)] px-2.5 py-1 text-xs font-medium">
      {children}
    </span>
  )
}

function ResearchArtifact({ item }: { item: V6ResearchDashboardItem }) {
  const sample = item.sample
  const metrics = item.metrics
  const ciRows = item.paired_ci.filter(
    (row) => row.model_or_contrast === 'xgboost_minus_logistic',
  )

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        <StatusChip>{item.evaluation_status}</StatusChip>
        <StatusChip>Scope: {item.analysis_scope}</StatusChip>
        <StatusChip>Test: {item.test_independence_status}</StatusChip>
        <StatusChip>Protocol: {item.formal_protocol_lock_status}</StatusChip>
        <StatusChip>Hash đầu vào: {item.input_hashes_verified ? 'đã khớp manifest' : 'không khớp'}</StatusChip>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <article className="surface-card p-3 space-y-1">
          <div className="text-xs text-[var(--text-muted)]">Run / cửa sổ nhãn</div>
          <div className="font-mono text-xs break-all">{item.run_id}</div>
          <div className="text-xs">E8 ghép theo run: {item.e8_evaluation_run_id}</div>
          <div className="text-xs">H = {formatNumber(item.h_primary_days)} ngày · {item.label_policy}</div>
        </article>
        <article className="surface-card p-3 space-y-1">
          <div className="text-xs text-[var(--text-muted)]">Tập đánh giá chính</div>
          <div className="font-semibold tabular-nums">{formatNumber(sample.n_labeled)} có nhãn</div>
          <div className="text-xs">{formatNumber(sample.n_positive)} nhãn dương · prevalence {formatPrevalence(sample.prevalence, sample.n_positive, sample.n_labeled)}</div>
          <div className="text-xs">Split: {item.split} · cohort: {item.dataset_slice}</div>
        </article>
        <article className="surface-card p-3 space-y-1">
          <div className="text-xs text-[var(--text-muted)]">Độ phủ cohort</div>
          <div className="text-sm tabular-nums">{formatNumber(sample.n_matured)} / {formatNumber(sample.n_candidate)} đơn đủ H / ứng viên</div>
          <div className="text-xs">Population: {item.population}</div>
        </article>
        <article className="surface-card p-3 space-y-1">
          <div className="text-xs text-[var(--text-muted)]">Mốc và thời điểm chạy</div>
          <div className="text-sm">{item.observation_end ?? 'Chưa ghi'}</div>
          <div className="text-xs">E1: {item.e1_run_timestamp ?? 'chưa ghi'} · E8: {item.e8_generated_at_utc ?? 'chưa ghi'}</div>
          <div className="text-xs">Ngày tạo bảng R: {item.created_on ?? 'chưa ghi'}</div>
        </article>
      </div>

      {item.spark_feature_bridge && (
        <section className="surface-card p-4 space-y-2" aria-label="Lineage feature Spark tới R">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="m-0 text-base font-semibold">Liên kết feature Spark → R</h3>
            <StatusChip>XGBoost + R replay PASS</StatusChip>
          </div>
          <p className="m-0 text-sm text-[var(--text-muted)]">
            Feature Spark được đưa trực tiếp qua bundle XGBoost đã khóa và R_A; raw/calibrated scores khớp E1 trên {formatNumber(item.spark_feature_bridge.xgboost_rows_compared)} đơn, hệ số và CI R khớp E8. Đây là replay hồi cứu, không phải đánh giá dự báo độc lập.
          </p>
          <div className="grid grid-cols-1 gap-2 text-xs sm:grid-cols-2">
            <div>Source run: <code className="font-mono">{item.spark_feature_bridge.source_run_id}</code> · version {item.spark_feature_bridge.source_data_version}</div>
            <div>Repair run: <code className="font-mono">{item.spark_feature_bridge.repair_run_id}</code></div>
            <div>Feature run: <code className="font-mono">{item.spark_feature_bridge.feature_run_id}</code></div>
            <div>Số cụm R: {formatNumber(item.spark_feature_bridge.n_clusters)} · parity E1/E8: {item.spark_feature_bridge.r_output_matches_e8_reference && item.spark_feature_bridge.frozen_xgboost_replay_passed ? 'đạt' : 'không đạt'}</div>
          </div>
          <details className="text-xs text-[var(--text-muted)]">
            <summary className="cursor-pointer">Artifact bridge và hash</summary>
            <div className="mt-2 space-y-1">
              <div>SHA-256 source: <code className="font-mono break-all">{item.spark_feature_bridge.source_manifest_sha256}</code></div>
              <div>SHA-256 Spark feature export: <code className="font-mono break-all">{item.spark_feature_bridge.feature_artifact_sha256}</code></div>
              <div>SHA-256 bundle XGBoost: <code className="font-mono break-all">{item.spark_feature_bridge.xgb_bundle_sha256}</code></div>
              <div>Score parity: raw max Δ {item.spark_feature_bridge.xgboost_raw_score_max_abs_difference.toExponential(2)} · calibrated max Δ {item.spark_feature_bridge.xgboost_calibrated_score_max_abs_difference.toExponential(2)}</div>
              {item.spark_feature_bridge.artifact_paths.map((path) => <div key={path}><code className="font-mono">{path}</code></div>)}
            </div>
          </details>
        </section>
      )}

      <div className="surface-card p-4 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="m-0 text-base font-semibold">E1 · So sánh mô hình trên cùng tập test</h3>
          <span className="text-xs text-[var(--text-muted)]">{item.split} / {item.dataset_slice} · nhãn review 1–2 sao · metric hồi cứu</span>
        </div>
        <div tabIndex={0} role="region" aria-label="Metrics E1 theo mô hình" className="table-wrapper">
          <table className="data-table data-table-compact">
            <caption className="visually-hidden">Metrics E1 trên tập test chính</caption>
            <thead>
              <tr>
                <th scope="col">Mô hình / model ID</th>
                <th scope="col" className="col-num">n test</th>
                <th scope="col" className="col-num">n dương</th>
                <th scope="col" className="col-num">Prevalence</th>
                <th scope="col" className="col-num">AP hiệu chỉnh</th>
                <th scope="col" className="col-num">ROC-AUC</th>
                <th scope="col" className="col-num">Precision@5%</th>
                <th scope="col" className="col-num">Recall@5%</th>
                <th scope="col" className="col-num">Brier hiệu chỉnh</th>
                <th scope="col" className="col-num">TP / FP / FN / TN</th>
              </tr>
            </thead>
            <tbody>
              {metrics.map((row: V6ResearchMetric) => (
                <tr key={row.model}>
                  <th scope="row" className="text-xs">
                    <div>{formatModelLabel(row.model, row.model)}</div>
                    <code className="font-mono text-[10px] text-[var(--text-muted)]">{row.model_id ?? 'Model ID chưa ghi'}</code>
                  </th>
                  <td className="tabular-nums col-num">{formatNumber(row.n_test)}</td>
                  <td className="tabular-nums col-num">{formatNumber(row.n_positive)}</td>
                  <td className="tabular-nums col-num">{formatPrevalence(row.prevalence, row.n_positive, row.n_test)}</td>
                  <td className="tabular-nums font-semibold col-num">{formatNumber(row.ap_calibrated, 4)}</td>
                  <td className="tabular-nums col-num">{formatNumber(row.roc_auc, 4)}</td>
                  <td className="tabular-nums col-num">{formatPct(row.precision_at_5pct)}</td>
                  <td className="tabular-nums col-num">{formatPct(row.recall_at_5pct)}</td>
                  <td className="tabular-nums col-num">{formatNumber(row.brier_calibrated, 4)}</td>
                  <td className="tabular-nums text-xs col-num">
                    {formatNumber(row.confusion_matrix.true_positive)} / {formatNumber(row.confusion_matrix.false_positive)} / {formatNumber(row.confusion_matrix.false_negative)} / {formatNumber(row.confusion_matrix.true_negative)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="m-0 text-xs text-[var(--text-muted)]">
          Top‑K dùng {formatNumber(metrics[0]?.top_k_count)} vị trí đầu (5%); confusion matrix dùng threshold ghi trong artifact. Prevalence có dấu † được tính từ số nhãn dương / số mẫu có nhãn khi artifact không ghi trường này; giá trị khác không có trong artifact được để “—”.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <section className="surface-card p-4 space-y-2" aria-label="Khoảng tin cậy E1">
          <h3 className="m-0 text-base font-semibold">E1 · Chênh lệch và CI bootstrap theo cụm</h3>
          <div className="table-wrapper">
            <table className="data-table data-table-compact">
              <caption className="visually-hidden">CI 95% cho chênh lệch XGBoost trừ Logistic</caption>
              <thead><tr><th scope="col">Đại lượng</th><th scope="col" className="col-num">Ước lượng</th><th scope="col" className="col-num">CI 95%</th><th scope="col" className="col-num">Đơn / cụm</th></tr></thead>
              <tbody>
                {ciRows.map((row) => (
                  <tr key={String(row.metric)}>
                    <th scope="row">{metricLabel(row.metric)}</th>
                    <td className="tabular-nums col-num">{formatNumber(row.estimate, 4)}</td>
                    <td className="tabular-nums col-num">{formatCi(row)}</td>
                    <td className="tabular-nums col-num">{formatNumber(row.n_orders)} / {formatNumber(row.n_clusters)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="m-0 text-xs text-[var(--text-muted)]">
            {formatNumber(ciRows[0]?.bootstrap_draws_used)} lần bootstrap; đây là CI hồi cứu và test đã lộ một phần.
          </p>
        </section>

        <section className="surface-card p-4 space-y-2" aria-label="Kết quả hồi quy R E8">
          <h3 className="m-0 text-base font-semibold">E8 · OR hồi quy R_A trên S_A</h3>
          <div className="table-wrapper">
            <table className="data-table data-table-compact">
              <caption className="visually-hidden">Odds ratio E8 với khoảng tin cậy 95 phần trăm</caption>
              <thead><tr><th scope="col">Biến</th><th scope="col" className="col-num">OR</th><th scope="col" className="col-num">CI 95%</th><th scope="col" className="col-num">n</th></tr></thead>
              <tbody>
                {item.r_associations.map((row) => (
                  <tr key={String(row.term)}>
                    <th scope="row" className="font-mono text-xs">{String(row.term ?? '—')}</th>
                    <td className="tabular-nums col-num">{formatNumber(row.odds_ratio, 3)}</td>
                    <td className="tabular-nums col-num">{formatCi(row)}</td>
                    <td className="tabular-nums col-num">{formatNumber(row.n_complete)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <section className="surface-card p-4 space-y-2" aria-label="Tương quan Spearman E8">
        <h3 className="m-0 text-base font-semibold">E8 · Tương quan Spearman</h3>
        <div className="table-wrapper">
          <table className="data-table data-table-compact">
            <caption className="visually-hidden">Tương quan Spearman và CI theo cohort E8</caption>
            <thead><tr><th scope="col">Biến / population</th><th scope="col" className="col-num">ρ</th><th scope="col" className="col-num">CI 95%</th><th scope="col" className="col-num">n</th></tr></thead>
            <tbody>
              {item.r_spearman.map((row) => (
                <tr key={`${String(row.dataset_slice)}-${String(row.feature)}`}>
                  <th scope="row">{String(row.feature ?? '—')} · {String(row.dataset_slice ?? '—')}</th>
                  <td className="tabular-nums col-num">{formatNumber(row.spearman_rho, 3)}</td>
                  <td className="tabular-nums col-num">{formatCi({ ci95_lower: row.ci95_lower, ci95_upper: row.ci95_upper })}</td>
                  <td className="tabular-nums col-num">{formatNumber(row.n_observed)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs leading-relaxed">
        Kết quả này là hồi cứu trên Olist, giao thức chính thức còn draft và tập test đã lộ một phần. Không diễn giải như đánh giá độc lập hoặc hiệu quả dự báo trên đơn Commerce mới.
      </div>
      {(item.e1_run_timestamp === null || item.e8_generated_at_utc === null) && (
        <p className="m-0 text-xs text-[var(--text-muted)]">Artifact run hiện tại thiếu timestamp chính xác ở E1 hoặc E8; runner mới sẽ ghi UTC cho lần chạy tiếp theo. Panel không suy thời gian chạy từ timestamp của file.</p>
      )}
      <details className="text-xs text-[var(--text-muted)]">
        <summary className="cursor-pointer">Artifact và provenance</summary>
        <div className="mt-2 space-y-1">
          <div>SHA-256 protocol: <code className="font-mono">{item.evaluation_protocol_sha256}</code></div>
          <div>SHA-256 bundle: <code className="font-mono">{item.bundle_sha256}</code></div>
          {item.missing_r_artifacts.map((name) => <div key={name}>Thiếu artifact R: <code>{name}</code></div>)}
          {item.artifact_paths.map((path) => <div key={path}><code className="font-mono">{path}</code></div>)}
        </div>
      </details>
    </div>
  )
}

export function V6ResearchPanel() {
  const query = useQuery({
    queryKey: ['v6-research-dashboard'],
    queryFn: apiClient.v6Research,
    staleTime: 5 * 60 * 1000,
  })
  const item = query.data?.items.find((row) => row.kind === 'v6_research_dashboard')

  return (
    <section className="space-y-3" aria-label="Bảng nghiên cứu V6 E1 và E8">
      <div>
        <h2 className="text-lg font-semibold m-0">Bảng nghiên cứu V6 · E1 và thống kê R E8</h2>
        <p className="m-0 mt-1 text-xs text-[var(--text-muted)]">
          Đọc trực tiếp artifact nghiên cứu đã version hóa; không lấy số liệu từ KPI Commerce.
        </p>
      </div>
      {query.isLoading && <div className="surface-card p-4 text-sm text-[var(--text-muted)]">Đang tải artifact V6…</div>}
      {query.isError && <div className="surface-card p-4 text-sm text-rose-700" role="alert">Không tải được artifact nghiên cứu V6.</div>}
      {!query.isLoading && !query.isError && !query.data?.available && (
        <div className="surface-card p-4 text-sm text-[var(--text-muted)]">{query.data?.message ?? 'Chưa có artifact nghiên cứu V6.'}</div>
      )}
      {item && <ResearchArtifact item={item} />}
    </section>
  )
}
