import { forwardRef, type ButtonHTMLAttributes } from 'react'
import { cn } from '../../lib/cn'

export type ButtonVariant = 'default' | 'outline' | 'secondary' | 'destructive' | 'ghost'
export type ButtonSize = 'default' | 'sm' | 'icon'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
  isLoading?: boolean
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  default: 'sh-btn sh-btn-primary',
  outline: 'sh-btn sh-btn-outline',
  secondary: 'sh-btn sh-btn-secondary',
  destructive: 'sh-btn sh-btn-destructive',
  ghost:
    'inline-flex items-center justify-center gap-1.5 rounded-md border-0 bg-transparent text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] cursor-pointer font-semibold',
}

const SIZE_CLASSES: Record<ButtonSize, string> = {
  default: '',
  sm: 'min-block-size-[2.25rem] px-3 py-1.5 text-xs',
  icon: 'min-block-size-[2.75rem] min-inline-size-[2.75rem] p-0',
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = 'default', size = 'default', isLoading = false, disabled, className, children, ...props },
  ref,
) {
  return (
    <button
      ref={ref}
      disabled={disabled || isLoading}
      aria-busy={isLoading ? 'true' : undefined}
      className={cn(VARIANT_CLASSES[variant], SIZE_CLASSES[size], className)}
      {...props}
    >
      {children}
    </button>
  )
})
