"""Measure row-lock contention using concurrent transactions on isolated scratch data."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import platform
import statistics
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.benchmark import BenchmarkError, load_env, open_connection, write_report  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = PROJECT_ROOT / "experiments" / "concurrency.json"


def load_catalog() -> List[Dict[str, Any]]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if not isinstance(catalog, list) or not catalog:
        raise ValueError("Concurrency experiment catalog must be a non-empty list.")
    seen = set()
    for experiment in catalog:
        if not isinstance(experiment, dict) or not all(
            experiment.get(key) for key in ("id", "title", "problem", "hypothesis", "transaction_boundary", "scenarios")
        ):
            raise ValueError("Each concurrency experiment needs its description, transaction boundary, and scenarios.")
        if experiment["id"] in seen:
            raise ValueError("Duplicate concurrency experiment id: %s" % experiment["id"])
        if experiment["scenarios"] != ["shared-row", "worker-striped-rows"]:
            raise ValueError("The counter experiment must compare shared-row and worker-striped-rows scenarios.")
        seen.add(experiment["id"])
    return catalog


def validate_configuration(workers: int, operations_per_worker: int, rounds: int) -> None:
    if workers < 2:
        raise ValueError("workers must be at least 2 to measure concurrency.")
    if operations_per_worker < 1:
        raise ValueError("operations per worker must be greater than zero.")
    if rounds < 1:
        raise ValueError("rounds must be greater than zero.")


def percentile(samples: Sequence[float], p: float) -> float:
    ordered = sorted(samples)
    if not ordered:
        raise ValueError("At least one latency sample is required.")
    return ordered[math.ceil(p * len(ordered)) - 1]


def summarize_rounds(rounds: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not rounds:
        raise ValueError("At least one completed round is required.")
    elapsed = [float(item["elapsed_ms"]) for item in rounds]
    latencies = [float(value) for item in rounds for value in item["operation_latencies_ms"]]
    total_operations = sum(int(item["committed_operations"]) for item in rounds)
    total_seconds = sum(elapsed) / 1000
    return {
        "rounds": len(rounds),
        "total_committed_operations": total_operations,
        "mean_round_elapsed_ms": round(statistics.mean(elapsed), 4),
        "median_operation_latency_ms": round(statistics.median(latencies), 4),
        "p95_operation_latency_ms": round(percentile(latencies, 0.95), 4),
        "p99_operation_latency_ms": round(percentile(latencies, 0.99), 4),
        "committed_operations_per_second": round(total_operations / total_seconds, 4) if total_seconds else None,
    }


def table_name() -> str:
    return "lab_concurrency_" + uuid.uuid4().hex[:12]


def create_table_sql(database: str, name: str) -> str:
    if database == "oracle":
        return "CREATE TABLE %s (bucket_id NUMBER(10) PRIMARY KEY, counter_value NUMBER(19) NOT NULL)" % name
    engine = " ENGINE=InnoDB" if database == "mysql" else ""
    return "CREATE TABLE %s (bucket_id INTEGER PRIMARY KEY, counter_value BIGINT NOT NULL)%s" % (name, engine)


def placeholder(database: str) -> str:
    return ":1" if database == "oracle" else "%s"


def open_transaction_connection(database: str, values: Dict[str, str]) -> Tuple[Any, str, str]:
    connection, server_version, driver_version = open_connection(database, values)
    connection.autocommit = False
    return connection, server_version, driver_version


def table_exists(database: str, values: Dict[str, str], name: str) -> bool:
    connection, _version, _driver = open_connection(database, values)
    cursor = connection.cursor()
    try:
        if database == "postgres":
            cursor.execute("SELECT COUNT(*) FROM pg_tables WHERE schemaname = current_schema() AND tablename = %s", (name,))
        elif database == "mysql":
            cursor.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = %s", (name,))
        else:
            cursor.execute("SELECT COUNT(*) FROM USER_TABLES WHERE TABLE_NAME = :1", (name.upper(),))
        return int(cursor.fetchone()[0]) > 0
    finally:
        cursor.close()
        connection.close()


def drop_table(database: str, values: Dict[str, str], name: str) -> None:
    if not table_exists(database, values, name):
        return
    connection, _version, _driver = open_connection(database, values)
    cursor = connection.cursor()
    try:
        cursor.execute("DROP TABLE %s" % name)
        if database != "oracle":
            connection.commit()
    finally:
        cursor.close()
        connection.close()


def prepare_table(database: str, values: Dict[str, str], name: str, workers: int) -> None:
    connection, _version, _driver = open_connection(database, values)
    cursor = connection.cursor()
    try:
        cursor.execute(create_table_sql(database, name))
        cursor.executemany(
            "INSERT INTO %s (bucket_id, counter_value) VALUES (%s, 0)" % (name, placeholder(database)),
            [(bucket_id,) for bucket_id in range(1, workers + 1)],
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def reset_table(database: str, values: Dict[str, str], name: str) -> None:
    connection, _version, _driver = open_transaction_connection(database, values)
    cursor = connection.cursor()
    try:
        cursor.execute("UPDATE %s SET counter_value = 0" % name)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def run_round(
    database: str,
    values: Dict[str, str],
    name: str,
    scenario: str,
    workers: int,
    operations_per_worker: int,
) -> Dict[str, Any]:
    connections = []
    try:
        for _ in range(workers):
            connections.append(open_transaction_connection(database, values)[0])
    except Exception:
        for connection in connections:
            connection.close()
        raise
    barrier = threading.Barrier(workers + 1)
    sql = "UPDATE %s SET counter_value = counter_value + 1 WHERE bucket_id = %s" % (name, placeholder(database))

    def worker(worker_number: int, connection: Any) -> List[float]:
        bucket_id = 1 if scenario == "shared-row" else worker_number + 1
        cursor = connection.cursor()
        samples: List[float] = []
        try:
            barrier.wait()
            for _ in range(operations_per_worker):
                started = time.perf_counter_ns()
                cursor.execute(sql, (bucket_id,))
                if cursor.rowcount != 1:
                    raise RuntimeError("A counter update did not affect exactly one row.")
                connection.commit()
                samples.append((time.perf_counter_ns() - started) / 1_000_000)
            return samples
        except Exception:
            connection.rollback()
            raise
        finally:
            cursor.close()

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(worker, i, connection) for i, connection in enumerate(connections)]
            started = time.perf_counter_ns()
            barrier.wait()
            all_samples = [sample for future in futures for sample in future.result()]
            elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
    finally:
        for connection in connections:
            connection.close()
    return {
        "elapsed_ms": round(elapsed_ms, 4),
        "committed_operations": workers * operations_per_worker,
        "operation_latencies_ms": [round(value, 4) for value in all_samples],
    }


def read_totals(database: str, values: Dict[str, str], name: str) -> Tuple[int, int, int]:
    connection, _version, _driver = open_connection(database, values)
    cursor = connection.cursor()
    try:
        cursor.execute(
            "SELECT COUNT(*), COALESCE(SUM(counter_value), 0), "
            "COALESCE(SUM(CASE WHEN counter_value > 0 THEN 1 ELSE 0 END), 0) FROM %s" % name
        )
        count, total, active = cursor.fetchone()
        return int(count), int(total), int(active)
    finally:
        cursor.close()
        connection.close()


def run_experiment(
    database: str,
    values: Dict[str, str],
    experiment: Dict[str, Any],
    workers: int,
    operations_per_worker: int,
    rounds: int,
) -> Dict[str, Any]:
    name = table_name()
    _probe, server_version, driver_version = open_connection(database, values)
    # Close the version probe immediately; workers use their own sessions.
    _probe.close()
    created = False
    samples_by_scenario: Dict[str, List[Dict[str, Any]]] = {key: [] for key in experiment["scenarios"]}
    expected_updates = workers * operations_per_worker
    try:
        created = True
        prepare_table(database, values, name, workers)
        for round_number in range(rounds):
            scenario_order = experiment["scenarios"] if round_number % 2 == 0 else list(reversed(experiment["scenarios"]))
            for scenario in scenario_order:
                reset_table(database, values, name)
                sample = run_round(database, values, name, scenario, workers, operations_per_worker)
                bucket_count, actual_updates, active_bucket_count = read_totals(database, values, name)
                if actual_updates != expected_updates:
                    raise ValueError("%s committed %d increments; expected %d." % (scenario, actual_updates, expected_updates))
                if bucket_count != workers:
                    raise ValueError("The scratch counter table has an unexpected number of rows.")
                expected_bucket_count = 1 if scenario == "shared-row" else workers
                if active_bucket_count != expected_bucket_count:
                    raise ValueError("%s updated %d active rows; expected %d." % (scenario, active_bucket_count, expected_bucket_count))
                sample["result_validation"] = {
                    "expected_committed_increments": expected_updates,
                    "actual_committed_increments": actual_updates,
                    "active_counter_rows": active_bucket_count,
                    "equivalent_total_verified": True,
                }
                samples_by_scenario[scenario].append(sample)
        scenarios = {
            scenario: {"summary": summarize_rounds(samples), "rounds": samples}
            for scenario, samples in samples_by_scenario.items()
        }
        return {
            "database_version": server_version,
            "driver_version": driver_version,
            "workers": workers,
            "operations_per_worker": operations_per_worker,
            "rounds_per_scenario": rounds,
            "transaction_boundary": experiment["transaction_boundary"],
            "scenarios": scenarios,
        }
    finally:
        if created:
            drop_table(database, values, name)


def positive_int(value: str) -> int:
    try:
        result = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if result < 1:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return result


def main(argv: Optional[Sequence[str]] = None) -> int:
    catalog = load_catalog()
    parser = argparse.ArgumentParser(description="Measure concurrent write contention using isolated scratch tables.")
    parser.add_argument("--database", choices=("postgres", "mysql", "oracle"), required=True)
    parser.add_argument("--experiment", choices=tuple(item["id"] for item in catalog), required=True)
    parser.add_argument("--workers", type=positive_int, default=4)
    parser.add_argument("--operations-per-worker", type=positive_int, default=100)
    parser.add_argument("--rounds", type=positive_int, default=3)
    parser.add_argument("--notes")
    args = parser.parse_args(argv)
    try:
        validate_configuration(args.workers, args.operations_per_worker, args.rounds)
        values = load_env()
        experiment = next(item for item in catalog if item["id"] == args.experiment)
        results = run_experiment(args.database, values, experiment, args.workers, args.operations_per_worker, args.rounds)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        output = PROJECT_ROOT / "results" / "concurrency" / (
            "%s-%s-%s-w%d-o%d.json" % (experiment["id"], args.database, timestamp, args.workers, args.operations_per_worker)
        )
        write_report({
            "report_version": 1,
            "experiment_id": experiment["id"],
            "experiment_title": experiment["title"],
            "problem": experiment["problem"],
            "hypothesis": experiment["hypothesis"],
            "database": args.database,
            "notes": args.notes,
            "environment": {"platform": platform.platform(), "python_version": platform.python_version(), "logical_cpu_count": __import__("os").cpu_count()},
            "results": results,
            "limitations": [
                "The experiment uses an isolated scratch table and drops it after the run; it does not modify business tables.",
                "Each transaction performs one counter update and one commit; this measures client-observed transaction latency, not database-only lock wait time.",
                "The shared-row scenario serializes updates by design; the striped scenario distributes workers across independent rows.",
                "Scenario order alternates each round, but warm-up effects and local container scheduling remain uncontrolled.",
                "Warm caches, local container scheduling, and concurrent host activity are uncontrolled.",
                "This experiment does not create deadlocks or compare isolation levels.",
            ],
        }, output)
    except (BenchmarkError, OSError, ValueError, json.JSONDecodeError, KeyError, RuntimeError) as error:
        print("Concurrency experiment failed: %s" % error, file=sys.stderr)
        return 1
    print("Concurrency report written to %s" % output.resolve())
    for scenario, scenario_results in results["scenarios"].items():
        print("%s: %s" % (scenario, json.dumps(scenario_results["summary"], sort_keys=True)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
