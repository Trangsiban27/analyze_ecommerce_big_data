import * as echarts from 'echarts'
import type { EChartsOption } from 'echarts'
import { useEffect, useRef, useState } from 'react'

function resolveIsDark(): boolean {
  const attr = document.documentElement.getAttribute('data-theme')
  if (attr === 'dark') return true
  if (attr === 'light') return false
  return window.matchMedia('(prefers-color-scheme: dark)').matches
}

interface EChartBoxProps {
  option: EChartsOption
  title: string
  caption: string
  height?: number
}

export function EChartBox({ option, title, caption, height = 340 }: EChartBoxProps) {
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
    <figure className="surface-card p-4 m-0">
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold m-0">{title}</h3>
      </div>
      <div
        ref={containerRef}
        role="img"
        aria-label={title}
        style={{ height: `${height}px`, width: '100%' }}
      />
      <figcaption className="mt-2 text-xs text-[var(--text-muted)]">
        {caption}
      </figcaption>
    </figure>
  )
}
