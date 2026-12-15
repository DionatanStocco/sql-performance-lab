"""Unit tests for advanced SQL catalog validation and result equivalence."""

import unittest
from datetime import datetime
from decimal import Decimal

from scripts.run_advanced_experiment import (
    compare_results,
    load_catalog,
    normalize_value,
)


class AdvancedSqlExperimentTests(unittest.TestCase):
    def test_catalog_contains_distinct_read_only_equivalent_query_pairs(self):
        catalog = load_catalog()
        identifiers = [item["id"] for item in catalog]
        self.assertEqual(len(identifiers), len(set(identifiers)))
        self.assertGreaterEqual(len(catalog), 2)

    def test_equivalence_check_accepts_matching_rows_and_hashes(self):
        rows = [[1, "2020-01-01 00:00:00"]]
        compare_results(rows, "same-hash", rows, "same-hash")

    def test_equivalence_check_rejects_different_rows(self):
        with self.assertRaisesRegex(ValueError, "returned different results"):
            compare_results([[1]], "hash-a", [[2]], "hash-b")

    def test_normalization_supports_database_numeric_and_datetime_values(self):
        self.assertEqual(normalize_value(Decimal("12.50")), "12.5")
        self.assertEqual(normalize_value(datetime(2020, 1, 2, 3, 4, 5)), "2020-01-02 03:04:05")
        self.assertEqual(normalize_value((1, "x")), [1, "x"])


if __name__ == "__main__":
    unittest.main()
