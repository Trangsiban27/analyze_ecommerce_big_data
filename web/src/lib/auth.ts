import type { AuthUser, PortalTarget } from '../types/api'

export type ThemeChoice = 'light' | 'dark'

export interface StoredAuthSession {
  accessToken: string
  expiresAtMs: number
  portal: PortalTarget
  remember: boolean
  user: AuthUser
}

export const AUTH_STORAGE_KEY = 'olist-auth-session'
export const THEME_STORAGE_KEY = 'olist-theme'

export function readStoredTheme(): ThemeChoice {
  try {
    return localStorage.getItem(THEME_STORAGE_KEY) === 'dark' ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

export function applyDocumentTheme(choice: ThemeChoice): void {
  const root = document.documentElement
  root.setAttribute('data-theme', choice)
  root.classList.toggle('dark', choice === 'dark')
  const meta = document.querySelector('meta[name="color-scheme"]')
  if (meta) {
    meta.setAttribute('content', choice)
  }
  try {
    localStorage.setItem(THEME_STORAGE_KEY, choice)
  } catch {
    /* ignore storage limits */
  }
}

export function readStoredSession(): StoredAuthSession | null {
  for (const store of [localStorage, sessionStorage]) {
    try {
      const raw = store.getItem(AUTH_STORAGE_KEY)
      if (!raw) continue
      const parsed = JSON.parse(raw) as StoredAuthSession
      if (!parsed?.accessToken || !parsed?.user?.role) continue
      if (parsed.expiresAtMs && Date.now() > parsed.expiresAtMs) {
        store.removeItem(AUTH_STORAGE_KEY)
        continue
      }
      return parsed
    } catch {
      /* ignore corrupt storage */
    }
  }
  return null
}

export function persistAuthSession(session: StoredAuthSession | null): void {
  try {
    localStorage.removeItem(AUTH_STORAGE_KEY)
    sessionStorage.removeItem(AUTH_STORAGE_KEY)
    if (!session) return
    const target = session.remember ? localStorage : sessionStorage
    target.setItem(AUTH_STORAGE_KEY, JSON.stringify(session))
  } catch {
    /* ignore storage limits */
  }
}
