import { ShieldAlert, ShieldCheck, ShieldQuestion } from 'lucide-react'
import { useState } from 'react'
import { usePlayerQuality, type Band, type QaIssue, type Severity } from '../lib/api/quality'
import { InfoTip } from './ui'

const BAND: Record<Band, { color: string; label: string; Icon: typeof ShieldCheck }> = {
  high: { color: 'var(--pos)', label: 'High', Icon: ShieldCheck },
  medium: { color: 'var(--accent)', label: 'Medium', Icon: ShieldQuestion },
  low: { color: 'var(--neg)', label: 'Low', Icon: ShieldAlert },
  unknown: { color: 'var(--text-3)', label: 'Unscored', Icon: ShieldQuestion },
}

export const SEVERITY_COLOR: Record<Severity, string> = { error: 'var(--neg)', warn: 'var(--accent)', info: 'var(--text-3)' }

export function SeverityDot({ severity }: { severity: Severity }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-caption font-medium capitalize text-ink-2">
      <span className="h-2 w-2 rounded-full" style={{ background: SEVERITY_COLOR[severity] }} />{severity}
    </span>
  )
}

/** "Data confidence 85" pill for a player; hover lists the factors and open issues. */
export function ConfidenceBadge({ playerId }: { playerId: string }) {
  const { data } = usePlayerQuality(playerId)
  const [open, setOpen] = useState(false)
  if (!data) return null
  const b = BAND[data.band]
  const live = data.issues.filter((i) => i.status !== 'ignored')
  return (
    <span className="relative inline-flex" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-2 px-2.5 py-1 text-caption font-medium text-ink-2">
        <b.Icon size={14} style={{ color: b.color }} />
        Data confidence <b className="tabular text-ink">{data.confidence == null ? '—' : Math.round(data.confidence)}</b>
        {live.length > 0 && <span className="text-ink-3">· {live.length} issue{live.length > 1 ? 's' : ''}</span>}
        <InfoTip term="data_confidence" />
      </span>
      {open && (Object.keys(data.factors).length > 0 || live.length > 0) && (
        <span className="absolute right-0 top-full z-40 mt-1.5 w-80 rounded-lg border border-line bg-surface p-3 text-caption text-ink-2 shadow-xl">
          {Object.entries(data.factors).map(([k, v]) => (
            <span key={k} className="flex justify-between"><span>{k.replaceAll('_', ' ')}</span><span className="tabular">{v > 0 && k !== 'base' ? `+${v}` : v}</span></span>
          ))}
          {live.length > 0 && <span className="mt-2 block border-t border-line pt-2">{live.slice(0, 6).map((i) => (
            <span key={i.issue_id} className="block py-0.5"><SeverityDot severity={i.severity} /> {checkLabel(i.check_name)}: {issueText(i)}</span>
          ))}</span>}
        </span>
      )}
    </span>
  )
}

const CHECK_LABEL: Record<string, string> = {
  duplicate_person: 'Possible duplicate person', duplicate_recruit_link: 'Two recruits → one player', duplicate_recruit: 'Duplicate recruit row',
  unlinked_recruit: 'Ranked recruit not linked', height_conflict: 'Height conflict', hometown_conflict: 'Hometown conflict',
  high_school_conflict: 'High-school conflict', class_year_mismatch: 'Class-year mismatch', impossible_value: 'Impossible value',
  aau_conflict: 'AAU attribution', synergy_espn_team_mismatch: 'Synergy vs ESPN team', missing_origin: 'Missing hometown',
  stale_ingest: 'Stale ingest', circuit_identity_conflict: 'Circuit identity conflict',
}
export const checkLabel = (c: string) => CHECK_LABEL[c] ?? c.replaceAll('_', ' ')

/** One-line human summary of an issue's details. */
export function issueText(i: QaIssue): string {
  const d = i.details as Record<string, unknown>
  const s = (k: string) => (d[k] == null ? '' : String(d[k]))
  switch (i.check_name) {
    case 'height_conflict':
      return ['recruit', 'espn', 'synergy', 'official'].filter((k) => d[k] != null).map((k) => `${k} ${s(k)}″`).join(' · ')
    case 'hometown_conflict':
      return `ESPN recruit ${s('recruit')} vs ${s('other_source').replace('_', ' ')} ${s('other')}${d.prep_school ? ' (prep school)' : ''}`
    case 'high_school_conflict':
      return `${s('recruit')} vs ${(d.other as string[] | undefined)?.join(', ') ?? ''}`
    case 'synergy_espn_team_mismatch':
      return `${s('season_year')}: Synergy ${s('synergy')} vs ESPN ${s('espn')}`
    case 'class_year_mismatch':
      return d.circuit ? `${s('circuit')} implies class ${s('implied_class')}, recruit class ${s('recruit_class')}`
        : `class of ${s('class_year')}, first D1 season ${s('first_d1_season')}`
    case 'unlinked_recruit':
      return `class ${s('class_year')}, ESPN #${s('rank')}${d.committed_school ? ` → ${s('committed_school')}` : ''}`
    case 'duplicate_person':
      return `${s('team')} ${s('years')} vs ${s('other_team')} ${s('other_years')}`
    case 'duplicate_recruit_link':
      return ((d.recruits as string[]) ?? []).join(' & ')
    case 'aau_conflict':
      return d.circuit_team ? `${s('circuit_team')} (${s('circuit_source')} ${s('season')}) vs Synergy ${(d.synergy as string[]).join(', ')}`
        : Array.isArray(d.synergy) ? `${s('season')}: ${(d.synergy as string[]).join(' · ')}` : `ESPN ${s('espn')} vs Synergy ${s('synergy')}`
    case 'stale_ingest':
      return d.age_days != null ? `${s('age_days')} days old` : s('why')
    case 'impossible_value':
      return d.field ? `${s('field')} = ${s('value')}` : Object.entries(d).filter(([, v]) => v != null).map(([k, v]) => `${k} ${v}`).join(' · ')
    default:
      return s('why') || JSON.stringify(d)
  }
}
