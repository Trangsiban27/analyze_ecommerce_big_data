import { useCallback, useEffect, useState } from 'react'

export type OptionalModuleKey = 'categories' | 'sellers' | 'reports' | 'promotions' | 'reviews'

export interface OptionalModuleDef {
  key: OptionalModuleKey
  to: string
  label: string
  description: string
  group: 'operations' | 'growth' | 'system'
  badge?: string
  defaultEnabled: boolean
  liveData: boolean
}

export const OPTIONAL_ADMIN_MODULES: OptionalModuleDef[] = [
  {
    key: 'categories',
    to: '/categories',
    label: 'Danh mục ngành hàng',
    description: 'Danh sách ngành hàng từ Catalog API kèm tìm kiếm và lọc nhanh listing.',
    group: 'operations',
    defaultEnabled: true,
    liveData: true,
  },
  {
    key: 'sellers',
    to: '/sellers',
    label: 'Nhà bán (Sellers)',
    description: 'Danh bạ nhà bán thực tế theo bang từ Catalog Options API.',
    group: 'operations',
    defaultEnabled: true,
    liveData: true,
  },
  {
    key: 'reports',
    to: '/reports',
    label: 'Báo cáo & Xuất file',
    description: 'Xuất nhanh dữ liệu CSV từ Sản phẩm, Đơn hàng và Tài khoản.',
    group: 'system',
    defaultEnabled: true,
    liveData: true,
  },
  {
    key: 'promotions',
    to: '/promotions',
    label: 'Khuyến mãi & Voucher',
    description: 'Mẫu kế hoạch quản lý mã giảm giá (chưa kết nối backend service).',
    group: 'growth',
    badge: 'Lộ trình',
    defaultEnabled: false,
    liveData: false,
  },
  {
    key: 'reviews',
    to: '/reviews',
    label: 'Đánh giá & Khiếu nại',
    description: 'Mẫu kế hoạch CSKH đánh giá 1–5 sao (chưa kết nối backend service).',
    group: 'growth',
    badge: 'Lộ trình',
    defaultEnabled: false,
    liveData: false,
  },
]

const STORAGE_KEY = 'olist-admin-enabled-modules'

function readDefaultState(): Record<OptionalModuleKey, boolean> {
  return OPTIONAL_ADMIN_MODULES.reduce(
    (acc, mod) => {
      acc[mod.key] = mod.defaultEnabled
      return acc
    },
    {} as Record<OptionalModuleKey, boolean>,
  )
}

export function readEnabledModules(): Record<OptionalModuleKey, boolean> {
  const defaults = readDefaultState()
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return defaults
    const parsed = JSON.parse(raw) as Partial<Record<OptionalModuleKey, boolean>>
    for (const mod of OPTIONAL_ADMIN_MODULES) {
      if (typeof parsed[mod.key] === 'boolean') {
        defaults[mod.key] = parsed[mod.key] as boolean
      }
    }
    return defaults
  } catch {
    return defaults
  }
}

export function useAdminModules() {
  const [enabled, setEnabled] = useState<Record<OptionalModuleKey, boolean>>(() =>
    readEnabledModules(),
  )

  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === STORAGE_KEY) setEnabled(readEnabledModules())
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  const toggleModule = useCallback((key: OptionalModuleKey) => {
    setEnabled((prev) => {
      const next = { ...prev, [key]: !prev[key] }
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
      } catch {
        /* ignore storage quota errors */
      }
      return next
    })
  }, [])

  return { enabled, toggleModule }
}
