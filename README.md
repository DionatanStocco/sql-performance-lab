# SQL Performance Lab

Two SQL queries can return the same answer and have very different costs. I’m building this project to investigate that gap: create a realistic workload, inspect what the database does, try a change, and measure whether it helped.

The examples will use a fictional e-commerce system, with synthetic customers, products, orders, inventory, and payments. The goal is to make each experiment repeatable and explain the trade-offs, including cases where an optimization does not help.

## Status

The repository includes local database containers and versioned enterprise schema migrations. Data generation, benchmarks, API, and dashboard are still planned.

## Planned direction

Oracle Database Free, PostgreSQL, and MySQL run locally with Docker Compose. Python will handle benchmark orchestration and the planned FastAPI service; the planned dashboard will use React and TypeScript. Container image versions are pinned in [compose.yaml](compose.yaml).

The schema models customers, products, suppliers, inventory, orders, payments, shipments, transaction history, and audit events. Migrations create database-specific tables and constraints for PostgreSQL, MySQL, and Oracle. Experiments are expected to compare equivalent results and record measurement conditions such as data size and seed, database version, configuration, hardware limits, repetitions, and cache state.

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

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
