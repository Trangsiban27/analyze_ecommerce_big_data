import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  ChartNoAxesCombined,
  Database,
  LogOut,
  Menu,
  Moon,
  PackageSearch,
  ShoppingBag,
  Sun,
  UserCheck,
  X,
} from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { apiClient } from '../api/client'
import { COMMERCE, commerceLoginUrl } from '../api/commerce'
import { useAuth } from '../hooks/useAuth'

const NAV_ITEMS = [
  { to: '/catalog', label: 'Sản phẩm và tồn kho', icon: ShoppingBag },
  { to: '/customers', label: 'Khách hàng', icon: UserCheck },
  { to: '/commerce-orders', label: 'Đơn Commerce', icon: PackageSearch },
  { to: '/commerce-risk', label: 'Rủi ro đơn Commerce', icon: ChartNoAxesCombined },
  { to: '/commerce-monitoring', label: 'Giám sát Commerce', icon: Activity },
  { to: '/source-review', label: 'Duyệt nguồn Olist', icon: Database },
] as const

const RESEARCH_NAV_ITEMS = [
  { to: '/research/dashboard', label: 'Tổng quan Olist', icon: ChartNoAxesCombined },
  { to: '/research/analytics/ml-r', label: 'So sánh ML & R', icon: Activity },
  { to: '/research/orders', label: 'Khám phá đơn Olist', icon: PackageSearch },
  { to: '/research/analytics/validation', label: 'Kiểm chứng & Hiệu chỉnh', icon: Activity },
  { to: '/research/analytics/xai', label: 'Giải thích SHAP', icon: Database },
  { to: '/research/analytics/mapreduce', label: 'Phân tích MapReduce', icon: PackageSearch },
  { to: '/research/analytics/benchmarks', label: 'Hiệu năng hệ thống', icon: ShoppingBag },
  { to: '/research/analytics/demo', label: 'Demo dự đoán rủi ro', icon: UserCheck },
] as const

export function AppShell({ children, workspace = 'admin' }: { children: ReactNode; workspace?: 'admin' | 'research' }) {
  const navigate = useNavigate()
  const { theme, toggleTheme, session, logout } = useAuth()
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const isResearchWorkspace = workspace === 'research'
  const navItems = isResearchWorkspace ? RESEARCH_NAV_ITEMS : NAV_ITEMS

  useEffect(() => {
    document.title = isResearchWorkspace ? 'Olist — Không gian nghiên cứu' : 'Olist Seller Center — Quản trị vận hành'
  }, [isResearchWorkspace])

  const healthQuery = useQuery({
    queryKey: ['health'],
    queryFn: apiClient.health,
    refetchInterval: 30_000,
    retry: 1,
  })

  const health = healthQuery.data

  const effectiveDark = theme === 'dark'

  return (
    <div className="min-h-dvh flex flex-col">
      <a href="#main-content" className="skip-link visually-hidden">
        Chuyển đến nội dung chính
      </a>

      <header className="sticky top-0 z-30 border-b border-[var(--border-color)] bg-[var(--bg-surface)]/95 backdrop-blur">
        <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            {(COMMERCE || isResearchWorkspace) && (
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
            )}

            <NavLink to={isResearchWorkspace ? '/research/dashboard' : '/'} className="flex items-center gap-2.5 text-inherit no-underline">
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-[var(--accent)] text-[var(--accent-text)] font-bold">
                OL
              </span>
              <div>
                <div className="text-sm font-bold leading-tight">Olist Seller Center</div>
                <div className="text-xs text-[var(--text-muted)]">
                  {isResearchWorkspace ? 'Không gian nghiên cứu & phân tích' : 'Quản trị vận hành & đơn hàng'}
                </div>
              </div>
            </NavLink>
          </div>

          <div className="flex items-center gap-2.5 flex-wrap">
            {(() => {
              const isConnected = health?.mongodb === 'connected'
              const isDatabaseUnavailable = Boolean(health && !isConnected)
              const isError = healthQuery.isError || isDatabaseUnavailable
              const dotClass = isError
                ? 'bg-rose-500'
                : isConnected
                  ? 'bg-emerald-500'
                  : 'bg-amber-500'
              const label = healthQuery.isError
                ? 'Không kiểm tra được MongoDB'
                : isDatabaseUnavailable
                  ? 'MongoDB gián đoạn'
                : isConnected
                  ? 'MongoDB sẵn sàng'
                  : 'Đang kiểm tra MongoDB…'
              return (
                <span
                  title="Trạng thái này chỉ kiểm tra kết nối MongoDB của API phân tích."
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

            {!isResearchWorkspace && COMMERCE ? (
              <a href="/shop/" className="sh-btn sh-btn-outline hidden sm:inline-flex text-xs no-underline">
                <ShoppingBag className="h-3.5 w-3.5" aria-hidden="true" /> Xem cửa hàng
              </a>
            ) : !isResearchWorkspace ? (
              <Link to="/shop" className="sh-btn sh-btn-outline hidden sm:inline-flex text-xs no-underline">
                <ShoppingBag className="h-3.5 w-3.5" aria-hidden="true" /> Xem cửa hàng
              </Link>
            ) : null}

            {session ? (
              <div className="inline-flex items-center gap-1.5">
                <span className="hidden md:inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-primary)] min-h-[36px]">
                  <UserCheck className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
                  <span>{session.user.name}</span>
                </span>
                <button
                  type="button"
                  onClick={async () => {
                    await logout()
                    if (COMMERCE) window.location.replace(commerceLoginUrl('admin'))
                    else navigate('/login?portal=admin', { replace: true })
                  }}
                  aria-label={isResearchWorkspace ? 'Đăng xuất khỏi phiên Nghiên cứu' : 'Đăng xuất khỏi phiên Quản trị'}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs font-medium min-h-[36px] cursor-pointer hover:bg-[var(--bg-subtle)]"
                >
                  <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                  <span className="hidden sm:inline">Đăng xuất</span>
                </button>
              </div>
            ) : null}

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
        {(COMMERCE || isResearchWorkspace) && (
          <aside
            id="primary-navigation"
            className={`${
              mobileMenuOpen ? 'block fixed inset-x-4 top-[68px] z-40 shadow-xl' : 'hidden'
            } lg:block lg:static lg:w-60 lg:shrink-0`}
          >
            <nav aria-label={isResearchWorkspace ? 'Điều hướng nghiên cứu' : 'Điều hướng chính'} className="surface-card p-2.5 sticky top-[84px]">
              <ul className="m-0 list-none space-y-1 p-0">
                {navItems.map(({ to, label, icon: Icon }) => (
                  <li key={to}>
                    <NavLink
                      to={to}
                      onClick={() => setMobileMenuOpen(false)}
                      className="nav-link-item flex items-center gap-2.5 rounded-md px-3 py-2.5 text-sm no-underline text-[var(--text-primary)] hover:bg-[var(--bg-subtle)]"
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>{label}</span>
                    </NavLink>
                  </li>
                ))}
              </ul>
            </nav>
          </aside>
        )}

        <main id="main-content" tabIndex={-1} className="min-w-0 flex-1 space-y-6">
          {children}
        </main>
      </div>
    </div>
  )
}
