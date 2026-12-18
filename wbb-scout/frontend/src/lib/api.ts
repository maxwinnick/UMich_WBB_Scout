import { useQuery } from '@tanstack/react-query'

export type Tier = 'Star' | 'Starter' | 'Rotation' | 'Reserve' | 'No D1 record' | 'Unlinked'

export interface Recruit {
  synergy_player_id: string | null
  page_id?: string | null          // her D1 page, or her prospect page when she has no college seasons
  circuit_ppg?: number | null; circuit_year?: number | null; circuit_league?: string | null
  name: string
  class_year: number
  rank: number
  grade?: number | null
  stars?: number | null
  position: string | null
  height_in: number | null
  hometown?: string | null
  state: string | null
  high_school?: string | null
  aau_program?: string | null
  aau_circuit?: string | null
  committed_school: string | null
  final_team?: string | null
  college_role: string | null
  region?: string | null
  exposure_hub?: string | null
  outcome_pct: number | null
  peak_pct?: number | null
  expected_pct: number | null
  value_over_rank: number | null
  tier: Tier
}

export interface Group { group: string; mean: number; count: number; se: number }

export interface Overview {
  source: 'demo' | 'live' | 'empty'
  kpis: {
    recruits: number; linked: number; classes: number[]; rank_outcome_spearman: number | null
    top25_star_rate: number; outside50_starter_rate: number; transfers_tracked: number
  }
  scatter: Recruit[]; steals: Recruit[]; busts: Recruit[]; mature_through_class: number
  by_role: Group[]; by_region: Group[]; by_division: Group[]; by_hub: Group[]; by_circuit: Group[]; by_position: Group[]
}

export interface Transfer {
  player_id: string; name: string; cycle_year: number
  from_team: string; to_team: string; from_conference: string | null; to_conference: string | null
  role: string | null; height_in: number | null
  pre_ppp: number | null; post_ppp: number | null; pre_usage: number | null
  pre_cis_pct: number | null; post_cis_pct: number | null
  delta_ppp: number | null; delta_cis_pct: number | null
  move: 'Step up' | 'Lateral' | 'Step down'
  outcome: 'Translated' | 'Held steady' | 'Struggled' | 'Pending'
}

export interface TransfersResp {
  rows: Transfer[]
  by_role: Group[]
  by_usage: { usage_band: string; move: string; mean: number; count: number }[]
}

export interface PlayerResp {
  name: string
  recruit: Recruit | null
  seasons: {
    season_year: number; team_name: string; conference: string; games: number; minutes: number
    ppp: number; usage_proxy: number | null; impact: number; wins_added: number; cis_pct: number
    offensive_role: string | null; points: number; possessions: number
    tnt?: number | null; tnt_pct?: number | null; team_effect?: number | null; tnt_reliability?: number | null
    net_c?: number | null; michigan_impact?: number | null
  }[]
  talent_beta?: number | null
  play_types: { play_type: string; possessions: number; ppp: number; time_pct: number }[]
  transfers: Transfer[]
}

export interface Status {
  data_source: 'demo' | 'live' | 'empty'
  synergy_configured: boolean
  meta: Record<string, string>
  counts: Record<string, number>
  capabilities?: { name: string; label: string; what: string; pages: string[]; rows: Record<string, number>; state: 'ready' | 'partial' | 'missing'; command: string }[]
  freshness?: { current_season: number; through_season: number | null; covers_current_season: boolean; updated_at: string | null }
  home_team?: { team_id: string; name: string; short_name: string; conference: string | null }
  role?: 'admin' | 'staff'      // staff copies hide setup, data-quality and model-tuning pages
  version?: string
}

