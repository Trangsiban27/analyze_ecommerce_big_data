import { useQuery } from '@tanstack/react-query'
import {
  AlertCircle,
  ArrowRight,
  Check,
  Eye,
  EyeOff,
  Lock,
  Mail,
  Moon,
  ShieldCheck,
  ShoppingBag,
  ShoppingCart,
  Sun,
  User,
} from 'lucide-react'
import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ApiRequestError } from '../api/client'
import { COMMERCE, commerceApi } from '../api/commerce'
import loginHeroImg from '../assets/login-hero.jpg'
import loginBeddingImg from '../assets/login-product-bedding.jpg'
import loginWatchImg from '../assets/login-product-watch.jpg'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Input } from '../components/ui/Input'
import { useAuth } from '../hooks/useAuth'
import type { AuthUser, PortalTarget } from '../types/api'

interface AlertState {
  title: string
  description: string
  correlationId?: string | null
}

function resolveSafeRedirect(
  redirectParam: string | null,
  portal: PortalTarget,
  user: AuthUser,
): string {
  const isAdmin = user.role === 'ADMIN' || user.roles?.includes('ADMIN') === true
  const isResearcher = user.role === 'RESEARCHER' || user.roles?.includes('RESEARCHER') === true
  const researcherHome = COMMERCE
    ? '/admin/research/analytics/ml-r'
    : '/research/analytics/ml-r'

  if (COMMERCE) {
    const home = portal === 'admin'
      ? (isResearcher && !isAdmin ? researcherHome : '/admin/')
      : '/shop/'
    if (portal === 'admin' && !isAdmin && !isResearcher) return home
    if (!redirectParam?.startsWith(portal === 'admin' ? '/admin/' : '/shop/') || redirectParam.includes('\\')) return home
    const destination = new URL(redirectParam, window.location.origin)
    if (!destination.pathname.startsWith(portal === 'admin' ? '/admin/' : '/shop/')) return home
    const researchTarget = destination.pathname === '/admin/research'
      || destination.pathname.startsWith('/admin/research/')
    if (portal === 'admin' && (researchTarget ? !isResearcher : !isAdmin)) return home
    if (destination.pathname.endsWith('/login')) return home
    return destination.pathname + destination.search + destination.hash
  }

  const adminHome = isResearcher && !isAdmin ? researcherHome : '/'
  if (!redirectParam || !redirectParam.startsWith('/') || redirectParam.startsWith('//')) {
    return portal === 'admin' ? adminHome : '/shop'
  }
  if (redirectParam.startsWith('/login')) {
    return portal === 'admin' ? adminHome : '/shop'
  }
  if (portal === 'shop' && !redirectParam.startsWith('/shop')) {
    return '/shop'
  }
  const researchTarget = redirectParam === '/research' || redirectParam.startsWith('/research/')
  if (portal === 'admin' && (researchTarget ? !isResearcher : !isAdmin)) {
    return adminHome
  }
  return redirectParam
}

function formatFriendlyError(err: unknown): AlertState {
  if (err instanceof ApiRequestError) {
    if (err.code === 'FORBIDDEN') {
      return {
        title: 'Tài khoản không có quyền vào khu vực này',
        description: err.message,
        correlationId: err.correlationId,
      }
    }
    if (err.code === 'CUSTOMER_BLOCKED') {
      return {
        title: 'Tài khoản đang tạm giới hạn đặt hàng',
        description: err.message,
        correlationId: err.correlationId,
      }
    }
    if (err.code === 'UNAUTHORIZED') {
      return {
        title: 'Thông tin đăng nhập chưa khớp',
        description: err.message,
        correlationId: null,
      }
    }
    return {
      title: 'Không thể đăng nhập lúc này',
      description: err.message,
      correlationId: err.correlationId,
    }
  }
  return {
    title: 'Chưa thể kết nối máy chủ',
    description:
      err instanceof Error
        ? err.message
        : 'Vui lòng kiểm tra kết nối mạng hoặc thử lại sau giây lát.',
    correlationId: null,
  }
}

