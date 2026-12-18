import { DndContext, DragOverlay, KeyboardSensor, PointerSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent, type DragStartEvent } from '@dnd-kit/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Link2, RotateCcw, Save, Trash2, UserMinus } from 'lucide-react'
import { useMemo, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Avatar } from '../components/network'
import { Card, Empty, Segmented } from '../components/ui'
import { useFits, useTeam, type Fit, type TeamDetail } from '../lib/api'
import { teamColor, useTeamStaff, type TeamStaff } from '../lib/api/coaches'
import { num, role as roleLabel, seasonLabel } from '../lib/format'

/* ----------------------------------------------------------------------------- model */

type Lane = 'G' | 'W' | 'B'
const LANES: { key: Lane; label: string; min: number }[] = [
  { key: 'G', label: 'Guards', min: 4 }, { key: 'W', label: 'Wings', min: 4 }, { key: 'B', label: 'Bigs', min: 3 },
]
const CAP = 15

interface Chip {
  id: string; name: string; role: string | null; cis_pct: number | null; origin: 'roster' | 'incoming' | 'portal'
  lane: Lane; join: number; last: number; from?: string | null; fills?: string[]; status?: string
}
interface Scenario { base: number; chips: Chip[] }

const laneOf = (role: string | null | undefined): Lane =>
  !role ? 'W' : /BallHandler/.test(role) ? 'G' : /Big/.test(role) ? 'B' : 'W'
const LEAVING = ['Departed', 'Transferred', 'In portal', 'Out of eligibility', 'Likely out of eligibility']

function initial(d: TeamDetail): Scenario {
  const base = d.team.season_year
  const chips: Chip[] = d.roster.map((p) => {
    const left = p.eligibility_left ?? Math.max(0, 4 - (p.exp ?? 1))
    return { id: p.player_id, name: p.name, role: p.role, cis_pct: p.cis_pct, origin: 'roster', lane: laneOf(p.role),
      join: base, last: LEAVING.includes(p.status) ? base : base + left, status: p.status }
  })
  d.incoming.forEach((p, i) => {
    if (chips.some((c) => c.id === p.player_id)) return
    const fr = /fresh|recruit|high school|hs/i.test(p.kind)
    chips.push({ id: p.player_id ?? `inc-${i}`, name: p.name, role: p.role, cis_pct: p.cis_pct_prev ?? null, origin: 'incoming',
      lane: laneOf(p.role), join: base + 1, last: base + (fr ? 4 : 2), from: p.from, status: p.kind })
  })
  return { base, chips }
}

const present = (c: Chip, y: number) => c.join <= y && y <= c.last

/* ----------------------------------------------------------------------------- board (Program workspace › Plan) */

interface SavedScenario { id: string; team_id: string; name: string; payload: Scenario; updated_at: string }

function useScenarios(teamId: string) {
  return useQuery({ queryKey: ['war-room', teamId], queryFn: async () => {
    const r = await fetch(`/api/war-room/scenarios?team_id=${teamId}`)
    if (!r.ok) throw new Error('scenarios')
    return (await r.json()) as SavedScenario[]
  } })
}

