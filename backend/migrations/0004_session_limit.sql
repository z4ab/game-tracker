-- For the limit on sessions per user. seq gives the order they were started in, which
-- created_at cannot tell apart within a second. ip lets the shared demo account be
-- limited per visitor. MySQL has no ADD COLUMN IF NOT EXISTS, so this checks first: a
-- migration must be safe to run again (see app/migrate.py). One ALTER adds everything,
-- so it applies completely or not at all.
SET @alter_session = (
  SELECT IF(COUNT(*) = 0,
            'ALTER TABLE user_session
               ADD COLUMN ip VARCHAR(45) NOT NULL DEFAULT '''',
               ADD COLUMN seq BIGINT NOT NULL AUTO_INCREMENT,
               ADD UNIQUE KEY idx_session_seq (seq)',
            'DO 0')
  FROM information_schema.columns
  WHERE table_schema = DATABASE() AND table_name = 'user_session' AND column_name = 'seq');
PREPARE alter_session FROM @alter_session;
EXECUTE alter_session;
DEALLOCATE PREPARE alter_session;
