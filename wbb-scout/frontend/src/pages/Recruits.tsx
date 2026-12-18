import clsx from 'clsx'
import { Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { ProspectBoard } from '../components/prospects'
import { Card, Empty, InfoTip, PageHeader, Segmented, Select, TierBadge, VorBar } from '../components/ui'
import { useFilters, useRecruits } from '../lib/api'
import { useOutsideTop100 } from '../lib/api/recruiting'
import { height, num, role } from '../lib/format'
import { rowLink } from '../lib/rowLink'

const SORTS = [
  { value: 'rank', label: 'ESPN rank' },
  { value: 'value_over_rank', label: 'Value over rank' },
  { value: 'outcome_pct', label: 'College outcome' },
]

export default function Recruits() {
  const nav = useNavigate()
  const { data: f } = useFilters()
  const [classYear, setClassYear] = useState<number | ''>('')
  const [roleF, setRole] = useState<string | ''>('')
  const [region, setRegion] = useState<string | ''>('')
  const [sp] = useSearchParams()
  const [q, setQ] = useState(sp.get('q') ?? '')
  useEffect(() => { const v = sp.get('q'); if (v != null) setQ(v) }, [sp])  // the sidebar search links here with ?q=
  const [view, setView] = useState<'now' | 'past'>('now')
  const [sort, setSort] = useState('rank')
  const [outside, setOutside] = useState(false)
  const [minTier, setMinTier] = useState('Starter')
  const out = useOutsideTop100({ class_year: classYear || undefined, min_tier: minTier, limit: 300 }, outside)
  const { data, isLoading } = useRecruits({
    class_year: classYear || undefined, role: roleF || undefined, region: region || undefined, q: q || undefined, sort,
  })

  return (
    <>
      <PageHeader eyebrow={view === 'now' ? 'Classes still in high school' : 'Past classes and how they turned out'} title="Recruit board">
        <Segmented value={view} onChange={setView} options={[{ value: 'now', label: 'Current classes' }, { value: 'past', label: 'Past classes' }]} />
      </PageHeader>
      {view === 'now' ? <ProspectBoard initialQuery={q} /> : (<>

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1">
          <span className="text-caption font-medium text-ink-3">Search</span>
          <div className="flex h-9 items-center gap-2 rounded-lg border border-line bg-surface px-3 focus-within:border-accent">
            <Search size={14} className="text-ink-3" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Player or school"
                   className="w-44 bg-transparent text-ui text-ink bare-input placeholder:text-ink-3" />
          </div>
        </label>
        <Select label="Class" value={classYear} onChange={setClassYear}
                options={(f?.class_years ?? []).map((y) => ({ value: y, label: String(y) }))} />
        <Select label="College archetype" value={roleF} onChange={setRole}
                options={(f?.roles ?? []).map((r) => ({ value: r, label: role(r) }))} />
        <Select label="Region" value={region} onChange={setRegion}
                options={(f?.regions ?? []).map((r) => ({ value: r, label: r }))} />
        <Select label="Sort by" value={sort} onChange={(v) => setSort(String(v || 'rank'))} options={SORTS} all="ESPN rank" />
        <label className="flex h-9 items-center gap-2 self-end rounded-lg border border-line bg-surface px-3 text-ui text-ink-2">
          <input type="checkbox" checked={outside} onChange={(e) => setOutside(e.target.checked)} className="accent-[var(--accent)]" />
          Include players outside ESPN's top 100<InfoTip term="espn_status" />
        </label>
      </div>

      <Card className="overflow-hidden !p-0">
        {isLoading ? <Empty>Loading…</Empty> : !data?.length ? <Empty>No recruits match these filters. Clear the search or widen the class year.</Empty> : (
          <div className="scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
            <table className="w-full min-w-[920px] text-ui">
              <thead>
                <tr className="border-b border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                  <th className="px-4 py-2.5 text-right">Rk</th>
                  <th className="px-3 py-2.5">Player</th>
                  <th className="px-3 py-2.5">Pos</th>
                  <th className="px-3 py-2.5">Ht</th>
                  <th className="px-3 py-2.5">Hometown</th>
                  <th className="px-3 py-2.5">College</th>
                  <th className="px-3 py-2.5">Archetype</th>
                  <th className="px-3 py-2.5 text-right">Outcome<InfoTip term="outcome" /></th>
                  <th className="px-3 py-2.5">Tier</th>
                  <th className="px-4 py-2.5">Value over rank<InfoTip term="value_over_rank" /></th>
                </tr>
              </thead>
              <tbody>
                {data.map((r) => (
                  <tr key={`${r.class_year}-${r.name}`}
                      {...(r.page_id ? rowLink(() => nav(`/players/${r.page_id}`)) : {})}
                      className={clsx('border-b border-line last:border-0', r.page_id && 'cursor-pointer hover:bg-surface-2')}>
                    <td className="px-4 py-2.5 text-right font-display text-lead font-semibold tabular text-ink-3">{r.rank}</td>
                    <td className="px-3 py-2.5">
                      <div className="font-semibold text-ink">{r.name}</div>
                      <div className="text-caption text-ink-3">
                        Class of {r.class_year}{r.aau_circuit ? ` · ${r.aau_circuit}` : ''}
                        {r.circuit_ppg != null && ` · ${num(r.circuit_ppg, 1)} pts on the circuit in ${r.circuit_year}`}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-ink-2">{r.position ?? '—'}</td>
                    <td className="px-3 py-2.5 tabular text-ink-2">{height(r.height_in)}</td>
                    <td className="px-3 py-2.5 text-ink-2">{r.hometown ?? r.state ?? '—'}</td>
                    <td className="px-3 py-2.5 text-ink-2">{r.final_team && r.final_team !== r.committed_school
                      ? <>{r.committed_school} <span className="text-ink-3">→ {r.final_team}</span></> : r.committed_school ?? '—'}</td>
                    <td className="px-3 py-2.5 text-ink-2">{role(r.college_role)}</td>
                    <td className="px-3 py-2.5 text-right tabular text-ink">{num(r.outcome_pct)}</td>
                    <td className="px-3 py-2.5"><TierBadge tier={r.tier} /></td>
                    <td className="px-4 py-2.5"><VorBar value={r.value_over_rank} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {outside && (
        <Card className="mt-6 overflow-hidden !p-0">
          <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5">
            <div>
              <h2 className="text-title font-semibold text-ink">Outside ESPN's top 100{classYear ? ` · class of ${classYear}` : ' · classes 2020+'}</h2>
              <p className="text-ui text-ink-3">ESPN-ranked 101+, never listed by ESPN, or international — D1 players who still reached the chosen tier</p>
            </div>
            <Select label="Reached at least" value={minTier} onChange={(v) => setMinTier(String(v || 'Starter'))}
                    options={[{ value: 'Star', label: 'Star' }, { value: 'Starter', label: 'Starter' }, { value: 'Rotation', label: 'Rotation' }]} all="Starter" />
          </div>
          {out.isLoading ? <Empty>Loading…</Empty> : !out.data?.length ? <Empty>None found.</Empty> : (
            <div className="mt-3 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
              <table className="w-full min-w-[820px] text-ui">
                <thead>
                  <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                    <th className="px-4 py-2.5">Player</th><th className="px-3 py-2.5">ESPN status</th><th className="px-3 py-2.5">Team</th>
                    <th className="px-3 py-2.5">Archetype</th><th className="px-3 py-2.5 text-right">Outcome</th><th className="px-4 py-2.5">Tier</th>
                  </tr>
                </thead>
                <tbody>
                  {out.data.map((p) => (
                    <tr key={p.player_id} {...rowLink(() => nav(`/players/${p.player_id}`))} className="cursor-pointer border-b border-line last:border-0 hover:bg-surface-2">
                      <td className="px-4 py-2.5"><div className="font-semibold text-ink">{p.name}</div><div className="text-caption text-ink-3">Class of {Math.round(p.class_year)}</div></td>
                      <td className="px-3 py-2.5 text-ink-2">{p.espn_status}{p.espn_grade ? ` · grade ${p.espn_grade}` : ''}</td>
                      <td className="px-3 py-2.5 text-ink-2">{p.last_team}<div className="text-caption text-ink-3">{p.peak_conference}</div></td>
                      <td className="px-3 py-2.5 text-ink-2">{role(p.role)}</td>
                      <td className="px-3 py-2.5 text-right tabular text-ink">{num(p.outcome_pct)}</td>
                      <td className="px-4 py-2.5"><TierBadge tier={p.tier as never} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
      </>)}
    </>
  )
}
