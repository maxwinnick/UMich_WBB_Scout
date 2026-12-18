-- Coaching staffs. Three layers, never mixed:
--   official_staff   raw parser output (written only by the roster/staff loaders)
--   staff_overrides  manual corrections, one row per person per team-season
--   staff_resolved   what the app uses: raw + overrides - stale/removed + inferred (written only by
--                    `wbb coaches build`, which recomputes it from the two tables above every time)
-- season_year = spring year (2026 = 2025-26).

-- Raw: one row per person listed on a team-season's roster / coaches page.
CREATE TABLE IF NOT EXISTS official_staff (
    team_id        VARCHAR,
    season_year    INTEGER,
    name           VARCHAR,
    title          VARCHAR,      -- as printed
    title_norm     VARCHAR,      -- parsed: HC / AHC / AC / DBO / DPD / Video / GA / Strength / Trainer / Other
    is_recruiting  BOOLEAN,      -- title mentions recruiting
    sort_order     INTEGER,      -- order on the page (seniority on most sites)
    email          VARCHAR,
    phone          VARCHAR,
    image_url      VARCHAR,
    bio_url        VARCHAR,
    site_staff_id  VARCHAR,
    source         VARCHAR,      -- 'site' | 'wayback'
    parser         VARCHAR,      -- 'nuxt' | 'embedded' | 'legacy'
    url            VARCHAR,
    fetched_at     TIMESTAMP,
    PRIMARY KEY (team_id, season_year, name)
);
-- columns earlier versions of the build wrote into the raw table (now in staff_resolved)
ALTER TABLE official_staff DROP COLUMN IF EXISTS coach_id;
ALTER TABLE official_staff DROP COLUMN IF EXISTS stale;
ALTER TABLE official_staff DROP COLUMN IF EXISTS inferred;
ALTER TABLE official_staff DROP COLUMN IF EXISTS override;

-- Manual corrections (Data Quality page or API). Primary key is the person, so several fixes in one
-- team-season coexist and re-entering a fix for the same person replaces it.
--   action 'hc'      this person is the head coach (added if not listed; other HCs demoted)
--   action 'add'     add / retitle this person with title_norm
--   action 'title'   same as 'add' (kept as a separate verb for the UI)
--   action 'remove'  this listing is wrong; drop it
CREATE TABLE IF NOT EXISTS staff_overrides (
    override_id  VARCHAR,
    team_id      VARCHAR,
    season_year  INTEGER,
    name         VARCHAR,
    action       VARCHAR,
    title_norm   VARCHAR,
    reason       VARCHAR,
    author       VARCHAR,
    issue_id     VARCHAR,
    created_at   TIMESTAMP,
    PRIMARY KEY (team_id, season_year, name)
);

-- Resolved staff the whole app reads. `provenance`: 'page' (parsed), 'inferred' (from neighbouring
-- seasons), 'manual' (added by an override). `inferred`: title_norm was inferred (e.g. HC promotion).
CREATE TABLE IF NOT EXISTS staff_resolved (
    team_id        VARCHAR,
    season_year    INTEGER,
    name           VARCHAR,
    coach_id       VARCHAR,
    title          VARCHAR,
    title_norm     VARCHAR,
    is_recruiting  BOOLEAN,
    sort_order     INTEGER,
    email          VARCHAR,
    phone          VARCHAR,
    image_url      VARCHAR,
    bio_url        VARCHAR,
    source         VARCHAR,      -- 'site' | 'wayback' | 'inferred' | 'manual'
    url            VARCHAR,
    provenance     VARCHAR,
    inferred       BOOLEAN,
    override       BOOLEAN,
    PRIMARY KEY (team_id, season_year, name)
);

-- Raw listings the build dropped, and why ('stale' offseason edit, 'removed' by an override).
CREATE TABLE IF NOT EXISTS staff_excluded (
    team_id      VARCHAR,
    season_year  INTEGER,
    name         VARCHAR,
    reason       VARCHAR,
    PRIMARY KEY (team_id, season_year, name)
);

-- One row per real person (identity resolved across schools/seasons).
CREATE TABLE IF NOT EXISTS coaches (
    coach_id           VARCHAR PRIMARY KEY,
    name               VARCHAR,
    first_seen         INTEGER,
    last_seen          INTEGER,
    n_schools          INTEGER,
    head_coach_years   INTEGER,
    current_team_id    VARCHAR,
    current_title      VARCHAR,
    current_title_norm VARCHAR,
    image_url          VARCHAR,
    needs_review       BOOLEAN       -- ambiguous identity (common name, gap in career)
);

-- Manual identity fixes: a staff listing -> coach_id. Wins over automatic linking.
CREATE TABLE IF NOT EXISTS coach_alias (
    team_id     VARCHAR,
    season_year INTEGER,
    name        VARCHAR,
    coach_id    VARCHAR,
    evidence    VARCHAR,
    PRIMARY KEY (team_id, season_year, name)
);

-- Consecutive seasons at one school collapsed into a stint (title = highest held in the stint).
CREATE TABLE IF NOT EXISTS coach_tenures (
    coach_id         VARCHAR,
    team_id          VARCHAR,
    start_year       INTEGER,
    end_year         INTEGER,
    title_norm       VARCHAR,
    first_title_norm VARCHAR,
    prior_team_id    VARCHAR,
    next_team_id     VARCHAR,
    PRIMARY KEY (coach_id, team_id, start_year)
);

-- Year-over-year staff changes. season_year = the season the coach starts in the new role.
CREATE TABLE IF NOT EXISTS coach_moves (
    coach_id    VARCHAR,
    season_year INTEGER,
    from_team   VARCHAR,
    to_team     VARCHAR,
    from_title  VARCHAR,
    to_title    VARCHAR,
    kind        VARCHAR,      -- hire_hc / promotion / lateral / departure / new_to_d1 / returned
    PRIMARY KEY (coach_id, season_year, kind)
);

-- Coaching tree: assistant served on head coach's staff (seasons overlapping).
CREATE TABLE IF NOT EXISTS coach_tree_edges (
    head_id      VARCHAR,
    assistant_id VARCHAR,
    team_id      VARCHAR,
    seasons      INTEGER,
    first_year   INTEGER,
    last_year    INTEGER,
    graduated    BOOLEAN,     -- assistant later became a head coach
    PRIMARY KEY (head_id, assistant_id, team_id)
);

-- One row per team-season: who the head coach was and how sure we are (app.staff_integrity).
CREATE TABLE IF NOT EXISTS staff_seasons (
    team_id      VARCHAR,
    season_year  INTEGER,
    hc_coach_id  VARCHAR,
    hc_name      VARCHAR,
    n_staff      INTEGER,
    n_on_court   INTEGER,
    source       VARCHAR,      -- site | wayback | inferred
    confidence   INTEGER,      -- 0-100
    flags        VARCHAR,      -- '; '-joined reasons
    PRIMARY KEY (team_id, season_year)
);
