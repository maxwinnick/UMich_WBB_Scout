import clsx from 'clsx'
import { ArrowDownRight, ArrowUpRight, ChevronRight, Search, Star, X } from 'lucide-react'
import { useMemo, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { CartesianGrid, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from 'recharts'
import { Avatar, CareerStrip } from '../components/network'
import { Card, Empty, Segmented, TooltipBox } from '../components/ui'
import { useTeams } from '../lib/api'
import { TITLE_COLOR, TITLE_LABEL, teamColor, useCoach } from '../lib/api/coaches'
import {
  useLeagueChanges, usePlayerCoaches, useProgram, type LeagueChange, type Program as ProgramData, type RosterLane,
  type StaffLane, type Transition,
} from '../lib/api/program'
import { num, pct, role as roleLabel, seasonLabel, signed } from '../lib/format'
import { Board } from './WarRoom'

type Sel = { kind: 'coach' | 'player'; id: string } | null
const parseSel = (s: string | null): Sel => (s?.startsWith('c:') ? { kind: 'coach', id: s.slice(2) } : s?.startsWith('p:') ? { kind: 'player', id: s.slice(2) } : null)
const LABEL_W = 190

/* =============================================================================== page */

export default function Program() {
  const { teamId } = useParams()
  return teamId ? <Workspace teamId={teamId} /> : <League />
}

function TeamSwitcher({ current }: { current?: string }) {
  const { data } = useTeams()
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const nav = useNavigate()
  const list = (data?.teams ?? []).filter((t) => t.full_name.toLowerCase().includes(q.toLowerCase())).slice(0, 12)
  return (
    <div className="relative w-full max-w-xs">
      <div className="flex items-center gap-2 rounded-lg border border-line bg-surface px-3 py-1.5">
        <Search size={14} className="text-ink-3" />
        <input value={q} onChange={(e) => { setQ(e.target.value); setOpen(true) }} onFocus={() => setOpen(true)}
               onBlur={() => setTimeout(() => setOpen(false), 150)}
               placeholder={current ? 'Switch program…' : 'Find a program…'} className="w-full bg-transparent text-ui bare-input" />
      </div>
      {open && q && list.length > 0 && (
        <ul className="absolute z-30 mt-1 w-full overflow-hidden rounded-lg border border-line bg-surface py-1 shadow-lg">
          {list.map((t) => (
            <li key={t.team_id}>
              <button onMouseDown={() => { nav(`/program/${t.team_id}`); setQ('') }}
                      className="flex w-full justify-between gap-2 px-3 py-1.5 text-left text-ui hover:bg-surface-2">
                <span className="font-medium text-ink">{t.full_name}</span><span className="truncate text-ink-3">{t.conference}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/* =============================================================================== workspace */

function Workspace({ teamId }: { teamId: string }) {
  const { data, isLoading, error } = useProgram(teamId)
  const [sp, setSp] = useSearchParams()
  const mode = sp.get('mode') === 'plan' ? 'plan' : 'history'
  const set = (k: string, v: string | null) => { const n = new URLSearchParams(sp); if (v == null) n.delete(k); else n.set(k, v); setSp(n, { replace: true }) }
  const sel = parseSel(sp.get('sel'))
  const [hover, setHover] = useState<Sel>(null)

  if (isLoading) return <Empty>Loading the program…</Empty>
  if (error || !data) return <Empty>No program has this id. Use “Find a program” above to pick one.</Empty>
  const years = data.seasons.map((s) => s.season_year)
  const season = Number(sp.get('season')) || years[years.length - 1]
  const hue = teamColor(data.team.color, 'var(--accent)')
  const focus = hover ?? sel
  const scope = sp.get('players') === 'all' ? 'all' : 'around'
  // default: the players in the transition-colors being looked at (last season + this season), plus a selected player
  const roster = scope === 'all' ? data.roster : data.roster.filter((p) =>
    p.cells.some((c) => c.season_year === season || c.season_year === season - 1) || (sel?.kind === 'player' && sel.id === p.player_id))

  return (
    <div style={{ ['--team' as string]: hue }}>
      <header className="relative mb-4 overflow-hidden card rounded-xl">
        <div className="absolute inset-x-0 top-0 h-1.5" style={{ background: 'var(--team)' }} />
        <div className="flex flex-wrap items-center justify-between gap-4 p-5 pt-6">
          <div className="flex items-center gap-4">
            {data.team.logo && <img src={data.team.logo} alt="" className="h-14 w-14" />}
            <div>
              <div className="text-ui font-medium text-ink-3">
                <Link to="/program" className="hover:underline">Programs</Link> · {data.team.conference}
              </div>
              <h1 className="font-display text-h1 font-semibold text-ink">{data.team.name}</h1>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <TeamSwitcher current={teamId} />
            <Segmented value={mode} onChange={(v) => set('mode', v === 'plan' ? 'plan' : null)}
                       options={[{ value: 'history', label: 'History' }, { value: 'plan', label: 'Plan next seasons' }]} />
            <Link to={`/teams/${teamId}`} className="text-ui text-ink-3 hover:text-ink">Team stats →</Link>
          </div>
        </div>
        <SeasonStrip data={data} season={season} onPick={(y) => set('season', String(y))} />
      </header>

      {mode === 'plan' ? <Board key={teamId} teamId={teamId} embedded /> : (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
          <div className="min-w-0 space-y-4">
            <Lanes title="Coaching staff" sub="Who was on the staff each season · click a coach to see the players they had here">
              {data.staff.filter((l) => l.cells.some((c) => ['HC', 'AHC', 'AC', 'DPD'].includes(c.title_norm))).map((l) => (
                <StaffRow key={l.coach_id} lane={l} years={years} season={season} focus={focus} roster={data.roster}
                          selected={sel?.kind === 'coach' && sel.id === l.coach_id}
                          onHover={(h) => setHover(h ? { kind: 'coach', id: l.coach_id } : null)}
                          onClick={() => set('sel', sel?.id === l.coach_id ? null : `c:${l.coach_id}`)} />
              ))}
            </Lanes>
            <Lanes title="Players" sub="Shaded by impact (CIS percentile) · ★ came with a coach · ↘ transfer in · ↗ transferred out (orange = followed a coach) · ✕ no D1 season after"
                   action={<Segmented value={scope} onChange={(v) => set('players', v === 'all' ? 'all' : null)}
                     options={[{ value: 'around', label: `${seasonLabel(season - 1)} & ${seasonLabel(season)}` }, { value: 'all', label: 'All seasons' }]} />}>
              {roster.map((p) => (
                <PlayerRow key={p.player_id} lane={p} years={years} season={season} focus={focus} staff={data.staff}
                           selected={sel?.kind === 'player' && sel.id === p.player_id}
                           onHover={(h) => setHover(h ? { kind: 'player', id: p.player_id } : null)}
                           onClick={() => set('sel', sel?.id === p.player_id ? null : `p:${p.player_id}`)} />
              ))}
              {!roster.length && <Empty>No player data for these seasons.</Empty>}
            </Lanes>
          </div>
          <div className="space-y-4 xl:sticky xl:top-4 xl:self-start">
            {sel && <Inspector sel={sel} onClose={() => set('sel', null)} teamId={teamId} />}
            <TransitionPanel t={data.transitions.find((x) => x.season_year === season)} season={season} teamName={data.team.name}
                             onPlayer={(id) => set('sel', `p:${id}`)} />
          </div>
        </div>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------------------- season strip */

function confColor(c: number) {
  return c >= 80 ? 'var(--s3)' : c >= 60 ? '#d4a017' : 'var(--neg)'
}

function SeasonStrip({ data, season, onPick }: { data: ProgramData; season: number; onPick: (y: number) => void }) {
  const tr = new Map(data.transitions.map((t) => [t.season_year, t]))
  return (
    <div className="scroll-x border-t border-line" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
      <div className="grid min-w-[760px]" style={{ gridTemplateColumns: `${LABEL_W}px repeat(${data.seasons.length}, minmax(0,1fr))` }}>
        <div className="flex items-center px-5 text-caption font-medium text-ink-3">Season · head coach</div>
        {data.seasons.map((s) => {
          const change = tr.get(s.season_year)?.hc_change
          const on = s.season_year === season
          return (
            <button key={s.season_year} onClick={() => onPick(s.season_year)}
                    title={`${seasonLabel(s.season_year)} · staff confidence ${s.confidence}${s.flags ? ` — ${s.flags}` : ''}`}
                    className={clsx('relative border-l border-line px-2.5 py-2.5 text-left transition-colors',
                      on ? 'bg-[color-mix(in_oklab,var(--team)_12%,var(--surface))]' : 'hover:bg-surface-2')}>
              {change && <span className="absolute inset-y-1 left-0 w-1 rounded-r bg-accent" />}
              {on && <span className="absolute inset-x-0 bottom-0 h-0.5" style={{ background: 'var(--team)' }} />}
              <div className="flex items-center justify-between gap-1">
                <span className={clsx('font-display text-lead font-semibold tabular', on ? 'text-ink' : 'text-ink-2')}>{seasonLabel(s.season_year)}</span>
                <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: confColor(s.confidence) }} />
              </div>
              <div className={clsx('mt-1 truncate text-caption', change ? 'font-semibold text-accent-ink' : 'text-ink-3')}>
                {change ? 'New: ' : ''}{s.hc_name ?? 'unknown'}
              </div>
            </button>
          )
        })}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------------------- lanes */

function Lanes({ title, sub, action, children }: { title: string; sub: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="overflow-hidden card rounded-xl">
      <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-line px-5 py-3">
        <div className="min-w-0">
          <h2 className="text-title font-semibold text-ink">{title}</h2>
          <p className="text-caption text-ink-3">{sub}</p>
        </div>
        {action}
      </header>
      <div className="scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways"><div className="min-w-[760px] py-1">{children}</div></div>
    </section>
  )
}

function rowGrid(n: number) {
  return { gridTemplateColumns: `${LABEL_W}px repeat(${n}, minmax(0,1fr))` }
}

/** Seasons a selection touches, for cross-highlighting between lanes. */
function focusSeasons(focus: Sel, staff: StaffLane[], roster: RosterLane[]): Set<number> | null {
  if (!focus) return null
  if (focus.kind === 'coach') return new Set(staff.find((l) => l.coach_id === focus.id)?.cells.map((c) => c.season_year) ?? [])
  return new Set(roster.find((p) => p.player_id === focus.id)?.cells.map((c) => c.season_year) ?? [])
}

function StaffRow({ lane, years, season, focus, roster, selected, onHover, onClick }: {
  lane: StaffLane; years: number[]; season: number; focus: Sel; roster: RosterLane[]; selected: boolean
  onHover: (h: boolean) => void; onClick: () => void
}) {
  const fs = focusSeasons(focus, [lane], roster)
  const self = focus?.kind === 'coach' && focus.id === lane.coach_id
  const related = focus?.kind === 'player' && fs ? lane.cells.some((c) => fs.has(c.season_year)) : true
  const dim = focus && !self && !related
  const cells = new Map(lane.cells.map((c) => [c.season_year, c]))
  return (
    <div className={clsx('grid cursor-pointer items-center transition-opacity', dim && 'opacity-25', selected && 'bg-surface-2')} style={rowGrid(years.length)}
         onMouseEnter={() => onHover(true)} onMouseLeave={() => onHover(false)} onClick={onClick}>
      <div className="flex min-w-0 items-center gap-2 px-3 py-1">
        <Avatar src={lane.image_url} name={lane.name} size={22} />
        <span className={clsx('truncate text-ui', selected ? 'font-bold text-ink' : 'font-medium text-ink')}>{lane.name}</span>
      </div>
      {years.map((y) => {
        const c = cells.get(y)
        const hit = focus?.kind === 'player' && fs?.has(y)
        return (
          <div key={y} className={clsx('h-8 px-0.5 py-1', y === season && 'bg-[color-mix(in_oklab,var(--team)_7%,transparent)]')}>
            {c && (
              <div title={`${c.title ?? TITLE_LABEL[c.title_norm]}${c.inferred ? ' (inferred from neighbouring seasons)' : ''}`}
                   className={clsx('flex h-full items-center justify-center rounded text-micro font-semibold text-white', hit && 'ring-2 ring-[var(--accent)]')}
                   style={{ background: c.inferred ? `repeating-linear-gradient(45deg, ${TITLE_COLOR[c.title_norm]} 0 5px, transparent 5px 9px)` : TITLE_COLOR[c.title_norm],
                            color: ['HC', 'AHC', 'AC'].includes(c.title_norm) ? 'white' : 'var(--text-2)' }}>
                {c.title_norm}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

function cisFill(v: number | null) {
  if (v == null) return 'var(--surface-2)'
  return `color-mix(in oklab, var(--t-starter) ${Math.round(12 + (v / 100) * 88)}%, var(--surface-2))`
}

function PlayerRow({ lane, years, season, focus, staff, selected, onHover, onClick }: {
  lane: RosterLane; years: number[]; season: number; focus: Sel; staff: StaffLane[]; selected: boolean
  onHover: (h: boolean) => void; onClick: () => void
}) {
  const fs = focusSeasons(focus, staff, [lane])
  const self = focus?.kind === 'player' && focus.id === lane.player_id
  const related = focus?.kind === 'coach' && fs ? lane.cells.some((c) => fs.has(c.season_year)) : true
  const dim = focus && !self && !related
  const cells = new Map(lane.cells.map((c) => [c.season_year, c]))
  const last = lane.cells[lane.cells.length - 1]
  return (
    <div className={clsx('grid cursor-pointer items-center transition-opacity', dim && 'opacity-20', selected && 'bg-surface-2')} style={rowGrid(years.length)}
         onMouseEnter={() => onHover(true)} onMouseLeave={() => onHover(false)} onClick={onClick}>
      <div className="min-w-0 truncate px-3 py-0.5 text-ui font-medium text-ink">{lane.name}</div>
      {years.map((y) => {
        const c = cells.get(y)
        const exit = !c && last && y === last.season_year + 1 && last.next !== 'stayed' ? last : null
        const hit = focus?.kind === 'coach' && fs?.has(y) && c
        return (
          <div key={y} className={clsx('relative h-7 px-0.5 py-0.5', y === season && 'bg-[color-mix(in_oklab,var(--team)_7%,transparent)]')}>
            {c && (
              <div title={`${seasonLabel(y)} · ${num(c.minutes)} min · CIS ${c.cis_pct == null ? '—' : num(c.cis_pct)} · ${roleLabel(c.role)}`}
                   className={clsx('flex h-full items-center justify-between gap-1 rounded px-1.5 text-micro font-semibold tabular', hit && 'ring-2 ring-[var(--accent)]',
                     (c.cis_pct ?? 0) > 55 ? 'text-white' : 'text-ink-2')}
                   style={{ background: cisFill(c.cis_pct) }}>
                <span className="flex items-center gap-0.5">
                  {c.entry && (c.entry.with ? <span title={`came with ${c.entry.with} from ${c.entry.from}`}><Star size={10} className="fill-current text-accent-ink" /></span>
                    : c.entry.kind === 'transfer_in' ? <span title={`transfer from ${c.entry.from}`}><ArrowDownRight size={11} /></span> : null)}
                  {c.cis_pct == null ? '' : Math.round(c.cis_pct)}
                </span>
              </div>
            )}
            {exit && (
              <div className={clsx('flex h-full items-center gap-0.5 truncate px-1 text-micro', exit.followed ? 'font-semibold text-accent-ink' : 'text-ink-3')}
                   title={exit.next === 'transferred' ? `transferred to ${exit.next_team}${exit.followed ? ` with ${exit.followed}` : ''}` : 'no D1 season after this'}>
                {exit.next === 'transferred' ? <><ArrowUpRight size={11} className="shrink-0" /><span className="truncate">{exit.next_team}</span></> : <X size={11} />}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

/* ------------------------------------------------------------------------------- transition-colors */

function Compare({ label, v, base, fmt, better = 'high', diverging = false }: {
  label: string; v: number | null; base: number | null; fmt: (x: number) => string; better?: 'high' | 'low' | 'none'; diverging?: boolean
}) {
  if (v == null) return null
  if (diverging) {
    const max = Math.max(Math.abs(v), Math.abs(base ?? 0), 1e-9)
    const pos = (x: number) => 50 + (x / max) * 50
    const good = base == null || better === 'none' ? null : better === 'high' ? v >= base : v <= base
    return (
      <div className="grid grid-cols-[110px_1fr_auto] items-center gap-2 py-1">
        <div className="text-caption text-ink-2">{label}</div>
        <div className="relative h-2.5 rounded-full bg-surface-2">
          <div className="absolute inset-y-0 rounded-full" style={{ left: `${Math.min(50, pos(v))}%`, width: `${Math.abs(pos(v) - 50)}%`,
            background: good == null ? 'var(--s1)' : good ? 'var(--pos)' : 'var(--neg)' }} />
          <div className="absolute -inset-y-0.5 left-1/2 w-px bg-ink-3" />
          {base != null && <div className="absolute -inset-y-1 w-0.5 bg-ink" style={{ left: `${pos(base)}%` }} title={`D1 teams that kept their coach: ${fmt(base)}`} />}
        </div>
        <div className="w-16 text-right text-caption font-semibold tabular text-ink">{fmt(v)}</div>
      </div>
    )
  }
  const max = Math.max(Math.abs(v), Math.abs(base ?? 0), 1e-9)
  const good = base == null || better === 'none' ? null : better === 'high' ? v >= base : v <= base
  return (
    <div className="grid grid-cols-[110px_1fr_auto] items-center gap-2 py-1">
      <div className="text-caption text-ink-2">{label}</div>
      <div className="relative h-2.5 rounded-full bg-surface-2">
        <div className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${Math.min(100, (Math.abs(v) / max) * 100)}%`,
          background: good == null ? 'var(--s1)' : good ? 'var(--pos)' : 'var(--neg)' }} />
        {base != null && <div className="absolute -inset-y-1 w-0.5 bg-ink" style={{ left: `${Math.min(100, (Math.abs(base) / max) * 100)}%` }} title={`D1 teams that kept their coach: ${fmt(base)}`} />}
      </div>
      <div className="w-16 text-right text-caption font-semibold tabular text-ink">{fmt(v)}</div>
    </div>
  )
}

function TransitionPanel({ t, season, onPlayer, teamName }: { t?: Transition; season: number; onPlayer: (id: string) => void; teamName: string }) {
  if (!t) {
    return <Card title={`Into ${seasonLabel(season)}`}><Empty>No player data for this transition-colors (first season in our data, or the season hasn’t been played yet).</Empty></Card>
  }
  const stayed = t.departures.filter((d) => d.status === 'stayed')
  const left = t.departures.filter((d) => d.status !== 'stayed')
  return (
    <section className="overflow-hidden card rounded-xl">
      <header className={clsx('px-5 py-4', t.hc_change && 'bg-[color-mix(in_oklab,var(--accent)_10%,var(--surface))]')}>
        <div className="text-caption font-medium text-ink-3">{seasonLabel(season - 1)} → {seasonLabel(season)}</div>
        {t.hc_change ? (
          <>
            <div className="mt-1 font-display text-h3 font-semibold leading-tight text-ink">
              <Link to={`/coaches/${t.hc_coach_id_prev}`} className="hover:underline">{t.hc_name_prev}</Link>
              <ChevronRight size={18} className="mx-1 inline text-accent-ink" />
              <Link to={`/coaches/${t.hc_coach_id}`} className="hover:underline">{t.hc_name}</Link>
            </div>
            <div className="mt-1 text-caption text-ink-2">
              {t.hc_name_prev} {t.old_hc_to_name ? `left for ${t.old_hc_to_name}${t.old_hc_to_title ? ` (${t.old_hc_to_title})` : ''}` : 'left D1 staffs'} ·{' '}
              {t.hc_name} {t.new_hc_from_name === teamName ? 'was promoted from within' : t.new_hc_from_name ? `came from ${t.new_hc_from_name}` : 'was new to our D1 staff data'}
            </div>
            {t.change_confidence < 80 && <div className="mt-1 text-caption text-neg-ink">Staff data for this transition-colors is low-confidence ({t.change_confidence}).</div>}
          </>
        ) : (
          <div className="mt-1 font-display text-h3 font-semibold leading-tight text-ink">Same head coach · {t.hc_name}</div>
        )}
      </header>
      <div className="border-t border-line px-5 py-3">
        <div className="mb-1 flex items-center justify-between text-caption font-medium text-ink-3">
          <span>Roster turnover</span><span className="normal-case tracking-normal">| = D1 teams that kept their coach</span>
        </div>
        <Compare label="Stayed" v={t.retention} base={t.base_retention} fmt={(x) => pct(x)} />
        <Compare label="Minutes back" v={t.minutes_returning} base={t.base_minutes_returning} fmt={(x) => pct(x)} />
        <Compare label="Transferred out" v={t.transferred} base={t.base_transferred} fmt={(x) => num(x, x % 1 ? 1 : 0)} better="low" />
        <Compare label="Transfers in" v={t.transfers_in} base={t.base_transfers_in} fmt={(x) => num(x, x % 1 ? 1 : 0)} better="none" />
      </div>
      <div className="border-t border-line px-5 py-3">
        <div className="mb-1 text-caption font-medium text-ink-3">Style shift</div>
        <Compare label="Play-type mix moved" v={t.mix_shift} base={t.base_mix_shift} fmt={(x) => `${num(x, 1)}%`} better="none" />
        <Compare label="Pace change" v={t.d_pace} base={t.base_d_pace} fmt={(x) => signed(x, 1)} better="none" diverging />
        <Compare label="Net rating change" v={t.d_net_ppp} base={t.base_d_net_ppp} fmt={(x) => signed(x, 1)} diverging />
        {t.play_types.length > 0 && (
          <div className="mt-2 space-y-1">
            {t.play_types.slice(0, 5).map((p) => (
              <div key={p.play_type} className="grid grid-cols-[110px_1fr_auto] items-center gap-2 text-caption">
                <span className="truncate text-ink-3">{roleLabel(p.play_type)}</span>
                <div className="relative h-2 rounded-full bg-surface-2">
                  <div className="absolute inset-y-0 rounded-full" style={{ left: p.delta < 0 ? `${50 + (p.delta / 12) * 50}%` : '50%',
                    width: `${Math.min(50, (Math.abs(p.delta) / 12) * 50)}%`, background: p.delta > 0 ? 'var(--s1)' : 'var(--s2)' }} />
                  <div className="absolute -inset-y-0.5 left-1/2 w-px bg-ink-3" />
                </div>
                <span className="w-12 text-right tabular text-ink-2">{signed(p.delta, 1)}%</span>
              </div>
            ))}
          </div>
        )}
      </div>
      <div className="grid grid-cols-1 gap-4 border-t border-line px-5 py-3 sm:grid-cols-2 xl:grid-cols-1">
        <PeopleList title={`Left (${left.length})`} rows={left.map((d) => ({ id: d.player_id, name: d.name, cis: d.cis_pct,
          note: d.status === 'transferred' ? `→ ${d.to}` : 'no D1 season after', strong: !!d.followed, strongNote: d.followed ? `followed ${d.followed}` : undefined }))} onPick={onPlayer} />
        <PeopleList title={`Arrived (${t.arrivals.length})`} rows={t.arrivals.map((a) => ({ id: a.player_id, name: a.name, cis: a.cis_pct,
          note: a.kind === 'transfer_in' ? `from ${a.from}` : 'freshman / new to D1', strong: !!a.with, strongNote: a.with ? `came with ${a.with}` : undefined }))} onPick={onPlayer} />
        <PeopleList title={`Stayed (${stayed.length})`} rows={stayed.map((d) => ({ id: d.player_id, name: d.name, cis: d.cis_pct, note: `${num(d.minutes)} min last year` }))} onPick={onPlayer} />
      </div>
    </section>
  )
}

function PeopleList({ title, rows, onPick }: { title: string; rows: { id: string; name: string; cis: number | null; note: string; strong?: boolean; strongNote?: string }[]; onPick: (id: string) => void }) {
  return (
    <div>
      <div className="mb-1 text-caption font-medium text-ink-3">{title}</div>
      {rows.length ? (
        <ul className="space-y-0.5">
          {rows.map((r) => (
            <li key={r.id}>
              <button onClick={() => onPick(r.id)} className="flex w-full items-center gap-2 rounded px-1 py-0.5 text-left hover:bg-surface-2">
                <span className="w-6 shrink-0 rounded text-center text-micro font-bold tabular text-white" style={{ background: cisFill(r.cis) }}>{r.cis == null ? '–' : Math.round(r.cis)}</span>
                <span className="min-w-0 flex-1 truncate text-ui text-ink">{r.name}</span>
                <span className={clsx('truncate text-micro', r.strong ? 'font-semibold text-accent-ink' : 'text-ink-3')}>{r.strongNote ?? r.note}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : <div className="text-caption text-ink-3">—</div>}
    </div>
  )
}

/* ------------------------------------------------------------------------------- inspector */

function Inspector({ sel, onClose, teamId }: { sel: NonNullable<Sel>; onClose: () => void; teamId: string }) {
  return (
    <section className="overflow-hidden rounded-xl border-2 border-[var(--team)] bg-surface">
      <div className="flex items-center justify-between border-b border-line px-4 py-2">
        <span className="text-caption font-medium text-ink-3">{sel.kind === 'coach' ? 'Coach' : 'Player'} · linked across the page</span>
        <button onClick={onClose} className="text-ink-3 hover:text-ink" aria-label="Clear selection"><X size={15} /></button>
      </div>
      <div className="p-4">{sel.kind === 'coach' ? <CoachInspect id={sel.id} /> : <PlayerInspect id={sel.id} teamId={teamId} />}</div>
    </section>
  )
}

function CoachInspect({ id }: { id: string }) {
  const { data } = useCoach(id)
  if (!data) return <Empty>Loading…</Empty>
  const c = data.coach
  return (
    <>
      <div className="flex items-center gap-3">
        <Avatar src={c.image_url} name={c.name} size={48} ring={c.current_title_norm === 'HC' ? 'var(--accent)' : undefined} />
        <div className="min-w-0">
          <div className="truncate font-display text-h3 font-semibold text-ink">{c.name}</div>
          <div className="mt-0.5 truncate text-caption text-ink-2">{c.current_title} · {c.team_name}</div>
        </div>
      </div>
      <div className="mt-3"><CareerStrip tenures={data.tenures} compact /></div>
      <div className="mt-3 grid grid-cols-3 gap-2 text-center text-micro text-ink-3">
        <div><div className="font-display text-h3 font-semibold text-ink">{c.head_coach_years}</div>HC seasons</div>
        <div><div className="font-display text-h3 font-semibold text-ink">{data.assistants.filter((a) => a.graduated).length}</div>future HCs</div>
        <div><div className="font-display text-h3 font-semibold text-ink">{data.impact.transfer_pull.length}</div>followed them</div>
      </div>
      <div className="mt-3 flex gap-3 text-ui font-semibold">
        <Link to={`/coaches/${id}`} className="text-accent-ink hover:underline">Profile →</Link>
        <Link to={`/coaches?tab=trees&coach=${id}`} className="text-accent-ink hover:underline">Tree →</Link>
        {c.current_team_id && <Link to={`/program/${c.current_team_id}`} className="text-accent-ink hover:underline">Current program →</Link>}
      </div>
    </>
  )
}

function PlayerInspect({ id, teamId }: { id: string; teamId: string }) {
  const { data, isLoading } = usePlayerCoaches(id)
  if (isLoading) return <Empty>Loading…</Empty>
  if (!data) return <Empty>No D1 seasons.</Empty>
  return (
    <>
      <div className="flex items-baseline justify-between">
        <div className="font-display text-h3 font-semibold text-ink">{data.name}</div>
        <Link to={`/players/${id}`} className="text-ui font-semibold text-accent-ink hover:underline">Player page →</Link>
      </div>
      <div className="mt-1 text-caption text-ink-3">Every D1 season and who her head coach was</div>
      <ol className="mt-3 space-y-1.5">
        {data.seasons.map((s, i) => {
          const prev = data.seasons[i - 1]
          const newCoach = prev && prev.hc_coach_id !== s.hc_coach_id
          return (
            <li key={s.season_year} className="grid grid-cols-[52px_1fr_auto] items-center gap-2 text-caption">
              <span className="tabular text-ink-3">{seasonLabel(s.season_year)}</span>
              <span className="min-w-0 truncate">
                {s.team_id === teamId ? <span className="font-medium text-ink">{s.team_name}</span>
                  : <Link to={`/program/${s.team_id}?sel=p:${id}&season=${s.season_year}`} className="font-medium text-ink hover:underline">{s.team_name}</Link>}
                <span className={clsx(newCoach ? 'font-semibold text-accent-ink' : 'text-ink-3')}> · {s.hc_name ?? 'HC unknown'}{newCoach ? ' (new)' : ''}</span>
              </span>
              <span className="w-8 rounded text-center text-micro font-bold tabular text-white" style={{ background: cisFill(s.cis_pct) }}>{s.cis_pct == null ? '–' : Math.round(s.cis_pct)}</span>
            </li>
          )
        })}
      </ol>
    </>
  )
}

/* =============================================================================== league view */

function League() {
  const [season, setSeason] = useState<number | undefined>()
  const { data, isLoading } = useLeagueChanges(season)
  const nav = useNavigate()
  const [sort, setSort] = useState<'retention' | 'mix_shift' | 'transferred'>('retention')
  const rows = useMemo(() => [...(data?.changes ?? [])].sort((a, b) => sort === 'retention'
    ? (a.retention ?? 9) - (b.retention ?? 9) : (b[sort] ?? -1) - (a[sort] ?? -1)), [data, sort])
  const b = data?.baseline
  const open = (c: LeagueChange) => nav(`/program/${c.team_id}?season=${c.season_year}`)
  return (
    <>
      <header className="mb-4 flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-ui font-medium text-ink-3">Programs · coaching changes</div>
          <h1 className="font-display text-h1 font-semibold text-ink">Programs</h1>
          <p className="mt-2 max-w-2xl text-body text-ink-2">Every D1 program as one timeline of staffs and players. Start from a program, or from a season’s head-coach changes below: who stayed, who left, who followed a coach, and how much the team’s style moved compared with teams that kept their coach.</p>
        </div>
        <TeamSwitcher />
      </header>
      <div className="mb-4 flex flex-wrap gap-1 rounded-lg border border-line bg-surface p-1">
        {(data?.seasons ?? []).map((y) => (
          <button key={y} onClick={() => setSeason(y)}
                  className={clsx('rounded-md px-2.5 py-1 text-ui font-medium tabular', y === data?.season_year ? 'bg-ink text-surface' : 'text-ink-2 hover:bg-surface-2')}>
            {seasonLabel(y)}
          </button>
        ))}
      </div>
      {isLoading || !data ? <Empty>Loading…</Empty> : (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_420px]">
          <Card title={`${data.changes.length} head-coach changes into ${seasonLabel(data.season_year)}`}
                subtitle={`Each orange dot is a program with a new head coach; grey dots are the ${b?.n ?? 0} that kept theirs. Click a dot to open the program at that season.`}>
            <ResponsiveContainer width="100%" height={420}>
              <ScatterChart margin={{ top: 10, right: 16, bottom: 28, left: 4 }}>
                <CartesianGrid />
                <XAxis type="number" dataKey="retention" domain={[0, 1]} tickFormatter={(v) => pct(v)} name="Stayed"
                       label={{ value: 'Share of continuing players who stayed', position: 'insideBottom', offset: -16 }} />
                <YAxis type="number" dataKey="mix_shift" name="Mix moved" width={44} tickFormatter={(v) => `${v}%`}
                       label={{ value: 'Play-type mix moved', angle: -90, position: 'insideLeft', offset: 14 }} />
                <ZAxis range={[40, 40]} />
                {b?.retention != null && <ReferenceLine x={b.retention} stroke="var(--text-3)" strokeDasharray="4 4" />}
                {b?.mix_shift != null && <ReferenceLine y={b.mix_shift} stroke="var(--text-3)" strokeDasharray="4 4" />}
                <Scatter data={data.kept.filter((k) => k.retention != null && k.mix_shift != null)} fill="var(--mid)" fillOpacity={0.5} isAnimationActive={false} />
                <Scatter data={data.changes.filter((c) => c.retention != null && c.mix_shift != null)} fill="var(--accent)" isAnimationActive={false}
                         className="cursor-pointer" onClick={(p: unknown) => open((p as { payload: LeagueChange }).payload)} />
                <Tooltip cursor={false} content={({ active, payload }) => {
                  const c = active && (payload?.[0]?.payload as LeagueChange | undefined)
                  return c && c.team_id_name ? <TooltipBox><b>{c.team_id_name}</b><br />{c.hc_name_prev} → {c.hc_name}<br />stayed {pct(c.retention)} · mix moved {num(c.mix_shift, 1)}%</TooltipBox> : null
                }} />
              </ScatterChart>
            </ResponsiveContainer>
          </Card>
          <Card title="Changes" action={<Segmented value={sort} onChange={(v) => setSort(v as typeof sort)}
                options={[{ value: 'retention', label: 'Fewest stayed' }, { value: 'transferred', label: 'Most left' }, { value: 'mix_shift', label: 'Biggest style shift' }]} />}
                className="max-h-[560px] overflow-auto">
            <ul className="divide-y divide-line">
              {rows.map((c) => (
                <li key={c.team_id}>
                  <button onClick={() => open(c)} className="w-full py-2 text-left hover:bg-surface-2">
                    <div className="flex justify-between gap-2">
                      <span className="truncate text-body font-semibold text-ink">{c.team_id_name}</span>
                      <span className="shrink-0 text-caption tabular text-ink-2">stayed {pct(c.retention)} · moved {num(c.mix_shift, 1)}%</span>
                    </div>
                    <div className="truncate text-caption text-ink-3">{c.hc_name_prev} → <span className="text-ink-2">{c.hc_name}</span>
                      {c.new_hc_from_name && c.new_hc_from_name !== c.team_id_name ? ` (from ${c.new_hc_from_name})` : ''}
                      {c.came_with_coach ? <span className="text-accent-ink"> · {c.came_with_coach} came with the new coach</span> : ''}
                      {c.followed_old ? <span className="text-accent-ink"> · {c.followed_old} followed the old coach</span> : ''}</div>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      )}
    </>
  )
}
