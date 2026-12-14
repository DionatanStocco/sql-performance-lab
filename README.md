# SQL Performance Lab

Two SQL queries can return the same answer and have very different costs. I’m building this project to investigate that gap: create a realistic workload, inspect what the database does, try a change, and measure whether it helped.

The examples will use a fictional e-commerce system, with synthetic customers, products, orders, inventory, and payments. The goal is to make each experiment repeatable and explain the trade-offs, including cases where an optimization does not help.

## Status

The repository includes local database containers, versioned enterprise schema migrations, a seeded synthetic dataset generator, and an initial read-only benchmark CLI. The API and dashboard are still planned.

## Planned direction

Oracle Database Free, PostgreSQL, and MySQL run locally with Docker Compose. Python will handle benchmark orchestration and the planned FastAPI service; the planned dashboard will use React and TypeScript. Container image versions are pinned in [compose.yaml](compose.yaml).

The schema models customers, products, suppliers, inventory, orders, payments, shipments, transaction history, and audit events. Migrations create database-specific tables and constraints for PostgreSQL, MySQL, and Oracle. The generator writes related synthetic records to CSV and includes a manifest with row counts and SHA-256 hashes. Experiments are expected to record measurement conditions such as data size and seed, database version, configuration, hardware limits, repetitions, and cache state.

## Start the databases

Install Docker Desktop or Docker Engine with the Compose plugin. Copy `.env.example` to `.env`, replace the sample passwords with local development passwords, then start the databases:

```powershell
Copy-Item .env.example .env
docker compose up -d --wait
docker compose ps
```

On Linux or macOS, use `cp .env.example .env` for the first command. Ports are bound to localhost and can be changed in `.env`. Compose stores database files in named volumes, so they survive container restarts. To remove the containers and their database data, run `docker compose down -v`.

The default host ports are PostgreSQL `5432`, MySQL `3307`, and Oracle `1521`. MySQL uses `3307` to avoid colliding with a local MySQL service on the usual `3306` port. The `docker compose up --wait` command waits until each database health check passes. You can also run a query against PostgreSQL and MySQL:

```sh
docker compose exec postgres psql -U sql_lab -d sql_lab -c "SELECT 1;"
docker compose exec mysql mysql -u sql_lab -p -D sql_lab -e "SELECT 1;"
docker compose exec oracle healthcheck.sh FREEPDB1
```

The MySQL command prompts for the password set in `.env`. PostgreSQL and Oracle health checks verify that their database services are ready. These containers are for local development; do not expose them to a public network or reuse the sample credentials.

## Apply the schema

The Oracle schema uses the `SQL_LAB` application user configured in `.env`. Apply the versioned migrations after starting the databases:

```powershell
python scripts/migrate.py
python -m unittest discover -s tests
```

The migration runner skips versions already recorded in each database. The integration tests check that all expected tables exist, that invalid rows are rejected by key constraints, and that running migrations again leaves the schema unchanged.

## Generate a dataset

Choose the number of orders as the workload scale. The generator derives customer, product, supplier, warehouse, and inventory counts from that number, then creates related order items, payments, shipments, transaction history, and audit rows:

    python scripts/generate_data.py --orders 10000 --seed 42

The output goes to data/generated/orders-10000-seed-42/, which is ignored by Git. The directory contains one CSV per table and dataset_manifest.json with the seed, counts, Python and generator versions, and file hashes. Use the same order count, seed, generator version, and Python version to reproduce identical files; choose a different --output directory to compare two runs. The generator will not overwrite an existing output directory.

This phase produces CSV files; loading generated datasets into the database containers is planned for a later phase. Run the generator tests without Docker with:

    python -m unittest discover -s tests -p test_data_generator.py -v

The complete test suite also runs schema integration tests and therefore requires Docker containers and a configured .env.

## Run a benchmark

Install the pinned Python database drivers in a virtual environment:

    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt

On Linux or macOS, use .venv/bin/python for the second command. The benchmark CLI reads local connection settings from .env.

Run a read-only smoke query against a database:

    python scripts/benchmark.py --database postgres --sql "SELECT 1" --iterations 30 --warmups 5 --output results/postgres-smoke.json
    python scripts/benchmark.py --database mysql --sql "SELECT 1" --iterations 30 --warmups 5
    python scripts/benchmark.py --database oracle --sql "SELECT 1 FROM DUAL" --iterations 30 --warmups 5

The CLI accepts one SELECT statement or read-only CTE. Each run uses a read-only transaction, consumes the result rows in batches, and records per-run elapsed time, rows returned, min, max, mean, median, P95, P99, and execution rate. Connection setup is reported separately. Timings include query execution and result fetching, but exclude transaction setup and rollback. Warm-ups may affect cache state; the report labels cache conditions as uncontrolled.

Use at least 30 measured iterations for useful percentile estimates. The CLI flags smaller samples in the report. Optional --dataset-size and --dataset-seed values are metadata only; supply them only when those values describe the data loaded in the selected database. The report records host OS and CPU count, but does not capture container limits or database configuration. A SELECT 1 run checks the engine; it is not a meaningful performance comparison.

Reports are JSON and are not overwritten if the output path already exists. The results/ directory is ignored by Git. All database credentials remain in .env and are not included in reports.

## Run baseline experiments

Generate a dataset, start the database containers, and apply the schema before loading data. The loader checks that the benchmark tables are empty and stops if they already contain rows:

    python scripts/generate_data.py --orders 10000 --seed 42
    python scripts/load_data.py --database postgres --data data/generated/orders-10000-seed-42

Repeat the load command with `mysql` or `oracle` to prepare those databases. To intentionally replace rows in the project's benchmark tables, pass `--replace`; this deletes those tables' rows before loading. Back up anything you need first.

The initial baseline catalog contains order totals by status, customer order totals, and product sales by category. Run one experiment after loading the same generated dataset:

    python scripts/run_baselines.py --database postgres --experiment order-status-summary --data data/generated/orders-10000-seed-42 --iterations 30 --warmups 5

Use `customer-order-totals` or `category-product-sales` for the other catalog entries. Run the same dataset, experiment, iteration count, and warm-up count against each database. Reports include the dataset's requested order count and seed, database and driver versions, individual timings, and a summary. Results go under `results/baselines/`, which is ignored by Git. Cache state and container resource limits remain uncontrolled, so treat these initial measurements as local baselines rather than universal rankings.

## Compare an index

The index experiment compares a filtered order aggregate before and after creating the existing `(order_status, ordered_at)` index. It checks that the result rows are identical and restores whether the index existed before the run:

    python scripts/run_index_experiment.py --database postgres --experiment fulfilled-orders-by-date --data data/generated/orders-10000-seed-42 --iterations 30 --warmups 5

The command temporarily drops or creates `idx_orders_status_date` in the selected local database. Run it only after loading the dataset and applying the schema. Index build and removal time is excluded from query timings. Comparison and per-state JSON reports go to `results/indexes/`. A later phase will capture execution plans to confirm which access path the optimizer chose.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
