-- Tables this version no longer uses. Web-scraped shoe-circuit stats (Adidas 3SSB, Under Armour Next) were replaced
-- by Synergy's own circuit data (055_pathways.sql) in Dec 2026.
DROP TABLE IF EXISTS circuit_matches;
DROP TABLE IF EXISTS circuit_games;
DROP TABLE IF EXISTS circuit_stats;
DELETE FROM meta WHERE key LIKE 'circuit!_%' ESCAPE '!';
