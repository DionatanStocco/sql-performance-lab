"""Load a generated CSV dataset into empty local benchmark tables."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.benchmark import BenchmarkError, load_env, open_connection


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TABLES = (
    "categories", "suppliers", "customers", "warehouses", "products", "inventory",
    "orders", "order_items", "payments", "shipments", "transaction_history", "audit_logs",
)
DELETE_ORDER = tuple(reversed(TABLES))
INTEGER_COLUMNS = {
    "category_id", "parent_category_id", "supplier_id", "customer_id", "warehouse_id",
    "product_id", "quantity_on_hand", "reorder_level", "order_id", "line_number",
    "quantity", "payment_id", "shipment_id", "transaction_id", "event_id", "entity_id",
}
DECIMAL_COLUMNS = {"unit_price", "discount_amount", "total_amount", "amount"}


def convert_value(column: str, value: str) -> Any:
    if value == "":
        return None
    if column in INTEGER_COLUMNS:
        return int(value)
    if column in DECIMAL_COLUMNS:
        return Decimal(value)
    if column.endswith("_at") or column == "occurred_at":
        return datetime.fromisoformat(value)
    return value


def read_manifest(data_dir: Path) -> Dict[str, Any]:
    manifest_path = data_dir / "dataset_manifest.json"
    if not manifest_path.is_file():
        raise ValueError("Dataset manifest not found: %s" % manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest.get("row_counts"), dict):
        raise ValueError("Dataset manifest has no row_counts object.")
    for table in TABLES:
        csv_path = data_dir / (table + ".csv")
        if not csv_path.is_file() or table not in manifest["row_counts"]:
            raise ValueError("Dataset is missing %s.csv or its row count." % table)
    return manifest


def rows_from_csv(path: Path) -> Tuple[List[str], Iterable[Tuple[Any, ...]]]:
    stream = path.open("r", encoding="utf-8-sig", newline="")
    reader = csv.DictReader(stream)
    columns = reader.fieldnames or []
    if not columns or any(not re.fullmatch(r"[a-z][a-z0-9_]*", name) for name in columns):
        stream.close()
        raise ValueError("Invalid or missing CSV headers in %s." % path)

    def converted_rows() -> Iterable[Tuple[Any, ...]]:
        try:
            for row in reader:
                yield tuple(convert_value(column, row[column]) for column in columns)
        finally:
            stream.close()

    return columns, converted_rows()


def count_rows(cursor: Any, table: str) -> int:
    cursor.execute("SELECT COUNT(*) FROM %s" % table)
    return int(cursor.fetchone()[0])


def load_dataset(database: str, data_dir: Path, values: Dict[str, str], *, replace: bool = False) -> Dict[str, int]:
    data_dir = data_dir.resolve()
    manifest = read_manifest(data_dir)
    connection, _server_version, _driver_version = open_connection(database, values)
    if database in ("postgres", "mysql"):
        connection.autocommit = False

    cursor = connection.cursor()
    try:
        existing = {table: count_rows(cursor, table) for table in TABLES}
        occupied = {table: count for table, count in existing.items() if count}
        if occupied and not replace:
            raise ValueError(
                "Target tables already contain rows (%s). Use --replace only to replace this project's dataset."
                % ", ".join("%s=%d" % item for item in sorted(occupied.items()))
            )
        if occupied:
            # Break the generated category hierarchy before deleting its rows.
            cursor.execute("UPDATE categories SET parent_category_id = NULL")
            for table in DELETE_ORDER:
                cursor.execute("DELETE FROM %s" % table)

        loaded: Dict[str, int] = {}
        placeholder = ":%d" if database == "oracle" else "%s"
        for table in TABLES:
            columns, rows = rows_from_csv(data_dir / (table + ".csv"))
            if any(not re.fullmatch(r"[a-z][a-z0-9_]*", name) for name in columns):
                raise ValueError("Invalid column name in %s.csv." % table)
            binds = ", ".join(placeholder % (index + 1) if database == "oracle" else placeholder for index in range(len(columns)))
            sql = "INSERT INTO %s (%s) VALUES (%s)" % (table, ", ".join(columns), binds)
            count = 0
            batch: List[Tuple[Any, ...]] = []
            for row in rows:
                batch.append(row)
                if len(batch) >= 1000:
                    cursor.executemany(sql, batch)
                    count += len(batch)
                    batch.clear()
            if batch:
                cursor.executemany(sql, batch)
                count += len(batch)
            expected = int(manifest["row_counts"][table])
            if count != expected:
                raise ValueError("%s.csv contains %d rows; manifest declares %d." % (table, count, expected))
            loaded[table] = count
        connection.commit()
        return loaded
    except Exception as error:
        connection.rollback()
        if isinstance(error, (BenchmarkError, OSError, ValueError)):
            raise
        raise BenchmarkError("%s data load failed: %s: %s" % (database, type(error).__name__, error)) from error
    finally:
        cursor.close()
        connection.close()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Load generated CSV data into the local benchmark database.")
    parser.add_argument("--database", choices=("postgres", "mysql", "oracle"), required=True)
    parser.add_argument("--data", type=Path, required=True, help="Dataset directory containing its manifest and CSV files.")
    parser.add_argument("--replace", action="store_true", help="Replace rows in the project's benchmark tables.")
    args = parser.parse_args(argv)
    try:
        loaded = load_dataset(args.database, args.data, load_env(), replace=args.replace)
    except (BenchmarkError, OSError, ValueError, json.JSONDecodeError) as error:
        print("Dataset load failed: %s" % error, file=sys.stderr)
        return 1
    print("Loaded %d rows into %s." % (sum(loaded.values()), args.database))
    for table, count in loaded.items():
        print("%s: %d" % (table, count))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
