-- When each daily job last ran, so that restarting the maintenance process
-- neither repeats a job nor puts it off for another day.
CREATE TABLE IF NOT EXISTS maintenance_run (
  job    VARCHAR(32) NOT NULL PRIMARY KEY,
  ran_at DATETIME    NOT NULL
);
