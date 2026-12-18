-- Core tables. Workstreams add their own NNN_<area>.sql files; connect() runs them in filename order.
-- High school recruiting rankings (ESPN HoopGurlz, Prospects Nation, ...)
CREATE TABLE IF NOT EXISTS recruits (
    source            VARCHAR,      -- 'espn', 'prospects_nation', 'demo', ...
    class_year        INTEGER,
    rank              INTEGER,
    grade             INTEGER,      -- ESPN 0-100 grade when available
    stars             INTEGER,
    name              VARCHAR,
    position          VARCHAR,
    height_in         INTEGER,
    hometown          VARCHAR,
    state             VARCHAR,
    high_school       VARCHAR,
    aau_program       VARCHAR,
    aau_circuit       VARCHAR,      -- EYBL / 3SSB / UAA / independent
    committed_school  VARCHAR,
    espn_recruit_id   VARCHAR,
    espn_athlete_id   VARCHAR,      -- ESPN college athlete id (recruit.athlete.alternateId)
    synergy_player_id VARCHAR,      -- filled by entity matching
    match_score       DOUBLE,
    PRIMARY KEY (source, class_year, name)
);

-- Transfer portal entries
CREATE TABLE IF NOT EXISTS transfers (
    source            VARCHAR,
    cycle_year        INTEGER,      -- portal cycle, e.g. 2025 = spring 2025
    name              VARCHAR,
    position          VARCHAR,
    height_in         INTEGER,
    eligibility       VARCHAR,
    from_team         VARCHAR,
    from_conference   VARCHAR,
    to_team           VARCHAR,
    to_conference     VARCHAR,
    status            VARCHAR,      -- entered / committed / withdrawn
    portal_rank       INTEGER,
    espn_athlete_id   VARCHAR,
    synergy_player_id VARCHAR,
    PRIMARY KEY (source, cycle_year, name, from_team)
);

-- Synergy reference tables
CREATE TABLE IF NOT EXISTS syn_seasons (season_id VARCHAR PRIMARY KEY, league_id VARCHAR, name VARCHAR, year INTEGER);
CREATE TABLE IF NOT EXISTS syn_teams (
    team_id VARCHAR PRIMARY KEY, name VARCHAR, full_name VARCHAR,
    conference VARCHAR, division VARCHAR, league_id VARCHAR
);

-- One row per player per season (box + impact + role)
CREATE TABLE IF NOT EXISTS syn_player_seasons (
    player_id        VARCHAR,
    season_id        VARCHAR,
    season_year      INTEGER,
    name             VARCHAR,
    team_id          VARCHAR,
    team_name        VARCHAR,
    conference       VARCHAR,
    games            INTEGER,
    minutes          DOUBLE,
    possessions      INTEGER,
    points           INTEGER,
    ppp              DOUBLE,
    usage_proxy      DOUBLE,       -- player possessions / team possessions while on floor (approx)
    shot_quality     DOUBLE,
    shot_making      DOUBLE,
    off_reb          INTEGER,
    def_reb          INTEGER,
    assists          INTEGER,
    blocks           INTEGER,
    steals           INTEGER,
    turnovers        INTEGER,
    impact           DOUBLE,       -- synergyPlayerImpact
    off_impact       DOUBLE,
    def_impact       DOUBLE,
    wins_added       DOUBLE,
    offensive_role   VARCHAR,      -- Synergy role: RimFinishingBig, ScoringBallHandler, ...
    height_in        INTEGER,
    PRIMARY KEY (player_id, season_id)
);

CREATE TABLE IF NOT EXISTS syn_play_types (
    player_id VARCHAR, season_id VARCHAR, play_type VARCHAR, defensive BOOLEAN,
    possessions INTEGER, ppp DOUBLE, time_pct DOUBLE, ppp_rank INTEGER,
    PRIMARY KEY (player_id, season_id, play_type, defensive)
);

CREATE TABLE IF NOT EXISTS syn_team_play_types (
    team_id VARCHAR, season_id VARCHAR, play_type VARCHAR, defensive BOOLEAN, games INTEGER,
    possessions INTEGER, points INTEGER, time_pct DOUBLE, ppp DOUBLE, ppp_rank INTEGER,
    efg DOUBLE, fga INTEGER, fg3a INTEGER, fta INTEGER, turnovers INTEGER,
    PRIMARY KEY (team_id, season_id, play_type, defensive)
);

