import clsx from 'clsx'
import { Link } from 'react-router-dom'
import {
  Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { useComps, usePlayerDeep, useTeamDeep, type Comp, type Split } from '../lib/api'
import { num, pct, role, signed } from '../lib/format'
import { Court, ZoneTable } from './Court'
import { Card, Empty, Kpi, Segmented, TooltipBox } from './ui'

const seasonLabel = (y: number) => `${y - 1}-${String(y).slice(2)}`
const PT_LABEL: Record<string, string> = {
  Iso: 'Isolation', PostUp: 'Post-up', PandRBallHandler: 'P&R ball handler', PandRRollMan: 'P&R roll man', Cut: 'Cut',
  Transition: 'Transition', SpotUp: 'Spot-up', OffensiveRebound: 'Putbacks', OffScreen: 'Off screen', HandOff: 'Hand-off', Misc: 'Misc',
}

export function PctBar({ value, lowerBetter = false }: { value: number | null | undefined; lowerBetter?: boolean }) {
  if (value == null) return <span className="text-ink-3">—</span>
  const good = lowerBetter ? 100 - value : value
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-20 rounded-full bg-surface-2">
        <div className="h-1.5 rounded-full" style={{ width: `${value}%`, background: good >= 65 ? 'var(--pos)' : good <= 35 ? 'var(--neg)' : 'var(--mid)' }} />
      </div>
      <span className="w-7 text-right text-micro tabular text-ink-3">{Math.round(value)}</span>
    </div>
  )
}

function fmtSplit(s: Split) {
  if (s.value == null) return '—'
  return s.unit === 'pct' ? pct(s.value, 1) : s.value.toFixed(2)
}

