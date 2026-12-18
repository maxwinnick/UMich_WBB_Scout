import clsx from 'clsx'
import { ExternalLink } from 'lucide-react'
import { Card, Empty } from './ui'
import { useRosterHistory, type CoverageRow, type RosterSeason } from '../lib/api/rosters'
import { height } from '../lib/format'

const season = (y: number) => `${y - 1}-${String(y).slice(-2)}`

const STATUS_TONE: Record<string, string> = {
  Returning: 'text-ink-2', Transferred: 'text-neg-ink', Departed: 'text-ink-3', 'Out of eligibility': 'text-ink-3', Unknown: 'text-ink-3',
}

/** Player page: one tile per season she appears on an official roster (or in box scores). */
export function RosterHistory({ id }: { id: string }) {
  const { data, isLoading, error } = useRosterHistory(id)
  if (isLoading || error || !data || !data.seasons.length) return null
  const entry = data.entry_year ? `Entered ${season(data.entry_year)}` : 'Entry year unknown'
  return (
    <Card info="eligibility_left" title="Official roster history" className="mb-6"
      subtitle={`${entry}${data.entry_source ? ` (from ${data.entry_source === 'recruit' ? 'ESPN recruiting class' : data.entry_source.startsWith('roster') ? 'official roster' : 'first box score'})` : ''}${data.covid ? ' · 2020-21 COVID year not counted' : ''}`}>
      <div className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-1">
        {data.seasons.map((s) => <SeasonTile key={s.season_year} s={s} />)}
      </div>
    </Card>
  )
}

function SeasonTile({ s }: { s: RosterSeason }) {
  return (
    <div className={clsx('w-[150px] shrink-0 rounded-lg border px-3 py-2.5 text-caption', s.on_roster ? 'border-line bg-surface' : 'border-dashed border-line bg-surface-2')}
      title={s.evidence.join('\n')}>
      <div className="flex items-baseline justify-between">
        <span className="font-semibold text-ink">{season(s.season_year)}</span>
        {s.url && (
          <a href={s.url} target="_blank" rel="noreferrer" className="text-ink-3 hover:text-ink" title={s.source === 'wayback' ? 'Wayback snapshot' : 'Official site'}>
            <ExternalLink size={11} />
          </a>
        )}
      </div>
      <div className="mt-0.5 truncate text-ink-2">{s.team ?? '—'}</div>
      <div className="mt-1.5 font-display text-h3 font-semibold text-ink">
        {s.on_roster ? (s.academic_year_raw ?? '—') : <span className="text-ui font-medium text-ink-3">not on roster</span>}
      </div>
      <div className="mt-1 text-ink-3">
        {[s.number ? `#${s.number}` : null, s.position, s.height_in ? height(s.height_in) : null].filter(Boolean).join(' · ') || ' '}
      </div>
      <div className="mt-1.5 tabular text-ink-2">
        {s.games != null ? `${s.games} G` : 'no box score'}
        {s.eligibility_left != null && <> · <b className="text-ink">{s.eligibility_left}</b> left</>}
      </div>
      {s.status_next && (
        <div className={clsx('mt-0.5 truncate', STATUS_TONE[s.status_next] ?? 'text-ink-2')}>
          → {s.status_next}{s.next_team ? `: ${s.next_team}` : ''}
        </div>
      )}
    </div>
  )
}

const CELL: Record<string, string> = {
  site: 'bg-[var(--t-starter)]', wayback: 'bg-[var(--t-rotation)]', missing: 'bg-surface-2', blocked: 'bg-[var(--neg)] opacity-40',
}

/** Data Sources: team × season grid of where each official roster came from. */
export function CoverageGrid({ rows, filter }: { rows: CoverageRow[]; filter: string }) {
  const years = [...new Set(rows.map((r) => r.season_year))].sort()
  const teams = new Map<string, { team: string; conference: string | null; by: Record<number, CoverageRow> }>()
  for (const r of rows) {
    const t = teams.get(r.team_id) ?? { team: r.team ?? r.team_id, conference: r.conference, by: {} }
    t.by[r.season_year] = r
    teams.set(r.team_id, t)
  }
  const f = filter.trim().toLowerCase()
  const list = [...teams.values()].filter((t) => !f || t.team.toLowerCase().includes(f) || (t.conference ?? '').toLowerCase().includes(f))
  if (!list.length) return <Empty>No teams match. Clear the filter to see every team.</Empty>
  return (
    <div className="-mx-5 -mb-5 max-h-[640px] overflow-auto">
      <table className="w-full min-w-[640px] text-caption">
        <thead className="sticky top-0 bg-surface-2">
          <tr className="border-y border-line text-left text-caption font-medium text-ink-3">
            <th className="py-2 pl-5 pr-3">Team</th>
            {years.map((y) => <th key={y} className="px-1 py-2 text-center">{season(y)}</th>)}
          </tr>
        </thead>
        <tbody>
          {list.map((t) => (
            <tr key={t.team} className="border-b border-line last:border-0">
              <td className="py-1.5 pl-5 pr-3 text-ink"><span className="font-medium">{t.team}</span> <span className="text-ink-3">{t.conference}</span></td>
              {years.map((y) => {
                const c = t.by[y]
                const k = !c ? 'missing' : c.status === 'found' ? (c.source ?? 'site') : c.status === 'blocked' ? 'blocked' : 'missing'
                const tip = c ? `${c.status}${c.source ? ` (${c.source})` : ''} · ${c.n_players ?? 0} players, ${c.n_linked ?? 0} linked${c.note ? ` · ${c.note}` : ''}` : 'not attempted'
                return (
                  <td key={y} className="px-1 py-1.5 text-center">
                    {c?.url ? (
                      <a href={c.url} target="_blank" rel="noreferrer" title={tip} className={clsx('mx-auto block h-4 w-10 rounded-sm', CELL[k])} />
                    ) : <span title={tip} className={clsx('mx-auto block h-4 w-10 rounded-sm', CELL[k])} />}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export const COVERAGE_LEGEND = [
  { label: 'Official site', cls: CELL.site }, { label: 'Wayback snapshot', cls: CELL.wayback }, { label: 'Missing', cls: CELL.missing },
]
