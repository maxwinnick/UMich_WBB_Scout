import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

export interface HomeTeam { team_id: string; name: string; short_name: string; conference: string | null }
export interface StaffMember {
  coach_id: string; name: string; title: string | null; title_norm: string; image_url: string | null
  ballot: number; rated: number; schools: number
}
/** One player-season a coach was on staff for. Box-score context only: no model scores, so they cannot anchor her. */
export interface BallotItem {
  player_id: string; name: string; season_year: number; team_id: string; team_name: string; her_title: string
  games: number; mpg: number | null; ppg: number | null; rpg: number | null; apg: number | null
  rating: number | null; offense: number | null; defense: number | null; talent: number | null
  confidence: number | null; notes: string | null
}
/** The answers a coach gives for one player-season. Each is saved on its own. */
export type Answers = Partial<Pick<BallotItem, 'rating' | 'offense' | 'defense' | 'talent' | 'confidence' | 'notes'>>
export interface Ballot { coach_id: string; name: string; rubric: string[]; items: BallotItem[] }
export interface StaffResults {
  n_ratings: number; n_items: number; n_shared?: number; vs_output?: number | null; vs_talent?: number | null; shared_spread?: number | null
  raters: { coach_id: string; name: string; n: number; mean: number; schools: number; vs_output: number | null; vs_talent: number | null }[]
  by_score?: Record<'rating' | 'offense' | 'defense' | 'talent', { n: number; vs_model: number | null; model: string }>
  disagreements: { player_id: string; name: string; team_name: string; season_year: number; staff: number; model_pct: number | null; gap: number; n_raters: number }[]
}

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${r.status} ${path}`)
  return r.json()
}

export const useStaff = () => useQuery({ queryKey: ['staff-ratings', 'staff'], queryFn: () => get<StaffMember[]>('/api/staff-ratings/staff') })
export const useBallot = (coachId: string | undefined) =>
  useQuery({ queryKey: ['staff-ratings', 'ballot', coachId], enabled: !!coachId, queryFn: () => get<Ballot>(`/api/staff-ratings/ballot/${coachId}`) })
export const useStaffResults = () => useQuery({ queryKey: ['staff-ratings', 'results'], queryFn: () => get<StaffResults>('/api/staff-ratings/results') })

/** Save one or more answers for a player-season (null clears one). The ballot updates at once; the server copy follows. */
export function useRate(coachId: string | undefined) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (v: { item: BallotItem; set: Answers }) => {
      const r = await fetch(`/api/staff-ratings/ballot/${coachId}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ player_id: v.item.player_id, season_year: v.item.season_year, team_id: v.item.team_id, ...v.set }),
      })
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? 'Unable to save. Check that WBB Scout is still running, then try again.')
    },
    onMutate: (v) => {
      const key = ['staff-ratings', 'ballot', coachId]
      const prev = qc.getQueryData<Ballot>(key)
      if (prev) qc.setQueryData<Ballot>(key, { ...prev, items: prev.items.map((i) =>
        i.player_id === v.item.player_id && i.season_year === v.item.season_year && i.team_id === v.item.team_id ? { ...i, ...v.set } : i) })
      return { prev, key }
    },
    onError: (_e, _v, ctx) => { if (ctx?.prev) qc.setQueryData(ctx.key, ctx.prev) },
    onSettled: () => { void qc.invalidateQueries({ queryKey: ['staff-ratings', 'staff'] }); void qc.invalidateQueries({ queryKey: ['staff-ratings', 'results'] }) },
  })
}
