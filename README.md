# SQL Performance Lab

[![CI](https://github.com/DionatanStocco/sql-performance-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/DionatanStocco/sql-performance-lab/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17.12-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![MySQL](https://img.shields.io/badge/MySQL-8.4.8-4479A1?logo=mysql&logoColor=white)](https://www.mysql.com/)
[![Oracle Database Free](https://img.shields.io/badge/Oracle-Database%20Free-F80000?logo=oracle&logoColor=white)](https://www.oracle.com/database/free/)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Two SQL queries can return the same answer and have very different costs. I’m building this project to investigate that gap: create a realistic workload, inspect what the database does, try a change, and measure whether it helped.

The examples use a fictional e-commerce system with synthetic customers, products, orders, inventory, and payments. Each experiment is designed to be repeatable and to explain its trade-offs, including cases where an optimization does not help.

## Table of contents

- [Project overview](#project-overview)
- [Verified benchmark results](#verified-benchmark-results)
- [Dashboard](#dashboard)
- [Implementation status](#implementation-status)
- [Architecture](#architecture)
- [Technology stack](#technology-stack)
- [Core features](#core-features)
- [Project structure](#project-structure)
- [Experiment catalog](#experiment-catalog)
- [Quick start](#quick-start)
- [Continuous integration](#continuous-integration)
- [Changelog](CHANGELOG.md)
- [Benchmark methodology](#benchmark-methodology)
- [Release](#release)
- [Development roadmap](#development-roadmap)
- [Known limitations](#known-limitations)
- [Contributing](#contributing)
- [Technical documentation](#technical-documentation)
- [License](#license)

## Project overview

SQL Performance Lab is a local environment for exploring database performance with a synthetic e-commerce workload. It supports PostgreSQL, MySQL, and Oracle Database Free. Python scripts generate and load seeded data, run catalogued experiments, compare equivalent SQL formulations and index states, and capture estimated plans. The local REST API and dashboard submit baseline runs and display their saved results. The Oracle bulk-processing experiment runs synthetic DML inside transactions that it rolls back.

The repository is developed in public, one phase at a time. The CLI and local API run catalogued experiments and produce timing reports with environment metadata. The React dashboard submits baseline jobs and displays saved measurements from the API's SQLite history.

## Verified benchmark results

The committed reports include a 10,000-order Oracle bulk-processing run and index comparisons across PostgreSQL, MySQL, and Oracle. The Oracle bulk candidate's median was 10.7885 ms versus 70.2285 ms for row-by-row processing; its mean was lower too, while both P95 values show substantial run-to-run variation. On the index workload, the index helped Oracle slightly and was slower in the captured PostgreSQL and MySQL runs. These are observations from one local environment, not general performance guarantees.

The raw reports, analysis, and methodology are in [benchmark results](docs/performance-results.md). No results for 100,000 or 1,000,000 orders are published because those scales were not benchmarked against the databases in the current environment.

## Dashboard

![SQL Performance Lab dashboard showing a locally stored benchmark report and run history](docs/assets/dashboard-overview.png)

The screenshot is from local dashboard testing; its displayed run is separate from the benchmark reports summarized above.

## Implementation status

| Area | Status |
| --- | --- |
| Docker Compose database environment | Implemented |
| Versioned schema migrations for PostgreSQL, MySQL, and Oracle | Implemented |
| Seeded CSV data generation and manifest | Implemented |
| CSV loading into the local databases | Implemented |
| Read-only benchmark CLI and JSON reports | Implemented |
| Baseline and index experiments | Implemented |
| Database-specific estimated execution-plan capture | Implemented |
| Advanced SQL formulation experiments with result checks | Implemented |
| Oracle row-by-row versus bulk PL/SQL experiment | Implemented |
| Range partitioning experiment on PostgreSQL, MySQL, and Oracle | Implemented |
| Concurrent transaction and row-contention experiment | Implemented |
| Cross-database report comparison with JSON, CSV, and Markdown exports | Implemented |
| Local REST API for baseline experiment execution and job status/results | Implemented |
| Persistent benchmark history exposed through the API | Implemented |
| React and TypeScript dashboard for local benchmark execution and history | Implemented |
| GitHub Actions checks for Python, database integration, and dashboard build | Implemented |

## Architecture

The diagram shows the local dashboard, API, history store, benchmark engine, and database flow.

```mermaid
flowchart LR
    Developer[Developer]
    Dashboard[React and TypeScript dashboard]
    Compose[Docker Compose]
    Migration[Schema migration script]
    SchemaSQL[Versioned SQL migrations]
    Generator[Seeded data generator]
    Dataset[(CSV files and manifest)]
    Loader[CSV loader]
    Experiments[Baseline, index, and advanced SQL runners]
    OracleBulk[Oracle PL/SQL bulk experiment runner]
    Partitioning[Range partition experiment runner]
    Concurrency[Concurrent transaction experiment runner]
    Compare[Cross-database comparison and export script]
    API[FastAPI benchmark API]
    JobManager[Bounded in-memory job manager]
    History[(SQLite benchmark history)]
    PlanCapture[Execution plan capture script]
    Catalogs[Experiment JSON catalogs]
    Engine[Read-only benchmark engine]
    Drivers[Python database drivers]
    PostgreSQL[(PostgreSQL)]
    MySQL[(MySQL)]
    Oracle[(Oracle Database Free)]
    Reports[(Local JSON reports)]
    Developer --> Dashboard
    Dashboard -->|HTTP through local Vite proxy| API

    Developer --> Migration
    Migration --> SchemaSQL
    Migration --> Compose
    Compose --> PostgreSQL
    Compose --> MySQL
    Compose --> Oracle
    Developer --> Generator
    Generator --> Dataset
    Dataset --> Loader
    Loader --> Drivers
    Experiments --> Catalogs
    Experiments --> Engine
    Experiments --> PlanCapture
    OracleBulk --> Oracle
    OracleBulk --> Reports
    Partitioning --> Engine
    Partitioning --> PostgreSQL
    Partitioning --> MySQL
    Partitioning --> Oracle
    Partitioning --> Reports
    Concurrency --> PostgreSQL
    Concurrency --> MySQL
    Concurrency --> Oracle
    Concurrency --> Reports
    Compare --> Reports
    Developer --> API
    API --> JobManager
    JobManager --> Catalogs
    JobManager --> Engine
    JobManager --> History
    Engine --> Drivers
    PlanCapture --> Drivers
    Drivers --> PostgreSQL
    Drivers --> MySQL
    Drivers --> Oracle
    Engine --> Reports
    PlanCapture --> Reports
```

## Technology stack

- **Python** for data generation, loading, migrations orchestration, experiment execution, and reporting.
- **FastAPI** and **Uvicorn** for the local baseline-job API. Their versions are pinned in [`requirements.txt`](requirements.txt).
- **SQLite** for the local history of completed API benchmark runs.
- **React**, **TypeScript**, and **Vite** for the local dashboard. Exact frontend dependency versions are pinned in [`dashboard/package.json`](dashboard/package.json) and [`dashboard/package-lock.json`](dashboard/package-lock.json).
- **PostgreSQL 17.12**, **MySQL 8.4.8**, and **Oracle Database Free 23.26.4**, run locally with [Docker Compose](compose.yaml).
- **psycopg**, **MySQL Connector/Python**, and **python-oracledb** for Python-to-database connections. Their exact versions are pinned in [`requirements.txt`](requirements.txt).
- **SQL** for the database-specific schemas and benchmark queries.
- **JSON and CSV** for experiment definitions, generated datasets, manifests, and local reports.

## Core features

- Start three database engines with localhost-only port bindings and health checks.
- Apply versioned schemas with keys, constraints, and indexes.
- Generate deterministic synthetic CSV datasets from an order count and seed. The manifest records row counts and SHA-256 hashes.
- Load a generated dataset into each local database. The loader refuses to replace populated tables unless `--replace` is explicitly supplied.
- Run one read-only `SELECT` or read-only CTE repeatedly, with warm-ups, per-run timings, row counts, sample standard deviation, percentile summaries, and a configurable 30-second statement timeout.
- Run catalogued baseline workloads, compare a query with and without its composite index, and compare advanced SQL formulations. Result equivalence is checked before the advanced queries are timed.
- Capture native estimated plans with and without the catalogued index using PostgreSQL `EXPLAIN (FORMAT JSON)`, MySQL `EXPLAIN FORMAT=JSON`, and Oracle `DBMS_XPLAN`.
- Compare Oracle row-by-row audit inserts with bounded `BULK COLLECT` and `FORALL`. Each trial rolls back its synthetic audit rows.
- Compare a date-bounded aggregate on an unpartitioned copy of `orders` and a range-partitioned copy across all three databases. The runner verifies equivalent results and drops its temporary tables.
- Measure concurrent transactions updating one shared counter row versus worker-specific rows. Each operation commits independently; result totals are checked and the scratch table is dropped.
- Compare compatible JSON reports from different database engines and export normalized metrics to JSON, CSV, and Markdown.
- Submit catalogued baseline benchmark jobs through a local REST API, inspect job status, and retrieve completed reports.
- Keep completed API reports in local SQLite and search them by database and experiment with paginated history endpoints.
- Use the local dashboard to submit catalogued baseline runs, review run timing distributions, and browse filtered, paginated benchmark history.
- Save detailed JSON reports under `results/`; this local output directory is ignored by Git.

## Project structure

```text
.
├── .github/
│   └── workflows/
│       └── ci.yml
├── .editorconfig
├── .gitignore
├── .env.example
├── CHANGELOG.md
├── compose.yaml
├── LICENSE
├── README.md
├── requirements.txt
├── database/
│   └── migrations/
│       ├── mysql/V001__enterprise_schema.sql
│       ├── oracle/V001__enterprise_schema.sql
│       └── postgres/V001__enterprise_schema.sql
├── docs/
│   ├── architecture.md
│   ├── benchmark-methodology.md
│   ├── database-implementation.md
│   ├── execution-plans.md
│   ├── performance-results.md
│   ├── troubleshooting.md
│   ├── development.md
│   ├── case-studies/
│   ├── assets/
│   └── results/
├── experiments/
│   ├── advanced_sql.json
│   ├── baselines.json
│   ├── indexes.json
│   ├── oracle_bulk.json
│   ├── concurrency.json
│   └── partitioning.json
├── api/
│   ├── __init__.py
│   ├── history.py
│   └── main.py
├── dashboard/
│   ├── index.html
│   ├── package.json
│   ├── package-lock.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   ├── tsconfig.app.json
│   ├── tsconfig.node.json
│   └── src/
│       ├── api.ts
│       ├── App.tsx
│       ├── format.ts
│       ├── format.test.ts
│       ├── main.tsx
│       ├── styles.css
│       ├── vite-env.d.ts
│       └── types.ts
├── scripts/
│   ├── benchmark.py
│   ├── capture_execution_plan.py
│   ├── export_comparison.py
│   ├── generate_data.py
│   ├── load_data.py
│   ├── migrate.py
│   ├── run_advanced_experiment.py
│   ├── run_baselines.py
│   ├── run_concurrency_experiment.py
│   ├── run_index_experiment.py
│   ├── run_oracle_bulk_experiment.py
│   └── run_partition_experiment.py
└── tests/
    ├── test_baseline_experiments.py
    ├── test_benchmark_engine.py
    ├── test_data_generator.py
    ├── test_advanced_sql_experiments.py
    ├── test_benchmark_api.py
    ├── test_benchmark_history.py
    ├── test_concurrency_experiment.py
    ├── test_comparison_exports.py
    ├── test_execution_plan_capture.py
    ├── test_index_experiments.py
    ├── test_oracle_bulk_experiment.py
    ├── test_partitioning_experiment.py
    └── test_schema_migrations.py
```

## Experiment catalog

| ID | Workload | Current purpose |
| --- | --- | --- |
| `order-status-summary` | Group orders by status | Count orders and sum order value by status. |
| `customer-order-totals` | Customer-to-order aggregation | Count orders and sum order value per customer, including customers without orders. |
| `category-product-sales` | Three-table join and aggregation | Aggregate item quantity and net value by product category. |
| `fulfilled-orders-by-date` | Filtered order aggregate with an index comparison | Compare the same count and sum query without and with `idx_orders_status_date`; capture its estimated plan in both states. |
| `fulfilled-customer-semijoin` | `JOIN DISTINCT` versus `EXISTS` | Return customers with fulfilled orders without duplicate customer rows. |
| `fulfilled-order-latest-event` | Correlated `MAX` versus grouped `LEFT JOIN` | Find each fulfilled order's latest transaction event. |
| `fulfilled-order-audit-insert` | Oracle row-by-row insert versus `BULK COLLECT` and `FORALL` | Insert a synthetic audit row for every fulfilled order, then roll back each trial. |
| `orders-by-quarter` | Heap table versus quarterly range partitioning | Compare a July–September order status aggregate using temporary copies without keys or indexes. |
| `counter-row-contention` | Shared counter row versus worker-striped rows | Compare committed update throughput and client-observed transaction latency as concurrent workers contend for row locks. |
| Comparison exporter | Compatible reports from different database engines | Align case labels and configuration, then export descriptive metrics as JSON, CSV, and Markdown. |

Definitions live in [`experiments/baselines.json`](experiments/baselines.json), [`experiments/indexes.json`](experiments/indexes.json), [`experiments/advanced_sql.json`](experiments/advanced_sql.json), [`experiments/oracle_bulk.json`](experiments/oracle_bulk.json), [`experiments/partitioning.json`](experiments/partitioning.json), and [`experiments/concurrency.json`](experiments/concurrency.json). Index and plan experiments temporarily change one local index and restore its original presence state when they finish.

## Quick start

### Prerequisites

- Git
- Python 3.11 or newer and `pip`
- Node.js 22.12 or newer and npm (for the dashboard)
- Docker Desktop or Docker Engine with the Compose plugin
- Enough local disk and memory for the selected database images and dataset size

### 1. Clone and configure the databases

```sh
git clone https://github.com/DionatanStocco/sql-performance-lab.git
cd sql-performance-lab
```

Create the local environment file from [`.env.example`](.env.example) and replace the sample passwords with development-only values:

```powershell
Copy-Item .env.example .env
```

On Linux or macOS, use `cp .env.example .env`. The `.env` file is ignored by Git. Do not use these local credentials outside development.

Start the database containers and wait for their health checks:

```sh
docker compose up -d --wait
docker compose ps
```

The default host ports are PostgreSQL `5432`, MySQL `3307`, and Oracle `1521`; they are bound to localhost and can be changed in `.env`. MySQL uses port `3307` to avoid a conflict with the usual local MySQL port. Compose stores data in named volumes, which survive container restarts. To delete the containers and their database data, run `docker compose down -v`.

Optional connectivity checks:

```sh
docker compose exec postgres psql -U sql_lab -d sql_lab -c "SELECT 1;"
docker compose exec mysql mysql -u sql_lab -p -D sql_lab -e "SELECT 1;"
docker compose exec oracle healthcheck.sh FREEPDB1
```

The MySQL command prompts for the password from `.env`. The Oracle command checks service health.

### 2. Install Python dependencies

Install the pinned database drivers before running the Python scripts.

**Windows PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

**Linux or macOS:**

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### 3. Apply the schema and run the tests

```sh
python scripts/migrate.py
python -m unittest discover -s tests -v
```

The schema tests use the running Docker databases and the credentials in `.env`. The migration runner skips versions already applied.

### 4. Generate and load synthetic data

Generate 10,000 orders with a fixed seed:

```sh
python scripts/generate_data.py --orders 10000 --seed 42
```

The generator creates `data/generated/orders-10000-seed-42/`, including CSV files and `dataset_manifest.json`. It will not overwrite an existing output directory. To create a separate dataset, pass a new path with `--output`.

Load the dataset into each database:

```sh
python scripts/load_data.py --database postgres --data data/generated/orders-10000-seed-42
python scripts/load_data.py --database mysql --data data/generated/orders-10000-seed-42
python scripts/load_data.py --database oracle --data data/generated/orders-10000-seed-42
```

The loader expects the project's benchmark tables to be empty. `--replace` deletes rows from those tables before loading; use it only when you intend to replace their data.

### 5. Run an experiment

Run a baseline workload:

```sh
python scripts/run_baselines.py --database postgres --experiment order-status-summary --data data/generated/orders-10000-seed-42 --iterations 30 --warmups 5
```

Available baseline IDs are `order-status-summary`, `customer-order-totals`, and `category-product-sales`. The script checks database row counts against the selected dataset manifest before measuring.

Compare the SQL formulations in the advanced catalog:

```sh
python scripts/run_advanced_experiment.py --database postgres --experiment fulfilled-customer-semijoin --data data/generated/orders-10000-seed-42 --iterations 30 --warmups 5
```

The other experiment is `fulfilled-order-latest-event`. The runner compares the complete result sets and stops without timing if they differ. Its report records both query measurements and result hashes. The candidate SQL is not assumed to be faster.

Compare the filtered order query with and without the composite index:

```sh
python scripts/run_index_experiment.py --database postgres --experiment fulfilled-orders-by-date --data data/generated/orders-10000-seed-42 --iterations 30 --warmups 5
```

The index experiment temporarily removes and recreates `idx_orders_status_date`; it verifies equivalent query results and restores the index's original presence state. Reports are written to the ignored `results/` directory.

Capture the database's estimated plan for the same query with and without the index:

```sh
python scripts/capture_execution_plan.py --database postgres --experiment fulfilled-orders-by-date --data data/generated/orders-10000-seed-42
```

Use `mysql` or `oracle` for the other engines. PostgreSQL and MySQL plans are saved in their native JSON formats; Oracle output comes from `DBMS_XPLAN.DISPLAY`. The command restores the index's original presence state and writes a report under `results/plans/`. `EXPLAIN` captures an estimated plan; it does not execute the query or report actual row counts and timings.

For a simple benchmark-engine smoke test, run `SELECT 1` against a supported database:

```sh
python scripts/benchmark.py --database postgres --sql "SELECT 1" --iterations 30 --warmups 5
python scripts/benchmark.py --database mysql --sql "SELECT 1" --iterations 30 --warmups 5
python scripts/benchmark.py --database oracle --sql "SELECT 1 FROM DUAL" --iterations 30 --warmups 5
```

The smoke test checks connectivity and execution; it is not a useful performance comparison.

### 6. Run the local API

Start the API bound to loopback so it is reachable only from the local machine:

```powershell
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/docs` for the interactive API reference. `GET /health` checks service status; `GET /api/v1/experiments` lists baseline experiments. Submit a job with `POST /api/v1/benchmarks`:

```json
{
  "database": "postgres",
  "experiment_id": "order-status-summary",
  "dataset_id": "orders-10000-seed-42",
  "iterations": 30,
  "warmups": 5
}
```

The response includes a job ID. Poll `GET /api/v1/benchmarks/{job_id}` until its status is `completed`, then retrieve the report from `GET /api/v1/benchmarks/{job_id}/result`. The API accepts only catalogued baseline experiment IDs; arbitrary SQL is not accepted. At most two jobs run at once. Completed reports are saved to the ignored local file `results/benchmark_history.sqlite3`. List records with `GET /api/v1/history` and fetch a full report with `GET /api/v1/history/{history_id}`. Job state is in memory and disappears when the API stops, but saved history remains available after restart.

### 7. Run the local dashboard

Install Node.js 22.12 or newer and keep the API running in another terminal. If the API uses a port other than `8000`, configure the Vite proxy target before starting the frontend.

**Windows PowerShell:**

```powershell
cd dashboard
npm ci
$env:VITE_API_PROXY_TARGET = "http://127.0.0.1:8001"
npm run dev
```

Use `http://127.0.0.1:8000` if the API is running on its default port; omit the environment variable in that case. Open the local URL printed by Vite (normally `http://127.0.0.1:5173`). The dashboard submits only catalogued baseline experiments and reads completed reports from local API history.

Run the frontend checks from `dashboard/`:

```sh
npm test
npm run build
```

Run the Oracle bulk-processing experiment after loading the dataset into Oracle:

```sh
python scripts/run_oracle_bulk_experiment.py --experiment fulfilled-order-audit-insert --data data/generated/orders-10000-seed-42 --iterations 30 --warmups 5
```

The experiment compares row-by-row inserts with a 500-row `BULK COLLECT`/`FORALL` batch. It verifies the exact order-ID results before timing, inserts only synthetic rows into `audit_logs`, and rolls each invocation back. Do not run it concurrently with other writers to `audit_logs`. Reports are saved under `results/oracle-bulk/`.

Compare quarterly range partitioning on PostgreSQL, MySQL, or Oracle:

```sh
python scripts/run_partition_experiment.py --database postgres --experiment orders-by-quarter --data data/generated/orders-10000-seed-42 --iterations 30 --warmups 5
```

The runner measures query execution and fetch time only; temporary-table creation and data copy are reported separately. It removes its uniquely named temporary tables after execution. MySQL does not support foreign keys on partitioned tables, so this experiment uses a constraint-free copy of `orders`.

Measure concurrent write contention on any supported database:

```sh
python scripts/run_concurrency_experiment.py --database postgres --experiment counter-row-contention --workers 4 --operations-per-worker 100 --rounds 3
```

Each worker uses its own connection and commits every counter update. The shared-row scenario directs all workers to one row; the striped scenario assigns each worker a separate row. Scenario order alternates between rounds to reduce fixed ordering effects. The runner validates committed totals and drops its scratch table when finished.

Compare reports for the same experiment from at least two database engines. Provide one report path per engine. For example, replace the paths below with the generated `order-status-summary` files:

```sh
python scripts/export_comparison.py --reports results/baselines/order-status-summary-postgres-report.json results/baselines/order-status-summary-mysql-report.json results/baselines/order-status-summary-oracle-report.json --output results/comparisons/order-status-summary
```

The exporter checks experiment and case labels, dataset metadata, sample counts, and metric types. When a report contains multiple cases, select a shared label with `--case`. It refuses to overwrite existing exports and writes `.json`, `.csv`, and `.md` files. Comparison output is descriptive; local hardware, database settings, and cache conditions can differ.

## Continuous integration

GitHub Actions runs on pushes and pull requests targeting `main`. The Python job starts PostgreSQL, MySQL, and Oracle with Docker Compose, installs the pinned Python dependencies, compiles the application modules, and runs the full unittest suite. A separate dashboard job runs the frontend tests and production build. The workflow uses the development-only sample credentials from `.env.example` and tears down its database containers after the job.

## Benchmark methodology

- Each benchmark opens one database connection, performs the requested warm-up runs, then records individual measured runs. Connection setup is reported separately.
- The timed interval covers client-side query execution and fetching all result rows in batches. Transaction setup and rollback are excluded.
- Each query runs in a read-only transaction. The CLI accepts one `SELECT` statement or read-only CTE and rejects other statement types.
- The common benchmark engine uses a 30,000 ms statement timeout by default. Set `--timeout-ms 0` to disable it. PostgreSQL and MySQL apply server-side `SELECT` limits; Oracle uses python-oracledb's per-round-trip `call_timeout`, so a result fetched over multiple round trips may take longer than the configured value overall.
- Reports include database and driver versions, Python version, query hash, dataset metadata when supplied, individual timings, row counts, minimum, maximum, mean, sample standard deviation, median, P95, P99, and throughput. Standard deviation is undefined for a single measured run and is reported as `null`.
- The advanced SQL runner compares full result sets before timing either query and records hashes and row counts for the equivalence check.
- The Oracle PL/SQL experiment includes the PL/SQL call and OUT bind retrieval in its timing, but excludes connection setup and rollback. Rows processed per second is reported separately from result-fetch throughput.
- The partitioning experiment copies `orders` into temporary heap and quarterly range-partitioned tables. Copy and DDL time are reported separately and excluded from query measurements; the runner checks result equivalence before timing.
- The concurrency experiment measures client-observed time for each update-and-commit transaction plus total wall time per round. It reports throughput and latency percentiles, but does not collect database-native lock wait time.
- The cross-database exporter requires compatible experiment/case labels, matching available dataset and workload metadata, and matching metric types. It does not adjust for hardware, database configuration, or cache differences.
- Percentiles use the nearest-rank method. Fewer than 30 iterations are flagged as descriptive only.
- Warm-ups can affect database caches. Cache conditions are reported as uncontrolled; the CLI does not capture container resource limits or database configuration.
- Index creation and removal are outside the measured query interval. The optimizer may choose a different access path; the execution-plan capture command records estimated plans for review.
- Cross-database timings depend on the local machine, database versions, drivers, container settings, and cache state. Treat them as observations from one setup, not universal rankings.

For a comparable rerun, keep the database image versions, experiment ID, generated dataset size and seed, measured iteration count, and warm-up count the same. Generated dataset manifests record row counts and SHA-256 file hashes. Benchmark reports record query hashes and the available database, driver, Python, and host metadata. Timings can still vary with cache state, container resources, and concurrent activity.

## Release

Version `1.0.0` is published as [`v1.0.0`](https://github.com/DionatanStocco/sql-performance-lab/releases/tag/v1.0.0). Later changes on `main` are post-release work; the published tag remains immutable.

## Development roadmap

Phases 1–18 are implemented and version `1.0.0` is published. Current limits and follow-up work are listed below; planned work is not presented as implemented.

| Phase | Status | Deliverable |
| --- | --- | --- |
| 1–13 | Implemented | Repository foundation, databases, schemas, data generation, benchmark engine, baselines, index and plan experiments, advanced SQL, Oracle bulk processing, range partitioning, concurrent transactions, and cross-database report exports. |
| 14 | Implemented | Local FastAPI service for catalogued baseline job submission, bounded execution, and job status. |
| 15 | Implemented | Persist completed benchmark reports and expose searchable, paginated history through the API. |
| 16 | Implemented | React and TypeScript dashboard for catalogued baseline jobs, actual report metrics, and filtered history. |
| 17 | Implemented | API-to-SQLite history integration coverage and GitHub Actions validation for Python, all three databases, and the dashboard. |
| 18 | Implemented | Reproducibility review, corrected project documentation, changelog, and published 1.0.0 release. |
| 19 | Planned | Collect actual execution statistics for PostgreSQL, MySQL, and Oracle with safe estimated-plan fallbacks. |
| 20 | Planned | Publish verified 100,000- and 1,000,000-order database runs when they can be measured in isolated environments with adequate resources. |
| 21 | Planned | Apply bounded timeouts to custom Oracle bulk, concurrency, and plan-capture runners. |

## Known limitations

- The project currently targets local Docker-based development; it is not a production deployment or managed benchmark service.
- The baseline benchmark engine runs one query at a time. Concurrent writes are covered by a separate counter contention experiment.
- Cache state, container CPU and memory limits, and database configuration are not controlled or fully captured.
- Plan capture currently covers one catalogued query. Plans and cost units differ between database engines; this phase captures estimated plans but not actual runtime rows or resource use.
- Advanced SQL comparisons currently cover two catalogued query pairs. Their results and performance depend on data distribution, indexes, statistics, database configuration, and cache state.
- Oracle bulk processing currently covers one catalogued experiment against `audit_logs`; trials roll back and should not run concurrently with other writers to that table.
- The partitioning comparison currently covers one date-bounded aggregate on constraint-free copies. It does not compare partitioned-table insert cost, index designs, maintenance, or plans, and its fixed quarterly ranges suit the synthetic 2020 dataset only.
- The concurrency experiment currently covers one counter-update workload and per-operation commits. It does not create deadlocks, compare isolation levels or batching strategies, or report server-side lock wait metrics.
- The API and dashboard currently run baseline experiments only. Active job state remains in process memory, with no authentication or cancellation; bind the API to loopback for local development. Completed reports persist locally in SQLite.
- The dashboard requires the API and local dataset/database setup. It does not provide a hosted service, authentication, arbitrary SQL execution, or visualization for advanced experiment reports.
- Results depend on dataset size, hardware, database and driver versions, and configuration. Do not generalize a local run into a universal database ranking.
- The current result archive contains completed 10,000-order runs. Larger deterministic dataset generation is supported by the CLI, but database measurements at 100,000 and 1,000,000 orders have not been published.
- Oracle PL/SQL bulk, concurrency, and execution-plan custom runners do not yet share the common benchmark timeout behavior.

## Contributing

Contributions and focused experiment proposals are welcome. Before opening a pull request:

1. Keep changes scoped and explain the problem or hypothesis behind a new experiment.
2. Use synthetic data only; do not commit `.env`, credentials, generated datasets, or routine output under the ignored `results/` directory. Curated evidence under `docs/results/` is intentionally versioned.
3. Run the relevant tests. The full suite requires Docker databases and a configured `.env` file.
4. For performance changes, include the dataset size and seed, database versions, measurement settings, result-equivalence check, and known limitations. Do not present a smoke test as a performance result.

## Technical documentation

- [Architecture and component boundaries](docs/architecture.md)
- [Benchmark methodology and measurement caveats](docs/benchmark-methodology.md)
- [Verified reports and result interpretation](docs/performance-results.md)
- [Execution plan analysis](docs/execution-plans.md)
- [Database-specific behavior](docs/database-implementation.md)
- [Troubleshooting local setup](docs/troubleshooting.md)
- [Development setup and validation](docs/development.md)
- [Audit findings and follow-up priorities](docs/engineering-audit.md)
- [Oracle PL/SQL bulk-processing case study](docs/case-studies/oracle-bulk.md)
- [Index selection case study](docs/case-studies/index-selection.md)
- [Execution-plan case study](docs/case-studies/execution-plans.md)

## License

This project is licensed under the [MIT License](LICENSE).
