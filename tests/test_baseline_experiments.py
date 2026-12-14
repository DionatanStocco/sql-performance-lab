"""Unit tests for the baseline catalog and generated CSV loading helpers."""

import json
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from scripts.benchmark import validate_query
from scripts.load_data import TABLES, convert_value, load_dataset, read_manifest, rows_from_csv
from scripts.run_baselines import load_catalog, verify_dataset_loaded


class BaselineExperimentTests(unittest.TestCase):
    def test_catalog_contains_unique_valid_read_only_queries(self):
        catalog = load_catalog()
        identifiers = [item["id"] for item in catalog]
        self.assertEqual(len(identifiers), len(set(identifiers)))
        self.assertGreaterEqual(len(catalog), 3)
        for item in catalog:
            with self.subTest(experiment=item["id"]):
                validate_query(item["sql"])

    def test_dataset_values_are_converted_for_database_drivers(self):
        self.assertEqual(convert_value("customer_id", "12"), 12)
        self.assertEqual(convert_value("total_amount", "23.40"), Decimal("23.40"))
        self.assertEqual(convert_value("created_at", "2024-01-02 03:04:05"), datetime(2024, 1, 2, 3, 4, 5))
        self.assertIsNone(convert_value("settled_at", ""))
        self.assertEqual(len(TABLES), 12)

    def test_manifest_and_csv_rows_are_read_with_converted_values(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            manifest = {"seed": 7, "requested_orders": 1, "row_counts": {table: 0 for table in TABLES}}
            for table in TABLES:
                (data_dir / (table + ".csv")).write_text("id\n", encoding="utf-8")
            (data_dir / "customers.csv").write_text(
                "customer_id,email,created_at\n1,a@example.test,2024-01-02 03:04:05\n", encoding="utf-8"
            )
            manifest["row_counts"]["customers"] = 1
            (data_dir / "dataset_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

            self.assertEqual(read_manifest(data_dir)["seed"], 7)
            columns, rows = rows_from_csv(data_dir / "customers.csv")
            self.assertEqual(columns, ["customer_id", "email", "created_at"])
            self.assertEqual(list(rows), [(1, "a@example.test", datetime(2024, 1, 2, 3, 4, 5))])

    def test_loader_refuses_to_modify_nonempty_tables_without_replace(self):
        class OccupiedCursor:
            def __init__(self):
                self.statements = []

            def execute(self, statement):
                self.statements.append(statement)

            def fetchone(self):
                return (1,)

            def close(self):
                pass

        class FakeConnection:
            autocommit = True

            def __init__(self):
                self.fake_cursor = OccupiedCursor()
                self.rolled_back = False
                self.closed = False

            def cursor(self):
                return self.fake_cursor

            def rollback(self):
                self.rolled_back = True

            def close(self):
                self.closed = True

        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            (data_dir / "dataset_manifest.json").write_text(
                json.dumps({"row_counts": {table: 0 for table in TABLES}}), encoding="utf-8"
            )
            for table in TABLES:
                (data_dir / (table + ".csv")).write_text("id\n", encoding="utf-8")
            connection = FakeConnection()
            with patch("scripts.load_data.open_connection", return_value=(connection, "test", "test")):
                with self.assertRaisesRegex(ValueError, "already contain rows"):
                    load_dataset("mysql", data_dir, {}, replace=False)

        self.assertFalse(any(statement.startswith(("DELETE", "UPDATE", "INSERT")) for statement in connection.fake_cursor.statements))
        self.assertTrue(connection.rolled_back)
        self.assertTrue(connection.closed)

    def test_baseline_runner_rejects_database_with_different_row_counts(self):
        class FakeCursor:
            def execute(self, statement):
                pass

            def fetchone(self):
                return (1,)

            def close(self):
                pass

        class FakeConnection:
            def __init__(self):
                self.fake_cursor = FakeCursor()
                self.closed = False

            def cursor(self):
                return self.fake_cursor

            def close(self):
                self.closed = True

        connection = FakeConnection()
        manifest = {"row_counts": {table: 0 for table in TABLES}}
        with patch("scripts.run_baselines.open_connection", return_value=(connection, "test", "test")):
            with self.assertRaisesRegex(ValueError, "do not match this dataset manifest"):
                verify_dataset_loaded("postgres", {}, manifest)
        self.assertTrue(connection.closed)


if __name__ == "__main__":
    unittest.main()
