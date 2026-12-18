import { ArrowDownRight, ArrowUpRight, Mail } from 'lucide-react'
import { Link } from 'react-router-dom'
import { MOVE_LABEL, TITLE_LABEL, teamColor, useTeamStaff, type StaffMember, type TitleNorm } from '../lib/api/coaches'
import { seasonLabel } from '../lib/format'
import { Avatar } from './network'
import { Card, Empty } from './ui'

const COACHING: TitleNorm[] = ['HC', 'AHC', 'AC']

function Person({ s, big }: { s: StaffMember; big?: boolean }) {
  const to = s.coach_id ? `/coaches/${s.coach_id}` : undefined
  const name = <span className={big ? 'font-display text-h2 font-semibold text-ink' : 'truncate text-body font-semibold text-ink'}>{s.name}</span>
  return (
    <div className="flex items-center gap-3 rounded-lg p-2 hover:bg-surface-2">
      {to ? <Link to={to} aria-hidden tabIndex={-1}><Avatar src={s.image_url} name={s.name} size={big ? 64 : 44} ring={s.title_norm === 'HC' ? 'var(--accent)' : undefined} /></Link>
        : <Avatar src={s.image_url} name={s.name} size={big ? 64 : 44} />}
      <div className="min-w-0">
        <div className="truncate">{to ? <Link to={to} className="hover:underline">{name}</Link> : name}</div>
        <div className="mt-0.5 truncate text-caption text-ink-2" title={s.title ?? ''}>{s.title ?? TITLE_LABEL[s.title_norm]}</div>
        <div className="mt-0.5 flex flex-wrap gap-x-2 text-micro text-ink-3 tabular">
          {s.tenure != null && <span>yr {s.tenure} here</span>}
          {!!s.head_coach_years && <span>{s.head_coach_years} {s.title_norm === 'HC' ? 'HC seasons' : 'yrs as HC'}</span>}
          {s.is_recruiting && <span className="text-accent-ink">recruiting</span>}
          {s.email && <a href={`mailto:${s.email}`} className="inline-flex items-center gap-0.5 hover:text-ink"><Mail size={11} /> email</a>}
        </div>
      </div>
    </div>
  )
}

/** Team page: who's on the staff this season, how stable it is, and who came/went. */
export function StaffCard({ teamId, season }: { teamId: string; season?: number }) {
  const { data, isLoading } = useTeamStaff(teamId, season)
  if (isLoading) return <Card title="Coaching staff"><Empty>Loading…</Empty></Card>
  if (!data || !data.staff.length) {
    return <Card title="Coaching staff" subtitle="From the official athletics site"><Empty>No staff listing for this season.</Empty></Card>
  }
  const hc = data.staff.filter((s) => s.title_norm === 'HC')
  const coaches = data.staff.filter((s) => COACHING.includes(s.title_norm) && s.title_norm !== 'HC')
  const support = data.staff.filter((s) => !COACHING.includes(s.title_norm))
  const cont = data.continuity.find((c) => c.season_year === data.season_year)
  const ins = data.moves.filter((m) => m.to_team === teamId && m.kind !== 'departure')
  const outs = data.moves.filter((m) => m.from_team === teamId && m.to_team !== teamId)
  const url = data.staff[0]?.url
  return (
    <Card title={`${seasonLabel(data.season_year)} coaching staff`}
          subtitle={<>From the official athletics site{url && <> · <a className="underline hover:text-ink" href={url} target="_blank" rel="noreferrer">source</a></>} · <Link className="underline hover:text-ink" to={`/program/${teamId}?season=${data.season_year}`}>staff & roster timeline</Link></>}
          action={cont?.retained_pct != null ? (
            <div className="text-right">
              <div className="font-display text-h2 font-semibold tabular text-ink">{Math.round(cont.retained_pct)}%</div>
              <div className="text-micro text-ink-3">on-court staff retained</div>
            </div>
          ) : undefined}
          className="mb-6">
      <div className="grid gap-6 lg:grid-cols-[1fr_280px]">
        <div>
          <div className="grid gap-1 sm:grid-cols-2">{hc.map((s) => <div key={s.name} className="sm:col-span-2"><Person s={s} big /></div>)}</div>
          <div className="mt-2 grid gap-1 sm:grid-cols-2 xl:grid-cols-3">{coaches.map((s) => <Person key={s.name} s={s} />)}</div>
          {support.length > 0 && (
            <details className="mt-3">
              <summary className="cursor-pointer text-caption font-medium text-ink-3 hover:text-ink">Support staff ({support.length})</summary>
              <div className="mt-2 grid gap-1 sm:grid-cols-2 xl:grid-cols-3">{support.map((s) => <Person key={s.name} s={s} />)}</div>
            </details>
          )}
        </div>
        <div className="space-y-4 border-line lg:border-l lg:pl-6">
          <ContinuityBars rows={data.continuity} current={data.season_year} />
          <MoveList title="Arrived" icon={<ArrowDownRight size={13} />} rows={ins.map((m) => ({ id: m.coach_id, name: m.name, kind: m.kind,
            detail: m.from_name ? `from ${m.from_name}${m.from_title ? ` (${m.from_title})` : ''}` : MOVE_LABEL[m.kind], title: m.to_title }))} />
          <MoveList title="Left" icon={<ArrowUpRight size={13} />} rows={outs.map((m) => ({ id: m.coach_id, name: m.name, kind: m.kind,
            detail: m.to_name ? `to ${m.to_name}${m.to_title ? ` (${m.to_title})` : ''}` : 'left D1 staffs', title: m.from_title }))} />
        </div>
      </div>
    </Card>
  )
}

