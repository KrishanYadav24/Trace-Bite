# Local application setup

TraceBite is an academic prototype. Use the synthetic dataset and synthetic credentials for evaluation.

## Windows without application containers

Use Python 3.11 or later, Node.js 22, and PostgreSQL 17. Set the database password and URL to match your local database. If PostgreSQL runs in Compose, start it on port 55432. Use an alphanumeric local password for the commands shown.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e "backend[test]"
$env:TRACE_BITE_DB_PASSWORD = [guid]::NewGuid().ToString("N")
docker compose up -d --wait db
$env:TRACE_BITE_DATABASE_URL = "postgresql+psycopg://trace_bite:${env:TRACE_BITE_DB_PASSWORD}@127.0.0.1:55432/trace_bite"
$env:TRACE_BITE_ENV = "development"
$env:TRACE_BITE_ORIGIN = "http://127.0.0.1:5173"
$env:TRACE_BITE_DEMO_PASSWORD = Read-Host "Synthetic demo password (12+ characters)"
.\.venv\Scripts\python -m alembic -c database/alembic.ini upgrade head
.\.venv\Scripts\python -m database.seeds.seed
.\.venv\Scripts\python -m database.seeds.demo_accounts
.\.venv\Scripts\python -m uvicorn trace_bite.main:app --host 127.0.0.1 --port 8000
```

For standalone PostgreSQL, create a disposable database and substitute its URL, omitting the Compose command. In another PowerShell terminal, run:

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run dev -- --host 127.0.0.1
```

Open [TraceBite](http://127.0.0.1:5173). API reference and readiness are at [OpenAPI UI](http://127.0.0.1:5173/docs) and [readiness](http://127.0.0.1:5173/health/ready).

## Docker Compose

```powershell
$env:TRACE_BITE_DB_PASSWORD = [guid]::NewGuid().ToString("N")
$env:TRACE_BITE_DEMO_PASSWORD = Read-Host "Synthetic demo password (12+ characters)"
docker compose up --build -d
docker compose exec api python -m database.seeds.seed
docker compose exec -e TRACE_BITE_DEMO_PASSWORD api python -m database.seeds.demo_accounts
```

Open [TraceBite in Compose](http://127.0.0.1:8080). Retain the original database password when reusing a volume. Compose is a loopback development profile. A deployed environment must use HTTPS, secure cookies, reviewed retention controls, and separately provisioned accounts.

## Synthetic accounts

Each account uses the local password supplied to the development-only credential seeder. Example usernames are `syn-restaurant-01-representative`, `syn-supplier-01-representative`, `syn-hospital-01-representative`, `syn-laboratory-01-representative`, `synthetic-investigator`, `synthetic-platform-reviewer`, and `syn-sandbox-01-representative` (Simulated Government Reviewer, Academic).

Run `python -m pytest -q` in the environment with the disposable database URL set and migrations applied. Run `npm.cmd --prefix frontend run build` to verify TypeScript and the production bundle.
