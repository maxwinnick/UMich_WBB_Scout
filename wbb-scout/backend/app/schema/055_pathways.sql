-- Pathways: Synergy leagues before and after college for girls / women.
--   grassroots   Nike Girls EYBL, Adidas Girls, Under Armour Girls, New Balance P32, Puma PRO16, exposure events
--   high_school  High School Girls, scholastic events, OSBA
--   pro          WNBA
-- Filled by `wbb pathways ingest`. A person is a Synergy career id, the same id D1 player pages use.

-- One row per player per league season (season totals)
CREATE TABLE IF NOT EXISTS syn_path_box (
    player_id   VARCHAR,
    season_id   VARCHAR,
    league_abbr VARCHAR,
    league_name VARCHAR,
    level       VARCHAR,         -- grassroots / high_school / pro
    season_name VARCHAR,         -- "2025" (a summer), "2025-2026"
    season_year INTEGER,         -- the summer for circuits; the spring year for high school; the year for the WNBA
    name        VARCHAR,
    team_id     VARCHAR,
    team_name   VARCHAR,         -- "Tennessee Flight 17U"
    division    VARCHAR,         -- age group / tier as Synergy files the team: "17U", "Girls EYBL 16U", ...
    games       INTEGER,
    minutes     DOUBLE,
    possessions INTEGER,
    points      INTEGER,
    fgm INTEGER, fga INTEGER, fg3m INTEGER, fg3a INTEGER, ftm INTEGER, fta INTEGER,
    off_reb INTEGER, def_reb INTEGER, assists INTEGER, steals INTEGER, blocks INTEGER, turnovers INTEGER, fouls INTEGER,
    ppp DOUBLE, shot_quality DOUBLE, shot_making DOUBLE,
    offensive_role VARCHAR,
    PRIMARY KEY (player_id, season_id)
);

-- Full careers (every league) of everyone in those leagues: links a circuit / high-school id to the D1 person
CREATE TABLE IF NOT EXISTS syn_path_careers (
    career_id VARCHAR, player_id VARCHAR, season_id VARCHAR, season_name VARCHAR, season_year INTEGER,
    league_abbr VARCHAR, league_name VARCHAR, team_id VARCHAR, team_name VARCHAR,
    conference VARCHAR, division VARCHAR,
    PRIMARY KEY (career_id, player_id, season_id, team_id)
);

-- Synergy's own per-game projection for a player-season (not every league has one)
CREATE TABLE IF NOT EXISTS syn_path_projections (
    player_id VARCHAR, season_id VARCHAR,
    points DOUBLE, possessions DOUBLE, assists DOUBLE, off_reb DOUBLE, def_reb DOUBLE, steals DOUBLE, blocks DOUBLE,
    turnovers DOUBLE, ppp DOUBLE, ppp_on_ball DOUBLE, ppp_off_ball DOUBLE, fg_pct DOUBLE, fg3_pct DOUBLE, ft_pct DOUBLE,
    shot_quality DOUBLE, shot_making DOUBLE, fg3_rate DOUBLE, updated VARCHAR,
    PRIMARY KEY (player_id, season_id)
);

-- Offensive play types per player-season
CREATE TABLE IF NOT EXISTS syn_path_play_types (
    player_id VARCHAR, season_id VARCHAR, play_type VARCHAR, possessions INTEGER, points INTEGER, ppp DOUBLE,
    time_pct DOUBLE, ppp_rank INTEGER, fgm INTEGER, fga INTEGER, fg3m INTEGER, fg3a INTEGER, fta INTEGER, turnovers INTEGER,
    PRIMARY KEY (player_id, season_id, play_type)
);

CREATE TABLE IF NOT EXISTS syn_path_loads (season_id VARCHAR, kind VARCHAR, n INTEGER, loaded_at TIMESTAMP,
    PRIMARY KEY (season_id, kind));

-- One row per person with a pathways line (rebuilt at the end of every ingest): search and landing pages
CREATE TABLE IF NOT EXISTS path_players (
    person_id   VARCHAR PRIMARY KEY,   -- Synergy career id (her player id when Synergy has no career record)
    name        VARCHAR,
    d1_player_id VARCHAR,              -- D1 person id when she has college seasons in this database
    levels      VARCHAR,               -- "grassroots,high_school"
    last_league VARCHAR, last_team VARCHAR, last_division VARCHAR, last_year INTEGER,
    seasons     INTEGER, games INTEGER,
    est_class_year INTEGER,            -- HS graduation year implied by her age groups (NULL when unknown)
    recruit_class_year INTEGER, recruit_rank INTEGER, recruit_name VARCHAR   -- ESPN recruit matched by name + class
);

-- College (every division, and D1 before the main database starts), junior college and clubs outside the US
-- are levels too: level = college / juco / club. `tier` is the governing body Synergy files the team under
-- ("NCAA Division I", "NCAA Division II", "NAIA", ...), so a D2 transfer or a WNBA player's 2014 college season has a line.
ALTER TABLE syn_path_box ADD COLUMN IF NOT EXISTS tier VARCHAR;

-- Synergy's comparable players for a pathways player-season (WNBA role models, league comps, ...)
CREATE TABLE IF NOT EXISTS syn_path_comps (
    player_id VARCHAR, season_id VARCHAR, category VARCHAR, rank INTEGER,
    comp_player_id VARCHAR, comp_name VARCHAR, comp_league VARCHAR, comp_season VARCHAR, score DOUBLE,
    PRIMARY KEY (player_id, season_id, category, rank)
);
