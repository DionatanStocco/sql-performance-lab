# Performance results

This archive contains reports from completed local runs on the deterministic 10,000-order dataset (`seed=42`). It is a record of observations, not a cross-engine benchmark ranking. The database versions, host metadata, measurement settings, individual runs, and result checks are retained in the linked raw reports.

## Oracle bulk processing

| Variant | Median | Mean | Sample standard deviation | P95 | P99 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Row-by-row | 70.2285 ms | 113.3430 ms | 68.2536 ms | 241.6850 ms | 266.7005 ms |
| Bulk collect / FORALL | 10.7885 ms | 21.3772 ms | 32.9606 ms | 117.9063 ms | 120.7717 ms |

Thirty iterations were measured after five warm-ups. The same 4,006 order IDs were validated before measurement. The candidate's median was 6.51 times lower in this run; the wide spreads and high tail values make it important to report more than the median. See the [case study](case-studies/oracle-bulk.md) and [raw report](results/oracle-bulk-10000-seed-42.json).

## Index experiment

| Database | No index median | Index median | No index P95 | Index P95 |
| --- | ---: | ---: | ---: | ---: |
| PostgreSQL 17.12 | 1.4830 ms | 1.9801 ms | 1.9879 ms | 2.6187 ms |
| MySQL 8.4.8 | 3.0812 ms | 4.1372 ms | 3.6705 ms | 4.5177 ms |
| Oracle Database Free 23.26.4 | 1.0230 ms | 0.9980 ms | 1.2596 ms | 1.1826 ms |

Each run used 30 measured iterations and 5 warm-ups. Result rows were compared before measurement. The runs show that this index did not improve every engine's measured median at this data scale. Read the [index case study](case-studies/index-selection.md), the [execution-plan analysis](case-studies/execution-plans.md), and the per-engine raw report pairs under [`results/`](results/).

## Additional completed experiments

- The PostgreSQL `JOIN DISTINCT` versus `EXISTS` run returned equivalent 1,990 result rows. Median latency was 3.0756 ms for the baseline and 2.9687 ms for the candidate, but the candidate's P95 was higher (4.8754 ms vs. 3.6572 ms). The result does not support a broad claim that `EXISTS` is faster. See [`semijoin-postgres-10000-seed-42.json`](results/semijoin-postgres-10000-seed-42.json).
- The PostgreSQL heap versus quarterly partition run returned five equivalent aggregate rows. Median latency was 1.9821 ms on the heap and 1.6685 ms on the partitioned copy, with setup and copy time excluded. See [`partition-postgres-10000-seed-42.json`](results/partition-postgres-10000-seed-42.json).
- The PostgreSQL counter-contention run completed 1,200 operations per scenario with four workers and 100 operations each per round. Shared-row throughput was 734.6342 committed operations/sec; striped-row throughput was 1,513.6427 operations/sec. The run measures client-observed update-and-commit latency and does not capture server-side lock wait time. See [`concurrency-postgres-4-workers-100-operations.json`](results/concurrency-postgres-4-workers-100-operations.json).

## Artifacts and derivation

- [`performance-summary.json`](results/performance-summary.json) and [`performance-summary.csv`](results/performance-summary.csv) provide a machine-readable summary of the Oracle bulk and index measurements.
- The summary's standard deviation is calculated from each saved iteration using the sample estimator (`n - 1`). The original per-run summaries and timing arrays remain unchanged in the individual reports.
- The captured environment was Windows 11, AMD64, 12 logical CPUs, Python 3.13.5. Database container limits were not captured. Cache state and background activity were uncontrolled.
- All archived datasets contained 10,000 orders. The 100,000- and 1,000,000-order scales were not measured against a database for this archive.
- During this review, the deterministic generator also created and validated 100,000- and 1,000,000-order datasets in temporary directories. The generated data was discarded after validation; no database performance result is claimed for those scales.
- The raw plan report is an estimated plan; it does not include actual row counts, buffers, or runtime statistics.

To reproduce, follow [the benchmark methodology](benchmark-methodology.md) and use the README commands with the same database image versions, dataset seed, warm-ups, and iteration count. Local results can differ.
