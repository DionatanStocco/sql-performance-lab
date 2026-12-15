"""Run a named baseline experiment and save its measurements as JSON."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.benchmark import BenchmarkError, load_env, nonnegative_int, open_connection, run_benchmark, write_report
from scripts.load_data import TABLES, read_manifest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = PROJECT_ROOT / "experiments" / "baselines.json"


def load_catalog() -> List[Dict[str, str]]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if not isinstance(catalog, list) or not catalog:
        raise ValueError("Baseline experiment catalog must be a non-empty list.")
    seen = set()
    for item in catalog:
        if not isinstance(item, dict) or not all(item.get(key) for key in ("id", "title", "problem", "sql")):
            raise ValueError("Each baseline experiment needs id, title, problem, and sql.")
        if item["id"] in seen:
            raise ValueError("Duplicate baseline experiment id: %s" % item["id"])
        seen.add(item["id"])
    return catalog


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if number < 1:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def verify_dataset_loaded(database: str, values: Dict[str, str], manifest: Dict[str, Any]) -> None:
    connection, _server_version, _driver_version = open_connection(database, values)
    cursor = connection.cursor()
    try:
        mismatches = []
        for table in TABLES:
            cursor.execute("SELECT COUNT(*) FROM %s" % table)
            actual = int(cursor.fetchone()[0])
            expected = int(manifest["row_counts"][table])
            if actual != expected:
                mismatches.append("%s expected %d, found %d" % (table, expected, actual))
        if mismatches:
            raise ValueError("Database row counts do not match this dataset manifest: %s" % "; ".join(mismatches))
    finally:
        cursor.close()
        connection.close()


def main(argv: Optional[Sequence[str]] = None) -> int:
    catalog = load_catalog()
    parser = argparse.ArgumentParser(description="Run a repeatable baseline workload against a local database.")
    parser.add_argument("--database", choices=("postgres", "mysql", "oracle"), required=True)
    parser.add_argument("--experiment", choices=tuple(item["id"] for item in catalog), required=True)
    parser.add_argument("--data", type=Path, required=True, help="Loaded dataset directory used for report metadata.")
    parser.add_argument("--iterations", type=positive_int, default=30)
    parser.add_argument("--warmups", type=int, default=5)
    parser.add_argument("--timeout-ms", type=nonnegative_int, default=30_000,
                        help="Per-statement timeout in milliseconds (default: 30000; 0 disables).")
    parser.add_argument("--notes", help="Optional measurement conditions or limitations.")
    args = parser.parse_args(argv)

    try:
        manifest = read_manifest(args.data.resolve())
        experiment = next(item for item in catalog if item["id"] == args.experiment)
        values = load_env()
        verify_dataset_loaded(args.database, values, manifest)
        report = run_benchmark(
            args.database,
            experiment["sql"],
            values,
            iterations=args.iterations,
            warmups=args.warmups,
            timeout_ms=args.timeout_ms,
            query_label=experiment["id"],
            dataset_size=int(manifest["requested_orders"]),
            dataset_seed=int(manifest["seed"]),
            notes=args.notes,
        )
        report["experiment_title"] = experiment["title"]
        report["experiment_problem"] = experiment["problem"]
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        output = PROJECT_ROOT / "results" / "baselines" / (
            "%s-%s-%s-orders-%s.json" % (
                experiment["id"], args.database, timestamp, manifest["requested_orders"]
            )
        )
        write_report(report, output)
    except (BenchmarkError, OSError, ValueError, json.JSONDecodeError, KeyError) as error:
        print("Baseline experiment failed: %s" % error, file=sys.stderr)
        return 1

    print("Baseline report written to %s" % output)
    print(json.dumps(report["summary"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
