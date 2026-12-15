"""Unit tests for Oracle PL/SQL and bulk processing experiments."""

import unittest

from scripts.run_oracle_bulk_experiment import load_catalog, summarize_runs


class OracleBulkExperimentTests(unittest.TestCase):
    def test_catalog_compares_row_and_bulk_dml_with_bounded_batch(self):
        experiment = load_catalog()[0]
        self.assertIn("FOR r IN", experiment["baseline_plsql"])
        self.assertIn("BULK COLLECT", experiment["candidate_plsql"])
        self.assertIn("LIMIT 500", experiment["candidate_plsql"])
        self.assertIn("FORALL", experiment["candidate_plsql"])
        self.assertIn("audit_logs", experiment["baseline_plsql"])
        self.assertIn("audit_logs", experiment["candidate_plsql"])

    def test_summary_reports_rows_processed_and_percentiles(self):
        summary = summarize_runs(
            [
                {"elapsed_ms": 10.0, "rows_processed": 4},
                {"elapsed_ms": 20.0, "rows_processed": 4},
                {"elapsed_ms": 30.0, "rows_processed": 4},
            ]
        )
        self.assertEqual(summary["measured_iterations"], 3)
        self.assertEqual(summary["total_rows_processed"], 12)
        self.assertEqual(summary["median_ms"], 20.0)
        self.assertEqual(summary["p95_ms"], 30.0)


if __name__ == "__main__":
    unittest.main()
