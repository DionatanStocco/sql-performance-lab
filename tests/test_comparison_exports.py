import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts.export_comparison import compare_reports, extract_cases, write_exports


class ComparisonExportTests(unittest.TestCase):
    def test_extracts_direct_and_nested_case_summaries(self):
        direct = {
            "database": "postgres",
            "query_label": "order-status-summary",
            "summary": {"median_ms": 1.2},
        }
        nested = {
            "database": "mysql",
            "experiment_id": "orders-by-quarter",
            "results": {
                "baseline": {"query_label": "orders-by-quarter:heap", "summary": {"median_ms": 2.0}},
                "partitioned": {"query_label": "orders-by-quarter:range-partitioned", "summary": {"median_ms": 1.5}},
            },
        }
        self.assertEqual(["order-status-summary"], list(extract_cases(direct)))
        self.assertEqual(
            ["orders-by-quarter:heap", "orders-by-quarter:range-partitioned"],
            sorted(extract_cases(nested)),
        )

    def test_compares_matching_reports_and_maps_metrics(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            reports = []
            for database, median in (("postgres", 1.0), ("mysql", 2.0)):
                path = Path(temp_dir) / (database + ".json")
                path.write_text(json.dumps({
                    "database": database,
                    "database_version": "test-version",
                    "driver_version": "test-driver",
                    "query_label": "order-status-summary",
                    "dataset_size": 10000,
                    "dataset_seed": 42,
                    "summary": {
                        "measured_iterations": 30,
                        "mean_ms": median,
                        "median_ms": median,
                        "p95_ms": median,
                        "p99_ms": median,
                        "executions_per_second": 1 / (median / 1000),
                        "total_rows_returned": 150,
                    },
                }), encoding="utf-8")
                reports.append(path)
            comparison = compare_reports(reports)
            self.assertTrue(comparison["configuration_match"])
            self.assertEqual(["mysql", "postgres"], comparison["databases"])
            self.assertEqual("executions_per_second", comparison["measurements"][0]["throughput_metric"])
            outputs = write_exports(comparison, Path(temp_dir) / "comparison")
            self.assertTrue(all(path.is_file() for path in outputs))
            with outputs[1].open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(2, len(rows))
            self.assertIn("Cross-database comparison", outputs[2].read_text(encoding="utf-8"))
            with self.assertRaises(FileExistsError):
                write_exports(comparison, Path(temp_dir) / "comparison")

    def test_rejects_mixed_experiments_duplicate_databases_and_mismatched_settings(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = {
                "experiment_id": "same-experiment",
                "query_label": "same-experiment",
                "dataset_size": 100,
                "dataset_seed": 7,
                "summary": {"median_ms": 1, "measured_iterations": 5},
            }
            paths = []
            for database in ("postgres", "mysql"):
                path = Path(temp_dir) / (database + ".json")
                path.write_text(json.dumps(dict(base, database=database)), encoding="utf-8")
                paths.append(path)
            self.assertEqual(2, len(compare_reports(paths)["measurements"]))

            duplicate = Path(temp_dir) / "postgres-copy.json"
            duplicate.write_text(json.dumps(dict(base, database="postgres")), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "at most one report per database"):
                compare_reports([paths[0], duplicate])

            mismatched = Path(temp_dir) / "mismatch.json"
            mismatched.write_text(json.dumps(dict(base, database="mysql", dataset_size=200)), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different dataset_size"):
                compare_reports([paths[0], mismatched])

            wrong_experiment = Path(temp_dir) / "wrong.json"
            wrong_experiment.write_text(json.dumps(dict(base, database="mysql", experiment_id="other")), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different experiments"):
                compare_reports([paths[0], wrong_experiment])


if __name__ == "__main__":
    unittest.main()
