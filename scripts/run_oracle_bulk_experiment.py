"""Compare row-by-row PL/SQL DML with bounded BULK COLLECT and FORALL."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.benchmark import BenchmarkError, load_env, open_connection, nearest_rank_percentile, write_report  # noqa: E402
from scripts.load_data import read_manifest  # noqa: E402
from scripts.run_baselines import verify_dataset_loaded  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = PROJECT_ROOT / "experiments" / "oracle_bulk.json"


def load_catalog() -> List[Dict[str, Any]]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if not isinstance(catalog, list) or not catalog:
        raise ValueError("Oracle bulk experiment catalog must be a non-empty list.")
    seen = set()
    required = (
        "id", "title", "problem", "hypothesis", "batch_size", "baseline_label",
        "candidate_label", "baseline_plsql", "candidate_plsql",
    )
    for item in catalog:
        if not isinstance(item, dict) or not all(item.get(key) for key in required):
            raise ValueError("Each Oracle bulk experiment needs a description, labels, batch size, and PL/SQL blocks.")
        if item["id"] in seen:
            raise ValueError("Duplicate Oracle bulk experiment id: %s" % item["id"])
        seen.add(item["id"])
        if int(item["batch_size"]) < 1:
            raise ValueError("Oracle bulk batch_size must be greater than zero.")
        if "LIMIT %d" % int(item["batch_size"]) not in item["candidate_plsql"]:
            raise ValueError("candidate_plsql LIMIT must match the catalog batch_size.")
    return catalog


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


def execute_block(cursor: Any, plsql: str) -> Tuple[int, int, int]:
    row_count = cursor.var(int)
    row_id_checksum = cursor.var(int)
    first_event_id = cursor.var(int)
    cursor.execute(
        plsql,
        {
            "row_count": row_count,
            "row_id_checksum": row_id_checksum,
            "first_event_id": first_event_id,
        },
    )
    return (
        int(row_count.getvalue() or 0),
        int(row_id_checksum.getvalue() or 0),
        int(first_event_id.getvalue() or 0),
    )


def validate_equivalent_rows(connection: Any, experiment: Dict[str, Any]) -> Dict[str, Any]:
    cursor = connection.cursor()
    results = []
    try:
        for key in ("baseline_plsql", "candidate_plsql"):
            row_count, checksum, first_event_id = execute_block(cursor, experiment[key])
            if row_count:
                cursor.execute(
                    "SELECT entity_id FROM audit_logs "
                    "WHERE event_id >= :first_id AND event_id < :end_id ORDER BY event_id",
                    first_id=first_event_id,
                    end_id=first_event_id + row_count,
                )
                order_ids = [int(row[0]) for row in cursor.fetchall()]
            else:
                order_ids = []
            if len(order_ids) != row_count or sum(order_ids) != checksum:
                raise ValueError("PL/SQL output count/checksum does not match the inserted audit rows.")
            digest = hashlib.sha256(",".join(str(order_id) for order_id in order_ids).encode("ascii")).hexdigest()
            results.append({"row_count": row_count, "row_id_checksum": checksum, "order_ids": order_ids, "sha256": digest})
            connection.rollback()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()

    if results[0]["order_ids"] != results[1]["order_ids"]:
        raise ValueError("Row-by-row and bulk PL/SQL produced different order ID results.")
    return {
        "verified_before_timing": True,
        "rows_processed": results[0]["row_count"],
        "row_id_checksum": results[0]["row_id_checksum"],
        "source_order_ids_sha256": results[0]["sha256"],
    }


def execute_trial(connection: Any, plsql: str) -> Dict[str, Any]:
    cursor = connection.cursor()
    try:
        row_count = cursor.var(int)
        row_id_checksum = cursor.var(int)
        first_event_id = cursor.var(int)
        started = time.perf_counter_ns()
        cursor.execute(
            plsql,
            {
                "row_count": row_count,
                "row_id_checksum": row_id_checksum,
                "first_event_id": first_event_id,
            },
        )
        rows_processed = int(row_count.getvalue() or 0)
        checksum = int(row_id_checksum.getvalue() or 0)
        elapsed_ms = round((time.perf_counter_ns() - started) / 1_000_000, 4)
        result = {
            "elapsed_ms": elapsed_ms,
            "rows_processed": rows_processed,
            "row_id_checksum": checksum,
        }
        connection.rollback()
        return result
    except Exception as error:
        connection.rollback()
        raise BenchmarkError("Oracle PL/SQL execution failed: %s: %s" % (type(error).__name__, error)) from error
    finally:
        cursor.close()


def summarize_runs(runs: List[Dict[str, Any]]) -> Dict[str, Any]:
    samples = [run["elapsed_ms"] for run in runs]
    total_seconds = sum(samples) / 1000
    total_rows = sum(run["rows_processed"] for run in runs)
    return {
        "measured_iterations": len(samples),
        "min_ms": round(min(samples), 4),
        "max_ms": round(max(samples), 4),
        "mean_ms": round(statistics.mean(samples), 4),
        "median_ms": round(statistics.median(samples), 4),
        "p95_ms": round(nearest_rank_percentile(samples, 95), 4),
        "p99_ms": round(nearest_rank_percentile(samples, 99), 4),
        "executions_per_second": round(len(samples) / total_seconds, 4) if total_seconds else None,
        "rows_processed_per_second": round(total_rows / total_seconds, 4) if total_seconds else None,
        "total_rows_processed": total_rows,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    catalog = load_catalog()
    parser = argparse.ArgumentParser(
        description="Compare row-by-row Oracle DML with bounded BULK COLLECT and FORALL; all writes are rolled back."
    )
    parser.add_argument("--experiment", choices=tuple(item["id"] for item in catalog), required=True)
    parser.add_argument("--data", type=Path, required=True, help="Loaded dataset directory used for report metadata.")
    parser.add_argument("--iterations", type=positive_int, default=30)
    parser.add_argument("--warmups", type=nonnegative_int, default=5)
    parser.add_argument("--notes", help="Optional measurement conditions or limitations.")
    args = parser.parse_args(argv)

    connection = None
    try:
        started_at = datetime.now(timezone.utc).isoformat()
        manifest = read_manifest(args.data.resolve())
        values = load_env()
        verify_dataset_loaded("oracle", values, manifest)
        setup_started = time.perf_counter_ns()
        connection, server_version, driver_version = open_connection("oracle", values)
        connection_setup_ms = (time.perf_counter_ns() - setup_started) / 1_000_000
        experiment = next(item for item in catalog if item["id"] == args.experiment)
        equivalence = validate_equivalent_rows(connection, experiment)

        # Alternate execution order across measured pairs to reduce fixed order bias.
        variants = {
            "baseline": experiment["baseline_plsql"],
            "candidate": experiment["candidate_plsql"],
        }
        for _ in range(args.warmups):
            execute_trial(connection, variants["baseline"])
            execute_trial(connection, variants["candidate"])
        runs: Dict[str, List[Dict[str, Any]]] = {"baseline": [], "candidate": []}
        for iteration in range(args.iterations):
            order = ("baseline", "candidate") if iteration % 2 == 0 else ("candidate", "baseline")
            for name in order:
                runs[name].append(execute_trial(connection, variants[name]))

        summaries = {name: summarize_runs(samples) for name, samples in runs.items()}
        report = {
            "report_version": 1,
            "started_at_utc": started_at,
            "experiment_id": experiment["id"],
            "experiment_title": experiment["title"],
            "problem": experiment["problem"],
            "hypothesis": experiment["hypothesis"],
            "database": "oracle",
            "database_version": server_version,
            "driver_version": driver_version,
            "python_version": sys.version.split()[0],
            "dataset_size": int(manifest["requested_orders"]),
            "dataset_seed": int(manifest["seed"]),
            "batch_size": int(experiment["batch_size"]),
            "connection_setup_ms": round(connection_setup_ms, 4),
            "warmup_iterations_per_variant": args.warmups,
            "measurement_order": "Alternating baseline/candidate order across measured pairs.",
            "equivalence": equivalence,
            "transaction_behavior": "Each invocation inserts audit rows in a transaction that is rolled back before the next trial.",
            "timing_scope": "Client elapsed time for PL/SQL execution and OUT bind retrieval; connection setup and rollback are excluded.",
            "cache_condition": "Uncontrolled; warm-up runs may affect database caches.",
            "notes": args.notes,
            "baseline": {
                "label": experiment["baseline_label"],
                "summary": summaries["baseline"],
                "runs": runs["baseline"],
            },
            "candidate": {
                "label": experiment["candidate_label"],
                "summary": summaries["candidate"],
                "runs": runs["candidate"],
            },
            "limitations": [
                "This experiment is Oracle-specific and writes synthetic audit rows that are rolled back after each call.",
                "Do not run concurrently with other writers to audit_logs; event IDs are allocated from its current maximum.",
                "The tested workload uses the selected dataset and batch size; other data distributions may change the result.",
            ],
        }
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        output_path = PROJECT_ROOT / "results" / "oracle-bulk" / (
            "%s-%s-orders-%s.json" % (experiment["id"], timestamp, manifest["requested_orders"])
        )
        write_report(report, output_path)
    except (BenchmarkError, OSError, ValueError, json.JSONDecodeError, KeyError) as error:
        print("Oracle bulk experiment failed: %s" % error, file=sys.stderr)
        return 1
    finally:
        if connection is not None:
            connection.rollback()
            connection.close()

    print("Oracle bulk experiment report written to %s" % output_path.resolve())
    print("Equivalent order rows verified: %d" % equivalence["rows_processed"])
    print("Baseline: %s" % json.dumps(summaries["baseline"], sort_keys=True))
    print("Candidate: %s" % json.dumps(summaries["candidate"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
