"""SQLite persistence for completed benchmark reports."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from scripts.benchmark import PROJECT_ROOT


class HistoryStore:
    """Store completed reports locally; each operation opens its own SQLite connection."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = (path or PROJECT_ROOT / "results" / "benchmark_history.sqlite3").resolve()

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.path), timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _session(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        with self._session() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                "CREATE TABLE IF NOT EXISTS benchmark_runs ("
                "run_id TEXT PRIMARY KEY, "
                "experiment_id TEXT NOT NULL, "
                "database_name TEXT NOT NULL CHECK (database_name IN ('postgres', 'mysql', 'oracle')), "
                "database_version TEXT NOT NULL, "
                "started_at_utc TEXT NOT NULL, "
                "completed_at_utc TEXT NOT NULL, "
                "dataset_size INTEGER, "
                "dataset_seed INTEGER, "
                "summary_json TEXT NOT NULL, "
                "report_json TEXT NOT NULL"
                ")"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_benchmark_runs_completed "
                "ON benchmark_runs (completed_at_utc DESC, run_id)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_benchmark_runs_experiment_database "
                "ON benchmark_runs (experiment_id, database_name, completed_at_utc DESC)"
            )

    def save(self, report: Dict[str, Any]) -> str:
        required = ("experiment_id", "database", "database_version", "started_at_utc", "summary")
        if not all(key in report for key in required):
            raise ValueError("Completed benchmark report is missing required history fields.")
        if not isinstance(report["summary"], dict):
            raise ValueError("Completed benchmark summary must be a JSON object.")
        run_id = uuid.uuid4().hex
        completed_at = datetime.now(timezone.utc).isoformat()
        summary_json = json.dumps(report["summary"], ensure_ascii=False, separators=(",", ":"))
        report_json = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
        with self._session() as connection:
            connection.execute(
                "INSERT INTO benchmark_runs (run_id, experiment_id, database_name, database_version, "
                "started_at_utc, completed_at_utc, dataset_size, dataset_seed, summary_json, report_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    report["experiment_id"],
                    report["database"],
                    report["database_version"],
                    report["started_at_utc"],
                    completed_at,
                    report.get("dataset_size"),
                    report.get("dataset_seed"),
                    summary_json,
                    report_json,
                ),
            )
        return run_id

    def list_runs(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        database: Optional[str] = None,
        experiment_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if not 1 <= limit <= 100 or offset < 0:
            raise ValueError("limit must be between 1 and 100 and offset must be nonnegative.")
        clauses = []
        parameters: List[Any] = []
        if database is not None:
            clauses.append("database_name = ?")
            parameters.append(database)
        if experiment_id is not None:
            clauses.append("experiment_id = ?")
            parameters.append(experiment_id)
        where_sql = " WHERE " + " AND ".join(clauses) if clauses else ""
        sql = (
            "SELECT run_id, experiment_id, database_name, database_version, started_at_utc, "
            "completed_at_utc, dataset_size, dataset_seed, summary_json "
            "FROM benchmark_runs%s ORDER BY completed_at_utc DESC, run_id DESC LIMIT ? OFFSET ?"
        ) % where_sql
        parameters.extend((limit, offset))
        with self._session() as connection:
            rows = connection.execute(sql, parameters).fetchall()
        return [
            {
                "id": row["run_id"],
                "experiment_id": row["experiment_id"],
                "database": row["database_name"],
                "database_version": row["database_version"],
                "started_at_utc": row["started_at_utc"],
                "completed_at_utc": row["completed_at_utc"],
                "dataset_size": row["dataset_size"],
                "dataset_seed": row["dataset_seed"],
                "summary": json.loads(row["summary_json"]),
            }
            for row in rows
        ]

    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        with self._session() as connection:
            row = connection.execute(
                "SELECT report_json FROM benchmark_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        return json.loads(row["report_json"]) if row else None
