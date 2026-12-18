import { useQuery } from '@tanstack/react-query'

export interface RosterSeason {
  season_year: number; team_id: string | null; team: string | null; number?: string | null; position?: string | null
  height_in?: number | null; academic_year_raw?: string | null; class_code?: string | null; redshirt?: boolean | null
  hometown?: string | null; high_school?: string | null; previous_school?: string | null
  source?: 'site' | 'wayback' | null; url?: string | null
  on_roster: boolean; games: number | null; seasons_used: number | null; eligibility_left: number | null
  status_next: string | null; next_team: string | null; evidence: string[]
}
export interface RosterHistory {
  person_id: string; entry_year: number | null; entry_source: string | null; covid: boolean | null; seasons: RosterSeason[]
}
export interface CoverageRow {
  team_id: string; team: string | null; conference: string | null; season_year: number
  status: 'found' | 'missing' | 'blocked' | 'error'; source: 'site' | 'wayback' | null; url: string | null
  parser: string | null; n_players: number | null; n_linked: number | null; note: string | null
}
export interface CoverageSummary {
  team_seasons: number; found: number; coverage_pct: number; players: number; linked_pct: number
  linked_pct_synergy_seasons: number
  by_season: { season_year: number; teams: number; found: number; site: number; wayback: number; players: number; linked: number; linked_pct: number; d1_teams: number }[]
}
export interface Conflict {
  person_id: string; name: string; team: string | null; season_year: number; field: string
  official: string | number | null; other: string | number | null; other_source: string; detail: string; severity: string
}

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${r.status} ${path}`)
  return r.json()
}

export const useRosterHistory = (playerId: string) =>
  useQuery({ queryKey: ['roster-history', playerId], retry: false,
    queryFn: () => get<RosterHistory>(`/api/rosters/player/${playerId}`) })
export const useRosterCoverage = () =>
  useQuery({ queryKey: ['roster-coverage'], queryFn: () => get<{ summary: CoverageSummary; team_seasons: CoverageRow[] }>('/api/rosters/coverage') })
export const useRosterConflicts = (field?: string) =>
  useQuery({ queryKey: ['roster-conflicts', field], queryFn: () => get<Conflict[]>(`/api/rosters/conflicts${field ? `?field=${field}` : ''}`) })