export function Board({ teamId, embedded = false }: { teamId: string; embedded?: boolean }) {
  const team = useTeam(teamId)
  const staff = useTeamStaff(teamId)
  const year = team.data?.team.season_year
  const [availableOnly, setAvailableOnly] = useState(true)
  const fits = useFits(teamId, year, availableOnly)
  const saved = useScenarios(teamId)
  const qc = useQueryClient()
  const [sc, setSc] = useState<Scenario | null>(null)
  const [scId, setScId] = useState<string | null>(null)
  const [scName, setScName] = useState('Plan A')
  const [dragging, setDragging] = useState<{ label: string; sub?: string } | null>(null)
  // keyboard: focus a card, Space to pick it up, arrow keys to move, Space to drop, Escape to cancel
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }), useSensor(KeyboardSensor))

  if (team.data && !sc) setSc(initial(team.data))  // first load: seed the board from the team (render-time init)

  const save = useMutation({
    mutationFn: async () => {
      const r = await fetch('/api/war-room/scenarios', { method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ id: scId, team_id: teamId, name: scName, payload: sc }) })
      if (!r.ok) throw new Error('save failed')
      return (await r.json()) as { id: string }
    },
    onSuccess: (r) => { setScId(r.id); qc.invalidateQueries({ queryKey: ['war-room', teamId] }) },
  })
  const del = useMutation({
    mutationFn: async (id: string) => { await fetch(`/api/war-room/scenarios/${id}`, { method: 'DELETE' }) },
    onSuccess: () => { setScId(null); qc.invalidateQueries({ queryKey: ['war-room', teamId] }) },
  })

  const conn = useMemo(() => connections(staff.data), [staff.data])

  if (team.isLoading || !sc) return <Empty>Loading the board…</Empty>
  if (!team.data) return <Empty>No team has this id. Pick one from the Programs page.</Empty>
  const d = team.data
  const years = [sc.base, sc.base + 1, sc.base + 2]
  const hue = teamColor(staff.data?.team?.color, 'var(--accent)')
  const onBoard = new Set(sc.chips.map((c) => c.id))
  const targets = (fits.data ?? []).filter((f) => !onBoard.has(f.player_id))

  const onStart = (e: DragStartEvent) => {
    const a = e.active.data.current as { label: string; sub?: string }
    setDragging(a)
  }
  const onEnd = (e: DragEndEvent) => {
    setDragging(null)
    const over = e.over?.id as string | undefined
    const a = e.active.data.current as { chipId?: string; year?: number; fit?: Fit }
    if (!over) return
    setSc((s) => {
      if (!s) return s
      const chips = [...s.chips]
      if (a.fit) {
        if (over === 'out') return s
        const [yy, lane] = over.split(':')
        const y = Number(yy)
        chips.push({ id: a.fit.player_id, name: a.fit.name, role: a.fit.role, cis_pct: a.fit.cis_pct, origin: 'portal',
          lane: lane as Lane, join: Math.max(y, s.base + 1), last: Math.max(y, s.base + 1) + 1, from: a.fit.from_team, fills: a.fit.fills })
        return { ...s, chips }
      }
      const i = chips.findIndex((c) => c.id === a.chipId)
      if (i < 0) return s
      const c = { ...chips[i] }
      const from = a.year ?? s.base
      if (over === 'out') {
        if (c.origin !== 'roster' && from <= c.join) { chips.splice(i, 1); return { ...s, chips } }
        c.last = Math.max(c.origin === 'roster' ? s.base : c.join, from - 1)
      } else {
        const [yy, lane] = over.split(':')
        const y = Number(yy)
        c.lane = lane as Lane
        if (y > c.last) c.last = y
        if (y < c.join && c.origin !== 'roster') c.join = Math.max(y, s.base + 1)
      }
      chips[i] = c
      return { ...s, chips }
    })
  }

  return (
    <div style={{ ['--team' as string]: hue }}>
      <div className={clsx('relative mb-5 overflow-hidden card rounded-xl', embedded && 'mb-4')}>
        {!embedded && <div className="absolute inset-x-0 top-0 h-1.5" style={{ background: 'var(--team)' }} />}
        <div className={clsx('flex flex-wrap items-end justify-between gap-4', embedded ? 'px-5 py-3' : 'p-5 pt-6')}>
          {embedded ? <div className="text-ui text-ink-2">Plan the next two seasons: drag players between lanes, onto departures, or pull portal targets in.</div> : <div className="flex items-center gap-4">
            {staff.data?.team?.logo && <img src={staff.data.team.logo} alt="" className="h-14 w-14" />}
            <div>
              <div className="text-ui font-medium text-ink-3">War Room · {d.team.conference}</div>
              <h1 className="font-display text-h1 font-semibold text-ink">
                <Link to={`/teams/${teamId}`} className="hover:underline">{d.team.name}</Link>
              </h1>
            </div>
          </div>}
          <div className="flex flex-wrap items-center gap-2">
            <select value={scId ?? ''} onChange={(e) => {
              const s = saved.data?.find((x) => x.id === e.target.value)
              if (s) { setSc(s.payload); setScId(s.id); setScName(s.name) } else { setScId(null) }
            }} className="rounded-lg border border-line bg-surface px-2 py-1.5 text-ui">
              <option value="">Unsaved plan</option>
              {saved.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
            <input value={scName} onChange={(e) => setScName(e.target.value)} className="w-32 rounded-lg border border-line bg-surface px-2 py-1.5 text-ui" aria-label="Scenario name" />
            <Btn onClick={() => save.mutate()} disabled={save.isPending}><Save size={14} /> {save.isPending ? 'Saving…' : scId ? 'Save' : 'Save as'}</Btn>
            {scId && <Btn onClick={() => del.mutate(scId)} subtle><Trash2 size={14} /></Btn>}
            <Btn onClick={() => { setSc(initial(d)); setScId(null) }} subtle><RotateCcw size={14} /> Reset</Btn>
          </div>
        </div>
      </div>

      <DndContext sensors={sensors} onDragStart={onStart} onDragEnd={onEnd} onDragCancel={() => setDragging(null)}>
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_320px]">
          <div className="min-w-0">
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
              {years.map((y) => (
                <SeasonColumn key={y} year={y} base={sc.base} chips={sc.chips.filter((c) => present(c, y))}
                              leaving={sc.chips.filter((c) => c.last === y - 1 && y > sc.base)} conn={conn} />
              ))}
            </div>
            <OutBin />
            <NeedsStrip d={d} chips={sc.chips} base={sc.base} />
          </div>
          <div className="space-y-5">
            <Card title="Portal targets" subtitle={`Best fits from the ${d.team.season_year} transfer class · drag onto the board`}
                  action={<Segmented value={availableOnly ? 'a' : 'all'} onChange={(v) => setAvailableOnly(v === 'a')}
                                     options={[{ value: 'a', label: 'Open' }, { value: 'all', label: 'All' }]} />}>
              <div className="max-h-[520px] space-y-1.5 overflow-auto pr-1">
                {fits.isLoading ? <Empty>Loading…</Empty> : targets.slice(0, 40).map((f) => <TargetCard key={f.player_id} f={f} tie={conn.get(f.from_team)} />)}
              </div>
            </Card>
            <StaffRail data={staff.data} />
          </div>
        </div>
        <DragOverlay dropAnimation={null}>
          {dragging && (
            <div className="rotate-2 rounded-lg border border-line bg-surface px-3 py-2 text-ui font-semibold text-ink shadow-xl">
              {dragging.label}{dragging.sub && <div className="text-micro font-normal text-ink-3">{dragging.sub}</div>}
            </div>
          )}
        </DragOverlay>
      </DndContext>
    </div>
  )
}

