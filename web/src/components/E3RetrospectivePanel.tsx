import type { ArtifactStatusResponse } from '../types/api'

type JsonRec = Record<string, unknown>

interface E3RetrospectivePanelProps {
  data?: ArtifactStatusResponse
}

const variantLabels: Record<string, string> = {
  a_core: 'A_core',
  a_extended: 'A_extended',
  a_core_plus_eta: 'A_core + ETA',
  a_extended_plus_eta: 'A_extended + ETA',
  a_extended_without_basket_composition: 'A_extended − Basket',
  a_extended_without_calendar: 'A_extended − Calendar',
  a_extended_without_geography: 'A_extended − Geography',
  a_extended_without_product_catalog: 'A_extended − Product catalog',
  a_extended_without_transaction_value: 'A_extended − Transaction value',
}

function metric(value: unknown, digits = 4): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—'
}

function count(value: unknown): string {
  return typeof value === 'number' && Number.isFinite(value)
    ? value.toLocaleString('vi-VN')
    : '—'
}

export function E3RetrospectivePanel({ data }: E3RetrospectivePanelProps) {
  const item = (data?.items?.[0] as JsonRec | undefined) ?? undefined
  if (!data?.available || !item) {
    return (
      <section aria-label="E3 V6 hồi cứu" className="surface-card p-5 text-sm text-[var(--text-muted)]">
        <h2 className="text-base font-semibold text-[var(--text-primary)] m-0 mb-2">E3 · Ablation hồi cứu V6</h2>
        {data?.message ?? 'Chưa có E3 retrospective artifact khớp nguồn Olist đã duyệt.'}
      </section>
    )
  }

  const cohort = (item.cohort as JsonRec | undefined) ?? {}
  const reproduction = (item.a_core_score_reproduction as JsonRec | undefined) ?? {}
  const groups = (item.groups as JsonRec[] | undefined) ?? []
  const intervals = (item.ap_cluster_intervals as JsonRec[] | undefined) ?? []
  const intervalByVariant = new Map(
    intervals.map((row) => [String(row.right_variant), row]),
  )

  return (
    <section aria-label="E3 V6 hồi cứu" className="surface-card p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold m-0">E3 · Ablation và độ nhạy ETA</h2>
          <p className="text-sm text-[var(--text-muted)] m-0 mt-1">
            S_A · H={String(item.H_primary_days ?? '—')} ngày · {String(cohort.scenario ?? 'cohort chưa rõ')}
          </p>
        </div>
        <span className="rounded-full border border-amber-300 bg-amber-50 px-3 py-1 text-xs font-semibold text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
          RETROSPECTIVE_OBSERVATION_PROXY
        </span>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <article className="surface-card p-3">
          <div className="text-xs text-[var(--text-muted)]">Đơn có nhãn</div>
          <div className="mt-1 font-semibold tabular-nums">{count(cohort.n_orders)}</div>
        </article>
        <article className="surface-card p-3">
          <div className="text-xs text-[var(--text-muted)]">Nhãn 1–2 sao</div>
          <div className="mt-1 font-semibold tabular-nums">{count(cohort.n_positive)}</div>
        </article>
        <article className="surface-card p-3">
          <div className="text-xs text-[var(--text-muted)]">Prevalence</div>
          <div className="mt-1 font-semibold tabular-nums">
            {typeof cohort.prevalence === 'number' ? `${(cohort.prevalence * 100).toFixed(2)}%` : '—'}
          </div>
        </article>
        <article className="surface-card p-3">
          <div className="text-xs text-[var(--text-muted)]">A_core score so với E1</div>
          <div className="mt-1 font-semibold tabular-nums">
            max Δ = {Number(reproduction.max_abs_raw_score_difference ?? Number.NaN).toExponential(1)}
          </div>
        </article>
      </div>

      <div tabIndex={0} role="region" aria-label="Kết quả E3 retrospective theo biến thể" className="table-wrapper">
        <table className="data-table data-table-compact">
          <caption className="visually-hidden">Metric E3 V6 hồi cứu theo biến thể đặc trưng</caption>
          <thead>
            <tr>
              <th scope="col">Biến thể</th>
              <th scope="col" className="col-num">AP</th>
              <th scope="col" className="col-num">Recall@5%</th>
              <th scope="col" className="col-num">ΔAP</th>
              <th scope="col">CI bootstrap cụm 95% cho ΔAP</th>
            </tr>
          </thead>
          <tbody>
            {groups.map((row) => {
              const variant = String(row.variant ?? '')
              const interval = intervalByVariant.get(variant)
              const delta = row.delta_ap_vs_reference
              return (
                <tr key={variant}>
                  <th scope="row" className="font-medium">{variantLabels[variant] ?? variant}</th>
                  <td className="col-num tabular-nums">{metric(row.average_precision)}</td>
                  <td className="col-num tabular-nums">{metric(row.recall_at_5pct)}</td>
                  <td className="col-num tabular-nums">
                    {typeof delta === 'number' ? `${delta >= 0 ? '+' : ''}${metric(delta)}` : '—'}
                  </td>
                  <td className="tabular-nums text-xs">
                    {interval
                      ? `[${metric(interval.ci95_lower)}, ${metric(interval.ci95_upper)}]`
                      : '—'}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-100">
        <p className="m-0 font-semibold">Giới hạn diễn giải</p>
        <p className="m-0 mt-1">{String(item.warning ?? data.message)}</p>
        <p className="m-0 mt-1 text-xs">Protocol: {String(item.formal_protocol_lock_status ?? '—')} · Test: {String(item.test_independence_status ?? '—')} · Chọn candidate trên val_tune.</p>
      </div>
      <p className="m-0 text-xs text-[var(--text-muted)]">E4, E6 và E7 chưa có artifact V6 cùng lineage để hiển thị trong phần này.</p>
    </section>
  )
}
