import { useEffect, useState } from 'react'

/** The last few players and teams opened on this computer, newest first (kept in this browser only). */
export interface Recent { href: string; name: string; detail: string }
const KEY = 'wbb-recent'
const MAX = 8

export function readRecent(): Recent[] {
  try { return (JSON.parse(localStorage.getItem(KEY) ?? '[]') as Recent[]).slice(0, MAX) } catch { return [] }
}

export function useRecordRecent(item: Recent | null | undefined) {
  const href = item?.href, name = item?.name, detail = item?.detail
  useEffect(() => {
    if (!href || !name) return
    try {
      const rest = readRecent().filter((r) => r.href !== href)
      localStorage.setItem(KEY, JSON.stringify([{ href, name, detail: detail ?? '' }, ...rest].slice(0, MAX)))
    } catch { /* private mode: nothing to remember */ }
  }, [href, name, detail])
}

export function useRecent(): Recent[] {
  const [items] = useState(readRecent)
  return items
}
