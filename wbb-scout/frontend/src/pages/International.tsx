import { Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { IntlProjectionCard, RangeBar } from '../components/intl'
import { Card, Empty, InfoTip, Kpi, PageHeader, Segmented, Select, TooltipBox, VorBar } from '../components/ui'
import {
  type IntlStatus, useIntlCompetitions, useIntlFilters, useIntlPlayer, useIntlProspects, useIntlSummary,
} from '../lib/api/intl'
import { num, pct } from '../lib/format'
import { rowButton } from '../lib/rowLink'

const STATUS: { value: IntlStatus; label: string }[] = [
  { value: 'Prospect', label: 'Prospects' }, { value: 'D1', label: 'Already in D1 (back-test)' }, { value: 'Other', label: 'Other' },
]

function CompetitionTable() {
  const { data = [], isLoading } = useIntlCompetitions()
  const [tier, setTier] = useState<string | ''>('')
  const rows = data.filter((c) => !tier || c.age_tier === tier)
  const tiers = [...new Set(data.map((c) => c.age_tier))].sort()
  return (
    <Card info="intl_strength" title="Competition strength and translation"
          subtitle="What the same production means in each FIBA youth event, and how scoring carried over for players who reached D1"
          action={<Select label="Age group" value={tier} onChange={setTier} options={tiers.map((t) => ({ value: t, label: t }))} />}
          className="mb-6 overflow-hidden">
      {isLoading ? <Empty>Loading…</Empty> : (
        <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
          <table className="w-full min-w-[860px] text-ui">
            <thead>
              <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                <th className="py-2.5 pl-5 pr-3">Competition</th>
                <th className="px-3 py-2.5">Tier</th>
                <th className="px-3 py-2.5 text-right">Players</th>
                <th className="px-3 py-2.5 text-right">Reached D1</th>
                <th className="px-3 py-2.5 text-right">Factor<InfoTip term="intl_translation" /></th>
                <th className="px-3 py-2.5 text-right">15 pts/40 →</th>
                <th className="px-3 py-2.5">Strength vs median</th>
                <th className="px-3 py-2.5 text-right">Proj. fresh pct</th>
                <th className="px-3 py-2.5 text-right">Actual fresh / career</th>
                <th className="px-3 py-2.5 pr-5 text-right">Star rate</th>
              </tr>
            </thead>
            <tbody className="tabular">
              {rows.map((c) => (
                <tr key={c.comp_id} className="border-b border-line last:border-0">
                  <td className="py-2.5 pl-5 pr-3 font-medium text-ink">{c.name}</td>
                  <td className="px-3 py-2.5 text-ink-3">{c.age_tier} · {c.division} · {c.region}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{c.players}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{c.d1_players} <span className="text-ink-3">({pct(c.d1_rate)})</span></td>
                  <td className="px-3 py-2.5 text-right text-ink">{num(c.pts40_factor, 2)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right text-ink-2">{c.pts40_factor != null ? `${num(15 * c.pts40_factor, 1)} in D1` : '—'}</td>
                  <td className="px-3 py-2.5"><VorBar value={c.effect} max={30} /></td>
                  <td className="px-3 py-2.5 text-right font-semibold text-ink">{num(c.ref_proj_fresh)}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{num(c.mean_fresh)} / {num(c.mean_outcome)}</td>
                  <td className="px-3 py-2.5 pr-5 text-right text-ink-2">{pct(c.star_rate)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

const bias = (b: number | null | undefined) =>
  b == null ? '—' : `${num(Math.abs(b), 1)} points too ${b < 0 ? 'low' : 'high'}`

function Validation() {
  const { data } = useIntlSummary()
  const f = data?.fresh_pct
  const o = data?.outcome_pct
  if (!f) return null
  return (
    <Card title="Does it work? Held-out validation" info="intl_projection"
          subtitle="Each D1 entry season is predicted by a model that never saw it (leave-one-season-out)" className="mb-6">
      <div className="grid gap-6 lg:grid-cols-[1fr_1.3fr]">
        <div className="space-y-2 text-ui text-ink-2">
          <p><b className="text-ink">Freshman impact:</b> off by {num(f.mae, 1)} percentile points on average vs {num(f.baseline_mae, 1)} for guessing the average
            (Spearman {num(f.spearman, 2)}, R² {num(f.r2, 2)}, {f.n} players).</p>
          {o && <p><b className="text-ink">Career outcome:</b> {num(o.mae, 1)} vs {num(o.baseline_mae, 1)} (Spearman {num(o.spearman, 2)}, {o.n} players who entered 2020–24).</p>}
          <p><b className="text-ink">US anchor:</b> {data?.usa_training_players} US youth national-team players are in the same pool.
            On average the model projects US players {bias(f.bias_usa)} and everyone else {bias(f.bias_intl)}.</p>
          <p className="text-ink-3">Range shown on every projection = 10th–90th percentile of these held-out errors
            ({num(f.resid_p10)} to +{num(f.resid_p90)}). Model: {data?.model?.kind} (gradient boosting and country effects were tried and did worse).
            Projections assume she comes to D1; most international players don't.</p>
        </div>
        <ResponsiveContainer width="100%" height={220}>
          <LineChart data={f.calibration} margin={{ top: 10, right: 16, bottom: 18, left: 0 }}>
            <CartesianGrid vertical={false} />
            <XAxis dataKey="pred" type="number" domain={[0, 100]} tickLine={false} axisLine={false}
                   label={{ value: 'projected freshman pct (bin average)', position: 'insideBottom', offset: -8, fill: 'var(--text-3)', fontSize: 11 }} />
            <YAxis domain={[0, 100]} tickLine={false} axisLine={false} width={32} />
            <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 100, y: 100 }]} stroke="var(--text-3)" strokeDasharray="4 4" />
            <Tooltip content={({ active, payload }) => {
              const b = active && (payload?.[0]?.payload as { pred: number; actual: number; n: number } | undefined)
              return b ? <TooltipBox>Projected {num(b.pred)} → actual {num(b.actual)} · {b.n} players</TooltipBox> : null
            }} />
            <Line dataKey="actual" stroke="var(--s1)" strokeWidth={2} dot={{ r: 4, fill: 'var(--s1)' }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </Card>
  )
}

export default function International() {
  const { data: summary } = useIntlSummary()
  const { data: filters } = useIntlFilters()
  const [status, setStatus] = useState<IntlStatus>('Prospect')
  const [comp, setComp] = useState<string | ''>('')
  const [tier, setTier] = useState<string | ''>('')
  const [country, setCountry] = useState<string | ''>('')
  const [position, setPosition] = useState<string | ''>('')
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  useEffect(() => { const t = setTimeout(() => setQ(text.trim().length >= 2 ? text.trim() : ''), 200); return () => clearTimeout(t) }, [text])
  const { data: rows = [], isLoading } = useIntlProspects({ status, comp_id: comp, age_tier: tier, country, position, limit: 150, q })
  const [selected, setSelected] = useState<string | undefined>()
  useEffect(() => { if (rows.length && !rows.some((r) => r.career_id === selected)) setSelected(rows[0].career_id) }, [rows, selected])
  const { data: profile } = useIntlPlayer(selected)

  return (
    <>
      <PageHeader eyebrow="FIBA youth national teams → D1" title="International">
        <Segmented value={status} onChange={setStatus} options={STATUS} />
      </PageHeader>

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="FIBA youth players" value={num(summary?.fiba_people)} hint={`${summary?.data.first_year ?? ''}–${summary?.data.last_year ?? ''} · ${summary?.data.youth_competitions ?? '—'} youth events`} />
        <Kpi label="Reached D1" value={num(summary?.linked_d1)} hint={`${summary?.training_players ?? '—'} entered 2020+ (model training)`} />
        <Kpi info="intl_status" label="Prospects" value={num(summary?.people?.Prospect)} hint="U18–U20 in the last 3 years, not yet in D1" />
        <Kpi info="intl_projection" label="Held-out error" value={num(summary?.fresh_pct?.mae, 1)}
             hint={`pct points vs ${num(summary?.fresh_pct?.baseline_mae, 1)} guessing the average`} />
      </div>

      <CompetitionTable />

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1">
          <span className="text-caption font-medium text-ink-3">Name</span>
          <span className="flex items-center gap-2 rounded-lg border border-line bg-surface px-2.5 py-1.5">
            <Search size={14} className="text-ink-3" />
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Any FIBA player"
                   className="w-44 bg-transparent text-ui text-ink bare-input placeholder:text-ink-3" />
          </span>
        </label>
        <Select label="Competition" value={comp} onChange={setComp}
                options={(filters?.competitions ?? []).map((c) => ({ value: c.comp_id, label: c.name }))} />
        <Select label="Age group" value={tier} onChange={setTier} options={(filters?.age_tiers ?? []).map((t) => ({ value: t, label: t }))} />
        <Select label="Country" value={country} onChange={setCountry} options={(filters?.countries ?? []).map((c) => ({ value: c, label: c }))} />
        <Select label="Position (est.)" value={position} onChange={setPosition}
                options={[{ value: 'G', label: 'Guard' }, { value: 'W', label: 'Wing' }, { value: 'F', label: 'Forward / big' }]} />
      </div>

      <div className="mb-6 grid gap-6 xl:grid-cols-[1.1fr_1fr]">
        <Card title={q ? `Players matching "${q}"` : status === 'Prospect' ? 'Prospects board' : status === 'D1' ? 'Back-test: players already in D1' : 'Other FIBA youth players'}
              subtitle={q ? 'Every FIBA player, whatever the filters above · bar = 80% range · ring = actual'
                : `Top ${rows.length} by projected freshman impact percentile · search by name for anyone else · bar = 80% range · ring = actual`}
              className="overflow-hidden">
          {isLoading ? <Empty>Loading…</Empty> : !rows.length ? <Empty>{q ? `No FIBA player matches “${q}”. Try a last name only.` : 'No players match these filters. Set a filter back to All.'}</Empty> : (
            <div className="-mx-5 -mb-5 max-h-[720px] overflow-auto">
              <table className="w-full min-w-[460px] text-ui">
                <thead className="sticky top-0 z-10">
                  <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                    <th className="py-2.5 pl-5 pr-3">Player · event</th>
                    <th className="px-3 py-2.5 text-right">Pts / Reb / Ast per 40</th>
                    <th className="px-3 py-2.5 pr-5">Proj. freshman pct</th>
                  </tr>
                </thead>
                <tbody className="tabular">
                  {rows.map((p) => (
                    <tr key={p.career_id} {...rowButton(() => setSelected(p.career_id), p.career_id === selected)}
                        className={`cursor-pointer border-b border-line last:border-0 hover:bg-surface-2 ${p.career_id === selected ? 'bg-surface-2' : ''}`}>
                      <td className="py-2 pl-5 pr-3">
                        <div className="font-medium text-ink">{p.name} <span className="font-normal text-ink-3">{[p.country, p.position ?? (p.status === 'Senior' ? 'senior' : null)].filter(Boolean).join(' · ')}</span></div>
                        <div className="text-caption text-ink-3">
                          {p.best_comp.replace(/^FIBA /i, '')} {p.last_fiba_year}{p.status === 'D1' && p.d1_first_team ? ` → ${p.d1_first_team}` : ''}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 text-right text-ink-2">
                        {num(p.pts40, 1)} / {num(p.reb40, 1)} / {num(p.ast40, 1)}
                        <div className="text-micro text-ink-3">{pct(p.ts)} TS</div>
                      </td>
                      <td className="px-3 py-2 pr-5">
                        <div className="flex items-center gap-2">
                          <span className="w-7 text-right font-semibold text-ink">{num(p.proj_fresh)}</span>
                          <RangeBar value={p.proj_fresh} lo={p.proj_fresh_lo} hi={p.proj_fresh_hi} actual={p.fresh_pct} />
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        <div>
          {profile ? (
            <>
              {profile.player.youth_minutes > 0 ? <IntlProjectionCard profile={profile} /> : (
                <Card title={profile.player.name} subtitle={`${profile.player.country ?? '—'} · ${profile.player.best_comp} ${profile.player.last_fiba_year}`}>
                  <p className="text-ui text-ink-2">
                    No D1 projection: she has no qualifying FIBA youth minutes on record. Her page has every national-team and club line.
                  </p>
                </Card>
              )}
              <Link to={`/players/${profile.player.d1_player_id ?? profile.player.career_id}`}
                    className="mt-3 inline-block text-ui font-semibold text-accent-ink hover:underline">
                Open {profile.player.name}'s page →
              </Link>
            </>
          ) : <Card><Empty>Select a player</Empty></Card>}
        </div>
      </div>

      <Validation />
    </>
  )
}
