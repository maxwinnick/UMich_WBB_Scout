import clsx from 'clsx'
import type { ReactNode } from 'react'
import type { Tier } from '../lib/api'
import { signed } from '../lib/format'

export function Card({ title, subtitle, action, children, className, info }: {
  title?: ReactNode; subtitle?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; info?: string
}) {
  return (
    <section className={clsx('card rounded-xl p-5', className)}>
      {(title || action) && (
        <header className="mb-4 flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
          <div className="min-w-0">
            {title && <h2 className="text-title font-semibold text-ink">{title}{info && <InfoTip term={info} />}</h2>}
            {subtitle && <p className="mt-0.5 text-ui text-ink-3">{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      {children}
    </section>
  )
}

export function Kpi({ label, value, hint, info }: { label: string; value: ReactNode; hint?: ReactNode; info?: string }) {
  return (
    <div className="card rounded-xl px-5 py-4">
      <div className="text-caption font-medium text-ink-3">{label}{info && <InfoTip term={info} />}</div>
      <div className="mt-1.5 text-kpi font-semibold tabular text-ink">{value}</div>
      {hint && <div className="mt-1.5 text-caption text-ink-3">{hint}</div>}
    </div>
  )
}

/** Page title with one quiet line of context above it and the page's main control on the trailing side. */
export function PageHeader({ eyebrow, title, children }: { eyebrow?: string; title: string; children?: ReactNode }) {
  return (
    <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {eyebrow && <div className="mb-1 text-ui text-ink-3">{eyebrow}</div>}
        <h1 className="text-h1 font-semibold text-ink">{title}</h1>
      </div>
      {children}
    </div>
  )
}

const TIER_VAR: Record<Tier, string> = {
  Star: '--t-star', Starter: '--t-starter', Rotation: '--t-rotation', Reserve: '--t-reserve', 'No D1 record': '--t-none', Unlinked: '--surface-2',
}

export function TierBadge({ tier }: { tier: Tier }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-caption font-medium text-ink-2">
      <span className="h-2.5 w-2.5 rounded-sm" style={{ background: `var(${TIER_VAR[tier]})` }} />
      {tier}
    </span>
  )
}

/** Inline diverging bar for value-over-rank: blue right = under-ranked, red left = over-ranked. */
export function VorBar({ value, max = 60 }: { value: number | null; max?: number }) {
  if (value === null || value === undefined) return <span className="text-ink-3">—</span>
  const w = Math.min(Math.abs(value) / max, 1) * 50
  return (
    <div className="flex items-center gap-2">
      <div className="relative h-2 w-24 rounded-full bg-surface-2">
        <div className="absolute top-[-2px] left-1/2 h-3 w-px bg-[var(--mid)]" />
        <div
          className="absolute top-0 h-2"
          style={{
            width: `${w}%`,
            left: value >= 0 ? '50%' : `${50 - w}%`,
            background: value >= 0 ? 'var(--pos)' : 'var(--neg)',
            borderRadius: value >= 0 ? '0 4px 4px 0' : '4px 0 0 4px',
          }}
        />
      </div>
      <span className="w-9 text-right text-caption tabular text-ink-2">{signed(value)}</span>
    </div>
  )
}

export function Select<T extends string | number>({ label, value, onChange, options, all = 'All' }: {
  label: string; value: T | ''; onChange: (v: T | '') => void; options: { value: T; label: string }[]; all?: string
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-caption font-medium text-ink-3">{label}</span>
      <select
        value={value}
        onChange={(e) => {
          const raw = e.target.value
          const opt = options.find((o) => String(o.value) === raw)
          onChange(opt ? opt.value : '')
        }}
        className="h-9 min-w-[140px] rounded-lg border border-line bg-surface px-3 text-ui text-ink focus-visible:border-accent"
      >
        <option value="">{all}</option>
        {options.map((o) => <option key={String(o.value)} value={String(o.value)}>{o.label}</option>)}
      </select>
    </label>
  )
}

export function Segmented<T extends string>({ value, onChange, options }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: string }[]
}) {
  return (
    <div role="group" className="inline-flex rounded-lg bg-surface-2 p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={value === o.value}
          onClick={() => onChange(o.value)}
          className={clsx('press whitespace-nowrap rounded-md px-3 py-1.5 text-caption font-medium',
            value === o.value ? 'card text-ink' : 'text-ink-3 hover:text-ink')}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function Legend({ items }: { items: { label: string; color: string; shape?: 'dot' | 'line' }[] }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-caption text-ink-2">
      {items.map((i) => (
        <span key={i.label} className="inline-flex items-center gap-1.5">
          {i.shape === 'line'
            ? <span className="h-0.5 w-4 rounded" style={{ background: i.color }} />
            : <span className="h-2.5 w-2.5 rounded-full" style={{ background: i.color }} />}
          {i.label}
        </span>
      ))}
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div role="status" className="flex min-h-40 items-center justify-center px-4 text-center text-ui text-ink-3">{children}</div>
}

export function TooltipBox({ children }: { children: ReactNode }) {
  return (
    <div className="pop rounded-lg px-3 py-2 text-caption text-ink">{children}</div>
  )
}

// ---- Explanations ------------------------------------------------------------

import { Info } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { GLOSSARY } from '../lib/glossary'

/** ⓘ next to a metric: hover or click for a plain-English explanation from the glossary. */
export function InfoTip({ term, className }: { term: keyof typeof GLOSSARY | string; className?: string }) {
  const t = GLOSSARY[term]
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLSpanElement>(null)
  const id = useId()
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc) }
  }, [open])
  if (!t) return null
  return (
    <span ref={ref} className={clsx('relative inline-flex align-middle', className)}
          onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button type="button" aria-label={`About ${t.title}`} aria-expanded={open} aria-describedby={open ? id : undefined}
              onClick={() => setOpen((o) => !o)} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}
              className="hit ms-1 rounded-full text-ink-3 hover:text-accent-ink">
        <Info size={13} aria-hidden />
      </button>
      {open && (
        <span role="tooltip" id={id}
              className="pop absolute left-1/2 top-full z-50 mt-1.5 w-72 max-w-[80vw] -translate-x-1/2 rounded-lg p-3 text-start text-caption font-normal normal-case leading-relaxed tracking-normal text-ink-2">
          <span className="mb-1 block font-semibold text-ink">{t.title}</span>
          {t.short}
          {t.formula && <span className="mt-1.5 block rounded bg-surface-2 px-2 py-1 font-mono text-micro text-ink-2">{t.formula}</span>}
          <a href={`/how-it-works#${term}`} className="mt-1.5 block text-accent-ink underline underline-offset-2">Read more about {t.title} in How it works</a>
        </span>
      )}
    </span>
  )
}
