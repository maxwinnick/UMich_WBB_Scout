import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { ChevronRight, Moon, Sun } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { useStatus, type Status } from '../lib/api'
import { NAV, NAV_GROUPS } from '../routes'
import { PlayerSearch } from './PlayerSearch'


function useTheme() {
  const [theme, setTheme] = useState<'light' | 'dark' | null>(() => {
    try { return (localStorage.getItem('theme') as 'light' | 'dark' | null) } catch { return null }
  })
  useEffect(() => {
    if (!theme) return
    // every colour would otherwise animate at once: switch with transitions off, then restore them
    const root = document.documentElement
    root.classList.add('no-transitions')
    root.dataset.theme = theme
    void root.offsetHeight
    requestAnimationFrame(() => root.classList.remove('no-transitions'))
    try { localStorage.setItem('theme', theme) } catch { /* private mode */ }
  }, [theme])
  const isDark = theme ? theme === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches
  return { isDark, toggle: () => setTheme(isDark ? 'light' : 'dark') }
}

function Logo() {
  return (
    <NavLink to="/" className="flex items-center gap-2.5 rounded-md" aria-label="WBB Scout home">
      <svg viewBox="0 0 32 32" aria-hidden className="h-7 w-7 shrink-0">
        <circle cx="16" cy="16" r="14" fill="var(--accent)" />
        <path d="M2 16h28M16 2v28M6 6c5 4 5 16 0 20M26 6c-5 4-5 16 0 20" stroke="var(--surface)" strokeWidth="1.6" fill="none" />
      </svg>
      <span className="text-title font-semibold tracking-[-0.01em] text-ink">WBB Scout</span>
    </NavLink>
  )
}

const hrefOf = (path: string) => `/${path.replace(/\/:[^/]+\?$/, '')}`
const ITEM = 'flex shrink-0 items-center gap-2.5 rounded-md px-2.5 py-1.5 text-ui transition-colors'

function NavItem({ path, label, icon: Icon }: (typeof NAV)[number]) {
  return (
    <NavLink to={hrefOf(path)} end={path === ''} className={({ isActive }) => clsx(ITEM,
      isActive ? 'bg-surface-2 font-medium text-ink' : 'text-ink-2 hover:bg-surface-2 hover:text-ink')}>
      {({ isActive }) => (<>{Icon && <Icon size={16} aria-hidden className={clsx('shrink-0', isActive ? 'text-accent-ink' : 'text-ink-3')} />}{label}</>)}
    </NavLink>
  )
}

/** Daily work up top in named sections; setup and reference pages folded away until opened or in use. */
function Nav({ home, admin }: { home?: string; admin: boolean }) {
  const { pathname } = useLocation()
  // the first item is the home program's own desk, so it carries the program's name
  const inGroup = (g: string) => NAV.filter((n) => (n.group ?? 'admin') === g && (admin || !n.adminOnly)).map((n) => (n.path === '' && home ? { ...n, label: home } : n))
  const adminOpen = inGroup('admin').some((n) => pathname.startsWith(hrefOf(n.path)))
  return (
    <nav aria-label="Pages" className="-mx-1 flex gap-1 overflow-x-auto overscroll-x-contain px-1 md:mx-0 md:flex-col md:gap-5 md:overflow-visible md:px-0">
      {NAV_GROUPS.map((g) => {
        const items = inGroup(g.id)
        if (!items.length) return null
        if (g.id === 'admin') return (
          <details key={g.id} open={adminOpen || undefined} className="contents md:block [&[open]>summary>svg]:rotate-90">
            <summary className="hidden list-none items-center gap-1 rounded-md px-2.5 py-1 text-caption font-medium text-ink-3 hover:text-ink md:flex [&::-webkit-details-marker]:hidden">
              <ChevronRight size={12} aria-hidden className="shrink-0 transition-transform" />{g.label}
            </summary>
            <div className="contents md:mt-1 md:flex md:flex-col md:gap-0.5">{items.map((n) => <NavItem key={n.path} {...n} />)}</div>
          </details>
        )
        return (
          <div key={g.id} className="contents md:flex md:flex-col md:gap-0.5">
            {g.label && <div className="hidden px-2.5 pb-1 text-caption font-medium text-ink-3 md:block">{g.label}</div>}
            {items.map((n) => <NavItem key={n.path} {...n} />)}
          </div>
        )
      })}
    </nav>
  )
}

const seasonName = (springYear: number) => `${springYear - 1}–${String(springYear).slice(2)}`

