-- Data-quality tables. (Circuit stats come from Synergy: see 055_pathways.sql.)

-- Findings from app.quality checks. issue_id is stable across runs so triage status survives re-runs.
CREATE TABLE IF NOT EXISTS qa_issues (
    issue_id    VARCHAR PRIMARY KEY,
    entity_type VARCHAR,          -- person / recruit / circuit_player / dataset
    entity_id   VARCHAR,
    entity_name VARCHAR,
    check_name  VARCHAR,
    severity    VARCHAR,          -- error / warn / info
    details     JSON,
    status      VARCHAR,          -- open / accepted / ignored
    note        VARCHAR,
    first_seen  TIMESTAMP,
    last_seen   TIMESTAMP,
    updated_at  TIMESTAMP,
    updated_by  VARCHAR
);

-- Manual corrections applied on top of source data (app.quality.apply_overrides)
CREATE TABLE IF NOT EXISTS overrides (
    override_id VARCHAR PRIMARY KEY,
    entity_type VARCHAR, entity_id VARCHAR, field VARCHAR, value VARCHAR,
    reason VARCHAR, author VARCHAR, issue_id VARCHAR, created_at TIMESTAMP
);

-- Per-entity data confidence (0-100), recomputed by each check run
CREATE TABLE IF NOT EXISTS qa_confidence (
    entity_type VARCHAR, entity_id VARCHAR, name VARCHAR, score DOUBLE, n_error INTEGER, n_warn INTEGER,
    n_info INTEGER, factors JSON,
    PRIMARY KEY (entity_type, entity_id)
);