export function SplitTable({ rows, compare, labels = ['Value', 'Compare'] }: { rows: Split[]; compare?: Split[]; labels?: [string, string] }) {
  const cmp = Object.fromEntries((compare ?? []).map((c) => [c.label, c]))
  return (
    <table className="w-full text-caption tabular">
      <thead>
        <tr className="text-left text-micro uppercase tracking-wider text-ink-3">
          <th className="py-1.5 font-semibold">Situation</th><th className="py-1.5 text-right font-semibold">Poss / FGA</th>
          <th className="py-1.5 text-right font-semibold">{labels[0]}</th>
          {compare && <th className="py-1.5 text-right font-semibold">{labels[1]}</th>}
        </tr>
      </thead>
      <tbody>
        {rows.filter((r) => r.n > 0).map((r) => (
          <tr key={r.label} className="border-t border-line">
            <td className="py-1.5 text-ink-2">{r.label}</td>
            <td className="py-1.5 text-right text-ink-3">{r.n.toLocaleString()}</td>
            <td className="py-1.5 text-right font-medium text-ink">{fmtSplit(r)}<span className="ml-1 text-micro text-ink-3">{r.unit === 'pct' ? '' : r.unit.toUpperCase()}</span></td>
            {compare && <td className="py-1.5 text-right text-ink-2">{cmp[r.label] ? fmtSplit(cmp[r.label]) : '—'}</td>}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// ---------------------------------------------------------------------------
// Player
// ---------------------------------------------------------------------------

export function PlayerDeepSection({ id, season, onSeason }: { id: string; season?: number; onSeason: (y: number) => void }) {
  const { data, isLoading } = usePlayerDeep(id, season)
  const year = data?.season_year ?? undefined
  if (isLoading) return <Empty>Loading court data…</Empty>
  if (!data || !data.seasons.length) return <Card title="Shots & situations"><Empty>No possession-level data for this player yet.</Empty></Card>
  const sm = data.shot_making
  const off = data.play_types.filter((p) => !p.defensive).sort((a, b) => (b.time_pct ?? 0) - (a.time_pct ?? 0))
  const def = data.play_types.filter((p) => p.defensive).sort((a, b) => (b.time_pct ?? 0) - (a.time_pct ?? 0))
  const d = data.defense.total

  return (
    <div className="mb-6 grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-display text-h2 font-semibold text-ink">Court & possession analytics</h2>
        <Segmented value={String(year)} onChange={(v) => onSeason(Number(v))}
          options={data.seasons.map((s) => ({ value: String(s), label: seasonLabel(s) }))} />
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi info="pps" label="Points / shot" value={num(sm.pps, 2)} hint={`${sm.fga} FGA (incl. and-1 FTs)`} />
        <Kpi info="shot_quality" label="Shot quality" value={num(sm.xpps, 2)} hint="Synergy expected pts/shot for her looks" />
        <Kpi info="shot_making" label="Shot making" value={signed(sm.making, 2)} hint="Actual minus expected, per shot" />
        <Kpi label="Defense (primary)" value={num(d?.ppp, 2)} hint={d ? `PPP allowed on ${d.poss} poss · D1 ${num(d.d1_ppp, 2)}` : 'No tagged possessions'} />
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.1fr_1fr]">
        <Card info="hot_zones" title="Shot chart" subtitle={seasonLabel(year!)}>
          <Court shots={data.shots} bins={data.bins} zones={data.zones} />
        </Card>
        <div className="grid gap-6">
          <Card info="zones" title="Shot zones" subtitle="Share (D1 share) · efficiency vs D1 average for the zone">
            <ZoneTable zones={data.zones} />
          </Card>
          <Card info="situations" title="Shot diet & situations" subtitle="PPS = points per shot, PPP = points per possession">
            <SplitTable rows={data.splits} />
          </Card>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <Card info="per40" title="Per-40 & efficiency" subtitle="Percentile among D1 rotation players (200+ min)">
          {data.rates.length ? (
            <div className="grid gap-2 text-caption">
              {data.rates.map((r) => (
                <div key={r.label} className="grid grid-cols-[1fr_56px_auto] items-center gap-3">
                  <span className="text-ink-2">{r.label}</span>
                  <span className="text-right tabular text-ink">{r.value == null ? '—' : r.label.includes('rate') || r.label.includes('shooting') || r.label.includes('FG') ? pct(r.value, 1) : r.value.toFixed(1)}</span>
                  <PctBar value={r.pct} lowerBetter={r.lower_better} />
                </div>
              ))}
            </div>
          ) : <Empty>Box score not loaded yet.</Empty>}
        </Card>
        <Card title="Offense by play type" subtitle="Share of her possessions · PPP · D1 rank">
          <PlayTypeList rows={off} />
        </Card>
        <Card title="Defense by play type" subtitle="As primary defender · PPP allowed · D1 rank">
          {def.length ? <PlayTypeList rows={def} defensive /> : data.defense.by_play_type.length ? (
            <PlayTypeList rows={data.defense.by_play_type.map((p) => ({ play_type: p.play_type, defensive: true, poss: p.poss, ppp: p.ppp, time_pct: null, ppp_rank: null }))} defensive />
          ) : <Empty>No defensive tags.</Empty>}
        </Card>
      </div>

      <Card title="Game log" subtitle="Points by game (from possession data)">
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={data.games} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap={2}>
            <CartesianGrid vertical={false} />
            <XAxis dataKey="game_date" tick={false} axisLine={false} />
            <YAxis tickLine={false} axisLine={false} width={30} />
            <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload }) => {
              const g = active && (payload?.[0]?.payload as PlayerDeepGame | undefined)
              return g ? <TooltipBox><b>{g.game_date}</b> vs {g.opp}<br />{g.pts} pts · {g.fgm}/{g.fga} FG · {g.fg3m} 3PM · {g.tov} TO</TooltipBox> : null
            }} />
            <Bar dataKey="pts" fill="var(--s1)" radius={[3, 3, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </Card>

      {year && <CompsSection id={id} season={year} />}

      {data.projection && (
        <Card title="Synergy projection" subtitle="Per-game projection for this season">
          <div className="grid grid-cols-2 gap-3 text-caption sm:grid-cols-4 lg:grid-cols-6">
            {[['offensive_points', 'Points'], ['offensive_possessions', 'Possessions'], ['offensive_assists', 'Assists'],
              ['defensive_rebounds', 'Def reb'], ['offensive_rebounds', 'Off reb'], ['steals', 'Steals'], ['blocks', 'Blocks'],
              ['points_per_possession', 'PPP'], ['offensive_shot_quality', 'Shot quality'], ['offensive_shot_making', 'Shot making'],
              ['offensive3_points_attempt_rate', '3PA rate'], ['turnover_percent', 'TO %']].map(([k, lab]) => (
              <div key={k} className="rounded-lg bg-surface-2 px-3 py-2">
                <div className="text-ink-3">{lab}</div>
                <div className="font-semibold tabular text-ink">{typeof data.projection![k] === 'number' ? (data.projection![k] as number).toFixed(2) : '—'}</div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  )
}

type PlayerDeepGame = { game_date: string; opp: string; pts: number; fga: number; fgm: number; fg3m: number; tov: number }

function PlayTypeList({ rows, defensive = false }: { rows: { play_type: string; poss: number; ppp: number | null; time_pct: number | null; ppp_rank: number | null }[]; defensive?: boolean }) {
  const max = Math.max(1, ...rows.map((r) => r.time_pct ?? r.poss))
  return (
    <div className="grid gap-1.5 text-caption">
      {rows.filter((r) => r.poss > 0).map((r) => (
        <div key={r.play_type} className="grid grid-cols-[96px_1fr_40px_52px] items-center gap-2">
          <span className="truncate text-ink-2">{PT_LABEL[r.play_type] ?? r.play_type}</span>
          <div className="h-2 rounded-full bg-surface-2">
            <div className="h-2 rounded-full" style={{ width: `${((r.time_pct ?? r.poss) / max) * 100}%`, background: defensive ? 'var(--s3)' : 'var(--s1)' }} />
          </div>
          <span className="text-right tabular text-ink">{num(r.ppp, 2)}</span>
          <span className="text-right tabular text-micro text-ink-3">{r.ppp_rank ? `#${r.ppp_rank}` : `${r.poss}p`}</span>
        </div>
      ))}
    </div>
  )
}

function CompsSection({ id, season }: { id: string; season: number }) {
  const { data, isLoading } = useComps(id, season)
  return (
    <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
      <Card info="comps" title="Historical comps: how players like her turned out"
            subtitle="Most similar player-seasons from earlier years (play-type mix, shot diet, per-40 box, usage, efficiency)">
        {isLoading ? <Empty>Computing comps…</Empty> : !data?.historical.length ? <Empty>Not enough minutes for comps.</Empty> : (
          <CompTable rows={data.historical} showAfter />
        )}
      </Card>
      <div className="grid gap-6">
        <Card title="Closest current peers" subtitle={`Same season, ${seasonLabel(season)}`}>
          {data?.current.length ? <CompTable rows={data.current} /> : <Empty>—</Empty>}
        </Card>
        {data?.synergy.length ? (
          <Card title="Synergy comps" subtitle="Synergy's own similarity model">
            <div className="grid gap-3 text-caption">
              {data.synergy.map((g) => (
                <div key={g.category}>
                  <div className="mb-1 font-semibold text-ink-2">{g.category.replace(/([a-z])([A-Z])/g, '$1 $2')}</div>
                  <div className="flex flex-wrap gap-1.5">
                    {g.comps.map((c) => (
                      <Link key={c.comp_name + c.comp_season} to={`/players/${c.comp_person}`}
                            className="rounded-md border border-line bg-surface-2 px-2 py-0.5 text-ink hover:border-accent">
                        {c.comp_name} <span className="text-ink-3">{c.comp_season} · {Math.round(c.score)}</span>
                      </Link>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </Card>
        ) : null}
      </div>
    </div>
  )
}

function CompTable({ rows, showAfter = false }: { rows: Comp[]; showAfter?: boolean }) {
  return (
    <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
      <table className="w-full min-w-[520px] text-caption tabular">
        <thead>
          <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
            <th className="py-2 pl-5 pr-2">Player</th><th className="px-2 py-2">Role</th>
            <th className="px-2 py-2 text-right">Impact</th><th className="px-2 py-2 text-right">Sim</th>
            {showAfter && <th className="px-2 py-2 pr-5">What happened next</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((c) => (
            <tr key={c.player_id + c.season_year} className="border-b border-line last:border-0">
              <td className="py-2 pl-5 pr-2">
                <Link to={`/players/${c.player_id}`} className="font-semibold text-ink hover:underline">{c.name}</Link>
                <div className="text-ink-3">{c.team} · {seasonLabel(c.season_year)}</div>
              </td>
              <td className="px-2 py-2 text-ink-2">{role(c.role)}</td>
              <td className="px-2 py-2 text-right text-ink">{num(c.cis_pct)}</td>
              <td className="px-2 py-2 text-right text-ink-2">{num(c.similarity)}</td>
              {showAfter && <td className="px-2 py-2 pr-5 text-ink-2">
                {c.after ? <>peak impact <b className="text-ink">{num(c.after.best_cis_pct)}</b> over {c.after.seasons} more season{c.after.seasons > 1 ? 's' : ''}
                  {c.after.next_team !== c.team ? ` · moved to ${c.after.next_team}` : ''}</> : <span className="text-ink-3">no later D1 seasons</span>}
              </td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Team
// ---------------------------------------------------------------------------

export function TeamDeepSection({ id, season }: { id: string; season: number }) {
  const { data, isLoading } = useTeamDeep(id, season)
  if (isLoading) return <Empty>Loading possession data… (first load of a season can take ~10 s)</Empty>
  if (!data) return null
  const u = data.defense_usage
  const margin = data.games.map((g) => ({ ...g, margin: g.opp_pts == null ? null : g.pts - g.opp_pts }))

  return (
    <div className="mb-6 grid gap-6">
      <h2 className="font-display text-h2 font-semibold text-ink">Court & possession analytics</h2>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card info="hot_zones" title="Where they score" subtitle="Team shot chart vs D1 zone averages">
          <Court bins={data.bins_off} zones={data.zones_off} />
          <div className="mt-4"><ZoneTable zones={data.zones_off} /></div>
        </Card>
        <Card title="What they allow" subtitle="Opponent shots vs D1 averages (blue = holds opponents below average)">
          <Court bins={data.bins_def} zones={data.zones_def} defense />
          <div className="mt-4"><ZoneTable zones={data.zones_def} defense /></div>
        </Card>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1fr_1.2fr]">
        <Card info="four_factors" title="Four factors & shot quality" subtitle="Opponent-adjusted · percentile among D1 (higher = better)">
          {data.factors.length ? (
            <table className="w-full text-caption tabular">
              <thead>
                <tr className="text-left text-micro uppercase tracking-wider text-ink-3">
                  <th className="py-1.5 font-semibold">Factor</th><th className="py-1.5 text-right font-semibold">Offense</th><th className="py-1.5 pl-3 font-semibold" />
                  <th className="py-1.5 text-right font-semibold">Defense</th><th className="py-1.5 pl-3 font-semibold" />
                </tr>
              </thead>
              <tbody>
                {data.factors.map((f) => {
                  const isPct = !f.label.includes('Points') && !f.label.includes('xPPS')
                  const fmt = (v: number) => (isPct ? pct(v, 1) : v.toFixed(3))
                  return (
                    <tr key={f.label} className="border-t border-line">
                      <td className="py-1.5 text-ink-2">{f.label}</td>
                      <td className="py-1.5 text-right text-ink">{fmt(f.off)}</td><td className="py-1.5 pl-3"><PctBar value={f.off_pct} /></td>
                      <td className="py-1.5 text-right text-ink">{fmt(f.def)}</td><td className="py-1.5 pl-3"><PctBar value={f.def_pct} /></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          ) : <Empty>Adjusted stats loading (wbb ingest-deep).</Empty>}
          <div className="mt-4 grid grid-cols-2 gap-3 text-caption">
            <div className="rounded-lg bg-surface-2 px-3 py-2">
              <div className="text-ink-3">Plays zone</div>
              <div className="font-semibold tabular text-ink">{pct(u.zone_rate, 1)} <span className="font-normal text-ink-3">· {num(u.zone_pct)}th pct</span></div>
            </div>
            <div className="rounded-lg bg-surface-2 px-3 py-2">
              <div className="text-ink-3">Presses</div>
              <div className="font-semibold tabular text-ink">{pct(u.press_rate, 1)} <span className="font-normal text-ink-3">· {num(u.press_pct)}th pct</span></div>
            </div>
          </div>
        </Card>
        <Card info="situations" title="Situational offense vs defense" subtitle="Their offense in each situation vs. what opponents do against them">
          <SplitTable rows={data.splits_off} compare={data.splits_def} labels={['Offense', 'Allowed']} />
        </Card>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.3fr_1fr]">
        <Card info="lineups" title="Top lineups" subtitle="Five-player units, offense (40+ possessions)" className="overflow-hidden">
          {data.lineups.length ? (
            <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
              <table className="w-full min-w-[560px] text-caption tabular">
                <thead>
                  <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                    <th className="py-2 pl-5 pr-2">Lineup</th><th className="px-2 py-2 text-right">Poss</th>
                    <th className="px-2 py-2 text-right">PPP</th><th className="px-2 py-2 text-right">eFG</th><th className="px-2 py-2 pr-5 text-right">TO%</th>
                  </tr>
                </thead>
                <tbody>
                  {data.lineups.map((l, i) => (
                    <tr key={i} className="border-b border-line last:border-0">
                      <td className="py-2 pl-5 pr-2 text-ink-2">{l.players.map((p) => p.split(' ').slice(-1)[0]).join(' · ')}</td>
                      <td className="px-2 py-2 text-right text-ink-3">{l.poss}</td>
                      <td className="px-2 py-2 text-right font-semibold text-ink">{num(l.ppp, 2)}</td>
                      <td className="px-2 py-2 text-right text-ink-2">{pct(l.efg, 1)}</td>
                      <td className="px-2 py-2 pr-5 text-right text-ink-2">{pct(l.tov, 1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <Empty>No lineup data.</Empty>}
        </Card>
        <Card info="lineups" title="On / off (offense)" subtitle="Team PPP with each player on vs off the floor">
          <div className="grid gap-1.5 text-caption">
            {data.on_off.slice(0, 12).map((o) => (
              <div key={o.name} className="grid grid-cols-[1fr_44px_44px_56px] items-center gap-2 tabular">
                <span className="truncate text-ink-2">{o.name}</span>
                <span className="text-right text-ink">{num(o.on_ppp, 2)}</span>
                <span className="text-right text-ink-3">{num(o.off_ppp, 2)}</span>
                <span className={clsx('text-right font-semibold')} style={{ color: (o.diff ?? 0) >= 0 ? 'var(--pos)' : 'var(--neg)' }}>{signed(o.diff, 2)}</span>
              </div>
            ))}
            <div className="mt-1 grid grid-cols-[1fr_44px_44px_56px] gap-2 text-micro uppercase tracking-wider text-ink-3">
              <span /><span className="text-right">On</span><span className="text-right">Off</span><span className="text-right">Diff</span>
            </div>
          </div>
        </Card>
      </div>

      <Card title="Game-by-game margin" subtitle="Points scored minus allowed (from possession data)">
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={margin} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap={2}>
            <CartesianGrid vertical={false} />
            <XAxis dataKey="game_date" tick={false} axisLine={false} />
            <YAxis tickLine={false} axisLine={false} width={34} tickFormatter={(v) => signed(v)} />
            <ReferenceLine y={0} stroke="var(--text-3)" />
            <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload }) => {
              const g = active && (payload?.[0]?.payload as (typeof margin)[number] | undefined)
              return g ? <TooltipBox><b>{g.game_date}</b> vs {g.opp}<br />{g.pts}–{g.opp_pts ?? '?'} ({signed(g.margin)})</TooltipBox> : null
            }} />
            <Bar dataKey="margin" radius={3} isAnimationActive={false}>
              {margin.map((g, i) => <Cell key={i} fill={(g.margin ?? 0) >= 0 ? 'var(--pos)' : 'var(--neg)'} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </Card>
    </div>
  )
}
