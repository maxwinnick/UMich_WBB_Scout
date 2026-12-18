import { type PathLevel, type PathLine, type PathProfile, usePathways } from '../lib/api/pathways'
import { num, pct, role } from '../lib/format'
import { Card, Empty, Kpi } from './ui'

const per = (total: number | null | undefined, games: number | null | undefined) => (games ? num((total ?? 0) / games, 1) : '—')
const shot = (m: number | null | undefined, a: number | null | undefined) => (a ? `${m ?? 0}/${a}` : '—')
const GROUPS: { level: PathLevel; title: string; subtitle: string }[] = [
  { level: 'pro', title: 'WNBA', subtitle: 'Per game, from the games Synergy has logged' },
  { level: 'club', title: 'Club, outside the US', subtitle: 'Per game by season · leagues such as LFB, Liga Femenina and EuroLeague Women' },
  { level: 'college', title: 'College', subtitle: 'Per game · seasons the main D1 pages do not cover: other divisions, and D1 before 2019-20' },
  { level: 'juco', title: 'Junior college', subtitle: 'Per game by season, with role and Synergy’s own projection where it has one' },
  { level: 'grassroots', title: 'Grassroots circuits', subtitle: 'Per game by summer · Synergy · role and Synergy’s own projection where it has one' },
  { level: 'high_school', title: 'High school', subtitle: 'Per game · only the games Synergy has logged, usually showcase and national events' },
]
const COMP_LABEL: Record<string, string> = {
  TopWNBARoleModels: 'WNBA role models', TopNBARoleModels: 'NBA role models', TopLeagueComps: 'Closest in her league',
  TopDomesticLeagueComps: 'Closest in her domestic league', TopConferenceComps: 'Closest in her division',
  TopDivisionComps: 'Closest in her division', TopTransferComps: 'Closest transfers', TopDraftComps: 'Draft comps',
}

