import clsx from 'clsx'
import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Card, Empty, Kpi, PageHeader } from '../components/ui'
import { useStatus } from '../lib/api'
import { type Answers, type BallotItem, useBallot, useRate, useStaff, useStaffResults } from '../lib/api/staff'
import { num, seasonLabel } from '../lib/format'

/** The four questions. Each has its own 1-5 anchors, shown when a button is hovered or focused. */
const QUESTIONS: { key: 'rating' | 'offense' | 'defense' | 'talent'; label: string; ask: string; scale: string[] }[] = [
  { key: 'rating', label: 'Overall', ask: 'Her on-court output that season',
    scale: ['Little impact, end of bench', 'Situational rotation player', 'Solid rotation contributor', 'High-level starter', 'All-conference-level output'] },
  { key: 'offense', label: 'Offense', ask: 'Scoring, creating and spacing that season',
    scale: ['A liability on offense', 'Limited, needs others to create', 'Reliable role scorer', 'A primary option', 'Elite: a defense plans for her'] },
  { key: 'defense', label: 'Defense', ask: 'On and off the ball that season',
    scale: ['Targeted by opponents', 'Below average', 'Solid, holds her own', 'A stopper at her position', 'Elite: changes what opponents run'] },
  { key: 'talent', label: 'Talent', ask: 'How good she was, apart from the team around her',
    scale: ['Not a D1-level player', 'Low-major level', 'Mid-major starter level', 'Power-conference starter level', 'Pro-level talent'] },
]
const KNOW = [{ v: 1, label: 'Barely remember her' }, { v: 2, label: 'Know her' }, { v: 3, label: 'Know her well' }]
const rho = (v: number | null | undefined) => (v == null ? '—' : v.toFixed(2))
const MODEL: Record<string, string> = { cis_pct: 'Contextual Impact', off_impact: 'offensive impact', def_impact: 'defensive impact', tnt_pct: 'Team-Neutral Talent' }

function Avatar({ src, name }: { src: string | null; name: string }) {
  const [bad, setBad] = useState(false)
  if (!src || bad) return (
    <span aria-hidden className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-surface-2 text-caption font-medium text-ink-3">
      {name.split(' ').map((w) => w[0]).slice(0, 2).join('')}
    </span>
  )
  return <img src={src} alt="" loading="lazy" onError={() => setBad(true)}
              className="h-9 w-9 shrink-0 rounded-full object-cover outline outline-1 -outline-offset-1 outline-black/10 dark:outline-white/10" />
}

function Scale({ item, q, save }: { item: BallotItem; q: (typeof QUESTIONS)[number]; save: (set: Answers) => void }) {
  const value = item[q.key]
  return (
    <div>
      <div className="mb-1 text-caption font-medium text-ink-2" title={q.ask}>{q.label}</div>
      <div role="group" aria-label={`${q.label} for ${item.name}: ${q.ask}`} className="inline-flex gap-1">
        {q.scale.map((say, i) => (
          <button key={i} type="button" aria-pressed={value === i + 1} title={`${i + 1}: ${say}`} aria-label={`${i + 1}, ${say}`}
                  onClick={() => save({ [q.key]: value === i + 1 ? null : i + 1 })}
                  className={clsx('press h-8 w-8 rounded-md text-ui font-medium tabular',
                    value === i + 1 ? 'bg-ink text-surface' : 'border border-line bg-surface text-ink-2 hover:bg-surface-2 hover:text-ink')}>
            {i + 1}
          </button>
        ))}
      </div>
    </div>
  )
}

/** One player-season: who she was that year, then the four scores, how well the coach knows her, and a note. */
function Row({ item, coachId }: { item: BallotItem; coachId: string }) {
  const rate = useRate(coachId)
  const save = (set: Answers) => rate.mutate({ item, set })
  const [note, setNote] = useState(item.notes ?? '')
  useEffect(() => { setNote(item.notes ?? '') }, [item.notes])
  const id = `${item.player_id}-${item.season_year}-${item.team_id}`
  return (
    <li className="border-b border-line px-5 py-4 last:border-0">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <Link to={`/players/${item.player_id}`} className="text-ui font-semibold text-ink hover:underline">{item.name}</Link>
        <span className="text-caption tabular text-ink-3">
          {item.games} games · {num(item.mpg, 1)} min · {num(item.ppg, 1)} pts · {num(item.rpg, 1)} reb · {num(item.apg, 1)} ast
        </span>
      </div>
      <div className="mt-3 flex flex-wrap items-end gap-x-6 gap-y-3">
        {QUESTIONS.map((q) => <Scale key={q.key} item={item} q={q} save={save} />)}
        <label className="flex flex-col gap-1">
          <span className="text-caption font-medium text-ink-2">How well you know her</span>
          <select value={item.confidence ?? ''} onChange={(e) => save({ confidence: e.target.value ? Number(e.target.value) : null })}
                  className="h-8 rounded-md border border-line bg-surface px-2 text-ui text-ink">
            <option value="">Not set</option>
            {KNOW.map((k) => <option key={k.v} value={k.v}>{k.label}</option>)}
          </select>
        </label>
      </div>
      <label htmlFor={`note-${id}`} className="mt-3 block text-caption font-medium text-ink-2">Note (optional)</label>
      <input id={`note-${id}`} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} name="note" autoComplete="off"
             onBlur={() => { if (note.trim() !== (item.notes ?? '')) save({ notes: note.trim() || null }) }}
             onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }}
             placeholder="Played through a knee injury after January"
             className="mt-1 h-8 w-full max-w-[640px] rounded-md border border-line bg-surface px-2.5 text-ui text-ink placeholder:text-ink-3" />
      {rate.isError && <div role="alert" className="mt-2 text-caption text-neg-ink">{(rate.error as Error).message}</div>}
    </li>
  )
}

