import { createContext } from 'react'
import type { StoredAuthSession, ThemeChoice } from '../lib/auth'
import type { AuthTokenResponse, PortalTarget } from '../types/api'

export interface AuthContextValue {
  session: StoredAuthSession | null
  isHydrating: boolean
  theme: ThemeChoice
  setTheme: (next: ThemeChoice) => void
  toggleTheme: () => void
  loginWithPassword: (params: {
    email: string
    password: string
    portal: PortalTarget
    remember: boolean
  }) => Promise<Pick<AuthTokenResponse, 'portal' | 'user' | 'expires_in'>>
  logout: () => Promise<void>
}

export const AuthReactContext = createContext<AuthContextValue | null>(null)
