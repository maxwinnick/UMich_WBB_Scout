import clsx from 'clsx'
import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Tag } from './Teams'
import { UsMap } from '../components/UsMap'
import { Card, Empty, InfoTip, PageHeader, Segmented, Select } from '../components/ui'
import { useAau, useArea, useGeo, type GeoRow } from '../lib/api'
import { height, num, pct, role, signed } from '../lib/format'
import { rowLink } from '../lib/rowLink'
import { rowButton } from '../lib/rowLink'

type Level = 'state' | 'metro' | 'division' | 'country'
type Metric = 'players' | 'stars' | 'unranked_stars' | 'star_rate' | 'value_over_rank' | 'top100' | 'in_state' | 'wnba'

const METRICS: { value: Metric; label: string; info?: string; diverging?: boolean; fmt: (v: number) => string }[] = [
  { value: 'players', label: 'D1 players produced', fmt: (v) => String(Math.round(v)) },
  { value: 'stars', label: 'Stars (90th+ pct)', info: 'tier', fmt: (v) => String(Math.round(v)) },
  { value: 'unranked_stars', label: 'Stars ESPN missed', info: 'unranked_stars', fmt: (v) => String(Math.round(v)) },
  { value: 'star_rate', label: 'Star rate (of rotation players)', fmt: (v) => pct(v, 1) },
  { value: 'value_over_rank', label: 'Value over rank (recruits)', info: 'value_over_rank', diverging: true, fmt: (v) => signed(v, 1) },
  { value: 'top100', label: 'ESPN top-100 recruits', info: 'espn_rank', fmt: (v) => String(Math.round(v)) },
  { value: 'in_state', label: 'Stay in state', info: 'in_state', fmt: (v) => pct(v) },
  { value: 'wnba', label: 'Reached the WNBA', fmt: (v) => String(Math.round(v)) },
]
const LEVELS: { value: Level; label: string }[] = [
  { value: 'state', label: 'States' }, { value: 'metro', label: 'Metros' },
  { value: 'division', label: 'Census divisions' }, { value: 'country', label: 'International' },
]

export default function Pipelines() {
  const [tab, setTab] = useState<'geo' | 'aau'>('geo')
  return (
    <>
      <PageHeader eyebrow="Where talent comes from" title="Pipelines">
        <Segmented value={tab} onChange={setTab} options={[{ value: 'geo', label: 'Geography' }, { value: 'aau', label: 'AAU programs' }]} />
      </PageHeader>
      {tab === 'geo' ? <Geography /> : <AauPrograms />}
    </>
  )
}

