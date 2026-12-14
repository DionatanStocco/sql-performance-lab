"""Integration tests for the local PostgreSQL, MySQL, and Oracle schemas."""

import unittest

from scripts.migrate import apply_migrations, load_env, read_count, run_sql


DATABASES = ("postgres", "mysql", "oracle")
EXPECTED_TABLES = {
    "schema_migrations",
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
}
LARGE_ID = "9000000000000000000"


def table_names_query(database):
    if database == "postgres":
        return (
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name;"
        )
    if database == "mysql":
        return (
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE' ORDER BY table_name;"
        )
    return "SELECT TABLE_NAME FROM USER_TABLES ORDER BY TABLE_NAME;"


class SchemaMigrationIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = load_env()
        apply_migrations(cls.env)

    def test_expected_tables_exist_in_each_database(self):
        for database in DATABASES:
            with self.subTest(database=database):
                result = run_sql(database, table_names_query(database), self.env)
                actual_tables = {
                    line.strip().lower()
                    for line in result.stdout.splitlines()
                    if line.strip()
                }
                self.assertEqual(actual_tables, EXPECTED_TABLES)

    def test_migration_runner_skips_an_applied_version(self):
        messages = apply_migrations(self.env)
        self.assertEqual(len(messages), len(DATABASES))
        self.assertTrue(all("already applied" in message for message in messages))

    def test_check_constraint_rejects_a_negative_customer_id(self):
        sql = (
            "INSERT INTO customers (customer_id, email, first_name, last_name, customer_status) "
            "VALUES (-1, 'schema-check@example.invalid', 'Schema', 'Check', 'ACTIVE');"
        )
        expected_errors = {
            "postgres": "violates check constraint",
            "mysql": "check constraint",
            "oracle": "ora-02290",
        }
        self.assert_constraint_rejected(sql, expected_errors)

    def test_foreign_key_rejects_an_order_for_a_missing_customer(self):
        sql = (
            "INSERT INTO orders (order_id, customer_id, order_status, total_amount, currency) "
            "VALUES (%s, %s, 'PENDING', 1.00, 'USD');"
            % (LARGE_ID, LARGE_ID)
        )
        expected_errors = {
            "postgres": "violates foreign key constraint",
            "mysql": "foreign key constraint fails",
            "oracle": "ora-02291",
        }
        self.assert_constraint_rejected(sql, expected_errors)

    def assert_constraint_rejected(self, sql, expected_errors):
        for database in DATABASES:
            with self.subTest(database=database):
                result = run_sql(database, sql, self.env, check=False)
                output = (result.stdout + "\n" + result.stderr).lower()
                self.assertNotEqual(result.returncode, 0, "Invalid row was unexpectedly accepted")
                self.assertIn(expected_errors[database], output)


if __name__ == "__main__":
    unittest.main()