CREATE TABLE IF NOT EXISTS syn_team_seasons (
    team_id VARCHAR, season_id VARCHAR, net_ppp DOUBLE, off_ppp DOUBLE, def_ppp DOUBLE,
    PRIMARY KEY (team_id, season_id)
);

CREATE TABLE IF NOT EXISTS syn_comps (
    player_id VARCHAR, season_id VARCHAR, category VARCHAR,
    comp_player_id VARCHAR, comp_name VARCHAR, comp_season VARCHAR, comp_league VARCHAR, score DOUBLE, rank INTEGER
);

-- ESPN scouting blurbs (text features: events attended, descriptors)
CREATE TABLE IF NOT EXISTS scouting_reports (espn_recruit_id VARCHAR, class_year INTEGER, text VARCHAR);

-- ESPN college athlete -> team per season (from wehoop box scores); drives transfer detection
CREATE TABLE IF NOT EXISTS espn_athlete_seasons (
    espn_athlete_id VARCHAR, season_year INTEGER, name VARCHAR, team_id VARCHAR, team_name VARCHAR,
    games INTEGER, minutes DOUBLE, points DOUBLE,
    PRIMARY KEY (espn_athlete_id, season_year)
);

-- Synergy issues a new player id per school; careers stitch them into one person
CREATE TABLE IF NOT EXISTS syn_player_map (player_id VARCHAR PRIMARY KEY, career_id VARCHAR);
CREATE TABLE IF NOT EXISTS syn_career_items (
    career_id VARCHAR, player_id VARCHAR, season_name VARCHAR, season_year INTEGER,
    league_abbr VARCHAR, league_name VARCHAR, team_id VARCHAR, team_name VARCHAR, circuit VARCHAR
);

-- Possession events (shots with court coordinates, situations, lineups)
CREATE TABLE IF NOT EXISTS syn_events (
    event_id VARCHAR PRIMARY KEY, season_id VARCHAR, team_id VARCHAR, game_id VARCHAR, game_date VARCHAR,
    offense_id VARCHAR, defense_id VARCHAR, defense_name VARCHAR, is_home BOOLEAN,
    quarter INTEGER, clock INTEGER, score_diff INTEGER,
    o_player_id VARCHAR, o_player VARCHAR, d_player_id VARCHAR, d_player VARCHAR, r_player_id VARCHAR,
    play_type VARCHAR, possession BOOLEAN, tokens VARCHAR,
    fga BOOLEAN, three BOOLEAN, made BOOLEAN, and_one BOOLEAN, fta INTEGER, ftm INTEGER, points INTEGER,
    turnover BOOLEAN, shooting_foul BOOLEAN,
    shot_x DOUBLE, shot_y DOUBLE, shot_zone VARCHAR, shot_dist DOUBLE, shot_quality DOUBLE,
    guarded BOOLEAN, open BOOLEAN, off_dribble BOOLEAN, catch_shoot BOOLEAN,
    pick_and_roll BOOLEAN, vs_zone BOOLEAN, vs_press BOOLEAN, ato BOOLEAN, sob BOOLEAN, eob BOOLEAN,
    short_clock BOOLEAN, hard_double BOOLEAN, heave BOOLEAN, lineup VARCHAR
);
CREATE TABLE IF NOT EXISTS syn_event_loads (team_id VARCHAR, season_id VARCHAR, n INTEGER, loaded_at TIMESTAMP,
    PRIMARY KEY (team_id, season_id));

-- ESPN athlete records: hometown + measurables for every D1 player
CREATE TABLE IF NOT EXISTS espn_athletes (
    espn_athlete_id VARCHAR PRIMARY KEY, name VARCHAR, city VARCHAR, state VARCHAR, country VARCHAR,
    height_in DOUBLE, weight DOUBLE, position VARCHAR
);

CREATE TABLE IF NOT EXISTS espn_teams (
    espn_team_id VARCHAR PRIMARY KEY, location VARCHAR, display_name VARCHAR, abbreviation VARCHAR,
    color VARCHAR, alt_color VARCHAR, logo VARCHAR, city VARCHAR, state VARCHAR
);

-- Calibration: Sean's labels + saved model settings
CREATE TABLE IF NOT EXISTS calibration_labels (
    player_id VARCHAR PRIMARY KEY, name VARCHAR, label VARCHAR, note VARCHAR, labeled_by VARCHAR, updated_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS model_settings (key VARCHAR PRIMARY KEY, value VARCHAR, updated_at TIMESTAMP);

CREATE TABLE IF NOT EXISTS meta (key VARCHAR PRIMARY KEY, value VARCHAR);
