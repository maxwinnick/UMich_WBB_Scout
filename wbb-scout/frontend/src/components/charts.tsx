import {
  Bar, BarChart, CartesianGrid, Cell, ComposedChart, ErrorBar, Line, ReferenceLine, ResponsiveContainer,
  Scatter, Tooltip, XAxis, YAxis, ZAxis,
} from 'recharts'
import { useNavigate } from 'react-router-dom'
import type { Group, Recruit } from '../lib/api'
import { num, role, signed } from '../lib/format'
import { Legend, TooltipBox } from './ui'

const THRESH = 15
const bucket = (v: number | null) => (v === null ? 'mid' : v >= THRESH ? 'pos' : v <= -THRESH ? 'neg' : 'mid')
const COLOR = { pos: 'var(--pos)', neg: 'var(--neg)', mid: 'var(--mid)' }

const LANE_X = 112 // where ESPN's 101+ players are drawn (they all share rank 101+)

/** ESPN rank (x) vs. college outcome percentile (y), with the expected-outcome curve.
 *  With `showOver100`, ESPN-listed players ranked 101+ appear in their own lane at the right. */
export function RankOutcomeScatter({ data, showOver100 = false }: { data: Recruit[]; showOver100?: boolean }) {
  const nav = useNavigate()
  const top = data.filter((d) => d.rank <= 100 && d.outcome_pct !== null)
  // deterministic jitter so the 101+ lane is readable and stable between renders
  const lane = showOver100
    ? data.filter((d) => d.rank > 100 && d.outcome_pct !== null)
        .map((d, i) => ({ ...d, rank: LANE_X - 6 + ((i * 37) % 13) }))
    : []
  const pts = [...top, ...lane]
  // one expected value per rank (averaged across classes when several are shown)
  const byRank = new Map<number, number[]>()
  pts.forEach((d) => d.expected_pct !== null && byRank.set(d.rank, [...(byRank.get(d.rank) ?? []), d.expected_pct]))
  const curve = [...byRank.entries()].sort((a, b) => a[0] - b[0])
    .map(([rank, v]) => ({ rank, expected_pct: v.reduce((s, x) => s + x, 0) / v.length }))
  return (
    <div>
      <div className="mb-3">
        <Legend items={[
          { label: `Under-ranked (≥ +${THRESH})`, color: 'var(--pos)' },
          { label: 'As expected', color: 'var(--mid)' },
          { label: `Over-ranked (≤ −${THRESH})`, color: 'var(--neg)' },
          { label: 'Expected outcome (from ESPN grade/rank)', color: 'var(--text-2)', shape: 'line' },
        ]} />
      </div>
      <ResponsiveContainer width="100%" height={380}>
        <ComposedChart margin={{ top: 8, right: 12, bottom: 24, left: 0 }}>
          <CartesianGrid vertical={false} />
          <XAxis type="number" dataKey="rank" domain={[1, showOver100 ? LANE_X + 8 : 100]} tickLine={false} axisLine={false}
                 ticks={showOver100 ? [1, 25, 50, 75, 100, LANE_X] : [1, 25, 50, 75, 100]}
                 tickFormatter={(v) => (v === LANE_X ? '101+' : String(v))}
                 label={{ value: 'ESPN class rank', position: 'insideBottom', offset: -14 }} />
          {showOver100 && <ReferenceLine x={103} stroke="var(--border)" strokeDasharray="3 3" />}
          <YAxis type="number" dataKey="outcome_pct" domain={[0, 100]} tickLine={false} axisLine={false} width={40}
                 label={{ value: 'College outcome pct', angle: -90, position: 'insideLeft', offset: 14 }} />
          <ZAxis range={[64, 64]} />
          <Tooltip cursor={false} content={({ active, payload }) => {
            const d = active && (payload?.[0]?.payload as Recruit | undefined)
            if (!d || !d.name) return null
            return (
              <TooltipBox>
                <div className="font-semibold">{d.name}</div>
                <div className="text-ink-3">{d.class_year} · {d.rank > 100 ? 'ESPN 101+' : `#${d.rank}`}{d.grade ? ` · grade ${d.grade}` : ''} · {d.position} · {role(d.college_role)}</div>
                <div className="mt-1 tabular">Outcome <b>{num(d.outcome_pct)}</b> · expected {num(d.expected_pct)}</div>
                <div className="tabular">Value over expectation <b>{signed(d.value_over_rank)}</b> · {d.tier}</div>
              </TooltipBox>
            )
          }} />
          <Scatter data={pts} isAnimationActive={false}
                   onClick={(p) => { const id = (p as unknown as { payload?: Recruit }).payload?.synergy_player_id; if (id) nav(`/players/${id}`) }}>
            {pts.map((d, i) => (
              <Cell key={i} fill={COLOR[bucket(d.value_over_rank)]} stroke="var(--surface)" strokeWidth={1.5}
                    fillOpacity={bucket(d.value_over_rank) === 'mid' ? 0.7 : 0.95} cursor="pointer" />
            ))}
          </Scatter>
          <Line data={curve} dataKey="expected_pct" type="stepAfter" dot={false} stroke="var(--text-2)"
                strokeWidth={2} strokeDasharray="5 4" isAnimationActive={false} tooltipType="none" />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}

/** Horizontal diverging bars of a group mean with ±95% CI whiskers. */
export function DivergingBars({ data, unit = 'pts', format = (g: string) => g, height }: {
  data: Group[]; unit?: string; format?: (g: string) => string; height?: number
}) {
  const rows = data.map((d) => ({ ...d, label: format(d.group), ci: [1.96 * (d.se || 0), 1.96 * (d.se || 0)] }))
  const ext = Math.max(5, ...rows.map((r) => Math.abs(r.mean) + 1.96 * (r.se || 0)))
  return (
    <ResponsiveContainer width="100%" height={height ?? Math.max(120, rows.length * 34 + 30)}>
      <BarChart data={rows} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 8 }} barCategoryGap={6}>
        <CartesianGrid horizontal={false} />
        <XAxis type="number" domain={[-Math.ceil(ext / 5) * 5, Math.ceil(ext / 5) * 5]} allowDecimals={false} tickLine={false} axisLine={false}
               tickFormatter={(v) => signed(v)} />
        <YAxis type="category" dataKey="label" width={150} tickLine={false} axisLine={false}
               tick={{ fill: 'var(--text-2)', fontSize: 12 }} />
        <ReferenceLine x={0} stroke="var(--text-3)" />
        <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload }) => {
          const d = active && (payload?.[0]?.payload as (Group & { label: string }) | undefined)
          if (!d) return null
          return (
            <TooltipBox>
              <div className="font-semibold">{d.label}</div>
              <div className="tabular">Mean <b>{signed(d.mean, 1)}</b> {unit} · ±{num(1.96 * d.se, 1)} (95% CI)</div>
              <div className="text-ink-3">n = {d.count}</div>
            </TooltipBox>
          )
        }} />
        <Bar dataKey="mean" isAnimationActive={false} radius={4}>
          {rows.map((r, i) => <Cell key={i} fill={r.mean >= 0 ? 'var(--pos)' : 'var(--neg)'} />)}
          <ErrorBar dataKey="ci" direction="x" width={6} stroke="var(--text-2)" strokeWidth={1.25} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}
