"""Compare equivalent advanced SQL formulations on the loaded synthetic dataset."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime, time, timezone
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
    open_connection,
    run_benchmark,
    validate_query,
    write_report,
)
from scripts.load_data import read_manifest  # noqa: E402
from scripts.run_baselines import verify_dataset_loaded  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = PROJECT_ROOT / "experiments" / "advanced_sql.json"


def load_catalog() -> List[Dict[str, str]]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if not isinstance(catalog, list) or not catalog:
        raise ValueError("Advanced SQL experiment catalog must be a non-empty list.")
    seen = set()
    required = (
        "id", "title", "problem", "hypothesis", "baseline_label", "candidate_label",
        "baseline_sql", "candidate_sql",
    )
    for item in catalog:
        if not isinstance(item, dict) or not all(item.get(key) for key in required):
            raise ValueError("Each advanced SQL experiment needs descriptions, labels, and two SQL queries.")
        if item["id"] in seen:
            raise ValueError("Duplicate advanced SQL experiment id: %s" % item["id"])
        seen.add(item["id"])
        validate_query(item["baseline_sql"])
        validate_query(item["candidate_sql"])
    return catalog


def normalize_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, (datetime, date, time)):
        return value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, bytes):
        return value.decode("utf-8")
    if isinstance(value, (tuple, list)):
        return [normalize_value(item) for item in value]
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
        cursor.execute(validate_query(sql))
        rows = [normalize_value(row) for row in cursor.fetchall()]
        digest = hashlib.sha256(
            json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return rows, digest
    except Exception as error:
        if isinstance(error, (BenchmarkError, ValueError)):
            raise
        raise BenchmarkError("Could not validate query results on %s: %s: %s" % (
            database,
            type(error).__name__,
            error,
        )) from error
    finally:
        try:
            connection.rollback()
        finally:
            if cursor is not None:
                cursor.close()
            connection.close()


def compare_results(baseline_rows: List[Any], baseline_hash: str, optimized_rows: List[Any], optimized_hash: str) -> None:
    if baseline_hash != optimized_hash or baseline_rows != optimized_rows:
        raise ValueError("The two SQL formulations returned different results; no benchmark report was written.")


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if number < 1:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def nonnegative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return number


def run_experiment(
    database: str,
    experiment: Dict[str, str],
    values: Dict[str, str],
    manifest: Dict[str, Any],
    *,
    iterations: int,
    warmups: int,
    notes: Optional[str],
    timeout_ms: int = 30_000,
) -> Dict[str, Any]:
    baseline_rows, baseline_hash = fetch_result(
        database, values, experiment["baseline_sql"], timeout_ms=timeout_ms
    )
    candidate_rows, candidate_hash = fetch_result(
        database, values, experiment["candidate_sql"], timeout_ms=timeout_ms
    )
    compare_results(baseline_rows, baseline_hash, candidate_rows, candidate_hash)

    metadata = {
        "dataset_size": int(manifest["requested_orders"]),
        "dataset_seed": int(manifest["seed"]),
        "notes": notes,
    }
    baseline_report = run_benchmark(
        database,
        experiment["baseline_sql"],
        values,
        iterations=iterations,
        warmups=warmups,
        query_label=experiment["id"] + ":" + experiment["baseline_label"],
        timeout_ms=timeout_ms,
        **metadata,
    )
    candidate_report = run_benchmark(
        database,
        experiment["candidate_sql"],
        values,
        iterations=iterations,
        warmups=warmups,
        query_label=experiment["id"] + ":" + experiment["candidate_label"],
        timeout_ms=timeout_ms,
        **metadata,
    )
    return {
        "baseline": baseline_report,
        "candidate": candidate_report,
        "result_equivalence": {
            "verified_before_timing": True,
            "row_count": len(baseline_rows),
            "baseline_sha256": baseline_hash,
            "candidate_sha256": candidate_hash,
        },
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    catalog = load_catalog()
    parser = argparse.ArgumentParser(
        description="Compare equivalent SQL formulations and measure each after validating its result set."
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

    try:
        manifest = read_manifest(args.data.resolve())
        values = load_env()
        verify_dataset_loaded(args.database, values, manifest)
        experiment = next(item for item in catalog if item["id"] == args.experiment)
        results = run_experiment(
            args.database,
            experiment,
            values,
            manifest,
            iterations=args.iterations,
            warmups=args.warmups,
            notes=args.notes,
            timeout_ms=args.timeout_ms,
        )
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        output_path = PROJECT_ROOT / "results" / "advanced-sql" / (
            "%s-%s-%s-orders-%s.json" % (
                experiment["id"], args.database, timestamp, manifest["requested_orders"]
            )
        )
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
                "results": results,
                "limitations": [
                    "The equivalent result sets are checked before timing; execution plans are not captured by this runner.",
                    "Warm-up and cache conditions are uncontrolled, and neither SQL form is assumed to be faster.",
                ],
            },
            output_path,
        )
    except (BenchmarkError, OSError, ValueError, json.JSONDecodeError, KeyError) as error:
        print("Advanced SQL experiment failed: %s" % error, file=sys.stderr)
        return 1

    print("Advanced SQL report written to %s" % output_path.resolve())
    for version in ("baseline", "candidate"):
        print("%s (%s): %s" % (
            version,
            results[version]["query_label"],
            json.dumps(results[version]["summary"], sort_keys=True),
        ))
    print("Equivalent result rows verified: %d" % results["result_equivalence"]["row_count"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
