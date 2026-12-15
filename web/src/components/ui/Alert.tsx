import { AlertCircle, Check, Copy, Info, ShieldAlert } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { cn } from '../../lib/cn'

export type AlertTone = 'error' | 'warning' | 'info'

const TONE_CLASSES: Record<AlertTone, string> = {
  error: 'border-[var(--error-border)] bg-[var(--error-bg)] text-[var(--text-primary)]',
  warning: 'border-[var(--warning-border)] bg-[var(--warning-bg)] text-[var(--warning)]',
  info: 'border-[var(--border-color)] bg-[var(--bg-subtle)] text-[var(--text-muted)]',
}

export function Alert({
  tone = 'error',
  title,
  description,
  correlationId,
  onCopyCorrelationId,
  role = tone === 'error' ? 'alert' : 'status',
  className,
  children,
}: {
  tone?: AlertTone
  title?: string
  description?: string
  correlationId?: string | null
  onCopyCorrelationId?: (id: string) => void
  role?: 'alert' | 'status'
  className?: string
  children?: ReactNode
}) {
  const [copied, setCopied] = useState(false)

  const handleCopy = async () => {
    if (!correlationId) return
    try {
      await navigator.clipboard.writeText(correlationId)
    } catch {
      /* clipboard permission unavailable */
    }
    setCopied(true)
    onCopyCorrelationId?.(correlationId)
    window.setTimeout(() => setCopied(false), 1800)
  }

  const Icon = tone === 'error' ? AlertCircle : tone === 'warning' ? ShieldAlert : Info

  return (
    <div
      role={role}
      className={cn('rounded-xl border p-3.5 space-y-2 text-xs', TONE_CLASSES[tone], className)}
    >
      <div className="flex items-start gap-2.5">
        <Icon
          aria-hidden="true"
          className={cn(
            'mt-0.5 h-[18px] w-[18px] shrink-0',
            tone === 'error' && 'text-[var(--error)]',
          )}
        />
        <div className="min-w-0 space-y-1">
          {title ? (
            <div
              className={cn(
                'font-bold',
                tone === 'error' ? 'text-[var(--error-fg)]' : 'text-inherit',
              )}
            >
              {title}
            </div>
          ) : null}
          {description ? (
            <p className="m-0 leading-relaxed text-[var(--text-primary)]">{description}</p>
          ) : null}
          {children}
        </div>
      </div>

      {correlationId ? (
        <div className="flex flex-wrap items-center justify-between gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-2.5 py-1.5">
          <span className="font-mono text-xs text-[var(--text-muted)]">
            Mã hỗ trợ: <span className="font-semibold text-[var(--text-primary)]">{correlationId}</span>
          </span>
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs font-semibold text-[var(--accent)] hover:bg-[var(--bg-subtle)] cursor-pointer border-0 bg-transparent shrink-0"
          >
            {copied ? (
              <Check className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <Copy className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>{copied ? 'Đã sao chép' : 'Sao chép'}</span>
          </button>
        </div>
      ) : null}
    </div>
  )
}
