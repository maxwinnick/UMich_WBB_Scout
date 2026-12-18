import { useState } from 'react'
import { CoverageGrid, COVERAGE_LEGEND } from '../components/rosters'
import { Card, Empty, Kpi, PageHeader } from '../components/ui'
import { useRosterConflicts, useRosterCoverage } from '../lib/api/rosters'

const season = (y: number) => `${y - 1}-${String(y).slice(-2)}`

export default function Rosters() {
  const { data, isLoading } = useRosterCoverage()
  const conflicts = useRosterConflicts()
  const [q, setQ] = useState('')
  if (isLoading) return <Empty>Loading…</Empty>
  if (!data || !data.team_seasons.length) return <Empty>No official rosters loaded yet. Run <code>wbb rosters fetch</code>.</Empty>
  const s = data.summary
  const byField = (conflicts.data ?? []).reduce<Record<string, number>>((a, c) => ({ ...a, [c.field]: (a[c.field] ?? 0) + 1 }), {})
  return (
    <>
      <PageHeader eyebrow="Data Sources" title="Official Rosters" />
      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi info="roster_coverage" label="Team-season coverage" value={`${s.coverage_pct}%`} hint={`${s.found.toLocaleString()} of ${s.team_seasons.toLocaleString()} team-seasons`} />
        <Kpi label="Roster players" value={s.players.toLocaleString()} hint="2019-20 → 2026-27" />
        <Kpi label="Linked to Synergy" value={`${s.linked_pct_synergy_seasons}%`} hint={`seasons with box scores · ${s.linked_pct}% incl. 2026-27 newcomers`} />
        <Kpi label="Conflicts flagged" value={(conflicts.data?.length ?? 0).toLocaleString()}
          hint={Object.entries(byField).map(([k, v]) => `${k.replace('_in', '').replace('_', ' ')} ${v}`).join(' · ') || 'vs ESPN + recruiting data'} />
      </div>
      <Card title="By season" className="mb-6">
        <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
          <table className="w-full min-w-[560px] text-ui tabular">
            <thead>
              <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                {['Season', 'D1 teams', 'Found', 'Official site', 'Wayback', 'Players', 'Linked'].map((h, i) =>
                  <th key={h} className={`px-3 py-2.5 ${i ? 'text-right' : 'pl-5'}`}>{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {s.by_season.map((r) => (
                <tr key={r.season_year} className="border-b border-line last:border-0">
                  <td className="py-2 pl-5 pr-3 font-semibold text-ink">{season(r.season_year)}</td>
                  <td className="px-3 py-2 text-right text-ink-2">{r.d1_teams || r.teams}</td>
                  <td className="px-3 py-2 text-right text-ink">{r.found}</td>
                  <td className="px-3 py-2 text-right text-ink-2">{r.site}</td>
                  <td className="px-3 py-2 text-right text-ink-2">{r.wayback}</td>
                  <td className="px-3 py-2 text-right text-ink-2">{r.players.toLocaleString()}</td>
                  <td className="px-3 py-2 text-right text-ink-2">{r.linked_pct}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title="Coverage by team" subtitle="Click a cell to open the page it came from"
        action={
          <div className="flex flex-wrap items-center gap-3 text-caption text-ink-3">
            {COVERAGE_LEGEND.map((l) => <span key={l.label} className="inline-flex items-center gap-1.5"><span className={`h-3 w-5 rounded-sm ${l.cls}`} />{l.label}</span>)}
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter team / conference"
              className="w-48 rounded-md border border-line bg-surface px-2 py-1 text-caption text-ink" />
          </div>
        }>
        <CoverageGrid rows={data.team_seasons} filter={q} />
      </Card>
    </>
  )
}
