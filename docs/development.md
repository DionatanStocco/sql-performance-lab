# Development setup

## Requirements

- Python 3.11 or newer.
- Docker Desktop or Docker Engine with Docker Compose for database integration tests and local measurements.
- Node.js 22.12 or newer for the dashboard.
- The database images listed in [`compose.yaml`](../compose.yaml). Oracle Database Free has additional local disk and memory requirements.

## Python

From the repository's `project/` directory:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
docker compose up -d --wait
python scripts/migrate.py
python -m unittest discover -s tests -v
```

Install the pinned Python dependencies before running migrations or scripts that connect to a database. The full test suite invokes the running databases; it is not an offline-only suite.

## Dashboard

Keep the API process running in one terminal, and start the dashboard in another:

```powershell
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
Set-Location dashboard
npm ci
npm test
npm run build
npm run dev
```

The dashboard uses the local Vite proxy. The API and frontend should be bound to loopback during development.

## CI commands

GitHub Actions runs Python bytecode compilation and the complete unittest suite after starting all three database containers. The dashboard job runs `npm ci`, `npm test`, and `npm run build`. There is no configured linter or static security scanner in the repository at this time.
