# Architecture

SQL Performance Lab is a local-first benchmark workspace. It has two execution paths: Python CLI scripts for the catalogued experiments and a FastAPI job API used by the dashboard for baseline reads.

```mermaid
flowchart LR
  Dev[Developer] --> CLI[Python CLI]
  Dev --> UI[React and TypeScript dashboard]
  UI -->|Vite proxy / HTTP| API[FastAPI]
  API --> Jobs[Bounded in-process job manager]
  Jobs --> Catalog[JSON baseline catalog]
  Jobs --> Engine[Read-only benchmark engine]
  Engine --> Drivers[Python DB drivers]
  Drivers --> PG[(PostgreSQL)]
  Drivers --> MY[(MySQL)]
  Drivers --> ORA[(Oracle Database Free)]
  Engine --> Reports[Local JSON reports]
  API --> SQLite[(SQLite completed-run history)]
  CLI --> Migrate[Schema migrations]
  CLI --> Generate[Deterministic CSV generator]
  Generate --> Dataset[CSV files and manifest]
  Dataset --> Loader[CSV loader]
  Loader --> Drivers
  CLI --> Experiments[Experiment runners]
  Experiments --> Catalog
  Experiments --> Reports
```

## Component boundaries

- `scripts/benchmark.py` owns database connections, read-only query execution, timing samples, and common summary calculations.
- Experiment scripts own catalog validation, temporary DDL, experiment-specific equivalence checks, and domain-specific report fields.
- `database/migrations/` contains independent SQL migrations for each engine. `scripts/migrate.py` applies the versioned files and tracks applied versions in each database.
- `api/main.py` accepts a bounded request for a catalogued baseline, validates its dataset ID, executes it in a small thread pool, and exposes status and result endpoints. It does not accept SQL text.
- `api/history.py` stores completed API reports in a local SQLite file. Job state is in process memory and is not restored after restart.
- `dashboard/src/` contains a single-page interface that submits baseline jobs and reads the saved history endpoints. Advanced experiment reports are not integrated into the dashboard.
- `compose.yaml` starts local database containers with loopback-only published ports and persistent named volumes.

## Data and trust boundaries

All generated order data is fictional. The API is intended for loopback development and has no authentication. The benchmark CLI validates one read-only transaction and database transactions provide an additional write guard, but the service is not designed as a public or multi-tenant endpoint.

The report directories and SQLite history are local outputs. `docs/results/` is an intentionally curated subset of sanitized, previously executed reports for public review; routine output under `results/` remains ignored.

## Architectural trade-offs

The API uses a bounded in-process executor to keep the local stack small. This limits simultaneous jobs but loses queued and running state on process restart. SQLite avoids a second service for history. Neither choice provides a distributed job queue or multi-user coordination, and the README describes these as local development capabilities.
