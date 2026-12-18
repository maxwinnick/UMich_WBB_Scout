import { Link } from 'react-router-dom'
import { type IntlClubLine, type IntlLine, type IntlPlayer, type IntlProfile, useIntlPlayer } from '../lib/api/intl'
import { height, num, pct } from '../lib/format'
import { Card, Empty, Kpi, TierBadge } from './ui'

/** 0–100 track with the 80% range shaded and the projection marked; optional actual result as a ring. */
export function RangeBar({ value, lo, hi, actual }: { value: number | null; lo: number | null; hi: number | null; actual?: number | null }) {
  if (value == null) return <span className="text-ink-3">—</span>
  return (
    <div className="relative h-3 w-full min-w-[120px] rounded-full bg-surface-2" title={`${num(lo)}–${num(hi)}`}>
      {lo != null && hi != null && (
        <div className="absolute top-0 h-3 rounded-full bg-[var(--s1)] opacity-25" style={{ left: `${lo}%`, width: `${Math.max(hi - lo, 1)}%` }} />
      )}
      <div className="absolute top-[-2px] h-4 w-1 -translate-x-1/2 rounded bg-[var(--s1)]" style={{ left: `${value}%` }} />
      {actual != null && (
        <div className="absolute top-[-2px] h-4 w-4 -translate-x-1/2 rounded-full border-2 border-ink bg-surface" style={{ left: `${actual}%` }} />
      )}
    </div>
  )
}

const statLine = (p: IntlPlayer) =>
  `${num(p.pts40, 1)} pts · ${num(p.reb40, 1)} reb · ${num(p.ast40, 1)} ast per 40 · ${pct(p.ts)} TS`

function D1Result({ p }: { p: IntlPlayer }) {
  if (!p.d1_player_id) return <span className="text-ink-3">Not in D1</span>
  if (!p.d1_first_team) return <span className="text-ink-3">D1 before 2020</span>
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2">
      <Link to={`/players/${p.d1_player_id}`} className="text-ink hover:text-accent-ink">{p.d1_first_team ?? 'D1'}</Link>
      <span className="text-ink-3">fr. {num(p.fresh_pct)} · career {num(p.outcome_pct)}</span>
      {p.outcome_tier && <TierBadge tier={p.outcome_tier} />}
    </span>
  )
}

