"""Shared reference text for the AI Assistant and the MCP server: glossary, data dictionary, caveats.

The glossary's core terms live in app/glossary.json (the frontend imports the same file). Area terms that
workstreams add as frontend/src/lib/glossary/<area>.ts are picked up best-effort by parsing their string fields.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

APP = Path(__file__).parent
FRONTEND_GLOSSARY = APP.parents[1] / "frontend" / "src" / "lib" / "glossary"
DEMO_SCRIPT = APP.parents[1] / "docs" / "SEAN_DEMO_SCRIPT.md"

_TERM = re.compile(r"^\s{2}(\w+):\s*\{(.*?)^\s{2}\},?", re.MULTILINE | re.DOTALL)
_FIELD = re.compile(r"(\w+):\s*'((?:[^'\\]|\\.)*)'")


def _ts_terms(path: Path) -> dict[str, dict]:
    out = {}
    for m in _TERM.finditer(path.read_text()):
        fields = {k: v.replace("\\'", "'") for k, v in _FIELD.findall(m.group(2))}
        if "title" in fields and "short" in fields:
            out[m.group(1)] = fields
    return out


@lru_cache
def glossary() -> dict[str, dict]:
    terms = json.loads((APP / "glossary.json").read_text())
    if FRONTEND_GLOSSARY.is_dir():
        for p in sorted(FRONTEND_GLOSSARY.glob("*.ts")):
            for k, v in _ts_terms(p).items():
                terms.setdefault(k, v)
    return terms


def glossary_markdown(long: bool = False) -> str:
    lines = []
    for key, t in glossary().items():
        lines.append(f"- **{t['title']}** (`{key}`, {t.get('group', '')}): {t['short']}")
        if long and t.get("long"):
            lines.append(f"  {t['long']}")
        if long and t.get("formula"):
            lines.append(f"  Formula: {t['formula']}")
    return "\n".join(lines)


# Curated data dictionary: what each main table holds and the columns people actually query.
SCHEMA: dict[str, dict] = {
    "syn_player_seasons": {
        "about": "One row per Synergy player id per season (box score, impact, role). Synergy issues a new player id per "
                 "school — join syn_player_map to collapse onto a career id.",
        "key": "player_id, season_id",
        "columns": {
            "season_year": "spring year (2026 = 2025-26)", "name": "player name", "team_id / team_name / conference": "team that season",
            "games, minutes, possessions, points": "season totals", "ppp": "points per possession (offense)",
            "usage_proxy": "share of team possessions used while on floor (0-1)",
            "off_reb, def_reb, assists, blocks, steals, turnovers": "season totals",
            "impact, off_impact, def_impact": "Synergy player impact", "wins_added": "Synergy wins added",
            "offensive_role": "Synergy archetype, e.g. ScoringBallHandler, RimFinishingBig", "height_in": "inches",
        },
    },
    "syn_player_map": {"about": "Synergy per-school player id -> career (person) id.", "key": "player_id",
                       "columns": {"career_id": "person id used across the app and in /players/<id> links"}},
    "syn_player_box": {"about": "Full box score per player-season (FG/3P/FT made/attempts, fouls, charges...).",
                       "key": "player_id, season_id", "columns": {"season_year": "spring year", "points_per_shot": "points per FGA"}},
    "syn_play_types": {"about": "Player play-type splits per season (offense and defense).",
                       "key": "player_id, season_id, play_type, defensive",
                       "columns": {"play_type": "Synergy play type (PnRBallHandler, Spotup, Post, Transition, ...)",
                                   "defensive": "true = defending that play type", "possessions": "count", "ppp": "points per possession",
                                   "time_pct": "share of the player's possessions (%)", "ppp_rank": "Synergy percentile rank"}},
    "syn_team_seasons": {"about": "Team net / offensive / defensive points per possession.", "key": "team_id, season_id",
                         "columns": {"net_ppp": "net rating", "off_ppp": "offense", "def_ppp": "defense"}},
    "syn_team_adjusted": {"about": "Synergy adjusted team stats (four factors, shot quality) per season.",
                          "key": "team_id, season_year",
                          "columns": {"offensive_/defensive_points_per_possession": "adjusted PPP",
                                      "offensive_/defensive_fg_percent_effective": "eFG%",
                                      "offensive_/defensive_turnover_percent": "TOV%", "offensive_/defensive_shot_quality": "xPPS"}},
    "syn_team_play_types": {"about": "Team play-type mix (offense + defense) per season.", "key": "team_id, season_id, play_type, defensive",
                            "columns": {"time_pct": "share of possessions (%)", "ppp": "points per possession", "efg": "eFG%"}},
    "syn_teams": {"about": "Synergy teams.", "key": "team_id", "columns": {"full_name": "e.g. South Carolina Gamecocks", "conference": "conference"}},
    "syn_seasons": {"about": "Synergy seasons.", "key": "season_id", "columns": {"name": "e.g. 2025-2026", "year": "spring year"}},
    "syn_events": {"about": "~8.5M possession events with court x/y, play type, situation flags and offensive lineup. Large: always "
                            "filter by season_id and team/player.",
                   "key": "event_id",
                   "columns": {"season_id": "join syn_seasons for the year", "offense_id / defense_id": "team ids",
                               "o_player_id / d_player_id": "Synergy per-school player ids (offense / primary defender)",
                               "play_type": "Synergy play type", "possession": "true = counts as a possession",
                               "fga, three, made, points, turnover": "outcome", "shot_x, shot_y, shot_zone, shot_dist": "shot location",
                               "shot_quality": "expected points per shot", "vs_zone, vs_press, ato, sob, eob, short_clock": "situations",
                               "lineup": "comma-separated offensive player ids"}},
    "syn_comps": {"about": "Synergy's own player comps.", "key": "player_id, season_id, category",
                  "columns": {"comp_name, comp_season, comp_league": "the comp", "score": "similarity", "rank": "1 = closest"}},
    "syn_projections": {"about": "Synergy next-season projections per player.", "key": "player_id, season_id",
                        "columns": {"points_per_possession, fg_percent, offensive_shot_quality": "projected rates"}},
    "syn_career_items": {"about": "Career rows per person, incl. AAU circuit teams, JUCO, WNBA.", "key": "career_id",
                         "columns": {"league_name, team_name": "where", "circuit": "EYBL / 3SSB / UAA when AAU"}},
    "recruits": {"about": "High-school recruiting rankings (ESPN). synergy_player_id links to college data (fuzzy match).",
                 "key": "source, class_year, name",
                 "columns": {"class_year": "HS graduating class", "rank": "ESPN rank (101 = outside top 100; 2023+ derived from grade)",
                             "grade": "ESPN 0-100 grade", "position, height_in, hometown, state, high_school": "profile",
                             "aau_program, aau_circuit": "grassroots team", "committed_school": "college commitment",
                             "synergy_player_id": "linked Synergy id (null = unlinked)", "match_score": "link confidence"}},
    "transfers": {"about": "Transfer portal entries (Synergy statuses from the 2023 cycle; earlier inferred from team changes).",
                  "key": "source, cycle_year, name, from_team",
                  "columns": {"cycle_year": "portal cycle (spring year)", "from_team / to_team": "schools",
                              "status": "entered / committed / withdrawn", "synergy_player_id": "linked player"}},
    "espn_athletes": {"about": "ESPN college athlete bios: hometown/birthplace, height.", "key": "espn_athlete_id",
                      "columns": {"city, state, country": "hometown (birthplace for non-recruits)"}},
    "espn_athlete_seasons": {"about": "ESPN athlete -> team per season (drives derived transfers).", "key": "espn_athlete_id, season_year", "columns": {}},
    "espn_teams": {"about": "ESPN teams: logo, colors, city/state.", "key": "espn_team_id", "columns": {}},
    "calibration_labels": {"about": "Staff labels for model calibration (Success / Solid / Disappointing).", "key": "player_id", "columns": {}},
    "official_rosters": {"about": "Official athletic-site rosters (SIDEARM/WMT/Presto + Wayback), 2019-20 to 2026-27. Source of truth "
                         "for class year and year-over-year rosters.", "key": "team_id, season_year, name",
                         "columns": {"class_code": "Fr / So / Jr / Sr / Gr", "redshirt": "R- label", "academic_year_raw": "label as printed",
                                     "height_in, weight, hometown, high_school, previous_school": "profile per the school",
                                     "person_id": "linked career id", "source": "site / wayback"}},
    "roster_coverage": {"about": "Which team-seasons have an official roster and from where.", "key": "team_id, season_year",
                        "columns": {"status": "found / missing", "n_players, n_linked": "counts"}},
    "staff_resolved": {"about": "Coaching staff per team-season as the app shows it: official athletics pages + manual "
                       "overrides, offseason edits dropped, gaps inferred. Use this, not official_staff (raw parse).",
                       "key": "team_id, season_year, name",
                       "columns": {"title": "as printed", "title_norm": "HC / AHC / AC / DBO / DPD / Video / GA / Strength / Trainer / Other",
                                   "coach_id": "person id across schools (join coaches)", "provenance": "page / inferred / manual",
                                   "inferred": "title or row inferred from neighbouring seasons", "is_recruiting": "title mentions recruiting"}},
    "staff_seasons": {"about": "One row per team-season: head coach and staff-data confidence (0-100) with reasons.",
                      "key": "team_id, season_year", "columns": {"confidence": "0-100", "flags": "reasons for deductions"}},
    "coaches": {"about": "One row per coach (identity resolved across schools).", "key": "coach_id",
                "columns": {"first_seen, last_seen": "spring years on a D1 staff", "head_coach_years": "seasons as HC",
                            "current_team_id, current_title_norm": "latest staff role", "needs_review": "ambiguous identity"}},
    "coach_tenures": {"about": "Stints: consecutive seasons by a coach at one school.", "key": "coach_id, team_id, start_year",
                      "columns": {"title_norm": "highest title in the stint", "prior_team_id / next_team_id": "neighbouring stints"}},
    "coach_moves": {"about": "Coaching carousel: year-over-year staff changes.", "key": "coach_id, season_year, kind",
                    "columns": {"season_year": "first season in the new role", "kind": "hire_hc / promotion / lateral / departure / new_to_d1 / returned",
                                "from_team / to_team, from_title / to_title": "the move"}},
    "coach_tree_edges": {"about": "Coaching tree: an assistant served on a head coach's staff.", "key": "head_id, assistant_id, team_id",
                         "columns": {"seasons": "seasons together", "graduated": "assistant later became a head coach"}},
    "syn_intl_competitions": {"about": "FIBA women's national-team competitions (U16-U20 + senior).", "key": "comp_id",
                              "columns": {"age_tier": "U16 / U17 / U18 / U19 / U20 / Senior", "division": "A / B / C", "region": "continent"}},
    "syn_intl_box": {"about": "Player box score per FIBA competition and season.", "key": "player_id, season_id, comp_id",
                     "columns": {"country": "national team", "games, minutes, points, ...": "totals"}},
    "intl_comp_strength": {"about": "Translation factor per FIBA competition: how production there carries over to D1.", "key": "comp_id", "columns": {}},
    "intl_players": {"about": "International players with FIBA youth stats: D1 outcome (if any) and projection.", "key": "player_id", "columns": {}},
    "syn_path_box": {"about": "Season lines outside college from Synergy: girls' grassroots circuits (Nike EYBL, Adidas, Under Armour, P32, PRO16), high school, WNBA.",
                     "key": "player_id, season_id",
                     "columns": {"level": "grassroots / high_school / pro", "league_name, season_name, team_name, division": "where (division = age group)",
                                 "games, minutes, points, fgm, fga, ...": "season totals over the games Synergy logged",
                                 "ppp, shot_quality, shot_making, offensive_role": "Synergy metrics"}},
    "syn_path_careers": {"about": "Career rows for everyone in those leagues; career_id is the person id (same as D1 player pages).", "key": "career_id, player_id, season_id",
                         "columns": {"league_abbr, team_name": "where"}},
    "syn_path_projections": {"about": "Synergy's own per-game projection for a pathways player-season.", "key": "player_id, season_id", "columns": {}},
    "syn_path_play_types": {"about": "Offensive play types for a pathways player-season.", "key": "player_id, season_id, play_type", "columns": {}},
    "path_players": {"about": "One row per person with a pathways line: D1 link, class year from age group, ESPN recruit matched by name.", "key": "person_id",
                     "columns": {"d1_player_id": "D1 person id when she has college seasons", "est_class_year": "from her age groups", "recruit_rank": "ESPN rank (name match)"}},
    "qa_issues": {"about": "Data-quality issues (conflicts between sources, unlinked recruits, duplicates...).", "key": "issue_id",
                  "columns": {"check_name": "which check", "severity": "error / warn / info", "status": "open / accepted / ignored"}},
    "overrides": {"about": "Manual corrections applied to the analytics (Data Quality page).", "key": "override_id",
                  "columns": {"entity_type, entity_id, field, value": "what was corrected"}},
    "qa_confidence": {"about": "Per-player data confidence score (0-100) from the QA checks.", "key": "entity_type, entity_id", "columns": {}},
    "meta": {"about": "Key/value: last ingest timestamps per source.", "key": "key", "columns": {}},
}

DERIVED = """Derived (computed in Python, not tables — use the tools, not SQL):
- CIS percentile (cis_pct): season value percentile among all D1 players that year (see glossary `cis`). Raw output.
- Team-Neutral Talent (tnt, tnt_pct, team_effect, tnt_reliability): impact with the team boost removed and a program prior
  for small samples (glossary `tnt`). Default basis for recruit outcomes / value over rank. Use it when comparing
  players across programs ("6 ppg at UConn vs 6 ppg at FAU").
