import { ArrowLeft, LogIn, ShieldAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { Alert } from './ui/Alert'
import { Badge } from './ui/Badge'
import { Card } from './ui/Card'
import { useAuth } from '../hooks/useAuth'
import { COMMERCE, commerceLoginUrl } from '../api/commerce'
import { CommerceLoginRedirect } from './CommerceLoginRedirect'

export function RequireAdmin({ children }: { children: ReactNode }) {
  const { session, isHydrating } = useAuth()
  const location = useLocation()

  if (isHydrating && !session) {
    return (
      <div className="min-h-dvh flex items-center justify-center bg-[var(--bg-canvas)] text-[var(--text-muted)] text-sm">
        Đang tải thông tin phiên làm việc...
      </div>
    )
  }

  if (!session) {
    const target = `${location.pathname}${location.search}`
    if (COMMERCE) return <CommerceLoginRedirect to={commerceLoginUrl('admin', '/admin' + target)} />
    return (
      <Navigate
        to={`/login?portal=admin&redirect=${encodeURIComponent(target)}`}
        replace
      />
    )
  }

  const hasAdminRole = session.user.role === 'ADMIN'
    || session.user.roles?.includes('ADMIN') === true
  const hasResearcherRole = session.user.role === 'RESEARCHER'
    || session.user.roles?.includes('RESEARCHER') === true
  if (!hasAdminRole) {
    return (
      <div className="min-h-dvh flex items-center justify-center bg-[var(--bg-canvas)] px-4 py-8 text-[var(--text-primary)]">
        <Card className="w-full max-w-md p-6 sm:p-7 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h1 className="text-lg font-bold m-0">Không thể truy cập trang Quản trị</h1>
            <Badge tone="warning">
              <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{hasResearcherRole ? 'Nghiên cứu' : 'Khách hàng'}</span>
            </Badge>
          </div>

          <Alert
            tone="warning"
            title="Khu vực dành riêng cho Quản trị viên"
            description={hasResearcherRole
              ? `Tài khoản ${session.user.email} có quyền Nghiên cứu nhưng chưa được cấp role ADMIN.`
              : `Tài khoản ${session.user.email} thuộc nhóm Khách mua hàng nên không mở được bảng điều khiển vận hành.`}
            correlationId="req-rbac-403"
          />

          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            {COMMERCE ? (
              <a href="/shop/" className="sh-btn sh-btn-outline flex-1 text-xs no-underline">
                <ArrowLeft className="h-4 w-4" aria-hidden="true" />
                <span>Về cửa hàng Olist</span>
              </a>
            ) : (
              <Link to="/shop" className="sh-btn sh-btn-outline flex-1 text-xs no-underline">
                <ArrowLeft className="h-4 w-4" aria-hidden="true" />
                <span>Về cửa hàng Olist</span>
              </Link>
            )}
            {hasResearcherRole ? (
              <Link
                reloadDocument={COMMERCE}
                to={COMMERCE ? '/admin/research/analytics/ml-r' : '/research/analytics/ml-r'}
                className="sh-btn sh-btn-primary flex-1 text-xs no-underline"
              >
                <ArrowLeft className="h-4 w-4" aria-hidden="true" />
                <span>Mở không gian nghiên cứu</span>
              </Link>
            ) : (
              <Link
                reloadDocument={COMMERCE}
                to={COMMERCE
                  ? new URL(commerceLoginUrl('admin', '/admin' + location.pathname + location.search, '403'), window.location.origin).href
                  : `/login?portal=admin&error=403&redirect=${encodeURIComponent(location.pathname)}`}
                className="sh-btn sh-btn-primary flex-1 text-xs no-underline"
              >
                <LogIn className="h-4 w-4" aria-hidden="true" />
                <span>Đổi tài khoản Quản trị</span>
              </Link>
            )}
          </div>
        </Card>
      </div>
    )
  }

  return <>{children}</>
}

export function RequireResearcher({ children }: { children: ReactNode }) {
  const { session, isHydrating } = useAuth()
  const location = useLocation()

  if (isHydrating && !session) {
    return (
      <div className="min-h-dvh flex items-center justify-center bg-[var(--bg-canvas)] text-[var(--text-muted)] text-sm">
        Đang tải thông tin phiên làm việc...
      </div>
    )
  }

  if (!session) {
    const target = `${location.pathname}${location.search}`
    if (COMMERCE) return <CommerceLoginRedirect to={commerceLoginUrl('admin', '/admin' + target)} />
    return <Navigate to={`/login?portal=admin&redirect=${encodeURIComponent(target)}`} replace />
  }

  const hasResearcherRole = session.user.role === 'RESEARCHER'
    || session.user.roles?.includes('RESEARCHER') === true
  if (!hasResearcherRole) {
    const isAdmin = session.user.role === 'ADMIN'
      || session.user.roles?.includes('ADMIN') === true
    const returnTarget = isAdmin ? '/' : COMMERCE ? '/shop/' : '/shop'
    return (
      <div className="min-h-dvh flex items-center justify-center bg-[var(--bg-canvas)] px-4 py-8 text-[var(--text-primary)]">
        <Card className="w-full max-w-md p-6 sm:p-7 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h1 className="text-lg font-bold m-0">Không thể truy cập không gian nghiên cứu</h1>
            <Badge tone="warning">
              <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Thiếu role RESEARCHER</span>
            </Badge>
          </div>
          <Alert
            tone="warning"
            title="Tài khoản chưa được cấp quyền nghiên cứu"
            description={isAdmin
              ? 'Quản trị viên chỉ vào được workspace này khi được gán thêm role RESEARCHER.'
              : 'Workspace nghiên cứu yêu cầu role RESEARCHER; quyền API vẫn được kiểm tra riêng ở máy chủ.'}
            correlationId="req-researcher-403"
          />
          {COMMERCE ? (
            <a href={returnTarget} className="sh-btn sh-btn-outline inline-flex text-xs no-underline">
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              <span>{isAdmin ? 'Về Quản trị' : 'Về cửa hàng Olist'}</span>
            </a>
          ) : (
            <Link to={returnTarget} className="sh-btn sh-btn-outline inline-flex text-xs no-underline">
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              <span>Về trang chính</span>
            </Link>
          )}
        </Card>
      </div>
    )
  }

  return <>{children}</>
}
