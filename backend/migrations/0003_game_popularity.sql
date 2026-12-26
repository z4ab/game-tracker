-- Search results list the most widely owned games first. MySQL puts NULL lowest, so
-- in a descending index the games without an owner count come last, as wanted.
-- MySQL has no CREATE INDEX IF NOT EXISTS, so this checks first: a migration must be
-- safe to run again (see app/migrate.py).
SET @create_index = (
  SELECT IF(COUNT(*) = 0,
            'CREATE INDEX idx_game_popularity ON game (steam_owners_low DESC, title, game_id)',
            'DO 0')
  FROM information_schema.statistics
  WHERE table_schema = DATABASE() AND table_name = 'game' AND index_name = 'idx_game_popularity');
PREPARE create_index FROM @create_index;
EXECUTE create_index;
DEALLOCATE PREPARE create_index;
