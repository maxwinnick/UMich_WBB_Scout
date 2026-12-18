import clsx from 'clsx'
import { Check, EyeOff, PencilLine, RefreshCw, RotateCcw } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { checkLabel, issueText, SeverityDot } from '../components/quality'
import { Card, Empty, Kpi, PageHeader, Segmented, Select, TooltipBox } from '../components/ui'
import {
  useAddOverride, useQualityIssues, useQualitySummary, useRunChecks, useSetIssueStatus, type IssueStatus, type QaIssue,
} from '../lib/api/quality'

// field an Override most likely corrects, per check
// (overrides key on the issue's own entity: person = career id, recruit = ESPN recruit id)
const OVERRIDE_FIELD: Record<string, string> = {
  height_conflict: 'height_in',
  hometown_conflict: 'hometown',
  high_school_conflict: 'high_school',
  unlinked_recruit: 'synergy_player_id',
  duplicate_recruit_link: 'synergy_player_id',
  synergy_espn_team_mismatch: 'synergy_player_id',
  class_year_mismatch: 'class_year',
  aau_conflict: 'aau_program',
  missing_origin: 'hometown',
}

export default function DataQuality() {
  const { data: s } = useQualitySummary()
  const [status, setStatus] = useState<IssueStatus | 'all'>('open')
  const [check, setCheck] = useState<string | ''>('')
  const [severity, setSeverity] = useState<string | ''>('')
  const [q, setQ] = useState('')
  const { data: issues, isFetching } = useQualityIssues({ status, check, severity, q, limit: 300 })
  const run = useRunChecks()

  const checks = useMemo(() => {
    const m = new Map<string, { error: number; warn: number; info: number }>()
    for (const r of s?.issues_by_check ?? []) {
      if (r.status !== 'open') continue
      const e = m.get(r.check_name) ?? { error: 0, warn: 0, info: 0 }
      e[r.severity] += r.n
      m.set(r.check_name, e)
    }
    return [...m.entries()].map(([c, v]) => ({ check: checkLabel(c), key: c, ...v }))
      .sort((a, b) => b.error * 100 + b.warn * 10 + b.info - (a.error * 100 + a.warn * 10 + a.info))
  }, [s])

  const k = s?.kpis
  return (
    <>
      <PageHeader eyebrow="Pipeline" title="Data Quality">
        <button onClick={() => run.mutate()} disabled={run.isPending}
                className="inline-flex h-9 items-center gap-2 rounded-lg border border-line bg-surface px-3 text-ui font-medium text-ink hover:border-accent disabled:opacity-50">
          <RefreshCw size={14} className={clsx(run.isPending && 'animate-spin')} />
          {run.isPending ? 'Running checks…' : 'Re-run checks'}
        </button>
      </PageHeader>
      {s?.last_run && <p className="-mt-4 mb-5 text-caption text-ink-3">Last run {new Date(s.last_run).toLocaleString()}</p>}

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Recruits linked" value={k ? `${k.recruit_link_rate}%` : '—'} hint={k ? `ESPN top 100: ${k.top100_link_rate}% · classes that have played` : undefined} />
        <Kpi info="data_confidence" label="Mean data confidence" value={k?.mean_confidence ?? '—'}
             hint={k ? `${k.low_confidence_people.toLocaleString()} of ${k.people_scored.toLocaleString()} players below 55` : undefined} />
        <Kpi info="qa_issue" label="Open issues" value={k ? (k.open_errors + k.open_warnings).toLocaleString() : '—'}
             hint={k ? `${k.open_errors} errors · ${k.open_warnings} warnings · ${k.open_info} info · ${k.triaged} triaged` : undefined} />
        <Kpi info="circuit_stats" label="Grassroots lines (Synergy)" value={k?.circuit_rows.toLocaleString() ?? '—'}
             hint={k?.circuit_match_rate != null ? `${k.circuit_match_rate}% belong to a player with D1 seasons here` : undefined} />
      </div>

      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <Card title="Open issues by check" subtitle="Click a bar to filter the list">
          {checks.length ? (
            <ResponsiveContainer width="100%" height={Math.max(160, checks.length * 28)}>
              <BarChart data={checks} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 0 }} barCategoryGap={5}
                        onClick={(e) => { const p = (e as { activePayload?: { payload: { key: string } }[] })?.activePayload?.[0]?.payload; if (p) setCheck(p.key) }}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="check" width={170} tickLine={false} axisLine={false} tick={{ fill: 'var(--text-2)', fontSize: 12 }} />
                <Tooltip cursor={{ fill: 'var(--surface-2)' }} content={({ active, payload }) => {
                  const p = active && (payload?.[0]?.payload as typeof checks[number] | undefined)
                  return p ? <TooltipBox><b>{p.check}</b><br />{p.error} errors · {p.warn} warnings · {p.info} info</TooltipBox> : null
                }} />
                <Bar dataKey="error" stackId="a" fill="var(--neg)" isAnimationActive={false} className="cursor-pointer" />
                <Bar dataKey="warn" stackId="a" fill="var(--accent)" isAnimationActive={false} className="cursor-pointer" />
                <Bar dataKey="info" stackId="a" fill="var(--t-none)" radius={[0, 4, 4, 0]} isAnimationActive={false} className="cursor-pointer" />
              </BarChart>
            </ResponsiveContainer>
          ) : <Empty>No open issues{s?.last_run ? '' : ' — run the checks'}</Empty>}
        </Card>

        <Card title="Dataset health" subtitle="Ingest freshness, and Synergy coverage before and after college">
          <div className="space-y-1 text-ui">
            {Object.entries(s?.ingests ?? {}).sort().map(([key, v]) => (
              <div key={key} className="flex justify-between border-b border-line py-1.5 last:border-0">
                <span className="text-ink-2">{key.replace('_last_ingest', '').replaceAll('_', ' ')}</span>
                <span className={clsx('tabular', (v.age_days ?? 0) > 60 ? 'text-neg-ink' : 'text-ink-3')}>
                  {v.age_days == null ? '—' : v.age_days === 0 ? 'today' : `${v.age_days} d ago`}
                </span>
              </div>
            ))}
          </div>
          {(s?.circuits.length ?? 0) > 0 && (
            <table className="mt-4 w-full text-caption tabular">
              <thead><tr className="text-left text-micro uppercase tracking-wider text-ink-3">
                {['Synergy league', 'Seasons', 'Player lines', 'Reached D1'].map((h, i) => <th key={h} className={clsx('py-1', i >= 2 && 'text-right')}>{h}</th>)}
              </tr></thead>
              <tbody>
                {Object.values(s!.circuits.reduce<Record<string, { league: string; first: string; last: string; players: number; d1: number }>>((acc, c) => {
                  const g = (acc[c.league_name] ??= { league: c.league_name, first: c.season_name, last: c.season_name, players: 0, d1: 0 })
                  g.last = c.season_name; g.players += c.players; g.d1 += c.reached_d1
                  return acc
                }, {})).map((g) => (
                  <tr key={g.league} className="border-t border-line">
                    <td className="py-1 text-ink-2">{g.league}</td>
                    <td className="py-1 text-ink-3">{g.first === g.last ? g.first : `${g.first} – ${g.last}`}</td>
                    <td className="py-1 text-right text-ink-2">{g.players.toLocaleString()}</td>
                    <td className="py-1 text-right text-ink">{g.d1.toLocaleString()} <span className="text-ink-3">({Math.round((100 * g.d1) / Math.max(g.players, 1))}%)</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>

      <Card title="Issues" subtitle="Accept = real and known · Ignore = false alarm · Override = record the correct value"
            action={<Segmented value={status} onChange={setStatus}
                               options={[{ value: 'open', label: 'Open' }, { value: 'accepted', label: 'Accepted' }, { value: 'ignored', label: 'Ignored' }, { value: 'all', label: 'All' }]} />}
            className="overflow-hidden">
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <Select label="Check" value={check} onChange={setCheck}
                  options={Object.keys(OVERRIDE_FIELD).concat(['duplicate_person', 'duplicate_recruit', 'impossible_value', 'stale_ingest', 'circuit_identity_conflict'])
                    .sort().map((c) => ({ value: c, label: checkLabel(c) }))} />
          <Select label="Severity" value={severity} onChange={setSeverity}
                  options={[{ value: 'error', label: 'Error' }, { value: 'warn', label: 'Warning' }, { value: 'info', label: 'Info' }]} />
          <label className="flex flex-col gap-1">
            <span className="text-caption font-medium text-ink-3">Player</span>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or id"
                   className="h-9 w-48 rounded-lg border border-line bg-surface px-3 text-ui text-ink focus-visible:border-accent" />
          </label>
          <span className="ml-auto text-caption text-ink-3">{isFetching ? 'Loading…' : `${issues?.length ?? 0}${(issues?.length ?? 0) >= 300 ? '+' : ''} shown`}</span>
        </div>
        <div className="-mx-5 -mb-5 scroll-x" tabIndex={0} role="region" aria-label="Table, scrolls sideways">
          <table className="w-full min-w-[860px] text-ui">
            <thead>
              <tr className="border-y border-line bg-surface-2 text-left text-caption font-medium text-ink-3">
                <th className="py-2.5 pl-5 pr-3">Severity</th><th className="px-3 py-2.5">Check</th><th className="px-3 py-2.5">Entity</th>
                <th className="px-3 py-2.5">Details</th><th className="px-3 py-2.5 pr-5 text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {(issues ?? []).map((i) => <IssueRow key={i.issue_id} issue={i} />)}
            </tbody>
          </table>
          {issues && !issues.length && <Empty>No issues match these filters. Set a filter back to All.</Empty>}
        </div>
      </Card>
    </>
  )
}

function EntityCell({ i }: { i: QaIssue }) {
  const name = i.entity_name ?? i.entity_id
  if (i.entity_type === 'person') return <Link to={`/players/${i.entity_id}`} className="font-medium text-ink hover:text-accent-ink">{name}</Link>
  return <span className="text-ink">{name} <span className="text-micro text-ink-3">{i.entity_type.replace('_', ' ')}</span></span>
}

function IssueRow({ issue: i }: { issue: QaIssue }) {
  const setStatus = useSetIssueStatus()
  const addOverride = useAddOverride()
  const [editing, setEditing] = useState(false)
  const [form, setForm] = useState({ field: OVERRIDE_FIELD[i.check_name] ?? '', value: '', reason: '' })
  return (
    <>
      <tr className="border-b border-line align-top last:border-0">
        <td className="py-2.5 pl-5 pr-3"><SeverityDot severity={i.severity} /></td>
        <td className="px-3 py-2.5 text-ink-2">{checkLabel(i.check_name)}</td>
        <td className="px-3 py-2.5"><EntityCell i={i} /></td>
        <td className="px-3 py-2.5 text-ink-2">{issueText(i)}{i.note && <div className="mt-0.5 text-caption text-ink-3">{i.note}</div>}</td>
        <td className="whitespace-nowrap px-3 py-2 pr-5 text-right">
          {i.status === 'open' ? (
            <div className="inline-flex gap-1">
              <ActionBtn onClick={() => setStatus.mutate({ issue_id: i.issue_id, status: 'accepted' })} icon={<Check size={13} />} label="Accept" />
              <ActionBtn onClick={() => setEditing((e) => !e)} icon={<PencilLine size={13} />} label="Override" active={editing} />
              <ActionBtn onClick={() => setStatus.mutate({ issue_id: i.issue_id, status: 'ignored' })} icon={<EyeOff size={13} />} label="Ignore" />
            </div>
          ) : (
            <span className="inline-flex items-center gap-2 text-caption capitalize text-ink-3">
              {i.status}
              <ActionBtn onClick={() => setStatus.mutate({ issue_id: i.issue_id, status: 'open' })} icon={<RotateCcw size={13} />} label="Reopen" />
            </span>
          )}
        </td>
      </tr>
      {editing && (
        <tr className="border-b border-line bg-surface-2">
          <td colSpan={5} className="px-5 py-3">
            <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => {
              e.preventDefault()
              addOverride.mutate({ entity_type: i.entity_type, entity_id: i.entity_id, field: form.field, value: form.value || null,
                                   reason: form.reason, issue_id: i.issue_id }, { onSuccess: () => setEditing(false) })
            }}>
              <Field label={`Field (${i.entity_type} ${i.entity_id})`} value={form.field} onChange={(v) => setForm({ ...form, field: v })} width="w-44" />
              <Field label="Correct value" value={form.value} onChange={(v) => setForm({ ...form, value: v })} width="w-44" placeholder="empty = clear" />
              <Field label="Reason / source" value={form.reason} onChange={(v) => setForm({ ...form, reason: v })} width="w-72" placeholder="e.g. official roster lists 6-1" />
              <button type="submit" disabled={!form.field || addOverride.isPending}
                      className="h-9 rounded-lg bg-accent px-4 text-ui font-medium text-white disabled:opacity-50">Save override</button>
            </form>
          </td>
        </tr>
      )}
    </>
  )
}

function Field({ label, value, onChange, width, placeholder }: { label: string; value: string; onChange: (v: string) => void; width: string; placeholder?: string }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-caption font-medium text-ink-3">{label}</span>
      <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
             className={clsx('h-9 rounded-lg border border-line bg-surface px-3 text-ui text-ink focus-visible:border-accent', width)} />
    </label>
  )
}

function ActionBtn({ onClick, icon, label, active }: { onClick: () => void; icon: React.ReactNode; label: string; active?: boolean }) {
  return (
    <button onClick={onClick}
            className={clsx('inline-flex h-7 items-center gap-1 rounded-md border px-2 text-caption font-medium transition-colors',
              active ? 'border-accent text-accent-ink' : 'border-line text-ink-2 hover:border-accent hover:text-ink')}>
      {icon}{label}
    </button>
  )
}
