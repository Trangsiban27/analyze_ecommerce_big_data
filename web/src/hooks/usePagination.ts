import { useState } from 'react'

export const PAGE_SIZES = [10, 20, 50] as const
type PageSize = (typeof PAGE_SIZES)[number]

export function usePagination(scope = '') {
  const [page, setPage] = useState(1)
  const [limit, setLimit] = useState<PageSize>(10)
  const [previousScope, setPreviousScope] = useState(scope)

  if (scope !== previousScope) {
    setPreviousScope(scope)
    setPage(1)
  }

  return {
    scope,
    page: scope === previousScope ? page : 1,
    limit,
    setPage,
    setLimit: (value: number) => {
      const size = PAGE_SIZES.find((option) => option === value)
      if (size !== undefined) {
        setLimit(size)
        setPage(1)
      }
    },
  }
}
