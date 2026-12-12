import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  BarChart3,
  BrainCircuit,
  ChevronDown,
  ChevronRight,
  Database,
  LayoutDashboard,
  Menu,
  Moon,
  PackageSearch,
  Sun,
  X,
} from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { apiClient } from '../api/client'

type ThemeChoice = 'light' | 'dark'

const NAV_ITEMS = [
  { to: '/', label: 'Tổng quan', icon: LayoutDashboard, end: true },
  { to: '/orders', label: 'Khám phá đơn hàng', icon: PackageSearch, end: false },
  { to: '/spark-sql', label: 'Spark SQL & Tuyến giao', icon: BarChart3, end: false },
  { to: '/spark-ui', label: 'Spark History UI', icon: Activity, end: false },
  { to: '/quality', label: 'Chất lượng & MongoDB', icon: Database, end: false },
] as const

const ANALYTICS_SUB_ITEMS = [
  { to: '/analytics/ml-r', label: 'So sánh ML & R' },
  { to: '/analytics/validation', label: 'Kiểm chứng & Hiệu chỉnh' },
  { to: '/analytics/xai', label: 'Giải thích SHAP toàn cục' },
  { to: '/analytics/mapreduce', label: 'Phân tích MapReduce' },
  { to: '/analytics/benchmarks', label: 'Hiệu năng hệ thống' },
  { to: '/analytics/demo', label: 'Demo dự đoán rủi ro' },
] as const

function applyThemeChoice(choice: ThemeChoice) {
  const root = document.documentElement
  root.setAttribute('data-theme', choice)
  const meta = document.querySelector('meta[name="color-scheme"]')
  if (meta) {
    meta.setAttribute('content', choice)
  }
}

