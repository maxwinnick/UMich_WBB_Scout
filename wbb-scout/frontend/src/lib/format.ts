export const height = (inches: number | null | undefined) =>
  inches ? `${Math.floor(inches / 12)}'${inches % 12}"` : '—'

export const num = (v: number | null | undefined, d = 0) =>
  v === null || v === undefined || Number.isNaN(v) ? '—' : v.toFixed(d)

export const signed = (v: number | null | undefined, d = 0) =>
  v === null || v === undefined || Number.isNaN(v) ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(d)}`

export const pct = (v: number | null | undefined, d = 0) =>
  v === null || v === undefined ? '—' : `${(v * 100).toFixed(d)}%`

/** Split Synergy's PascalCase roles: "RimFinishingBig" -> "Rim Finishing Big" */
export const role = (r: string | null | undefined) =>
  r ? r.replace(/PandR/g, 'P&R ').replace(/([a-z])([A-Z])/g, '$1 $2').trim() : '—'

export const css = (name: string) =>
  typeof window === 'undefined' ? '' : getComputedStyle(document.documentElement).getPropertyValue(name).trim()

/** Spring year -> "2025-26". */
export const seasonLabel = (y: number) => `${y - 1}-${String(y).slice(2)}`