/** Says where the data came from, when it was last ingested and which season it reaches — never just "live". */
function dataLabel(status?: Status): { title: string; detail: string; warning?: string } {
  const f = status?.freshness
  if (status?.data_source === 'demo') return { title: 'Demo data', detail: 'Synthetic players. Run the Synergy ingest to load real data.' }
  if (status?.data_source !== 'live') return { title: 'No data yet', detail: `Synergy credentials ${status?.synergy_configured ? 'set' : 'not configured'}` }
  const when = f?.updated_at ? new Date(f.updated_at) : null
  const updated = when && !isNaN(when.getTime())
    ? `updated ${when.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })}` : 'update date unknown'
  const through = f?.through_season ? ` · through ${seasonName(f.through_season)}` : ''
  return {
    title: 'Local Synergy data',
    detail: `${updated}${through}`,
    warning: f && !f.covers_current_season ? `No ${seasonName(f.current_season)} data yet` : undefined,
  }
}

/** Tells a staff copy when the admin has published a newer version. */
function UpdateNotice() {
  const { data } = useQuery({
    queryKey: ['settings-update'], staleTime: 300_000, retry: false,
    queryFn: async () => { const r = await fetch('/api/settings/update'); if (!r.ok) throw new Error(String(r.status)); return (await r.json()) as { available: boolean; latest: string | null; can_install: boolean } },
  })
  if (!data?.available) return null
  return <NavLink to="/settings" className="mt-1 block font-medium text-accent-ink underline underline-offset-2">Update to {data.latest} is ready</NavLink>
}

/** A client-side route change resets nothing: name the page in the tab title and move focus to the new view. */
function useRouteAnnounce() {
  const { pathname } = useLocation()
  const main = useRef<HTMLElement>(null)
  const first = useRef(true)
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      const h1 = main.current?.querySelector('h1')?.textContent?.trim()
      const nav = NAV.find((n) => `/${n.path.replace(/\/:[^/]+\??$/, '')}` === pathname)?.label
      document.title = [h1 || nav, 'WBB Scout'].filter(Boolean).join(' · ')
    })
    if (first.current) first.current = false
    else main.current?.focus({ preventScroll: true })
    return () => cancelAnimationFrame(frame)
  }, [pathname])
  return main
}

export default function Layout() {
  const main = useRouteAnnounce()
  const { data: status } = useStatus()
  const { isDark, toggle } = useTheme()
  const src = status?.data_source
  const label = dataLabel(status)
  const stale = src === 'live' && !status?.freshness?.covers_current_season

  return (
    <div className="flex min-h-full flex-col md:flex-row">
      <a href="#main" className="skip-link">Skip to content</a>
      <aside className="sticky top-0 z-20 flex shrink-0 flex-col gap-3 border-b border-line bg-surface px-4 py-3 md:h-screen md:w-60 md:gap-5 md:overflow-y-auto md:overscroll-contain md:border-b-0 md:border-e md:px-3 md:py-4">
        <div className="flex items-center justify-between md:px-1.5">
          <Logo />
          <button type="button" onClick={toggle} aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
                  className="press rounded-md p-2.5 text-ink-3 hover:bg-surface-2 hover:text-ink">
            {isDark ? <Sun size={16} aria-hidden /> : <Moon size={16} aria-hidden />}
          </button>
        </div>
        <PlayerSearch shortcut />
        <Nav home={status?.home_team?.short_name} admin={status?.role !== 'staff'} />
        {src && (
          <div className="mt-auto hidden px-2.5 text-caption text-ink-3 md:block">
            <div className="flex items-center gap-1.5 font-medium text-ink-2">
              <span aria-hidden className={clsx('h-1.5 w-1.5 shrink-0 rounded-full', src === 'live' && !stale ? 'bg-[var(--s3)]' : 'bg-accent')} />
              {label.title}
            </div>
            <div>{label.detail}</div>
            {label.warning && <div className="mt-0.5 font-medium text-ink">{label.warning}</div>}
            <UpdateNotice />
            {status?.version && <div className="mt-1">Version {status.version}{status.role === 'admin' ? ' · admin' : ''}</div>}
          </div>
        )}
      </aside>
      <main id="main" ref={main} tabIndex={-1} className="min-w-0 flex-1 px-4 py-6 outline-none md:px-10 md:py-9">
        <div className="mx-auto max-w-[1240px]"><Outlet /></div>
      </main>
    </div>
  )
}
