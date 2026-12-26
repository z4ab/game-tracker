# Architecture and API contract

This is the contract between the backend, frontend and deployment. Change it in the same commit as the code that departs from it.

## Decisions

- One server, Docker Compose: `db` (MySQL 8.4), `setup` (one-shot: migrate, then load data if the database is empty), `api` (FastAPI), `web` (Caddy: serves the built frontend, proxies `/api/*`, automatic HTTPS), `maintenance` and `backup`.
- Hand-written, parameterized SQL through `pymysql`. No ORM.
- Accounts are username + password. Sessions are rows in the database, referenced by an HttpOnly cookie.
- The imported 25,000 users are sample data. They have no password, so nobody can log in as them, and their reviews are labelled as samples in the UI.
- One shared demo account can be entered with one click when `DEMO_ENABLED=true`.
- The browser only talks to one origin. There is no CORS.

## Repository layout

```
backend/
  app/
    main.py        create the FastAPI app: routers, middleware, error handlers
    config.py      settings from environment variables, validated at startup
    db.py          connection pool, fetch_all / fetch_one / transaction helpers
    errors.py      error handlers producing the error format below
    security.py    password hashing, session tokens, current-user dependencies, origin check, rate limits
    migrate.py     applies backend/migrations/*.sql in order, once each
    data.py        CSV loader, demo account, sample data removal
    cli.py         `python -m app.cli <command>`
    routers/       health.py catalog.py auth.py me.py
  migrations/      0001_initial.sql, 0002_..., never edited after release
  tests/           pytest, against a real MySQL
  requirements.txt (pinned), requirements-dev.txt
  Dockerfile
frontend/
  src/             api.js, auth.jsx, App.jsx, components/, pages/
  Dockerfile, Caddyfile
deploy/            backup.sh, restore.sh
docker-compose.yml, docker-compose.dev.yml, .env.example
```

`sql/`, `slides/`, `docs/concurrency`, `docs/report`, `docs/screenshots`, `docs/feature-tests.md` and `docs/d7-study-guide.md` are the original coursework. They stay as they are. The original compose file is kept as `docker-compose.coursework.yml`.

## Settings (environment variables)

| Name | Default | Notes |
|---|---|---|
| `APP_ENV` | `development` | `production` refuses to start with an empty or placeholder `DB_PASSWORD`, or with `COOKIE_SECURE=false` unless `ALLOW_INSECURE_HTTP=true` |
| `DB_HOST` `DB_PORT` `DB_NAME` `DB_USER` `DB_PASSWORD` | `127.0.0.1` `3306` `gametracker` `gametracker` (empty) | |
| `DB_POOL_SIZE` | `10` | |
| `COOKIE_SECURE` | `true` | |
| `ALLOW_INSECURE_HTTP` | `false` | For trying the production stack on `http://localhost` |
| `SESSION_DAYS` | `30` | |
| `REGISTRATION_ENABLED` | `true` | |
| `DEMO_ENABLED` | `true` | |
| `PUBLIC_ORIGIN` | (empty) | e.g. `https://games.example.com`. Used by the origin check. Empty: compare with the request's own Host |
| `DATA_DIR` | `/data` | Folder with the production CSVs |
| `LOAD_SAMPLE_USERS` | `true` | `false` loads the real games only |
| `SITE_ADDRESS` | `http://localhost` | Caddy site address. A domain name turns on HTTPS |
| `HTTP_PORT` `HTTPS_PORT` | `80` `443` | Published by Compose |
| `BACKUP_KEEP_DAYS` | `14` | |
| `DB_ROOT_PASSWORD` | (required) | Compose only: MySQL's root password |
| `PROXY_SUBNET_PREFIX` | `172.30.117` | Compose only: fixed network, so the API can trust `X-Forwarded-For` from Caddy alone |

## Commands

- `python -m app.cli migrate`: apply pending migrations. Safe to repeat and safe if two run at once (MySQL `GET_LOCK`).
- `python -m app.cli load-data [--games-only]`: load the CSVs if `game` is empty, otherwise say so and exit 0. All or nothing: an interrupted load must be detected and redone on the next run.
- `python -m app.cli ensure-demo`: create the demo account if missing.
- `python -m app.cli reset-demo`: restore the demo account's library and platforms to their seeded state.
- `python -m app.cli remove-sample-users`: delete the sample users with their libraries and reviews. Real accounts are untouched.
- `python -m app.cli set-password <username>`: operator reset of a forgotten password. Asks twice without echo, or reads one line from standard input when that is not a terminal. Same password rules as registration; refuses sample users and the demo account; ends the user's sessions.
- `python -m app.cli setup`: migrate, load-data (honouring `LOAD_SAMPLE_USERS`), ensure-demo.
- `python -m app.cli maintenance [--loop]`: delete expired sessions and old rate-limit rows; reset the demo account once a day.
- API server: `uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers`.

## Schema changes from `sql/schema.sql`

- `app_user`: `user_id` is `AUTO_INCREMENT`; add `password_hash VARCHAR(255) NULL` (NULL: cannot log in), `is_sample BOOLEAN NOT NULL DEFAULT FALSE`, `is_demo BOOLEAN NOT NULL DEFAULT FALSE`, `created_at`.
- Deleting a user cascades to `user_platform`, `library_entry`, `review` and `user_session`.
- `user_session(token_hash CHAR(64) PK, user_id, ip, seq, created_at, expires_at)`; `seq` is the order sessions were started in. Only the SHA-256 of the token is stored.
- `auth_attempt`: rate-limit records, deleted after a day, so no rate-limit window may be longer.
- `maintenance_run(job PK, ran_at)`: when the demo account was last reset.
- The demo account is found by `is_demo`, not by name: it is called `demo_account` or `demo_2` if a real person already has `demo`.

