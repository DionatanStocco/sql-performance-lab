# Benchmark methodology

This document describes the measurement boundaries used by the current benchmark engine. It does not claim laboratory-grade control of the host or database caches.

## Common read benchmark

1. Validate that input contains one `SELECT` or read-only CTE statement.
2. Open one database connection and record connection setup separately.
3. For each warm-up and measured iteration, start a read-only transaction.
4. Start the client timer immediately before `execute`; fetch the complete result in batches of up to 1,000 rows; stop the timer after the fetch completes.
5. Roll back the read-only transaction outside the timed interval.
6. Record every measured latency and row count, then calculate min, max, arithmetic mean, sample standard deviation, median, nearest-rank P95/P99, and throughput.

The common benchmark path defaults to a 30-second statement timeout, configurable with `--timeout-ms`. PostgreSQL applies a transaction-local `statement_timeout`; MySQL uses the session `max_execution_time` for read-only `SELECT`; python-oracledb uses `Connection.call_timeout`, which limits each round trip rather than the full duration of a multi-fetch result. The timeout setup is outside the measured interval. Passing `0` disables the limit.

The report timestamp is recorded before connection setup. It does not define the timed interval. Percentiles use nearest rank: sort the samples, select the one-based sample at `ceil(p × n)`. Sample standard deviation uses the sample estimator (`n - 1`) and is `null` for a single observation.

## Comparison validity

- Advanced SQL experiments fetch both complete result sets before timing and compare normalized values and hashes.
- Index comparisons capture the results without and with the index and refuse to publish a comparison when values differ.
- Partitioning compares result hashes before timing; table creation and copying are reported separately and excluded from query latency.
- Oracle bulk processing compares the selected source order IDs before timing. Each trial writes synthetic audit rows and rolls the transaction back.
- The concurrency runner verifies each scenario's total committed increments and compares the same operation count.

## Sources of bias

- Warm-up and earlier iterations may populate database and operating-system caches. Cache state is uncontrolled.
- Container CPU and memory limits, server settings, background activity, and disk characteristics are not captured by the current CLI.
- The driver and client process are part of client-observed latency. Database execution time is not separately measured by the common engine.
- Index creation, partition setup, data copying, transaction setup, and rollback are outside the common query timer; Oracle bulk and concurrency use their own documented timing scopes.
- At 30 samples, P95 and especially P99 are descriptive tail samples, not stable estimates of production tail latency.
- A faster median may coexist with a higher mean or P95. Compare full distributions and repeat runs before drawing a conclusion.
- Results across database engines are not directly comparable unless versions, workload semantics, dataset, host resources, configuration, and cache conditions are aligned.

## Reporting standard deviation and confidence

Reports now include sample standard deviation for the common benchmark summary. It describes spread; it is not a confidence interval and does not correct for cache effects, correlated samples, or environment drift. Current reports do not estimate confidence intervals or automatically repeat independent benchmark sessions.

## Current omissions

Custom Oracle PL/SQL bulk, concurrency, and execution-plan runners do not yet share the common benchmark timeout path. Runtime plans and CPU, memory, I/O, and lock-wait telemetry are also not collected. The active follow-up plan is in [`engineering-audit.md`](engineering-audit.md).
