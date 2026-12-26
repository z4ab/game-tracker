-- The full schema. Indexes are declared inside the tables and every table uses
-- IF NOT EXISTS, so an interrupted first run can simply be run again.

-- IGDB data, plus SteamSpy popularity for games sold on Steam.
CREATE TABLE IF NOT EXISTS game (
  game_id           INT          NOT NULL PRIMARY KEY,  -- IGDB game id
  title             VARCHAR(255) NOT NULL,
  steam_app_id      INT          UNIQUE,                -- NULL if not on Steam
  steam_owners_low  INT,                                -- SteamSpy owner range, NULL if not on Steam
  steam_owners_high INT,
  KEY idx_game_title (title),
  CHECK (steam_owners_low <= steam_owners_high),
  CHECK ((steam_owners_low IS NULL) = (steam_owners_high IS NULL))
);

CREATE TABLE IF NOT EXISTS platform (
  platform_id INT          NOT NULL PRIMARY KEY,  -- IGDB platform id
  name        VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS genre (
  genre_id INT          NOT NULL PRIMARY KEY,  -- IGDB genre id
  name     VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS company (
  company_id INT          NOT NULL PRIMARY KEY,  -- IGDB company id
  name       VARCHAR(255) NOT NULL
);

-- One row per platform a game is on. release_date is the earliest date IGDB lists
-- for that platform, NULL if IGDB has none.
CREATE TABLE IF NOT EXISTS game_platform (
  game_id      INT  NOT NULL,
  platform_id  INT  NOT NULL,
  release_date DATE,
  PRIMARY KEY (game_id, platform_id),
  -- A user's upcoming releases look up by platform and filter on date, from the index alone.
  KEY idx_gp_platform_date (platform_id, release_date),
  -- Everyone's upcoming releases are a date range across all platforms.
  KEY idx_gp_date (release_date),
  FOREIGN KEY (game_id) REFERENCES game (game_id),
  FOREIGN KEY (platform_id) REFERENCES platform (platform_id)
);

CREATE TABLE IF NOT EXISTS game_genre (
  game_id  INT NOT NULL,
  genre_id INT NOT NULL,
  PRIMARY KEY (game_id, genre_id),
  FOREIGN KEY (game_id) REFERENCES game (game_id),
  FOREIGN KEY (genre_id) REFERENCES genre (genre_id)
);

CREATE TABLE IF NOT EXISTS game_company (
  game_id      INT     NOT NULL,
  company_id   INT     NOT NULL,
  is_developer BOOLEAN NOT NULL,
  is_publisher BOOLEAN NOT NULL,
  PRIMARY KEY (game_id, company_id),
  FOREIGN KEY (game_id) REFERENCES game (game_id),
  FOREIGN KEY (company_id) REFERENCES company (company_id),
  CHECK (is_developer OR is_publisher)
);

CREATE TABLE IF NOT EXISTS app_user (
  user_id       INT          NOT NULL AUTO_INCREMENT PRIMARY KEY,
  username      VARCHAR(50)  NOT NULL UNIQUE,  -- the collation makes this ignore case
  password_hash VARCHAR(255) NULL,             -- NULL: cannot log in
  is_sample     BOOLEAN      NOT NULL DEFAULT FALSE,
  is_demo       BOOLEAN      NOT NULL DEFAULT FALSE,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_user_sample (is_sample)
);

-- Platforms a user owns, used to filter the release calendar.
CREATE TABLE IF NOT EXISTS user_platform (
  user_id     INT NOT NULL,
  platform_id INT NOT NULL,
  PRIMARY KEY (user_id, platform_id),
  FOREIGN KEY (user_id) REFERENCES app_user (user_id) ON DELETE CASCADE,
  FOREIGN KEY (platform_id) REFERENCES platform (platform_id)
);

CREATE TABLE IF NOT EXISTS library_entry (
  user_id      INT          NOT NULL,
  game_id      INT          NOT NULL,
  status       ENUM('backlog', 'playing', 'completed') NOT NULL,
  hours_played DECIMAL(7,1) NOT NULL DEFAULT 0,
  added_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, game_id),
  FOREIGN KEY (user_id) REFERENCES app_user (user_id) ON DELETE CASCADE,
  FOREIGN KEY (game_id) REFERENCES game (game_id),
  CHECK (hours_played >= 0)
);

-- A review has a score, a written comment, or both.
CREATE TABLE IF NOT EXISTS review (
  user_id    INT      NOT NULL,
  game_id    INT      NOT NULL,
  score      TINYINT,
  body       VARCHAR(2000),
  created_at DATETIME NOT NULL,
  PRIMARY KEY (user_id, game_id),
  -- Averages read each game's scores from the index alone.
  KEY idx_review_game_score (game_id, score),
  FOREIGN KEY (user_id) REFERENCES app_user (user_id) ON DELETE CASCADE,
  FOREIGN KEY (game_id) REFERENCES game (game_id),
  CHECK (score BETWEEN 1 AND 10),
  CHECK (score IS NOT NULL OR body IS NOT NULL)
);

-- Only the SHA-256 of a session token is stored, so a leaked table cannot be used to log in.
CREATE TABLE IF NOT EXISTS user_session (
  token_hash CHAR(64) NOT NULL PRIMARY KEY,
  user_id    INT      NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at DATETIME NOT NULL,
  KEY idx_session_user (user_id),
  KEY idx_session_expires (expires_at),
  FOREIGN KEY (user_id) REFERENCES app_user (user_id) ON DELETE CASCADE
);

-- One row per attempt that counts towards a rate limit (e.g. a failed login).
-- Count recent rows by (username, kind) and by (ip, kind). No foreign key: the
-- name tried need not exist.
CREATE TABLE IF NOT EXISTS auth_attempt (
  attempt_id   BIGINT      NOT NULL AUTO_INCREMENT PRIMARY KEY,
  kind         VARCHAR(16) NOT NULL,      -- 'login', 'register', ...
  username     VARCHAR(50) NULL,
  ip           VARCHAR(45) NOT NULL,      -- long enough for IPv6
  attempted_at DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_attempt_username (username, kind, attempted_at),
  KEY idx_attempt_ip (ip, kind, attempted_at),
  KEY idx_attempt_time (attempted_at)
);
