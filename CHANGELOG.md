# Changelog

Notable project changes are recorded here. Version `1.0.0` was published on 2026-12-15; unreleased changes are listed separately below.

## Unreleased

### Changed

- Corrected the README and changelog to reflect the published `v1.0.0` release.
- Added committed reports and case studies for locally executed experiments.
- Added sample standard deviation to baseline timing summaries and dashboard details.
- Corrected benchmark report timestamps to record the start of measurement setup.
- Added configurable query timeouts to the common benchmark, baseline API, index, and advanced SQL paths.
- Added timestamp and standard deviation regression tests, plus documented benchmark artifacts.

## [1.0.0] - 2026-12-15

### Added

- Docker Compose environments for PostgreSQL, MySQL, and Oracle Database Free, with versioned schema migrations.
- Deterministic synthetic e-commerce datasets with a manifest containing row counts and SHA-256 hashes.
- Catalogued benchmark experiments for baseline queries, indexes, estimated plans, alternative SQL formulations, Oracle bulk processing, range partitioning, and concurrent row updates.
- JSON benchmark reports and cross-database comparison exports in JSON, CSV, and Markdown.
- A local FastAPI service for catalogued baseline jobs, with completed run history persisted in SQLite.
- A React and TypeScript dashboard for submitting baseline jobs and browsing actual benchmark reports.
- GitHub Actions checks for Python tests, the three database integrations, and the dashboard test/build steps.

### Documentation

- Documented benchmark timing scope, cache caveats, setup instructions, experiment limitations, and local development workflows.
