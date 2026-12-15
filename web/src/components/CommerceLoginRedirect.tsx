import { useEffect } from 'react'

export function CommerceLoginRedirect({ to }: { to: string }) {
  useEffect(() => { window.location.replace(to) }, [to])
  return <a href={to} className="sh-btn sh-btn-outline">Đến trang đăng nhập</a>
}
