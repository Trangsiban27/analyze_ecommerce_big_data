import type { AuthRole, AuthUser } from '../../web/src/types/api'

type RoleClaims = Pick<AuthUser, 'role' | 'roles'>

export function hasRole(user: RoleClaims | null | undefined, role: AuthRole): boolean {
  return user?.role === role || user?.roles?.includes(role) === true
}

