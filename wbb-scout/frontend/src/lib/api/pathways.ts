import { useQuery } from '@tanstack/react-query'

export type PathLevel = 'grassroots' | 'high_school' | 'pro' | 'college' | 'juco' | 'club'

/** One league season of a player outside college (Synergy): a circuit summer, a high-school season, a WNBA year. */
export interface PathLine {
  level: PathLevel; league_abbr: string; league_name: string; season_name: string; season_year: number
  team_name: string | null; division: string | null
  tier: string | null        // governing body for college lines: "NCAA Division I", "NAIA", ...
  in_d1_log: boolean         // a D1 season her player page already shows in full
  games: number; minutes: number; points: number; rebounds: number; assists: number; steals: number; blocks: number
  turnovers: number; fgm: number; fga: number; fg3m: number; fg3a: number; ftm: number; fta: number
  possessions: number | null; ppp: number | null; shot_quality: number | null; shot_making: number | null
  offensive_role: string | null; ts: number | null
  proj_points: number | null; proj_ppp: number | null; proj_fg3_pct: number | null
}
export interface PathPlayType {
  play_type: string; possessions: number; points: number | null; ppp: number | null; time_pct: number | null
  ppp_rank: number | null; fgm: number | null; fga: number | null
}
export interface PathPlayer {
  person_id: string; name: string; d1_player_id: string | null; levels: string
  last_league: string | null; last_team: string | null; last_division: string | null; last_year: number | null
  seasons: number; games: number; est_class_year: number | null
  recruit_class_year: number | null; recruit_rank: number | null; recruit_name: string | null
}
/** `headline` = her latest season with at least five logged games (the newest line when none has five). */
export interface PathComp { category: string; rank: number; comp_player_id: string | null; comp_name: string; comp_league: string | null; comp_season: string | null; score: number | null }
export interface PathProfile { player: PathPlayer; lines: PathLine[]; headline: PathLine; comps: PathComp[]; play_types: PathPlayType[]; play_types_of: string }

/** Pathways profile by person id, D1 person id or any Synergy player id; null when she has no such line. */
export const usePathways = (key: string | undefined) =>
  useQuery({
    queryKey: ['pathways-player', key], enabled: !!key, retry: false,
    queryFn: async () => {
      const r = await fetch(`/api/pathways/players/${encodeURIComponent(key!)}`)
      if (!r.ok) throw new Error(`${r.status} pathways`)
      return (await r.json()) as PathProfile | null
    },
  })
