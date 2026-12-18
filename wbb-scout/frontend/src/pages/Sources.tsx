import { CheckCircle2, CircleDashed, XCircle } from 'lucide-react'
import { Card, PageHeader } from '../components/ui'
import { useStatus } from '../lib/api'

type State = 'ok' | 'todo' | 'blocked'

const SOURCES: { name: string; what: string; how: string; state: (c: Record<string, number>, syn: boolean) => State; cmd?: string }[] = [
  {
    name: 'Synergy External API', what: 'College outcomes: box score, impact, wins added, Synergy roles, play types, team-adjusted context, transfer statuses, comps',
    how: 'OAuth2 client credentials (.env)', state: (c, syn) => (c.syn_player_seasons && syn ? 'ok' : 'todo'),
    cmd: 'wbb synergy-check && wbb ingest-synergy --league <id> --from-year 2020',
  },
  {
    name: 'ESPN recruiting (core API)', what: 'HS classes 2019–2027: rank (≤2022) or grade-derived rank, position, height, hometown, high school, commitment, scouting text',
    how: 'Unauthenticated JSON · sports.core.api.espn.com', state: (c) => (c.recruits ? 'ok' : 'todo'), cmd: 'wbb ingest-espn --years 2019-2026',
  },
  {
    name: 'ESPN / wehoop box scores', what: 'Team per athlete-season, used to derive every transfer that actually played',
    how: 'sportsdataverse parquet releases', state: (c) => (c.espn_athlete_seasons ? 'ok' : 'todo'), cmd: 'wbb ingest-transfers --years 2020-2026',
  },
  {
    name: 'Portal rankings (manual)', what: 'The IX / Hoops HQ / Just Women’s Sports portal top-N lists',
    how: 'data/manual/portal_rankings.csv', state: () => 'todo',
  },
  { name: 'On3 / 247Sports', what: 'WBB recruiting composite + portal pages', how: 'Cloudflare WAF blocks scripted access', state: () => 'blocked' },
  { name: 'Her Hoop Stats', what: 'Advanced stats', how: 'robots.txt disallows crawling; ask for a data partnership', state: () => 'blocked' },
]

const ICON = { ok: <CheckCircle2 size={18} className="text-pos-ink" />, todo: <CircleDashed size={18} className="text-ink-3" />, blocked: <XCircle size={18} className="text-neg-ink" /> }
const LABEL = { ok: 'Ingested', todo: 'Not ingested', blocked: 'Blocked' }

const CAP_ICON = { ready: ICON.ok, partial: <CircleDashed size={18} className="text-accent-ink" />, missing: ICON.todo }
const CAP_LABEL = { ready: 'Built', partial: 'Partly built: a setup run stopped midway', missing: 'Not built' }

export default function Sources() {
  const { data } = useStatus()
  const c = data?.counts ?? {}
  return (
    <>
      <PageHeader eyebrow="Pipeline" title="Data Sources" />
      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-5">
        {Object.entries(c).map(([k, v]) => (
          <div key={k} className="card rounded-xl px-4 py-3">
            <div className="text-caption font-medium text-ink-3">{k.replace(/_/g, ' ')}</div>
            <div className="font-display text-h2 font-semibold tabular text-ink">{v.toLocaleString()}</div>
          </div>
        ))}
      </div>
      {data?.capabilities && (
        <Card title="What this install can do" className="mb-6">
          <ul className="divide-y divide-[var(--border)]">
            {data.capabilities.map((c) => (
              <li key={c.name} className="flex flex-col gap-2 py-4 first:pt-0 last:pb-0 md:flex-row md:items-start md:gap-4">
                <div className="flex w-56 shrink-0 items-center gap-2">{CAP_ICON[c.state]}<span className="font-semibold text-ink">{c.label}</span></div>
                <div className="min-w-0 flex-1 text-ui">
                  <div className="text-ink-2">{c.what}</div>
                  <div className="mt-0.5 text-ink-3">{CAP_LABEL[c.state]} · feeds {c.pages.join(', ')}</div>
                  {c.state !== 'ready' && <code className="mt-2 inline-block rounded-md bg-surface-2 px-2 py-1 font-mono text-caption text-ink-2">{c.command}</code>}
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <Card title="Connectors">
        <ul className="divide-y divide-[var(--border)]">
          {SOURCES.map((s) => {
            const st = s.state(c, !!data?.synergy_configured)
            return (
              <li key={s.name} className="flex flex-col gap-2 py-4 first:pt-0 last:pb-0 md:flex-row md:items-start md:gap-4">
                <div className="flex w-56 shrink-0 items-center gap-2">{ICON[st]}<span className="font-semibold text-ink">{s.name}</span></div>
                <div className="min-w-0 flex-1 text-ui">
                  <div className="text-ink-2">{s.what}</div>
                  <div className="mt-0.5 text-ink-3">{s.how} · {LABEL[st]}</div>
                  {s.cmd && <code className="mt-2 inline-block rounded-md bg-surface-2 px-2 py-1 font-mono text-caption text-ink-2">{s.cmd}</code>}
                </div>
              </li>
            )
          })}
        </ul>
      </Card>
    </>
  )
}
