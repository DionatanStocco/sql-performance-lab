"""Unit tests for benchmark validation, read-only execution, and metric calculations."""

import unittest
from unittest.mock import patch

from scripts.benchmark import (
    BenchmarkError,
    execute_once,
    main,
    nearest_rank_percentile,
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

    def cursor(self):
        return self.fake_cursor

    def start_transaction(self, readonly=False):
        self.read_only_transaction = readonly

    def rollback(self):
        self.rollback_count += 1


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

    def test_nearest_rank_percentiles_and_summary(self):
        samples = [50.0, 10.0, 30.0, 20.0, 40.0]
        self.assertEqual(nearest_rank_percentile(samples, 95), 50.0)
        self.assertEqual(nearest_rank_percentile(samples, 99), 50.0)

        result = summarize(samples, [1, 1, 1, 1, 1])
        self.assertEqual(result["min_ms"], 10.0)
        self.assertEqual(result["max_ms"], 50.0)
        self.assertEqual(result["mean_ms"], 30.0)
        self.assertEqual(result["median_ms"], 30.0)
        self.assertEqual(result["total_rows_returned"], 5)
        self.assertAlmostEqual(result["executions_per_second"], 33.3333, places=4)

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
