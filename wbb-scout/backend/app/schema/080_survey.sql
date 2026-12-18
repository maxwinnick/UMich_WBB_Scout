-- Staff calibration survey: raters score sampled player-seasons 1-5 on output (app/survey.py).
CREATE TABLE IF NOT EXISTS survey_runs (
    survey_id VARCHAR PRIMARY KEY, team_id VARCHAR, n_items INTEGER, seed INTEGER, note VARCHAR, created_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS survey_items (
    survey_id   VARCHAR,
    item_id     VARCHAR,      -- short stable id printed in the CSV (e.g. M07)
    player_id   VARCHAR,      -- person (career) id
    season_year INTEGER,
    team_id     VARCHAR,
    name        VARCHAR,
    team_name   VARCHAR,
    kind        VARCHAR,      -- 'program' (the surveyed team) | 'cross_team' (same player at another school)
    PRIMARY KEY (survey_id, item_id)
);
CREATE TABLE IF NOT EXISTS survey_ratings (
    survey_id   VARCHAR,
    item_id     VARCHAR,
    rater       VARCHAR,
    rating      DOUBLE,       -- 1-5
    confidence  DOUBLE,       -- 1-3 (blank = 2)
    notes       VARCHAR,
    imported_at TIMESTAMP,
    PRIMARY KEY (survey_id, item_id, rater)
);

-- Staff ratings: each coach on the home staff rates the player-seasons she coached, at any school.
-- Entered in the app (Staff ratings page), one row per coach per player-season.
CREATE TABLE IF NOT EXISTS staff_ratings (
    coach_id    VARCHAR,
    player_id   VARCHAR,      -- person (career) id
    season_year INTEGER,
    team_id     VARCHAR,      -- the school where she coached her that season
    rating      DOUBLE,       -- 1-5 on-court output that season (same rubric as the survey)
    confidence  DOUBLE,       -- 1-3 (blank = 2)
    notes       VARCHAR,
    updated_at  TIMESTAMP,
    PRIMARY KEY (coach_id, player_id, season_year, team_id)
);
-- More than one question per player-season: her offense, her defense, and her talent apart from the team she was on.
ALTER TABLE staff_ratings ADD COLUMN IF NOT EXISTS offense DOUBLE;   -- 1-5
ALTER TABLE staff_ratings ADD COLUMN IF NOT EXISTS defense DOUBLE;   -- 1-5
ALTER TABLE staff_ratings ADD COLUMN IF NOT EXISTS talent  DOUBLE;   -- 1-5: how good she was, whatever the team around her
