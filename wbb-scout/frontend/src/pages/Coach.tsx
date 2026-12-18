import { ArrowLeft } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Avatar, CareerStrip, CoachGraph } from '../components/network'
import { TeamChip } from '../components/staff'
import { Card, Empty, Kpi } from '../components/ui'
import { MOVE_LABEL, TITLE_LABEL, teamColor, useCoach, useCoachTree } from '../lib/api/coaches'
import { num, seasonLabel, signed } from '../lib/format'

export default function Coach() {
  const { id = '' } = useParams()
  const nav = useNavigate()
  const { data, isLoading, error } = useCoach(id)
  const tree = useCoachTree(id, 1)
  if (isLoading) return <Empty>Loading…</Empty>
  if (error || !data) return <Empty>No coach has this id. Search for one in Coaching Universe.</Empty>
  const c = data.coach
  const grads = data.assistants.filter((a) => a.graduated)
  const dev = data.impact.development
  const hue = teamColor(c.team_color, 'var(--t-starter)')
  const byTeam = new Map<string, typeof data.players>()
  data.players.forEach((p) => byTeam.set(p.team_id, [...(byTeam.get(p.team_id) ?? []), p]))
  const teamName = new Map(data.tenures.map((t) => [t.team_id, t.team_name]))
  return (
    <>
      <Link to="/coaches" className="mb-4 inline-flex items-center gap-1.5 text-ui text-ink-3 hover:text-ink">
        <ArrowLeft size={14} /> Coaching Universe
      </Link>

      <div className="relative mb-6 overflow-hidden card rounded-xl">
        <div className="absolute inset-y-0 left-0 w-2" style={{ background: hue }} />
        <div className="flex flex-wrap items-center gap-5 p-6 pl-8">
          <Avatar src={c.image_url} name={c.name} size={96} ring={hue} />
          <div className="min-w-0 flex-1">
            <div className="text-ui font-medium text-ink-3">
              {c.current_title_norm ? TITLE_LABEL[c.current_title_norm] : 'Coach'} · {seasonLabel(c.last_seen)}
            </div>
            <h1 className="mt-1 font-display text-hero font-semibold text-ink">{c.name}</h1>
            <div className="mt-2 text-body text-ink-2">
              {c.current_title} · <TeamChip name={c.team_name} logo={c.team_logo} color={c.team_color} to={c.current_team_id ? `/teams/${c.current_team_id}` : undefined} />
            </div>
            {c.needs_review && <div className="mt-2 text-caption text-neg-ink">Identity flagged for review (a common name, or a gap in the career).</div>}
          </div>
          {c.team_logo && <img src={c.team_logo} alt="" className="hidden h-24 w-24 opacity-90 md:block" />}
        </div>
        <div className="border-t border-line px-6 py-4 pl-8"><CareerStrip tenures={data.tenures} /></div>
      </div>

      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Head-coach seasons" value={c.head_coach_years} hint={`${c.n_schools} school${c.n_schools > 1 ? 's' : ''} since ${seasonLabel(c.first_seen)}`} />
        <Kpi label="Assistants → HC" value={grads.length} hint={`of ${data.assistants.length} staff members under them`} />
        <Kpi label="Players followed" value={data.impact.transfer_pull.length + data.impact.recruit_follow.length}
             hint={`${data.impact.transfer_pull.length} transfers · ${data.impact.recruit_follow.length} flipped recruits`} />
        <Kpi label="Development" value={dev ? signed(dev.score, 1) : '—'}
             hint={dev ? `CIS-pct change vs. D1 average · ${num(dev.n)} returning player-seasons` : 'Head coaches only'} />
      </div>

      <div className="mb-6 grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Card title="Tree" subtitle="Who they served under, and who served under them"
              action={<Link to={`/coaches?tab=trees&coach=${c.coach_id}`} className="text-ui font-semibold text-accent-ink hover:underline">Explore →</Link>}>
          {tree.data?.nodes.length ? <CoachGraph graph={tree.data} root={c.coach_id} selected={c.coach_id} height={420} labelMinHc={99}
                                                  onSelect={(x) => { if (x !== c.coach_id) nav(`/coaches/${x}`) }} />
            : <Empty>No staff links yet.</Empty>}
        </Card>
        <div className="space-y-6">
          <Card title="Served under">
            {data.served_under.length ? (
              <ul className="space-y-1.5 text-ui">
                {data.served_under.map((e) => (
                  <li key={e.head_id + e.team_id}><Link to={`/coaches/${e.head_id}`} className="font-medium text-ink hover:underline">{e.name}</Link>
                    <span className="text-ink-3"> · {e.team_name}, {e.seasons} season{e.seasons > 1 ? 's' : ''}</span></li>
                ))}
              </ul>
            ) : <Empty>No head coach above them in our data.</Empty>}
          </Card>
          <Card title="Moves">
            {data.moves.length ? (
              <ol className="relative space-y-3 border-l border-line pl-4">
                {data.moves.map((m) => (
                  <li key={m.season_year + m.kind} className="text-ui">
                    <span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full" style={{ background: m.kind === 'hire_hc' ? 'var(--accent)' : 'var(--s1)' }} />
                    <div className="font-semibold text-ink">{seasonLabel(m.season_year)} · {MOVE_LABEL[m.kind]}</div>
                    <div className="text-ink-2">{m.from_name ?? '—'} {m.from_title && `(${m.from_title})`} → {m.to_name ?? 'off D1 staffs'} {m.to_title && `(${m.to_title})`}</div>
                  </li>
                ))}
              </ol>
            ) : <Empty>Same job the whole time.</Empty>}
          </Card>
        </div>
      </div>

      <div className="mb-6 grid gap-6 xl:grid-cols-2">
        <Card title="Players who followed" subtitle="Changed schools the same offseason this coach did (on-court staff)">
          {data.impact.transfer_pull.length ? (
            <ul className="divide-y divide-line text-ui">
              {data.impact.transfer_pull.map((p) => (
                <li key={p.player_id + p.season_year} className="flex justify-between gap-3 py-1.5">
                  <Link to={`/players/${p.player_id}`} className="font-medium text-ink hover:underline">{p.name}</Link>
                  <span className="text-right text-ink-3">{p.from_team_name} → {p.to_team_name} · {seasonLabel(p.season_year)}</span>
                </li>
              ))}
              {data.impact.recruit_follow.map((p) => (
                <li key={'r' + p.player_id} className="flex justify-between gap-3 py-1.5">
                  <Link to={`/players/${p.player_id}`} className="font-medium text-ink hover:underline">{p.name}</Link>
                  <span className="text-right text-ink-3">recruit: committed to {p.committed_school} · {p.class_year}</span>
                </li>
              ))}
            </ul>
          ) : <Empty>Nobody followed them in our data.</Empty>}
        </Card>
        <Card title="Assistants on their staffs">
          {data.assistants.length ? (
            <ul className="divide-y divide-line text-ui">
              {data.assistants.map((a) => (
                <li key={a.assistant_id + a.team_id} className="flex justify-between gap-3 py-1.5">
                  <span><Link to={`/coaches/${a.assistant_id}`} className="font-medium text-ink hover:underline">{a.name}</Link>
                    {a.graduated && <span className="ml-2 rounded bg-accent-soft px-1.5 py-0.5 text-micro font-semibold text-accent-ink">now HC</span>}</span>
                  <span className="text-ink-3">{a.team_name} · {a.seasons} yr{a.seasons > 1 ? 's' : ''}</span>
                </li>
              ))}
            </ul>
          ) : <Empty>No assistants (not a head coach in our data).</Empty>}
        </Card>
      </div>

      <Card title="Players coached" subtitle="Official-roster players on teams while this coach was on staff">
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {[...byTeam.entries()].map(([tid, ps]) => (
            <div key={tid}>
              <div className="mb-1 text-caption font-semibold uppercase tracking-wider text-ink-3">{teamName.get(tid) ?? 'Team'}</div>
              <div className="flex flex-wrap gap-1">
                {ps.map((p) => <Link key={p.player_id} to={`/players/${p.player_id}`}
                                     className="rounded-md bg-surface-2 px-2 py-0.5 text-caption text-ink-2 hover:text-ink">{p.name}</Link>)}
              </div>
            </div>
          ))}
        </div>
      </Card>
    </>
  )
}