function Results() {
  const { data } = useStaffResults()
  if (!data || !data.n_ratings) return null
  return (
    <Card title="Staff ratings against the model" className="mt-6"
          subtitle="Rank agreement between what the staff saw and what the model says. 1.00 is the same order; 0 is no relationship. Each coach is put on a common scale first, so a tough grader counts the same as a generous one.">
      <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Ratings entered" value={num(data.n_ratings)} hint={`${num(data.n_items)} player-seasons`} />
        <Kpi label="Agreement with output" value={rho(data.vs_output)} hint="Staff consensus vs Contextual Impact" />
        <Kpi label="Agreement with talent" value={rho(data.vs_talent)} hint="Staff consensus vs Team-Neutral Talent" />
        <Kpi label="Rated by 2+ coaches" value={num(data.n_shared ?? 0)} hint={data.shared_spread != null ? `They differ by ${data.shared_spread} points on average` : 'No shared player-seasons yet'} />
      </div>
      {data.by_score && (
        <div className="mb-6">
          <h3 className="mb-2 text-ui font-semibold text-ink">Each question against the model number it should track</h3>
          <ul className="grid gap-x-6 gap-y-1 text-ui sm:grid-cols-2">
            {QUESTIONS.map((q) => {
              const b = data.by_score![q.key]
              return (
                <li key={q.key} className="flex items-baseline justify-between gap-3 border-b border-line py-1.5">
                  <span className="text-ink">{q.label} <span className="text-ink-3">vs {MODEL[b.model] ?? b.model}</span></span>
                  <span className="shrink-0 tabular text-ink-2">{b.n ? `${rho(b.vs_model)} · ${b.n} rated` : 'None rated yet'}</span>
                </li>
              )
            })}
          </ul>
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="scroll-x" tabIndex={0} role="region" aria-label="Agreement by coach, scrolls sideways">
          <table className="w-full min-w-[420px] text-ui">
            <thead><tr className="border-b border-line text-start text-caption font-medium text-ink-3">
              <th className="py-2 pe-3 text-start font-medium">Coach</th><th className="px-3 py-2 text-end font-medium">Rated</th>
              <th className="px-3 py-2 text-end font-medium">Average</th><th className="px-3 py-2 text-end font-medium">vs output</th>
              <th className="py-2 ps-3 text-end font-medium">vs talent</th></tr></thead>
            <tbody>{data.raters.map((r) => (
              <tr key={r.coach_id} className="border-b border-line last:border-0">
                <td className="py-2 pe-3 text-ink">{r.name}</td><td className="px-3 py-2 text-end text-ink-2">{r.n}</td>
                <td className="px-3 py-2 text-end text-ink-2">{r.mean.toFixed(1)}</td>
                <td className="px-3 py-2 text-end text-ink-2">{rho(r.vs_output)}</td><td className="py-2 ps-3 text-end text-ink-2">{rho(r.vs_talent)}</td>
              </tr>))}</tbody>
          </table>
          <p className="mt-2 text-caption text-ink-3">A coach’s own agreement appears once she has rated 8 player-seasons.</p>
        </div>
        <div>
          <h3 className="mb-2 text-ui font-semibold text-ink">Where the staff and the model disagree most</h3>
          <ul className="divide-y divide-line text-ui">
            {data.disagreements.filter((d) => Math.abs(d.gap) >= 1).map((d) => (
              <li key={`${d.player_id}${d.season_year}`} className="flex items-baseline justify-between gap-3 py-2">
                <span className="min-w-0">
                  <Link to={`/players/${d.player_id}`} className="font-medium text-ink hover:underline">{d.name}</Link>
                  <span className="text-ink-3"> · {d.team_name} {seasonLabel(d.season_year)}</span>
                </span>
                <span className="shrink-0 text-caption text-ink-2">
                  Staff {d.staff.toFixed(1)} of 5 · model {d.model_pct ?? '—'} pct · {d.gap > 0 ? 'staff higher' : 'model higher'}
                </span>
              </li>
            ))}
          </ul>
          {!data.disagreements.some((d) => Math.abs(d.gap) >= 1) && <p className="text-ui text-ink-3">No player-season is a full point apart yet.</p>}
        </div>
      </div>
    </Card>
  )
}

export default function StaffRatings() {
  const { data: status } = useStatus()
  const { data: staff = [], isLoading, isError } = useStaff()
  const [sp, setSp] = useSearchParams()
  const coachId = sp.get('coach') ?? undefined
  const coach = staff.find((c) => c.coach_id === coachId)
  const { data: ballot, isLoading: loadingBallot } = useBallot(coach?.coach_id)
  const [only, setOnly] = useState(false)
  useEffect(() => { setOnly(false) }, [coachId])
  const groups = useMemo(() => {
    const out: { key: string; team: string; season: number; title: string; items: BallotItem[] }[] = []
    for (const i of ballot?.items ?? []) {
      if (only && QUESTIONS.every((q) => i[q.key] != null)) continue
      const key = `${i.team_id}-${i.season_year}`
      let g = out.find((x) => x.key === key)
      if (!g) { g = { key, team: i.team_name, season: i.season_year, title: i.her_title, items: [] }; out.push(g) }
      g.items.push(i)
    }
    return out
  }, [ballot, only])
  const home = status?.home_team?.short_name ?? 'the program'

  return (
    <>
      <PageHeader eyebrow={`${status?.home_team?.name ?? 'Staff'} · calibration`} title="Staff ratings" />
      <p className="-mt-3 mb-6 max-w-[70ch] text-body text-ink-2">
        Each coach rates the players she has coached, at {home} and at every school before it. Pick your name, then score each
        player’s season on four things: overall output, offense, defense, and talent apart from her team. The list shows box-score
        numbers only, never the model’s view, so the ratings stay your own.
      </p>

      <div className="grid gap-6 lg:grid-cols-[280px_minmax(0,1fr)]">
        <Card title="Who is rating?" className="self-start">
          {isLoading ? <Empty>Loading…</Empty> : isError ? <Empty>Unable to load the staff list. Check that WBB Scout is still running, then reload this page.</Empty> : !staff.length ? <Empty>No staff on record for this season. Load official rosters and coaches first.</Empty> : (
            <ul className="-mx-2 grid gap-0.5">
              {staff.map((c) => (
                <li key={c.coach_id}>
                  <button type="button" aria-pressed={c.coach_id === coachId} onClick={() => setSp({ coach: c.coach_id }, { replace: true })}
                          className={clsx('flex w-full items-center gap-3 rounded-lg px-2 py-2 text-start transition-colors',
                            c.coach_id === coachId ? 'bg-surface-2' : 'hover:bg-surface-2')}>
                    <Avatar src={c.image_url} name={c.name} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-ui font-medium text-ink">{c.name}</span>
                      <span className="block truncate text-caption text-ink-3" title={c.title ?? ''}>
                        {c.rated} of {c.ballot} rated · {c.schools} school{c.schools === 1 ? '' : 's'}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <div className="min-w-0">
          {!coach ? (
            <Card><Empty>Pick your name to see the players you have coached.</Empty></Card>
          ) : (
            <Card title={`${coach.name}: ${coach.ballot} player-seasons`} className="overflow-hidden"
                  subtitle={<>Four scores from 1 to 5 for the season shown. Hover a number to see what it means. Answer what you can and skip the rest; click a score again to clear it. Everything saves as you go.</>}
                  action={<label className="flex items-center gap-2 text-caption text-ink-2">
                    <input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} className="accent-[var(--accent)]" />
                    Show unfinished only
                  </label>}>
              {loadingBallot ? <Empty>Loading…</Empty> : !groups.length ? (
                <Empty>{only ? 'Every player-season has all four scores. Untick “Show unfinished only” to review them.' : 'No player-seasons with enough minutes at the schools on record for this coach.'}</Empty>
              ) : (
                <div className="-mx-5 -mb-5 border-t border-line">
                  {groups.map((g) => (
                    <section key={g.key} aria-label={`${g.team} ${seasonLabel(g.season)}`}>
                      <h3 className="border-b border-line bg-surface-2 px-5 py-2 text-ui font-semibold text-ink">
                        {g.team} <span className="font-normal text-ink-3">· {seasonLabel(g.season)}</span>
                      </h3>
                      <ul>{g.items.map((i) => <Row key={`${i.player_id}${i.season_year}${i.team_id}`} item={i} coachId={coach.coach_id} />)}</ul>
                    </section>
                  ))}
                </div>
              )}
            </Card>
          )}
          <Results />
        </div>
      </div>
    </>
  )
}
