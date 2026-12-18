import type { ArtifactStatusResponse } from '../types/api'

type JsonRec = Record<string, unknown>

interface E11SeedStabilityPanelProps {
  data?: ArtifactStatusResponse
}

function metric(value: unknown, digits = 4): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—'
}

export function E11SeedStabilityPanel({ data }: E11SeedStabilityPanelProps) {
  const item = (data?.items?.[0] as JsonRec | undefined) ?? undefined
  if (!data?.available || !item) {
    return (
      <section aria-label="E11 seed stability phát triển" className="surface-card p-5 text-sm text-[var(--text-muted)]">
        <h2 className="text-base font-semibold text-[var(--text-primary)] m-0 mb-2">E11 · Độ ổn định SHAP theo seed</h2>
        {data?.message ?? 'Chưa có E11 seed-stability artifact khớp nguồn Olist đã duyệt.'}
      </section>
    )
  }

  const ap = (item.val_tune_ap as JsonRec | undefined) ?? {}
  const ranks = (item.rank_stability as JsonRec | undefined) ?? {}
  const shap = (item.shap as JsonRec | undefined) ?? {}
  const groups = (item.groups as JsonRec[] | undefined) ?? []

  return (
    <section aria-label="E11 seed stability phát triển" className="surface-card p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold m-0">E11 · Độ ổn định grouped SHAP theo seed</h2>
          <p className="text-sm text-[var(--text-muted)] m-0 mt-1">
            H={String(item.H_primary_days ?? '—')} ngày · {Array.isArray(item.seeds) ? item.seeds.length : '—'} seed · train/val_tune
          </p>
        </div>
        <span className="rounded-full border border-sky-300 bg-sky-50 px-3 py-1 text-xs font-semibold text-sky-900 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-200">
          DEVELOPMENT_ONLY
        </span>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <article className="surface-card p-3">
          <div className="text-xs text-[var(--text-muted)]">AP val_tune trung bình ± SD</div>
          <div className="mt-1 font-semibold tabular-nums">{metric(ap.mean)} ± {metric(ap.sd)}</div>
        </article>
        <article className="surface-card p-3">
          <div className="text-xs text-[var(--text-muted)]">AP min–max</div>
          <div className="mt-1 font-semibold tabular-nums">{metric(ap.min)}–{metric(ap.max)}</div>
        </article>
        <article className="surface-card p-3">
          <div className="text-xs text-[var(--text-muted)]">Spearman thứ hạng nhóm SHAP</div>
          <div className="mt-1 font-semibold tabular-nums">median {metric(ranks.median_pairwise_spearman, 3)}</div>
          <div className="text-xs tabular-nums">P5–P95: {metric(ranks.p05, 3)}–{metric(ranks.p95, 3)}</div>
        </article>
        <article className="surface-card p-3">
          <div className="text-xs text-[var(--text-muted)]">SHAP cộng tính raw margin</div>
          <div className="mt-1 font-semibold tabular-nums">max {Number(shap.max_additivity_residual ?? Number.NaN).toExponential(2)}</div>
          <div className="text-xs tabular-nums">{String(shap.n_additivity_violations ?? '—')} vi phạm / tol {Number(shap.tolerance ?? Number.NaN).toExponential(0)}</div>
        </article>
      </div>

      <div tabIndex={0} role="region" aria-label="Độ quan trọng SHAP theo nhóm và seed" className="table-wrapper">
        <table className="data-table data-table-compact">
          <caption className="visually-hidden">Ổn định mức SHAP trung bình theo nhóm đặc trưng</caption>
          <thead>
            <tr>
              <th scope="col">Nhóm đặc trưng</th>
              <th scope="col" className="col-num">Mean |SHAP|</th>
              <th scope="col" className="col-num">SD theo seed</th>
              <th scope="col" className="col-num">Hạng trung bình</th>
              <th scope="col" className="col-num">Khoảng hạng</th>
            </tr>
          </thead>
          <tbody>
            {groups.map((row) => (
              <tr key={String(row.group)}>
                <th scope="row" className="font-medium">{String(row.group ?? '—')}</th>
                <td className="col-num tabular-nums">{metric(row.mean_group_shap, 6)}</td>
                <td className="col-num tabular-nums">{metric(row.sd_group_shap, 6)}</td>
                <td className="col-num tabular-nums">{metric(row.mean_rank, 2)}</td>
                <td className="col-num tabular-nums">{String(row.min_rank ?? '—')}–{String(row.max_rank ?? '—')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="rounded-lg border border-sky-200 bg-sky-50 p-3 text-sm text-sky-950 dark:border-sky-900 dark:bg-sky-950/30 dark:text-sky-100">
        <p className="m-0 font-semibold">Phạm vi bằng chứng</p>
        <p className="m-0 mt-1">{String(item.warning ?? data.message)}</p>
        <p className="m-0 mt-1 text-xs">Test labels: không đọc · Test metrics: không tính · Protocol: {String(item.protocol_lock_status ?? '—')} · Test exposure lịch sử: {String(item.test_independence_status ?? '—')}.</p>
      </div>
    </section>
  )
}