export function AppShell({ children }: { children: ReactNode }) {
  const { pathname } = useLocation()
  const isAnalyticsRoute = pathname.startsWith('/analytics')
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [analyticsMenuOpen, setAnalyticsMenuOpen] = useState(true)
  const [prevAnalyticsRoute, setPrevAnalyticsRoute] = useState(isAnalyticsRoute)
  if (isAnalyticsRoute !== prevAnalyticsRoute) {
    setPrevAnalyticsRoute(isAnalyticsRoute)
    if (isAnalyticsRoute) {
      setAnalyticsMenuOpen(true)
    }
  }
  const [theme, setTheme] = useState<ThemeChoice>(() => {
    const saved = localStorage.getItem('olist-theme')
    return saved === 'dark' ? 'dark' : 'light'
  })

  useEffect(() => {
    applyThemeChoice(theme)
    localStorage.setItem('olist-theme', theme)
  }, [theme])

  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === 'olist-theme') {
        setTheme(e.newValue === 'dark' ? 'dark' : 'light')
      }
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  const healthQuery = useQuery({
    queryKey: ['health'],
    queryFn: apiClient.health,
    refetchInterval: 30_000,
    retry: 1,
  })

  const health = healthQuery.data

  const toggleTheme = () => {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))
  }

  const effectiveDark = theme === 'dark'

  return (
    <div className="min-h-dvh flex flex-col">
      <a href="#main-content" className="skip-link visually-hidden">
        Chuyển đến nội dung chính
      </a>

      <header className="sticky top-0 z-30 border-b border-[var(--border-color)] bg-[var(--bg-surface)]/95 backdrop-blur">
        <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              className="inline-flex lg:hidden items-center justify-center rounded-lg border border-[var(--border-color)] p-2 min-h-[40px] min-w-[40px]"
              aria-expanded={mobileMenuOpen}
              aria-controls="primary-navigation"
              aria-label={mobileMenuOpen ? 'Đóng menu điều hướng' : 'Mở menu điều hướng'}
              onClick={() => setMobileMenuOpen((v) => !v)}
            >
              {mobileMenuOpen ? (
                <X className="h-5 w-5" aria-hidden="true" />
              ) : (
                <Menu className="h-5 w-5" aria-hidden="true" />
              )}
            </button>

            <NavLink to="/" className="flex items-center gap-2.5 no-underline text-inherit">
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-[var(--accent)] text-[var(--accent-text)] font-bold">
                OL
              </span>
              <div>
                <div className="text-sm font-bold leading-tight">Olist Analytics</div>
                <div className="text-xs text-[var(--text-muted)]">
                  Phân tích TMĐT Brazil
                </div>
              </div>
            </NavLink>
          </div>

          <div className="flex items-center gap-2.5 flex-wrap">
            {(() => {
              const isConnected = health?.mongodb === 'connected'
              const isError = healthQuery.isError || (health && !isConnected)
              const dotClass = isError
                ? 'bg-rose-500'
                : isConnected
                  ? 'bg-emerald-500'
                  : 'bg-amber-500'
              const label = isError
                ? 'Mất kết nối dữ liệu'
                : isConnected
                  ? 'Hệ thống sẵn sàng'
                  : 'Đang kết nối…'
              return (
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium border ${
                    isError
                      ? 'bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/30'
                      : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)] border-[var(--border-color)]'
                  }`}
                >
                  <span className={`h-2 w-2 rounded-full ${dotClass}`} aria-hidden="true" />
                  <span>{label}</span>
                </span>
              )
            })()}

            <button
              type="button"
              onClick={toggleTheme}
              aria-pressed={effectiveDark}
              aria-label={effectiveDark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium min-h-[36px] cursor-pointer hover:bg-[var(--bg-subtle)]"
            >
              {effectiveDark ? (
                <>
                  <Sun className="h-4 w-4" aria-hidden="true" />
                  <span className="hidden sm:inline">Sáng</span>
                </>
              ) : (
                <>
                  <Moon className="h-4 w-4" aria-hidden="true" />
                  <span className="hidden sm:inline">Tối</span>
                </>
              )}
            </button>
          </div>
        </div>
      </header>

      <div className="mx-auto flex w-full max-w-[1440px] flex-1 gap-6 px-4 py-6 sm:px-6">
        <aside
          id="primary-navigation"
          className={`${
            mobileMenuOpen ? 'block fixed inset-x-4 top-[68px] z-40 shadow-xl' : 'hidden'
          } lg:block lg:static lg:w-60 lg:shrink-0`}
        >
          <nav
            aria-label="Điều hướng chính"
            className="surface-card p-2.5 sticky top-[84px]"
          >
            <ul className="m-0 list-none space-y-1 p-0">
              {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
                <li key={to}>
                  <NavLink
                    to={to}
                    end={end}
                    onClick={() => setMobileMenuOpen(false)}
                    className="nav-link-item flex items-center gap-2.5 rounded-md px-3 py-2.5 text-sm no-underline text-[var(--text-primary)] hover:bg-[var(--bg-subtle)]"
                  >
                    <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>{label}</span>
                  </NavLink>
                </li>
              ))}

              <li>
                <button
                  type="button"
                  aria-expanded={analyticsMenuOpen}
                  aria-controls="analytics-submenu"
                  onClick={() => setAnalyticsMenuOpen((v) => !v)}
                  className={`nav-link-item w-full flex items-center justify-between gap-2 rounded-md px-3 py-2.5 text-sm border-0 bg-transparent cursor-pointer text-left hover:bg-[var(--bg-subtle)] ${
                    isAnalyticsRoute
                      ? 'text-[var(--accent)] font-semibold'
                      : 'text-[var(--text-primary)] font-normal'
                  }`}
                >
                  <span className="flex items-center gap-2.5 min-w-0">
                    <BrainCircuit className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <span className="truncate">Mô hình ML, R &amp; XAI</span>
                  </span>
                  {analyticsMenuOpen ? (
                    <ChevronDown className="h-4 w-4 shrink-0 text-[var(--text-muted)]" aria-hidden="true" />
                  ) : (
                    <ChevronRight className="h-4 w-4 shrink-0 text-[var(--text-muted)]" aria-hidden="true" />
                  )}
                </button>

                {analyticsMenuOpen && (
                  <ul
                    id="analytics-submenu"
                    className="m-0 mt-1 ms-4 border-s border-[var(--border-color)] ps-2 py-0 pe-0 list-none space-y-0.5"
                  >
                    {ANALYTICS_SUB_ITEMS.map((sub) => (
                      <li key={sub.to}>
                        <NavLink
                          to={sub.to}
                          end
                          onClick={() => setMobileMenuOpen(false)}
                          className="nav-sublink-item block rounded-md px-2.5 py-2 text-[13px] leading-snug no-underline text-[var(--text-primary)] hover:bg-[var(--bg-subtle)]"
                        >
                          {sub.label}
                        </NavLink>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            </ul>

            <div className="mt-4 border-t border-[var(--border-color)] pt-3 px-2 text-xs text-[var(--text-muted)]">
              <div>Dữ liệu Olist Brazil (2016–2018)</div>
            </div>
          </nav>
        </aside>

        <main id="main-content" tabIndex={-1} className="min-w-0 flex-1 space-y-6">
          {children}
        </main>
      </div>
    </div>
  )
}