- Staff survey (survey_items, survey_ratings tables): staff 1-5 ratings of sampled Michigan player-seasons (glossary `survey`).
- College outcome / tier / expected outcome / value over rank for recruits (glossary `outcome`, `tier`, `value_over_rank`).
- Team ranks, style tags, needs, portal fits, pipelines/geography, comps.
- Eligibility (seasons used/left, next-season status) from official rosters + Synergy: use the eligibility tools.
- Where Stars come from / players outside ESPN's top 100 / grade vs rank: use the star_sources tools."""


def schema_markdown(table: str | None = None) -> str:
    items = SCHEMA.items() if not table else [(table, SCHEMA[table])] if table in SCHEMA else []
    if not items:
        return f"Unknown table `{table}`. Known: {', '.join(SCHEMA)}"
    out = []
    for name, t in items:
        out.append(f"### {name}\n{t['about']} Key: `{t['key']}`.")
        out += [f"- `{c}`: {d}" for c, d in t["columns"].items()]
    if not table:
        out.append("\n" + DERIVED)
    return "\n".join(out)


CAVEATS = """Key caveats (say so when they matter to an answer):
- Seasons are spring years: 2026 = 2025-26. Data covers 2019-20 onward; players active before then show experience as "exp+".
- ESPN ranks for the 2023+ classes are derived from grade; everyone outside ESPN's top 100 shows as rank 101.
- Unlinked recruits (no Synergy match, ~10% of top 100) are excluded, not counted as busts. ESPN->Synergy links are fuzzy.
- Outcomes need time: 2024-2025 classes have 1-2 college seasons; steals/busts use classes with 3+ seasons.
- CIS weights are a first guess, to be calibrated with the staff survey; they likely under-credit low-usage defensive bigs.
- TNT's team adjustment is fit from transfers. It is a modest correction (≈0.035 impact per team-net point); being on a
  strong team is also treated as evidence of talent for low-minute players. `wbb validate` reports its out-of-sample accuracy.
- Synergy transfer statuses start with the 2023 cycle; earlier moves are inferred from team changes.
- On3 / 247Sports / Verbal Commits, NIL values and portal rankings are not included.
- Hometown = ESPN recruiting hometown for ranked recruits, otherwise birthplace; ~13% of players have no known origin.
- "Likely out of eligibility" is a 4+ season heuristic (no medical redshirts / COVID years / waivers).
- Needs and fit scores are rule-based; comps are descriptive similarity, not prediction; situational splits are often small samples.
- Lineups and on/off are offense-only. Event PPP reads lower than Synergy's adjusted PPP (putbacks are own possessions)."""


def demo_script() -> str:
    return DEMO_SCRIPT.read_text() if DEMO_SCRIPT.exists() else "Demo script not found."
