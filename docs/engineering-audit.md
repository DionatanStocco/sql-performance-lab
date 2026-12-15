# Repository audit and follow-up plan

Audit performed against the published `v1.0.0` source on 2026-12-15. This is a post-release review; it does not change the published tag.

## Findings and work completed in this review

| Priority | Finding | Status |
| --- | --- | --- |
| P0 | README and changelog still said that the GitHub release had not been published. | Corrected. |
| P0 | Baseline report `started_at_utc` was generated after the measured runs, making the field misleading. | Corrected to record the timestamp before connection setup. |
| P1 | Common timing summaries omitted sample standard deviation. | Added to the engine and dashboard; `null` for one observation. |
| P1 | Real run reports existed only under ignored `results/`, so readers could not review evidence from the repository. | Curated selected reports into `docs/results/`; added derived JSON and CSV summaries and analysis. |
| P1 | Estimated plan output could be mistaken for actual execution statistics. | Documented the estimated-only scope and added a report-based analysis with the relevant limits. |
| P1 | README had no real dashboard screenshot or dedicated technical documentation index. | Added the running dashboard screenshot supplied during project development and linked technical guides and case studies. |
| P1 | Larger synthetic workload support was not validated during this review. | Deterministic dataset generation and row counts were verified at 100,000 and 1,000,000 orders in temporary directories; no database timing was performed. |
| P1 | Common benchmark runs could hold a worker indefinitely on a slow statement. | Added configurable per-statement limits to the common engine, baseline/API, index, and advanced SQL paths; custom Oracle bulk, concurrency, and plan paths remain separate. |

## Prioritized follow-up

| Priority | Work | Acceptance evidence |
| --- | --- | --- |
| P0 | Add timeout coverage to custom Oracle bulk, concurrency, and plan runners; bound Oracle connect setup. | Driver-specific integration tests for long operations and connection setup. |
| P0 | Keep the complete database integration suite green after future changes. | 56 Python tests passed locally, including PostgreSQL, MySQL, and Oracle integration tests. |
| P1 | Execute baseline and selected optimization workloads at 100,000 and 1,000,000 orders. | Committed JSON/CSV reports with equivalent results, database versions, warm-ups, full samples, and disclosed host/container limits. |
| P1 | Add actual-plan capture with safe, explicit execution semantics. | PostgreSQL `ANALYZE/BUFFERS`, supported MySQL `EXPLAIN ANALYZE`, Oracle cursor runtime statistics, plus tests and estimated-plan fallback. |
| P1 | Expand frontend tests from formatting helpers to critical API and dashboard workflows. | Tests for loading, submission, polling, failure, history filters, and report selection. |
| P2 | Record workload configuration and resource telemetry where the host exposes it. | Report schema that labels unavailable fields instead of guessing. |
| P2 | Improve reproducibility through independent repeated sessions and controlled scenario order. | A documented protocol with run-order metadata and distribution analysis across sessions. |

## Validation in the current environment

- Python suite: 56 tests passed, including PostgreSQL, MySQL, and Oracle schema integration tests.
- Dashboard unit tests passed (3 tests), and the production TypeScript/Vite build completed.
- Existing local reports confirm successful runs for the captured 10,000-order experiments documented in [`performance-results.md`](performance-results.md).
- Dataset generation and row counts were verified at 100,000 and 1,000,000 orders; no database measurements at those scales were made during this review.
- Manual read-only timeout checks interrupted slow PostgreSQL and MySQL statements; the Oracle call timeout interrupted a slow catalog query. Oracle's timeout applies per database round trip.
- There is no configured Python linter or static security scanner in this repository. The CI pipeline compiles Python and runs unit/integration tests; dashboard CI runs its tests and build.

This repository is a local portfolio lab, not a production benchmark service. Release readiness of the existing `v1.0.0` does not imply that every follow-up above is complete.
