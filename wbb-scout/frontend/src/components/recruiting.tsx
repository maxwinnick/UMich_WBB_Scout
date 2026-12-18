import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Legend as RLegend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useGradeVsRank, useOutsideTop100, useStarSources, type EspnStatus } from '../lib/api/recruiting'
import { num, pct, role } from '../lib/format'
import { Card, Empty, Segmented, TooltipBox } from './ui'

const STATUS: { key: EspnStatus; color: string }[] = [
  { key: 'ESPN top 100', color: 'var(--s1)' },
  { key: 'ESPN 101+', color: 'var(--s3)' },
  { key: 'Unlisted (US)', color: 'var(--s2)' },
  { key: 'International', color: 'var(--t-reserve)' },
]

/** Where Stars come from: share of Stars by ESPN status, per class (answers "are unranked stars counted?"). */
export function StarSourcesCard() {
  const [power, setPower] = useState(false)
  const { data, isLoading } = useStarSources(power)
  const { data: list } = useOutsideTop100({ min_tier: 'Star', power_only: power, limit: 12 })
  return (
    <Card title="Where Stars come from" info="star_sources"
          subtitle="Every D1 player, not just ESPN's list: Stars (90th+ pct impact) by ESPN status and HS class"
          action={<Segmented value={power ? 'p' : 'all'} onChange={(v) => setPower(v === 'p')}
                             options={[{ value: 'all', label: 'All D1' }, { value: 'p', label: 'Power conferences' }]} />}>
      {isLoading || !data ? <Empty>Loading…</Empty> : (
        <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]">
          <div>
            <div className="mb-3 flex flex-wrap items-baseline gap-x-6 gap-y-1">
              <div><span className="font-display text-kpi font-semibold text-ink">{pct(data.outside_top100_share)}</span>
                <span className="ml-2 text-ui text-ink-2">of {data.n_stars} Stars (classes {data.classes[0]}–{data.classes[1]}) were outside ESPN's top 100</span></div>
            </div>
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={data.by_class} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} />
                <XAxis dataKey="class_year" tickLine={false} axisLine={false} />
                <YAxis allowDecimals={false} tickLine={false} axisLine={false} width={28} />
                <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload, label }) => active && payload?.length ? (
                  <TooltipBox><b>Class of {label}</b>{payload.map((p) => <div key={String(p.dataKey)}>{String(p.dataKey)}: {String(p.value)}</div>)}</TooltipBox>) : null} />
                <RLegend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
                {STATUS.map((s, i) => (
                  <Bar key={s.key} dataKey={s.key} stackId="a" fill={s.color} isAnimationActive={false}
                       radius={i === STATUS.length - 1 ? [3, 3, 0, 0] : 0} stroke="var(--surface)" strokeWidth={1} />
                ))}
              </BarChart>
            </ResponsiveContainer>
            <table className="mt-3 w-full text-caption tabular">
              <thead><tr className="text-left text-micro uppercase tracking-wider text-ink-3">
                <th className="py-1">ESPN status</th><th className="py-1 text-right">Players</th><th className="py-1 text-right">Stars</th>
                <th className="py-1 text-right">Star rate</th><th className="py-1 text-right">Share of Stars</th></tr></thead>
              <tbody>{data.by_status.map((r) => (
                <tr key={r.espn_status} className="border-t border-line">
                  <td className="py-1 text-ink-2"><span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm align-middle" style={{ background: STATUS.find((s) => s.key === r.espn_status)?.color }} />{r.espn_status}</td>
                  <td className="py-1 text-right text-ink-2">{r.players.toLocaleString()}</td>
                  <td className="py-1 text-right font-semibold text-ink">{r.stars}</td>
                  <td className="py-1 text-right text-ink-2">{pct(r.star_rate, 1)}</td>
                  <td className="py-1 text-right text-ink-2">{pct(r.share_of_stars)}</td>
                </tr>))}</tbody>
            </table>
          </div>
          <div>
            <div className="mb-2 text-caption font-semibold uppercase tracking-wider text-ink-3">Stars ESPN missed</div>
            <ul className="divide-y divide-[var(--border)] text-caption">
              {(list ?? []).map((p) => (
                <li key={p.player_id} className="flex items-center justify-between gap-2 py-1.5">
                  <div className="min-w-0">
                    <Link to={`/players/${p.player_id}`} className="font-semibold text-ink hover:underline">{p.name}</Link>
                    <div className="truncate text-ink-3">{p.last_team} · {role(p.role)} · class {Math.round(p.class_year)}</div>
                  </div>
                  <span className="shrink-0 text-right text-ink-2">{p.espn_status === 'ESPN 101+' ? `ESPN 101+${p.espn_grade ? ` (grade ${p.espn_grade})` : ''}` : p.espn_status}</span>
                </li>
              ))}
            </ul>
            <p className="mt-2 text-micro text-ink-3">{data.note}</p>
          </div>
        </div>
      )}
    </Card>
  )
}

