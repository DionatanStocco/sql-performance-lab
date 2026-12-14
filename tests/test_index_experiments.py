"""Unit tests for the index experiment catalog and cross-database DDL."""

import unittest
from decimal import Decimal

from scripts.benchmark import validate_query
from scripts.run_index_experiment import index_ddl, load_catalog, normalize_result


class IndexExperimentTests(unittest.TestCase):
    def test_catalog_has_read_only_query_and_index_hypothesis(self):
        catalog = load_catalog()
        self.assertGreaterEqual(len(catalog), 1)
        for experiment in catalog:
            with self.subTest(experiment=experiment["id"]):
                validate_query(experiment["sql"])
                self.assertIn("index_columns", experiment)
                self.assertIn("hypothesis", experiment)

    def test_index_ddl_matches_supported_database_syntax(self):
        experiment = load_catalog()[0]
        self.assertEqual(
            index_ddl("postgres", experiment, False),
            "DROP INDEX idx_orders_status_date",
        )
        self.assertEqual(
            index_ddl("mysql", experiment, False),
            "ALTER TABLE orders DROP INDEX idx_orders_status_date",
        )
        self.assertEqual(
            index_ddl("oracle", experiment, True),
            "CREATE INDEX idx_orders_status_date ON orders (order_status, ordered_at)",
        )

    def test_result_normalization_handles_oracle_float_money(self):
        self.assertEqual(normalize_result((1, 12.3, Decimal("5.00"))), [1, "12.30", "5"])


if __name__ == "__main__":
    unittest.main()
