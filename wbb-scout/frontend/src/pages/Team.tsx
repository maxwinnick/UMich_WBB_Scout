import clsx from 'clsx'
import { AlertTriangle, ArrowLeft, LayoutGrid } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { TeamDeepSection } from '../components/deep'
import { TeamPipelineSection } from '../components/pipeline'
import { StaffCard } from '../components/staff'
import { Card, Empty, InfoTip, Kpi, Segmented, TooltipBox } from '../components/ui'
import { useFits, useTeam, type PlayTypeRow, type RosterRow } from '../lib/api'
import { num, pct, role, signed } from '../lib/format'
import { Tag } from './Teams'
import { useRecordRecent } from '../lib/recent'
import { rowLink } from '../lib/rowLink'

const seasonLabel = (y: number) => `${y - 1}-${String(y).slice(2)}`

export default function Team() {
  const { id = '' } = useParams()
  const [sp, setSp] = useSearchParams()
  const season = sp.get('season') ? Number(sp.get('season')) : undefined
  const { data, isLoading, error } = useTeam(id, season)
  const [available, setAvailable] = useState(false)
  const year = season ?? data?.team.season_year
  const fits = useFits(id, year, available)
  useRecordRecent(data ? { href: `/teams/${id}`, name: data.team.name, detail: [data.team.conference, 'Team'].filter(Boolean).join(' · ') } : null)

  if (isLoading) return <Empty>Loading…</Empty>
  if (error || !data) return <Empty>No team has this id. Pick one from the Teams page.</Empty>
  const t = data.team
  const next = seasonLabel(t.season_year + 1)

  return (
    <>
      <Link to="/teams" className="mb-4 inline-flex items-center gap-1.5 text-ui text-ink-3 hover:text-ink">
        <ArrowLeft size={14} /> All teams
      </Link>

      <div className="mb-6 card rounded-xl p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="text-ui font-medium text-ink-3">{t.conference} · {seasonLabel(t.season_year)}</div>
            <h1 className="mt-1 font-display text-hero font-semibold text-ink">{t.name}</h1>
            <div className="mt-3 flex flex-wrap gap-1.5">{t.tags.map((g) => <Tag key={g}>{g}</Tag>)}</div>
          </div>
          <div className="flex flex-col items-end gap-3">
            <Segmented value={String(t.season_year)} onChange={(v) => setSp({ season: v })}
              options={data.seasons.map((s) => ({ value: String(s), label: seasonLabel(s) }))} />
            <Link to={`/program/${id}?season=${t.season_year}`} className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-ui font-semibold text-white hover:brightness-110">
              <LayoutGrid size={14} /> Open program workspace
            </Link>
          </div>
        </div>
      </div>

      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        <Kpi info="net_rating" label="Net rank" value={`#${num(t.net_rank)}`} hint={`of ${t.n_teams} · net rating ${signed(t.net_ppp, 1)}`} />
        <Kpi label="Offense" value={`#${num(t.off_rank)}`} hint={`${num(t.off_ppp, 3)} PPP (adj.)`} />
        <Kpi label="Defense" value={`#${num(t.def_rank)}`} hint={`${num(t.def_ppp, 3)} PPP allowed`} />
        <Kpi info="pace" label="Pace" value={num(t.pace, 1)} hint={`poss/game · ${num(t.pace_pct)}th pct`} />
        <Kpi label="3PA rate" value={pct(t.three_rate)} hint={`${num(t.three_rate_pct)}th pct of D1`} />
        <Kpi info="needs" label="Minutes back" value={data.continuity === null ? '—' : pct(data.continuity)}
             hint={data.projected ? `Projected for ${next}` : `Returned for ${next}`} />
      </div>

      <div className="mb-6 grid gap-6 xl:grid-cols-2">
        <Card info="style_tags" title="How they play: offense" subtitle="Share of possessions by play type vs. D1 average (tick) · PPP and its D1 percentile">
          <StyleRows rows={data.offense} />
        </Card>
        <Card title="How they defend" subtitle="Share of opponent possessions by play type vs. D1 average · PPP allowed (percentile: higher = better)">
          <StyleRows rows={data.defense} />
        </Card>
      </div>

      <TeamDeepSection id={id} season={t.season_year} />

      <TeamPipelineSection id={id} />

      <div className="mb-6 grid gap-6 xl:grid-cols-[1.1fr_1fr]">
        <Card info="needs" title={`What they need for ${next}`}
              subtitle={`Share of each skill leaving the roster${data.projected ? ' (projected from portal entries and eligibility)' : ''}, weighted by how central it is to their style`}>
          {data.needs.length ? <Needs needs={data.needs} /> : <Empty>No roster data.</Empty>}
        </Card>
        <Card title={data.projected ? `Incoming for ${next}` : `Who arrived for ${next}`}
              subtitle={data.projected ? 'Committed transfers and signed HS recruits' : 'New faces on the next season’s roster'}>
          {data.incoming.length ? (
            <ul className="divide-y divide-[var(--border)]">
              {data.incoming.map((i, k) => (
                <li key={k} className="flex items-center justify-between gap-3 py-2 text-ui">
                  <div className="min-w-0">
                    {i.player_id ? <Link to={`/players/${i.player_id}`} className="font-semibold text-ink hover:underline">{i.name}</Link>
                      : <span className="font-semibold text-ink">{i.name}</span>}
                    <div className="truncate text-caption text-ink-3">
                      {i.kind}{i.from ? ` · from ${i.from}` : ''}{i.espn_rank ? ` · ESPN #${i.espn_rank}` : ''}
                    </div>
                  </div>
                  <div className="shrink-0 text-right text-caption text-ink-2">
                    {role(i.role)}
                    {(i.cis_pct_next ?? i.cis_pct_prev) != null &&
                      <div className="tabular text-ink-3">impact pct {num(i.cis_pct_next ?? i.cis_pct_prev)}</div>}
                  </div>
                </li>
              ))}
            </ul>
          ) : <Empty>Nothing recorded yet.</Empty>}
        </Card>
      </div>

      <StaffCard teamId={id} season={t.season_year} />

      <Card title={`${seasonLabel(t.season_year)} roster`} subtitle="Sorted by minutes · Exp = years in college from official rosters; otherwise D1 seasons in our data (+ if she was already playing in 2019-20)" className="mb-6 overflow-hidden">
        <Roster rows={data.roster} />
      </Card>

      <Card
        title={`Portal fits from the ${t.season_year} transfer class`} info="fit"
        subtitle="Ranked by strength in this team’s top needs (65%) and overall impact (35%)"
        action={<Segmented value={available ? 'avail' : 'all'} onChange={(v) => setAvailable(v === 'avail')}
          options={[{ value: 'all', label: 'Everyone' }, { value: 'avail', label: 'Uncommitted only' }]} />}
        className="mb-6 overflow-hidden"
      >
        <FitsTable rows={fits.data ?? []} loading={fits.isLoading} />
      </Card>

      {data.history.length > 1 && (
        <Card title="Trajectory" subtitle="D1 rank by season (lower is better)">
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={data.history} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} />
              <XAxis dataKey="season_year" tickFormatter={seasonLabel} tickLine={false} axisLine={false} />
              <YAxis reversed domain={[1, 'dataMax']} tickLine={false} axisLine={false} width={36} allowDecimals={false} />
              <Tooltip content={({ active, payload }) => {
                const h = active && (payload?.[0]?.payload as TeamHistoryPoint | undefined)
                return h ? <TooltipBox><b>{seasonLabel(h.season_year)}</b> · net #{h.net_rank} · off #{h.off_rank} · def #{h.def_rank}</TooltipBox> : null
              }} />
              <Line dataKey="net_rank" stroke="var(--s1)" strokeWidth={2} dot={{ r: 4, fill: 'var(--s1)', stroke: 'var(--surface)', strokeWidth: 2 }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </Card>
      )}
    </>
  )
}

