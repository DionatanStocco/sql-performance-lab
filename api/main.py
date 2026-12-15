"""Local FastAPI service for catalogued baseline benchmark execution."""

from __future__ import annotations

import concurrent.futures
import json
import re
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Literal, Optional

from fastapi import FastAPI, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field

from api.history import HistoryStore
from scripts.benchmark import BenchmarkError, load_env, run_benchmark
from scripts.load_data import read_manifest
from scripts.run_baselines import PROJECT_ROOT, load_catalog, verify_dataset_loaded


DatabaseName = Literal["postgres", "mysql", "oracle"]
DATASET_ID_PATTERN = r"^orders-[0-9]+-seed--?[0-9]+$"
MAX_IN_FLIGHT_JOBS = 2
MAX_RETAINED_JOBS = 100


class BenchmarkRequest(BaseModel):
    """A catalogued baseline request; arbitrary SQL is intentionally not accepted."""

    model_config = ConfigDict(extra="forbid")

    database: DatabaseName
    experiment_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9-]*$")
    dataset_id: str = Field(min_length=1, max_length=100, pattern=DATASET_ID_PATTERN)
    iterations: int = Field(default=30, ge=1, le=1000)
    warmups: int = Field(default=5, ge=0, le=100)
    timeout_ms: int = Field(default=30_000, ge=0, le=600_000)


class JobView(BaseModel):
    id: str
    status: Literal["queued", "running", "completed", "failed"]
    created_at: str
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    history_id: Optional[str] = None
    request: BenchmarkRequest
    error: Optional[str] = None


