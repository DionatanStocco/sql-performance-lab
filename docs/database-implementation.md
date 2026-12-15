# Database-specific implementation

## PostgreSQL

- Python access uses psycopg; the CLI uses a five-second connection timeout.
- The common read path opens a `READ ONLY` transaction.
- Schema and migration SQL are in `database/migrations/postgres/`.
- Current plan capture uses `EXPLAIN (FORMAT JSON)`, which is estimated and does not execute the query.
- The partition experiment uses a heap copy and range partitions on `ordered_at`; setup and copying are excluded from query timing.

## MySQL

- Python access uses Connector/Python; the CLI uses a five-second connection timeout.
- The common read path starts a read-only transaction.
- Schema and migration SQL are in `database/migrations/mysql/`.
- Current plan capture uses `EXPLAIN FORMAT=JSON`. `EXPLAIN ANALYZE` and runtime row measurements are not currently collected.
- MySQL partitioned-table foreign-key restrictions mean the partition experiment uses a constraint-free copy of `orders`.

## Oracle Database Free

- Python access uses python-oracledb in its default Thin mode and connects to `FREEPDB1`.
- The common read path marks the transaction read-only.
- Schema and migration SQL are in `database/migrations/oracle/`.
- Current plan capture uses `EXPLAIN PLAN` and `DBMS_XPLAN.DISPLAY` with basic operations, predicates, and optimizer cost. It does not use `DISPLAY_CURSOR` or `ALLSTATS LAST`.
- The Oracle bulk experiment compares individual PL/SQL DML with bounded `BULK COLLECT` and `FORALL` processing. Each trial rolls back its synthetic audit writes.

## Cross-engine comparison

The migration and report layers normalize project-specific behavior; they do not make engine cost models, execution plans, or database versions equivalent. Oracle edition and image licensing terms should be reviewed by anyone redistributing or deploying the database image. This repository uses Oracle Database Free for local development.
