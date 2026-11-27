import { AlertTriangle, CheckCircle2, Clock, HelpCircle, Star } from 'lucide-react'

export function DeliveryStatusBadge({
  isLate,
  delayDays,
}: {
  isLate: number | null | undefined
  delayDays?: number | null
}) {
  if (isLate === 1) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2.5 py-0.5 text-xs font-medium text-rose-700 dark:text-rose-300 border border-rose-500/30">
        <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
        <span>
          Trễ hạn{delayDays !== null && delayDays !== undefined ? ` (+${delayDays}d)` : ''}
        </span>
      </span>
    )
  }
  if (isLate === 0) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-300 border border-emerald-500/30">
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        <span>Đúng hạn</span>
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-slate-500/15 px-2.5 py-0.5 text-xs font-medium text-slate-700 dark:text-slate-300 border border-slate-500/30">
      <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
      <span>Thiếu ngày</span>
    </span>
  )
}

export function ReviewScoreBadge({ score }: { score: number | null | undefined }) {
  if (score === null || score === undefined) {
    return <span className="text-xs text-[var(--text-muted)]">Chưa đánh giá</span>
  }
  const tone =
    score <= 2
      ? 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30'
      : score === 3
        ? 'bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/30'
        : 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'

  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold border tabular-nums ${tone}`}
    >
      <Star className="h-3 w-3 fill-current" aria-hidden="true" />
      <span>{score} / 5</span>
    </span>
  )
}

export function CacheStatusPill({ cached }: { cached?: boolean }) {
  if (!cached) return null
  return (
    <span className="inline-flex items-center gap-1 rounded-md bg-teal-500/10 px-2 py-0.5 text-xs font-medium text-teal-700 dark:text-teal-300 border border-teal-500/25">
      <Clock className="h-3 w-3" aria-hidden="true" />
      <span>Redis Cache</span>
    </span>
  )
}
