import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  BarChart3,
  BrainCircuit,
  Database,
  LayoutDashboard,
  Menu,
  Moon,
  PackageSearch,
  ShieldCheck,
  Sun,
  X,
} from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { NavLink } from 'react-router-dom'
import { apiClient } from '../api/client'

type ThemeChoice = 'light' | 'dark'

const NAV_ITEMS = [
  { to: '/', label: 'Tổng quan', icon: LayoutDashboard, end: true },
  { to: '/orders', label: 'Khám phá đơn hàng', icon: PackageSearch, end: false },
  { to: '/spark-sql', label: 'Spark SQL & Tuyến giao', icon: BarChart3, end: false },
  { to: '/quality', label: 'Chất lượng & MongoDB', icon: Database, end: false },
  { to: '/analytics', label: 'Mô hình ML, R & XAI', icon: BrainCircuit, end: false },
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
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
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
                <div className="text-sm font-bold leading-tight">Olist Big Data</div>
                <div className="text-xs text-[var(--text-muted)]">
                  MongoDB · PySpark · FastAPI · React
                </div>
              </div>
            </NavLink>
          </div>

          <div className="flex items-center gap-2.5 flex-wrap">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium border ${
                health?.mongodb === 'connected'
                  ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
                  : 'bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/30'
              }`}
            >
              <Database className="h-3.5 w-3.5" aria-hidden="true" />
              <span>
                MongoDB: {health ? (health.mongodb === 'connected' ? 'Kết nối' : 'Mất kết nối') : 'Đang kiểm tra'}
              </span>
            </span>

            <span
              className={`hidden sm:inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium border ${
                health?.redis === 'connected'
                  ? 'bg-teal-500/10 text-teal-700 dark:text-teal-300 border-teal-500/30'
                  : 'bg-amber-500/10 text-amber-800 dark:text-amber-300 border-amber-500/30'
              }`}
            >
              <Activity className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Redis: {health?.redis === 'connected' ? 'Bật' : 'Dự phòng DB'}</span>
            </span>

            <span className="hidden md:inline-flex items-center gap-1 rounded-full bg-[var(--bg-subtle)] px-2.5 py-1 text-xs font-medium border border-[var(--border-color)]">
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Read-only API</span>
            </span>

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
            </ul>

            <div className="mt-4 border-t border-[var(--border-color)] pt-3 px-2 text-xs text-[var(--text-muted)] space-y-1">
              <div>Phiên bản dữ liệu: v{health?.data_version ?? '1'}</div>
              <div>Bộ dữ liệu Olist Brazil (2016–2018)</div>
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
