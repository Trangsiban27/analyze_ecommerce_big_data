import { useContext } from 'react'
import { AuthReactContext, type AuthContextValue } from '../context/authContextValue'

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthReactContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider')
  }
  return ctx
}
