import clsx from 'clsx'
import { Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Avatar, CareerStrip, CoachGraph } from '../components/network'
import { TeamChip } from '../components/staff'
import { Card, Empty, Legend, PageHeader, Segmented } from '../components/ui'
import { UsMap, type MapArc } from '../components/UsMap'
import {
  MOVE_LABEL, TITLE_COLOR, TITLE_LABEL, useCarousel, useCoach, useCoachDirectory, useCoachImpact, useCoachNetwork,
  useCoachSeasons, useCoachTree, useFollowers, type Move, type MoveKind,
} from '../lib/api/coaches'
import { num, seasonLabel, signed } from '../lib/format'

type Tab = 'trees' | 'carousel' | 'impact'

export default function CoachingTrees() {
  const [sp, setSp] = useSearchParams()
  const tab = (sp.get('tab') as Tab) || 'trees'
  return (
    <>
      <PageHeader eyebrow="Coaching staffs · official athletics sites" title="Coaching Universe">
        <Segmented value={tab} onChange={(v) => setSp({ tab: v })}
          options={[{ value: 'trees', label: 'Trees' }, { value: 'carousel', label: 'Carousel' }, { value: 'impact', label: 'Impact' }]} />
      </PageHeader>
      {tab === 'trees' && <Trees />}
      {tab === 'carousel' && <Carousel />}
      {tab === 'impact' && <Impact />}
    </>
  )
}

/* ---------------------------------------------------------------- Trees */

