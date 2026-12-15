"""Compare an indexed and unindexed read-only query while restoring prior index state."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.benchmark import (  # noqa: E402
    BenchmarkError,
    begin_read_only,
    configure_statement_timeout,
    load_env,
    nonnegative_int,
    open_connection,
    run_benchmark,
    write_report,
)
from scripts.load_data import read_manifest  # noqa: E402
from scripts.run_baselines import verify_dataset_loaded  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = PROJECT_ROOT / "experiments" / "indexes.json"


def load_catalog() -> List[Dict[str, Any]]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if not isinstance(catalog, list) or not catalog:
        raise ValueError("Index experiment catalog must be a non-empty list.")
    seen = set()
    for item in catalog:
        if not isinstance(item, dict) or not all(
            item.get(key) for key in ("id", "title", "problem", "hypothesis", "table", "index_name", "sql")
        ) or not item.get("index_columns"):
            raise ValueError("Each index experiment needs its description, table, index, columns, and SQL.")
        if item["id"] in seen:
            raise ValueError("Duplicate index experiment id: %s" % item["id"])
        seen.add(item["id"])
        if not all(identifier.replace("_", "").isalnum() for identifier in (item["table"], item["index_name"], *item["index_columns"])):
            raise ValueError("Index experiment identifiers must be simple SQL identifiers.")
    return catalog


def index_exists(database: str, values: Dict[str, str], experiment: Dict[str, Any]) -> bool:
    connection, _server_version, _driver_version = open_connection(database, values)
    cursor = connection.cursor()
    try:
        index_name = experiment["index_name"]
        if database == "postgres":
            cursor.execute("SELECT COUNT(*) FROM pg_indexes WHERE schemaname = 'public' AND indexname = %s", (index_name,))
        elif database == "mysql":
            cursor.execute(
                "SELECT COUNT(*) FROM information_schema.statistics "
                "WHERE table_schema = DATABASE() AND table_name = %s AND index_name = %s",
                (experiment["table"], index_name),
            )
        else:
            cursor.execute("SELECT COUNT(*) FROM USER_INDEXES WHERE INDEX_NAME = :1", (index_name.upper(),))
        return int(cursor.fetchone()[0]) > 0
    finally:
        cursor.close()
        connection.close()


def index_ddl(database: str, experiment: Dict[str, Any], present: bool) -> str:
    table = experiment["table"]
    index_name = experiment["index_name"]
    if present:
        return "CREATE INDEX %s ON %s (%s)" % (
            index_name,
            table,
            ", ".join(experiment["index_columns"]),
        )
    elif database == "mysql":
        return "ALTER TABLE %s DROP INDEX %s" % (table, index_name)
    return "DROP INDEX %s" % index_name


def set_index_present(database: str, values: Dict[str, str], experiment: Dict[str, Any], present: bool) -> None:
    exists = index_exists(database, values, experiment)
    if exists == present:
        return

    connection, _server_version, _driver_version = open_connection(database, values)
    cursor = connection.cursor()
    try:
        cursor.execute(index_ddl(database, experiment, present))
        if database != "oracle":
            connection.commit()
    finally:
        cursor.close()
        connection.close()


def normalize_result(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, float):
        return format(Decimal(str(value)).quantize(Decimal("0.01")), "f")
    if isinstance(value, (tuple, list)):
        return [normalize_result(item) for item in value]
    return value


def fetch_result(
    database: str,
    values: Dict[str, str],
    sql: str,
    *,
    timeout_ms: Optional[int] = 30_000,
) -> Tuple[List[Any], str]:
    connection, _server_version, _driver_version = open_connection(database, values)
    cursor = None
    try:
        configure_statement_timeout(database, connection, timeout_ms)
        cursor = connection.cursor()
        begin_read_only(database, connection, cursor, timeout_ms)
        cursor.execute(sql)
        rows = [normalize_result(row) for row in cursor.fetchall()]
        serialized = json.dumps(rows, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        return rows, hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    finally:
        try:
            connection.rollback()
        finally:
            if cursor is not None:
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
        description="Measure an index experiment, validate equivalent results, and restore the original index state."
    )
    parser.add_argument("--database", choices=("postgres", "mysql", "oracle"), required=True)
    parser.add_argument("--experiment", choices=tuple(item["id"] for item in catalog), required=True)
    parser.add_argument("--data", type=Path, required=True, help="Loaded dataset directory used for report metadata.")
    parser.add_argument("--iterations", type=positive_int, default=30)
    parser.add_argument("--warmups", type=nonnegative_int, default=5)
    parser.add_argument("--timeout-ms", type=nonnegative_int, default=30_000,
                        help="Per-statement timeout in milliseconds (default: 30000; 0 disables).")
    parser.add_argument("--notes", help="Optional measurement conditions or limitations.")
    args = parser.parse_args(argv)

    experiment = next(item for item in catalog if item["id"] == args.experiment)
    values: Dict[str, str] = {}
    original_index_state = False
    state_known = False
    try:
        if args.warmups < 0:
            raise ValueError("warmups must be zero or greater.")
        manifest = read_manifest(args.data.resolve())
        values = load_env()
        verify_dataset_loaded(args.database, values, manifest)
        original_index_state = index_exists(args.database, values, experiment)
        state_known = True

        set_index_present(args.database, values, experiment, False)
        unindexed_rows, unindexed_hash = fetch_result(
            args.database, values, experiment["sql"], timeout_ms=args.timeout_ms
        )
        unindexed_report = run_benchmark(
            args.database,
            experiment["sql"],
            values,
            iterations=args.iterations,
            warmups=args.warmups,
            query_label=experiment["id"] + ":without-index",
            dataset_size=int(manifest["requested_orders"]),
            dataset_seed=int(manifest["seed"]),
            notes=args.notes,
            timeout_ms=args.timeout_ms,
        )

        set_index_present(args.database, values, experiment, True)
        indexed_rows, indexed_hash = fetch_result(
            args.database, values, experiment["sql"], timeout_ms=args.timeout_ms
        )
        if unindexed_hash != indexed_hash or unindexed_rows != indexed_rows:
            raise ValueError("Query results changed after creating the index; comparison report was not written.")
        indexed_report = run_benchmark(
            args.database,
            experiment["sql"],
            values,
            iterations=args.iterations,
            warmups=args.warmups,
            query_label=experiment["id"] + ":with-index",
            dataset_size=int(manifest["requested_orders"]),
            dataset_seed=int(manifest["seed"]),
            notes=args.notes,
            timeout_ms=args.timeout_ms,
        )
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        output_dir = PROJECT_ROOT / "results" / "indexes"
        common = "%s-%s-%s-orders-%s" % (
            experiment["id"], args.database, timestamp, manifest["requested_orders"]
        )
        unindexed_path = output_dir / (common + "-without-index.json")
        indexed_path = output_dir / (common + "-with-index.json")
        comparison_path = output_dir / (common + "-comparison.json")
        write_report(unindexed_report, unindexed_path)
        write_report(indexed_report, indexed_path)
        write_report(
            {
                "report_version": 1,
                "experiment_id": experiment["id"],
                "experiment_title": experiment["title"],
                "problem": experiment["problem"],
                "hypothesis": experiment["hypothesis"],
                "database": args.database,
                "dataset_size": int(manifest["requested_orders"]),
                "dataset_seed": int(manifest["seed"]),
                "index_name": experiment["index_name"],
                "index_columns": experiment["index_columns"],
                "result_equivalence": "Equivalent normalized result rows verified before timing the indexed query.",
                "result_row_count": len(indexed_rows),
                "result_sha256": indexed_hash,
                "without_index_report": unindexed_path.name,
                "with_index_report": indexed_path.name,
                "original_index_state_restored": original_index_state,
                "limitations": [
                    "Index creation and removal time is excluded from query timings.",
                    "The index affects one database at a time; other cache and container conditions are uncontrolled.",
                    "An optimizer may choose another available access path; inspect execution plans in the later plan-analysis phase.",
                ],
            },
            comparison_path,
        )
    except (BenchmarkError, OSError, ValueError, json.JSONDecodeError, KeyError) as error:
        print("Index experiment failed: %s" % error, file=sys.stderr)
        return 1
    finally:
        if state_known:
            try:
                set_index_present(args.database, values, experiment, original_index_state)
            except Exception as error:
                print("Failed to restore original index state: %s" % error, file=sys.stderr)
                return 1

    print("Index comparison report written to %s" % comparison_path)
    print("Without index: %s" % json.dumps(unindexed_report["summary"], sort_keys=True))
    print("With index: %s" % json.dumps(indexed_report["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
