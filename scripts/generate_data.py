"""Generate reproducible synthetic e-commerce data as CSV files."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import random
import sys
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence


PROJECT_ROOT = Path(__file__).resolve().parents[1]
GENERATOR_VERSION = "1.0.0"
BASE_TIME = datetime(2020, 1, 1, 0, 0, 0)
MAX_PRODUCTS = 100_000
MAX_SUPPLIERS = 5_000

CATEGORY_NAMES = (
    "Audio", "Books", "Cameras", "Computers", "Furniture", "Garden", "Health",
    "Home", "Kitchen", "Lighting", "Mobile", "Office", "Outdoor", "Pets",
    "Shoes", "Sports", "Storage", "Tools", "Toys", "Travel",
)
FIRST_NAMES = (
    "Alex", "Ari", "Casey", "Drew", "Jordan", "Kai", "Morgan", "Noah",
    "Riley", "Sam", "Taylor", "Val",
)
LAST_NAMES = (
    "Avery", "Blake", "Carter", "Ellis", "Franklin", "Hayes", "Lane", "Morgan",
    "Parker", "Reed", "Rivera", "Taylor",
)
PRODUCT_ADJECTIVES = ("Compact", "Everyday", "Premium", "Portable", "Classic", "Modern", "Rugged")
PRODUCT_NOUNS = ("Adapter", "Backpack", "Bottle", "Cable", "Lamp", "Speaker", "Stand", "Tool", "Watch")
ORDER_STATUSES = ("PENDING", "PAID", "FULFILLED", "CANCELLED", "REFUNDED")
PAYMENT_METHODS = ("CARD", "BANK_TRANSFER", "WALLET", "CASH")


class HashingTextWriter:
    """Pass text to a file while calculating the hash of exactly what was written."""

    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()

    def write(self, text: str) -> int:
        self.digest.update(text.encode("utf-8"))
        return self.stream.write(text)


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def counts_for_orders(order_count: int) -> Dict[str, int]:
    """Derive bounded dimension sizes from the requested number of orders."""
    return {
        "customers": max(1, order_count // 4),
        "categories": len(CATEGORY_NAMES),
        "suppliers": min(MAX_SUPPLIERS, max(10, order_count // 200)),
        "products": min(MAX_PRODUCTS, max(10, order_count // 5)),
        "warehouses": 5,
        "inventory": min(MAX_PRODUCTS, max(10, order_count // 5)) * 5,
        "orders": order_count,
    }


def timestamp(rng: random.Random, *, after: Optional[datetime] = None) -> str:
    start = after or BASE_TIME
    seconds = rng.randrange(365 * 24 * 60 * 60)
    return (start + timedelta(seconds=seconds)).strftime("%Y-%m-%d %H:%M:%S")


def money(cents: int) -> str:
    return "%d.%02d" % (cents // 100, cents % 100)


def write_csv(
    output_dir: Path,
    table_name: str,
    headers: Sequence[str],
    rows: Iterable[Sequence[object]],
) -> Dict[str, object]:
    path = output_dir / (table_name + ".csv")
    with path.open("w", encoding="utf-8", newline="") as stream:
        hashing_stream = HashingTextWriter(stream)
        writer = csv.writer(hashing_stream, lineterminator="\n")
        writer.writerow(headers)
        row_count = 0
        for row in rows:
            writer.writerow(row)
            row_count += 1
    return {"rows": row_count, "sha256": hashing_stream.digest.hexdigest()}


def write_order_tables(
    output_dir: Path,
    rng: random.Random,
    order_count: int,
    customer_count: int,
    product_prices: Sequence[int],
) -> Dict[str, Dict[str, object]]:
    headers = {
        "orders": ("order_id", "customer_id", "order_status", "ordered_at", "total_amount", "currency"),
        "order_items": ("order_id", "line_number", "product_id", "quantity", "unit_price", "discount_amount"),
        "payments": (
            "payment_id", "order_id", "amount", "payment_status", "payment_method", "created_at", "settled_at"
        ),
        "shipments": (
            "shipment_id", "order_id", "carrier", "tracking_number", "shipment_status", "shipped_at", "delivered_at"
        ),
        "transaction_history": (
            "transaction_id", "order_id", "event_type", "outcome", "occurred_at", "notes"
        ),
        "audit_logs": ("event_id", "entity_type", "entity_id", "action", "actor", "changed_at", "details"),
    }
    row_counts = {table: 0 for table in headers}
    hash_writers: Dict[str, HashingTextWriter] = {}
    writers = {}

    with ExitStack() as stack:
        for table, columns in headers.items():
            stream = stack.enter_context(
                (output_dir / (table + ".csv")).open("w", encoding="utf-8", newline="")
            )
            hashing_stream = HashingTextWriter(stream)
            hash_writers[table] = hashing_stream
            writers[table] = csv.writer(hashing_stream, lineterminator="\n")
            writers[table].writerow(columns)

        transaction_id = 0
        event_id = 0
        for order_id in range(1, order_count + 1):
            customer_id = rng.randint(1, customer_count)
            order_status = rng.choices(ORDER_STATUSES, weights=(15, 25, 40, 12, 8), k=1)[0]
            ordered_at = timestamp(rng)
            line_count = rng.randint(1, 5)
            item_values = []
            total_cents = 0
            for line_number in range(1, line_count + 1):
                product_id = rng.randint(1, len(product_prices))
                quantity = rng.randint(1, 5)
                unit_price_cents = product_prices[product_id - 1]
                subtotal_cents = quantity * unit_price_cents
                discount_cents = rng.randint(0, subtotal_cents // 5)
                total_cents += subtotal_cents - discount_cents
                item_values.append((product_id, quantity, unit_price_cents, discount_cents))

            writers["orders"].writerow(
                (order_id, customer_id, order_status, ordered_at, money(total_cents), "USD")
            )
            row_counts["orders"] += 1
            for line_number, (product_id, quantity, price_cents, discount_cents) in enumerate(item_values, 1):
                writers["order_items"].writerow(
                    (
                        order_id,
                        line_number,
                        product_id,
                        quantity,
                        money(price_cents),
                        money(discount_cents),
                    )
                )
                row_counts["order_items"] += 1

            if order_status in ("PAID", "FULFILLED"):
                payment_status = "SETTLED"
                settled_at = ordered_at
            elif order_status in ("CANCELLED", "REFUNDED"):
                payment_status = "REFUNDED"
                settled_at = ordered_at
            else:
                payment_status = rng.choice(("PENDING", "FAILED"))
                settled_at = ""
            writers["payments"].writerow(
                (
                    order_id,
                    order_id,
                    money(total_cents),
                    payment_status,
                    rng.choice(PAYMENT_METHODS),
                    ordered_at,
                    settled_at,
                )
            )
            row_counts["payments"] += 1

            if order_status == "FULFILLED":
                shipment_status = "DELIVERED"
                shipped_at = timestamp(rng, after=BASE_TIME + timedelta(days=365))
                delivered_at = timestamp(rng, after=datetime.strptime(shipped_at, "%Y-%m-%d %H:%M:%S"))
            elif order_status == "PAID":
                shipment_status = "SHIPPED"
                shipped_at = timestamp(rng, after=BASE_TIME + timedelta(days=365))
                delivered_at = ""
            elif order_status == "CANCELLED":
                shipment_status = "FAILED"
                shipped_at = ""
                delivered_at = ""
            else:
                shipment_status = "PENDING"
                shipped_at = ""
                delivered_at = ""
            writers["shipments"].writerow(
                (
                    order_id,
                    order_id,
                    "Carrier %02d" % rng.randint(1, 20),
                    "TRACK-%010d" % order_id,
                    shipment_status,
                    shipped_at,
                    delivered_at,
                )
            )
            row_counts["shipments"] += 1

            transaction_id += 1
            writers["transaction_history"].writerow(
                (transaction_id, order_id, "ORDER_CREATED", "SUCCESS", ordered_at, "Synthetic order event")
            )
            transaction_id += 1
            outcome = "FAILED" if order_status == "CANCELLED" else "SUCCESS"
            writers["transaction_history"].writerow(
                (transaction_id, order_id, "PAYMENT_PROCESSED", outcome, ordered_at, "Synthetic payment event")
            )
            row_counts["transaction_history"] += 2

            event_id += 1
            writers["audit_logs"].writerow(
                (
                    event_id,
                    "ORDER",
                    order_id,
                    "CREATED",
                    "synthetic-generator",
                    ordered_at,
                    "Synthetic order record created",
                )
            )
            row_counts["audit_logs"] += 1

    return {
        table + ".csv": {
            "rows": row_counts[table],
            "sha256": hash_writers[table].digest.hexdigest(),
        }
        for table in headers
    }


def generate_dataset(output_dir: Path, order_count: int, seed: int) -> Dict[str, object]:
    if order_count < 1:
        raise ValueError("order_count must be greater than zero")
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError("Output directory already exists: %s" % output_dir)

    output_dir.mkdir(parents=True)
    rng = random.Random(seed)
    counts = counts_for_orders(order_count)
    files: Dict[str, Dict[str, object]] = {}

    files["customers.csv"] = write_csv(
        output_dir,
        "customers",
        ("customer_id", "email", "first_name", "last_name", "customer_status", "created_at"),
        (
            (
                customer_id,
                "customer%07d@example.test" % customer_id,
                rng.choice(FIRST_NAMES),
                rng.choice(LAST_NAMES),
                rng.choice(("ACTIVE", "INACTIVE", "SUSPENDED")),
                timestamp(rng),
            )
            for customer_id in range(1, counts["customers"] + 1)
        ),
    )

    files["categories.csv"] = write_csv(
        output_dir,
        "categories",
        ("category_id", "parent_category_id", "category_name", "description"),
        (
            (
                category_id,
                "" if category_id <= 4 else rng.randint(1, 4),
                name,
                "Synthetic product category: " + name,
            )
            for category_id, name in enumerate(CATEGORY_NAMES, 1)
        ),
    )

    files["suppliers.csv"] = write_csv(
        output_dir,
        "suppliers",
        ("supplier_id", "supplier_name", "contact_email", "created_at"),
        (
            (
                supplier_id,
                "Synthetic Supplier %05d" % supplier_id,
                "supplier%05d@supplier.example.test" % supplier_id,
                timestamp(rng),
            )
            for supplier_id in range(1, counts["suppliers"] + 1)
        ),
    )

    product_prices: List[int] = []

    def products() -> Iterable[Sequence[object]]:
        for product_id in range(1, counts["products"] + 1):
            product_prices.append(rng.randint(100, 500_000))
            yield (
                product_id,
                "SKU-%07d" % product_id,
                "%s %s %07d" % (
                    rng.choice(PRODUCT_ADJECTIVES),
                    rng.choice(PRODUCT_NOUNS),
                    product_id,
                ),
                rng.randint(1, counts["categories"]),
                rng.randint(1, counts["suppliers"]),
                money(product_prices[-1]),
                rng.choice(("ACTIVE", "DISCONTINUED")),
                timestamp(rng),
            )

    files["products.csv"] = write_csv(
        output_dir,
        "products",
        (
            "product_id", "sku", "product_name", "category_id", "supplier_id",
            "unit_price", "product_status", "created_at",
        ),
        products(),
    )

    files["warehouses.csv"] = write_csv(
        output_dir,
        "warehouses",
        ("warehouse_id", "warehouse_code", "warehouse_name", "location"),
        (
            (
                warehouse_id,
                "WH-%03d" % warehouse_id,
                "Synthetic Warehouse %03d" % warehouse_id,
                "Region %s" % chr(64 + warehouse_id),
            )
            for warehouse_id in range(1, counts["warehouses"] + 1)
        ),
    )

    files["inventory.csv"] = write_csv(
        output_dir,
        "inventory",
        ("product_id", "warehouse_id", "quantity_on_hand", "reorder_level", "updated_at"),
        (
            (
                product_id,
                warehouse_id,
                rng.randint(0, 500),
                rng.randint(0, 50),
                timestamp(rng),
            )
            for product_id in range(1, counts["products"] + 1)
            for warehouse_id in range(1, counts["warehouses"] + 1)
        ),
    )

    files.update(
        write_order_tables(
            output_dir,
            rng,
            order_count,
            counts["customers"],
            product_prices,
        )
    )
    for table, file_name in (
        ("customers", "customers.csv"),
        ("categories", "categories.csv"),
        ("suppliers", "suppliers.csv"),
        ("products", "products.csv"),
        ("warehouses", "warehouses.csv"),
        ("inventory", "inventory.csv"),
        ("orders", "orders.csv"),
        ("order_items", "order_items.csv"),
        ("payments", "payments.csv"),
        ("shipments", "shipments.csv"),
        ("transaction_history", "transaction_history.csv"),
        ("audit_logs", "audit_logs.csv"),
    ):
        counts[table] = int(files[file_name]["rows"])

    manifest: Dict[str, object] = {
        "generator_version": GENERATOR_VERSION,
        "python_version": platform.python_version(),
        "seed": seed,
        "requested_orders": order_count,
        "total_rows": sum(counts.values()),
        "row_counts": dict(sorted(counts.items())),
        "files": dict(sorted(files.items())),
    }
    manifest_path = output_dir / "dataset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate reproducible synthetic e-commerce CSV datasets.")
    parser.add_argument("--orders", type=positive_int, default=10_000, help="Number of synthetic orders to generate (default: 10000).")
    parser.add_argument("--seed", type=int, default=42, help="Random seed used for all generated values (default: 42).")
    parser.add_argument("--output", type=Path, help="Output directory (default: data/generated/orders-N-seed-S).")
    args = parser.parse_args(argv)

    output_dir = args.output or PROJECT_ROOT / "data" / "generated" / (
        "orders-%d-seed-%d" % (args.orders, args.seed)
    )
    try:
        manifest = generate_dataset(output_dir, args.orders, args.seed)
    except (OSError, ValueError, FileExistsError) as error:
        print("Dataset generation failed: %s" % error, file=sys.stderr)
        return 1

    print("Dataset written to %s" % output_dir.resolve())
    print("Seed: %d | requested orders: %d | total rows: %d" % (
        args.seed,
        args.orders,
        manifest["total_rows"],
    ))
    for table, count in manifest["row_counts"].items():
        print("  %-20s %d" % (table, count))
    print("Manifest: %s" % (output_dir.resolve() / "dataset_manifest.json"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
