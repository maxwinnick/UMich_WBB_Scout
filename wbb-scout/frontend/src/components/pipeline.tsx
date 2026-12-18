import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useTeamPipeline } from '../lib/api'
import { num, pct, signed } from '../lib/format'
import { UsMap } from './UsMap'
import { Card, Empty, InfoTip, Kpi, TooltipBox } from './ui'

export function TeamPipelineSection({ id }: { id: string }) {
  const { data, isLoading } = useTeamPipeline(id)
  if (isLoading) return <Empty>Loading recruiting pipeline…</Empty>
  if (!data || !data.n_players) return null
  const t = data.team
  const dev = data.development
  const points = data.by_metro.filter((m) => m.lat != null).map((m) => ({
    key: m.metro, label: m.metro, lat: m.lat, lon: m.lon, value: m.players, sub: `${m.players} players${m.stars ? ` · ${m.stars} stars` : ''}`,
  }))
  const homeState = t?.state

  return (
    <div className="mb-6 grid gap-6">
      <h2 className="font-display text-h2 font-semibold text-ink">Recruiting pipeline<InfoTip term="pipeline" /></h2>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Kpi label="Players since 2019-20" value={data.n_players} hint={`${data.known} with a known hometown`} />
        <Kpi label="From home state" value={pct(data.in_state)} hint={homeState ? `${homeState} natives` : ''} info="in_state" />
        <Kpi label="Median distance" value={data.median_miles == null ? '—' : `${Math.round(data.median_miles)} mi`} hint="hometown → campus" />
        <Kpi label="International" value={pct(data.intl_share)} hint={data.by_country.slice(0, 3).map((c) => c.country).join(', ')} />
        <Kpi label="Development score" value={dev ? signed(dev.mean_value_over_rank, 1) : '—'} info="development"
             hint={dev ? `${dev.n} ranked signees${dev.rank ? ` · #${dev.rank} of ${dev.of}` : ''}` : 'needs 3+ ranked signees'} />
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
        <Card title="Where the roster comes from" subtitle={`Hometowns of every player since 2019-20 · lines run to ${t?.city ?? 'campus'}`}>
          <UsMap points={points} campus={t ? { lat: t.lat, lon: t.lon, label: t.city } : null} />
        </Card>
        <div className="grid gap-6">
          <Card title="Top states">
            <ul className="grid gap-1 text-caption">
              {data.by_state.slice(0, 8).map((s) => (
                <li key={s.home_state} className="grid grid-cols-[40px_1fr_60px] items-center gap-2">
                  <span className="font-semibold text-ink">{s.home_state}</span>
                  <div className="h-2 rounded-full bg-surface-2">
                    <div className="h-2 rounded-full" style={{ width: `${(s.players / data.by_state[0].players) * 100}%`,
                         background: s.home_state === homeState ? 'var(--accent)' : 'var(--s1)' }} />
                  </div>
                  <span className="text-right tabular text-ink-3">{s.players}{s.stars ? ` · ${s.stars}★` : ''}</span>
                </li>
              ))}
            </ul>
            {data.by_country.length > 0 && (
              <div className="mt-3 text-caption text-ink-2">International: {data.by_country.map((c) => `${c.country} (${c.players})`).join(', ')}</div>
            )}
          </Card>
          <Card title="AAU circuits on the roster" info="aau">
            <div className="flex flex-wrap gap-2 text-caption">
              {data.circuits.map((c) => (
                <span key={c.aau_circuit} className="rounded-md bg-surface-2 px-2 py-1 text-ink">{c.aau_circuit} <b>{c.players}</b></span>
              ))}
            </div>
          </Card>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <Card title="ESPN-ranked signees by class" subtitle="Bars = signees · color = did they beat their rank?" info="value_over_rank">
          {data.classes.length ? (
            <ResponsiveContainer width="100%" height={200}>
              <BarChart data={data.classes} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} />
                <XAxis dataKey="class_year" tickLine={false} axisLine={false} />
                <YAxis allowDecimals={false} tickLine={false} axisLine={false} width={24} />
                <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload }) => {
                  const c = active && (payload?.[0]?.payload as (typeof data.classes)[number] | undefined)
                  return c ? <TooltipBox><b>Class of {c.class_year}</b><br />{c.signees} signees · best #{c.best_rank} · avg #{Math.round(c.avg_rank)}
                    <br />Value over rank {c.avg_value == null ? '— (too early)' : signed(c.avg_value, 1)}</TooltipBox> : null
                }} />
                <Bar dataKey="signees" radius={[4, 4, 0, 0]} isAnimationActive={false}>
                  {data.classes.map((c, i) => <Cell key={i} fill={c.avg_value == null ? 'var(--mid)' : c.avg_value >= 0 ? 'var(--pos)' : 'var(--neg)'} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          ) : <Empty>No ESPN-ranked signees.</Empty>}
        </Card>
        <Card title="Transfers in, from…" subtitle="Schools they've pulled players from">
          <TransferList rows={data.transfers_in} />
        </Card>
        <Card title="Transfers out, to…" subtitle="Where their players went">
          <TransferList rows={data.transfers_out} />
        </Card>
      </div>
    </div>
  )
}

function TransferList({ rows }: { rows: { team_id: string; team: string; conference: string; players: number }[] }) {
  if (!rows.length) return <Empty>None recorded.</Empty>
  return (
    <ul className="grid gap-1 text-caption">
      {rows.map((r) => (
        <li key={r.team_id} className="flex justify-between gap-2">
          <Link to={`/teams/${r.team_id}`} className="truncate text-ink hover:underline">{r.team} <span className="text-ink-3">· {r.conference}</span></Link>
          <span className="shrink-0 tabular text-ink-3">{num(r.players)}</span>
        </li>
      ))}
    </ul>
  )
}
