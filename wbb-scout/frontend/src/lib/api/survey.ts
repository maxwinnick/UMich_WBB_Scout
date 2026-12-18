import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${r.status} ${path}`)
  return r.json()
}
async function post<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) })
  if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 200)}`)
  return r.json()
}

export interface TalentParams {
  ok: boolean; reason?: string; beta: number; k: number; prior_net: number; prior_min_share: number; prior_intercept: number
  pre_team_coef: number; carryover: number; n_moves: number; n_prior: number; corr_tnt: number; corr_raw_impact: number
  k_scores: Record<string, number>
}
export interface Validation {
  run_at?: string
  transfer: { split: number; n: number; n_low_minutes: number
    rows: { measure: string; next_team_neutral: number | null; next_team_cis: number | null; low_minutes_next_neutral: number | null }[] }
  stability: { n: number; rows: { measure: string; next_season: number | null }[] }
  wnba: { n: number; n_wnba?: number; rows: { measure: string; wnba_auc: number | null }[] }
  survey: SurveyAgreement
}
export interface SurveyItem {
  item_id: string; name: string; team_name: string; season_year: number; kind: string; consensus: number; mean: number
  n_raters: number; sd: number | null; cis_pct: number | null; tnt_pct: number | null; team_effect: number | null; gap: number | null
}
export interface SurveyAgreement {
  survey_id?: string; n: number; n_items?: number; n_ratings?: number; raters?: string[]; error?: string
  icc?: { icc_single: number | null; icc_average: number | null; n_items: number; n_raters: number }
  kripp_alpha?: number | null; human_ceiling?: number | null
  raters_vs_others?: { rater: string; n: number; vs_others: number | null }[]
  model?: { measure: string; spearman: number | null; vs_others?: number | null }[]
  items?: SurveyItem[]; disagreements?: SurveyItem[]
  cross_team?: { n: number; cis_rate: number | null; tnt_rate: number | null
    pairs: { name: string; program_season: number; other: string; other_season: number; staff_prefers_program: boolean; cis_agrees: boolean | null; tnt_agrees: boolean | null }[] }
}
export interface SurveyRun { survey_id: string; team_id: string; n_items: number; seed: number; note: string; created_at: string; n_raters: number; n_ratings: number }
export interface SurveyFit {
  error?: string; survey_id?: string; n_items?: number; best?: Record<string, number>; spearman?: number; current_spearman?: number | null
  cv_spearman?: number | null; cv_current_spearman?: number | null; combinations?: number; note?: string | null
  tiers?: { tier_rotation: number; tier_starter: number; tier_star: number; tier_accuracy: number }
}
export interface ImportReport { imported: number; files: { file: string; rows: number; rater: string | null; errors: string[] }[] }

export const useTalent = () => useQuery({ queryKey: ['talent'], queryFn: () => get<{ params: TalentParams | null; validation: Validation | null }>('/api/calibration/talent') })
export const useSurvey = () => useQuery({ queryKey: ['survey'], queryFn: () => get<{ runs: SurveyRun[]; agreement: SurveyAgreement }>('/api/calibration/survey') })
export const surveyExportUrl = (id: string, rater: string) => `/api/calibration/survey/${id}/export?rater=${encodeURIComponent(rater)}`
export const fitSurvey = () => post<SurveyFit>('/api/calibration/survey/fit')

export function useSurveyMutations() {
  const qc = useQueryClient()
  const inv = () => { qc.invalidateQueries({ queryKey: ['survey'] }); qc.invalidateQueries({ queryKey: ['talent'] }) }
  return {
    build: useMutation({ mutationFn: (b: { n: number; cross: number; seed: number }) => post<{ survey_id: string; n_items: number }>('/api/calibration/survey/build', b), onSuccess: inv }),
    upload: useMutation({ mutationFn: (files: Record<string, string>) => post<ImportReport>('/api/calibration/survey/import', { files }), onSuccess: inv }),
    validate: useMutation({ mutationFn: () => post<Validation>('/api/calibration/validate'), onSuccess: inv }),
  }
}
