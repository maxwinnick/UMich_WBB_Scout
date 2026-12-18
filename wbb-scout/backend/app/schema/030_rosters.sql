-- Official athletic-department rosters (live SIDEARM pages + Wayback Machine snapshots).
-- One row per player listed on a team's roster page for a season. season_year = spring year.
CREATE TABLE IF NOT EXISTS official_rosters (
    team_id           VARCHAR,      -- Synergy team id
    season_year       INTEGER,
    name              VARCHAR,
    number            VARCHAR,
    position          VARCHAR,
    height_in         INTEGER,
    weight            INTEGER,
    academic_year_raw VARCHAR,      -- as printed: "R-So.", "Graduate Student", ...
    class_code        VARCHAR,      -- Fr / So / Jr / Sr / Gr
    redshirt          BOOLEAN,      -- R- / RS / Redshirt prefix on the label
    hometown          VARCHAR,
    high_school       VARCHAR,
    previous_school   VARCHAR,
    site_player_id    VARCHAR,      -- the site's own roster-player id when shown
    source            VARCHAR,      -- 'site' | 'wayback'
    url               VARCHAR,
    fetched_at        TIMESTAMP,
    person_id         VARCHAR,      -- Synergy person (career) id, filled by linking
    synergy_player_id VARCHAR,      -- per-school Synergy id for this team-season
    link_score        DOUBLE,
    PRIMARY KEY (team_id, season_year, name)
);

-- One row per team-season attempted: did we get an official roster, and from where.
CREATE TABLE IF NOT EXISTS roster_coverage (
    team_id     VARCHAR,
    season_year INTEGER,
    status      VARCHAR,      -- 'found' | 'missing' | 'blocked' | 'error'
    source      VARCHAR,      -- 'site' | 'wayback'
    url         VARCHAR,
    parser      VARCHAR,      -- 'nuxt' | 'legacy' | 'table'
    n_players   INTEGER,
    n_linked    INTEGER,
    note        VARCHAR,
    fetched_at  TIMESTAMP,
    PRIMARY KEY (team_id, season_year)
);

-- Synergy careers the official rosters show are one person (Synergy issued two career ids, e.g. a
-- transfer whose ids weren't stitched): alias_id's seasons belong to person_id.
CREATE TABLE IF NOT EXISTS roster_person_alias (
    alias_id   VARCHAR PRIMARY KEY,
    person_id  VARCHAR,
    name       VARCHAR,
    evidence   VARCHAR
);
