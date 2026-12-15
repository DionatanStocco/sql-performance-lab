import tempfile
import unittest
from pathlib import Path

from api.history import HistoryStore


def report(database, experiment_id, mean_ms):
    return {
        "report_version": 1,
        "started_at_utc": "2026-12-15T04:00:00+00:00",
        "database": database,
        "database_version": "17.12" if database == "postgres" else "8.4.8",
        "driver_version": "test-driver",
        "experiment_id": experiment_id,
        "dataset_size": 10000,
        "dataset_seed": 42,
        "summary": {"mean_ms": mean_ms, "measured_iterations": 30},
        "runs": [{"elapsed_ms": mean_ms, "rows_returned": 5}],
    }


class BenchmarkHistoryTests(unittest.TestCase):
    def test_completed_reports_are_listed_filtered_and_retrievable_after_reopen(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "history.sqlite3"
            store = HistoryStore(database_path)
            store.initialize()
            postgres_id = store.save(report("postgres", "order-status-summary", 2.5))
            mysql_id = store.save(report("mysql", "order-status-summary", 8.2))
            store.save(report("postgres", "customer-order-totals", 4.1))

            reopened = HistoryStore(database_path)
            reopened.initialize()
            all_runs = reopened.list_runs(limit=10)
            self.assertEqual(3, len(all_runs))
            self.assertEqual({"postgres", "mysql"}, {item["database"] for item in all_runs[:2]})
            filtered = reopened.list_runs(database="postgres", experiment_id="order-status-summary")
            self.assertEqual([postgres_id], [item["id"] for item in filtered])
            self.assertEqual(2.5, filtered[0]["summary"]["mean_ms"])
            self.assertEqual(30, reopened.get_run(postgres_id)["summary"]["measured_iterations"])
            self.assertIsNone(reopened.get_run("missing"))
            self.assertEqual([mysql_id], [item["id"] for item in reopened.list_runs(database="mysql")])

    def test_pagination_and_limits_are_validated(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = HistoryStore(Path(temp_dir) / "history.sqlite3")
            store.initialize()
            for index in range(3):
                store.save(report("postgres", "order-status-summary", float(index + 1)))
            self.assertEqual(2, len(store.list_runs(limit=2)))
            self.assertEqual(1, len(store.list_runs(limit=2, offset=2)))
            with self.assertRaises(ValueError):
                store.list_runs(limit=101)
            with self.assertRaises(ValueError):
                store.list_runs(offset=-1)


if __name__ == "__main__":
    unittest.main()
