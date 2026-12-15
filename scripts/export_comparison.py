"""Compare compatible experiment reports and export JSON, CSV, and Markdown."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATABASES = {"postgres", "mysql", "oracle"}
SUMMARY_KEYS = {
    "mean_ms", "median_ms", "p95_ms", "p99_ms", "mean_round_elapsed_ms",
    "median_operation_latency_ms", "p95_operation_latency_ms", "p99_operation_latency_ms",
}
COMPATIBILITY_KEYS = ("dataset_size", "dataset_seed", "workers", "operations_per_worker", "rounds_per_scenario")


def _case_label(path: Tuple[str, ...], container: Dict[str, Any]) -> Optional[str]:
    for key in ("query_label", "label"):
        value = container.get(key)
        if isinstance(value, str) and value:
            return value
    return path[-1] if path else None


def extract_cases(report: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    cases: Dict[str, Dict[str, Any]] = {}

    def visit(value: Any, path: Tuple[str, ...] = ()) -> None:
        if isinstance(value, dict):
            summary = value.get("summary")
            if isinstance(summary, dict) and SUMMARY_KEYS.intersection(summary):
                label = _case_label(path, value)
                if label is None:
                    raise ValueError("Could not determine a query/scenario label for a report summary.")
                if label in cases:
                    raise ValueError("Duplicate summary label in one report: %s" % label)
                cases[label] = summary
                return
            for key, child in value.items():
                visit(child, path + (str(key),))

    visit(report)
    if not cases:
        raise ValueError("Report contains no supported benchmark summary.")
    return cases


def experiment_id(report: Dict[str, Any], cases: Dict[str, Dict[str, Any]]) -> str:
    value = report.get("experiment_id")
    if value:
        return str(value)
    query_label = report.get("query_label")
    if query_label:
        return str(query_label).split(":", 1)[0]
    return next(iter(cases)).split(":", 1)[0]


def _metric(summary: Dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in summary:
            return summary[key]
    return None


def normalize_case(
    report: Dict[str, Any], label: str, summary: Dict[str, Any], source: Path
) -> Dict[str, Any]:
    if "mean_ms" in summary:
        mean_source = "mean_ms"
    else:
        mean_source = "mean_round_elapsed_ms"
    if "median_ms" in summary:
        median_source = "median_ms"
    else:
        median_source = "median_operation_latency_ms"
    if "executions_per_second" in summary:
        throughput_source = "executions_per_second"
    else:
        throughput_source = "committed_operations_per_second"
    work_source = next(
        (key for key in ("total_rows_returned", "total_rows_processed", "total_committed_operations") if key in summary),
        None,
    )
    sample_count = _metric(summary, "measured_iterations", "rounds")
    database = report.get("database")
    if database not in DATABASES:
        raise ValueError("Unsupported or missing database name in %s." % source.name)
    return {
        "experiment_id": experiment_id(report, extract_cases(report)),
        "case_label": label,
        "database": database,
        "database_version": report.get("database_version"),
        "driver_version": report.get("driver_version"),
        "sample_count": sample_count,
        "mean_elapsed_ms": _metric(summary, mean_source),
        "mean_metric_source": mean_source,
        "median_latency_ms": _metric(summary, median_source),
        "median_metric_source": median_source,
        "p95_latency_ms": _metric(summary, "p95_ms", "p95_operation_latency_ms"),
        "p99_latency_ms": _metric(summary, "p99_ms", "p99_operation_latency_ms"),
        "throughput": _metric(summary, throughput_source),
        "throughput_metric": throughput_source,
        "work_units": summary.get(work_source) if work_source else None,
        "work_units_metric": work_source,
        "dataset_size": report.get("dataset_size"),
        "dataset_seed": report.get("dataset_seed"),
        "source_report": source.name,
    }


def _context_value(report: Dict[str, Any], key: str) -> Any:
    if key in report:
        return report[key]
    results = report.get("results")
    if isinstance(results, dict) and key in results:
        return results[key]
    return None


def compare_reports(paths: Sequence[Path], case_label: Optional[str] = None) -> Dict[str, Any]:
    if len(paths) < 2:
        raise ValueError("Provide reports from at least two different databases.")
    loaded = []
    for path in paths:
        try:
            report = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError("Could not read report %s: %s" % (path, error)) from error
        if not isinstance(report, dict):
            raise ValueError("Report root must be a JSON object: %s" % path)
        cases = extract_cases(report)
        loaded.append((path, report, cases))

    databases = [report.get("database") for _path, report, _cases in loaded]
    if any(database not in DATABASES for database in databases):
        raise ValueError("Every input must contain a supported database field.")
    if len(set(databases)) != len(databases):
        raise ValueError("Provide at most one report per database.")
    ids = {experiment_id(report, cases) for _path, report, cases in loaded}
    if len(ids) != 1:
        raise ValueError("Reports describe different experiments: %s" % ", ".join(sorted(ids)))

    case_sets = [set(cases) for _path, _report, cases in loaded]
    if case_label:
        if any(case_label not in labels for labels in case_sets):
            raise ValueError("Case label '%s' must appear in every input report." % case_label)
        selected_labels = [case_label]
    else:
        if any(labels != case_sets[0] for labels in case_sets[1:]):
            raise ValueError("Input reports contain different case labels; select a shared case with --case.")
        selected_labels = sorted(case_sets[0])

    for key in COMPATIBILITY_KEYS:
        observed = {_context_value(report, key) for _path, report, _cases in loaded}
        if len(observed) > 1:
            raise ValueError("Reports have different %s values; use matching experiment configurations." % key)
    for label in selected_labels:
        counts = {
            cases[label].get("measured_iterations", cases[label].get("rounds"))
            for _path, _report, cases in loaded
        }
        if len(counts) > 1:
            raise ValueError("Reports have different sample counts for '%s'." % label)

    measurements = []
    for label in selected_labels:
        case_measurements = [
            normalize_case(report, label, cases[label], path)
            for path, report, cases in loaded
        ]
        for metric_key in ("mean_metric_source", "median_metric_source", "throughput_metric", "work_units_metric"):
            observed = {item[metric_key] for item in case_measurements}
            if len(observed) > 1:
                raise ValueError("Reports use different %s metrics for '%s'." % (metric_key, label))
        measurements.extend(case_measurements)
    return {
        "comparison_version": 1,
        "experiment_id": next(iter(ids)),
        "case_labels": selected_labels,
        "databases": sorted(set(databases)),
        "configuration_match": True,
        "measurements": measurements,
        "interpretation": (
            "Descriptive comparison of the supplied local runs. Hardware, database configuration, cache state, "
            "and container scheduling may differ; values do not establish a universal database ranking."
        ),
        "source_reports": [path.name for path, _report, _cases in loaded],
    }


CSV_FIELDS = (
    "experiment_id", "case_label", "database", "database_version", "driver_version", "sample_count",
    "mean_elapsed_ms", "mean_metric_source", "median_latency_ms", "median_metric_source",
    "p95_latency_ms", "p99_latency_ms", "throughput", "throughput_metric", "work_units",
    "work_units_metric", "dataset_size", "dataset_seed", "source_report",
)


def _markdown(report: Dict[str, Any]) -> str:
    columns = (
        ("Database", "database"),
        ("Version", "database_version"),
        ("Case", "case_label"),
        ("Mean elapsed (ms)", "mean_elapsed_ms"),
        ("Median latency (ms)", "median_latency_ms"),
        ("P95 (ms)", "p95_latency_ms"),
        ("P99 (ms)", "p99_latency_ms"),
        ("Throughput", "throughput"),
        ("Throughput metric", "throughput_metric"),
    )
    lines = ["# Cross-database comparison", "", "Experiment: `%s`" % report["experiment_id"], ""]
    lines.append("| " + " | ".join(title for title, _key in columns) + " |")
    lines.append("| " + " | ".join("---" for _title, _key in columns) + " |")
    for row in report["measurements"]:
        cells = []
        for _title, key in columns:
            value = row.get(key)
            rendered = "" if value is None else str(value)
            cells.append(rendered.replace("|", "\\|"))
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend(["", report["interpretation"], ""])
    return "\n".join(lines)


def write_exports(report: Dict[str, Any], output_base: Path) -> Tuple[Path, Path, Path]:
    output_base = output_base.resolve()
    output_base.parent.mkdir(parents=True, exist_ok=True)
    outputs = (output_base.with_suffix(".json"), output_base.with_suffix(".csv"), output_base.with_suffix(".md"))
    existing = [str(path) for path in outputs if path.exists()]
    if existing:
        raise FileExistsError("Refusing to overwrite existing exports: %s" % ", ".join(existing))
    with outputs[0].open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")
    with outputs[1].open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(report["measurements"])
    with outputs[2].open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(_markdown(report))
    return outputs


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Compare compatible JSON experiment reports and export JSON, CSV, and Markdown.")
    parser.add_argument("--reports", type=Path, nargs="+", required=True, help="One JSON report per database.")
    parser.add_argument("--case", help="Select a shared query/scenario label when reports contain multiple variants.")
    parser.add_argument("--output", type=Path, required=True, help="Output base path; .json, .csv, and .md are created.")
    args = parser.parse_args(argv)
    try:
        comparison = compare_reports(args.reports, args.case)
        outputs = write_exports(comparison, args.output)
    except (OSError, ValueError, TypeError) as error:
        print("Comparison export failed: %s" % error, file=sys.stderr)
        return 1
    print("Comparison exports written:")
    for output in outputs:
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