export function LoginPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { theme, toggleTheme, loginWithPassword, session } = useAuth()

  const initialPortal: PortalTarget =
    searchParams.get('portal') === 'admin' ? 'admin' : 'shop'
  const redirectTarget = searchParams.get('redirect')

  const [activePortal, setActivePortal] = useState<PortalTarget>(initialPortal)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [remember, setRemember] = useState(true)
  const [showPassword, setShowPassword] = useState(false)
  const [capsLockOn, setCapsLockOn] = useState(false)

  const [emailDirty, setEmailDirty] = useState(false)
  const [passwordDirty, setPasswordDirty] = useState(false)
  const [emailError, setEmailError] = useState('')
  const [passwordError, setPasswordError] = useState('')

  const [submission, setSubmission] = useState<'password' | 'demo' | null>(null)
  const demo = useQuery({
    queryKey: ['demo-login'],
    queryFn: commerceApi.demoAvailability,
    enabled: COMMERCE,
    retry: false,
  })
  const [alertState, setAlertState] = useState<AlertState | null>(() => {
    if (searchParams.get('error') === '403') {
      return {
        title: 'Trang Quản trị chỉ dành cho nhân viên vận hành',
        description:
          'Tài khoản hiện tại thuộc nhóm Khách mua hàng. Bạn có thể đăng nhập tài khoản Quản trị hoặc quay lại cửa hàng.',
        correlationId: searchParams.get('correlation_id'),
      }
    }
    return null
  })
  const [toastMessage, setToastMessage] = useState<string | null>(null)
  const [resetEmail, setResetEmail] = useState('')

  const emailInputRef = useRef<HTMLInputElement>(null)
  const passwordInputRef = useRef<HTMLInputElement>(null)
  const shopTabRef = useRef<HTMLButtonElement>(null)
  const adminTabRef = useRef<HTMLButtonElement>(null)
  const forgotDialogRef = useRef<HTMLDialogElement>(null)
  const registerDialogRef = useRef<HTMLDialogElement>(null)
  const toastTimerRef = useRef<number | null>(null)

  const uid = useId()
  const tabShopId = `${uid}-tab-shop`
  const tabAdminId = `${uid}-tab-admin`
  const emailId = `${uid}-email`
  const emailErrorId = `${uid}-email-error`
  const passwordId = `${uid}-password`
  const passwordErrorId = `${uid}-password-error`
  const capsWarningId = `${uid}-capslock-warning`
  const togglePwWarnId = `${uid}-toggle-pw-warn`
  const rememberId = `${uid}-remember`
  const forgotTitleId = `${uid}-forgot-title`
  const resetEmailId = `${uid}-reset-email`
  const registerTitleId = `${uid}-register-title`

  const isAdminPortal = activePortal === 'admin'
  const effectiveDark = theme === 'dark'

  useEffect(() => {
    document.title = isAdminPortal
      ? 'Cổng Quản trị & Nghiên cứu | Olist'
      : 'Đăng nhập | Olist Mua sắm trực tuyến'
  }, [isAdminPortal])

  useEffect(() => {
    return () => {
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current)
      }
    }
  }, [])

  const showToast = (msg: string) => {
    setToastMessage(msg)
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current)
    }
    toastTimerRef.current = window.setTimeout(() => {
      setToastMessage(null)
    }, 2800)
  }

  const validateEmailValue = (val: string): string => {
    const trimmed = val.trim()
    if (!trimmed) return 'Vui lòng nhập email của bạn.'
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
      return 'Vui lòng nhập địa chỉ email hợp lệ.'
    }
    return ''
  }

  const validatePasswordValue = (val: string): string => {
    if (!val) return 'Vui lòng nhập mật khẩu.'
    if (val.length < 8) return 'Mật khẩu cần tối thiểu 8 ký tự.'
    return ''
  }

  const handlePortalSwitch = (next: PortalTarget, moveFocus = false) => {
    setActivePortal(next)
    setAlertState(null)
    if (moveFocus) {
      const targetBtn = next === 'admin' ? adminTabRef.current : shopTabRef.current
      targetBtn?.focus()
    }
  }

  const handleTabKeyDown = (e: KeyboardEvent<HTMLButtonElement>, current: PortalTarget) => {
    if (Object.hasOwn(HTMLElement.prototype, 'focusGroup')) return
    let next: PortalTarget | null = null
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      next = current === 'shop' ? 'admin' : 'shop'
    } else if (e.key === 'Home') {
      next = 'shop'
    } else if (e.key === 'End') {
      next = 'admin'
    }
    if (next) {
      e.preventDefault()
      handlePortalSwitch(next, true)
    }
  }

  const submitLogin = async (
    method: 'password' | 'demo',
    authenticate: () => Promise<{ portal: PortalTarget; user: AuthUser }>,
  ) => {
    if (submission) return
    setAlertState(null)
    setSubmission(method)
    try {
      const result = await authenticate()
      const destination = resolveSafeRedirect(redirectTarget, result.portal, result.user)
      if (COMMERCE) window.location.replace(destination)
      else navigate(destination, { replace: true })
    } catch (err) {
      setAlertState(formatFriendlyError(err))
    } finally {
      setSubmission(null)
    }
  }

  const handleFormSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (submission) return

    const nextEmailErr = validateEmailValue(email)
    const nextPasswordErr = validatePasswordValue(password)
    setEmailError(nextEmailErr)
    setPasswordError(nextPasswordErr)

    if (nextEmailErr) {
      emailInputRef.current?.focus()
      return
    }
    if (nextPasswordErr) {
      passwordInputRef.current?.focus()
      return
    }

    void submitLogin('password', () => loginWithPassword({
      email: email.trim(), password, portal: activePortal, remember,
    }))
  }

  const fillCredentialHelper = (demoEmail: string, targetPortal: PortalTarget) => {
    setActivePortal(targetPortal)
    setEmail(demoEmail)
    setPassword('OlistDemo#2026')
    setEmailDirty(true)
    setPasswordDirty(true)
    setEmailError('')
    setPasswordError('')
    setAlertState(null)
    forgotDialogRef.current?.close()
    registerDialogRef.current?.close()
    showToast(`Đã điền sẵn email ${demoEmail}`)
  }

  const updateCapsState = (e: KeyboardEvent<HTMLInputElement>) => {
    if (typeof e.getModifierState === 'function') {
      setCapsLockOn(e.getModifierState('CapsLock'))
    }
  }

  const supportsFocusGroup =
    typeof HTMLElement !== 'undefined' && Object.hasOwn(HTMLElement.prototype, 'focusGroup')
  const shopHref = COMMERCE ? '/shop/' : '/shop'

  return (
    <div className="min-h-dvh flex flex-col lg:flex-row bg-[var(--bg-surface)] text-[var(--text-primary)]">
      <a href="#login-card-heading" className="skip-link visually-hidden">
        Bỏ qua tới khung đăng nhập
      </a>

      {/* Left: Full-Height Editorial Brand & Product Showcase (Desktop) */}
      <aside
        aria-label="Khám phá Olist Marketplace"
        className="hidden lg:flex lg:w-[53%] shrink-0 p-3.5 pr-0"
      >
        <div className="relative w-full h-full rounded-[24px] overflow-hidden flex flex-col justify-between p-7 xl:p-9 text-white select-none">
          <img
            src={loginHeroImg}
            alt=""
            aria-hidden="true"
            className="absolute inset-0 h-full w-full object-cover object-center scale-[1.01]"
          />

          {/* Cinematic Gradient Scrims (adapts mood between Shop & Admin) */}
          <div
            aria-hidden="true"
            className="absolute inset-0 transition-opacity duration-300"
            style={{
              opacity: isAdminPortal ? 0 : 1,
              background:
                'linear-gradient(180deg, rgba(4,47,46,0.52) 0%, rgba(4,47,46,0.10) 36%, rgba(4,47,46,0.45) 62%, rgba(2,28,27,0.92) 100%)',
            }}
          />
          <div
            aria-hidden="true"
            className="absolute inset-0 transition-opacity duration-300"
            style={{
              opacity: isAdminPortal ? 1 : 0,
              background:
                'linear-gradient(180deg, rgba(15,23,42,0.72) 0%, rgba(15,23,42,0.42) 42%, rgba(6,44,43,0.94) 100%)',
            }}
          />

          {/* Top Frosted Glass Pills */}
          <div className="relative z-10 flex flex-wrap items-center justify-between gap-3">
            <div className="login-glass inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm">
              <span className="h-2 w-2 rounded-full bg-emerald-300" aria-hidden="true" />
              <span>
                {isAdminPortal
                  ? 'Olist Seller & Risk Console · Quản trị hệ thống'
                  : 'Olist Marketplace · 34.400+ sản phẩm chính hãng'}
              </span>
            </div>

            <div className="login-glass inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-bold text-amber-200 tabular-nums">
              <span>★ 4.9</span>
              <span className="text-white/85 font-medium">Giao đúng hẹn</span>
            </div>
          </div>

          {/* Bottom Editorial Copy + Interactive Spotlight */}
          <div className="relative z-10 space-y-5 mt-auto">
            {isAdminPortal ? (
              <div className="space-y-5">
                <div className="space-y-2.5 max-w-[34rem]">
                  <h2 className="text-3xl xl:text-[2.25rem] font-extrabold tracking-tight leading-[1.15] m-0 text-white">
                    Trung tâm điều hành Olist Seller &amp; Risk Console.
                  </h2>
                  <p className="text-sm xl:text-base text-white/85 m-0 leading-relaxed max-w-[48ch]">
                    Kiểm soát tồn kho theo thời gian thực, xử lý bàn giao đơn hàng và giám sát sớm cảnh báo đánh giá 1–2★ trên một giao diện thống nhất.
                  </p>
                </div>

                <div className="grid grid-cols-3 gap-3">
                  <div className="login-glass-card rounded-2xl p-3.5">
                    <div className="text-xs text-white/75">Danh mục SKU</div>
                    <div className="mt-1 text-xl font-extrabold text-white tabular-nums">34.448</div>
                    <div className="mt-0.5 text-xs font-semibold text-teal-200">Đang đồng bộ</div>
                  </div>
                  <div className="login-glass-card rounded-2xl p-3.5">
                    <div className="text-xs text-white/75">Vận hành đơn</div>
                    <div className="mt-1 text-xl font-extrabold text-white">Realtime</div>
                    <div className="mt-0.5 text-xs font-semibold text-emerald-300">Giữ tồn &amp; Giao vận</div>
                  </div>
                  <div className="login-glass-card rounded-2xl p-3.5">
                    <div className="text-xs text-white/75">Dự báo rủi ro</div>
                    <div className="mt-1 text-xl font-extrabold text-white">ML + SHAP</div>
                    <div className="mt-0.5 text-xs font-semibold text-amber-200">Cảnh báo 1–2★</div>
                  </div>
                </div>
              </div>
            ) : (
              <div className="space-y-5">
                <div className="space-y-2.5 max-w-[34rem]">
                  <h2 className="text-3xl xl:text-[2.3rem] font-extrabold tracking-tight leading-[1.15] m-0 text-white">
                    Không gian sống tinh tế, giao tận tay từ nhà bán uy tín.
                  </h2>
                  <p className="text-sm xl:text-base text-white/85 m-0 leading-relaxed max-w-[46ch]">
                    So sánh trực tiếp hàng nghìn nhà cung cấp Brazil, thanh toán BRL minh bạch và theo dõi hành trình đơn hàng từng bước.
                  </p>
                </div>

                <div className="space-y-2.5">
                  <div className="flex items-center justify-between text-xs font-semibold text-white/80">
                    <span>Sản phẩm nổi bật hôm nay</span>
                    <Link
                      to={shopHref}
                      reloadDocument={COMMERCE}
                      className="text-xs font-bold text-teal-200 hover:text-white no-underline"
                    >
                      Khám phá danh mục →
                    </Link>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <Link
                      to={shopHref}
                      reloadDocument={COMMERCE}
                      className="login-glass-card rounded-2xl p-2.5 flex items-center gap-3 text-left no-underline"
                    >
                      <img
                        src={loginBeddingImg}
                        alt="Bộ chăn ga Cotton 400T"
                        className="h-16 w-16 rounded-xl object-cover shrink-0 border border-white/25 bg-white/10"
                      />
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <div className="text-xs text-teal-200 font-semibold truncate">Casa Bella · SP</div>
                        <div className="text-sm font-bold text-white truncate">Chăn ga Cotton 400T</div>
                        <div className="flex items-center justify-between gap-2 pt-0.5">
                          <span className="text-sm font-extrabold text-white tabular-nums">R$ 129,90</span>
                          <span className="text-xs font-bold text-amber-300 tabular-nums">★ 4.9</span>
                        </div>
                      </div>
                    </Link>

                    <Link
                      to={shopHref}
                      reloadDocument={COMMERCE}
                      className="login-glass-card rounded-2xl p-2.5 flex items-center gap-3 text-left no-underline"
                    >
                      <img
                        src={loginWatchImg}
                        alt="Đồng hồ Chronograph Classic"
                        className="h-16 w-16 rounded-xl object-cover shrink-0 border border-white/25 bg-white/10"
                      />
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <div className="text-xs text-amber-200 font-semibold truncate">Còn 1 · Rio de Janeiro</div>
                        <div className="text-sm font-bold text-white truncate">Đồng hồ Chronograph</div>
                        <div className="flex items-center justify-between gap-2 pt-0.5">
                          <span className="text-sm font-extrabold text-white tabular-nums">R$ 349,00</span>
                          <span className="text-xs font-bold text-amber-300 tabular-nums">★ 4.8</span>
                        </div>
                      </div>
                    </Link>
                  </div>
                </div>
              </div>
            )}

            {/* Trust Guarantees Row */}
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pt-2 border-t border-white/15 text-xs font-medium text-white/90">
              <span className="inline-flex items-center gap-1.5">
                <Check className="h-4 w-4 text-emerald-300" aria-hidden="true" />
                Giá niêm yết BRL minh bạch
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Check className="h-4 w-4 text-emerald-300" aria-hidden="true" />
                Theo dõi giao vận từng chặng
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Check className="h-4 w-4 text-emerald-300" aria-hidden="true" />
                Bảo vệ &amp; hoàn tiền 7 ngày
              </span>
            </div>
          </div>
        </div>
      </aside>

      {/* Right: Calm, Conversion-Focused Auth Studio */}
      <main className="flex-1 lg:w-[47%] flex flex-col justify-between px-5 py-5 sm:px-10 sm:py-7 lg:px-12 xl:px-14">
        {/* Compact Top Utility Header */}
        <header className="flex items-center justify-between gap-3">
          <Link
            to={shopHref}
            reloadDocument={COMMERCE}
            className="inline-flex items-center gap-2.5 no-underline text-[var(--text-primary)] rounded-lg"
          >
            <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--accent)] text-[var(--accent-text)] shadow-sm">
              <ShoppingBag className="h-5 w-5" aria-hidden="true" />
            </span>
            <span className="text-xl font-extrabold tracking-tight">Olist</span>
          </Link>

          <div className="flex items-center gap-2 flex-wrap justify-end">
            {session ? (
              <Link
                reloadDocument={COMMERCE}
                to={session.user.role === 'ADMIN' || session.user.roles?.includes('ADMIN')
                  ? (COMMERCE ? '/admin/' : '/')
                  : session.user.role === 'RESEARCHER' || session.user.roles?.includes('RESEARCHER')
                    ? (COMMERCE ? '/admin/research/analytics/ml-r' : '/research/analytics/ml-r')
                    : shopHref}
                className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-[var(--border-color)] bg-[var(--bg-subtle)] px-3 py-1.5 text-xs font-semibold text-[var(--text-primary)] no-underline hover:opacity-90"
              >
                <span>Tiếp tục với {session.user.name}</span>
              </Link>
            ) : null}

            {!COMMERCE && (
              <button
                type="button"
                onClick={() => {
                  if (email.trim()) setResetEmail(email.trim())
                  forgotDialogRef.current?.showModal()
                }}
                className="text-xs font-semibold text-[var(--accent)] hover:underline bg-transparent border-0 px-2 py-1.5 cursor-pointer"
              >
                Hỗ trợ?
              </button>
            )}

            <Link
              to={shopHref}
              reloadDocument={COMMERCE}
              className="inline-flex items-center gap-1 rounded-full border border-[var(--border-color)] px-3 py-1.5 text-xs font-semibold text-[var(--text-muted)] hover:text-[var(--accent)] hover:border-[var(--accent)] no-underline transition-colors min-h-[36px]"
            >
              <span>Cửa hàng</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>

            <button
              type="button"
              onClick={toggleTheme}
              aria-pressed={effectiveDark}
              aria-label={effectiveDark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-color)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-semibold text-[var(--text-primary)] min-h-[36px] cursor-pointer hover:bg-[var(--bg-subtle)] transition-colors"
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
        </header>

        {/* Compact Mobile Visual Banner (keeps mobile attractive without pushing login below keyboard) */}
        <div className="lg:hidden mt-4 mb-2 relative h-28 rounded-2xl overflow-hidden text-white">
          <img
            src={loginHeroImg}
            alt=""
            aria-hidden="true"
            className="absolute inset-0 h-full w-full object-cover object-center"
          />
          <div
            aria-hidden="true"
            className="absolute inset-0"
            style={{
              background:
                'linear-gradient(90deg, rgba(4,47,46,0.88) 0%, rgba(4,47,46,0.52) 65%, rgba(4,47,46,0.28) 100%)',
            }}
          />
          <div className="relative z-10 h-full flex flex-col justify-center px-4">
            <span className="text-xs font-bold text-teal-200">34.400+ sản phẩm chính hãng</span>
            <span className="text-base font-extrabold leading-snug mt-0.5">
              Mua sắm tiện lợi, giao hàng đúng hẹn
            </span>
          </div>
        </div>

        {/* Centered Auth Form Stack */}
        <div className="w-full max-w-[25rem] mx-auto my-auto py-5 space-y-6">
          {/* Sleek Pill Role Tabs */}
          <div
            className="role-tablist"
            role="tablist"
            aria-label="Chọn loại tài khoản"
            {...(supportsFocusGroup
              ? ({ focusgroup: 'tablist nomemory' } as Record<string, string>)
              : {})}
          >
            <button
              ref={shopTabRef}
              type="button"
              role="tab"
              id={tabShopId}
              className="role-tab"
              aria-selected={!isAdminPortal}
              tabIndex={!isAdminPortal ? 0 : -1}
              {...(supportsFocusGroup && !isAdminPortal
                ? ({ focusgroupstart: '' } as Record<string, string>)
                : {})}
              onClick={() => handlePortalSwitch('shop')}
              onFocus={() => {
                if (activePortal !== 'shop') handlePortalSwitch('shop')
              }}
              onKeyDown={(e) => handleTabKeyDown(e, 'shop')}
            >
              <User className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>Khách mua hàng</span>
            </button>

            <button
              ref={adminTabRef}
              type="button"
              role="tab"
              id={tabAdminId}
              className="role-tab"
              aria-selected={isAdminPortal}
              tabIndex={isAdminPortal ? 0 : -1}
              {...(supportsFocusGroup && isAdminPortal
                ? ({ focusgroupstart: '' } as Record<string, string>)
                : {})}
              onClick={() => handlePortalSwitch('admin')}
              onFocus={() => {
                if (activePortal !== 'admin') handlePortalSwitch('admin')
              }}
              onKeyDown={(e) => handleTabKeyDown(e, 'admin')}
            >
              <ShieldCheck className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>Quản trị / Nghiên cứu</span>
            </button>
          </div>

          {/* Welcome Heading */}
          <div className="space-y-1.5">
            <h1
              id="login-card-heading"
              tabIndex={-1}
              className="text-[1.75rem] font-extrabold tracking-tight leading-tight m-0 text-[var(--text-primary)]"
            >
              {isAdminPortal ? 'Cổng quản trị và nghiên cứu' : 'Chào mừng trở lại'}
            </h1>
            <p className="text-sm text-[var(--text-muted)] m-0 leading-relaxed">
              {isAdminPortal
                ? 'Dành cho Quản trị viên hoặc tài khoản được cấp role RESEARCHER. Quyền quản trị vẫn được kiểm tra riêng.'
                : 'Đăng nhập để lưu giỏ hàng, chọn địa chỉ giao nhanh và theo dõi đơn hàng của bạn.'}
            </p>
          </div>

          {/* Clean Alert */}
          {alertState ? (
            <Alert
              tone="error"
              title={alertState.title}
              description={alertState.description}
              correlationId={alertState.correlationId}
              onCopyCorrelationId={(cid) => showToast(`Đã sao chép mã hỗ trợ: ${cid}`)}
            />
          ) : null}

          {/* Credentials Form */}
          <form
            action="/api/auth/login"
            method="POST"
            noValidate
            aria-labelledby="login-card-heading"
            onSubmit={handleFormSubmit}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && e.nativeEvent.isComposing) {
                e.preventDefault()
              }
            }}
            className="space-y-4"
          >
            <div className="space-y-1.5">
              <label htmlFor={emailId} className="block text-sm font-semibold text-[var(--text-primary)]">
                Email
              </label>
              <div className="relative">
                <span className="pointer-events-none absolute inset-y-0 left-0 flex w-10 items-center justify-center text-[var(--text-muted)]">
                  <Mail className="h-4 w-4" aria-hidden="true" />
                </span>
                <Input
                  ref={emailInputRef}
                  id={emailId}
                  name="email"
                  type="email"
                  inputMode="email"
                  autoComplete="username"
                  spellCheck={false}
                  autoCapitalize="none"
                  autoCorrect="off"
                  enterKeyHint="next"
                  required
                  value={email}
                  aria-invalid={emailError ? 'true' : undefined}
                  aria-describedby={emailError ? emailErrorId : undefined}
                  placeholder={isAdminPortal ? 'quanly@olist.demo' : 'tenban@email.com'}
                  className="login-input ps-10"
                  onChange={(e) => {
                    const val = e.target.value
                    setEmail(val)
                    setEmailDirty(true)
                    if (emailError && !validateEmailValue(val)) setEmailError('')
                  }}
                  onBlur={() => {
                    if (emailDirty || email.trim() !== '') {
                      setEmailError(validateEmailValue(email))
                    }
                  }}
                />
              </div>
              {emailError ? (
                <p
                  id={emailErrorId}
                  className="m-0 flex items-center gap-1.5 text-xs font-semibold text-[var(--error)]"
                >
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>{emailError}</span>
                </p>
              ) : null}
            </div>

            <div className="space-y-1.5">
              <div className="flex items-baseline justify-between gap-2">
                <label htmlFor={passwordId} className="block text-sm font-semibold text-[var(--text-primary)]">
                  Mật khẩu
                </label>
                {!COMMERCE && (
                  <button
                    type="button"
                    onClick={() => {
                      if (email.trim()) setResetEmail(email.trim())
                      forgotDialogRef.current?.showModal()
                    }}
                    className="text-xs font-semibold text-[var(--accent)] hover:underline bg-transparent border-0 p-0 cursor-pointer"
                  >
                    Quên mật khẩu?
                  </button>
                )}
              </div>

              <div className="relative">
                <span className="pointer-events-none absolute inset-y-0 left-0 flex w-10 items-center justify-center text-[var(--text-muted)]">
                  <Lock className="h-4 w-4" aria-hidden="true" />
                </span>
                <Input
                  ref={passwordInputRef}
                  id={passwordId}
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  minLength={8}
                  enterKeyHint="done"
                  required
                  value={password}
                  aria-invalid={passwordError ? 'true' : undefined}
                  aria-describedby={
                    `${capsLockOn ? capsWarningId : ''} ${passwordError ? passwordErrorId : ''}`.trim() ||
                    undefined
                  }
                  placeholder="Nhập mật khẩu"
                  className="login-input ps-10 pe-12"
                  onChange={(e) => {
                    const val = e.target.value
                    setPassword(val)
                    setPasswordDirty(true)
                    if (passwordError && !validatePasswordValue(val)) setPasswordError('')
                  }}
                  onBlur={() => {
                    setCapsLockOn(false)
                    if (passwordDirty || password !== '') {
                      setPasswordError(validatePasswordValue(password))
                    }
                  }}
                  onKeyDown={updateCapsState}
                  onKeyUp={updateCapsState}
                />
                <button
                  type="button"
                  aria-pressed={showPassword}
                  aria-label={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                  aria-describedby={togglePwWarnId}
                  onClick={() => setShowPassword((v) => !v)}
                  className="absolute inset-y-0 right-0 flex w-11 items-center justify-center rounded-r-xl text-[var(--text-muted)] hover:text-[var(--text-primary)] bg-transparent border-0 cursor-pointer"
                >
                  {showPassword ? (
                    <EyeOff className="h-[18px] w-[18px]" aria-hidden="true" />
                  ) : (
                    <Eye className="h-[18px] w-[18px]" aria-hidden="true" />
                  )}
                </button>
                <span id={togglePwWarnId} className="visually-hidden">
                  Thao tác này sẽ hiển thị mật khẩu của bạn trên màn hình.
                </span>
              </div>

              {capsLockOn ? (
                <p id={capsWarningId} className="m-0 text-xs font-medium text-[var(--amber)]">
                  Lưu ý: Phím Caps Lock đang bật.
                </p>
              ) : null}

              {passwordError ? (
                <p
                  id={passwordErrorId}
                  className="m-0 flex items-center gap-1.5 text-xs font-semibold text-[var(--error)]"
                >
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>{passwordError}</span>
                </p>
              ) : null}
            </div>

            <div className="flex items-center gap-2 pt-0.5">
              <input
                id={rememberId}
                name="remember"
                type="checkbox"
                checked={remember}
                onChange={(e) => setRemember(e.target.checked)}
                className="h-4 w-4 rounded border-[var(--border-strong)] cursor-pointer accent-[var(--accent)]"
              />
              <label htmlFor={rememberId} className="text-xs font-medium text-[var(--text-muted)] cursor-pointer select-none">
                Giữ tôi luôn đăng nhập
              </label>
            </div>

            <Button
              type="submit"
              variant="default"
              className="login-cta-primary w-full font-bold text-sm"
              isLoading={submission === 'password'}
              disabled={submission === 'demo'}
            >
              <span>
                {submission === 'password'
                  ? 'Đang đăng nhập...'
                  : isAdminPortal
                    ? 'Đăng nhập quản trị'
                    : 'Đăng nhập & Mua sắm'}
              </span>
              {submission !== 'password' && <ArrowRight className="h-4 w-4" aria-hidden="true" />}
            </Button>
          </form>

          {COMMERCE && demo.data?.enabled && (
            <div className="space-y-3">
              <div className="flex items-center gap-3 text-xs text-[var(--text-muted)]">
                <div className="h-px flex-1 bg-[var(--border-color)]" />
                <span>hoặc trải nghiệm nhanh</span>
                <div className="h-px flex-1 bg-[var(--border-color)]" />
              </div>
              <Button
                type="button"
                variant="outline"
                className="w-full rounded-xl"
                isLoading={submission === 'demo'}
                disabled={submission === 'password'}
                onClick={() => {
                  void submitLogin('demo', () => commerceApi.demoLogin(activePortal, remember))
                }}
              >
                {submission === 'demo'
                  ? 'Đang đăng nhập...'
                  : isAdminPortal
                    ? 'Đăng nhập nhanh quản trị demo'
                    : 'Đăng nhập nhanh khách demo'}
              </Button>
            </div>
          )}

          {!isAdminPortal && !COMMERCE ? (
            <p className="m-0 text-center text-sm text-[var(--text-muted)]">
              Bạn mới biết đến Olist?{' '}
              <button
                type="button"
                onClick={() => registerDialogRef.current?.showModal()}
                className="font-semibold text-[var(--accent)] hover:underline bg-transparent border-0 p-0 cursor-pointer"
              >
                Đăng ký tài khoản mới
              </button>
            </p>
          ) : null}

          {/* Inviting Guest Shopping CTA Card */}
          <Link
            to={shopHref}
            reloadDocument={COMMERCE}
            className="login-guest-card group flex items-center justify-between gap-3 px-4 py-3 no-underline"
          >
            <div className="flex items-center gap-3 min-w-0">
              <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--warm-accent)] text-[var(--accent)]">
                <ShoppingCart className="h-4 w-4" aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <div className="text-xs font-bold text-[var(--text-primary)]">
                  Chưa muốn đăng nhập?
                </div>
                <div className="text-xs text-[var(--text-muted)] truncate">
                  Xem sản phẩm &amp; giá bán ngay không cần tài khoản
                </div>
              </div>
            </div>
            <ArrowRight
              className="h-4 w-4 shrink-0 text-[var(--accent)] transition-transform group-hover:translate-x-0.5"
              aria-hidden="true"
            />
          </Link>
        </div>

        {/* Clean Subtle Footer */}
        <footer className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-muted)] pt-2">
          <span>Olist Commerce · Thanh toán BRL</span>
          <span>Bảo mật phiên đăng nhập</span>
        </footer>
      </main>

      {/* Live Toast */}
      {toastMessage ? (
        <div
          role="status"
          aria-live="polite"
          aria-atomic="true"
          className="fixed bottom-4 right-4 z-50 rounded-xl border border-[var(--border-color)] bg-[var(--bg-surface)] px-4 py-3 text-xs font-semibold text-[var(--text-primary)] shadow-xl"
        >
          {toastMessage}
        </div>
      ) : null}

      {/* Accessible Native Dialog: Support & Sample Credentials Selector (tucked cleanly out of main UI) */}
      {!COMMERCE && (
        <dialog
          ref={forgotDialogRef}
          className="sh-dialog"
          aria-labelledby={forgotTitleId}
          onClick={(e) => {
            if (e.target === forgotDialogRef.current) forgotDialogRef.current.close()
          }}
        >
          <div className="space-y-4">
            <div className="space-y-1">
              <h2 id={forgotTitleId} className="text-lg font-bold m-0">
                Hỗ trợ &amp; Khôi phục tài khoản
              </h2>
              <p className="text-sm text-[var(--text-muted)] m-0">
                Nhập email để nhận liên kết đặt lại mật khẩu, hoặc chọn tài khoản trải nghiệm nhanh bên dưới.
              </p>
            </div>

            <form
              method="dialog"
              onSubmit={() => {
                showToast(`Đã gửi liên kết đặt lại mật khẩu tới ${resetEmail || 'email của bạn'}`)
              }}
              className="space-y-3"
            >
              <label htmlFor={resetEmailId} className="visually-hidden">
                Email cần khôi phục
              </label>
              <Input
                id={resetEmailId}
                type="email"
                autoComplete="email"
                value={resetEmail}
                onChange={(e) => setResetEmail(e.target.value)}
                placeholder="tenban@email.com"
                required
              />
              <div className="flex justify-end gap-2">
                <Button type="button" variant="outline" onClick={() => forgotDialogRef.current?.close()}>
                  Đóng
                </Button>
                <Button type="submit" variant="default">
                  Gửi liên kết
                </Button>
              </div>
            </form>

            <div className="border-t border-[var(--border-color)] pt-3 space-y-2">
              <div className="text-xs font-semibold text-[var(--text-muted)]">
                Trải nghiệm nhanh theo vai trò:
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => fillCredentialHelper('ana.paula@olist.demo', 'shop')}
                  className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-xs font-semibold text-[var(--text-primary)] cursor-pointer hover:opacity-90"
                >
                  Khách hàng (Ana Paula)
                </button>
                <button
                  type="button"
                  onClick={() => fillCredentialHelper('carlos.silva@olist.demo', 'shop')}
                  className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-xs font-semibold text-[var(--text-primary)] cursor-pointer hover:opacity-90"
                >
                  Khách tạm giới hạn (Carlos)
                </button>
                <button
                  type="button"
                  onClick={() => fillCredentialHelper('admin.ops@olist.demo', 'admin')}
                  className="rounded-lg border border-[var(--border-color)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-xs font-semibold text-[var(--text-primary)] cursor-pointer hover:opacity-90"
                >
                  Quản trị viên (Admin)
                </button>
              </div>
            </div>
          </div>
        </dialog>
      )}

      {/* Accessible Native Dialog: Sign Up Info */}
      {!COMMERCE && (
        <dialog
          ref={registerDialogRef}
          className="sh-dialog"
          aria-labelledby={registerTitleId}
          onClick={(e) => {
            if (e.target === registerDialogRef.current) registerDialogRef.current.close()
          }}
        >
          <div className="space-y-4">
            <div className="space-y-1">
              <h2 id={registerTitleId} className="text-lg font-bold m-0">
                Tạo tài khoản mua sắm Olist
              </h2>
              <p className="text-sm text-[var(--text-muted)] m-0 leading-relaxed">
                Chỉ cần một tài khoản duy nhất để lưu giỏ hàng, quản lý địa chỉ nhận hàng và theo dõi tiến độ giao vận từ các nhà bán uy tín.
              </p>
            </div>
            <div className="flex flex-wrap justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => registerDialogRef.current?.close()}>
                Để sau
              </Button>
              <Button
                type="button"
                variant="default"
                onClick={() => fillCredentialHelper('ana.paula@olist.demo', 'shop')}
              >
                Dùng thử tài khoản Khách hàng
              </Button>
            </div>
          </div>
        </dialog>
      )}
    </div>
  )
}