type TeamHistoryPoint = { season_year: number; net_rank: number; off_rank: number; def_rank: number }

function StyleRows({ rows }: { rows: PlayTypeRow[] }) {
  const max = Math.max(30, ...rows.map((r) => Math.max(r.share, r.d1_share)))
  return (
    <div className="grid gap-2">
      {rows.map((r) => (
        <div key={r.play_type} className="grid grid-cols-[92px_minmax(60px,1fr)_42px_70px] items-center gap-2 text-caption">
          <div className="truncate text-ink-2">{r.label}</div>
          <div className="relative h-3 rounded-full bg-surface-2" title={`${num(r.share, 1)}% vs D1 ${num(r.d1_share, 1)}%`}>
            <div className="absolute inset-y-0 left-0 rounded-full bg-[var(--s1)]" style={{ width: `${(r.share / max) * 100}%` }} />
            <div className="absolute -top-0.5 h-4 w-0.5 rounded bg-[var(--text)]" style={{ left: `${(r.d1_share / max) * 100}%` }} />
          </div>
          <div className="text-right tabular text-ink">{num(r.share, 1)}%</div>
          <div className="text-right tabular text-ink-2">
            {num(r.ppp, 2)} <span className={clsx('ml-1 rounded px-1 text-micro', r.eff_pct >= 70 ? 'bg-[var(--pos)]/15 text-ink' : r.eff_pct <= 30 ? 'bg-[var(--neg)]/15 text-ink' : 'text-ink-3')}>{num(r.eff_pct)}</span>
          </div>
        </div>
      ))}
    </div>
  )
}

function Needs({ needs }: { needs: { skill: string; lost_share: number; emphasis: number; who: string[] }[] }) {
  return (
    <div className="grid gap-3">
      {needs.slice(0, 8).map((n) => (
        <div key={n.skill} className="text-caption">
          <div className="mb-1 flex items-baseline justify-between gap-2">
            <span className="font-medium text-ink">{n.skill}
              {n.emphasis >= 1.2 && <span className="ml-2 text-micro text-accent-ink">core to their style</span>}
            </span>
            <span className="tabular text-ink-2">{pct(n.lost_share)} leaving</span>
          </div>
          <div className="h-2 rounded-full bg-surface-2">
            <div className="h-2 rounded-full bg-[var(--neg)]" style={{ width: `${Math.min(n.lost_share, 1) * 100}%` }} />
          </div>
          {n.who.length > 0 && <div className="mt-1 truncate text-ink-3">{n.who.join(', ')}</div>}
        </div>
      ))}
    </div>
  )
}

