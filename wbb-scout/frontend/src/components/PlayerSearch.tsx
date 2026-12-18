import clsx from 'clsx'
import { Search } from 'lucide-react'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { type SearchHit, usePlayerSearch } from '../lib/api/intl'
import { NAV } from '../routes'

type Hit = { key: string; name: string; detail: string; href: string; tag: string }
const KIND: Record<SearchHit['kind'], string> = { d1: 'D1', intl: 'International', path: 'Prospect', recruit: 'Recruit' }

/**
 * One search for the whole app: any player by name (D1, international, prospect, recruit) and any page.
 * `shortcut` makes this the box that Cmd/Ctrl+K and "/" jump to; `size="lg"` is the Home page version.
 */
export function PlayerSearch({ size = 'sm', shortcut = false, autoFocus = false }: { size?: 'sm' | 'lg'; shortcut?: boolean; autoFocus?: boolean }) {
  const nav = useNavigate()
  const id = useId()
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const box = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => { const t = setTimeout(() => setQ(text), 180); return () => clearTimeout(t) }, [text])
  useEffect(() => {
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])
  useEffect(() => {
    if (!shortcut) return
    const jump = (e: KeyboardEvent) => {
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((e.target as HTMLElement).tagName) || (e.target as HTMLElement).isContentEditable
      if (((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') || (e.key === '/' && !typing)) {
        e.preventDefault()
        input.current?.focus()
        input.current?.select()
      }
    }
    document.addEventListener('keydown', jump)
    return () => document.removeEventListener('keydown', jump)
  }, [shortcut])

  const ready = q.trim().length >= 2
  const { data, isFetching } = usePlayerSearch(q)
  const hits = useMemo<Hit[]>(() => {
    if (!ready) return []
    const needle = q.trim().toLowerCase()
    const pages = NAV.filter((n) => n.label!.toLowerCase().includes(needle))
      .map((n) => ({ key: `page-${n.path}`, name: n.label!, detail: 'Go to page', href: `/${n.path.replace(/\/:[^/]+\?$/, '')}`, tag: 'Page' }))
    const people = (data ?? []).map((h) => ({ key: `${h.kind}-${h.id}`, name: h.name, detail: h.detail, href: h.href, tag: h.level || KIND[h.kind] }))
    return [...people, ...pages]
  }, [data, q, ready])
  useEffect(() => setActive(0), [q])
  const go = (h: Hit) => { setOpen(false); setText(''); setQ(''); input.current?.blur(); nav(h.href) }
  const lg = size === 'lg'

  return (
    <div ref={box} className="relative">
      <div className={clsx('flex items-center gap-2 rounded-lg border border-line bg-surface', lg ? 'h-12 px-4' : 'h-9 px-2.5')}>
        <Search size={lg ? 18 : 14} aria-hidden className="icon-regular shrink-0 text-ink-3" />
        <input ref={input} value={text} type="search" name="search" autoComplete="off" spellCheck={false} role="combobox" autoFocus={autoFocus}
               aria-label="Search players and pages" aria-expanded={open && ready} aria-controls={`${id}-results`} aria-autocomplete="list"
               aria-activedescendant={open && hits[active] ? `${id}-hit-${active}` : undefined}
               placeholder={lg ? 'Search any player: D1, international, high school, WNBA…' : 'Search players…'}
               onChange={(e) => { setText(e.target.value); setOpen(true) }} onFocus={() => setOpen(true)}
               onKeyDown={(e) => {
                 if (e.key === 'ArrowDown') { e.preventDefault(); setActive((a) => Math.min(a + 1, hits.length - 1)) }
                 else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)) }
                 else if (e.key === 'Enter' && hits[active]) go(hits[active])
                 else if (e.key === 'Escape') { setOpen(false); input.current?.blur() }
               }}
               className={clsx('bare-input w-full min-w-0 bg-transparent text-ink placeholder:text-ink-3', lg ? 'text-lead' : 'text-ui')} />
        {shortcut && <kbd aria-hidden className="hidden shrink-0 rounded border border-line px-1.5 font-sans text-micro text-ink-3 md:block">⌘K</kbd>}
      </div>
      {open && ready && (
        <div id={`${id}-results`} role="listbox" aria-label="Search results"
             className="pop absolute inset-x-0 top-full z-30 mt-1.5 max-h-[420px] min-w-[280px] overflow-auto rounded-lg p-1">
          {hits.length ? hits.map((h, i) => (
            <button key={h.key} id={`${id}-hit-${i}`} type="button" role="option" aria-selected={i === active} tabIndex={-1}
                    onClick={() => go(h)} onMouseEnter={() => setActive(i)}
                    className={clsx('block w-full rounded-md px-2.5 py-2 text-start', i === active && 'bg-surface-2')}>
              <div className="flex items-baseline justify-between gap-3">
                <span className="truncate text-ui font-medium text-ink">{h.name}</span>
                <span className="shrink-0 text-micro font-medium text-ink-3">{h.tag}</span>
              </div>
              <div className="truncate text-caption text-ink-3" title={h.detail}>{h.detail}</div>
            </button>
          )) : <div role="status" className="px-2.5 py-3 text-caption text-ink-3">{isFetching ? 'Searching…' : `No player or page matches “${q.trim()}”. Try a last name only.`}</div>}
        </div>
      )}
    </div>
  )
}
