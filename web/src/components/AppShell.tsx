import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  ChartNoAxesCombined,
  Database,
  FileDown,
  FolderTree,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  PackageSearch,
  Plus,
  ShoppingBag,
  Star,
  Store,
  Sun,
  TicketPercent,
  UserCheck,
  X,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { apiClient } from '../api/client'
import { COMMERCE, commerceLoginUrl } from '../api/commerce'
import { useAuth } from '../hooks/useAuth'
import {
  OPTIONAL_ADMIN_MODULES,
  useAdminModules,
  type OptionalModuleKey,
} from '../lib/adminModules'
import { Badge } from './ui/Badge'
import { Button } from './ui/Button'

const OPTIONAL_ICONS: Record<OptionalModuleKey, LucideIcon> = {
  categories: FolderTree,
  sellers: Store,
  reports: FileDown,
  promotions: TicketPercent,
  reviews: Star,
}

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

export function AppShell({
  children,
  workspace = 'admin',
}: {
  children: ReactNode
  workspace?: 'admin' | 'research'
}) {
  const navigate = useNavigate()
  const { theme, toggleTheme, session, logout } = useAuth()
  const { enabled: enabledModules, toggleModule } = useAdminModules()
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const modulesDialogRef = useRef<HTMLDialogElement>(null)
  const modulesTitleId = useId()
  const isResearchWorkspace = workspace === 'research'

  useEffect(() => {
    document.title = isResearchWorkspace
      ? 'Olist — Không gian nghiên cứu'
      : 'Olist Seller Center — Quản trị vận hành'
  }, [isResearchWorkspace])

  const healthQuery = useQuery({
    queryKey: ['health'],
    queryFn: apiClient.health,
    refetchInterval: 30_000,
    retry: 1,
  })

  const health = healthQuery.data
  const effectiveDark = theme === 'dark'

  const openModuleManager = () => {
    setMobileMenuOpen(false)
    modulesDialogRef.current?.showModal()
  }

  const renderAdminNavItem = (
    to: string,
    label: string,
    Icon: LucideIcon,
    badge?: { text: string; tone: 'neutral' | 'success' | 'warning' | 'error' | 'accent' },
  ) => (
    <li key={to}>
      <NavLink
        to={to}
        onClick={() => setMobileMenuOpen(false)}
        className="nav-link-item flex items-center justify-between gap-2 rounded-md px-3 py-2 text-[13px] no-underline text-[var(--text-primary)] hover:bg-[var(--bg-subtle)]"
      >
        <span className="flex items-center gap-2.5 min-w-0">
          <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="truncate">{label}</span>
        </span>
        {badge ? (
          <Badge tone={badge.tone} className="px-1.5 py-0 text-[10px]">
            {badge.text}
          </Badge>
        ) : null}
      </NavLink>
    </li>
  )

  const optionalInGroup = (group: 'operations' | 'growth' | 'system') =>
    OPTIONAL_ADMIN_MODULES.filter((mod) => mod.group === group && enabledModules[mod.key])

  return (
    <div className="min-h-dvh flex flex-col">
      <a href="#main-content" className="skip-link visually-hidden">
        Chuyển đến nội dung chính
      </a>

      <header className="sticky top-0 z-30 border-b border-[var(--border-color)] bg-[var(--bg-surface)]/95 backdrop-blur">
        <div className="mx-auto flex max-w-[1520px] items-center justify-between gap-4 px-4 py-2.5 sm:px-6">
          <div className="flex items-center gap-3">
            {(COMMERCE || isResearchWorkspace) && (
              <button
                type="button"
                className="inline-flex lg:hidden items-center justify-center rounded-lg border border-[var(--border-color)] p-2 min-h-[38px] min-w-[38px]"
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

            <NavLink
              to={isResearchWorkspace ? '/research/dashboard' : COMMERCE ? '/dashboard' : '/'}
              className="flex items-center gap-2.5 text-inherit no-underline"
            >
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-[var(--accent)] text-[var(--accent-text)] font-bold text-sm">
                OL
              </span>
              <div>
                <div className="text-sm font-bold leading-tight">Olist Seller Center</div>
                <div className="text-[11px] text-[var(--text-muted)]">
                  {isResearchWorkspace
                    ? 'Không gian nghiên cứu & phân tích'
                    : 'Quản trị vận hành & đơn hàng'}
                </div>
              </div>
            </NavLink>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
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
                    : 'Đang kiểm tra…'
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

            {!isResearchWorkspace && COMMERCE && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="hidden sm:inline-flex"
                onClick={openModuleManager}
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Quản lý module</span>
              </Button>
            )}

            {!isResearchWorkspace && COMMERCE ? (
              <a
                href="/shop/"
                className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs font-semibold text-[var(--text-primary)] no-underline min-h-[34px] hover:bg-[var(--bg-subtle)]"
              >
                <ShoppingBag className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">Xem cửa hàng</span>
              </a>
            ) : !isResearchWorkspace ? (
              <Link
                to="/shop"
                className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs font-semibold text-[var(--text-primary)] no-underline min-h-[34px] hover:bg-[var(--bg-subtle)]"
              >
                <ShoppingBag className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">Xem cửa hàng</span>
              </Link>
            ) : null}

            {session ? (
              <div className="inline-flex items-center gap-1.5">
                <span className="hidden md:inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-primary)] min-h-[34px]">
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
                  aria-label={
                    isResearchWorkspace
                      ? 'Đăng xuất khỏi phiên Nghiên cứu'
                      : 'Đăng xuất khỏi phiên Quản trị'
                  }
                  className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs font-medium min-h-[34px] cursor-pointer hover:bg-[var(--bg-subtle)]"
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
              aria-label={
                effectiveDark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'
              }
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs font-medium min-h-[34px] cursor-pointer hover:bg-[var(--bg-subtle)]"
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

      <div className="mx-auto flex w-full max-w-[1520px] flex-1 gap-5 px-4 py-5 sm:px-6">
        {(COMMERCE || isResearchWorkspace) && (
          <aside
            id="primary-navigation"
            className={`${
              mobileMenuOpen ? 'block fixed inset-x-4 top-[64px] z-40 shadow-xl' : 'hidden'
            } lg:block lg:static lg:w-64 lg:shrink-0`}
          >
            <nav
              aria-label={isResearchWorkspace ? 'Điều hướng nghiên cứu' : 'Điều hướng chính'}
              className="surface-card sticky top-[76px] p-2.5 space-y-3"
            >
              {isResearchWorkspace ? (
                <ul className="m-0 list-none space-y-1 p-0">
                  {RESEARCH_NAV_ITEMS.map(({ to, label, icon }) =>
                    renderAdminNavItem(to, label, icon),
                  )}
                </ul>
              ) : (
                <>
                  <ul className="m-0 list-none space-y-0.5 p-0 pb-2 border-b border-[var(--border-color)]">
                    {renderAdminNavItem('/dashboard', 'Tổng quan', LayoutDashboard)}
                  </ul>

                  <div className="space-y-1">
                    <div className="px-2.5 text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
                      Vận hành bán hàng
                    </div>
                    <ul className="m-0 list-none space-y-0.5 p-0">
                      {renderAdminNavItem('/catalog', 'Sản phẩm và tồn kho', ShoppingBag)}
                      {optionalInGroup('operations').map((mod) =>
                        renderAdminNavItem(
                          mod.to,
                          mod.label,
                          OPTIONAL_ICONS[mod.key],
                          mod.badge ? { text: mod.badge, tone: 'accent' } : undefined,
                        ),
                      )}
                      {renderAdminNavItem('/commerce-orders', 'Đơn Commerce', PackageSearch)}
                    </ul>
                  </div>

                  <div className="space-y-1 border-t border-[var(--border-color)] pt-2.5">
                    <div className="px-2.5 text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
                      Tăng trưởng &amp; Phân tích
                    </div>
                    <ul className="m-0 list-none space-y-0.5 p-0">
                      {renderAdminNavItem('/commerce-risk', 'Rủi ro đơn Commerce', ChartNoAxesCombined)}
                      {optionalInGroup('growth').map((mod) =>
                        renderAdminNavItem(
                          mod.to,
                          mod.label,
                          OPTIONAL_ICONS[mod.key],
                          mod.badge ? { text: mod.badge, tone: 'warning' } : undefined,
                        ),
                      )}
                    </ul>
                  </div>

                  <div className="space-y-1 border-t border-[var(--border-color)] pt-2.5">
                    <div className="px-2.5 text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
                      Hệ thống &amp; Dữ liệu
                    </div>
                    <ul className="m-0 list-none space-y-0.5 p-0">
                      {optionalInGroup('system').map((mod) =>
                        renderAdminNavItem(
                          mod.to,
                          mod.label,
                          OPTIONAL_ICONS[mod.key],
                          mod.badge ? { text: mod.badge, tone: 'accent' } : undefined,
                        ),
                      )}
                      {renderAdminNavItem('/customers', 'Tài khoản & quyền', UserCheck)}
                      {renderAdminNavItem('/commerce-monitoring', 'Giám sát Commerce', Activity)}
                      {renderAdminNavItem('/source-review', 'Duyệt nguồn Olist', Database)}
                    </ul>
                  </div>

                  <div className="border-t border-[var(--border-color)] pt-2.5">
                    <button
                      type="button"
                      onClick={openModuleManager}
                      className="w-full flex items-center justify-center gap-1.5 rounded-lg border border-dashed border-[var(--border-strong)] bg-[var(--bg-subtle)]/60 px-3 py-2 text-xs font-semibold text-[var(--accent)] hover:bg-[var(--warm-surface)] cursor-pointer"
                    >
                      <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Thêm / Quản lý module</span>
                    </button>
                  </div>
                </>
              )}
            </nav>
          </aside>
        )}

        <main id="main-content" tabIndex={-1} className="min-w-0 flex-1 space-y-5">
          {children}
        </main>
      </div>

      {/* Native Accessible Module Manager Modal */}
      {!isResearchWorkspace && COMMERCE && (
        <dialog
          ref={modulesDialogRef}
          className="sc-modal"
          aria-labelledby={modulesTitleId}
          onClick={(e) => {
            if (e.target === modulesDialogRef.current) modulesDialogRef.current.close()
          }}
        >
          <div className="flex items-start justify-between gap-3 border-b border-[var(--border-color)] px-5 py-4">
            <div>
              <h2 id={modulesTitleId} className="m-0 text-base font-bold">
                Quản lý &amp; Thêm module quản trị
              </h2>
              <p className="m-0 mt-0.5 text-xs text-[var(--text-muted)]">
                Tùy chỉnh các module hiển thị trên thanh menu bên trái (lưu trên trình duyệt).
              </p>
            </div>
            <button
              type="button"
              aria-label="Đóng quản lý module"
              onClick={() => modulesDialogRef.current?.close()}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] cursor-pointer"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          <div className="space-y-2.5 p-5">
            {OPTIONAL_ADMIN_MODULES.map((mod) => {
              const Icon = OPTIONAL_ICONS[mod.key]
              const isOn = enabledModules[mod.key]
              return (
                <div
                  key={mod.key}
                  className="flex items-center justify-between gap-3 rounded-xl border border-[var(--border-color)] bg-[var(--bg-subtle)]/50 p-3"
                >
                  <div className="flex items-start gap-2.5 min-w-0">
                    <span className="mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--bg-surface)] text-[var(--accent)]">
                      <Icon className="h-4 w-4" aria-hidden="true" />
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-sm font-bold">{mod.label}</span>
                        <Badge tone={mod.liveData ? 'success' : 'warning'} className="px-1.5 py-0 text-[10px]">
                          {mod.liveData ? 'Dữ liệu thật' : 'Lộ trình'}
                        </Badge>
                      </div>
                      <p className="m-0 mt-0.5 text-xs text-[var(--text-muted)]">
                        {mod.description}
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={isOn}
                    aria-label={`Bật hoặc tắt module ${mod.label}`}
                    className="sc-switch"
                    onClick={() => toggleModule(mod.key)}
                  />
                </div>
              )
            })}
          </div>

          <div className="flex justify-end border-t border-[var(--border-color)] bg-[var(--bg-subtle)]/40 px-5 py-3">
            <Button
              type="button"
              variant="default"
              size="sm"
              onClick={() => modulesDialogRef.current?.close()}
            >
              Xong
            </Button>
          </div>
        </dialog>
      )}
    </div>
  )
}
