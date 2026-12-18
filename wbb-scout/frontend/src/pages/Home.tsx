import { ArrowLeftRight, ArrowRight, ClipboardCheck, Globe, Layers, Shield, Users } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { PlayerSearch } from '../components/PlayerSearch'
import { Card, Empty, Kpi } from '../components/ui'
import { useFits, useStatus, useTeam } from '../lib/api'
import { useStaff } from '../lib/api/staff'
import { num, role, seasonLabel } from '../lib/format'
import { useRecent } from '../lib/recent'

const ordinal = (n: number | null | undefined) => (n == null ? '—' : `#${n}`)

/** The home program's desk: where the team stands, who is on it, what it needs and who could fill that. */
export default function Home() {
  const nav = useNavigate()
  const { data: status } = useStatus()
  const home = status?.home_team
  const { data: team, isLoading } = useTeam(home?.team_id ?? '', undefined)
  const year = team?.team.season_year
  const { data: fits = [] } = useFits(home?.team_id ?? '', year, true)
  const { data: staff = [] } = useStaff()
  const recent = useRecent()
  const [ask, setAsk] = useState('')
  const t = team?.team
  const roster = [...(team?.roster ?? [])].sort((a, b) => b.minutes - a.minutes).slice(0, 10)
  const needs = [...(team?.needs ?? [])].sort((a, b) => b.need_score - a.need_score).slice(0, 4)
  const rated = staff.reduce((n, c) => n + c.rated, 0)
  const short = home?.short_name ?? 'the program'
  useEffect(() => { if (home) document.title = `${home.short_name} · WBB Scout` }, [home])

  const JOBS = [
    { to: '/recruits', icon: Users, title: 'Recruit board', say: 'ESPN classes with college outcomes' },
    { to: '/portal', icon: ArrowLeftRight, title: 'Transfer portal', say: 'Who is in and how transfers translate' },
    { to: '/international', icon: Globe, title: 'International', say: 'FIBA players projected to D1' },
    { to: home ? `/program/${home.team_id}` : '/program', icon: Layers, title: 'Program workspace', say: 'Staff and roster by season, next year’s plan' },
    { to: '/teams', icon: Shield, title: 'Opponents', say: 'Any D1 team: ratings, style, roster' },
    { to: '/staff-ratings', icon: ClipboardCheck, title: 'Staff ratings', say: `${rated} entered by the staff so far` },
  ]

  return (
    <div className="mx-auto max-w-[1120px]">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <div className="mb-1 text-ui text-ink-3">
            {[t?.conference ?? home?.conference, year ? seasonLabel(year) : null, 'Recruiting and scouting'].filter(Boolean).join(' · ')}
          </div>
          <h1 className="text-hero font-semibold text-ink">{home?.name ?? 'WBB Scout'}</h1>
        </div>
        {home && (
          <Link to={`/teams/${home.team_id}`} className="press flex h-9 items-center gap-1.5 rounded-md border border-line bg-surface pe-3 ps-3.5 text-ui font-medium text-ink hover:bg-surface-2">
            Full team page<ArrowRight size={14} aria-hidden className="text-ink-3" />
          </Link>
        )}
      </div>

      <PlayerSearch size="lg" />

      {isLoading ? <Empty>Loading…</Empty> : !t ? (
        <Empty>No team data loaded yet. Open Settings to sign in to Synergy, then load your data.</Empty>
      ) : (
        <>
          <div className="mt-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Kpi info="net_rating" label="Net rating rank" value={ordinal(t.net_rank)} hint={`of ${t.n_teams} D1 teams`} />
            <Kpi label="Offense" value={ordinal(t.off_rank)} hint={`${num(t.off_ppp, 3)} points per possession`} />
            <Kpi label="Defense" value={ordinal(t.def_rank)} hint={`${num(t.def_ppp, 3)} allowed per possession`} />
            <Kpi label="Minutes returning" value={team.continuity != null ? `${num(team.continuity * 100)}%` : '—'}
                 hint={team.projected ? `Projected for ${seasonLabel(t.season_year + 1)}` : 'From last season'} />
          </div>

          <div className="mt-6 grid gap-6 lg:grid-cols-2">
            <Card title="Roster" subtitle={`Top ten by minutes · ${seasonLabel(t.season_year)}`} className="overflow-hidden"
                  action={<Link to={`/teams/${home!.team_id}`} className="text-ui font-medium text-accent-ink hover:underline">Full roster</Link>}>
              <div className="scroll-x -mx-5 -mb-5" tabIndex={0} role="region" aria-label="Roster, scrolls sideways">
                <table className="w-full min-w-[440px] text-ui">
                  <thead><tr className="border-y border-line bg-surface-2 text-caption font-medium text-ink-3">
                    <th className="py-2 pe-3 ps-5 text-start font-medium">Player</th><th className="px-3 py-2 text-start font-medium">Class</th>
                    <th className="px-3 py-2 text-end font-medium">Impact pct</th><th className="py-2 pe-5 ps-3 text-start font-medium">Next season</th></tr></thead>
                  <tbody>{roster.map((p) => (
                    <tr key={p.player_id} className="border-b border-line last:border-0">
                      <td className="py-2 pe-3 ps-5">
                        <Link to={`/players/${p.player_id}`} className="font-medium text-ink hover:underline">{p.name}</Link>
                        <div className="text-caption text-ink-3">{role(p.role)}</div>
                      </td>
                      <td className="px-3 py-2 text-ink-2">{p.class_official ?? '—'}</td>
                      <td className="px-3 py-2 text-end font-medium text-ink">{num(p.cis_pct)}</td>
                      <td className="py-2 pe-5 ps-3 text-ink-2">{p.status}{p.destination ? ` → ${p.destination}` : ''}</td>
                    </tr>))}</tbody>
                </table>
              </div>
            </Card>

            <div className="grid content-start gap-6">
              <Card title="What the roster needs" info="needs" subtitle="Skills leaving with departing players, weighted by how much the team leans on them">
                {needs.length ? (
                  <ul className="grid gap-3">
                    {needs.map((n) => (
                      <li key={n.skill}>
                        <div className="flex items-baseline justify-between gap-3 text-ui">
                          <span className="font-medium text-ink">{n.skill}</span>
                          <span className="shrink-0 text-caption text-ink-3">{num(n.lost_share * 100)}% leaving</span>
                        </div>
                        {n.who.length > 0 && <div className="text-caption text-ink-3">From {n.who.slice(0, 3).join(', ')}</div>}
                      </li>
                    ))}
                  </ul>
                ) : <p className="text-ui text-ink-3">No pressing needs: nobody with a large role is leaving.</p>}
              </Card>

              <Card title="Portal fits" subtitle="Available transfers ranked for those needs"
                    action={<Link to={`/teams/${home!.team_id}`} className="text-ui font-medium text-accent-ink hover:underline">All fits</Link>}>
                {fits.length ? (
                  <ul className="divide-y divide-line">
                    {fits.slice(0, 5).map((f) => (
                      <li key={f.player_id} className="flex items-baseline justify-between gap-3 py-2 first:pt-0 last:pb-0">
                        <span className="min-w-0">
                          <Link to={`/players/${f.player_id}`} className="text-ui font-medium text-ink hover:underline">{f.name}</Link>
                          <span className="block truncate text-caption text-ink-3" title={f.fills.join(', ')}>{f.from_team} · {role(f.role)}{f.fills.length ? ` · fills ${f.fills.slice(0, 2).join(', ')}` : ''}</span>
                        </span>
                        <span className="shrink-0 text-caption text-ink-2">Impact {num(f.cis_pct)} pct</span>
                      </li>
                    ))}
                  </ul>
                ) : <p className="text-ui text-ink-3">No available transfers match this season’s portal data yet. The portal page lists everyone who has entered.</p>}
              </Card>
            </div>
          </div>
        </>
      )}

      <section className="mt-8" aria-labelledby="jobs-h">
        <h2 id="jobs-h" className="mb-2 text-caption font-medium text-ink-3">Go to</h2>
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {JOBS.map(({ to, icon: Icon, title, say }) => (
            <li key={title}>
              <Link to={to} className="card flex h-full items-start gap-3 rounded-xl p-4 transition-colors hover:bg-surface-2">
                <Icon size={18} aria-hidden className="mt-0.5 shrink-0 text-accent-ink" />
                <span className="min-w-0">
                  <span className="block text-ui font-semibold text-ink">{title}</span>
                  <span className="block text-caption text-ink-3">{say}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </section>

      {recent.length > 0 && (
        <section className="mt-8" aria-labelledby="recent-h">
          <h2 id="recent-h" className="mb-2 text-caption font-medium text-ink-3">Recently viewed</h2>
          <ul className="flex flex-wrap gap-2">
            {recent.map((r) => (
              <li key={r.href}>
                <Link to={r.href} title={r.detail} className="block rounded-md border border-line bg-surface px-3 py-1.5 text-ui text-ink-2 transition-colors hover:bg-surface-2 hover:text-ink">{r.name}</Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="mt-8" aria-labelledby="ask-h">
        <h2 id="ask-h" className="mb-2 text-caption font-medium text-ink-3">Ask the assistant</h2>
        <form onSubmit={(e) => { e.preventDefault(); if (ask.trim()) nav(`/assistant?q=${encodeURIComponent(ask.trim())}`) }}
              className="flex items-center gap-2 rounded-lg border border-line bg-surface py-1.5 pe-1.5 ps-4">
          <input value={ask} onChange={(e) => setAsk(e.target.value)} aria-label="Question for the assistant" name="question"
                 placeholder={`Which portal guards fit ${short}’s needs and how did their production translate?`}
                 className="bare-input h-9 w-full min-w-0 bg-transparent text-body text-ink placeholder:text-ink-3" />
          <button type="submit" className="press flex h-9 shrink-0 items-center gap-1.5 rounded-md bg-ink pe-3 ps-3.5 text-ui font-medium text-surface">
            Ask<ArrowRight size={14} aria-hidden />
          </button>
        </form>
      </section>
    </div>
  )
}
