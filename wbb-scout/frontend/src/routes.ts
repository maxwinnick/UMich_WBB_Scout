import type { ComponentType, ReactElement } from 'react'

/**
 * Page registry. Every `src/pages/<Name>.route.tsx` default-exports a PageRoute and is picked up
 * automatically (routes + sidebar), so parallel workstreams add pages without editing shared files.
 */
export interface PageRoute {
  path: string                 // '' for the index route, 'teams/:id' for detail pages
  element: ReactElement
  label?: string               // sidebar label; omit to hide from the sidebar
  icon?: ComponentType<{ size?: number; className?: string }>
  order?: number               // sidebar position (lower first)
  group?: NavGroup             // sidebar section; pages without one go under "Data and setup"
  adminOnly?: boolean          // hidden from the sidebar in a staff copy (the page still opens by address)
}

export type NavGroup = 'main' | 'scout' | 'teams' | 'insights' | 'admin'
/** Sidebar sections in order. `admin` is collapsed until opened: it is setup and reference, not daily work. */
export const NAV_GROUPS: { id: NavGroup; label: string | null }[] = [
  { id: 'main', label: null }, { id: 'scout', label: 'Scouting' }, { id: 'teams', label: 'Teams and staff' },
  { id: 'insights', label: 'Insights' }, { id: 'admin', label: 'Data and setup' },
]

const modules = import.meta.glob<{ default: PageRoute }>('./pages/*.route.tsx', { eager: true })

export const ROUTES: PageRoute[] = Object.values(modules).map((m) => m.default)
export const NAV = ROUTES.filter((r) => r.label).sort((a, b) => (a.order ?? 100) - (b.order ?? 100))
