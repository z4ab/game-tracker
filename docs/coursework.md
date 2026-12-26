# Coursework (CS 348, Fall 2026)

This project started as a course project with features 1 to 5 below. The deployable app has since replaced the application code. **The original single-file app (`backend/main.py` and `frontend/src/App.jsx`) is at git commit `a8c56bf`.** To see it without disturbing your checkout:

```bash
git worktree add ../coursework-app a8c56bf
```

The SQL files, reports and screenshots are kept as they were. They use their own database, `cs348`, started by [docker-compose.coursework.yml](../docker-compose.coursework.yml). Where an older document or SQL comment says `docker compose ...`, add `-f docker-compose.coursework.yml`.

## Files

- [sql/](../sql/)
  - `setup_db.sql`: creates the database and user on a MySQL install without Docker
  - `schema.sql`: tables, constraints and indexes
  - `load_sample.sql`, `load_production.sql`: load `data/sample/*.csv` or `data/production/*.csv`
  - `test-sample.sql`, `test-production.sql`: feature queries, with output in the matching `.out` files
  - `test-edge.sql`: R14 adversarial tests, output in `test-edge.out`
  - `perf-production.sql`: query plans and timings, output in `perf-production.out`
  - `assumptions-production.sql`: tests each schema assumption on the production data. `assumptions-production-before-filter.out` is the output before games without a genre, developer or publisher were dropped.
- [data/sample/](../data/sample/), [data/production/](../data/production/): the datasets, one CSV per table
- [data/raw/steamspy.json](../data/raw/steamspy.json): cached SteamSpy responses
- [games.json](../games.json): saved IGDB pull of 20 games
- [scripts/](../scripts/): dataset builders and the concurrency timing script
- [docs/feature-tests.md](feature-tests.md), [docs/screenshots/](screenshots/): test steps and screenshots for features 1 to 5
- R11, the lost update on library entries
  - [concurrency/anomaly.md](concurrency/anomaly.md): the anomaly in two `mysql` sessions (R11a)
  - [concurrency/fix.md](concurrency/fix.md): the optimistic check (R11b)
  - [concurrency/timing.md](concurrency/timing.md): timings and many clients on one row (R11c)
- [docs/report/r14-adversarial.md](report/r14-adversarial.md): R14 write-up
- [docs/d7-study-guide.md](d7-study-guide.md): D7 study guide
- [slides/demo.pdf](../slides/demo.pdf): demo slides

## Start the database

Run all commands from the repository root. The database uses port 3306, so stop the development database first if it is running.

```bash
docker compose -f docker-compose.coursework.yml up -d
```

Wait until the first start has finished (about a minute) before loading.

To run a SQL file on macOS or Linux, redirect it into the client:

```bash
docker compose -f docker-compose.coursework.yml exec -T mysql mysql --local-infile=1 -u cs348_app -pcs348_pass cs348 < sql/schema.sql
```

In Windows PowerShell, pipe it instead:

```powershell
Get-Content sql/schema.sql | docker compose -f docker-compose.coursework.yml exec -T mysql mysql --local-infile=1 -u cs348_app -pcs348_pass cs348
```

## Sample database

```bash
docker compose -f docker-compose.coursework.yml exec -T mysql mysql --local-infile=1 -u cs348_app -pcs348_pass cs348 < sql/schema.sql
docker compose -f docker-compose.coursework.yml exec -T mysql mysql --local-infile=1 -u cs348_app -pcs348_pass cs348 < sql/load_sample.sql
```

`python scripts/build_sample.py` rebuilds the sample CSV files.

## Production database

Game, platform, genre and company data is real, from:

- [IGDB API](https://api-docs.igdb.com/): every main game (`game_type = 0`) with at least one release date, including future releases.
- [Steam Games Dataset](https://huggingface.co/datasets/FronkonGames/steam-games-dataset) on Hugging Face (MIT license), a copy of SteamSpy data, pinned to revision `6c21457`. It gives each Steam game's estimated owner range.

The build keeps only games with at least one genre, developer and publisher, as the schema assumptions require. That drops 150,524 of the 268,184 IGDB games.

Users, platform ownership, library entries and reviews are made up, generated with a fixed seed.

| Table | Rows |
|---|---|
| game | 117,660 |
| game_platform | 234,882 |
| game_genre | 256,530 |
| game_company | 178,617 |
| company | 52,660 |
| platform | 203 |
| genre | 23 |
| app_user | 25,000 |
| user_platform | 77,107 |
| library_entry | 125,339 |
| review | 58,389 |

```bash
docker compose -f docker-compose.coursework.yml exec -T mysql mysql --local-infile=1 -u cs348_app -pcs348_pass cs348 < sql/schema.sql
docker compose -f docker-compose.coursework.yml exec -T mysql mysql --local-infile=1 -u cs348_app -pcs348_pass cs348 < sql/load_production.sql
```

`schema.sql` drops and recreates the tables, so it also resets the database.

## Feature queries

| Feature | Description |
|---|---|
| 1 | Search games by title, platform and genre |
| 2 | Upcoming releases on a user's platforms, excluding games already in their library |
| 3 | View a library, add a game, update status and hours |
| 4 | Top-rated games in a genre by average review score |
| 5 | Read a game's reviews, and write or edit a review |

Each command overwrites the committed output file. Use `sample` or `production` to match what is loaded.

```bash
docker compose -f docker-compose.coursework.yml exec -T mysql mysql -t -u cs348_app -pcs348_pass cs348 < sql/test-sample.sql > sql/test-sample.out
docker compose -f docker-compose.coursework.yml exec -T mysql mysql -t -u cs348_app -pcs348_pass cs348 < sql/test-production.sql > sql/test-production.out
```

In Windows PowerShell:

```powershell
Get-Content sql/test-sample.sql | docker compose -f docker-compose.coursework.yml exec -T mysql mysql -t -u cs348_app -pcs348_pass cs348 | Out-File -Encoding utf8 sql/test-sample.out
```

The production tests roll back their inserts and updates, so the database is not changed.

### Adversarial queries (R14)

`sql/test-edge.sql` uses temporary tables to show two common mistakes: counting reviews that have no rating in Feature 4, and duplicate rows in Feature 1 when joining games with several genres.

```bash
docker compose -f docker-compose.coursework.yml exec -T mysql mysql -t -u cs348_app -pcs348_pass cs348 < sql/test-edge.sql > sql/test-edge.out
```

## Query performance

`sql/perf-production.sql` runs `EXPLAIN ANALYZE` and times all five features on the production database, compares Features 2 and 4 with and without their indexes, and runs a too-many-indexes test. Each time is read back in the same `mysql` session from `performance_schema.events_statements_history`; the figure reported is the median of five runs after one warm-up.

`sql/schema.sql` has two indexes based on these measurements:

```sql
CREATE INDEX idx_gp_platform_date ON game_platform(platform_id, release_date);  -- Feature 2
CREATE INDEX idx_review_game_score ON review(game_id, score);                   -- Feature 4
```

To rerun them:

1. Load the production database.
2. Let `cs348_app` read `performance_schema`. Only root can grant this, and Docker generated a random root password on the first start (bash):

   ```bash
   ROOT_PW=$(docker compose -f docker-compose.coursework.yml logs mysql | grep -o 'GENERATED ROOT PASSWORD: .*' | cut -d' ' -f4)
   docker compose -f docker-compose.coursework.yml exec mysql mysql -uroot -p"$ROOT_PW" -e "GRANT SELECT ON performance_schema.* TO 'cs348_app'@'%'"
   ```

   If the log no longer has the password, delete the coursework database with `docker compose -f docker-compose.coursework.yml down -v`, start it again and reload.
3. Run the measurements:

   ```bash
   docker compose -f docker-compose.coursework.yml exec -T mysql mysql -t -u cs348_app -pcs348_pass cs348 < sql/perf-production.sql > sql/perf-production.out
   ```

The file changes indexes while it runs and finishes with the `schema.sql` indexes.

## Concurrency timing (R11c)

With the production database loaded, and the packages from `backend/requirements.txt` installed in `backend/.venv`:

```bash
backend/.venv/bin/python scripts/concurrency_timing.py > docs/concurrency/timing.out
```

On Windows the interpreter is `backend/.venv/Scripts/python`. The script talks to the database directly; it does not use the app.

## Rebuild the production CSVs

Only needed to regenerate `data/production/`; the built files are committed. The IGDB fetch needs a Twitch client id and secret ([IGDB getting started](https://api-docs.igdb.com/#getting-started)). Set them as `TWITCH_CLIENT_ID` and `TWITCH_CLIENT_SECRET` in `.env`, then run:

```bash
python scripts/fetch_igdb.py          # about 270,000 games, a few minutes. A rerun resumes.
python scripts/fetch_steam_owners.py  # streams about 400 MB, keeps about 5 MB
python scripts/build_production.py    # writes data/production/*.csv
```

`build_production.py` prints how many rows were dropped or changed while cleaning, and saves the counts to `data/production/build_counts.json`.