export function IntlProjectionCard({ profile, title }: { profile: IntlProfile; title?: string }) {
  const p = profile.player
  const youth = profile.lines.filter((l) => /^U\d\d$/.test(l.age_tier))
  return (
    <Card info="intl_projection" title={title ?? `${p.name} · projected D1 impact`}
          subtitle={`${p.country ?? '—'} · ${p.best_comp} ${p.last_fiba_year} · est. ${p.position}${p.height_in ? ` · ${height(p.height_in)}` : ''}${p.birth_year_est ? ` · born ${p.birth_year_est}+` : ''}`}>
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="space-y-4">
          {[
            ['Freshman-year impact pct', p.proj_fresh, p.proj_fresh_lo, p.proj_fresh_hi, p.fresh_pct],
            ['Career outcome pct', p.proj_outcome, p.proj_outcome_lo, p.proj_outcome_hi, p.outcome_pct],
          ].map(([label, v, lo, hi, act]) => (
            <div key={label as string}>
              <div className="mb-1.5 flex items-baseline justify-between text-caption">
                <span className="font-medium uppercase tracking-wider text-ink-3">{label}</span>
                <span className="tabular text-ink-2">
                  <b className="font-display text-h3 text-ink">{num(v as number | null)}</b> ({num(lo as number | null)}–{num(hi as number | null)})
                  {act != null && <> · actual <b className="text-ink">{num(act as number)}</b></>}
                </span>
              </div>
              <RangeBar value={v as number | null} lo={lo as number | null} hi={hi as number | null} actual={act as number | null} />
            </div>
          ))}
          <p className="text-caption text-ink-3">
            {statLine(p)} across {Math.round(p.youth_minutes)} FIBA youth minutes before college.
            {p.status === 'D1' && !p.in_training && ' Not in the training set (entered D1 before 2020 or no FIBA minutes before college).'}
            {p.status === 'D1' && p.in_training && ' Back-test: she was in the training data, so this is an in-sample fit.'}
          </p>
        </div>
        <div>
          <div className="mb-2 text-caption font-medium text-ink-3">Most similar past players → what happened in D1</div>
          {profile.similar.length ? (
            <ul className="divide-y divide-line text-ui">
              {profile.similar.map((s) => (
                <li key={s.career_id} className="py-2">
                  <div className="flex justify-between gap-3">
                    <span className="font-medium text-ink">{s.name} <span className="font-normal text-ink-3">{s.country} · {s.best_comp} {s.last_fiba_year}</span></span>
                  </div>
                  <div className="mt-0.5 flex flex-wrap justify-between gap-x-3 text-caption text-ink-2">
                    <span>{num(s.pts40, 1)} / {num(s.reb40, 1)} / {num(s.ast40, 1)} per 40</span>
                    <D1Result p={s} />
                  </div>
                </li>
              ))}
            </ul>
          ) : <Empty>No comparable past players</Empty>}
        </div>
      </div>
      {youth.length > 0 && (
        <div className="-mx-5 -mb-5 mt-5 scroll-x border-t border-line" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
          <table className="w-full min-w-[640px] text-caption">
            <thead>
              <tr className="bg-surface-2 text-left text-caption font-medium text-ink-3">
                {['Year', 'Competition', 'Team', 'G', 'Min', 'Pts/40', 'Reb', 'Ast', 'TS'].map((h, i) =>
                  <th key={h} className={`px-3 py-2 ${i >= 3 ? 'text-right' : ''} ${i === 0 ? 'pl-5' : ''}`}>{h}</th>)}
              </tr>
            </thead>
            <tbody className="tabular">
              {youth.map((l, i) => (
                <tr key={i} className={`border-t border-line ${p.d1_first_year && l.season_year >= p.d1_first_year ? 'opacity-45' : ''}`}
                    title={p.d1_first_year && l.season_year >= p.d1_first_year ? 'After her first D1 season: not used in the projection' : undefined}>
                  <td className="py-2 pl-5 pr-3 text-ink">{l.season_year}</td>
                  <td className="px-3 py-2 text-ink-2">{l.comp}</td>
                  <td className="px-3 py-2 text-ink-3">{l.team_name}</td>
                  <td className="px-3 py-2 text-right text-ink-2">{l.games}</td>
                  <td className="px-3 py-2 text-right text-ink-2">{Math.round(l.minutes)}</td>
                  <td className="px-3 py-2 text-right text-ink">{num(l.pts40, 1)}</td>
                  <td className="px-3 py-2 text-right text-ink-2">{l.rebounds}</td>
                  <td className="px-3 py-2 text-right text-ink-2">{l.assists}</td>
                  <td className="px-3 py-2 text-right text-ink-2">{pct(l.ts)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

/** Player-page section for a D1 player with FIBA data: the youth projection card (when she has youth minutes) and
 *  every national-team line, youth and senior. */
export function IntlPlayerSection({ id }: { id: string }) {
  const { data } = useIntlPlayer(id)
  if (!data) return null
  const national: LogRow[] = [...data.lines].sort((a, b) => b.season_year - a.season_year)
    .map((l) => ({ ...l, when: String(l.season_year), what: l.comp, team: l.team_name }))
  return (
    <>
      {data.player.youth_minutes > 0 && <div className="mb-6"><IntlProjectionCard profile={data} title="FIBA youth → D1 projection" /></div>}
      {national.length > 0 && (
        <Card title="National team" subtitle="Every FIBA line Synergy has for her, per game, youth and senior" className="mb-6 overflow-hidden">
          <LogTable rows={national} />
        </Card>
      )}
    </>
  )
}

const shot = (m: number | null | undefined, a: number | null | undefined) => (a ? `${m ?? 0}/${a}` : '—')
const per = (total: number | null | undefined, games: number | null | undefined) => (games ? num((total ?? 0) / games, 1) : '—')
const STATUS_LABEL: Record<IntlPlayer['status'], string> = {
  Prospect: 'Prospect · not in D1', D1: 'Reached D1', Other: 'Not in D1', Senior: 'Senior national team',
}
const POSITION = { G: 'guard', W: 'wing', F: 'forward / big' }

type LogRow = (IntlLine | IntlClubLine) & { when: string; what: string; team: string | null }

/** Season lines as per-game numbers: national team (any age group) or club. */
function LogTable({ rows }: { rows: LogRow[] }) {
  return (
    <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
      <table className="w-full min-w-[820px] text-ui">
        <thead>
          <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
            {['Season', 'Competition', 'Team', 'G', 'Min', 'Pts', 'Reb', 'Ast', 'Stl', 'Blk', 'FG', '3P', 'FT', 'TS'].map((h, i) =>
              <th key={h} className={`px-3 py-2.5 ${i >= 3 ? 'text-right' : ''} ${i === 0 ? 'pl-5' : ''}`}>{h}</th>)}
          </tr>
        </thead>
        <tbody className="tabular">
          {rows.map((l, i) => (
            <tr key={i} className="border-b border-line last:border-0">
              <td className="py-2.5 pl-5 pr-3 font-semibold text-ink">{l.when}</td>
              <td className="px-3 py-2.5 text-ink-2">{l.what}</td>
              <td className="px-3 py-2.5 text-ink-3">{l.team ?? '—'}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{l.games}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{per(l.minutes, l.games)}</td>
              <td className="px-3 py-2.5 text-right font-semibold text-ink">{per(l.points, l.games)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{per(l.rebounds, l.games)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{per(l.assists, l.games)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{per(l.steals, l.games)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{per(l.blocks, l.games)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{shot(l.fgm, l.fga)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{shot(l.fg3m, l.fg3a)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{shot(l.ftm, l.fta)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{pct(l.ts)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Landing page for a FIBA player with no D1 seasons: who she is, the projection, every national-team and club line. */
export function IntlPlayerPage({ profile, recruit }: { profile: IntlProfile; recruit?: { classYear: number | null; rank: number | null } }) {
  const p = profile.player
  const national: LogRow[] = [...profile.lines].sort((a, b) => b.season_year - a.season_year)
    .map((l) => ({ ...l, when: String(l.season_year), what: l.comp, team: l.team_name }))
  const club: LogRow[] = [...(profile.club ?? [])].sort((a, b) => (b.season_year ?? 0) - (a.season_year ?? 0))
    .map((l) => ({ ...l, when: l.season_name, what: 'Club season', team: l.team_name }))
  const latestClub = club[0]
  const projected = p.youth_minutes > 0
  const games = national.reduce((n, l) => n + (l.games ?? 0), 0)
  const bits = [p.country, p.position ? `est. ${POSITION[p.position]}` : null,
    p.height_in ? height(p.height_in) : null, p.birth_year_est ? `born ${p.birth_year_est} or later` : null].filter(Boolean)
  return (
    <>
      <div className="mb-6 card rounded-xl p-6">
        <div className="text-ui font-medium text-ink-3">
          {p.country === 'USA' ? 'USA Basketball' : 'International'} · {STATUS_LABEL[p.status]}{latestClub?.team ? ` · ${latestClub.team}` : ''}
        </div>
        <h1 className="mt-1 font-display text-hero font-semibold text-ink">{p.name}</h1>
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-ui text-ink-2">
          {bits.map((b) => <span key={b}>{b}</span>)}
          {recruit?.classYear != null && <span>Class of {recruit.classYear}</span>}
          {recruit?.rank != null && <span>ESPN #{recruit.rank} (matched by name)</span>}
          <span>Latest {projected ? 'youth ' : ''}event: {p.best_comp} {p.last_fiba_year}</span>
        </div>
      </div>

      {projected ? (
        <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Kpi info="intl_projection" label="Proj. freshman pct" value={num(p.proj_fresh)}
               hint={p.proj_fresh != null ? `80% range ${num(p.proj_fresh_lo)}–${num(p.proj_fresh_hi)}` : 'Too few youth minutes to project'} />
          <Kpi label="Proj. career pct" value={num(p.proj_outcome)}
               hint={p.proj_outcome != null ? `80% range ${num(p.proj_outcome_lo)}–${num(p.proj_outcome_hi)}` : '—'} />
          <Kpi label="FIBA youth, per 40" value={`${num(p.pts40, 1)} pts`} hint={`${num(p.reb40, 1)} reb · ${num(p.ast40, 1)} ast · ${pct(p.ts)} TS`} />
          <Kpi label="Youth minutes" value={num(p.youth_minutes)} hint={`${national.length} national-team lines · ${club.length} club seasons`} />
        </div>
      ) : (
        <>
          <div className="mb-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Kpi label="National-team games" value={num(games)} hint={`${national.length} event${national.length === 1 ? '' : 's'} on record`} />
            <Kpi label="Latest event" value={String(p.last_fiba_year)} hint={p.best_comp} />
            <Kpi label="Club seasons" value={num(club.length)} hint={latestClub?.team ?? (p.other_leagues ? `Other leagues: ${p.other_leagues}` : 'None on record')} />
            <Kpi label="D1" value={p.d1_first_team ? 'Yes' : 'No'} hint={p.d1_first_team ?? 'No college seasons on record'} />
          </div>
          <p className="mb-6 text-caption text-ink-3">
            No D1 projection: the model needs at least 40 minutes in a FIBA youth event before college, and she has none on record.
          </p>
        </>
      )}

      {projected && <div className="mb-6"><IntlProjectionCard profile={profile} title="FIBA youth → D1 projection" /></div>}

      <Card title="National team" subtitle="Every FIBA line Synergy has for her, per game, youth and senior" className="mb-6 overflow-hidden">
        {national.length ? <LogTable rows={national} /> : <Empty>No national-team lines loaded</Empty>}
      </Card>

      {(club.length > 0 || (p.other_leagues ?? '').split(',').includes('IW')) && (
        <Card title="Club" subtitle="Seasons outside the US, per game, from the games Synergy has logged" className="mb-6 overflow-hidden">
          {club.length ? <LogTable rows={club} /> : <Empty>She has a club career outside the US on record, but no club lines are loaded</Empty>}
        </Card>
      )}
    </>
  )
}