## HTTP API

All paths are under `/api`. Bodies are JSON. Dates are `YYYY-MM-DD`; timestamps are ISO 8601 UTC ending in `Z`. `hours_played` and averages are JSON numbers.

**Errors** always have the form `{"detail": "<message to show the user>"}`. Validation failures are 422 with the same form plus `"fields": {"<field>": "<message>"}`. Unexpected errors are 500 with a generic message and the request id; the details only go to the log.

**Access.** *user* endpoints answer 401 without a valid session. Unsafe methods need a matching `Origin` (or no `Origin` and no cookie), otherwise 403. Rate-limited requests get 429 with `Retry-After` (see the limits below).

`User` = `{user_id, username, is_demo}`. `Release` = `{game_id, title, platform_id, platform, release_date|null}`. `Page<T>` = `{results: T[], has_next}`; `page` starts at 1 and stops at 200 (422 above that; `has_next` is false on page 200), because deep pages are slow.

| Method and path | Who | Result |
|---|---|---|
| `GET /health` | anyone | 200 `{status:"ok"}`; does not touch the database |
| `GET /ready` | anyone | 200, or 503 if the database is unreachable or migrations are pending |
| `GET /config` | anyone | `{registration_enabled, demo_enabled}` |
| `GET /platforms`, `GET /genres` | anyone | `[{platform_id, name}]`, `[{genre_id, name}]` |
| `GET /games?q=&limit=` | anyone | picker: `[{game_id, title, year\|null}]`, in the order of `/search` with `q` |
| `GET /search?q=&platform=&genre=&page=` | anyone | `Page<Release>`, 50 per page. Without `q`: most owned on Steam first (games with no owner count last), then title, then `game_id`. With `q`: exact title, then titles where a word starts with `q`, then other titles containing it; each group in the same order as without `q`. A word starts at the start of the title or after a space or `- ( [ / : "` |
| `GET /upcoming?page=` | anyone | `Page<Release>`, 50 per page, undated last |
| `GET /genres/{genre_id}/top?min_ratings=` | anyone | up to 10 `{game_id, title, average_rating, rating_count}`. `min_ratings` defaults to 3. An unknown genre gives `[]`. Results are up to a minute old |
| `GET /games/{game_id}` | anyone | `{game_id, title, year, steam_app_id, platforms:[{platform_id,name,release_date}], genres:[{genre_id,name}], developers:[name], publishers:[name], average_rating\|null, rating_count, review_count}` |
| `GET /games/{game_id}/reviews?page=` | anyone | `Page<{user_id, username, is_sample, score\|null, body\|null, created_at}>`, 20 per page, newest first |
| `GET /auth/me` | anyone | `{user: User\|null}` |
| `POST /auth/register` `{username, password}` | anyone | 201 `{user}` and logs in. 409 if the name is taken, 403 if registration is off |
| `POST /auth/login` `{username, password}` | anyone | `{user}`. 401 "Wrong username or password" for every failure, in similar time |
| `POST /auth/demo` | anyone | `{user}`, or 404 if the demo is off |
| `POST /auth/logout` | anyone | 204 |
| `POST /auth/password` `{current_password, new_password}` | user | 204; ends the user's other sessions. A wrong password is 422 with `fields.current_password` |
| `DELETE /me` `{password}` | user | 204; deletes the account and its data. A wrong password is 422 with `fields.password` |
| `GET /me/platforms`, `PUT /me/platforms` `{platform_ids}` | user | `{platform_ids: [..]}` |
| `GET /me/upcoming?page=` | user | `Page<Release>` on the user's platforms, minus games in their library |
| `GET /me/library` | user | `[{game_id, title, status, hours_played, added_at}]`, newest first |
| `POST /me/library` `{game_id, status, hours_played}` | user | 201; 409 if already there or the library is full |
| `PUT /me/library/{game_id}` `{status, hours_played, expected_status, expected_hours_played}` | user | 204. 409 if the row no longer has the expected values |
| `DELETE /me/library/{game_id}` | user | 204 |
| `GET /me/games/{game_id}` | user | `{entry: {status, hours_played, added_at}\|null, review: {score, body, created_at}\|null}` |
| `PUT /me/reviews/{game_id}` `{score\|null, body\|null}` | user | 204; 409 for a new review at the limit |
| `DELETE /me/reviews/{game_id}` | user | 204 |

Rules: usernames match `^[A-Za-z0-9_]{3,30}$` and are unique ignoring case. Passwords are 8 to 128 characters. Status is `backlog`, `playing` or `completed`. Hours are 0 to 999999.9 in steps of 0.1. A review needs a score (1 to 10), text (up to 2000 characters), or both.

A library holds at most 5,000 games (200 for the demo account) and a user has at most 5,000 reviews; replacing a review still works at the limit. These also hold for simultaneous requests.

The demo account can edit its library and platforms. It gets 403 with a clear message for writing or deleting reviews, changing the password and deleting the account, because visitors share it.

**Logging in.** Per client address (an IPv6 /64 counts as one) in 15 minutes: 60 logins and password checks, successful or not, and within them 30 failures, 5 for one username. Also per hour: 10 registrations and 30 demo entries. These counts are in the database, so all workers share them.

**Sessions.** A user keeps at most 20; a new one ends the oldest. They last `SESSION_DAYS`. The demo account's are shared by different people, so its 20 are per client address, and they last one day.

**Public lists.** `/games`, `/search`, `/upcoming` and `/genres/{genre_id}/top` share one allowance per client address: 120 requests at once, refilled at 2 a second. It is kept in memory, so each worker process counts by itself, and at most 10,000 addresses are remembered. Each worker also keeps up to 256 top-rated results for 60 seconds and computes one at a time (503 after waiting 10 seconds).