function Geography() {
  const [level, setLevel] = useState<Level>('state')
  const [metric, setMetric] = useState<Metric>('players')
  const [selected, setSelected] = useState<string | null>(null)
  const [since, setSince] = useState<number | ''>('')
  const { data, isLoading } = useGeo(level, since || undefined)
  const m = METRICS.find((x) => x.value === metric)!
  const rows = useMemo(() => {
    const r = (data ?? []).filter((x) => level !== 'country' || x.area !== 'USA')
    // value over rank needs a handful of ranked recruits to mean anything
    return [...r].filter((x) => metric !== 'value_over_rank' || x.espn_ranked >= 5)
      .sort((a, b) => ((b[metric] as number) ?? -1e9) - ((a[metric] as number) ?? -1e9))
  }, [data, metric, level])
  const stateValues = level === 'state' ? Object.fromEntries(rows.map((r) => [r.area, r[metric] as number])) : undefined
  const points = level === 'metro' ? rows.filter((r) => r.lat != null && !r.area.startsWith('Rest of')).map((r) => ({
    key: r.area, label: r.area, lat: r.lat!, lon: r.lon!, value: (r[metric] as number) ?? 0,
    sub: `${m.label}: ${r[metric] == null ? '—' : m.fmt(r[metric] as number)} · ${r.players} players`,
  })) : undefined

  return (
    <>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Segmented value={level} onChange={(v) => { setLevel(v); setSelected(null) }} options={LEVELS} />
        <Select label="Color by" value={metric} onChange={(v) => setMetric((v || 'players') as Metric)}
                options={METRICS.map((x) => ({ value: x.value, label: x.label }))} all="D1 players produced" />
        <Select label="Players starting college in" value={since} onChange={setSince}
                options={[2020, 2021, 2022, 2023, 2024, 2025, 2026].map((y) => ({ value: y, label: `${y - 1}-${String(y).slice(2)} or later` }))}
                all="All seasons (2019-20 →)" />
        <InfoTip term="pipeline" />
      </div>

      <div className="mb-6 grid gap-6 xl:grid-cols-[1.5fr_1fr]">
        <Card title={`${m.label} by ${LEVELS.find((l) => l.value === level)!.label.toLowerCase()}`} info={m.info}
              subtitle="Hometown of every D1 player, 2019-20 → 2025-26. Click an area for details.">
          {isLoading ? <Empty>Loading…</Empty> : level === 'state' || level === 'metro' ? (
            <UsMap stateValues={stateValues} points={points} selected={selected} onSelect={setSelected}
                   diverging={!!m.diverging} fmt={m.fmt} metricLabel={m.label} />
          ) : (
            <BarList rows={rows.slice(0, 14)} metric={metric} fmt={m.fmt} diverging={!!m.diverging} onSelect={setSelected} selected={selected} />
          )}
          {level === 'state' || level === 'metro' ? (
            <div className="mt-2 text-micro text-ink-3">{m.diverging ? 'Blue = recruits from here beat their ESPN rank; red = fell short.' : 'Darker = more.'}</div>
          ) : null}
        </Card>
        <Card title="Ranking" subtitle={m.label} className="overflow-hidden">
          <div className="-mx-5 -mb-5 max-h-[560px] overflow-y-auto">
            <table className="w-full text-caption tabular">
              <thead className="sticky top-0 bg-surface-2">
                <tr className="text-left text-caption font-medium text-ink-3">
                  <th className="py-2 pl-5 pr-2">Area</th><th className="px-2 py-2 text-right">{m.label.split(' (')[0]}</th>
                  <th className="px-2 py-2 text-right">Players</th><th className="px-2 py-2 pr-5 text-right">Stars</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.area} {...rowButton(() => setSelected(r.area), selected === r.area)}
                      className={clsx('cursor-pointer border-b border-line hover:bg-surface-2', selected === r.area && 'bg-accent-soft')}>
                    <td className="py-1.5 pl-5 pr-2 text-ink">{r.label ?? r.area}</td>
                    <td className="px-2 py-1.5 text-right font-semibold text-ink">{r[metric] == null ? '—' : m.fmt(r[metric] as number)}</td>
                    <td className="px-2 py-1.5 text-right text-ink-2">{r.players}</td>
                    <td className="px-2 py-1.5 pr-5 text-right text-ink-2">{r.stars}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      {selected && <AreaPanel level={level === 'state' ? 'state' : level} area={selected} />}
    </>
  )
}

function BarList({ rows, metric, fmt, diverging, onSelect, selected }: {
  rows: GeoRow[]; metric: Metric; fmt: (v: number) => string; diverging: boolean; onSelect: (a: string) => void; selected: string | null
}) {
  const max = Math.max(1, ...rows.map((r) => Math.abs((r[metric] as number) ?? 0)))
  return (
    <div className="grid gap-2 text-caption">
      {rows.map((r) => {
        const v = (r[metric] as number) ?? 0
        return (
          <button key={r.area} onClick={() => onSelect(r.area)}
                  className={clsx('grid grid-cols-[160px_1fr_64px] items-center gap-3 rounded-md px-1 py-0.5 text-left hover:bg-surface-2', selected === r.area && 'bg-accent-soft')}>
            <span className="truncate text-ink-2">{r.area}</span>
            <div className="relative h-3 rounded-full bg-surface-2">
              {diverging ? (
                <div className="absolute top-0 h-3" style={{ left: v >= 0 ? '50%' : `${50 - (Math.abs(v) / max) * 50}%`, width: `${(Math.abs(v) / max) * 50}%`,
                  background: v >= 0 ? 'var(--pos)' : 'var(--neg)', borderRadius: 4 }} />
              ) : <div className="h-3 rounded-full bg-[var(--s1)]" style={{ width: `${(v / max) * 100}%` }} />}
            </div>
            <span className="text-right tabular text-ink">{fmt(v)}</span>
          </button>
        )
      })}
    </div>
  )
}