export interface Filters { class_years: number[]; roles: string[]; regions: string[]; cycle_years: number[] }

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${r.status} ${path}`)
  return r.json()
}

const qs = (p: Record<string, string | number | undefined | null>) => {
  const s = new URLSearchParams()
  Object.entries(p).forEach(([k, v]) => v !== undefined && v !== null && v !== '' && s.set(k, String(v)))
  const str = s.toString()
  return str ? `?${str}` : ''
}

export const useStatus = () => useQuery({ queryKey: ['status'], queryFn: () => get<Status>('/api/status') })
export const useOverview = () => useQuery({ queryKey: ['overview'], queryFn: () => get<Overview>('/api/overview') })
export const useFilters = () => useQuery({ queryKey: ['filters'], queryFn: () => get<Filters>('/api/filters') })
export const useRecruits = (p: { class_year?: number; role?: string; region?: string; q?: string; sort?: string }) =>
  useQuery({ queryKey: ['recruits', p], queryFn: () => get<Recruit[]>(`/api/recruits${qs(p)}`), placeholderData: (x) => x })
export const useTransfers = (p: { cycle_year?: number; move?: string; role?: string }) =>
  useQuery({ queryKey: ['transfers', p], queryFn: () => get<TransfersResp>(`/api/transfers${qs(p)}`), placeholderData: (x) => x })
export const usePlayer = (id: string) =>
  useQuery({
    queryKey: ['player', id], queryFn: () => get<PlayerResp>(`/api/players/${id}`),
    // "no D1 seasons" is an answer, not a failure: retrying it only delays the international page
    retry: (n, e) => !String((e as Error)?.message).startsWith('404') && n < 3,
  })

// ---- Teams ---------------------------------------------------------------

export interface TeamRow {
  team_id: string; full_name: string; conference: string | null
  net_ppp: number | null; net_rank: number | null; off_rank: number | null; def_rank: number | null
  pace: number | null; three_rate: number | null; tags: string[]
}
export interface TeamsResp { seasons: number[]; season_year: number | null; teams: TeamRow[] }

export interface PlayTypeRow {
  play_type: string; label: string; share: number; d1_share: number; ppp: number; d1_ppp: number
  freq_pct: number; eff_pct: number; possessions: number
}
export interface RosterRow {
  player_id: string; name: string; role: string | null; minutes: number; usage: number | null; ppp: number | null
  cis_pct: number | null; exp: number; exp_unknown: boolean; status: string; destination: string | null
  // official rosters + eligibility engine (null when she isn't on an official roster that season)
  class_official?: string | null; eligibility_left?: number | null; eligibility_evidence?: string[]
}
export interface Need { skill: string; lost_share: number; emphasis: number; need_score: number; who: string[] }
export interface Incoming {
  player_id: string | null; name: string; kind: string; from: string | null; role: string | null
  minutes_next?: number; cis_pct_next?: number; minutes_prev?: number; cis_pct_prev?: number; espn_rank?: number
}
export interface TeamDetail {
  team: {
    team_id: string; name: string; conference: string; season_year: number
    net_ppp: number; off_ppp: number; def_ppp: number; net_rank: number; off_rank: number; def_rank: number; n_teams: number
    pace: number; pace_pct: number; three_rate: number; three_rate_pct: number; ft_rate: number; ft_rate_pct: number
    tags: string[]
  }
  offense: PlayTypeRow[]; defense: PlayTypeRow[]
  roster: RosterRow[]; continuity: number | null; projected: boolean
  needs: Need[]; incoming: Incoming[]
  history: { season_year: number; net_ppp: number; net_rank: number; off_rank: number; def_rank: number; pace: number; three_rate: number }[]
  seasons: number[]
}
export interface Fit {
  player_id: string; name: string; from_team: string; from_conference: string | null; status: string
  committed_to: string | null; role: string | null; minutes: number; usage: number | null; ppp: number | null
  cis_pct: number | null; fit: number; score: number; step_up: boolean; fills: string[]
}

export const useTeams = (season_year?: number) =>
  useQuery({ queryKey: ['teams', season_year], queryFn: () => get<TeamsResp>(`/api/teams${qs({ season_year })}`), placeholderData: (x) => x })
export const useTeam = (id: string, season_year?: number) =>
  useQuery({ queryKey: ['team', id, season_year], queryFn: () => get<TeamDetail>(`/api/teams/${id}${qs({ season_year })}`), placeholderData: (x) => x })
export const useFits = (id: string, season_year: number | undefined, available_only: boolean) =>
  useQuery({
    queryKey: ['fits', id, season_year, available_only],
    queryFn: () => get<Fit[]>(`/api/teams/${id}/fits${qs({ season_year, available_only: available_only ? 'true' : undefined })}`),
    placeholderData: (x) => x,
  })

// ---- Deep analytics --------------------------------------------------------

import type { Bin, Shot, ZoneRow } from '../components/Court'

export interface Split { label: string; n: number; value: number | null; unit: 'ppp' | 'pps' | 'pct' }
export interface PlayerDeep {
  seasons: number[]; season_year: number | null
  shots: Shot[]; bins: Bin[]; zones: ZoneRow[]
  shot_making: { fga: number; pps: number | null; xpps: number | null; making: number | null }
  splits: Split[]
  games: { game_date: string; opp: string; poss: number; pts: number; fga: number; fgm: number; fg3m: number; tov: number }[]
  defense: { total: { poss: number; ppp: number | null; fg: number | null; tov: number | null; d1_ppp: number | null } | null
             by_play_type: { play_type: string; poss: number; ppp: number | null }[] }
  play_types: { play_type: string; defensive: boolean; poss: number; ppp: number | null; time_pct: number | null; ppp_rank: number | null }[]
  rates: { label: string; value: number | null; pct: number | null; lower_better: boolean }[]
  projection: Record<string, number | string> | null
}
export interface Comp {
  player_id: string; name: string; team: string; season_year: number; role: string | null; cis_pct: number | null
  similarity: number; after: { seasons: number; best_cis_pct: number; next_team: string } | null
}
export interface CompsResp {
  historical: Comp[]; current: Comp[]
  synergy: { category: string; comps: { comp_name: string; comp_season: string; comp_league: string; score: number; rank: number; comp_person: string }[] }[]
}
export interface TeamDeep {
  season_year: number
  zones_off: ZoneRow[]; zones_def: ZoneRow[]; bins_off: Bin[]; bins_def: Bin[]
  splits_off: Split[]; splits_def: Split[]
  factors: { label: string; off: number; off_pct: number; def: number; def_pct: number; d1: number }[]
  defense_usage: { zone_rate: number | null; zone_pct: number | null; press_rate: number | null; press_pct: number | null }
  lineups: { players: string[]; poss: number; ppp: number | null; efg: number | null; tov: number | null }[]
  on_off: { name: string; on_poss: number; on_ppp: number | null; off_poss: number; off_ppp: number | null; diff: number | null }[]
  games: { game_date: string; opp: string; opp_id: string; poss: number; pts: number; opp_poss: number | null; opp_pts: number | null }[]
}

export const usePlayerDeep = (id: string, season_year?: number) =>
  useQuery({ queryKey: ['pdeep', id, season_year], queryFn: () => get<PlayerDeep>(`/api/players/${id}/deep${qs({ season_year })}`), placeholderData: (x) => x })
export const useComps = (id: string, season_year?: number | null) =>
  useQuery({ queryKey: ['comps', id, season_year], enabled: !!season_year,
             queryFn: () => get<CompsResp>(`/api/players/${id}/comps${qs({ season_year })}`) })
export const useTeamDeep = (id: string, season_year?: number) =>
  useQuery({ queryKey: ['tdeep', id, season_year], queryFn: () => get<TeamDeep>(`/api/teams/${id}/deep${qs({ season_year })}`), placeholderData: (x) => x })

// ---- Pipelines & calibration --------------------------------------------------

import { useMutation, useQueryClient } from '@tanstack/react-query'

export interface GeoRow {
  area: string; label?: string; players: number; rotation: number; starters: number; stars: number; wnba: number
  espn_ranked: number; top100: number; value_over_rank: number | null; in_state: number | null; miles: number | null
  lat: number | null; lon: number | null; unranked_stars: number; star_rate: number | null
}
export interface AreaDetail {
  area: string; label?: string; level: string; n: number; in_state: number | null; median_miles: number | null
  players: { player_id: string; name: string; city: string | null; home_state: string | null; metro: string | null; first_team: string; last_team: string
             first_year: number; seasons: number; peak_pct: number; star: boolean; wnba: boolean; rank: number | null; class_year: number | null
             value_over_rank: number | null; aau_program: string | null; aau_circuit: string | null; role: string | null; height_in: number | null }[]
  destinations: { team_id: string; team: string; conference: string; players: number; stars: number }[]
  high_schools: { high_school: string; players: number; stars: number; best_rank: number | null }[]
  aau: { aau_program: string; aau_circuit: string; players: number; stars: number }[]
  metros: { metro: string; players: number; stars: number }[]
}
export interface TeamPipeline {
  team: { name: string; city: string; state: string; lat: number; lon: number; logo: string | null; color: string | null } | null
  n_players: number; known: number; in_state: number | null; median_miles: number | null; intl_share: number | null
  by_state: { home_state: string; players: number; stars: number }[]
  by_metro: { metro: string; players: number; stars: number; lat: number; lon: number }[]
  by_country: { country: string; players: number }[]
  circuits: { aau_circuit: string; players: number }[]
  classes: { class_year: number; signees: number; avg_rank: number; best_rank: number; avg_value: number | null }[]
  development: { mean_value_over_rank: number; n: number; rank: number | null; of: number | null } | null
  transfers_in: { team_id: string; team: string; conference: string; players: number }[]
  transfers_out: { team_id: string; team: string; conference: string; players: number }[]
  players: AreaDetail['players']
}
export interface AauRow { aau_program: string; aau_circuit: string; players: number; stars: number; starters: number; wnba: number
                          top100: number; value_over_rank: number | null; home_metro: string | null; power_share: number }

export type Settings = Record<string, number>
export interface Evaluation {
  settings: Settings
  labels: { n: number; spearman: number | null; accuracy: number | null
            rows: { player_id: string; name: string; label: string; note: string; outcome_pct: number | null; model_tier: string; agree: boolean }[] }
  rank_spearman?: number | null; tiers?: Record<string, number>
  by_role?: { college_role: string; mean: number; count: number }[]
  steals?: { synergy_player_id: string; name: string; class_year: number; rank: number; outcome_pct: number; value_over_rank: number; college_role: string }[]
  misses?: Evaluation['steals']
  movers?: { player_id: string; name: string; delta: number }[]
}
export interface CalibrationResp {
  defaults: Settings; evaluation: Evaluation
  suggestions: { player_id: string; name: string; class_year: number; rank: number; committed_school: string; final_team: string; college_role: string; outcome_pct: number; tier: string }[]
}

async function post<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) })
  if (!r.ok) throw new Error(`${r.status} ${path}`)
  return r.json()
}

export const useGeo = (level: string, since?: number) =>
  useQuery({ queryKey: ['geo', level, since], queryFn: () => get<GeoRow[]>(`/api/geo${qs({ level, since })}`), placeholderData: (x) => x })
export const useArea = (level: string, area: string | null) =>
  useQuery({ queryKey: ['area', level, area], enabled: !!area, queryFn: () => get<AreaDetail>(`/api/geo/${level}/${encodeURIComponent(area!)}`) })
export const useTeamPipeline = (id: string) =>
  useQuery({ queryKey: ['tpipe', id], queryFn: () => get<TeamPipeline>(`/api/teams/${id}/pipeline`) })
export const useAau = (circuit?: string) =>
  useQuery({ queryKey: ['aau', circuit], queryFn: () => get<AauRow[]>(`/api/aau${qs({ circuit })}`) })

export const useCalibration = () => useQuery({ queryKey: ['calibration'], queryFn: () => get<CalibrationResp>('/api/calibration') })
export const previewSettings = (s: Settings) => post<Evaluation>('/api/calibration/preview', s)
export const fitSettings = () => post<{ best?: Settings; spearman?: number; current_spearman?: number | null; combinations?: number; note?: string | null; error?: string; n_labels?: number }>('/api/calibration/fit')
export const searchPlayers = (q: string) => get<{ player_id: string; name: string; team: string; last_year: number; peak: number }[]>(`/api/calibration/search${qs({ q })}`)

export function useCalibrationMutations() {
  const qc = useQueryClient()
  const invalidate = () => qc.invalidateQueries()
  return {
    label: useMutation({ mutationFn: (b: { player_id: string; name: string; label: string | null; note?: string }) => post('/api/calibration/label', b),
                         onSuccess: () => qc.invalidateQueries({ queryKey: ['calibration'] }) }),
    apply: useMutation({ mutationFn: (s: Settings) => post<Settings>('/api/calibration/apply', s), onSuccess: invalidate }),
    reset: useMutation({ mutationFn: () => post<Settings>('/api/calibration/reset'), onSuccess: invalidate }),
  }
}
