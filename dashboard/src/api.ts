import type {
  BenchmarkJob,
  BenchmarkReport,
  DatabaseName,
  Experiment,
  HistoryPage,
} from "./types";

const API_ROOT = "/api/v1";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json() as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // Keep the HTTP status message when the response body is not JSON.
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export async function getHealth(): Promise<boolean> {
  const health = await requestJson<{ status: string }>("/health");
  return health.status === "ok";
}

export async function getExperiments(): Promise<Experiment[]> {
  const response = await requestJson<{ items: Experiment[] }>(`${API_ROOT}/experiments`);
  return response.items;
}

export async function submitBenchmark(input: {
  database: DatabaseName;
  experiment_id: string;
  dataset_id: string;
  iterations: number;
  warmups: number;
}): Promise<BenchmarkJob> {
  return requestJson<BenchmarkJob>(`${API_ROOT}/benchmarks`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function getBenchmarkJob(jobId: string): Promise<BenchmarkJob> {
  return requestJson<BenchmarkJob>(`${API_ROOT}/benchmarks/${encodeURIComponent(jobId)}`);
}

export async function getBenchmarkReport(jobId: string): Promise<BenchmarkReport> {
  return requestJson<BenchmarkReport>(`${API_ROOT}/benchmarks/${encodeURIComponent(jobId)}/result`);
}

export async function listHistory(options: {
  limit: number;
  offset: number;
  database?: DatabaseName;
  experiment_id?: string;
}): Promise<HistoryPage> {
  const query = new URLSearchParams({ limit: String(options.limit), offset: String(options.offset) });
  if (options.database) query.set("database", options.database);
  if (options.experiment_id) query.set("experiment_id", options.experiment_id);
  return requestJson<HistoryPage>(`${API_ROOT}/history?${query.toString()}`);
}

export async function getHistoryReport(historyId: string): Promise<BenchmarkReport> {
  return requestJson<BenchmarkReport>(`${API_ROOT}/history/${encodeURIComponent(historyId)}`);
}