const STATUS_STYLE: Record<string, string> = {
  Returned: 'text-ink-2', Returning: 'text-ink-2', 'Expected back': 'text-ink-2',
  Transferred: 'text-neg-ink', 'In portal': 'text-neg-ink', Departed: 'text-ink-3', 'Likely out of eligibility': 'text-ink-3',
  'Out of eligibility': 'text-ink-3',
}

function Roster({ rows }: { rows: RosterRow[] }) {
  const nav = useNavigate()
  if (!rows.length) return <Empty>No roster data.</Empty>
  return (
    <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
      <table className="w-full min-w-[900px] text-ui">
        <thead>
          <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
            <th className="py-2.5 pl-5 pr-3">Player</th><th className="px-3 py-2.5">Role</th>
            <th className="px-3 py-2.5 text-right">Min</th><th className="px-3 py-2.5 text-right">Usage</th>
            <th className="px-3 py-2.5 text-right">PPP</th><th className="px-3 py-2.5 text-right">Impact pct</th>
            <th className="px-3 py-2.5 text-right">Exp</th>
            <th className="px-3 py-2.5">Class (official)<InfoTip term="official_class" /></th>
            <th className="px-3 py-2.5 text-right">Elig. left<InfoTip term="eligibility_left" /></th>
            <th className="px-3 py-2.5">Next season<InfoTip term="roster_status" /></th>
          </tr>
        </thead>
        <tbody className="tabular">
          {rows.map((p) => (
            <tr key={p.player_id} {...rowLink(() => nav(`/players/${p.player_id}`))} className="cursor-pointer border-b border-line last:border-0 hover:bg-surface-2">
              <td className="py-2.5 pl-5 pr-3 font-semibold text-ink">{p.name}</td>
              <td className="px-3 py-2.5 text-ink-2">{role(p.role)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{Math.round(p.minutes)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{pct(p.usage)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{num(p.ppp, 2)}</td>
              <td className="px-3 py-2.5 text-right font-semibold text-ink">{num(p.cis_pct)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{p.exp}{p.exp_unknown ? '+' : ''}</td>
              <td className="px-3 py-2.5 text-ink-2">{p.class_official ?? <span className="text-ink-3">—</span>}</td>
              <td className="px-3 py-2.5 text-right text-ink-2" title={p.eligibility_evidence?.join('\n')}>
                {p.eligibility_left ?? <span className="text-ink-3">—</span>}
              </td>
              <td className={clsx('px-3 py-2.5', STATUS_STYLE[p.status] ?? 'text-ink-2')}>
                {p.status}{p.destination ? ` → ${p.destination}` : ''}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function FitsTable({ rows, loading }: { rows: import('../lib/api').Fit[]; loading: boolean }) {
  const nav = useNavigate()
  if (loading) return <Empty>Loading…</Empty>
  if (!rows.length) return <Empty>No portal candidates for this season.</Empty>
  return (
    <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
      <table className="w-full min-w-[960px] text-ui">
        <thead>
          <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
            <th className="py-2.5 pl-5 pr-3">Player</th><th className="px-3 py-2.5">Role</th>
            <th className="px-3 py-2.5 text-right">Usage</th><th className="px-3 py-2.5 text-right">PPP</th>
            <th className="px-3 py-2.5 text-right">Impact pct</th><th className="px-3 py-2.5 text-right">Need fit</th>
            <th className="px-3 py-2.5 text-right">Score</th><th className="px-3 py-2.5">Fills</th><th className="px-3 py-2.5">Status</th>
          </tr>
        </thead>
        <tbody className="tabular">
          {rows.map((f) => (
            <tr key={f.player_id} {...rowLink(() => nav(`/players/${f.player_id}`))} className="cursor-pointer border-b border-line last:border-0 hover:bg-surface-2">
              <td className="py-2.5 pl-5 pr-3">
                <div className="font-semibold text-ink">{f.name}</div>
                <div className="text-caption text-ink-3">{f.from_team} · {f.from_conference}
                  {f.step_up && <span className="ml-1.5 inline-flex items-center gap-0.5 text-ink-2"><AlertTriangle size={11} className="text-neg-ink" />step up</span>}
                </div>
              </td>
              <td className="px-3 py-2.5 text-ink-2">{role(f.role)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{pct(f.usage)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{num(f.ppp, 2)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{num(f.cis_pct)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{num(f.fit)}</td>
              <td className="px-3 py-2.5 text-right font-semibold text-ink">{num(f.score)}</td>
              <td className="px-3 py-2.5"><div className="flex max-w-[260px] flex-wrap gap-1">{f.fills.map((x) => <Tag key={x}>{x}</Tag>)}</div></td>
              <td className="px-3 py-2.5 text-caption text-ink-2">{f.committed_to ? `→ ${f.committed_to}` : f.status === 'IntendsToTransfer' ? 'Available' : f.status}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