function CoachSearch({ onPick }: { onPick: (id: string) => void }) {
  const [q, setQ] = useState('')
  const { data } = useCoachDirectory(q.length >= 2 ? q : undefined, undefined, false)
  return (
    <div className="relative">
      <div className="flex items-center gap-2 rounded-lg border border-line bg-surface px-3 py-2">
        <Search size={15} className="text-ink-3" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a coach…"
               className="w-full bg-transparent text-body text-ink bare-input placeholder:text-ink-3" />
      </div>
      {q.length >= 2 && data && data.length > 0 && (
        <ul className="absolute z-20 mt-1 max-h-80 w-full overflow-auto rounded-lg border border-line bg-surface py-1 shadow-lg">
          {data.slice(0, 12).map((c) => (
            <li key={c.coach_id}>
              <button onClick={() => { onPick(c.coach_id); setQ('') }}
                      className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-ui hover:bg-surface-2">
                <Avatar src={c.image_url} name={c.name} size={24} />
                <span className="font-medium text-ink">{c.name}</span>
                <span className="truncate text-ink-3">{c.current_title_norm} · {c.team_name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Trees() {
  const [sp, setSp] = useSearchParams()
  const focus = sp.get('coach')
  const [minTree, setMinTree] = useState(3)
  const net = useCoachNetwork(minTree)
  const tree = useCoachTree(focus, 2)
  const graph = focus ? tree.data : net.data
  const pick = (id: string) => setSp({ tab: 'trees', coach: id })
  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
      <Card title={focus ? 'Coaching tree' : 'Who made whom'}
            subtitle={focus ? 'Head coaches they served under (above) and assistants on their staffs, two levels down'
              : 'Head coaches linked to the assistants who went on to become head coaches. Click a coach to open their tree.'}
            action={focus ? <button onClick={() => setSp({ tab: 'trees' })} className="text-ui text-ink-3 hover:text-ink">← Whole network</button>
              : <Segmented value={String(minTree)} onChange={(v) => setMinTree(Number(v))}
                  options={[{ value: '3', label: 'Trees of 3+' }, { value: '4', label: '4+' }, { value: '6', label: '6+' }]} />}>
        <div className="mb-3"><CoachSearch onPick={pick} /></div>
        {(focus ? tree.isLoading : net.isLoading) ? <Empty>Building the graph…</Empty>
          : graph && graph.nodes.length ? (
            <CoachGraph graph={graph} root={focus} selected={focus} onSelect={pick} labelMinHc={focus ? 99 : 7} />
          ) : <Empty>No coaching-tree data yet. Run <code>wbb coaches load</code>.</Empty>}
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <Legend items={[
            { label: 'Head coach', color: TITLE_COLOR.HC }, { label: 'Assoc. HC', color: TITLE_COLOR.AHC },
            { label: 'Assistant', color: TITLE_COLOR.AC }, { label: 'Became a head coach', color: 'var(--s1)', shape: 'line' },
          ]} />
          <span className="text-caption text-ink-3">Ring = current school color · size = seasons as head coach</span>
        </div>
      </Card>
      <CoachPanel id={focus} />
    </div>
  )
}

function CoachPanel({ id }: { id: string | null }) {
  const { data, isLoading } = useCoach(id ?? '')
  if (!id) {
    return (
      <Card title="Pick a coach">
        <p className="text-ui leading-relaxed text-ink-2">
          Every node is a coach who appeared on a D1 women’s basketball staff page between 2019-20 and 2026-27.
          Lines connect a head coach to an assistant on their staff. Blue lines mark assistants who later became head coaches.
        </p>
      </Card>
    )
  }
  if (isLoading || !data) return <Card title="Loading…"><Empty>…</Empty></Card>
  const c = data.coach
  const grads = data.assistants.filter((a) => a.graduated)
  return (
    <Card>
      <div className="flex items-center gap-3">
        <Avatar src={c.image_url} name={c.name} size={56} ring={c.current_title_norm === 'HC' ? 'var(--accent)' : undefined} />
        <div className="min-w-0">
          <Link to={`/coaches/${c.coach_id}`} className="font-display text-h2 font-semibold text-ink hover:underline">{c.name}</Link>
          <div className="mt-1 text-ui text-ink-2">{c.current_title_norm ? TITLE_LABEL[c.current_title_norm] : ''} · <TeamChip name={c.team_name} logo={c.team_logo} to={c.current_team_id ? `/teams/${c.current_team_id}` : undefined} /></div>
        </div>
      </div>
      <div className="mt-4"><CareerStrip tenures={data.tenures} compact /></div>
      <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
        <Stat label="HC seasons" value={c.head_coach_years} />
        <Stat label="Future HCs" value={grads.length} />
        <Stat label="Followed by" value={data.impact.transfer_pull.length} />
      </dl>
      {grads.length > 0 && (
        <div className="mt-4">
          <div className="mb-1 text-caption font-medium text-ink-3">Assistants who became head coaches</div>
          <ul className="space-y-0.5 text-ui">
            {grads.map((a) => <li key={a.assistant_id}><Link className="text-ink hover:underline" to={`/coaches?tab=trees&coach=${a.assistant_id}`}>{a.name}</Link>
              <span className="text-ink-3"> · {a.team_name}, {a.seasons} yr{a.seasons > 1 ? 's' : ''}</span></li>)}
          </ul>
        </div>
      )}
      <Link to={`/coaches/${c.coach_id}`} className="mt-4 inline-block text-ui font-semibold text-accent-ink hover:underline">Full profile →</Link>
    </Card>
  )
}

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="rounded-lg bg-surface-2 px-2 py-2">
      <div className="font-display text-h2 font-semibold tabular text-ink">{value}</div>
      <div className="mt-1 text-micro uppercase tracking-wider text-ink-3">{label}</div>
    </div>
  )
}

/* ---------------------------------------------------------------- Carousel */

const KIND_COLOR: Record<MoveKind, string> = {
  hire_hc: 'var(--accent)', promotion: 'var(--s3)', lateral: 'var(--s1)', departure: 'var(--neg)', new_to_d1: 'var(--mid)', returned: 'var(--mid)',
}

function Carousel() {
  const seasons = useCoachSeasons()
  const years = (seasons.data ?? []).map((s) => s.season_year).filter((_, i) => i > 0)
  const [season, setSeason] = useState<number | undefined>()
  const [kind, setKind] = useState<MoveKind | 'all'>('all')
  const y = season ?? years[years.length - 1]
  const { data, isLoading } = useCarousel(y)
  const [sel, setSel] = useState<string | null>(null)
  const [showPlayers, setShowPlayers] = useState(true)
  const fol = useFollowers(y, showPlayers)
  const moves = useMemo(() => (data?.moves ?? []).filter((m) => kind === 'all' || m.kind === kind), [data, kind])
  const arcs: MapArc[] = useMemo(() => moves.filter((m) => m.from_lat != null && m.to_lat != null && m.from_team !== m.to_team)
    .map((m): MapArc => ({
      key: `${m.coach_id}-${m.kind}`, from: { lat: m.from_lat!, lon: m.from_lon! }, to: { lat: m.to_lat!, lon: m.to_lon! },
      color: KIND_COLOR[m.kind], width: m.kind === 'hire_hc' ? 3 : 1.6, highlight: m.kind === 'hire_hc' || sel === `${m.coach_id}-${m.kind}`,
      label: m.name, sub: `${m.from_name} (${m.from_title}) → ${m.to_name} (${m.to_title})`,
    })).concat(showPlayers ? (fol.data ?? []).filter((f) => f.from_lat != null && f.to_lat != null).map((f) => ({
      key: `p-${f.player_id}-${f.coach_id}`, from: { lat: f.from_lat!, lon: f.from_lon! }, to: { lat: f.to_lat!, lon: f.to_lon! },
      color: 'var(--s3)', width: 1.8, dashed: true, highlight: true, label: f.name, sub: `followed ${f.coach_name}: ${f.from_name} → ${f.to_name}`,
    })) : []), [moves, sel, fol.data, showPlayers])
  const hires = moves.filter((m) => m.kind === 'hire_hc')
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-1 rounded-lg border border-line bg-surface p-1">
          {years.map((yy) => (
            <button key={yy} onClick={() => setSeason(yy)}
                    className={clsx('rounded-md px-2.5 py-1 text-ui font-medium tabular', yy === y ? 'bg-ink text-surface' : 'text-ink-2 hover:bg-surface-2')}>
              {seasonLabel(yy)}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {(['all', 'hire_hc', 'promotion', 'lateral', 'departure', 'new_to_d1'] as const).map((k) => (
            <button key={k} onClick={() => setKind(k)}
                    className={clsx('inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-caption font-medium',
                      kind === k ? 'border-ink bg-ink text-surface' : 'border-line text-ink-2 hover:border-ink-3')}>
              {k !== 'all' && <span className="h-2 w-2 rounded-full" style={{ background: KIND_COLOR[k] }} />}
              {k === 'all' ? 'All moves' : MOVE_LABEL[k]}
              <span className="tabular opacity-70">{k === 'all' ? data?.moves.length ?? '' : data?.counts[k] ?? 0}</span>
            </button>
          ))}
        </div>
      </div>
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Card title={`The ${y ? seasonLabel(y) : ''} carousel`} subtitle="On-court staff (head coaches, associates, assistants) who changed schools or roles going into this season. Thick orange arcs are head-coach hires."
              action={<label className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap text-ui text-ink-2">
                <input type="checkbox" checked={showPlayers} onChange={(e) => setShowPlayers(e.target.checked)} />
                Players who followed{fol.data ? ` (${fol.data.length})` : ''}
              </label>}>
          {isLoading ? <Empty>Loading…</Empty> : <UsMap arcs={arcs} onArc={setSel} />}
          <div className="mt-2"><Legend items={[
            { label: 'Head-coach hire', color: KIND_COLOR.hire_hc, shape: 'line' }, { label: 'Lateral', color: KIND_COLOR.lateral, shape: 'line' },
            { label: 'Promotion', color: KIND_COLOR.promotion, shape: 'line' }, { label: 'Player who followed a coach', color: 'var(--s3)', shape: 'line' },
          ]} /></div>
        </Card>
        <Card title={`Head-coach hires · ${hires.length}`} className="max-h-[720px] overflow-auto">
          <ul className="divide-y divide-line">
            {hires.map((m) => <HireRow key={m.coach_id} m={m} />)}
          </ul>
          {!hires.length && <Empty>No head-coach hires in this filter.</Empty>}
        </Card>
      </div>
      <Card title="Every move" className="mt-6 overflow-hidden">
        <MoveTable rows={moves} />
      </Card>
    </>
  )
}

function HireRow({ m }: { m: Move }) {
  const promoted = m.from_team === m.to_team
  return (
    <li className="flex items-center gap-3 py-2.5">
      <Avatar src={m.image_url} name={m.name} size={36} />
      <div className="min-w-0 flex-1">
        <Link to={`/coaches/${m.coach_id}`} className="text-body font-semibold text-ink hover:underline">{m.name}</Link>
        <div className="truncate text-caption text-ink-2">
          <TeamChip name={m.to_name} logo={m.to_logo} color={m.to_color} to={m.to_team ? `/program/${m.to_team}?season=${m.season_year}&sel=c:${m.coach_id}` : undefined} />
        </div>
        <div className="truncate text-caption text-ink-3">
          {promoted ? `promoted from ${m.from_title}` : m.from_name ? `was ${m.from_title} at ${m.from_name}` : 'new to our D1 staff data'}
        </div>
      </div>
    </li>
  )
}

function MoveTable({ rows }: { rows: Move[] }) {
  if (!rows.length) return <Empty>No moves.</Empty>
  return (
    <div className="scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
      <table className="w-full text-ui">
        <thead className="text-left text-caption uppercase tracking-wider text-ink-3">
          <tr><th className="py-2 pr-3">Coach</th><th className="pr-3">Move</th><th className="pr-3">From</th><th className="pr-3">To</th></tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.slice(0, 400).map((m) => (
            <tr key={m.coach_id + m.kind}>
              <td className="py-1.5 pr-3"><Link className="font-medium text-ink hover:underline" to={`/coaches/${m.coach_id}`}>{m.name}</Link></td>
              <td className="pr-3"><span className="inline-flex items-center gap-1.5 text-ink-2"><span className="h-2 w-2 rounded-full" style={{ background: KIND_COLOR[m.kind] }} />{MOVE_LABEL[m.kind]}</span></td>
              <td className="pr-3 text-ink-2">{m.from_team ? <><TeamChip name={m.from_name} logo={m.from_logo} color={m.from_color} /> <span className="text-ink-3">{m.from_title}</span></> : '—'}</td>
              <td className="pr-3 text-ink-2">{m.to_team ? <><TeamChip name={m.to_name} logo={m.to_logo} color={m.to_color} /> <span className="text-ink-3">{m.to_title}</span></> : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/* ---------------------------------------------------------------- Impact */

function Impact() {
  const { data, isLoading } = useCoachImpact()
  if (isLoading) return <Empty>Computing…</Empty>
  if (!data?.length) return <Empty>No impact data yet.</Empty>
  const max = Math.max(...data.map((d) => d.followers + d.recruit_follows), 1)
  return (
    <Card title="Who players follow" subtitle="Players who changed schools the same offseason a coach from their staff made that move (transfers) · recruits whose commitment flipped to a coach’s new school · Development = returning players’ CIS-percentile change vs. the D1 average that year, under this head coach">
      <div className="scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
        <table className="w-full text-ui">
          <thead className="text-left text-caption uppercase tracking-wider text-ink-3">
            <tr><th className="py-2 pr-3">Coach</th><th className="pr-3">Now</th><th className="pr-3 w-[30%]">Followed by</th><th className="pr-3 text-right">Development</th><th className="text-right">HC yrs</th></tr>
          </thead>
          <tbody className="divide-y divide-line">
            {data.map((r) => (
              <tr key={r.coach_id}>
                <td className="py-2 pr-3"><Link to={`/coaches/${r.coach_id}`} className="font-semibold text-ink hover:underline">{r.name}</Link></td>
                <td className="pr-3 text-ink-2"><TeamChip name={r.team_name} logo={r.team_logo} color={r.team_color} /> <span className="text-ink-3">{r.current_title_norm}</span></td>
                <td className="pr-3">
                  <div className="flex items-center gap-2">
                    <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-surface-2">
                      <div className="flex h-full">
                        <div style={{ width: `${(r.followers / max) * 100}%`, background: 'var(--s1)' }} />
                        <div style={{ width: `${(r.recruit_follows / max) * 100}%`, background: 'var(--s3)' }} />
                      </div>
                    </div>
                    <span className="w-14 text-right tabular text-ink-2">{r.followers}{r.recruit_follows ? ` +${r.recruit_follows}` : ''}</span>
                  </div>
                </td>
                <td className={clsx('pr-3 text-right tabular', r.dev_score == null ? 'text-ink-3' : r.dev_score >= 0 ? 'text-pos-ink' : 'text-neg-ink')}>
                  {r.dev_score == null ? '—' : signed(r.dev_score, 1)}{r.dev_n ? <span className="text-ink-3"> ({num(r.dev_n)})</span> : null}
                </td>
                <td className="text-right tabular text-ink-2">{r.head_coach_years}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-3"><Legend items={[{ label: 'Transfers who followed', color: 'var(--s1)' }, { label: 'Recruits who flipped', color: 'var(--s3)' }]} /></div>
    </Card>
  )
}