/** Grade vs rank: outcome by ESPN grade, by rank band, and how much one rank spot is worth at different depths. */
export function GradeVsRankCard() {
  const { data, isLoading } = useGradeVsRank()
  if (isLoading || !data) return <Card title="Grade vs rank"><Empty>Loading…</Empty></Card>
  const maxStep = Math.max(...data.rank_steps.map((s) => s.points_per_rank))
  return (
    <Card title="ESPN grade vs. rank" info="grade"
          subtitle="The gap between #8 and #9 isn't the gap between #48 and #49 — outcome by grade and by rank band">
      <div className="grid gap-6 lg:grid-cols-2">
        <div>
          <div className="mb-1 text-caption font-semibold text-ink">Average college outcome by ESPN grade</div>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={[...data.by_grade].sort((a, b) => a.grade - b.grade)} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} />
              <XAxis dataKey="grade" tickLine={false} axisLine={false} />
              <YAxis domain={[0, 100]} tickLine={false} axisLine={false} width={28} />
              <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload }) => {
                const g = active && (payload?.[0]?.payload as GradeRow | undefined)
                return g ? <TooltipBox><b>Grade {g.grade}</b> · {g.n} recruits<br />Outcome {num(g.outcome)} · Star rate {pct(g.star_rate)}<br />ESPN ranks #{g.best_rank}–{g.worst_rank > 100 ? '101+' : g.worst_rank}</TooltipBox> : null
              }} />
              <Bar dataKey="outcome" fill="var(--s1)" radius={[3, 3, 0, 0]} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
          <p className="text-caption text-ink-2">
            Held-out accuracy is about equal — rank ρ {num(data.spearman.rank, 2)} vs grade ρ {num(data.spearman.grade, 2)};
            leave-one-class-out error {num(data.loco_mae.rank, 1)} vs {num(data.loco_mae.grade, 1)} pts. Grade is the default expectation
            (ties stay ties; it's native for 2023+); change it on Calibration.
          </p>
        </div>
        <div>
          <div className="mb-1 text-caption font-semibold text-ink">Outcome points lost per one-spot drop in rank</div>
          <div className="grid gap-1.5 text-caption">
            {data.rank_steps.map((s) => (
              <div key={s.from} className="grid grid-cols-[110px_1fr_48px] items-center gap-2">
                <span className="text-ink-2">{s.from} → {s.to}</span>
                <div className="h-2.5 rounded-full bg-surface-2"><div className="h-2.5 rounded-full bg-[var(--s1)]" style={{ width: `${(s.points_per_rank / maxStep) * 100}%` }} /></div>
                <span className="text-right tabular text-ink">{num(s.points_per_rank, 2)}</span>
              </div>
            ))}
          </div>
          <table className="mt-4 w-full text-caption tabular">
            <thead><tr className="text-left text-micro uppercase tracking-wider text-ink-3">
              <th className="py-1">Rank band</th><th className="py-1 text-right">Grades</th><th className="py-1 text-right">Outcome</th><th className="py-1 text-right">Star rate</th></tr></thead>
            <tbody>{data.by_rank_band.map((b) => (
              <tr key={b.rank_band} className="border-t border-line">
                <td className="py-1 text-ink-2">{b.rank_band}</td><td className="py-1 text-right text-ink-3">{b.grades}</td>
                <td className="py-1 text-right font-semibold text-ink">{num(b.outcome)}</td><td className="py-1 text-right text-ink-2">{pct(b.star_rate)}</td>
              </tr>))}</tbody>
          </table>
        </div>
      </div>
    </Card>
  )
}

type GradeRow = { grade: number; n: number; outcome: number; star_rate: number; best_rank: number; worst_rank: number }


