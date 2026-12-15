export type DatabaseName = "postgres" | "mysql" | "oracle";

export interface Experiment {
  id: string;
  title: string;
  problem: string;
}

export interface BenchmarkJob {
  id: string;
  status: "queued" | "running" | "completed" | "failed";
  history_id: string | null;
  error: string | null;
}

export interface BenchmarkSummary {
  measured_iterations: number;
  min_ms: number;
  max_ms: number;
  mean_ms: number;
  standard_deviation_ms?: number | null;
  median_ms: number;
  p95_ms: number;
  p99_ms: number;
  executions_per_second: number;
  total_rows_returned: number;
  rows_returned_per_second: number;
}

export interface BenchmarkRun {
  elapsed_ms: number;
  rows_returned: number;
}

export interface BenchmarkReport {
  experiment_id: string;
  experiment_title: string;
  database: DatabaseName;
  database_version: string;
  driver_version: string;
  started_at_utc: string;
  dataset_size: number | null;
  dataset_seed: number | null;
  warmup_iterations: number;
  statement_timeout_ms?: number | null;
  statement_timeout_scope?: string | null;
  summary: BenchmarkSummary;
  runs: BenchmarkRun[];
  timing_scope: string;
  cache_condition: string;
}

export interface HistoryItem {
  id: string;
  experiment_id: string;
  database: DatabaseName;
  database_version: string;
  started_at_utc: string;
  completed_at_utc: string;
  dataset_size: number | null;
  dataset_seed: number | null;
  summary: BenchmarkSummary;
}

export interface HistoryPage {
  items: HistoryItem[];
  limit: number;
  offset: number;
}
