import { useQuery } from '@tanstack/react-query'

export type EspnStatus = 'ESPN top 100' | 'ESPN 101+' | 'Unlisted (US)' | 'International'

export interface StarSources {
  classes: [number, number]; n_players: number; n_stars: number; outside_top100_share: number | null; power_only: boolean
  by_status: { espn_status: EspnStatus; players: number; stars: number; star_rate: number | null; share_of_stars: number }[]
  by_class: ({ class_year: number } & Record<EspnStatus, number>)[]
  note: string
}
export interface OutsidePlayer {
  player_id: string; name: string; class_year: number; espn_status: EspnStatus; espn_rank: number | null; espn_grade: number | null
  last_team: string; role: string | null; peak_conference: string | null; seasons: number; outcome_pct: number | null; tier: string
}
export interface GradeVsRank {
  n: number; n_mature: number
  spearman: { rank: number | null; grade: number | null }
  loco_mae: { rank: number | null; grade: number | null; blend: number | null }
  current_grade_weight: number
  by_grade: { grade: number; n: number; outcome: number; star_rate: number; best_rank: number; worst_rank: number }[]
  by_rank_band: { rank_band: string; n: number; outcome: number; star_rate: number; grades: string }[]
  rank_steps: { from: string; to: string; points_per_rank: number }[]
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

export const useStarSources = (power_only: boolean) =>
  useQuery({ queryKey: ['star-sources', power_only], queryFn: () => get<StarSources>(`/api/recruiting/star-sources${qs({ power_only })}`), placeholderData: (x) => x })
export const useOutsideTop100 = (p: { class_year?: number; status?: string; min_tier?: string; power_only?: boolean; limit?: number }, enabled = true) =>
  useQuery({ queryKey: ['outside-top100', p], enabled, queryFn: () => get<OutsidePlayer[]>(`/api/recruiting/outside-top100${qs(p)}`), placeholderData: (x) => x })
export const useGradeVsRank = () =>
  useQuery({ queryKey: ['grade-vs-rank'], queryFn: () => get<GradeVsRank>('/api/recruiting/grade-vs-rank') })