function Lines({ rows }: { rows: PathLine[] }) {
  return (
    <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
      <table className="w-full min-w-[980px] text-ui">
        <thead>
          <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
            {['Season', 'League', 'Team', 'G', 'Min', 'Pts', 'Reb', 'Ast', 'Stl', 'Blk', 'FG', '3P', 'FT', 'TS', 'PPP', 'Role', 'Syn. proj'].map((h, i) =>
              <th key={h} className={`px-3 py-2.5 ${i >= 3 && i <= 14 ? 'text-right' : ''} ${i === 0 ? 'pl-5' : ''} ${i === 16 ? 'text-right' : ''}`}>{h}</th>)}
          </tr>
        </thead>
        <tbody className="tabular">
          {rows.map((l, i) => (
            <tr key={i} className="border-b border-line last:border-0">
              <td className="py-2.5 pl-5 pr-3 font-semibold text-ink">{l.season_name}</td>
              <td className="px-3 py-2.5 text-ink-2">{l.level === 'college' ? l.tier ?? 'College' : l.league_name}</td>
              <td className="px-3 py-2.5 text-ink-3">{l.team_name ?? '—'}{l.division && !(l.team_name ?? '').includes(l.division) && l.division !== l.league_name ? ` · ${l.division}` : ''}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{l.games}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{l.minutes ? per(l.minutes, l.games) : '—'}</td>
              <td className="px-3 py-2.5 text-right font-semibold text-ink">{per(l.points, l.games)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{per(l.rebounds, l.games)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{per(l.assists, l.games)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{per(l.steals, l.games)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{per(l.blocks, l.games)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{shot(l.fgm, l.fga)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{shot(l.fg3m, l.fg3a)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{shot(l.ftm, l.fta)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{pct(l.ts)}</td>
              <td className="px-3 py-2.5 text-right text-ink-2">{num(l.ppp, 2)}</td>
              <td className="px-3 py-2.5 text-ink-2">{l.offensive_role ? role(l.offensive_role) : '—'}</td>
              <td className="px-3 py-2.5 text-right text-ink-3" title="Synergy's projected points per game and points per possession for this season">
                {l.proj_points != null ? `${num(l.proj_points, 1)} · ${num(l.proj_ppp, 2)}` : '—'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Comps({ profile }: { profile: PathProfile }) {
  const cats = [...new Set(profile.comps.map((c) => c.category))].filter((c) => c !== 'TopNBARoleModels').slice(0, 3)
  if (!cats.length) return null
  return (
    <Card title={`Synergy comps, ${profile.play_types_of}`} subtitle="Players with the most similar statistical profile that season · score out of 100" className="mb-6">
      <div className="grid gap-6 md:grid-cols-3">
        {cats.map((cat) => (
          <div key={cat}>
            <h3 className="mb-1.5 text-caption font-medium text-ink-3">{COMP_LABEL[cat] ?? cat}</h3>
            <ol className="grid gap-1 text-ui">
              {profile.comps.filter((c) => c.category === cat).map((c) => (
                <li key={`${cat}${c.rank}`} className="flex items-baseline justify-between gap-3">
                  <span className="min-w-0 truncate text-ink" title={`${c.comp_name} · ${c.comp_league ?? ''} ${c.comp_season ?? ''}`}>
                    {c.comp_name} <span className="text-ink-3">{c.comp_season}</span>
                  </span>
                  <span className="shrink-0 tabular text-ink-2">{num(c.score)}</span>
                </li>
              ))}
            </ol>
          </div>
        ))}
      </div>
    </Card>
  )
}

/** `hide`: levels shown elsewhere on the page. `skipD1Log`: leave out D1 seasons the page already shows in full. */
function Groups({ profile, hide = [], skipD1Log = false }: { profile: PathProfile; hide?: PathLevel[]; skipD1Log?: boolean }) {
  return (
    <>
      {GROUPS.filter((g) => !hide.includes(g.level)).map((g) => {
        const rows = profile.lines.filter((l) => l.level === g.level && !(skipD1Log && l.in_d1_log))
        return rows.length ? (
          <Card key={g.level} title={g.title} subtitle={g.subtitle} className="mb-6 overflow-hidden"><Lines rows={rows} /></Card>
        ) : null
      })}
    </>
  )
}

function PlayTypes({ profile }: { profile: PathProfile }) {
  return (
    <Card title={`Play types, ${profile.play_types_of}`} subtitle="Share of her offensive possessions and points per possession" className="mb-6 overflow-hidden">
      {profile.play_types.length ? (
        <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
          <table className="w-full min-w-[520px] text-ui">
            <thead>
              <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                {['Play type', '% of poss', 'Poss', 'PPP', 'FG'].map((h, i) =>
                  <th key={h} className={`px-3 py-2.5 ${i ? 'text-right' : 'pl-5'}`}>{h}</th>)}
              </tr>
            </thead>
            <tbody className="tabular">
              {profile.play_types.map((t) => (
                <tr key={t.play_type} className="border-b border-line last:border-0">
                  <td className="py-2.5 pl-5 pr-3 font-medium text-ink">{role(t.play_type)}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{t.time_pct != null ? `${num(t.time_pct, 1)}%` : '—'}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{t.possessions}</td>
                  <td className="px-3 py-2.5 text-right font-semibold text-ink">{num(t.ppp, 2)}</td>
                  <td className="px-3 py-2.5 text-right text-ink-2">{shot(t.fgm, t.fga)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <Empty>No play-type data for that season</Empty>}
    </Card>
  )
}

/** Player-page section: her circuit, high-school and WNBA lines (renders nothing when she has none). */
export function PathwaysSection({ id, playTypes = false, hide }: { id: string; playTypes?: boolean; hide?: PathLevel[] }) {
  const { data } = usePathways(id)
  if (!data?.lines.length) return null
  return <><Groups profile={data} hide={hide} skipD1Log />{playTypes && <><Comps profile={data} /><PlayTypes profile={data} /></>}</>
}

/** Landing page for a player whose only data is here: a high-school prospect, or a WNBA player with no D1 seasons loaded. */
export function PathwayPlayerPage({ profile }: { profile: PathProfile }) {
  const p = profile.player
  const latest = profile.headline ?? profile.lines[0]
  const cls = p.recruit_class_year ?? p.est_class_year
  const top = ['pro', 'club', 'college', 'juco', 'grassroots', 'high_school'].find((l) => p.levels.split(',').includes(l))
  const kind = { pro: 'WNBA', club: 'Professional, outside the US', college: latest?.tier ?? 'College', juco: 'Junior college',
    grassroots: 'Prospect', high_school: 'Prospect' }[top ?? 'grassroots']
  const prospect = top === 'grassroots' || top === 'high_school'
  return (
    <>
      <div className="mb-6 card rounded-xl p-6">
        <div className="text-ui font-medium text-ink-3">
          {kind} · no D1 seasons since 2019-20{p.last_team ? ` · ${p.last_team}` : ''}
        </div>
        <h1 className="mt-1 font-display text-hero font-semibold text-ink">{p.name}</h1>
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-ui text-ink-2">
          {prospect && cls != null && <span>Class of {cls}{p.recruit_class_year == null ? ' (from her age group)' : ''}</span>}
          {p.recruit_rank != null && <span>ESPN #{p.recruit_rank} (matched by name)</span>}
          <span>Latest: {p.last_league} {p.last_year}</span>
        </div>
      </div>

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label={latest ? `${latest.league_name} ${latest.season_name}` : 'Latest season'} value={latest ? `${per(latest.points, latest.games)} pts` : '—'}
             hint={latest ? `${per(latest.rebounds, latest.games)} reb · ${per(latest.assists, latest.games)} ast · ${latest.games} games` : undefined} />
        <Kpi info="ppp" label="Points per possession" value={num(latest?.ppp, 2)} hint={latest ? `${pct(latest.ts)} true shooting` : undefined} />
        <Kpi label="Role" value={<span className="text-h3">{latest?.offensive_role ? role(latest.offensive_role) : '—'}</span>} hint="Synergy offensive role, same season" />
        <Kpi label="Seasons on record" value={num(p.seasons)} hint={`${num(p.games)} games logged`} />
      </div>

      <Groups profile={profile} />
      <Comps profile={profile} />

      <PlayTypes profile={profile} />
    </>
  )
}
