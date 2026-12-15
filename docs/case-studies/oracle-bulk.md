# Case study: Oracle bulk DML

## Problem and hypothesis

The `fulfilled-order-audit-insert` workload writes one audit row for each fulfilled order. The baseline issues row-by-row DML from PL/SQL; the candidate uses bounded `BULK COLLECT` and `FORALL` batches of 500. Batching reduces PL/SQL-to-SQL context switching, but the benefit depends on row count, batch size, and database conditions.

## Validation and environment

The committed report uses the generated `orders-10000-seed-42` dataset and 30 measured iterations after 5 warm-ups. It verified the same 4,006 source order IDs before timing. Each trial's synthetic writes were rolled back. The report records the database and driver versions, Python version, host platform, and query-level timing scope.

## Measurements

| Metric | Row-by-row | Bulk candidate |
| --- | ---: | ---: |
| Median | 70.2285 ms | 10.7885 ms |
| Mean | 113.3430 ms | 21.3772 ms |
| P95 | 241.6850 ms | 117.9063 ms |
| Minimum | 47.8783 ms | 8.5580 ms |
| Maximum | 266.7005 ms | 120.7717 ms |
| Rows verified per iteration | 4,006 | 4,006 |

The candidate's median was about 6.51 times lower in this run (84.6% reduction). Its mean was also lower, while both distributions contained high-latency samples. The measured scope includes the PL/SQL call and output-bind retrieval; connection setup and rollback are excluded.

## Interpretation and trade-offs

This run supports the hypothesis for this dataset and implementation, not a universal rule. Bulk processing requires a bounded batch size and memory; error handling may differ from individual DML; and real workloads can include triggers, constraints, logging, network latency, and commit policy that this isolated experiment does not model. Do not run it concurrently with other writers to `audit_logs` because the experiment allocates event identifiers from that table's current maximum.

## Reproducibility

The full run-level report is [`oracle-bulk-10000-seed-42.json`](../results/oracle-bulk-10000-seed-42.json). Rerun with `scripts/run_oracle_bulk_experiment.py` as documented in the README. The report is a local observation from one host with uncontrolled caches and container limits not captured.
