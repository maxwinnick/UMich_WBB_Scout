-- International (FIBA national-team) women: competitions, box scores, careers, and the D1 translation model.

-- One row per FIBA Women competition definition, parsed into age tier / division / region
CREATE TABLE IF NOT EXISTS syn_intl_competitions (
    comp_id    VARCHAR PRIMARY KEY,
    comp_key   VARCHAR,          -- {league_id}:COMP:{id}, the competitionDefinitionKey filter
    name       VARCHAR,
    age_tier   VARCHAR,          -- U15 / U16 / U17 / U18 / U19 / U20 / University / Senior / Other
    division   VARCHAR,          -- A / B / C (Europe + Asia divisions; world + regional championships count as A)
    region     VARCHAR,          -- Europe / Americas / Asia / Africa / Oceania / World
    youth      BOOLEAN
);

-- Games (for team strength: margin per country per competition)
CREATE TABLE IF NOT EXISTS syn_intl_games (
    game_id VARCHAR PRIMARY KEY, season_id VARCHAR, season_year INTEGER, comp_id VARCHAR, game_date VARCHAR,
    home_team_id VARCHAR, home_team VARCHAR, away_team_id VARCHAR, away_team VARCHAR,
    home_score INTEGER, away_score INTEGER, status VARCHAR
);

-- One row per player per season per competition
CREATE TABLE IF NOT EXISTS syn_intl_box (
    player_id   VARCHAR,
    season_id   VARCHAR,
    comp_id     VARCHAR,
    season_year INTEGER,
    name        VARCHAR,
    team_id     VARCHAR,
    team_name   VARCHAR,         -- "Spain U18"
    country     VARCHAR,         -- "Spain"
    games       INTEGER,
    minutes     DOUBLE,
    possessions INTEGER,
    points      INTEGER,
    fgm INTEGER, fga INTEGER, fg3m INTEGER, fg3a INTEGER, ftm INTEGER, fta INTEGER,
    off_reb INTEGER, def_reb INTEGER, assists INTEGER, steals INTEGER, blocks INTEGER, turnovers INTEGER, fouls INTEGER,
    ppp DOUBLE,
    split       BOOLEAN,         -- re-pulled per player (see split_multi_comp)
    PRIMARY KEY (player_id, season_id, comp_id)
);
ALTER TABLE syn_intl_box ADD COLUMN IF NOT EXISTS split BOOLEAN;
-- Which (season, competition) box pulls are done, so the ingest is resumable
CREATE TABLE IF NOT EXISTS syn_intl_loads (season_id VARCHAR, comp_id VARCHAR, n INTEGER, loaded_at TIMESTAMP,
    PRIMARY KEY (season_id, comp_id));

-- Offensive play types per player-season (all FIBA Women competitions that season)
CREATE TABLE IF NOT EXISTS syn_intl_play_types (
    player_id VARCHAR, season_id VARCHAR, play_type VARCHAR, possessions INTEGER, ppp DOUBLE, time_pct DOUBLE,
    PRIMARY KEY (player_id, season_id, play_type)
);

-- Full careers (every league) of everyone who appeared for a FIBA women's national team
CREATE TABLE IF NOT EXISTS syn_intl_careers (
    career_id VARCHAR, player_id VARCHAR, season_id VARCHAR, season_name VARCHAR, season_year INTEGER,
    league_abbr VARCHAR, league_name VARCHAR, team_id VARCHAR, team_name VARCHAR,
    conference VARCHAR, division VARCHAR,
    PRIMARY KEY (career_id, player_id, season_id, team_id)
);

-- Club seasons outside the US (Synergy league "International Women") for anyone in syn_intl_careers:
-- a French prospect's pro-club line next to her national-team lines. Filled by `wbb intl clubs`.
CREATE TABLE IF NOT EXISTS syn_intl_club_box (
    player_id   VARCHAR,
    season_id   VARCHAR,
    season_name VARCHAR,         -- "2025-26"
    season_year INTEGER,         -- spring year (2025-26 -> 2026), for ordering
    league_abbr VARCHAR,         -- IW
    name        VARCHAR,
    team_name   VARCHAR,
    games       INTEGER,
    minutes     DOUBLE,
    possessions INTEGER,
    points      INTEGER,
    fgm INTEGER, fga INTEGER, fg3m INTEGER, fg3a INTEGER, ftm INTEGER, fta INTEGER,
    off_reb INTEGER, def_reb INTEGER, assists INTEGER, steals INTEGER, blocks INTEGER, turnovers INTEGER, fouls INTEGER,
    ppp DOUBLE,
    PRIMARY KEY (player_id, season_id)
);

-- Model outputs (rebuilt by `wbb intl model`)
CREATE TABLE IF NOT EXISTS intl_players (           -- one row per FIBA person (career id)
    career_id VARCHAR PRIMARY KEY, name VARCHAR, country VARCHAR, birth_year_est INTEGER,
    best_comp_id VARCHAR, best_comp VARCHAR, age_tier VARCHAR, division VARCHAR, region VARCHAR,
    last_fiba_year INTEGER, youth_minutes DOUBLE,
    pts40 DOUBLE, reb40 DOUBLE, ast40 DOUBLE, stl40 DOUBLE, blk40 DOUBLE, tov40 DOUBLE, ts DOUBLE, usage DOUBLE,
    position VARCHAR, height_in DOUBLE,
    d1_player_id VARCHAR, d1_first_year INTEGER, d1_first_team VARCHAR, d1_last_team VARCHAR, d1_seasons INTEGER,
    fresh_pct DOUBLE, outcome_pct DOUBLE, outcome_tier VARCHAR,
    status VARCHAR,                                  -- 'D1' / 'Prospect' / 'Other'; 'Senior' = senior national team only (no projection)
    proj_fresh DOUBLE, proj_fresh_lo DOUBLE, proj_fresh_hi DOUBLE,
    proj_outcome DOUBLE, proj_outcome_lo DOUBLE, proj_outcome_hi DOUBLE,
    in_training BOOLEAN, other_leagues VARCHAR
);
CREATE TABLE IF NOT EXISTS intl_comp_strength (     -- translation factor per competition
    comp_id VARCHAR PRIMARY KEY, name VARCHAR, age_tier VARCHAR, division VARCHAR, region VARCHAR,
    players INTEGER, d1_players INTEGER, d1_rate DOUBLE, effect DOUBLE,
    pts40_factor DOUBLE, ref_proj_fresh DOUBLE, mean_fresh DOUBLE, mean_outcome DOUBLE, star_rate DOUBLE
);
CREATE TABLE IF NOT EXISTS intl_similar (
    career_id VARCHAR, rank INTEGER, comp_career_id VARCHAR, distance DOUBLE,
    PRIMARY KEY (career_id, rank)
);
CREATE TABLE IF NOT EXISTS intl_model_meta (key VARCHAR PRIMARY KEY, value VARCHAR);
