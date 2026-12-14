"""Tests for deterministic synthetic dataset generation."""

import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from scripts.generate_data import generate_dataset


TABLES = (
    "customers",
    "categories",
    "suppliers",
    "products",
    "warehouses",
    "inventory",
    "orders",
    "order_items",
    "payments",
    "shipments",
    "transaction_history",
    "audit_logs",
)


def read_rows(path):
    with path.open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


class DataGeneratorTests(unittest.TestCase):
    def test_same_seed_produces_identical_files_and_manifest(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            first_dir = root / "first"
            second_dir = root / "second"

            first = generate_dataset(first_dir, order_count=32, seed=413)
            second = generate_dataset(second_dir, order_count=32, seed=413)

            self.assertEqual(first, second)
            self.assertEqual(
                (first_dir / "dataset_manifest.json").read_bytes(),
                (second_dir / "dataset_manifest.json").read_bytes(),
            )
            for file_name in first["files"]:
                first_path = first_dir / file_name
                second_path = second_dir / file_name
                self.assertEqual(first_path.read_bytes(), second_path.read_bytes())
                self.assertEqual(
                    hashlib.sha256(first_path.read_bytes()).hexdigest(),
                    first["files"][file_name]["sha256"],
                )

    def test_different_seed_changes_generated_rows(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            first = generate_dataset(root / "seed-1", order_count=32, seed=1)
            second = generate_dataset(root / "seed-2", order_count=32, seed=2)

            differing_files = [
                file_name
                for file_name in first["files"]
                if first["files"][file_name]["sha256"] != second["files"][file_name]["sha256"]
            ]
            self.assertTrue(differing_files)

    def test_counts_and_foreign_key_references_are_consistent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir) / "dataset"
            manifest = generate_dataset(output_dir, order_count=32, seed=42)
            rows = {table: read_rows(output_dir / (table + ".csv")) for table in TABLES}

            self.assertEqual(manifest["requested_orders"], 32)
            self.assertEqual(manifest["row_counts"]["orders"], 32)
            self.assertEqual(manifest["row_counts"]["payments"], 32)
            self.assertEqual(manifest["row_counts"]["shipments"], 32)
            self.assertEqual(manifest["row_counts"]["transaction_history"], 64)
            self.assertEqual(
                manifest["total_rows"],
                sum(manifest["row_counts"].values()),
            )

            for table in TABLES:
                file_name = table + ".csv"
                self.assertEqual(len(rows[table]), manifest["row_counts"][table])
                self.assertEqual(
                    hashlib.sha256((output_dir / file_name).read_bytes()).hexdigest(),
                    manifest["files"][file_name]["sha256"],
                )

            customer_ids = {row["customer_id"] for row in rows["customers"]}
            category_ids = {row["category_id"] for row in rows["categories"]}
            supplier_ids = {row["supplier_id"] for row in rows["suppliers"]}
            product_ids = {row["product_id"] for row in rows["products"]}
            warehouse_ids = {row["warehouse_id"] for row in rows["warehouses"]}
            order_ids = {row["order_id"] for row in rows["orders"]}

            self.assertTrue(all(row["customer_id"] in customer_ids for row in rows["orders"]))
            self.assertTrue(
                all(row["category_id"] in category_ids and row["supplier_id"] in supplier_ids
                    for row in rows["products"])
            )
            self.assertTrue(
                all(row["product_id"] in product_ids and row["warehouse_id"] in warehouse_ids
                    for row in rows["inventory"])
            )
            self.assertTrue(
                all(row["order_id"] in order_ids and row["product_id"] in product_ids
                    for row in rows["order_items"])
            )
            for table in ("payments", "shipments", "transaction_history"):
                self.assertTrue(all(row["order_id"] in order_ids for row in rows[table]))

            emails = [row["email"] for row in rows["customers"]]
            self.assertEqual(len(emails), len(set(emails)))
            self.assertTrue(all(email.endswith("@example.test") for email in emails))

    def test_generator_does_not_overwrite_existing_output(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir) / "existing"
            output_dir.mkdir()
            marker = output_dir / "keep.txt"
            marker.write_text("keep", encoding="utf-8")

            with self.assertRaises(FileExistsError):
                generate_dataset(output_dir, order_count=1, seed=1)

            self.assertEqual(marker.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
