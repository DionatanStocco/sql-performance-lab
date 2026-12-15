# Execution plan analysis

The current `capture_execution_plan.py` workflow captures estimated plans for the catalogued `fulfilled-orders-by-date` query in two index states. It restores the original index-presence state after collection.

| Engine | Current command | Plan type | Runtime statistics |
| --- | --- | --- | --- |
| PostgreSQL | `EXPLAIN (FORMAT JSON)` | Estimated | Not collected |
| MySQL | `EXPLAIN FORMAT=JSON` | Estimated | Not collected |
| Oracle | `EXPLAIN PLAN` plus `DBMS_XPLAN.DISPLAY` | Estimated | Not collected |

The output retains native plan data in JSON where the engine returns structured output; Oracle's `DBMS_XPLAN` text is retained as returned. Plans and cost values are engine-specific. They should be interpreted in context rather than ranked across products.

## Reading the PostgreSQL example

The saved PostgreSQL report at [`plan-postgres-10000-seed-42.json`](results/plan-postgres-10000-seed-42.json) estimates a sequential scan without the index and a bitmap index scan followed by a bitmap heap scan with `idx_orders_status_date`. Both states estimate 2,329 qualifying rows. Estimated total cost falls from 261.66 to 214.75, but the corresponding measured benchmark did not show a faster median with the index in that run. The plan has no actual rows or actual time, so the estimate alone cannot explain the measured outcome.

The database later executes the query under different runtime conditions than the `EXPLAIN` request itself. Use plan structure to form a hypothesis, then compare equivalent query results and measured distributions. Do not treat lower optimizer cost as a measured latency improvement.

## Planned diagnostic work

Runtime plan capture is not implemented yet. A future iteration should safely add:

- PostgreSQL `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` with transaction rollback and clear side-effect constraints.
- MySQL `EXPLAIN ANALYZE` where supported, preserving its tree output and permission/version failures.
- Oracle `DBMS_XPLAN.DISPLAY_CURSOR` with `ALLSTATS LAST` when execution statistics are available, plus an estimated-plan fallback.
- Structured summaries for estimated and actual rows, scans, joins, buffer or I/O metrics, and timing, without dropping each engine's raw plan.
