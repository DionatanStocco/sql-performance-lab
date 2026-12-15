import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import {
  getBenchmarkJob,
  getBenchmarkReport,
  getExperiments,
  getHealth,
  getHistoryReport,
  listHistory,
  submitBenchmark,
} from "./api";
import { barHeight, formatNumber, formatTimestamp } from "./format";
import type { BenchmarkJob, BenchmarkReport, DatabaseName, Experiment, HistoryItem } from "./types";

const PAGE_SIZE = 10;

function App() {
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [selected, setSelected] = useState<BenchmarkReport | null>(null);
  const [database, setDatabase] = useState<DatabaseName>("postgres");
  const [experimentId, setExperimentId] = useState("");
  const [filterDatabase, setFilterDatabase] = useState("");
  const [filterExperiment, setFilterExperiment] = useState("");
  const [datasetId, setDatasetId] = useState("orders-10000-seed-42");
  const [iterations, setIterations] = useState(30);
  const [warmups, setWarmups] = useState(5);
  const [offset, setOffset] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [connected, setConnected] = useState(false);
  const [busy, setBusy] = useState(false);
  const [job, setJob] = useState<BenchmarkJob | null>(null);
  const [error, setError] = useState("");
  const [loadingHistory, setLoadingHistory] = useState(true);

  const refreshHistory = useCallback(async (pageOffset = offset) => {
    setLoadingHistory(true);
    try {
      const page = await listHistory({
        limit: PAGE_SIZE,
        offset: pageOffset,
        database: (filterDatabase || undefined) as DatabaseName | undefined,
        experiment_id: filterExperiment || undefined,
      });
      setHistory(page.items);
      setHasNext(page.items.length === PAGE_SIZE);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load benchmark history.");
    } finally {
      setLoadingHistory(false);
    }
  }, [filterDatabase, filterExperiment, offset]);

  useEffect(() => {
    const checkHealth = () => getHealth().then(setConnected).catch(() => setConnected(false));
    void checkHealth();
    const healthTimer = window.setInterval(checkHealth, 5000);
    getExperiments().then((items) => {
      setExperiments(items);
      setExperimentId((current) => current || items[0]?.id || "");
    }).catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not load experiments."));
    return () => window.clearInterval(healthTimer);
  }, []);

  useEffect(() => { void refreshHistory(offset); }, [offset, filterDatabase, filterExperiment, refreshHistory]);

  async function startBenchmark(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setSelected(null);
    try {
      const submitted = await submitBenchmark({ database, experiment_id: experimentId, dataset_id: datasetId, iterations, warmups });
      setJob(submitted);
      let current = submitted;
      while (current.status === "queued" || current.status === "running") {
        await new Promise((resolve) => window.setTimeout(resolve, 1200));
        current = await getBenchmarkJob(submitted.id);
        setJob(current);
      }
      if (current.status === "failed") throw new Error(current.error || "Benchmark failed.");
      const report = await getBenchmarkReport(submitted.id);
      setSelected(report);
      setOffset(0);
      await refreshHistory(0);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Benchmark request failed.");
    } finally {
      setBusy(false);
    }
  }

  async function openHistory(item: HistoryItem) {
    setError("");
    try { setSelected(await getHistoryReport(item.id)); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not open this report."); }
  }

  const maxRun = useMemo(() => Math.max(0, ...(selected?.runs.map((run) => run.elapsed_ms) ?? [])), [selected]);
  const selectedExperiment = experiments.find((item) => item.id === experimentId);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#top" aria-label="SQL Performance Lab home"><span className="brand-mark" aria-hidden="true"><svg viewBox="0 0 32 32" fill="none"><path d="M6 25.5h20" stroke="#B9F1DF" strokeWidth="1.5" strokeLinecap="round"/><rect x="8" y="17" width="4" height="7" rx="1" fill="#B9F1DF"/><rect x="14" y="13" width="4" height="11" rx="1" fill="#E7FFF5"/><rect x="20" y="9" width="4" height="15" rx="1" fill="#B9F1DF"/><path d="m7.5 14 6-3.5 5 1.5L25 6.5" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/><path d="M20.5 6.5H25V11" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/></svg></span><span>SQL Performance<br />Lab</span></a>
        <div className="side-label">WORKSPACE</div>
        <a className="nav-link active" href="#overview"><span>◫</span> Overview</a>
        <a className="nav-link" href="#history"><span>◷</span> Run history</a>
        <div className="sidebar-bottom"><div className="connection-dot" /><span>Local API</span><strong className={connected ? "online" : "offline"}>{connected ? "Connected" : "Offline"}</strong></div>
        <p className="sidebar-note">A local lab for repeatable database performance experiments.</p>
      </aside>

      <main id="top" className="main-content">
        <header className="topbar"><div className="breadcrumb">Workspace <span>/</span> <b>Overview</b></div><div className={`api-status ${connected ? "is-online" : "is-offline"}`}><i /> API {connected ? "connected" : "not reachable"}</div></header>
        <section id="overview" className="page-heading"><div><div className="eyebrow">DATABASE PERFORMANCE WORKSPACE</div><h1>Benchmark dashboard</h1><p>Run catalogued SQL experiments and review measurements from your local databases.</p></div><span className="local-tag">LOCAL ENVIRONMENT</span></section>

        {error && <div className="alert" role="alert"><span>{error}</span><button onClick={() => setError("")} aria-label="Dismiss error">×</button></div>}

        <div className="workspace-grid">
          <section className="panel run-panel" aria-labelledby="run-title">
            <div className="panel-heading"><div><div className="eyebrow">NEW MEASUREMENT</div><h2 id="run-title">Run a benchmark</h2></div><span className="heading-icon">▶</span></div>
            <form onSubmit={startBenchmark}>
              <label>Database<select value={database} onChange={(e) => setDatabase(e.target.value as DatabaseName)}><option value="postgres">PostgreSQL</option><option value="mysql">MySQL</option><option value="oracle">Oracle</option></select></label>
              <label>Experiment<select value={experimentId} onChange={(e) => setExperimentId(e.target.value)} required>{experiments.map((experiment) => <option key={experiment.id} value={experiment.id}>{experiment.title}</option>)}</select></label>
              {selectedExperiment && <p className="field-hint">{selectedExperiment.problem}</p>}
              <label>Dataset ID<input value={datasetId} onChange={(e) => setDatasetId(e.target.value)} required pattern="orders-[0-9]+-seed--?[0-9]+" /></label>
              <div className="form-row"><label>Measured iterations<input type="number" min={1} max={1000} value={iterations} onChange={(e) => setIterations(Number(e.target.value))} /></label><label>Warm-up runs<input type="number" min={0} max={100} value={warmups} onChange={(e) => setWarmups(Number(e.target.value))} /></label></div>
              <button className="primary-button" disabled={busy || !connected || !experimentId}>{busy ? <><span className="spinner" /> {job?.status === "queued" ? "Queued…" : "Running benchmark…"}</> : "Run benchmark"}<span aria-hidden="true">↗</span></button>
              <p className="form-footnote">Only catalogued, read-only baseline experiments are submitted.</p>
            </form>
          </section>

          <section className="panel results-panel" aria-labelledby="results-title">
            <div className="panel-heading"><div><div className="eyebrow">MEASUREMENT DETAILS</div><h2 id="results-title">{selected ? selected.experiment_title : "Latest result"}</h2></div>{selected && <span className="db-pill">{selected.database}</span>}</div>
            {!selected ? <div className="empty-result"><div className="empty-icon">⌁</div><h3>No result selected</h3><p>Run a benchmark or choose a saved run from history to inspect its measurements.</p><div className="empty-rule" /></div> : <>
              <div className="result-meta"><span>{selected.database_version}</span><span>{formatNumber(selected.dataset_size, 0)} orders · seed {selected.dataset_seed ?? "—"}</span><span>{formatTimestamp(selected.started_at_utc)}</span></div>
              <div className="metric-grid"><Metric label="Median" value={formatNumber(selected.summary.median_ms, 3)} unit="ms" accent /><Metric label="Mean" value={formatNumber(selected.summary.mean_ms, 3)} unit="ms" /><Metric label="Std deviation" value={formatNumber(selected.summary.standard_deviation_ms, 3)} unit="ms" /><Metric label="P95" value={formatNumber(selected.summary.p95_ms, 3)} unit="ms" /><Metric label="Executions / sec" value={formatNumber(selected.summary.executions_per_second, 1)} /></div>
              <div className="chart-heading"><div><b>Measured iterations</b><span>Client elapsed time · milliseconds</span></div><small>{selected.runs.length} samples</small></div>
              <div className="bar-chart" role="img" aria-label={`Elapsed time for ${selected.runs.length} measured iterations`}>
                {selected.runs.map((run, index) => <div className="bar-wrap" key={`${index}-${run.elapsed_ms}`} title={`Run ${index + 1}: ${formatNumber(run.elapsed_ms, 3)} ms`}><div className={`bar ${run.elapsed_ms >= selected.summary.p95_ms ? "bar-tail" : ""}`} style={{ height: `${barHeight(run.elapsed_ms, maxRun)}%` }} /><span className="bar-index">{index + 1}</span></div>)}
              </div>
              <div className="result-foot"><span>{formatNumber(selected.summary.measured_iterations, 0)} measured · {formatNumber(selected.warmup_iterations, 0)} warmups</span><span>{formatNumber(selected.summary.total_rows_returned, 0)} rows returned</span></div>
              <p className="timing-note">{selected.timing_scope} Timeout: {formatNumber(selected.statement_timeout_ms, 0)} ms ({selected.statement_timeout_scope ?? "scope not recorded"}). Cache: {selected.cache_condition}</p>
            </>}
          </section>
        </div>

        <section id="history" className="panel history-panel">
          <div className="history-heading"><div><div className="eyebrow">SAVED LOCALLY</div><h2>Benchmark history</h2><p>Completed API runs stored in the local SQLite history.</p></div><div className="history-filters"><select aria-label="Filter by database" value={filterDatabase} onChange={(e) => { setOffset(0); setFilterDatabase(e.target.value); }}><option value="">All databases</option><option value="postgres">PostgreSQL</option><option value="mysql">MySQL</option><option value="oracle">Oracle</option></select><select aria-label="Filter by experiment" value={filterExperiment} onChange={(e) => { setOffset(0); setFilterExperiment(e.target.value); }}><option value="">All experiments</option>{experiments.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select></div></div>
          <div className="history-table-wrap"><table><thead><tr><th>EXPERIMENT</th><th>DATABASE</th><th>COMPLETED</th><th>MEDIAN</th><th>P95</th><th></th></tr></thead><tbody>
            {loadingHistory ? <tr><td colSpan={6} className="table-message">Loading history…</td></tr> : history.length === 0 ? <tr><td colSpan={6} className="table-message">No saved runs match these filters.</td></tr> : history.map((item) => <tr key={item.id} className={selected?.started_at_utc === item.started_at_utc && selected?.experiment_id === item.experiment_id ? "selected-row" : ""}><td><button className="experiment-link" onClick={() => void openHistory(item)}>{experiments.find((e) => e.id === item.experiment_id)?.title ?? item.experiment_id}<small>{item.dataset_size ?? "—"} orders · seed {item.dataset_seed ?? "—"}</small></button></td><td><span className="db-pill">{item.database}</span><small className="version-cell">{item.database_version}</small></td><td>{formatTimestamp(item.completed_at_utc)}</td><td className="numeric-cell">{formatNumber(item.summary.median_ms, 3)} <small>ms</small></td><td className="numeric-cell">{formatNumber(item.summary.p95_ms, 3)} <small>ms</small></td><td><button className="open-button" onClick={() => void openHistory(item)} aria-label={`Open ${item.experiment_id} run`}>↗</button></td></tr>)}
          </tbody></table></div>
          <div className="pagination"><span>Showing {history.length ? offset + 1 : 0}–{offset + history.length} records</span><div><button disabled={offset === 0 || loadingHistory} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>← Previous</button><button disabled={!hasNext || loadingHistory} onClick={() => setOffset(offset + PAGE_SIZE)}>Next →</button></div></div>
        </section>
        <footer className="footer"><span>SQL Performance Lab</span><span>Local measurements · cache state uncontrolled</span></footer>
      </main>
    </div>
  );
}

function Metric({ label, value, unit, accent = false }: { label: string; value: string; unit?: string; accent?: boolean }) {
  return <div className={`metric-card ${accent ? "metric-accent" : ""}`}><span>{label}</span><strong>{value}<small>{unit}</small></strong></div>;
}

export default App;
