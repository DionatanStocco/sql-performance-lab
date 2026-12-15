"""Unit tests for benchmark validation, read-only execution, and metric calculations."""

import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from scripts.benchmark import (
    BenchmarkError,
    configure_statement_timeout,
    execute_once,
    main,
    nearest_rank_percentile,
    run_benchmark,
    summarize,
    validate_query,
)


class FakeCursor:
    def __init__(self):
        self.description = (("value",),)
        self.statements = []
        self.batches = [[(1,), (2,)], [(3,)], []]
        self.closed = False

    def execute(self, sql):
        self.statements.append(sql)

    def fetchmany(self, size):
        self.asserted_size = size
        return self.batches.pop(0)

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self):
        self.fake_cursor = FakeCursor()
        self.read_only_transaction = None
        self.rollback_count = 0
        self.closed = False

    def cursor(self):
        return self.fake_cursor

    def start_transaction(self, readonly=False):
        self.read_only_transaction = readonly

    def rollback(self):
        self.rollback_count += 1

    def close(self):
        self.closed = True


class BenchmarkEngineTests(unittest.TestCase):
    def test_select_and_read_only_cte_are_accepted(self):
        self.assertEqual(validate_query("SELECT 1"), "SELECT 1")
        self.assertEqual(validate_query("WITH sample AS (SELECT 1) SELECT * FROM sample;"), (
            "WITH sample AS (SELECT 1) SELECT * FROM sample;"
        ))

    def test_non_select_and_multiple_statements_are_rejected(self):
        for sql in ("DELETE FROM customers", "SELECT 1; SELECT 2", "   "):
            with self.subTest(sql=sql):
                with self.assertRaises(BenchmarkError):
                    validate_query(sql)

    def test_execute_once_uses_read_only_transaction_and_counts_all_rows(self):
        connection = FakeConnection()
        elapsed_ms, row_count = execute_once("mysql", connection, "SELECT 1")

        self.assertGreaterEqual(elapsed_ms, 0)
        self.assertEqual(row_count, 3)
        self.assertTrue(connection.read_only_transaction)
        self.assertEqual(connection.rollback_count, 1)
        self.assertTrue(connection.fake_cursor.closed)

    def test_postgres_timeout_is_transaction_local(self):
        connection = FakeConnection()
        cursor = connection.cursor()
        from scripts.benchmark import begin_read_only

        begin_read_only("postgres", connection, cursor, timeout_ms=250)
        self.assertEqual(cursor.statements, ["BEGIN READ ONLY", "SET LOCAL statement_timeout = 250"])

    def test_mysql_timeout_is_set_on_the_session(self):
        connection = FakeConnection()
        configure_statement_timeout("mysql", connection, 250)
        self.assertEqual(connection.fake_cursor.statements, ["SET SESSION max_execution_time = 250"])

    def test_oracle_timeout_uses_driver_call_timeout(self):
        connection = FakeConnection()
        configure_statement_timeout("oracle", connection, 250)
        self.assertEqual(connection.call_timeout, 250)

    def test_nearest_rank_percentiles_and_summary(self):
        samples = [50.0, 10.0, 30.0, 20.0, 40.0]
        self.assertEqual(nearest_rank_percentile(samples, 95), 50.0)
        self.assertEqual(nearest_rank_percentile(samples, 99), 50.0)

        result = summarize(samples, [1, 1, 1, 1, 1])
        self.assertEqual(result["min_ms"], 10.0)
        self.assertEqual(result["max_ms"], 50.0)
        self.assertEqual(result["mean_ms"], 30.0)
        self.assertEqual(result["standard_deviation_ms"], 15.8114)
        self.assertEqual(result["median_ms"], 30.0)
        self.assertEqual(result["total_rows_returned"], 5)
        self.assertAlmostEqual(result["executions_per_second"], 33.3333, places=4)

    def test_single_sample_has_no_sample_standard_deviation(self):
        self.assertIsNone(summarize([2.0], [0])["standard_deviation_ms"])

    def test_report_timestamp_is_captured_before_connection_setup(self):
        connection = FakeConnection()
        started_at = datetime(2026, 12, 15, tzinfo=timezone.utc)
        with patch("scripts.benchmark.datetime") as clock:
            clock.now.return_value = started_at

            def open_connection(_database, _values):
                self.assertEqual(clock.now.call_count, 1)
                return connection, "test-db", "test-driver"

            with patch("scripts.benchmark.open_connection", side_effect=open_connection):
                report = run_benchmark("mysql", "SELECT 1", {}, iterations=1, warmups=0)

        self.assertEqual(report["started_at_utc"], started_at.isoformat())

    def test_missing_query_file_returns_a_cli_error_without_connecting(self):
        with patch("scripts.benchmark.load_env") as load_env, patch(
            "scripts.benchmark.open_connection"
        ) as open_connection:
            result = main(
                [
                    "--database", "postgres",
                    "--query-file", "missing-query.sql",
                    "--iterations", "1",
                    "--warmups", "0",
                ]
            )

        self.assertEqual(result, 1)
        load_env.assert_not_called()
        open_connection.assert_not_called()


if __name__ == "__main__":
    unittest.main()