function AreaPanel({ level, area }: { level: string; area: string }) {
  const nav = useNavigate()
  const { data, isLoading } = useArea(level === 'country' ? 'country' : level, area)
  if (isLoading || !data) return <Empty>Loading {area}…</Empty>
  return (
    <div className="mb-6 grid gap-6">
      <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
        <h2 className="font-display text-h2 font-semibold text-ink">{data.label ?? area}</h2>
        <span className="text-ui text-ink-2">{data.n} D1 players</span>
        {data.in_state != null && <span className="text-ui text-ink-2">{pct(data.in_state)} stayed in state<InfoTip term="in_state" /></span>}
        {data.median_miles != null && <span className="text-ui text-ink-2">median {Math.round(data.median_miles)} mi from home to college</span>}
      </div>
      <div className="grid gap-6 xl:grid-cols-3">
        <Card title="Where they play" subtitle="College destinations (any season)">
          <ul className="grid gap-1 text-caption">
            {data.destinations.map((d) => (
              <li key={d.team_id} className="flex justify-between gap-2">
                <Link to={`/teams/${d.team_id}`} className="truncate text-ink hover:underline">{d.team}</Link>
                <span className="shrink-0 tabular text-ink-3">{d.players}{d.stars ? ` · ${d.stars}★` : ''}</span>
              </li>
            ))}
          </ul>
        </Card>
        <Card title="Top high schools" subtitle="ESPN-ranked recruits">
          {data.high_schools.length ? (
            <ul className="grid gap-1 text-caption">
              {data.high_schools.map((h) => (
                <li key={h.high_school} className="flex justify-between gap-2">
                  <span className="truncate text-ink">{h.high_school}</span>
                  <span className="shrink-0 tabular text-ink-3">{h.players}{h.stars ? ` · ${h.stars}★` : ''}{h.best_rank ? ` · best #${h.best_rank}` : ''}</span>
                </li>
              ))}
            </ul>
          ) : <Empty>No ranked recruits</Empty>}
        </Card>
        <Card title="AAU programs" subtitle="Grassroots teams of players from here" info="aau">
          {data.aau.length ? (
            <ul className="grid gap-1 text-caption">
              {data.aau.map((a) => (
                <li key={a.aau_program + a.aau_circuit} className="flex justify-between gap-2">
                  <span className="truncate text-ink">{a.aau_program} <span className="text-ink-3">· {a.aau_circuit}</span></span>
                  <span className="shrink-0 tabular text-ink-3">{a.players}{a.stars ? ` · ${a.stars}★` : ''}</span>
                </li>
              ))}
            </ul>
          ) : <Empty>No circuit data</Empty>}
        </Card>
      </div>
      <Card title={`Best players from ${data.label ?? area}`} subtitle="By peak CIS percentile · ★ = reached Star level" className="overflow-hidden">
        <div className="-mx-5 -mb-5 max-h-[460px] overflow-auto">
          <table className="w-full min-w-[860px] text-caption tabular">
            <thead className="sticky top-0 bg-surface-2">
              <tr className="text-left text-caption font-medium text-ink-3">
                <th className="py-2 pl-5 pr-2">Player</th><th className="px-2 py-2">Hometown</th><th className="px-2 py-2">College</th>
                <th className="px-2 py-2">Role</th><th className="px-2 py-2 text-right">Ht</th><th className="px-2 py-2 text-right">ESPN</th>
                <th className="px-2 py-2 text-right">Peak</th><th className="px-2 py-2 pr-5 text-right">Value / rank</th>
              </tr>
            </thead>
            <tbody>
              {data.players.map((p) => (
                <tr key={p.player_id} {...rowLink(() => nav(`/players/${p.player_id}`))} className="cursor-pointer border-b border-line hover:bg-surface-2">
                  <td className="py-1.5 pl-5 pr-2 font-semibold text-ink">{p.name}{p.star ? ' ★' : ''}{p.wnba ? <span className="ml-1 text-micro text-accent-ink">WNBA</span> : null}</td>
                  <td className="px-2 py-1.5 text-ink-2">{p.city ?? '—'}{p.home_state ? `, ${p.home_state}` : ''}</td>
                  <td className="px-2 py-1.5 text-ink-2">{p.first_team}{p.last_team !== p.first_team ? ` → ${p.last_team}` : ''}</td>
                  <td className="px-2 py-1.5 text-ink-2">{role(p.role)}</td>
                  <td className="px-2 py-1.5 text-right text-ink-2">{height(p.height_in)}</td>
                  <td className="px-2 py-1.5 text-right text-ink-2">{p.rank ? `#${p.rank} ('${String(p.class_year).slice(2)})` : '—'}</td>
                  <td className="px-2 py-1.5 text-right font-semibold text-ink">{num(p.peak_pct)}</td>
                  <td className="px-2 py-1.5 pr-5 text-right text-ink-2">{p.value_over_rank == null ? '—' : signed(p.value_over_rank)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}

function AauPrograms() {
  const [circuit, setCircuit] = useState<string | ''>('')
  const { data, isLoading } = useAau(circuit || undefined)
  return (
    <Card title="AAU programs: who develops D1 talent?" info="aau"
          subtitle="Players (3+) who reached D1, by most recent shoe-circuit team · stars, WNBA, and whether their recruits beat their ESPN rank"
          action={<Select label="Circuit" value={circuit} onChange={setCircuit}
                          options={['Nike EYBL', 'Adidas 3SSB', 'Under Armour UAA'].map((c) => ({ value: c, label: c }))} all="All circuits" />}
          className="overflow-hidden">
      {isLoading ? <Empty>Loading…</Empty> : (
        <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
          <table className="w-full min-w-[820px] text-caption tabular">
            <thead>
              <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                <th className="py-2 pl-5 pr-2">Program</th><th className="px-2 py-2">Circuit</th><th className="px-2 py-2">Home metro</th>
                <th className="px-2 py-2 text-right">D1 players</th><th className="px-2 py-2 text-right">Stars</th><th className="px-2 py-2 text-right">WNBA</th>
                <th className="px-2 py-2 text-right">ESPN top-100</th><th className="px-2 py-2 text-right">Power-conf.</th>
                <th className="px-2 py-2 pr-5 text-right">Value / rank<InfoTip term="value_over_rank" /></th>
              </tr>
            </thead>
            <tbody>
              {(data ?? []).map((a) => (
                <tr key={a.aau_program + a.aau_circuit} className="border-b border-line last:border-0">
                  <td className="py-1.5 pl-5 pr-2 font-semibold text-ink">{a.aau_program}</td>
                  <td className="px-2 py-1.5"><Tag>{a.aau_circuit}</Tag></td>
                  <td className="px-2 py-1.5 text-ink-2">{a.home_metro ?? '—'}</td>
                  <td className="px-2 py-1.5 text-right text-ink">{a.players}</td>
                  <td className="px-2 py-1.5 text-right font-semibold text-ink">{a.stars}</td>
                  <td className="px-2 py-1.5 text-right text-ink-2">{a.wnba}</td>
                  <td className="px-2 py-1.5 text-right text-ink-2">{a.top100}</td>
                  <td className="px-2 py-1.5 text-right text-ink-2">{pct(a.power_share)}</td>
                  <td className="px-2 py-1.5 pr-5 text-right text-ink-2">{a.value_over_rank == null ? '—' : signed(a.value_over_rank, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}
