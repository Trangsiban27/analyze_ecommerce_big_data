import type { ReactNode } from 'react'
import { cn } from '../../lib/cn'

export type BadgeTone = 'neutral' | 'success' | 'warning' | 'error' | 'accent'

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: 'border-[var(--border-color)] bg-[var(--bg-subtle)] text-[var(--text-muted)]',
  success: 'border-[var(--success-border)] bg-[var(--success-bg)] text-[var(--success)]',
  warning: 'border-[var(--warning-border)] bg-[var(--warning-bg)] text-[var(--warning)]',
  error: 'border-[var(--error-border)] bg-[var(--error-bg)] text-[var(--error-fg)]',
  accent: 'border-[var(--accent)]/35 bg-[var(--bg-subtle)] text-[var(--accent)]',
}

export function Badge({
  tone = 'neutral',
  className,
  children,
}: {
  tone?: BadgeTone
  className?: string
  children: ReactNode
}) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold leading-tight whitespace-nowrap',
        TONE_CLASSES[tone],
        className,
      )}
    >
      {children}
    </span>
  )
}