class JobManager:
    """Bounded in-process execution manager; job state is lost when the API stops."""

    def __init__(
        self,
        runner: Callable[[BenchmarkRequest], Dict[str, Any]],
        *,
        max_in_flight: int = MAX_IN_FLIGHT_JOBS,
        max_retained: int = MAX_RETAINED_JOBS,
        history_store: Optional[HistoryStore] = None,
    ) -> None:
        self._runner = runner
        self._max_in_flight = max_in_flight
        self._max_retained = max_retained
        self._history_store = history_store
        self._lock = threading.Lock()
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._order = []
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=max_in_flight)

    def submit(self, request: BenchmarkRequest) -> Optional[Dict[str, Any]]:
        with self._lock:
            active = sum(job["status"] in ("queued", "running") for job in self._jobs.values())
            if active >= self._max_in_flight:
                return None
            job_id = uuid.uuid4().hex
            now = datetime.now(timezone.utc).isoformat()
            job = {
                "id": job_id,
                "status": "queued",
                "created_at": now,
                "started_at": None,
                "finished_at": None,
                "request": request.model_dump(),
                "result": None,
                "history_id": None,
                "error": None,
            }
            self._jobs[job_id] = job
            self._order.append(job_id)
            self._prune()
            self._executor.submit(self._execute, job_id, request)
            return self._public_view(job)

    def _execute(self, job_id: str, request: BenchmarkRequest) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job["status"] = "running"
            job["started_at"] = datetime.now(timezone.utc).isoformat()
        try:
            result = self._runner(request)
            history_id = self._history_store.save(result) if self._history_store is not None else None
        except Exception as error:
            message = "%s: %s" % (type(error).__name__, str(error).replace("\r", " ").replace("\n", " "))
            with self._lock:
                job = self._jobs.get(job_id)
                if job is not None:
                    job["status"] = "failed"
                    job["error"] = message[:500]
                    job["finished_at"] = datetime.now(timezone.utc).isoformat()
            return
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                job["status"] = "completed"
                job["history_id"] = history_id
                job["result"] = result
                job["finished_at"] = datetime.now(timezone.utc).isoformat()

    def _prune(self) -> None:
        while len(self._order) > self._max_retained:
            removable = next(
                (
                    job_id for job_id in self._order
                    if self._jobs.get(job_id, {}).get("status") not in ("queued", "running")
                ),
                None,
            )
            if removable is None:
                break
            self._order.remove(removable)
            self._jobs.pop(removable, None)

    @staticmethod
    def _public_view(job: Dict[str, Any]) -> Dict[str, Any]:
        return {
            key: job[key]
            for key in ("id", "status", "created_at", "started_at", "finished_at", "history_id", "request", "error")
        }

    def get(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            job = self._jobs.get(job_id)
            return self._public_view(job) if job else None

    def get_result(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job["status"] != "completed":
                return None
            history_id = job.get("history_id")
            result = job.get("result")
        if history_id and self._history_store is not None:
            return self._history_store.get_run(history_id)
        return result

    def close(self) -> None:
        self._executor.shutdown(wait=True, cancel_futures=False)


def resolve_dataset(dataset_id: str) -> Path:
    if not re.fullmatch(DATASET_ID_PATTERN, dataset_id):
        raise ValueError("dataset_id must identify a generated orders dataset.")
    generated_root = (PROJECT_ROOT / "data" / "generated").resolve()
    dataset_dir = (generated_root / dataset_id).resolve()
    if dataset_dir.parent != generated_root or not dataset_dir.is_dir():
        raise ValueError("Generated dataset was not found: %s" % dataset_id)
    return dataset_dir


def validate_dataset(dataset_id: str) -> None:
    read_manifest(resolve_dataset(dataset_id))


def execute_baseline(request: BenchmarkRequest) -> Dict[str, Any]:
    catalog = load_catalog()
    experiment = next((item for item in catalog if item["id"] == request.experiment_id), None)
    if experiment is None:
        raise ValueError("Unknown baseline experiment: %s" % request.experiment_id)
    manifest = read_manifest(resolve_dataset(request.dataset_id))
    values = load_env()
    verify_dataset_loaded(request.database, values, manifest)
    result = run_benchmark(
        request.database,
        experiment["sql"],
        values,
        iterations=request.iterations,
        warmups=request.warmups,
        timeout_ms=request.timeout_ms,
        query_label=experiment["id"],
        dataset_size=int(manifest["requested_orders"]),
        dataset_seed=int(manifest["seed"]),
    )
    result["experiment_id"] = experiment["id"]
    result["experiment_title"] = experiment["title"]
    result["experiment_problem"] = experiment["problem"]
    return result


def create_app(
    *,
    runner: Optional[Callable[[BenchmarkRequest], Dict[str, Any]]] = None,
    dataset_validator: Optional[Callable[[str], None]] = None,
    job_manager: Optional[JobManager] = None,
    history_store: Optional[HistoryStore] = None,
) -> FastAPI:
    store = history_store or HistoryStore()
    manager = job_manager or JobManager(runner or execute_baseline, history_store=store)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        store.initialize()
        try:
            yield
        finally:
            manager.close()

    app = FastAPI(
        title="SQL Performance Lab API",
        description="Start and inspect catalogued local baseline benchmark jobs.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.job_manager = manager
    app.state.history_store = store
    validate_dataset_id = dataset_validator or validate_dataset

    @app.get("/health", tags=["service"])
    def health() -> Dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/experiments", tags=["experiments"])
    def experiments() -> Dict[str, Any]:
        return {
            "items": [
                {"id": item["id"], "title": item["title"], "problem": item["problem"]}
                for item in load_catalog()
            ]
        }

    @app.post("/api/v1/benchmarks", response_model=JobView, status_code=status.HTTP_202_ACCEPTED, tags=["benchmarks"])
    def submit_benchmark(request: BenchmarkRequest) -> Dict[str, Any]:
        if request.experiment_id not in {item["id"] for item in load_catalog()}:
            raise HTTPException(status_code=422, detail="Unknown baseline experiment_id.")
        try:
            validate_dataset_id(request.dataset_id)
        except (OSError, ValueError, BenchmarkError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        job = manager.submit(request)
        if job is None:
            raise HTTPException(status_code=429, detail="Benchmark worker capacity is full; retry after a job finishes.")
        return job

    @app.get("/api/v1/benchmarks/{job_id}", response_model=JobView, tags=["benchmarks"])
    def benchmark_status(job_id: str) -> Dict[str, Any]:
        job = manager.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Benchmark job not found.")
        return job

    @app.get("/api/v1/benchmarks/{job_id}/result", tags=["benchmarks"])
    def benchmark_result(job_id: str) -> Dict[str, Any]:
        job = manager.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Benchmark job not found.")
        if job["status"] == "failed":
            raise HTTPException(status_code=409, detail=job["error"] or "Benchmark job failed.")
        if job["status"] != "completed":
            raise HTTPException(status_code=409, detail="Benchmark job has not completed.")
        result = manager.get_result(job_id)
        return result or {}

    @app.get("/api/v1/history", tags=["history"])
    def benchmark_history(
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        database: Optional[DatabaseName] = Query(default=None),
        experiment_id: Optional[str] = Query(default=None, min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9-]*$"),
    ) -> Dict[str, Any]:
        return {
            "items": store.list_runs(
                limit=limit,
                offset=offset,
                database=database,
                experiment_id=experiment_id,
            ),
            "limit": limit,
            "offset": offset,
        }

    @app.get("/api/v1/history/{run_id}", tags=["history"])
    def benchmark_history_detail(run_id: str) -> Dict[str, Any]:
        report = store.get_run(run_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Benchmark history record not found.")
        return report

    return app


app = create_app()
