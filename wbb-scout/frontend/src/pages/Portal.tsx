import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis,
} from 'recharts'
import { DivergingBars } from '../components/charts'
import { Card, Empty, Legend, PageHeader, Select, TooltipBox } from '../components/ui'
import { useFilters, useTransfers, type Transfer } from '../lib/api'
import { num, pct, role, signed } from '../lib/format'
import { rowLink } from '../lib/rowLink'

const MOVES = ['Step up', 'Lateral', 'Step down'] as const
const MOVE_COLOR: Record<string, string> = { 'Step up': 'var(--s1)', Lateral: 'var(--s2)', 'Step down': 'var(--s3)' }

export default function Portal() {
  const nav = useNavigate()
  const { data: f } = useFilters()
  const [cycle, setCycle] = useState<number | ''>('')
  const [move, setMove] = useState<string | ''>('')
  const [roleF, setRole] = useState<string | ''>('')
  const { data, isLoading } = useTransfers({ cycle_year: cycle || undefined, move: move || undefined, role: roleF || undefined })
  const done = (data?.rows ?? []).filter((r) => r.outcome !== 'Pending' && r.pre_usage !== null && r.delta_cis_pct !== null)
  const usage = (data?.by_usage ?? []).filter((u) => u.move === 'Step up')

  return (
    <>
      <PageHeader eyebrow="Pre vs. post transfer" title="Transfer Portal">
        <div className="flex flex-wrap items-end gap-3">
          <Select label="Portal cycle" value={cycle} onChange={setCycle}
                  options={(f?.cycle_years ?? []).map((y) => ({ value: y, label: String(y) }))} />
          <Select label="Move" value={move} onChange={setMove} options={MOVES.map((m) => ({ value: m, label: m }))} />
          <Select label="Archetype" value={roleF} onChange={setRole} options={(f?.roles ?? []).map((r) => ({ value: r, label: role(r) }))} />
        </div>
      </PageHeader>

      {isLoading ? <Empty>Loading…</Empty> : !data?.rows.length ? <Empty>No transfers yet. Ingest Synergy transfer statuses or run <code className="mx-1 font-mono">wbb ingest-transfers</code>.</Empty> : (
        <>
          <div className="mb-6 grid gap-6 lg:grid-cols-[1.4fr_1fr]">
            <Card info="usage" title="Usage before the move vs. impact change after"
                  subtitle="Tests Sean's hypothesis: high-usage, already-inefficient scorers fall off when they step up a level">
              <div className="mb-3"><Legend items={MOVES.map((m) => ({ label: m, color: MOVE_COLOR[m] }))} /></div>
              <ResponsiveContainer width="100%" height={340}>
                <ScatterChart margin={{ top: 8, right: 12, bottom: 24, left: 0 }}>
                  <CartesianGrid vertical={false} />
                  <XAxis type="number" dataKey="pre_usage" tickFormatter={(v) => pct(v)} domain={['auto', 'auto']} tickLine={false} axisLine={false}
                         label={{ value: 'Usage before transfer', position: 'insideBottom', offset: -14 }} />
                  <YAxis type="number" dataKey="delta_cis_pct" tickFormatter={(v) => signed(v)} tickLine={false} axisLine={false} width={44}
                         label={{ value: 'Δ impact pct', angle: -90, position: 'insideLeft', offset: 14 }} />
                  <ZAxis range={[56, 56]} />
                  <ReferenceLine y={0} stroke="var(--text-3)" />
                  <Tooltip cursor={false} content={({ active, payload }) => {
                    const d = active && (payload?.[0]?.payload as Transfer | undefined)
                    if (!d) return null
                    return (
                      <TooltipBox>
                        <div className="font-semibold">{d.name}</div>
                        <div className="text-ink-3">{d.from_team} → {d.to_team} · {d.cycle_year}</div>
                        <div className="mt-1 tabular">Usage {pct(d.pre_usage)} · PPP {num(d.pre_ppp, 2)} → {num(d.post_ppp, 2)}</div>
                        <div className="tabular">Impact pct {num(d.pre_cis_pct)} → {num(d.post_cis_pct)} (<b>{signed(d.delta_cis_pct)}</b>)</div>
                      </TooltipBox>
                    )
                  }} />
                  {MOVES.map((m) => (
                    <Scatter key={m} data={done.filter((d) => d.move === m)} fill={MOVE_COLOR[m]} fillOpacity={0.85}
                             stroke="var(--surface)" strokeWidth={1.5} isAnimationActive={false} cursor="pointer"
                             onClick={(p) => { const id = (p as unknown as { payload?: Transfer }).payload?.player_id; if (id) nav(`/players/${id}`) }} />
                  ))}
                </ScatterChart>
              </ResponsiveContainer>
            </Card>

            <div className="grid gap-6">
              <Card title="Step-ups: PPP change by prior usage" subtitle="Mean change in points per possession">
                {usage.length ? (
                  <ResponsiveContainer width="100%" height={170}>
                    <BarChart data={usage} margin={{ top: 4, right: 8, bottom: 0, left: 0 }} barCategoryGap={10}>
                      <CartesianGrid vertical={false} />
                      <XAxis dataKey="usage_band" tickLine={false} axisLine={false} />
                      <YAxis tickFormatter={(v) => signed(v, 2)} tickLine={false} axisLine={false} width={44} />
                      <ReferenceLine y={0} stroke="var(--text-3)" />
                      <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload }) => {
                        const d = active && (payload?.[0]?.payload as { usage_band: string; mean: number; count: number } | undefined)
                        return d ? <TooltipBox><b>{d.usage_band}</b> usage · Δ PPP {signed(d.mean, 3)} · n={d.count}</TooltipBox> : null
                      }} />
                      <Bar dataKey="mean" radius={4} isAnimationActive={false}>
                        {usage.map((u, i) => <Cell key={i} fill={u.mean >= 0 ? 'var(--pos)' : 'var(--neg)'} />)}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                ) : <Empty>No completed step-ups</Empty>}
              </Card>
              <Card title="Step-ups by archetype" subtitle="Mean Δ impact percentile, 95% CI">
                {data.by_role.length ? <DivergingBars data={data.by_role} format={role} unit="pct pts" /> : <Empty>Need ≥5 per archetype</Empty>}
              </Card>
            </div>
          </div>

          <Card className="overflow-hidden !p-0">
            <div className="scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
              <table className="w-full min-w-[900px] text-ui">
                <thead>
                  <tr className="border-b border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                    <th className="px-4 py-2.5">Player</th><th className="px-3 py-2.5">Move</th><th className="px-3 py-2.5">Archetype</th>
                    <th className="px-3 py-2.5 text-right">Usage</th><th className="px-3 py-2.5 text-right">PPP pre → post</th>
                    <th className="px-3 py-2.5 text-right">Impact pct pre → post</th><th className="px-4 py-2.5">Result</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.slice(0, 200).map((r) => (
                    <tr key={`${r.player_id}-${r.cycle_year}`} {...rowLink(() => nav(`/players/${r.player_id}`))}
                        className="cursor-pointer border-b border-line last:border-0 hover:bg-surface-2">
                      <td className="px-4 py-2.5">
                        <div className="font-semibold text-ink">{r.name}</div>
                        <div className="text-caption text-ink-3">{r.from_team} → {r.to_team ?? '—'} · {r.cycle_year}</div>
                      </td>
                      <td className="px-3 py-2.5">
                        <span className="inline-flex items-center gap-1.5 text-ink-2">
                          <span className="h-2.5 w-2.5 rounded-full" style={{ background: MOVE_COLOR[r.move] }} />{r.move}
                        </span>
                      </td>
                      <td className="px-3 py-2.5 text-ink-2">{role(r.role)}</td>
                      <td className="px-3 py-2.5 text-right tabular text-ink-2">{pct(r.pre_usage)}</td>
                      <td className="px-3 py-2.5 text-right tabular text-ink-2">{num(r.pre_ppp, 2)} → {num(r.post_ppp, 2)}</td>
                      <td className="px-3 py-2.5 text-right tabular text-ink">{num(r.pre_cis_pct)} → {num(r.post_cis_pct)}
                        <span className="ml-2 text-ink-3">({signed(r.delta_cis_pct)})</span></td>
                      <td className="px-4 py-2.5"><Outcome o={r.outcome} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
    </>
  )
}

function Outcome({ o }: { o: Transfer['outcome'] }) {
  const c = o === 'Translated' ? 'var(--pos)' : o === 'Struggled' ? 'var(--neg)' : 'var(--mid)'
  const icon = o === 'Translated' ? '▲' : o === 'Struggled' ? '▼' : o === 'Pending' ? '…' : '■'
  return <span className="inline-flex items-center gap-1.5 text-caption font-medium text-ink-2"><span style={{ color: c }}>{icon}</span>{o}</span>
}
