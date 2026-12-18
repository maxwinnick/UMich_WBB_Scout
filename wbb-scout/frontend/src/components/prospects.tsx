import { Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { height, num, role } from '../lib/format'
import { rowLink } from '../lib/rowLink'
import { Card, Empty, Select } from './ui'

/** A player in a class that has not reached college: ESPN-ranked, or found on a Synergy grassroots circuit. */
export interface Prospect {
  name: string; page_id: string | null; source: 'ESPN' | 'Synergy'; class_year: number; class_from_age_group: boolean
  rank: number | null; grade: number | null; position: string | null; height_in: number | null
  hometown: string | null; state: string | null; high_school: string | null; aau_program: string | null; committed_school: string | null
  circuit_league: string | null; circuit_year: number | null; circuit_team: string | null; circuit_games: number | null
  circuit_ppg: number | null; circuit_ppp: number | null; circuit_role: string | null; circuit_proj_ppg: number | null
}
interface ProspectsResp { classes: number[]; class_year: number | null; rows: Prospect[] }

function useProspects(p: { class_year?: number; q?: string; uncommitted?: boolean }) {
  const s = new URLSearchParams()
  if (p.class_year) s.set('class_year', String(p.class_year))
  if (p.q) s.set('q', p.q)
  if (p.uncommitted) s.set('uncommitted', 'true')
  return useQuery({
    queryKey: ['prospects', p], placeholderData: (x) => x,
    queryFn: async () => {
      const r = await fetch(`/api/prospects?${s}`)
      if (!r.ok) throw new Error(`${r.status} prospects`)
      return (await r.json()) as ProspectsResp
    },
  })
}

/** The live recruiting board: one class, ESPN-ranked recruits first, then every unranked player Synergy has on a circuit. */
export function ProspectBoard({ initialQuery = '' }: { initialQuery?: string }) {
  const nav = useNavigate()
  const [cls, setCls] = useState<number | ''>('')
  const [text, setText] = useState(initialQuery)
  const [q, setQ] = useState(initialQuery)
  const [uncommitted, setUncommitted] = useState(false)
  const [source, setSource] = useState<'ESPN' | 'Synergy' | ''>('')
  useEffect(() => { const t = setTimeout(() => setQ(text.trim().length >= 2 ? text.trim() : ''), 200); return () => clearTimeout(t) }, [text])
  const { data, isLoading, isError } = useProspects({ class_year: cls || undefined, q, uncommitted })
  const rows = (data?.rows ?? []).filter((r) => !source || r.source === source)
  const year = data?.class_year

  return (
    <>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1">
          <span className="text-caption font-medium text-ink-3">Search</span>
          <span className="flex h-9 items-center gap-2 rounded-lg border border-line bg-surface px-2.5">
            <Search size={14} aria-hidden className="icon-regular text-ink-3" />
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Player, club or school" name="q" autoComplete="off"
                   className="bare-input w-48 bg-transparent text-ui text-ink placeholder:text-ink-3" />
          </span>
        </label>
        <Select label="Class" value={cls || (year ?? '')} onChange={(v) => setCls(v)} all={year ? String(year) : 'Class'}
                options={(data?.classes ?? []).filter((c) => c !== year || cls !== '').map((c) => ({ value: c, label: String(c) }))} />
        <Select label="Listed by" value={source} onChange={(v) => setSource(v)}
                options={[{ value: 'ESPN', label: 'ESPN ranked' }, { value: 'Synergy', label: 'Synergy circuits only' }]} />
        <label className="flex h-9 items-center gap-2 text-ui text-ink-2">
          <input type="checkbox" checked={uncommitted} onChange={(e) => setUncommitted(e.target.checked)} className="accent-[var(--accent)]" />
          Uncommitted only
        </label>
      </div>

      <Card className="overflow-hidden !p-0">
        {isLoading ? <Empty>Loading…</Empty> : isError ? <Empty>Unable to load the board. Check that WBB Scout is still running, then reload this page.</Empty>
          : !data?.classes.length ? <Empty>No upcoming classes loaded yet. Load ESPN recruits and the Synergy circuits from Settings.</Empty>
          : !rows.length ? <Empty>No players match. Clear the search or untick “Uncommitted only”.</Empty> : (
            <div className="scroll-x" tabIndex={0} role="region" aria-label="Recruiting board, scrolls sideways">
              <table className="w-full min-w-[1040px] text-ui">
                <thead>
                  <tr className="border-b border-line bg-surface-2 text-caption font-medium text-ink-3">
                    <th className="px-4 py-2.5 text-end font-medium">ESPN</th>
                    <th className="px-3 py-2.5 text-start font-medium">Player</th>
                    <th className="px-3 py-2.5 text-start font-medium">Pos</th>
                    <th className="px-3 py-2.5 text-start font-medium">Ht</th>
                    <th className="px-3 py-2.5 text-start font-medium">Club · latest summer</th>
                    <th className="px-3 py-2.5 text-end font-medium">G</th>
                    <th className="px-3 py-2.5 text-end font-medium">Pts</th>
                    <th className="px-3 py-2.5 text-end font-medium">PPP</th>
                    <th className="px-3 py-2.5 text-start font-medium">Role</th>
                    <th className="px-3 py-2.5 text-end font-medium" title="Synergy’s own projected points per game for that summer">Syn. proj</th>
                    <th className="px-4 py-2.5 text-start font-medium">College</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={`${r.source}${r.page_id ?? r.name}`}
                        {...(r.page_id ? rowLink(() => nav(`/players/${r.page_id}`)) : {})}
                        className={`border-b border-line last:border-0 ${r.page_id ? 'cursor-pointer hover:bg-surface-2' : ''}`}>
                      <td className="px-4 py-2.5 text-end font-semibold text-ink-3">{r.rank != null ? r.rank : '—'}</td>
                      <td className="px-3 py-2.5">
                        <div className="font-semibold text-ink">{r.name}</div>
                        <div className="text-caption text-ink-3">
                          {[r.hometown ?? r.state, r.high_school].filter(Boolean).join(' · ') || (r.class_from_age_group ? `Class of ${r.class_year}, from her age group` : `Class of ${r.class_year}`)}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-ink-2">{r.position ?? '—'}</td>
                      <td className="px-3 py-2.5 text-ink-2">{height(r.height_in)}</td>
                      <td className="px-3 py-2.5 text-ink-2">
                        {r.circuit_team ?? r.aau_program ?? '—'}
                        {r.circuit_league && <div className="text-caption text-ink-3">{r.circuit_league} {r.circuit_year}</div>}
                      </td>
                      <td className="px-3 py-2.5 text-end text-ink-2">{r.circuit_games ?? '—'}</td>
                      <td className="px-3 py-2.5 text-end font-medium text-ink">{num(r.circuit_ppg, 1)}</td>
                      <td className="px-3 py-2.5 text-end text-ink-2">{num(r.circuit_ppp, 2)}</td>
                      <td className="px-3 py-2.5 text-ink-2">{r.circuit_role ? role(r.circuit_role) : '—'}</td>
                      <td className="px-3 py-2.5 text-end text-ink-2">{num(r.circuit_proj_ppg, 1)}</td>
                      <td className="px-4 py-2.5 text-ink-2">{r.committed_school ?? <span className="text-ink-3">{r.source === 'ESPN' ? 'Uncommitted' : '—'}</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </Card>
      <p className="mt-3 max-w-[80ch] text-caption text-ink-3">
        ESPN-ranked recruits come first, in rank order. The rest are players Synergy has on a girls’ circuit in this class, ordered by
        Synergy’s projected scoring: their class is worked out from their age group, and commitments are only known for ESPN-ranked
        players. Circuit numbers cover the games Synergy logged that summer.
      </p>
    </>
  )
}
