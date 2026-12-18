import { ArrowLeft } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  Bar, BarChart, CartesianGrid, LabelList, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { PlayerDeepSection } from '../components/deep'
import { IntlPlayerPage, IntlPlayerSection } from '../components/intl'
import { PathwayPlayerPage, PathwaysSection } from '../components/pathways'
import { ConfidenceBadge } from '../components/quality'
import { RosterHistory } from '../components/rosters'
import { Card, Empty, Kpi, TierBadge, TooltipBox } from '../components/ui'
import { usePlayer, type PlayerResp } from '../lib/api'
import { useIntlPlayer } from '../lib/api/intl'
import { usePathways } from '../lib/api/pathways'
import { useRecordRecent } from '../lib/recent'
import { height, num, pct, role, signed } from '../lib/format'

export default function Player() {
  const { id = '' } = useParams()
  const { data, isLoading, error } = usePlayer(id)
  const [deepSeason, setDeepSeason] = useState<number | undefined>()
  // no D1 seasons: she may still be a FIBA player, or have grassroots / high-school / WNBA lines. Either way she
  // gets a page (reachable by her career id or any of her Synergy ids).
  const noD1 = !isLoading && (!!error || !data || !data.seasons.length)
  const intl = useIntlPlayer(noD1 ? id : undefined)
  const path = usePathways(noD1 ? id : undefined)
  const who = data?.seasons.length ? { name: data.name, detail: `${data.seasons.at(-1)!.team_name} · ${data.seasons.at(-1)!.season_year}` }
    : intl.data ? { name: intl.data.player.name, detail: [intl.data.player.country, 'International'].filter(Boolean).join(' · ') }
      : path.data ? { name: path.data.player.name, detail: [path.data.player.last_team, path.data.player.last_league].filter(Boolean).join(' · ') } : null
  useRecordRecent(who && { href: `/players/${id}`, ...who })
  if (isLoading || (noD1 && (intl.isLoading || path.isLoading))) return <Empty>Loading…</Empty>
  if (noD1) {
    if (!intl.data && !path.data) return <Empty>No player has this id. Use “Find a player” in the sidebar to search by name.</Empty>
    return (
      <>
        <Link to={-1 as unknown as string} className="mb-4 inline-flex items-center gap-1.5 text-ui text-ink-3 hover:text-ink">
          <ArrowLeft size={14} /> Back
        </Link>
        {intl.data ? (
          <>
            <IntlPlayerPage profile={intl.data} recruit={path.data
              ? { classYear: path.data.player.recruit_class_year ?? path.data.player.est_class_year, rank: path.data.player.recruit_rank } : undefined} />
            <PathwaysSection id={id} playTypes hide={intl.data.club?.length ? ['club'] : []} />
          </>
        ) : <PathwayPlayerPage profile={path.data!} />}
      </>
    )
  }
  if (!data) return <Empty>No player has this id. Use “Find a player” in the sidebar to search by name.</Empty>
  const r = data.recruit
  const last = data.seasons.at(-1)!
  const best = Math.max(...data.seasons.map((s) => s.cis_pct ?? 0))

  return (
    <>
      <Link to={-1 as unknown as string} className="mb-4 inline-flex items-center gap-1.5 text-ui text-ink-3 hover:text-ink">
        <ArrowLeft size={14} /> Back
      </Link>

      <div className="mb-6 card rounded-xl p-6">
        <div className="flex flex-wrap items-start justify-between gap-6">
          <div>
            <div className="text-ui font-medium text-ink-3">
              {role(last.offensive_role)} · {last.team_name}
            </div>
            <h1 className="mt-1 font-display text-hero font-semibold text-ink">{data.name}</h1>
            {r && (
              <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-ui text-ink-2">
                <span>Class of {r.class_year}</span>
                <span>ESPN #{r.rank}{r.grade ? ` (grade ${r.grade})` : ''}</span>
                <span>{r.position} · {height(r.height_in)}</span>
                {r.hometown && <span>{r.hometown}</span>}
                {r.high_school && <span>{r.high_school}</span>}
                {r.aau_program && <span>{r.aau_program}{r.aau_circuit ? ` (${r.aau_circuit})` : ''}</span>}
              </div>
            )}
          </div>
          <div className="flex flex-col items-end gap-2">
            {r && <TierBadge tier={r.tier} />}
            <ConfidenceBadge playerId={id} />
          </div>
        </div>
      </div>

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi info="outcome" label="Outcome pct" value={num(r?.outcome_pct ?? best)} hint="Best two seasons (team-neutral talent by default)" />
        <Kpi label="Expected for rank" value={num(r?.expected_pct)} hint={r ? `ESPN #${r.rank}, class of ${r.class_year}` : 'Not a ranked recruit'} />
        <Kpi info="value_over_rank" label="Value over rank" value={signed(r?.value_over_rank)} hint="Positive = ESPN under-ranked her" />
        <Kpi info="ppp" label="Latest PPP" value={num(last.ppp, 2)} hint={`${last.season_year} · usage ${pct(last.usage_proxy)}`} />
      </div>

      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <Card info="cis" title="Contextual Impact by season" subtitle="Percentile among all D1 players that season">
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={data.seasons} margin={{ top: 16, right: 16, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} />
              <XAxis dataKey="season_year" tickLine={false} axisLine={false} />
              <YAxis domain={[0, 100]} tickLine={false} axisLine={false} width={32} />
              {r?.expected_pct != null && <ReferenceLine y={r.expected_pct} stroke="var(--text-3)" strokeDasharray="4 4"
                label={{ value: 'expected for rank', position: 'insideTopLeft', fill: 'var(--text-3)', fontSize: 11 }} />}
              <Tooltip content={({ active, payload }) => {
                const s = active && (payload?.[0]?.payload as typeof data.seasons[number] | undefined)
                return s ? <TooltipBox><b>{s.season_year}</b> · {s.team_name}<br />Impact pct {num(s.cis_pct)} · {Math.round(s.minutes)} min · PPP {num(s.ppp, 2)}</TooltipBox> : null
              }} />
              <Line dataKey="cis_pct" stroke="var(--s1)" strokeWidth={2} dot={{ r: 4, fill: 'var(--s1)', stroke: 'var(--surface)', strokeWidth: 2 }}
                    activeDot={{ r: 6 }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </Card>

        <Card title={`Play-type mix, ${last.season_year}`} subtitle="Share of offensive possessions · label = points per possession">
          {data.play_types.length ? (
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={data.play_types.filter((p) => p.time_pct >= 2)} layout="vertical" margin={{ top: 0, right: 48, bottom: 0, left: 0 }} barCategoryGap={4}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="play_type" width={120} tickLine={false} axisLine={false}
                       tickFormatter={role} tick={{ fill: 'var(--text-2)', fontSize: 12 }} />
                <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload }) => {
                  const p = active && (payload?.[0]?.payload as typeof data.play_types[number] | undefined)
                  return p ? <TooltipBox><b>{role(p.play_type)}</b><br />{num(p.time_pct, 1)}% of possessions · {p.possessions} poss · {num(p.ppp, 2)} PPP</TooltipBox> : null
                }} />
                <Bar dataKey="time_pct" fill="var(--s1)" radius={4} isAnimationActive={false}>
                  <LabelList dataKey="ppp" position="right" formatter={(v: unknown) => num(v as number, 2)} fill="var(--text-2)" fontSize={11} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          ) : <Empty>No play-type data</Empty>}
        </Card>
      </div>

      <IntlPlayerSection id={id} />

      <PathwaysSection id={id} />

      <PlayerDeepSection id={id} season={deepSeason} onSeason={setDeepSeason} />

      <RosterHistory id={id} />

      <TalentOutOfTeam seasons={data.seasons} />

      <Card title="Season log" className="overflow-hidden">
        <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
          <table className="w-full min-w-[760px] text-ui">
            <thead>
              <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                {['Season', 'Team', 'Conf', 'G', 'Min', 'Pts', 'PPP', 'Usage', 'Impact', 'Wins added', 'Impact pct', 'TNT pct', 'Role'].map((h, i) =>
                  <th key={h} className={`px-3 py-2.5 ${i >= 3 && i <= 11 ? 'text-right' : ''} ${i === 0 ? 'pl-5' : ''}`}>{h}</th>)}
              </tr>
            </thead>
            <tbody className="tabular">
              {data.seasons.map((s) => (
                <tr key={s.season_year} className="border-b border-line last:border-0">
                  <td className="py-2.5 pl-5 pr-3 font-semibold text-ink">{s.season_year}</td>
                  <td className="px-3 py-2.5 text-ink-2">{s.team_name}</td>
                  <td className="px-3 py-2.5 text-ink-3">{s.conference}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{s.games}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{Math.round(s.minutes)}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{s.points}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{num(s.ppp, 2)}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{pct(s.usage_proxy)}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{num(s.impact, 1)}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{num(s.wins_added, 2)}</td>
                  <td className="px-3 py-2.5 text-right font-semibold text-ink">{num(s.cis_pct)}</td>
                  <td className="px-3 py-2.5 text-right font-semibold text-ink">{num(s.tnt_pct)}</td>
                  <td className="px-3 py-2.5 text-ink-2">{role(s.offensive_role)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  )
}

type SeasonRow = PlayerResp['seasons'][number]

/** Raw output vs talent with the team removed, per season. */
function TalentOutOfTeam({ seasons }: { seasons: SeasonRow[] }) {
  const rows = seasons.filter((s) => s.tnt_pct != null)
  if (!rows.length) return null
  return (
    <Card info="tnt" className="mb-6" title="Talent out of the team"
          subtitle="Raw output (Contextual Impact pct) vs Team-Neutral Talent: what she'd produce on an average D1 team.">
      <div className="grid gap-2 text-caption">
        {rows.map((s) => {
          const gap = (s.tnt_pct ?? 0) - (s.cis_pct ?? 0)
          return (
            <div key={s.season_year} className="grid grid-cols-[110px_1fr_auto] items-center gap-3 border-b border-line pb-2 last:border-0 sm:grid-cols-[150px_90px_90px_1fr]">
              <span><b className="text-ink">{s.season_year}</b> <span className="text-ink-3">{s.team_name}</span></span>
              <span className="text-ink-2">Output <b className="tabular text-ink">{num(s.cis_pct)}</b></span>
              <span className="text-ink-2">Talent <b className="tabular text-ink">{num(s.tnt_pct)}</b></span>
              <span className="col-span-3 text-ink-3 sm:col-span-1">{explain(s, gap)}</span>
            </div>
          )
        })}
      </div>
    </Card>
  )
}

function explain(s: SeasonRow, gap: number) {
  const team = (s.net_c ?? 0) > 15 ? 'a strong team' : (s.net_c ?? 0) < -15 ? 'a weak team' : 'an average team'
  const boost = s.team_effect ?? 0
  const rel = s.tnt_reliability ?? 0
  const parts = [`On ${team}: the team ${boost >= 0 ? 'added' : 'cost her'} ${num(Math.abs(boost), 1)} impact.`]
  if (rel < 0.5) parts.push(`Small sample (${s.possessions} poss), so the estimate leans on the program prior.`)
  if (Math.abs(gap) >= 5) parts.push(gap > 0 ? `Raw output under-sells her by ${num(gap)} pct pts.` : `Raw output flatters her by ${num(-gap)} pct pts.`)
  if (s.michigan_impact != null) parts.push(`Projected impact at Michigan: ${signed(s.michigan_impact, 1)}.`)
  return parts.join(' ')
}
