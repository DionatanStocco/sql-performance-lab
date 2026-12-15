"""Run repeated, read-only SQL measurements against the local Compose databases."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FETCH_BATCH_SIZE = 1000


class BenchmarkError(Exception):
    """A user-facing benchmark configuration, connection, or query error."""


def load_env() -> Dict[str, str]:
    env_path = PROJECT_ROOT / ".env"
    if not env_path.is_file():
        raise BenchmarkError("Missing .env. Copy .env.example to .env and set local passwords first.")

    values: Dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key.strip()] = value
    return values


def required(values: Dict[str, str], key: str) -> str:
    value = values.get(key, "").strip()
    if not value:
        raise BenchmarkError("Set %s in .env before running the benchmark." % key)
    return value


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def nonnegative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return parsed


def validate_query(sql: str) -> str:
    if not sql or not sql.strip():
        raise BenchmarkError("The SQL query is empty.")

    without_comments = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    without_comments = re.sub(r"--[^\r\n]*", " ", without_comments).strip()
    normalized = without_comments[:-1].rstrip() if without_comments.endswith(";") else without_comments
    if ";" in normalized:
        raise BenchmarkError("Provide one SQL statement per benchmark run.")
    if not re.match(r"^(SELECT|WITH)\b", normalized, flags=re.IGNORECASE):
        raise BenchmarkError("Only SELECT statements and read-only CTE queries are supported.")
    return sql.strip()


def open_connection(database: str, values: Dict[str, str]) -> Tuple[Any, str, str]:
    """Return (connection, server_version, driver_version) for one database."""
    try:
        if database == "postgres":
            import psycopg

            connection = psycopg.connect(
                host="127.0.0.1",
                port=int(values.get("POSTGRES_PORT", "5432")),
                dbname=values.get("POSTGRES_DB", "sql_lab"),
                user=values.get("POSTGRES_USER", "sql_lab"),
                password=required(values, "POSTGRES_PASSWORD"),
                connect_timeout=5,
                autocommit=True,
            )
            raw_server_version = connection.info.server_version
            if raw_server_version >= 100_000:
                server_version = "%d.%d" % (
                    raw_server_version // 10_000,
                    raw_server_version % 10_000,
                )
            else:
                server_version = "%d.%d.%d" % (
                    raw_server_version // 10_000,
                    (raw_server_version // 100) % 100,
                    raw_server_version % 100,
                )
            return connection, server_version, psycopg.__version__

        if database == "mysql":
            import mysql.connector

            connection = mysql.connector.connect(
                host="127.0.0.1",
                port=int(values.get("MYSQL_PORT", "3307")),
                database=values.get("MYSQL_DATABASE", "sql_lab"),
                user=values.get("MYSQL_USER", "sql_lab"),
                password=required(values, "MYSQL_PASSWORD"),
                connection_timeout=5,
                autocommit=True,
            )
            return connection, connection.server_info, mysql.connector.__version__

        if database == "oracle":
            import oracledb

            connection = oracledb.connect(
                user=required(values, "ORACLE_APP_USER"),
                password=required(values, "ORACLE_APP_PASSWORD"),
                dsn="127.0.0.1:%s/FREEPDB1" % values.get("ORACLE_PORT", "1521"),
            )
            return connection, connection.version, oracledb.__version__
    except ImportError as error:
        raise BenchmarkError(
            "Missing database driver. Install the pinned packages with: python -m pip install -r requirements.txt"
        ) from error
    except Exception as error:
        raise BenchmarkError("Could not connect to %s: %s: %s" % (
            database,
            type(error).__name__,
            error,
        )) from error

    raise BenchmarkError("Unsupported database: %s" % database)


def configure_statement_timeout(database: str, connection: Any, timeout_ms: Optional[int]) -> None:
    if timeout_ms is None:
        return
    if timeout_ms < 0:
        raise BenchmarkError("timeout_ms must be zero or greater.")
    if database == "mysql":
        cursor = connection.cursor()
        try:
            cursor.execute("SET SESSION max_execution_time = %d" % timeout_ms)
        finally:
            cursor.close()
    elif database == "oracle":
        connection.call_timeout = timeout_ms


def begin_read_only(
    database: str,
    connection: Any,
    cursor: Any,
    timeout_ms: Optional[int] = None,
) -> None:
    if database == "postgres":
        cursor.execute("BEGIN READ ONLY")
        if timeout_ms is not None:
            cursor.execute("SET LOCAL statement_timeout = %d" % timeout_ms)
    elif database == "mysql":
        connection.start_transaction(readonly=True)
    else:
        cursor.execute("SET TRANSACTION READ ONLY")


def execute_once(
    database: str,
    connection: Any,
    sql: str,
    *,
    timeout_ms: Optional[int] = None,
) -> Tuple[float, int]:
    cursor = connection.cursor()
    try:
        begin_read_only(database, connection, cursor, timeout_ms)
        started = time.perf_counter_ns()
        cursor.execute(sql)
        rows_returned = 0
        if cursor.description is not None:
            while True:
                batch = cursor.fetchmany(FETCH_BATCH_SIZE)
                if not batch:
                    break
                rows_returned += len(batch)
        elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
        return elapsed_ms, rows_returned
    finally:
        try:
            connection.rollback()
        finally:
            cursor.close()


def nearest_rank_percentile(samples_ms: Sequence[float], percentile: float) -> float:
    if not samples_ms:
        raise ValueError("At least one timing sample is required.")
    if percentile <= 0 or percentile > 100:
        raise ValueError("percentile must be greater than 0 and at most 100.")
    sorted_samples = sorted(samples_ms)
    rank = math.ceil(percentile / 100 * len(sorted_samples))
    return sorted_samples[rank - 1]


def summarize(samples_ms: Sequence[float], rows_returned: Sequence[int]) -> Dict[str, Any]:
    if not samples_ms or len(samples_ms) != len(rows_returned):
        raise ValueError("Timing and row-count samples must be non-empty and have the same length.")
    total_seconds = sum(samples_ms) / 1000
    total_rows = sum(rows_returned)
    return {
        "measured_iterations": len(samples_ms),
        "min_ms": round(min(samples_ms), 4),
        "max_ms": round(max(samples_ms), 4),
        "mean_ms": round(statistics.mean(samples_ms), 4),
        "standard_deviation_ms": round(statistics.stdev(samples_ms), 4) if len(samples_ms) > 1 else None,
        "median_ms": round(statistics.median(samples_ms), 4),
        "p95_ms": round(nearest_rank_percentile(samples_ms, 95), 4),
        "p99_ms": round(nearest_rank_percentile(samples_ms, 99), 4),
        "executions_per_second": round(len(samples_ms) / total_seconds, 4) if total_seconds else None,
        "total_rows_returned": total_rows,
        "rows_returned_per_second": round(total_rows / total_seconds, 4) if total_seconds else None,
    }


def run_benchmark(
    database: str,
    sql: str,
    values: Dict[str, str],
    *,
    iterations: int = 30,
    warmups: int = 5,
    query_label: Optional[str] = None,
    dataset_size: Optional[int] = None,
    dataset_seed: Optional[int] = None,
    notes: Optional[str] = None,
    timeout_ms: Optional[int] = 30_000,
) -> Dict[str, Any]:
    if iterations < 1:
        raise BenchmarkError("iterations must be greater than zero.")
    if warmups < 0:
        raise BenchmarkError("warmups must be zero or greater.")
    if timeout_ms is not None and timeout_ms < 0:
        raise BenchmarkError("timeout_ms must be zero or greater.")
    sql = validate_query(sql)

    started_at_utc = datetime.now(timezone.utc).isoformat()
    connection_started = time.perf_counter_ns()
    connection, server_version, driver_version = open_connection(database, values)
    try:
        configure_statement_timeout(database, connection, timeout_ms)
        connection_setup_ms = (time.perf_counter_ns() - connection_started) / 1_000_000
        for _ in range(warmups):
            execute_once(database, connection, sql, timeout_ms=timeout_ms)

        measured_runs: List[Dict[str, Any]] = []
        for _ in range(iterations):
            elapsed_ms, row_count = execute_once(database, connection, sql, timeout_ms=timeout_ms)
            measured_runs.append({"elapsed_ms": round(elapsed_ms, 4), "rows_returned": row_count})
    except BenchmarkError:
        raise
    except Exception as error:
        raise BenchmarkError("%s query failed: %s: %s" % (
            database,
            type(error).__name__,
            error,
        )) from error
    finally:
        connection.close()

    samples_ms = [run["elapsed_ms"] for run in measured_runs]
    rows_returned = [run["rows_returned"] for run in measured_runs]
    report: Dict[str, Any] = {
        "report_version": 1,
        "started_at_utc": started_at_utc,
        "database": database,
        "database_version": server_version,
        "driver_version": driver_version,
        "python_version": platform.python_version(),
        "query_label": query_label,
        "query_sha256": hashlib.sha256(sql.encode("utf-8")).hexdigest(),
        "connection_setup_ms": round(connection_setup_ms, 4),
        "warmup_iterations": warmups,
        "statement_timeout_ms": timeout_ms,
        "statement_timeout_scope": (
            None if timeout_ms in (None, 0) else {
                "postgres": "Server-side statement timeout within each read-only transaction.",
                "mysql": "Server max_execution_time for each read-only SELECT.",
                "oracle": "python-oracledb call timeout per database round trip.",
            }[database]
        ),
        "cache_condition": "Uncontrolled; warm-up runs may affect database caches.",
        "sample_size_note": (
            None
            if iterations >= 30
            else "Fewer than 30 measured runs; percentile estimates are descriptive only."
        ),
        "dataset_size": dataset_size,
        "dataset_seed": dataset_seed,
        "notes": notes,
        "environment": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "logical_cpu_count": os.cpu_count(),
            "container_limits": "Not captured by this CLI.",
        },
        "timing_scope": "Client elapsed time for execute and fetch; connection setup, transaction setup, and rollback are excluded.",
        "percentile_method": "nearest rank: sorted sample at ceil(p * n), one-based indexing.",
        "runs": measured_runs,
    }
    report["summary"] = summarize(samples_ms, rows_returned)
    return report


def write_report(report: Dict[str, Any], output_path: Path) -> None:
    output_path = output_path.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Measure repeated read-only SQL queries against a local database.")
    parser.add_argument("--database", choices=("postgres", "mysql", "oracle"), required=True)
    query_group = parser.add_mutually_exclusive_group(required=True)
    query_group.add_argument("--sql", help="One SELECT or read-only CTE statement.")
    query_group.add_argument("--query-file", type=Path, help="UTF-8 file containing one SELECT or read-only CTE.")
    parser.add_argument("--iterations", type=positive_int, default=30, help="Measured runs (default: 30).")
    parser.add_argument("--warmups", type=nonnegative_int, default=5, help="Unmeasured warm-up runs (default: 5).")
    parser.add_argument("--dataset-size", type=positive_int, help="Optional dataset size to include in the report.")
    parser.add_argument("--dataset-seed", type=int, help="Optional dataset seed to include in the report.")
    parser.add_argument("--notes", help="Optional note about configuration or cache conditions.")
    parser.add_argument("--timeout-ms", type=nonnegative_int, default=30_000,
                        help="Per-statement timeout in milliseconds (default: 30000; 0 disables).")
    parser.add_argument("--output", type=Path, help="Write JSON report to a new file; existing files are not overwritten.")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.query_file:
            sql = args.query_file.read_text(encoding="utf-8-sig")
            query_label = args.query_file.name
        else:
            sql = args.sql
            query_label = "inline SQL"
        report = run_benchmark(
            args.database,
            sql,
            load_env(),
            iterations=args.iterations,
            warmups=args.warmups,
            query_label=query_label,
            dataset_size=args.dataset_size,
            dataset_seed=args.dataset_seed,
            notes=args.notes,
            timeout_ms=args.timeout_ms,
        )
        rendered = json.dumps(report, indent=2, sort_keys=True)
        if args.output:
            write_report(report, args.output)
            print("Benchmark report written to %s" % args.output.resolve())
            print(json.dumps(report["summary"], indent=2, sort_keys=True))
        else:
            print(rendered)
    except (BenchmarkError, OSError, ValueError) as error:
        print("Benchmark failed: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
