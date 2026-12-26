# Development

You need Docker, Python 3.13 and Node 22.22.2 or newer (Vite 8 does not run on older versions such as 20.10).

Run the commands from the repository root unless a step says otherwise.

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

## Tests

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
