# Video Game Tracker

A self-hosted web app for tracking the games you play. React, FastAPI, MySQL (hand-written SQL), served by Caddy, run with Docker Compose.

## Features

- Search about 118,000 games by title, platform and genre.
- See upcoming releases, including those on your own platforms that are not in your library yet.
- Keep a library with a status (backlog, playing, completed) and hours played.
- Read and write reviews, and see the top-rated games in each genre.
- Username and password accounts, plus an optional shared demo account.
- Automatic HTTPS with a domain name, and nightly database backups.

## Quick start

You need [Docker](https://docs.docker.com/get-started/get-docker/) with Compose, and ports 80 and 443 free. In a macOS or Linux shell, or Git Bash on Windows:

```bash
./deploy/init-env.sh
docker compose up -d --build
```

In Windows PowerShell without Git Bash, copy the settings file instead:

```powershell
Copy-Item .env.example .env
```

Then edit `.env`: set `DB_PASSWORD` and `DB_ROOT_PASSWORD` to two different long random values, `COOKIE_SECURE=false` and `ALLOW_INSECURE_HTTP=true`, and run `docker compose up -d --build`.

The first start builds the images and loads the data, so it takes a while. Then open <http://localhost>. Stop with `docker compose down` (the data is kept).

These settings are for your own computer only. To put the app on a server, follow [docs/deployment.md](docs/deployment.md).

## About the data

- **The 25,000 sample users, their libraries and their reviews are made up.** The app labels their reviews as samples, and nobody can log in as them. Set `LOAD_SAMPLE_USERS=false` before the first start to leave them out.
- Game, platform, genre and company data comes from [IGDB](https://api-docs.igdb.com/) and, for Steam owner estimates, from a [SteamSpy-based dataset](https://huggingface.co/datasets/FronkonGames/steam-games-dataset).
- If you run this publicly, check the terms of those sources first.

## Development

You need Docker, Python 3.13 and Node 22.22.2 or newer (Vite 8 does not run on older versions such as 20.10).

Start a development database. It listens on `127.0.0.1:3306`; if that port is taken, set `DEV_DB_PORT` here and `DB_PORT` and `TEST_DB_PORT` below.

```bash
docker compose -f docker-compose.dev.yml up -d --wait
```

API, in a second terminal (macOS or Linux):

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
export DB_PASSWORD=dev-only-password COOKIE_SECURE=false DATA_DIR=../data/production
python -m app.cli setup    # creates the tables and loads the data
uvicorn app.main:app --reload
```

The same in Windows PowerShell:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
$env:DB_PASSWORD = "dev-only-password"; $env:COOKIE_SECURE = "false"; $env:DATA_DIR = "../data/production"
python -m app.cli setup
uvicorn app.main:app --reload
```

Frontend, in a third terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open <http://localhost:5173>. Vite forwards `/api` to the API on port 8000.

### Tests

The backend tests need a MySQL user that can create databases; they make throwaway ones and drop them. With the development database running, from `backend/`:

```bash
TEST_DB_PORT=3306 TEST_DB_PASSWORD=dev-only-root-password python -m pytest
```

```powershell
$env:TEST_DB_PORT = "3306"; $env:TEST_DB_PASSWORD = "dev-only-root-password"
python -m pytest
```

Frontend, from `frontend/`:

```bash
npm run lint
npm test
npm run build
```

## Layout

- `backend/`: FastAPI app, SQL migrations and tests
- `frontend/`: React app and the Caddy configuration
- `deploy/`: `.env` setup, backup and restore scripts
- `docker-compose.yml`: production; `docker-compose.dev.yml`: development database
- `data/`: the game data as CSV files
- `sql/`, `slides/`, `scripts/`: coursework and data build scripts

## More

- [Deployment guide](docs/deployment.md)
- [Architecture and API contract](docs/architecture.md)
- [Coursework](docs/coursework.md): this started as a CS 348 (Fall 2026) course project
