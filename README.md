<div align="center">

# Game Tracker

**Search 117,660 games, follow upcoming releases, and keep track of what you play.**

A full-stack web app with a hand-written SQL backend, deployable to a single server with Docker Compose.

![React 19](https://img.shields.io/badge/React_19-20232A?logo=react&logoColor=61DAFB)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Python 3.13](https://img.shields.io/badge/Python_3.13-3776AB?logo=python&logoColor=white)
![MySQL 8.4](https://img.shields.io/badge/MySQL_8.4-4479A1?logo=mysql&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker_Compose-2496ED?logo=docker&logoColor=white)

[Highlights](#engineering-highlights) · [Architecture](#architecture) · [Quick start](#quick-start) · [Docs](#documentation) · [Team](#team)

<img src="docs/images/library.png" alt="The library page, listing games with their status and hours played" width="850">

</div>

## Features

- **Discover:** search by title, platform and genre, with the most widely owned games first.
- **Upcoming:** releases on the platforms you own that aren't in your library yet.
- **Library:** a status (backlog, playing or completed) and hours played for each game.
- **Reviews:** score and review games, and see the top rated in each genre.
- **Accounts:** register with a username and password, or look around with a one-click demo account.

| Discover | Game page |
|:---:|:---:|
| <img src="docs/images/discover.png" alt="Search results filtered to PC role-playing games"> | <img src="docs/images/game.png" alt="A game page with platforms, library status and reviews"> |
| **Top rated** | **On a phone** |
| <img src="docs/images/top.png" alt="The ten highest-rated role-playing games"> | <img src="docs/images/library-phone.png" alt="The library page on a phone" width="170"> |

## Engineering highlights

**Simultaneous edits don't lose data.** If two devices edit the same library entry, a plain `UPDATE` lets the second silently overwrite the first. Here a save only applies if the row still holds the values the page loaded. Otherwise the API answers `409 Conflict` and the page loads the current values. In a test with 16 clients each adding 10 hours to one row, the plain version lost 150 of the 160 hours, and this one lost none. The cost is retries, which grow with contention. ([measurements](docs/concurrency/timing.md))

**Indexes were chosen by measuring.** There is no ORM: every query is hand-written, parameterized SQL. Query plans and timings on the full dataset led to two covering indexes:

| Query | Before | After |
|---|---:|---:|
| One user's upcoming releases | 59.1 ms | **18.2 ms** |
| Top 10 games in a genre | 31.2 ms | **23.8 ms** |

<sub>Medians of 5 runs of the original course queries, after a warm-up. ([script](sql/perf-production.sql), [output](sql/perf-production.out))</sub>

**Security is built in.** Passwords are hashed with Argon2id. Sessions live in the database, which stores only a hash of each token, and the browser holds an HttpOnly cookie. Writes from other origins are refused, and logins, registrations and searches are rate limited.

**It is made to be operated.** One command starts the whole stack. Migrations run before the API starts, containers have health checks, and the database is dumped every night. There are scripts for restoring a backup and commands for routine jobs such as resetting a password.

**The tests use a real database.** More than 230 backend tests run against MySQL rather than mocks, including tests that send competing requests at the same time. The frontend has its own component tests.

## Architecture

```mermaid
flowchart LR
    B([Browser]) -->|HTTPS| W[Caddy<br/>static files, reverse proxy]
    W -->|/api| A[FastAPI]
    A --> D[(MySQL 8.4)]
    S[Setup<br/>migrations, data load] --> D
    M[Maintenance<br/>expired sessions, demo reset] --> D
    D --> K[Nightly backup]
```

| Layer | Built with |
|---|---|
| Frontend | React 19, React Router, Vite, Astryx design system |
| Backend | Python 3.13, FastAPI, PyMySQL |
| Database | MySQL 8.4, versioned SQL migrations |
| Infrastructure | Docker Compose, Caddy (automatic HTTPS) |
| Testing | pytest, Vitest |

The [architecture document](docs/architecture.md) covers the API contract and the reasons behind these choices.

## Quick start

You need [Docker](https://docs.docker.com/get-started/get-docker/) with Compose, and ports 80 and 443 free. In a macOS or Linux shell, or Git Bash on Windows:

```bash
git clone https://github.com/z4ab/cs348-project.git
cd cs348-project
./deploy/init-env.sh
docker compose up -d --build
```

The first start builds the images and loads the data, so it takes a few minutes. Then open <http://localhost> and choose the demo account. `docker compose down` stops the app and keeps its data.

<details>
<summary>Windows PowerShell without Git Bash</summary>

After cloning, copy the settings file instead of running `init-env.sh`:

```powershell
Copy-Item .env.example .env
```

In `.env`, set `DB_PASSWORD` and `DB_ROOT_PASSWORD` to two different long random values, `COOKIE_SECURE=false` and `ALLOW_INSECURE_HTTP=true`. Then run `docker compose up -d --build`.

</details>

These settings are for your own computer only. To run it on a server, follow the [deployment guide](docs/deployment.md).

## Documentation

- [Development](docs/development.md): run it without the production stack, run the tests, find your way around the code
- [Deployment](docs/deployment.md): server setup, HTTPS, backups, updates and a go-live checklist
- [Architecture](docs/architecture.md): design decisions, database changes and the HTTP API
- [Coursework](docs/coursework.md): the original SQL, reports and slides

## Data

Games, platforms, genres and companies come from [IGDB](https://api-docs.igdb.com/). Steam owner estimates come from a [SteamSpy-based dataset](https://huggingface.co/datasets/FronkonGames/steam-games-dataset). It is a fixed snapshot. Check the terms of both sources before running a public copy.

**The 25,000 sample users, their libraries and their reviews are made up**, so the ratings in the screenshots are not real opinions. The app labels sample reviews, nobody can log in as a sample user, and `LOAD_SAMPLE_USERS=false` leaves them out.

## Team

Game Tracker began as a five-person project for CS 348 (databases) in Fall 2026.

| Member | Main contributions to the course project |
|---|---|
| Zaid Abdulameer | IGDB and Steam data pipeline, datasets, reviews feature, performance and indexes, frontend rebuild |
| William Ghazal | Schema, upcoming releases and top-rated features, search paging, concurrency fix and timing |
| Shiva Arya | Schema design, production build script and test queries, backend SQL fixes |
| Arham Hussain | Feature queries and expected outputs, report |
| Osaru Osagie | Application description, schema design, design decisions |

Zaid Abdulameer then turned it into the deployable app, adding accounts, the Docker stack, migrations, backups and automated tests, with Claude Code as a coding agent.