function Btn({ children, onClick, disabled, subtle }: { children: ReactNode; onClick: () => void; disabled?: boolean; subtle?: boolean }) {
  return (
    <button onClick={onClick} disabled={disabled}
            className={clsx('inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-ui font-semibold disabled:opacity-50',
              subtle ? 'border border-line text-ink-2 hover:bg-surface-2' : 'bg-ink text-surface hover:opacity-90')}>
      {children}
    </button>
  )
}

/* ----------------------------------------------------------------------------- columns & lanes */

function SeasonColumn({ year, base, chips, leaving, conn }: {
  year: number; base: number; chips: Chip[]; leaving: Chip[]; conn: Map<string, string>
}) {
  const n = chips.length
  const core = [...chips].map((c) => c.cis_pct ?? 0).sort((a, b) => b - a).slice(0, 8)
  const coreAvg = core.length ? core.reduce((a, b) => a + b, 0) / core.length : null
  const over = n > CAP
  return (
    <section className="flex min-w-0 flex-col card rounded-xl">
      <header className="border-b border-line px-4 py-3">
        <div className="flex items-baseline justify-between">
          <div className="font-display text-h3 font-semibold text-ink">{seasonLabel(year)}</div>
          <div className={clsx('font-display text-h3 font-semibold tabular', over ? 'text-neg-ink' : 'text-ink')}>
            {n}<span className="text-body text-ink-3">/{CAP}</span>
          </div>
        </div>
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface-2">
          <div className="h-full rounded-full" style={{ width: `${Math.min(100, (n / CAP) * 100)}%`, background: over ? 'var(--neg)' : 'var(--team)' }} />
        </div>
        <div className="mt-1.5 flex justify-between text-micro text-ink-3">
          <span>{year === base ? 'Current roster' : `${leaving.length} gone from last year`}</span>
          <span>top-8 CIS avg {coreAvg == null ? '—' : num(coreAvg)}</span>
        </div>
      </header>
      <div className="flex-1 space-y-2 p-2.5">
        {LANES.map((l) => {
          const cs = chips.filter((c) => c.lane === l.key).sort((a, b) => (b.cis_pct ?? -1) - (a.cis_pct ?? -1))
          return (
            <LaneDrop key={l.key} id={`${year}:${l.key}`} label={l.label} short={cs.length < l.min} count={cs.length} min={l.min}>
              {cs.map((c) => <ChipCard key={c.id} c={c} year={year} base={base} tie={c.from ? conn.get(c.from) : undefined} />)}
            </LaneDrop>
          )
        })}
      </div>
    </section>
  )
}

