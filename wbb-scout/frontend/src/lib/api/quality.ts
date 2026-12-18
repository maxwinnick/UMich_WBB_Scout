import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

export type Severity = 'error' | 'warn' | 'info'
export type IssueStatus = 'open' | 'accepted' | 'ignored'
export type Band = 'high' | 'medium' | 'low' | 'unknown'

export interface QaIssue {
  issue_id: string; entity_type: 'person' | 'recruit' | 'circuit_player' | 'dataset' | string; entity_id: string
  entity_name: string | null; check_name: string; severity: Severity; details: Record<string, unknown>
  status: IssueStatus; note: string | null; first_seen: string; last_seen: string; updated_at: string | null; updated_by: string | null
}

/** Players Synergy has in one league season, and how many of them have D1 seasons in this database. */
export interface CircuitGroup {
  level: 'grassroots' | 'high_school' | 'pro'; league_name: string; season_name: string; season_year: number
  players: number; reached_d1: number
}

export interface QualitySummary {
  last_run: string | null
  kpis: {
    recruit_link_rate: number; top100_link_rate: number; circuit_rows: number; circuit_match_rate: number | null
    open_errors: number; open_warnings: number; open_info: number; triaged: number; overrides: number
    people_scored: number; mean_confidence: number | null; low_confidence_people: number
  }
  recruit_links: { class_year: number; n: number; linked: number; top100: number; top100_linked: number }[]
  issues_by_check: { check_name: string; severity: Severity; status: IssueStatus; n: number }[]
  confidence_hist: { band: string; n: number }[]
  circuits: CircuitGroup[]
  ingests: Record<string, { value: string; age_days: number | null }>
}

export interface PlayerQuality {
  person_id: string; confidence: number | null; band: Band; factors: Record<string, number>
  issues: QaIssue[]
  overrides: { override_id: string; field: string; value: string | null; reason: string; author: string | null }[]
}

export interface OverrideIn {
  entity_type: string; entity_id: string; field: string; value: string | null; reason: string; author?: string; issue_id?: string
}

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${r.status} ${path}`)
  return r.json()
}
async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined })
  if (!r.ok) throw new Error(`${r.status} ${path}`)
  return r.json()
}
const qs = (p: Record<string, string | number | boolean | undefined | null>) => {
  const s = new URLSearchParams()
  Object.entries(p).forEach(([k, v]) => v !== undefined && v !== null && v !== '' && s.set(k, String(v)))
  const str = s.toString()
  return str ? `?${str}` : ''
}

export interface IssueFilter { check?: string; severity?: string; status?: string; entity_type?: string; q?: string; limit?: number }

export const useQualitySummary = () =>
  useQuery({ queryKey: ['quality-summary'], queryFn: () => get<QualitySummary>('/api/quality/summary') })
export const useQualityIssues = (f: IssueFilter) =>
  useQuery({ queryKey: ['quality-issues', f], queryFn: () => get<QaIssue[]>(`/api/quality/issues${qs({ ...f })}`), placeholderData: (x) => x })
export const usePlayerQuality = (id: string) =>
  useQuery({ queryKey: ['quality-player', id], queryFn: () => get<PlayerQuality>(`/api/quality/players/${id}`), enabled: !!id })

function useInvalidate() {
  const qc = useQueryClient()
  return () => ['quality-summary', 'quality-issues', 'quality-player'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
}

export function useSetIssueStatus() {
  const done = useInvalidate()
  return useMutation({
    mutationFn: (v: { issue_id: string; status: IssueStatus; note?: string }) =>
      send('POST', `/api/quality/issues/${v.issue_id}/status`, { status: v.status, note: v.note }),
    onSuccess: done,
  })
}

export function useAddOverride() {
  const done = useInvalidate()
  return useMutation({ mutationFn: (v: OverrideIn) => send('POST', '/api/quality/overrides', v), onSuccess: done })
}

export function useRunChecks() {
  const done = useInvalidate()
  return useMutation({ mutationFn: () => send<{ issues: number }>('POST', '/api/quality/run'), onSuccess: done })
}
