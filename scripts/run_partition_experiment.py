"""Compare a date-range query on a heap table and a range-partitioned copy."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.benchmark import BenchmarkError, load_env, open_connection, run_benchmark, write_report  # noqa: E402
from scripts.load_data import read_manifest  # noqa: E402
from scripts.run_baselines import verify_dataset_loaded  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = PROJECT_ROOT / "experiments" / "partitioning.json"
COLUMNS = "order_id, customer_id, order_status, ordered_at, total_amount, currency"


def load_catalog() -> List[Dict[str, Any]]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if not isinstance(catalog, list) or not catalog:
        raise ValueError("Partitioning experiment catalog must be a non-empty list.")
    ids = set()
    for item in catalog:
        if not isinstance(item, dict) or not all(item.get(key) for key in ("id", "title", "partition_column", "query_start", "query_end")):
            raise ValueError("Each partitioning experiment needs an id, title, column, and date bounds.")
        if item["id"] in ids or item["partition_column"] != "ordered_at":
            raise ValueError("Partitioning experiment ids must be unique and use the supported ordered_at column.")
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", item["id"]):
            raise ValueError("Partitioning experiment ids must be simple identifiers.")
        if not item.get("partition_bounds") or sorted(item["partition_bounds"]) != item["partition_bounds"]:
            raise ValueError("Partition bounds must be a non-empty ascending list.")
        ids.add(item["id"])
    return catalog


def make_names() -> Tuple[str, str]:
    suffix = uuid.uuid4().hex[:12]
    return "lab_orders_heap_" + suffix, "lab_orders_part_" + suffix


def create_partitioned_sql(database: str, name: str, bounds: Sequence[str]) -> List[str]:
    if database == "postgres":
        parent = "CREATE TABLE %s (order_id BIGINT, customer_id BIGINT, order_status VARCHAR(20), ordered_at TIMESTAMP, total_amount DECIMAL(14,2), currency CHAR(3)) PARTITION BY RANGE (ordered_at)" % name
        children = [
            "CREATE TABLE %s_p%d PARTITION OF %s FOR VALUES FROM (%s) TO (%s)" %
            (name, i, name, "MINVALUE" if i == 0 else "TIMESTAMP '%s 00:00:00'" % bounds[i - 1], "TIMESTAMP '%s 00:00:00'" % bound)
            for i, bound in enumerate(bounds)
        ]
        children.append("CREATE TABLE %s_pmax PARTITION OF %s FOR VALUES FROM (TIMESTAMP '%s 00:00:00') TO (MAXVALUE)" % (name, name, bounds[-1]))
        return [parent] + children
    if database == "mysql":
        return ["CREATE TABLE %s (order_id BIGINT, customer_id BIGINT, order_status VARCHAR(20), ordered_at DATETIME, total_amount DECIMAL(14,2), currency CHAR(3)) ENGINE=InnoDB PARTITION BY RANGE COLUMNS (ordered_at) (%s)" % (
            name,
            ", ".join("PARTITION p%d VALUES LESS THAN ('%s 00:00:00')" % (i, bound) for i, bound in enumerate(bounds)) + ", PARTITION pmax VALUES LESS THAN (MAXVALUE)",
        )]
    parent = "CREATE TABLE %s (order_id NUMBER(19), customer_id NUMBER(19), order_status VARCHAR2(20), ordered_at TIMESTAMP(6), total_amount NUMBER(14,2), currency CHAR(3)) PARTITION BY RANGE (ordered_at) (%s)" % (
        name,
        ", ".join("PARTITION p%d VALUES LESS THAN (TIMESTAMP '%s 00:00:00')" % (i, bound) for i, bound in enumerate(bounds)) + ", PARTITION pmax VALUES LESS THAN (MAXVALUE)",
    )
    return [parent]


def query_for(table: str, experiment: Dict[str, Any]) -> str:
    if not re.fullmatch(r"lab_orders_(?:heap|part)_[a-f0-9]{12}", table):
        raise ValueError("Refusing to query a table outside the runner's temporary namespace.")
    return (
        "SELECT order_status, COUNT(*) AS order_count, SUM(total_amount) AS total_amount "
        "FROM %s WHERE ordered_at >= TIMESTAMP '%s' AND ordered_at < TIMESTAMP '%s' "
        "GROUP BY order_status ORDER BY order_status"
    ) % (table, experiment["query_start"], experiment["query_end"])


def normalized(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, (tuple, list)):
        return [normalized(item) for item in value]
    return value


def fetch_rows(database: str, values: Dict[str, str], sql: str) -> List[Any]:
    connection, _server_version, _driver_version = open_connection(database, values)
    cursor = connection.cursor()
    try:
        cursor.execute(sql)
        return [normalized(row) for row in cursor.fetchall()]
    finally:
        connection.rollback()
        cursor.close()
        connection.close()


def drop_table(database: str, values: Dict[str, str], name: str) -> None:
    connection, _server_version, _driver_version = open_connection(database, values)
    cursor = connection.cursor()
    try:
        if database == "postgres":
            cursor.execute("SELECT COUNT(*) FROM pg_tables WHERE schemaname = current_schema() AND tablename = %s", (name,))
        elif database == "mysql":
            cursor.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = %s", (name,))
        else:
            cursor.execute("SELECT COUNT(*) FROM USER_TABLES WHERE TABLE_NAME = :1", (name.upper(),))
        if int(cursor.fetchone()[0]) == 0:
            return
        cursor.execute("DROP TABLE %s" % name)
        if database != "oracle":
            connection.commit()
    finally:
        cursor.close()
        connection.close()


def positive_int(value: str) -> int:
    try:
        result = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if result < 1:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return result


def run(database: str, values: Dict[str, str], experiment: Dict[str, Any], manifest: Dict[str, Any], iterations: int, warmups: int, notes: Optional[str]) -> Dict[str, Any]:
    heap, part = make_names()
    created: List[str] = []
    connection, server_version, driver_version = open_connection(database, values)
    cursor = connection.cursor()
    setup_started = time.perf_counter_ns()
    try:
        cursor.execute("CREATE TABLE %s AS SELECT %s FROM orders WHERE 1=0" % (heap, COLUMNS))
        created.append(heap)
        if database != "oracle":
            connection.commit()
        created.append(part)
        for statement in create_partitioned_sql(database, part, experiment["partition_bounds"]):
            cursor.execute(statement)
        if database != "oracle":
            connection.commit()
        for name in (heap, part):
            cursor.execute("INSERT INTO %s (%s) SELECT %s FROM orders" % (name, COLUMNS, COLUMNS))
            connection.commit()
        setup_ms = round((time.perf_counter_ns() - setup_started) / 1_000_000, 4)
        if database == "oracle":
            # Oracle may choose a read-consistent SCN just before a freshly created table's DDL SCN.
            time.sleep(1)
    except Exception:
        connection.rollback()
        for name in reversed(created):
            try:
                drop_table(database, values, name)
            except Exception:
                pass
        raise
    finally:
        cursor.close()
        connection.close()

    baseline_sql, partitioned_sql = query_for(heap, experiment), query_for(part, experiment)
    try:
        baseline_rows = fetch_rows(database, values, baseline_sql)
        partitioned_rows = fetch_rows(database, values, partitioned_sql)
        baseline_json = json.dumps(baseline_rows, ensure_ascii=False, separators=(",", ":"), default=str)
        partitioned_json = json.dumps(partitioned_rows, ensure_ascii=False, separators=(",", ":"), default=str)
        baseline_hash = hashlib.sha256(baseline_json.encode("utf-8")).hexdigest()
        partitioned_hash = hashlib.sha256(partitioned_json.encode("utf-8")).hexdigest()
        if baseline_rows != partitioned_rows or baseline_hash != partitioned_hash:
            raise ValueError("Heap and partitioned copies produced different results; no report was written.")
        metadata = dict(dataset_size=int(manifest["requested_orders"]), dataset_seed=int(manifest["seed"]), notes=notes)
        baseline = run_benchmark(database, baseline_sql, values, iterations=iterations, warmups=warmups, query_label=experiment["id"] + ":heap", **metadata)
        partitioned = run_benchmark(database, partitioned_sql, values, iterations=iterations, warmups=warmups, query_label=experiment["id"] + ":range-partitioned", **metadata)
        return {
            "database_version": server_version,
            "driver_version": driver_version,
            "setup_ms_excluded_from_query_timing": setup_ms,
            "partition_column": experiment["partition_column"],
            "partition_bounds": experiment["partition_bounds"],
            "query_interval": {"start_inclusive": experiment["query_start"], "end_exclusive": experiment["query_end"]},
            "result_equivalence": {"verified_before_timing": True, "row_count": len(baseline_rows), "sha256": baseline_hash},
            "baseline": baseline,
            "partitioned": partitioned,
        }
    finally:
        failures = []
        for name in reversed(created):
            try:
                drop_table(database, values, name)
            except Exception as error:
                failures.append("%s: %s" % (name, error))
        if failures:
            raise BenchmarkError("Could not clean up temporary tables: " + "; ".join(failures))


def main(argv: Optional[Sequence[str]] = None) -> int:
    catalog = load_catalog()
    parser = argparse.ArgumentParser(description="Compare a date-range query on an unpartitioned copy and a range-partitioned copy of orders.")
    parser.add_argument("--database", choices=("postgres", "mysql", "oracle"), required=True)
    parser.add_argument("--experiment", choices=tuple(item["id"] for item in catalog), required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--iterations", type=positive_int, default=30)
    parser.add_argument("--warmups", type=int, default=5)
    parser.add_argument("--notes")
    args = parser.parse_args(argv)
    try:
        if args.warmups < 0:
            raise ValueError("warmups must be zero or greater.")
        manifest = read_manifest(args.data.resolve())
        values = load_env()
        verify_dataset_loaded(args.database, values, manifest)
        experiment = next(item for item in catalog if item["id"] == args.experiment)
        results = run(args.database, values, experiment, manifest, args.iterations, args.warmups, args.notes)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        output = PROJECT_ROOT / "results" / "partitioning" / ("%s-%s-%s-orders-%s.json" % (experiment["id"], args.database, timestamp, manifest["requested_orders"]))
        write_report({
            "report_version": 1,
            "experiment_id": experiment["id"],
            "experiment_title": experiment["title"],
            "problem": experiment["problem"],
            "hypothesis": experiment["hypothesis"],
            "database": args.database,
            "dataset_size": int(manifest["requested_orders"]),
            "dataset_seed": int(manifest["seed"]),
            "notes": args.notes,
            "results": results,
            "limitations": [
                "The runner copies orders into uniquely named temporary tables, omits keys and indexes, and removes those tables after each run.",
                "Setup and copy time is excluded; measured query time includes client fetch time.",
                "Cache state, container resource limits, and concurrent workload are uncontrolled.",
                "MySQL partitioning does not support foreign keys on the partitioned table; this experiment uses a constraint-free copy.",
                "Supported partitioning features and licensing depend on database version and edition.",
            ],
        }, output)
    except (BenchmarkError, OSError, ValueError, json.JSONDecodeError, KeyError) as error:
        print("Partitioning experiment failed: %s" % error, file=sys.stderr)
        return 1
    print("Partitioning report written to %s" % output.resolve())
    print("Heap: %s" % json.dumps(results["baseline"]["summary"], sort_keys=True))
    print("Partitioned: %s" % json.dumps(results["partitioned"]["summary"], sort_keys=True))
    print("Equivalent result rows verified: %d" % results["result_equivalence"]["row_count"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