function LaneDrop({ id, label, children, short, count, min }: { id: string; label: string; children: ReactNode; short: boolean; count: number; min: number }) {
  const { isOver, setNodeRef } = useDroppable({ id })
  return (
    <div ref={setNodeRef} className={clsx('min-h-[72px] rounded-lg border border-dashed p-1.5 transition-colors',
      isOver ? 'border-[var(--team)] bg-[color-mix(in_oklab,var(--team)_10%,var(--surface))]' : 'border-line bg-surface-2/50')}>
      <div className="mb-1 flex items-center justify-between px-1 text-micro font-semibold uppercase tracking-wider">
        <span className="text-ink-3">{label}</span>
        <span className={clsx('tabular', short ? 'text-neg-ink' : 'text-ink-3')}>{count}{short && ` · need ${min - count}`}</span>
      </div>
      <div className="space-y-1">{children}</div>
    </div>
  )
}

const ORIGIN_STYLE: Record<Chip['origin'], string> = {
  roster: '', incoming: 'border-l-[3px] border-l-[var(--s3)]', portal: 'border-l-[3px] border-l-[var(--accent)]',
}

function ChipCard({ c, year, base, tie }: { c: Chip; year: number; base: number; tie?: string }) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({
    id: `${c.id}@${year}`, data: { chipId: c.id, year, label: c.name, sub: roleLabel(c.role) },
  })
  const yrsLeft = c.last - year
  const finalYear = yrsLeft === 0
  return (
    <div ref={setNodeRef} {...listeners} {...attributes}
         className={clsx('group flex cursor-grab items-center gap-2 rounded-md border border-line bg-surface px-2 py-1.5 active:cursor-grabbing',
           ORIGIN_STYLE[c.origin], isDragging && 'opacity-30')}>
      <CisDot v={c.cis_pct} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1 truncate text-ui font-semibold leading-tight text-ink">
          {c.origin === 'roster' ? <Link to={`/players/${c.id}`} onPointerDown={(e) => e.stopPropagation()} className="truncate hover:underline">{c.name}</Link> : <span className="truncate">{c.name}</span>}
          {tie && <span title={tie}><Link2 size={11} className="shrink-0 text-accent-ink" /></span>}
        </div>
        <div className="truncate text-micro leading-tight text-ink-3">
          {roleLabel(c.role)}{c.origin !== 'roster' && c.from ? ` · from ${c.from}` : ''}
        </div>
      </div>
      <div className="shrink-0 text-right">
        {year === base && c.status && c.origin === 'roster' && LEAVING.includes(c.status)
          ? <span className="text-micro font-semibold text-neg-ink">{c.status}</span>
          : <span className={clsx('text-micro font-semibold tabular', finalYear ? 'text-accent-ink' : 'text-ink-3')}>{finalYear ? 'final yr' : `+${yrsLeft}`}</span>}
      </div>
    </div>
  )
}

/** CIS percentile as a small filled ring: 0 empty → 100 full. */
function CisDot({ v }: { v: number | null }) {
  const p = v == null ? 0 : Math.max(0, Math.min(100, v))
  return (
    <div className="relative h-7 w-7 shrink-0" title={v == null ? 'no D1 data' : `CIS ${num(v)}th pct`}>
      <svg viewBox="0 0 36 36" className="h-full w-full -rotate-90">
        <circle cx="18" cy="18" r="15" fill="none" stroke="var(--surface-2)" strokeWidth="5" />
        <circle cx="18" cy="18" r="15" fill="none" stroke="var(--t-starter)" strokeWidth="5" strokeDasharray={`${(p / 100) * 94.2} 94.2`} />
      </svg>
      <div className="absolute inset-0 flex items-center justify-center text-micro font-bold tabular text-ink-2">{v == null ? '–' : Math.round(v)}</div>
    </div>
  )
}

function OutBin() {
  const { isOver, setNodeRef } = useDroppable({ id: 'out' })
  return (
    <div ref={setNodeRef} className={clsx('mt-3 flex items-center justify-center gap-2 rounded-xl border-2 border-dashed py-4 text-ui font-medium transition-colors',
      isOver ? 'border-neg bg-[color-mix(in_oklab,var(--neg)_10%,var(--surface))] text-neg-ink' : 'border-line text-ink-3')}>
      <UserMinus size={16} /> Drop here to mark a departure (portal, pro, graduation) from that season on
    </div>
  )
}

/* ----------------------------------------------------------------------------- rails */

