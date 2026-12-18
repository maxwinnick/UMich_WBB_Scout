-- GM War Room saved roster scenarios (written by the API through a short write connection).
CREATE TABLE IF NOT EXISTS war_room_scenarios (
    id           VARCHAR PRIMARY KEY,
    team_id      VARCHAR,
    name         VARCHAR,
    payload_json VARCHAR,
    updated_at   TIMESTAMP
);
