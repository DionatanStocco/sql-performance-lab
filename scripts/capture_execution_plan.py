"""Capture native execution plans before and after the catalogued index change."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.benchmark import BenchmarkError, load_env, open_connection, validate_query, write_report  # noqa: E402
from scripts.load_data import read_manifest  # noqa: E402
from scripts.run_baselines import verify_dataset_loaded  # noqa: E402
from scripts.run_index_experiment import load_catalog, set_index_present  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def clean_query(sql: str) -> str:
    sql = validate_query(sql)
    return sql[:-1].rstrip() if sql.endswith(";") else sql


def explain_statement(database: str, sql: str, statement_id: str) -> str:
    if database == "postgres":
        return "EXPLAIN (FORMAT JSON) " + sql
    if database == "mysql":
        return "EXPLAIN FORMAT=JSON " + sql
    if database == "oracle":
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,29}", statement_id):
            raise ValueError("Oracle statement id must be a simple identifier of at most 30 characters.")
        return "EXPLAIN PLAN SET STATEMENT_ID = '%s' FOR %s" % (statement_id, sql)
    raise ValueError("Unsupported database: %s" % database)


def parse_mysql_plan(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def capture_plan(database: str, values: Dict[str, str], sql: str, statement_id: str) -> Dict[str, Any]:
    query = clean_query(sql)
    connection, server_version, driver_version = open_connection(database, values)
    cursor = connection.cursor()
    try:
        if database == "oracle":
            cursor.execute(explain_statement(database, query, statement_id))
            display_sql = (
                "SELECT PLAN_TABLE_OUTPUT FROM TABLE("
                "DBMS_XPLAN.DISPLAY(NULL, :1, 'BASIC +PREDICATE +COST'))"
            )
            cursor.execute(display_sql, (statement_id,))
            rows = cursor.fetchall()
            if not rows:
                raise BenchmarkError("Oracle returned no execution plan rows.")
            raw_plan: Any = [str(row[0]) for row in rows]
            plan_format = "DBMS_XPLAN.DISPLAY BASIC +PREDICATE +COST"
        elif database == "postgres":
            cursor.execute(explain_statement(database, query, statement_id))
            row = cursor.fetchone()
            if not row:
                raise BenchmarkError("PostgreSQL returned no execution plan.")
            raw_plan = row[0]
            plan_format = "EXPLAIN (FORMAT JSON)"
        elif database == "mysql":
            cursor.execute(explain_statement(database, query, statement_id))
            row = cursor.fetchone()
            if not row:
                raise BenchmarkError("MySQL returned no execution plan.")
            raw_plan = parse_mysql_plan(row[0])
            plan_format = "EXPLAIN FORMAT=JSON"
        else:
            raise ValueError("Unsupported database: %s" % database)

        return {
            "database_version": server_version,
            "driver_version": driver_version,
            "format": plan_format,
            "plan": raw_plan,
        }
    finally:
        # Oracle writes EXPLAIN PLAN output to PLAN_TABLE; roll it back after DISPLAY.
        connection.rollback()
        cursor.close()
        connection.close()


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if number < 1:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def main(argv: Optional[Sequence[str]] = None) -> int:
    catalog = load_catalog()
    parser = argparse.ArgumentParser(
        description="Capture native query plans with and without the catalogued index."
    )
    parser.add_argument("--database", choices=("postgres", "mysql", "oracle"), required=True)
    parser.add_argument("--experiment", choices=tuple(item["id"] for item in catalog), required=True)
    parser.add_argument("--data", type=Path, required=True, help="Loaded dataset directory used for report metadata.")
    args = parser.parse_args(argv)

    experiment = next(item for item in catalog if item["id"] == args.experiment)
    values: Dict[str, str] = {}
    original_index_state = False
    state_known = False
    plans: Dict[str, Any] = {}
    try:
        manifest = read_manifest(args.data.resolve())
        values = load_env()
        verify_dataset_loaded(args.database, values, manifest)
        # Make the state change explicit even when the index already has this state.
        from scripts.run_index_experiment import index_exists

        original_index_state = index_exists(args.database, values, experiment)
        state_known = True
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
        for state, present in (("without_index", False), ("with_index", True)):
            set_index_present(args.database, values, experiment, present)
            statement_id = "PLAN8_%s_%s" % (timestamp[-12:], "NOIDX" if not present else "IDX")
            plans[state] = {
                "index_present": present,
                "statement_id": statement_id if args.database == "oracle" else None,
                **capture_plan(args.database, values, experiment["sql"], statement_id),
            }
    except (BenchmarkError, OSError, ValueError, json.JSONDecodeError, KeyError) as error:
        print("Execution plan capture failed: %s" % error, file=sys.stderr)
        return 1
    finally:
        if state_known:
            try:
                set_index_present(args.database, values, experiment, original_index_state)
            except Exception as error:
                print("Failed to restore original index state: %s" % error, file=sys.stderr)
                return 1

    query = clean_query(experiment["sql"])
    report = {
        "report_version": 1,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "database": args.database,
        "experiment_id": experiment["id"],
        "experiment_title": experiment["title"],
        "problem": experiment["problem"],
        "hypothesis": experiment["hypothesis"],
        "query_sha256": hashlib.sha256(query.encode("utf-8")).hexdigest(),
        "dataset_size": int(manifest["requested_orders"]),
        "dataset_seed": int(manifest["seed"]),
        "index_name": experiment["index_name"],
        "index_columns": experiment["index_columns"],
        "original_index_state_restored": original_index_state,
        "capture_scope": "Estimated plan only; EXPLAIN does not execute the benchmark query.",
        "plans": plans,
        "limitations": [
            "Database plan formats and cost units are engine-specific and are not directly comparable.",
            "The optimizer can choose a different access path for different data, statistics, settings, or versions.",
            "Oracle EXPLAIN PLAN writes to PLAN_TABLE inside a transaction that this script rolls back after capture.",
        ],
    }
    output_dir = PROJECT_ROOT / "results" / "plans"
    filename = "%s-%s-%s-orders-%s.json" % (
        experiment["id"], args.database, timestamp, manifest["requested_orders"]
    )
    output_path = output_dir / filename
    try:
        write_report(report, output_path)
    except (OSError, ValueError) as error:
        print("Execution plan report failed: %s" % error, file=sys.stderr)
        return 1
    print("Execution plan report written to %s" % output_path.resolve())
    for state, plan in plans.items():
        print("%s: %s" % (state, plan["format"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
