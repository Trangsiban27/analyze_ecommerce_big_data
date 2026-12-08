import * as echarts from 'echarts'
import type { EChartsOption } from 'echarts'
import { useEffect, useRef, useState, type ReactNode } from 'react'

function resolveIsDark(): boolean {
  return document.documentElement.getAttribute('data-theme') === 'dark'
}

interface EChartBoxProps {
  option: EChartsOption
  title: string
  caption?: string
  height?: number
  variant?: 'card' | 'plain'
  headerRight?: ReactNode
}

export function EChartBox({
  option,
  title,
  caption,
  height = 340,
  variant = 'card',
  headerRight,
}: EChartBoxProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const chartRef = useRef<echarts.ECharts | null>(null)
  const [isDark, setIsDark] = useState<boolean>(() => resolveIsDark())

  useEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => setIsDark(resolveIsDark())
    media.addEventListener('change', onChange)

    const observer = new MutationObserver(onChange)
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme'],
    })

    return () => {
      media.removeEventListener('change', onChange)
      observer.disconnect()
    }
  }, [])

  useEffect(() => {
    const node = containerRef.current
    if (!node) return

    const instance = echarts.init(node, isDark ? 'dark' : undefined)
    chartRef.current = instance

    const ro = new ResizeObserver(() => {
      instance.resize()
    })
    ro.observe(node)

    return () => {
      ro.disconnect()
      instance.dispose()
      chartRef.current = null
    }
  }, [isDark])

  useEffect(() => {
    if (!chartRef.current) return
    chartRef.current.setOption(
      {
        backgroundColor: 'transparent',
        ...option,
      },
      true,
    )
  }, [option, isDark])

  return (
    <figure
      className={
        variant === 'card'
          ? 'surface-card p-4 m-0'
          : 'rounded-xl bg-[var(--bg-subtle)]/40 p-3.5 m-0'
      }
    >
      {headerRight ? (
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold m-0">{title}</h3>
          {headerRight}
        </div>
      ) : (
        <h3 className="mb-2 text-sm font-semibold m-0">{title}</h3>
      )}
      <div
        ref={containerRef}
        role="img"
        aria-label={title}
        style={{ height: `${height}px`, width: '100%' }}
      />
      {caption && (
        <figcaption className="mt-2 text-xs text-[var(--text-muted)]">
          {caption}
        </figcaption>
      )}
    </figure>
  )
}
