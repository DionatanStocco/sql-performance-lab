# Case study: index selection depends on the engine and workload

## Problem and hypothesis

The `fulfilled-orders-by-date` query filters by `order_status` and `ordered_at` and aggregates rows. The experiment compares the same query with and without a composite index on `(order_status, ordered_at)`. An index can reduce rows visited when it is selective, but can add lookup and maintenance costs or fail to help when the optimizer prefers another path.

## Validation and environment

All six reports use 10,000 generated orders with seed 42, 30 measured iterations, and 5 warm-ups. The runner verifies normalized query results and restores the original index-presence state. The measurements are from one Windows host with Docker containers; cache and database settings were uncontrolled.

## Measurements

| Database | Median without index | Median with index | P95 without index | P95 with index |
| --- | ---: | ---: | ---: | ---: |
| PostgreSQL 17.12 | 1.4830 ms | 1.9801 ms | 1.9879 ms | 2.6187 ms |
| MySQL 8.4.8 | 3.0812 ms | 4.1372 ms | 3.6705 ms | 4.5177 ms |
| Oracle Database Free | 1.0230 ms | 0.9980 ms | 1.2596 ms | 1.1826 ms |

The captured index reduced median latency by about 2.4% on Oracle, while measured medians were about 33.5% higher on PostgreSQL and 34.3% higher on MySQL. These are small-sample observations; they do not establish that the index is beneficial or harmful for those products generally.

## Analysis and trade-offs

An index is useful only when the optimizer's chosen access path and data distribution support it. At 10,000 rows, a scan can be cheaper than index traversal plus heap/table lookups. The PostgreSQL estimated plan changed from a sequential scan to bitmap index and heap scans, but the measured median became slower. This illustrates why an estimated plan or an index's existence alone does not prove a performance win.

The test changes a local database index during the run. Run it against the lab database only, avoid concurrent schema changes or other benchmark writers, and inspect the report's restored-state marker. The experiment excludes index DDL time and does not quantify write amplification or storage use.

## Reproducibility

The individual JSON reports and PostgreSQL comparison report are in [`docs/results/`](../results/). Run `scripts/run_index_experiment.py` for each supported engine using the README command. Do not compare these local timings as an engine ranking.
