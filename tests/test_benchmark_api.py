import threading
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import BenchmarkRequest, JobManager, create_app
from api.history import HistoryStore


VALID_REQUEST = {
    "database": "postgres",
    "experiment_id": "order-status-summary",
    "dataset_id": "orders-10000-seed-42",
    "iterations": 2,
    "warmups": 0,
}


class BenchmarkApiTests(unittest.TestCase):
    def create_test_app(self, **kwargs):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        return create_app(history_store=HistoryStore(Path(temp_dir.name) / "history.sqlite3"), **kwargs)

    def test_health_and_experiment_catalog(self):
        app = self.create_test_app(dataset_validator=lambda _dataset_id: None)
        with TestClient(app) as client:
            self.assertEqual({"status": "ok"}, client.get("/health").json())
            self.assertEqual("1.0.0", client.get("/openapi.json").json()["info"]["version"])
            response = client.get("/api/v1/experiments")
            self.assertEqual(200, response.status_code)
            self.assertIn("order-status-summary", [item["id"] for item in response.json()["items"]])

    def test_request_rejects_unknown_experiment_paths_and_arbitrary_sql(self):
        app = self.create_test_app(dataset_validator=lambda _dataset_id: None)
        with TestClient(app) as client:
            unknown = dict(VALID_REQUEST, experiment_id="missing-experiment")
            self.assertEqual(422, client.post("/api/v1/benchmarks", json=unknown).status_code)
            traversal = dict(VALID_REQUEST, dataset_id="..-secret")
            self.assertEqual(422, client.post("/api/v1/benchmarks", json=traversal).status_code)
            raw_sql = dict(VALID_REQUEST, sql="DROP TABLE orders")
            self.assertEqual(422, client.post("/api/v1/benchmarks", json=raw_sql).status_code)

    def test_job_submission_status_and_result(self):
        def runner(request):
            return {
                "database": request.database,
                "database_version": "test-version",
                "driver_version": "test-driver",
                "started_at_utc": "2026-12-15T04:00:00+00:00",
                "experiment_id": request.experiment_id,
                "summary": {"measured_iterations": request.iterations},
            }

        app = self.create_test_app(runner=runner, dataset_validator=lambda _dataset_id: None)
        with TestClient(app) as client:
            response = client.post("/api/v1/benchmarks", json=VALID_REQUEST)
            self.assertEqual(202, response.status_code)
            job_id = response.json()["id"]
            self.assertIn(response.json()["status"], ("queued", "running", "completed"))
            for _ in range(100):
                status_response = client.get("/api/v1/benchmarks/" + job_id)
                self.assertEqual(200, status_response.status_code)
                if status_response.json()["status"] == "completed":
                    break
                time.sleep(0.01)
            self.assertEqual("completed", status_response.json()["status"])
            history_id = status_response.json()["history_id"]
            self.assertIsNotNone(history_id)
            result = client.get("/api/v1/benchmarks/" + job_id + "/result")
            self.assertEqual(200, result.status_code)
            self.assertEqual("postgres", result.json()["database"])
            history = client.get("/api/v1/history?database=postgres&experiment_id=order-status-summary")
            self.assertEqual(history_id, history.json()["items"][0]["id"])
            detail = client.get("/api/v1/history/" + history_id)
            self.assertEqual(result.json(), detail.json())
            self.assertEqual(404, client.get("/api/v1/benchmarks/unknown").status_code)

    def test_history_endpoint_filters_and_paginates_sqlite_records(self):
        app = self.create_test_app(dataset_validator=lambda _dataset_id: None)
        store = app.state.history_store
        store.initialize()
        postgres_first = store.save({
            "experiment_id": "order-status-summary",
            "database": "postgres",
            "database_version": "17.12",
            "started_at_utc": "2026-12-15T04:00:00+00:00",
            "summary": {"median_ms": 2.1},
        })
        store.save({
            "experiment_id": "order-status-summary",
            "database": "mysql",
            "database_version": "8.4.8",
            "started_at_utc": "2026-12-15T04:00:01+00:00",
            "summary": {"median_ms": 4.2},
        })
        store.save({
            "experiment_id": "customer-order-totals",
            "database": "postgres",
            "database_version": "17.12",
            "started_at_utc": "2026-12-15T04:00:02+00:00",
            "summary": {"median_ms": 3.3},
        })

        with TestClient(app) as client:
            first_page = client.get("/api/v1/history?limit=2&offset=0")
            second_page = client.get("/api/v1/history?limit=2&offset=2")
            filtered = client.get(
                "/api/v1/history?database=postgres&experiment_id=order-status-summary"
            )

            self.assertEqual(200, first_page.status_code)
            self.assertEqual(2, len(first_page.json()["items"]))
            self.assertEqual(1, len(second_page.json()["items"]))
            self.assertEqual(2, second_page.json()["offset"])
            self.assertEqual(
                [postgres_first],
                [item["id"] for item in filtered.json()["items"]],
            )
            self.assertEqual(422, client.get("/api/v1/history?limit=101").status_code)

    def test_worker_capacity_rejects_extra_submissions(self):
        started = threading.Event()
        release = threading.Event()

        def slow_runner(_request):
            started.set()
            release.wait(timeout=3)
            return {"ok": True}

        manager = JobManager(slow_runner, max_in_flight=1)
        app = self.create_test_app(runner=slow_runner, dataset_validator=lambda _dataset_id: None, job_manager=manager)
        try:
            with TestClient(app) as client:
                response = client.post("/api/v1/benchmarks", json=VALID_REQUEST)
                self.assertEqual(202, response.status_code)
                self.assertTrue(started.wait(timeout=1))
                rejected = client.post("/api/v1/benchmarks", json=VALID_REQUEST)
                self.assertEqual(429, rejected.status_code)
                release.set()
        finally:
            release.set()
            manager.close()

    def test_manager_stores_failures_without_exposing_tracebacks(self):
        manager = JobManager(lambda _request: (_ for _ in ()).throw(ValueError("bad run")))
        try:
            job = manager.submit(BenchmarkRequest(**VALID_REQUEST))
            for _ in range(100):
                current = manager.get(job["id"])
                if current["status"] == "failed":
                    break
                time.sleep(0.01)
            self.assertEqual("failed", current["status"])
            self.assertEqual("ValueError: bad run", current["error"])
        finally:
            manager.close()


if __name__ == "__main__":
    unittest.main()