function ContinuityBars({ rows, current }: { rows: { season_year: number; retained_pct: number | null; staff: number }[]; current: number }) {
  const r = rows.filter((x) => x.retained_pct != null)
  if (!r.length) return null
  return (
    <div>
      <div className="mb-1.5 text-caption font-medium text-ink-3">Staff continuity</div>
      <div className="flex h-16 items-end gap-1">
        {r.map((x) => (
          <div key={x.season_year} className="flex flex-1 flex-col items-center gap-1" title={`${seasonLabel(x.season_year)}: ${x.retained_pct}% retained`}>
            <div className="w-full rounded-sm" style={{ height: `${Math.max(4, (x.retained_pct ?? 0) * 0.5)}px`,
              background: x.season_year === current ? 'var(--s1)' : 'color-mix(in oklab, var(--s1) 40%, var(--surface-2))' }} />
            <div className="text-micro text-ink-3 tabular">{String(x.season_year).slice(2)}</div>
          </div>
        ))}
      </div>
    </div>
  )
}

function MoveList({ title, icon, rows }: { title: string; icon: React.ReactNode; rows: { id: string; name: string; kind: string; detail: string; title: TitleNorm | null }[] }) {
  if (!rows.length) return null
  return (
    <div>
      <div className="mb-1 flex items-center gap-1 text-caption font-medium text-ink-3">{icon}{title}</div>
      <ul className="space-y-1">
        {rows.slice(0, 8).map((r) => (
          <li key={r.id + r.kind} className="text-ui leading-snug">
            <Link to={`/coaches/${r.id}`} className="font-medium text-ink hover:underline">{r.name}</Link>
            <span className="text-ink-3"> · {r.detail}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function TeamChip({ name, logo, color, to }: { name?: string | null; logo?: string | null; color?: string | null; to?: string }) {
  const inner = (
    <span className="inline-flex max-w-full items-center gap-1.5 truncate">
      {logo ? <img src={logo} alt="" className="h-4 w-4 shrink-0" /> : <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: teamColor(color) }} />}
      <span className="truncate">{name ?? '—'}</span>
    </span>
  )
  return to ? <Link to={to} className="hover:underline">{inner}</Link> : inner
}