function TargetCard({ f, tie }: { f: Fit; tie?: string }) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: `t:${f.player_id}`, data: { fit: f, label: f.name, sub: f.from_team } })
  return (
    <div ref={setNodeRef} {...listeners} {...attributes}
         className={clsx('cursor-grab rounded-lg border border-line bg-surface px-2.5 py-2 hover:border-ink-3 active:cursor-grabbing', isDragging && 'opacity-30')}>
      <div className="flex items-center gap-2">
        <CisDot v={f.cis_pct} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1 truncate text-ui font-semibold text-ink">
            {f.name}{f.step_up && <span className="rounded bg-surface-2 px-1 text-micro font-semibold uppercase text-ink-3">step up</span>}
          </div>
          <div className="truncate text-micro text-ink-3">{roleLabel(f.role)} · {f.from_team}</div>
        </div>
        <div className="text-right">
          <div className="font-display text-lead font-semibold tabular text-ink">{num(f.score)}</div>
          <div className="text-micro uppercase text-ink-3">fit</div>
        </div>
      </div>
      {(f.fills.length > 0 || tie) && (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {tie && <span className="inline-flex items-center gap-1 rounded bg-accent-soft px-1.5 py-0.5 text-micro font-medium text-accent-ink"><Link2 size={10} />{tie}</span>}
          {f.fills.slice(0, 3).map((x) => <span key={x} className="rounded bg-surface-2 px-1.5 py-0.5 text-micro text-ink-2">{x}</span>)}
        </div>
      )}
    </div>
  )
}

/** team name -> "Coach X was AC there 2022-24" for current on-court staff. */
function connections(d?: TeamStaff): Map<string, string> {
  const m = new Map<string, string>()
  d?.connections?.forEach((c) => {
      if (!c.team_name || c.title_norm === 'Other') return
      const s = `${c.name} (${c.title_norm}) there ${seasonLabel(c.start_year)}${c.end_year > c.start_year ? `–${String(c.end_year).slice(2)}` : ''}`
      m.set(c.team_name, m.has(c.team_name) ? `${m.get(c.team_name)}; ${s}` : s)
    })
  return m
}

function StaffRail({ data }: { data?: TeamStaff }) {
  if (!data?.staff.length) return null
  const on = data.staff.filter((s) => ['HC', 'AHC', 'AC', 'DPD'].includes(s.title_norm))
  const cont = data.continuity.find((c) => c.season_year === data.season_year)
  const ties = data.connections ?? []
  return (
    <Card title={`${seasonLabel(data.season_year)} staff`} subtitle={cont?.retained_pct != null ? `${Math.round(cont.retained_pct)}% retained from last year · ${ties.length} prior-school ties` : undefined}>
      <ul className="space-y-1.5">
        {on.map((s) => (
          <li key={s.name}>
            <Link to={s.coach_id ? `/coaches/${s.coach_id}` : '#'} className="flex items-center gap-2 rounded-md p-1 hover:bg-surface-2">
              <Avatar src={s.image_url} name={s.name} size={30} ring={s.title_norm === 'HC' ? 'var(--team)' : undefined} />
              <div className="min-w-0">
                <div className="truncate text-ui font-semibold text-ink">{s.name}</div>
                <div className="truncate text-micro text-ink-3">{s.title_norm}{s.tenure ? ` · yr ${s.tenure}` : ''}{s.is_recruiting ? ' · recruiting' : ''}</div>
              </div>
            </Link>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-micro leading-snug text-ink-3"><Link2 size={10} className="inline" /> on a target = someone on this staff coached at her current school.</p>
    </Card>
  )
}

function NeedsStrip({ d, chips, base }: { d: TeamDetail; chips: Chip[]; base: number }) {
  const added = chips.filter((c) => c.origin === 'portal' && present(c, base + 1))
  const filled = new Set(added.flatMap((c) => c.fills ?? []))
  if (!d.needs.length) return null
  return (
    <Card title={`Needs for ${seasonLabel(base + 1)}`} subtitle="From minutes and skills leaving · ticks light up as portal targets on the board cover them" className="mt-5">
      <div className="flex flex-wrap gap-2">
        {d.needs.map((n) => {
          const ok = filled.has(n.skill)
          return (
            <div key={n.skill} className={clsx('rounded-lg border px-3 py-2', ok ? 'border-[var(--s3)] bg-[color-mix(in_oklab,var(--s3)_10%,var(--surface))]' : 'border-line')}>
              <div className="text-ui font-semibold text-ink">{ok ? '✓ ' : ''}{n.skill}</div>
              <div className="text-micro text-ink-3">{Math.round(n.lost_share * 100)}% of it leaving{n.who.length ? ` · ${n.who.slice(0, 2).join(', ')}` : ''}</div>
            </div>
          )
        })}
      </div>
    </Card>
  )
}
