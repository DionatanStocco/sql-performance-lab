"""Unit tests for database-specific execution plan capture."""

import json
import unittest
from unittest.mock import patch

from scripts.benchmark import validate_query
from scripts.capture_execution_plan import (
    capture_plan,
    explain_statement,
    load_catalog,
    parse_mysql_plan,
)


class FakeCursor:
    def __init__(self, rows):
        self.rows = list(rows)
        self.statements = []
        self.closed = False

    def execute(self, statement, parameters=None):
        self.statements.append((statement, parameters))

    def fetchone(self):
        return self.rows.pop(0) if self.rows else None

    def fetchall(self):
        rows, self.rows = self.rows, []
        return rows

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, rows):
        self.fake_cursor = FakeCursor(rows)
        self.rollback_count = 0
        self.closed = False

    def cursor(self):
        return self.fake_cursor

    def rollback(self):
        self.rollback_count += 1

    def close(self):
        self.closed = True


class ExecutionPlanCaptureTests(unittest.TestCase):
    def test_catalog_queries_are_read_only(self):
        for experiment in load_catalog():
            with self.subTest(experiment=experiment["id"]):
                validate_query(experiment["sql"])

    def test_explain_statement_uses_each_database_native_format(self):
        sql = "SELECT order_id FROM orders"
        self.assertEqual(explain_statement("postgres", sql, "PLAN8_TEST"), "EXPLAIN (FORMAT JSON) " + sql)
        self.assertEqual(explain_statement("mysql", sql, "PLAN8_TEST"), "EXPLAIN FORMAT=JSON " + sql)
        self.assertEqual(
            explain_statement("oracle", sql, "PLAN8_TEST"),
            "EXPLAIN PLAN SET STATEMENT_ID = 'PLAN8_TEST' FOR " + sql,
        )

    def test_oracle_statement_id_is_validated(self):
        with self.assertRaises(ValueError):
            explain_statement("oracle", "SELECT 1 FROM DUAL", "BAD'; DROP TABLE X;--")

    def test_mysql_plan_json_is_parsed(self):
        plan = parse_mysql_plan('{"query_block":{"table":{"table_name":"orders"}}}')
        self.assertEqual(plan["query_block"]["table"]["table_name"], "orders")
        self.assertEqual(parse_mysql_plan("plain plan"), "plain plan")

    def test_postgres_capture_returns_json_plan_and_closes_connection(self):
        connection = FakeConnection([([{"Plan": {"Node Type": "Seq Scan"}}],)])
        with patch("scripts.capture_execution_plan.open_connection", return_value=(connection, "17.12", "3.3.10")):
            result = capture_plan("postgres", {}, "SELECT 1", "PLAN8_TEST")
        self.assertEqual(result["plan"][0]["Plan"]["Node Type"], "Seq Scan")
        self.assertEqual(result["format"], "EXPLAIN (FORMAT JSON)")
        self.assertTrue(connection.closed)
        self.assertEqual(connection.rollback_count, 1)

    def test_oracle_capture_displays_plan_table_and_rolls_back(self):
        connection = FakeConnection([("Plan hash value: 123",), ("| TABLE ACCESS FULL | ORDERS |",)])
        with patch("scripts.capture_execution_plan.open_connection", return_value=(connection, "23.26", "26.2")):
            result = capture_plan("oracle", {}, "SELECT 1 FROM DUAL", "PLAN8_TEST")
        self.assertIn("DBMS_XPLAN.DISPLAY", connection.fake_cursor.statements[1][0])
        self.assertEqual(result["plan"], ["Plan hash value: 123", "| TABLE ACCESS FULL | ORDERS |"])
        self.assertEqual(connection.rollback_count, 1)


if __name__ == "__main__":
    unittest.main()
