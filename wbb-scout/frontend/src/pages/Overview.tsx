import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { DivergingBars, RankOutcomeScatter } from '../components/charts'
import { GradeVsRankCard, StarSourcesCard } from '../components/recruiting'
import { Card, Empty, Kpi, PageHeader, Segmented, TierBadge, VorBar } from '../components/ui'
import { useOverview, type Recruit } from '../lib/api'
import { height, num, role } from '../lib/format'

type Dim = 'by_role' | 'by_region' | 'by_division' | 'by_hub' | 'by_circuit' | 'by_position'
const DIMS: { value: Dim; label: string }[] = [
  { value: 'by_role', label: 'Archetype' },
  { value: 'by_region', label: 'Region' },
  { value: 'by_division', label: 'Census division' },
  { value: 'by_hub', label: 'Exposure hub' },
  { value: 'by_circuit', label: 'AAU circuit' },
  { value: 'by_position', label: 'Position' },
]

export default function Overview() {
  const { data, isLoading, error } = useOverview()
  const [dim, setDim] = useState<Dim>('by_role')
  const [cls, setCls] = useState<string>('all')
  const [over100, setOver100] = useState(false)
  const scatter = useMemo(
    () => (data?.scatter ?? []).filter((d) => cls === 'all' || String(d.class_year) === cls),
    [data, cls],
  )

  if (isLoading) return <Empty>Loading…</Empty>
  if (error || !data) return <Empty>Can't reach the API. Start it with <code className="mx-1 font-mono">wbb serve</code>.</Empty>
  if (data.source === 'empty') return <Empty>No data yet. Run <code className="mx-1 font-mono">wbb seed-demo</code> or an ingest.</Empty>
  const k = data.kpis

  return (
    <>
      <PageHeader eyebrow="Where ESPN gets it wrong" title="Ranking Inefficiencies" />

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Recruits tracked" value={k.recruits.toLocaleString()} hint={`Classes ${k.classes[0]}–${k.classes.at(-1)} · ${k.linked} linked to college data`} />
        <Kpi info="rank_spearman" label="Rank ↔ outcome" value={num(k.rank_outcome_spearman, 2)} hint="Spearman ρ. 1.0 would mean ESPN's order was perfect" />
        <Kpi info="tier" label="Top-25 → Star" value={`${num(k.top25_star_rate)}%`} hint="Share of top-25 recruits who became Stars" />
        <Kpi label="Rank 51+ → Starter+" value={`${num(k.outside50_starter_rate)}%`} hint="Lower-ranked recruits who became Starters or Stars" />
      </div>

      <Card
        title="ESPN rank vs. what actually happened" info="value_over_rank"
        subtitle="Each dot is an ESPN recruit linked to Synergy. Outcome = mean of best two Contextual Impact seasons, as a percentile. Click a dot to open the player."
        action={<div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 text-caption text-ink-2">
            <input type="checkbox" checked={over100} onChange={(e) => setOver100(e.target.checked)} className="accent-[var(--accent)]" />
            Show ESPN 101+
          </label>
          <Segmented value={cls} onChange={setCls}
            options={[{ value: 'all', label: 'All' }, ...k.classes.map((c) => ({ value: String(c), label: String(c) }))]} />
        </div>}
        className="mb-6"
      >
        <RankOutcomeScatter data={scatter} showOver100={over100} />
      </Card>

      <div className="mb-6"><StarSourcesCard /></div>
      <div className="mb-6"><GradeVsRankCard /></div>

      <div className="mb-6 grid gap-6 lg:grid-cols-[1.2fr_1fr]">
        <Card
          title="Who does ESPN under-rank?" info="value_over_rank"
          subtitle="Mean value over expectation (outcome minus expected for ESPN grade/rank, in percentile points), with 95% CI"
          action={<select value={dim} onChange={(e) => setDim(e.target.value as Dim)}
            className="h-8 rounded-lg border border-line bg-surface px-2 text-caption text-ink">
            {DIMS.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
          </select>}
        >
          {data[dim].length ? <DivergingBars data={data[dim]} format={dim === 'by_role' ? role : undefined} /> : <Empty>Not enough data</Empty>}
        </Card>
        <div className="grid gap-6">
          <PlayerList title="Biggest steals" subtitle={`Most outperformed their ranking · classes ≤ ${data.mature_through_class}`} rows={data.steals} />
          <PlayerList title="Biggest misses" subtitle={`Most underperformed their ranking · classes ≤ ${data.mature_through_class}`} rows={data.busts} />
        </div>
      </div>
    </>
  )
}

function PlayerList({ title, subtitle, rows }: { title: string; subtitle: string; rows: Recruit[] }) {
  return (
    <Card title={title} subtitle={subtitle}>
      <ul className="-mx-2 divide-y divide-[var(--border)]">
        {rows.slice(0, 5).map((r) => (
          <li key={`${r.class_year}-${r.name}`}>
            <Link to={r.synergy_player_id ? `/players/${r.synergy_player_id}` : '#'}
                  className="flex items-center gap-3 rounded-lg px-2 py-2 hover:bg-surface-2">
              <div className="w-10 text-center font-display text-h3 font-semibold text-ink-3 tabular">#{r.rank}</div>
              <div className="min-w-0 flex-1">
                <div className="truncate text-ui font-semibold text-ink">{r.name}</div>
                <div className="truncate text-caption text-ink-3">
                  {r.class_year} · {r.position} · {height(r.height_in)} · {role(r.college_role)}
                </div>
              </div>
              <div className="hidden sm:block"><TierBadge tier={r.tier} /></div>
              <VorBar value={r.value_over_rank} />
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}
