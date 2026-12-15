# Case study: optimizer estimates and observed latency

## Query and plan observations

The catalogued query filters orders by status and a date threshold, then computes an aggregate. The PostgreSQL report estimates a sequential scan without `idx_orders_status_date` and a bitmap index scan plus bitmap heap scan with it. Both plans estimate 2,329 qualifying rows. The root estimated total cost changes from 261.66 to 214.75.

The plans are captured using `EXPLAIN (FORMAT JSON)`. They contain estimates, not actual row counts, buffer reads, or runtime. The paired index benchmark on the same dataset reported a 1.4830 ms median without the index and 1.9801 ms with it.

## Interpretation

The optimizer's estimated cost is a planning signal, not an elapsed-time measurement. The estimate may differ from reality because of statistics, cache state, storage and container behavior, and client-side timing overhead. Here the optimizer chose a different access path with lower estimated cost, while the measured index run had a slower median. The saved evidence cannot establish whether the discrepancy came from noise, data layout, cache behavior, or another cause because no `EXPLAIN ANALYZE` or buffer statistics were captured.

## Limitations and next step

Do not describe the current report as an actual plan. A useful follow-up is runtime instrumentation: PostgreSQL `EXPLAIN ANALYZE, BUFFERS`, MySQL `EXPLAIN ANALYZE` where available, and Oracle `DBMS_XPLAN.DISPLAY_CURSOR` with runtime statistics. Such capture must clearly separate its execution from the latency benchmark and preserve safe rollback behavior.

The raw estimated report is [`plan-postgres-10000-seed-42.json`](../results/plan-postgres-10000-seed-42.json). The index comparison is documented in the [index selection case study](index-selection.md).
