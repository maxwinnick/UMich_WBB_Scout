import { useQuery } from '@tanstack/react-query'
import type { Tier } from '../api'

/** Senior = senior national team only: findable and has a page, but no youth minutes and so no projection. */
export type IntlStatus = 'Prospect' | 'D1' | 'Other' | 'Senior'

export interface IntlCompetition {
  comp_id: string; name: string; age_tier: string; division: string; region: string
  players: number; d1_players: number; d1_rate: number; effect: number | null; pts40_factor: number | null
  ref_proj_fresh: number | null; mean_fresh: number | null; mean_outcome: number | null; star_rate: number | null
}
export interface IntlPlayer {
  career_id: string; name: string; country: string | null; status: IntlStatus
  best_comp_id: string; best_comp: string; age_tier: string; division: string; region: string
  last_fiba_year: number; birth_year_est: number | null; youth_minutes: number; position: 'G' | 'W' | 'F' | null; height_in: number | null
  pts40: number | null; reb40: number | null; ast40: number | null; stl40: number | null; blk40: number | null; tov40: number | null
  ts: number | null; usage: number | null
  proj_fresh: number | null; proj_fresh_lo: number | null; proj_fresh_hi: number | null
  proj_outcome: number | null; proj_outcome_lo: number | null; proj_outcome_hi: number | null
  d1_player_id: string | null; d1_first_year: number | null; d1_first_team: string | null; d1_last_team: string | null
  d1_seasons: number | null; fresh_pct: number | null; outcome_pct: number | null; outcome_tier: Tier | null
  in_training: boolean; other_leagues: string | null
}
export interface IntlLine {
  season_year: number; comp: string; age_tier: string; division: string; team_name: string | null
  games: number; minutes: number; points: number; rebounds: number; assists: number; steals: number; blocks: number
  turnovers: number; fgm: number; fga: number; fg3m: number; fg3a: number; ftm: number; fta: number
  ts: number | null; pts40: number | null
}
/** A club season outside the US (Synergy "International Women"). */
export interface IntlClubLine {
  season_name: string; season_year: number | null; league_abbr: string; team_name: string | null
  games: number; minutes: number; points: number; rebounds: number; assists: number; steals: number; blocks: number
  turnovers: number; fgm: number; fga: number; fg3m: number; fg3a: number; ftm: number; fta: number
  ppp: number | null; ts: number | null; pts40: number | null
}
export interface IntlProfile {
  player: IntlPlayer; lines: IntlLine[]; similar: (IntlPlayer & { rank: number; distance: number })[]; club?: IntlClubLine[]
}
/** One hit of the app-wide player search; `href` is the page it opens. */
export interface SearchHit { kind: 'd1' | 'intl' | 'path' | 'recruit'; id: string; name: string; detail: string; href: string; level?: string }
interface Validation {
  n: number; mae: number; rmse: number; baseline_mae: number; r2: number; spearman: number
  mae_by_season: Record<string, number>; resid_p10: number; resid_p90: number
  calibration: { pred: number; actual: number; n: number }[]; bias_usa?: number | null; bias_intl?: number | null
}
export interface IntlSummary {
  training_rows?: number; training_players?: number; usa_training_players?: number
  model?: { kind: string; alpha: number; country_effects: boolean; trials: Record<string, number | null> }
  fresh_pct?: Validation; outcome_pct?: Validation; coefficients?: Record<string, number>
  overall_pts40_factor?: number; people?: Record<IntlStatus, number>; fiba_people?: number; linked_d1?: number; built_at?: string
  data: { box_rows: number; fiba_player_ids: number; youth_competitions: number; first_year: number; last_year: number }
}
export interface IntlFilters {
  countries: string[]; age_tiers: string[]; competitions: { comp_id: string; name: string }[]; positions: string[]; regions: string[]
}

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${r.status} ${path}`)
  return r.json()
}
const qs = (p: Record<string, string | number | boolean | undefined | null>) => {
  const s = new URLSearchParams()
  Object.entries(p).forEach(([k, v]) => v !== undefined && v !== null && v !== '' && s.set(k, String(v)))
  const str = s.toString()
  return str ? `?${str}` : ''
}

export const useIntlSummary = () =>
  useQuery({ queryKey: ['intl-summary'], queryFn: () => get<IntlSummary>('/api/intl/summary') })
export const useIntlCompetitions = () =>
  useQuery({ queryKey: ['intl-competitions'], queryFn: () => get<IntlCompetition[]>('/api/intl/competitions') })
export const useIntlFilters = () =>
  useQuery({ queryKey: ['intl-filters'], queryFn: () => get<IntlFilters>('/api/intl/filters') })
export const useIntlProspects = (p: { status?: string; comp_id?: string; age_tier?: string; country?: string; position?: string; limit?: number; q?: string }) =>
  useQuery({ queryKey: ['intl-prospects', p], queryFn: () => get<IntlPlayer[]>(`/api/intl/prospects${qs(p)}`), placeholderData: (x) => x })
/** FIBA profile by career id or D1 player id; null when the player has no FIBA data. */
export const useIntlPlayer = (key: string | undefined) =>
  useQuery({
    queryKey: ['intl-player', key], enabled: !!key, retry: false,
    queryFn: () => get<IntlProfile | null>(`/api/intl/players/${encodeURIComponent(key!)}`),
  })

/** Players by name across D1, FIBA and unlinked recruits. */
export const usePlayerSearch = (q: string) =>
  useQuery({
    queryKey: ['player-search', q], enabled: q.trim().length >= 2, placeholderData: (x) => x,
    queryFn: () => get<SearchHit[]>(`/api/search${qs({ q: q.trim(), limit: 8 })}`),
  })
