import { Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Card, Empty, PageHeader, Segmented, Select } from '../components/ui'
import { useTeams } from '../lib/api'
import { num, pct, signed } from '../lib/format'
import { rowLink } from '../lib/rowLink'

export function Tag({ children }: { children: string }) {
  return (
    <span className="inline-flex whitespace-nowrap rounded-md border border-line bg-surface-2 px-1.5 py-0.5 text-micro font-medium text-ink-2">
      {children}
    </span>
  )
}

export default function Teams() {
  const nav = useNavigate()
  const [season, setSeason] = useState<number | undefined>()
  const [conf, setConf] = useState<string | ''>('')
  const [q, setQ] = useState('')
  const { data, isLoading } = useTeams(season)
  const year = season ?? data?.season_year ?? undefined

  const confs = useMemo(() => [...new Set((data?.teams ?? []).map((t) => t.conference).filter(Boolean))].sort() as string[], [data])
  const rows = (data?.teams ?? []).filter((t) =>
    (!conf || t.conference === conf) && (!q || t.full_name.toLowerCase().includes(q.toLowerCase())))

  return (
    <>
      <PageHeader eyebrow="Program breakdowns" title="Teams">
        {data?.seasons?.length ? (
          <Segmented value={String(year)} onChange={(v) => setSeason(Number(v))}
            options={data.seasons.map((s) => ({ value: String(s), label: `${s - 1}-${String(s).slice(2)}` }))} />
        ) : null}
      </PageHeader>

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1">
          <span className="text-caption font-medium text-ink-3">Search</span>
          <div className="flex h-9 items-center gap-2 rounded-lg border border-line bg-surface px-3 focus-within:border-accent">
            <Search size={14} className="text-ink-3" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Team"
                   className="w-44 bg-transparent text-ui text-ink bare-input placeholder:text-ink-3" />
          </div>
        </label>
        <Select label="Conference" value={conf} onChange={setConf} options={confs.map((c) => ({ value: c, label: c }))} />
      </div>

      <Card className="overflow-hidden !p-0">
        {isLoading ? <Empty>Loading…</Empty> : !rows.length ? <Empty>No teams. Run <code className="mx-1 font-mono">wbb ingest-team-style</code>.</Empty> : (
          <div className="scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
            <table className="w-full min-w-[900px] text-ui">
              <thead>
                <tr className="border-b border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                  <th className="px-4 py-2.5 text-right">Net rk</th>
                  <th className="px-3 py-2.5">Team</th>
                  <th className="px-3 py-2.5 text-right">Net rtg</th>
                  <th className="px-3 py-2.5 text-right">Off rk</th>
                  <th className="px-3 py-2.5 text-right">Def rk</th>
                  <th className="px-3 py-2.5 text-right">Pace</th>
                  <th className="px-3 py-2.5 text-right">3PA rate</th>
                  <th className="px-4 py-2.5">Style</th>
                </tr>
              </thead>
              <tbody className="tabular">
                {rows.map((t) => (
                  <tr key={t.team_id} {...rowLink(() => nav(`/teams/${t.team_id}?season=${year}`))}
                      className="cursor-pointer border-b border-line last:border-0 hover:bg-surface-2">
                    <td className="px-4 py-2.5 text-right font-display text-lead font-semibold text-ink-3">{num(t.net_rank)}</td>
                    <td className="px-3 py-2.5">
                      <div className="font-semibold text-ink">{t.full_name}</div>
                      <div className="text-caption text-ink-3">{t.conference}</div>
                    </td>
                    <td className="px-3 py-2.5 text-right text-ink">{signed(t.net_ppp, 1)}</td>
                    <td className="px-3 py-2.5 text-right text-ink-2">{num(t.off_rank)}</td>
                    <td className="px-3 py-2.5 text-right text-ink-2">{num(t.def_rank)}</td>
                    <td className="px-3 py-2.5 text-right text-ink-2">{num(t.pace, 1)}</td>
                    <td className="px-3 py-2.5 text-right text-ink-2">{pct(t.three_rate)}</td>
                    <td className="px-4 py-2.5"><div className="flex max-w-[380px] flex-wrap gap-1">{t.tags.map((g) => <Tag key={g}>{g}</Tag>)}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  )
}
