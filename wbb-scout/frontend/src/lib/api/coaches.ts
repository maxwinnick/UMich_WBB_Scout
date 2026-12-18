import { useQuery } from '@tanstack/react-query'

export type TitleNorm = 'HC' | 'AHC' | 'AC' | 'DBO' | 'DPD' | 'Video' | 'GA' | 'Strength' | 'Trainer' | 'Other'
export type MoveKind = 'hire_hc' | 'promotion' | 'lateral' | 'departure' | 'new_to_d1' | 'returned'

export const TITLE_LABEL: Record<TitleNorm, string> = {
  HC: 'Head coach', AHC: 'Associate HC', AC: 'Assistant', DBO: 'Operations', DPD: 'Player dev / personnel',
  Video: 'Video / analytics', GA: 'Grad assistant', Strength: 'Strength', Trainer: 'Athletic trainer', Other: 'Support',
}
export const MOVE_LABEL: Record<MoveKind, string> = {
  hire_hc: 'Head-coach hire', promotion: 'Promotion', lateral: 'Lateral move', departure: 'Left D1 staffs',
  new_to_d1: 'New to a D1 staff', returned: 'Returned',
}

export interface Coach {
  coach_id: string; name: string; first_seen: number; last_seen: number; n_schools: number; head_coach_years: number
  current_team_id: string | null; current_title: string | null; current_title_norm: TitleNorm | null; image_url: string | null
  needs_review: boolean; team_name?: string | null; team_logo?: string | null; team_color?: string | null; team_conference?: string | null
}
export interface StaffMember {
  name: string; title: string | null; title_norm: TitleNorm; is_recruiting: boolean; sort_order: number
  email: string | null; phone: string | null; image_url: string | null; bio_url: string | null; coach_id: string | null
  source: string | null; url: string | null; head_coach_years: number | null; n_schools: number | null; tenure: number | null
}
export interface Move {
  coach_id: string; name: string; season_year: number; kind: MoveKind
  from_team: string | null; to_team: string | null; from_title: TitleNorm | null; to_title: TitleNorm | null
  from_name?: string | null; to_name?: string | null; from_logo?: string | null; to_logo?: string | null
  from_color?: string | null; to_color?: string | null; from_conference?: string | null; to_conference?: string | null
  from_lat?: number | null; from_lon?: number | null; to_lat?: number | null; to_lon?: number | null
  head_coach_years?: number; image_url?: string | null
}
export interface ContinuityRow { season_year: number; staff: number; retained_pct: number | null; new: number | null; net_ppp: number | null; net_change: number | null }
export interface TeamStaff {
  team_id: string; season_year: number; seasons: number[]; staff: StaffMember[]; continuity: ContinuityRow[]; moves: Move[]
  connections: { team_id: string; coach_id: string; name: string; start_year: number; end_year: number; title_norm: TitleNorm; team_name?: string | null }[]
  team: { name: string; logo?: string | null; color?: string | null; alt_color?: string | null; conference?: string | null } | null
}
export interface TreeEdge {
  head_id: string; assistant_id: string; team_id: string; seasons: number; first_year?: number; last_year: number; graduated: boolean
  team_name?: string | null; team_color?: string | null
}
export interface Graph { root?: string; nodes: Coach[]; edges: TreeEdge[] }
export interface Tenure {
  coach_id: string; team_id: string; start_year: number; end_year: number; title_norm: TitleNorm; first_title_norm: TitleNorm
  team_name?: string | null; team_logo?: string | null; team_color?: string | null
}
export interface Follower {
  player_id: string; name: string; season_year: number; from_team_name?: string | null; to_team_name?: string | null
  title_to?: TitleNorm; cis_pct?: number | null
}
export interface CoachDetail {
  coach: Coach
  tenures: Tenure[]
  seasons: { team_id: string; season_year: number; title: string; title_norm: TitleNorm; team_name?: string | null; image_url?: string | null; url?: string | null }[]
  moves: Move[]
  served_under: (TreeEdge & { name: string; head_coach_years: number })[]
  assistants: (TreeEdge & { name: string; head_coach_years: number; current_title_norm: TitleNorm | null })[]
  players: { player_id: string; name: string; team_id: string; season_year: number; class_code: string | null; position: string | null }[]
  impact: {
    transfer_pull: Follower[]
    recruit_follow: { player_id: string; name: string; class_year: number; committed_school: string; team_id_name?: string | null; season_year: number }[]
    development: { score: number; n: number } | null
  }
}
export interface ImpactRow extends Coach { followers: number; recruit_follows: number; dev_score: number | null; dev_n: number | null; score: number }

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${r.status} ${path}`)
  return r.json()
}
const qs = (o: Record<string, string | number | boolean | undefined | null>) => {
  const s = Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&')
  return s ? `?${s}` : ''
}

export const useCoachDirectory = (q?: string, title?: string, active = true) =>
  useQuery({ queryKey: ['coaches', q, title, active], queryFn: () => get<Coach[]>(`/api/coaches${qs({ q, title, active, limit: 400 })}`) })
export const useTeamStaff = (teamId: string, season?: number) =>
  useQuery({ queryKey: ['team-staff', teamId, season], enabled: !!teamId,
    queryFn: () => get<TeamStaff>(`/api/coaches/team/${teamId}${qs({ season_year: season })}`) })
export const useCarousel = (season?: number, kind?: string) =>
  useQuery({ queryKey: ['carousel', season, kind],
    queryFn: () => get<{ season_year: number; counts: Partial<Record<MoveKind, number>>; moves: Move[] }>(`/api/coaches/carousel${qs({ season_year: season, kind })}`) })
export const useCoachSeasons = () =>
  useQuery({ queryKey: ['coach-seasons'], queryFn: () => get<{ season_year: number; teams: number; staff: number }[]>('/api/coaches/seasons') })
export const useCoachNetwork = (minTree = 3) =>
  useQuery({ queryKey: ['coach-network', minTree], queryFn: () => get<Graph>(`/api/coaches/network${qs({ min_component: minTree })}`) })
export const useCoachTree = (id: string | null, depth = 2) =>
  useQuery({ queryKey: ['coach-tree', id, depth], enabled: !!id, queryFn: () => get<Graph>(`/api/coaches/tree/${id}${qs({ depth })}`) })
export const useCoach = (id: string) =>
  useQuery({ queryKey: ['coach', id], enabled: !!id, retry: false, queryFn: () => get<CoachDetail>(`/api/coaches/${id}`) })
export interface FollowerArc extends Follower {
  coach_id: string; coach_name: string; from_team: string; to_team: string
  from_name?: string | null; to_name?: string | null; from_lat?: number | null; from_lon?: number | null; to_lat?: number | null; to_lon?: number | null
}
export const useFollowers = (season?: number, enabled = true) =>
  useQuery({ queryKey: ['followers', season], enabled: enabled && !!season, queryFn: () => get<FollowerArc[]>(`/api/coaches/followers${qs({ season_year: season })}`) })
export const useCoachImpact = () =>
  useQuery({ queryKey: ['coach-impact'], queryFn: () => get<ImpactRow[]>('/api/coaches/impact?limit=60') })

/** ESPN colors come without '#'. Falls back to a neutral token. */
export const teamColor = (c?: string | null, fallback = 'var(--mid)') => (c && /^[0-9a-f]{6}$/i.test(c) ? `#${c}` : fallback)

export const TITLE_COLOR: Record<TitleNorm, string> = {
  HC: 'var(--t-star)', AHC: 'var(--t-starter)', AC: 'var(--t-rotation)', DPD: 'var(--t-reserve)', DBO: 'var(--t-none)',
  Video: 'var(--t-none)', GA: 'var(--t-none)', Strength: 'var(--t-none)', Trainer: 'var(--t-none)', Other: 'var(--t-none)',
}
