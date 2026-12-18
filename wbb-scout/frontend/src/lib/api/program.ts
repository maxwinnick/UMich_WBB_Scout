import { useQuery } from '@tanstack/react-query'
import type { TitleNorm } from './coaches'

export interface StaffSeason {
  team_id: string; season_year: number; hc_coach_id: string | null; hc_name: string | null
  confidence: number; flags: string | null; source: string | null
}
export interface StaffLane {
  coach_id: string; name: string; image_url: string | null; head_coach_years: number | null
  cells: { season_year: number; title_norm: TitleNorm; title: string | null; inferred: boolean }[]
}
export interface RosterCell {
  season_year: number; minutes: number; cis_pct: number | null; role: string | null
  next: 'stayed' | 'transferred' | 'left_d1'; next_team: string | null; followed: string | null
  entry?: { kind: 'transfer_in' | 'new_to_d1'; from: string | null; with: string | null }
}
export interface RosterLane { player_id: string; name: string; first: number; minutes: number; cells: RosterCell[] }
export interface Departure { player_id: string; name: string; status: RosterCell['next']; minutes: number; cis_pct: number | null; to: string | null; followed: string | null }
export interface Arrival { player_id: string; name: string; kind: 'transfer_in' | 'new_to_d1'; minutes: number; cis_pct: number | null; from: string | null; with: string | null }
export interface Transition {
  season_year: number; hc_change: boolean; hc_coach_id: string; hc_name: string; hc_coach_id_prev: string; hc_name_prev: string
  change_confidence: number
  retention: number | null; minutes_returning: number | null; transferred: number | null; followed_old: number | null
  transfers_in: number | null; came_with_coach: number | null; new_to_d1: number | null; left_d1: number | null; stayed: number | null
  mix_shift: number | null; d_pace: number | null; d_three_rate: number | null; d_net_ppp: number | null; d_ft_rate: number | null
  base_retention: number | null; base_minutes_returning: number | null; base_transferred: number | null; base_transfers_in: number | null
  base_mix_shift: number | null; base_d_pace: number | null; base_d_net_ppp: number | null; base_mix_p90: number | null
  old_hc_to_name: string | null; old_hc_to_title: string | null; new_hc_from_name: string | null; new_hc_kind: string | null
  departures: Departure[]; arrivals: Arrival[]
  play_types: { play_type: string; before: number; after: number; delta: number }[]
}
export interface Program {
  team: { team_id: string; name: string; conference?: string | null; logo?: string | null; color?: string | null; alt_color?: string | null }
  seasons: StaffSeason[]; staff: StaffLane[]; roster: RosterLane[]; transitions: Transition[]
}
export interface LeagueChange {
  team_id: string; team_id_name: string; season_year: number; hc_coach_id: string; hc_name: string
  hc_coach_id_prev: string; hc_name_prev: string; change_confidence: number
  retention: number | null; minutes_returning: number | null; transferred: number | null; followed_old: number | null
  transfers_in: number | null; came_with_coach: number | null; mix_shift: number | null; d_pace: number | null; d_net_ppp: number | null
  old_hc_to_name: string | null; new_hc_from_name: string | null; new_hc_kind: string | null
}
export interface LeagueChanges {
  season_year: number; seasons: number[]; changes: LeagueChange[]
  baseline: { retention: number | null; minutes_returning: number | null; transferred: number | null; transfers_in: number | null; mix_shift: number | null; d_pace: number | null; d_net_ppp: number | null; n: number }
  kept: { team_id: string; retention: number | null; mix_shift: number | null }[]
}
export interface PlayerCoachSeason {
  season_year: number; team_id: string; team_name: string; minutes: number; cis_pct: number | null
  offensive_role: string | null; hc_coach_id: string | null; hc_name: string | null; confidence: number | null
}

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${r.status} ${path}`)
  return r.json()
}

export const useProgram = (teamId?: string) =>
  useQuery({ queryKey: ['program', teamId], enabled: !!teamId, queryFn: () => get<Program>(`/api/program/${teamId}`) })
export const useLeagueChanges = (season?: number) =>
  useQuery({ queryKey: ['league-changes', season], placeholderData: (x) => x,
    queryFn: () => get<LeagueChanges>(`/api/program/changes${season ? `?season_year=${season}` : ''}`) })
export const usePlayerCoaches = (id?: string | null) =>
  useQuery({ queryKey: ['player-coaches', id], enabled: !!id, retry: false,
    queryFn: () => get<{ player_id: string; name: string; seasons: PlayerCoachSeason[] }>(`/api/program/player/${id}`) })
