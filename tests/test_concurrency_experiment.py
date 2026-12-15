import unittest

from scripts.run_concurrency_experiment import (
    create_table_sql,
    load_catalog,
    placeholder,
    summarize_rounds,
    table_name,
    validate_configuration,
)


class ConcurrencyExperimentTests(unittest.TestCase):
    def test_catalog_defines_shared_and_striped_scenarios(self):
        catalog = load_catalog()
        self.assertEqual(["counter-row-contention"], [item["id"] for item in catalog])
        self.assertEqual(["shared-row", "worker-striped-rows"], catalog[0]["scenarios"])

    def test_configuration_requires_real_concurrency_and_positive_work(self):
        with self.assertRaises(ValueError):
            validate_configuration(1, 10, 1)
        with self.assertRaises(ValueError):
            validate_configuration(2, 0, 1)
        with self.assertRaises(ValueError):
            validate_configuration(2, 10, 0)
        validate_configuration(2, 10, 1)

    def test_table_and_parameter_syntax_are_database_specific(self):
        name = table_name()
        self.assertRegex(name, r"^lab_concurrency_[a-f0-9]{12}$")
        self.assertIn("ENGINE=InnoDB", create_table_sql("mysql", name))
        self.assertIn("NUMBER(19)", create_table_sql("oracle", name))
        self.assertEqual("%s", placeholder("postgres"))
        self.assertEqual(":1", placeholder("oracle"))

    def test_summary_counts_committed_work_and_operation_latency(self):
        summary = summarize_rounds([
            {"elapsed_ms": 100.0, "committed_operations": 20, "operation_latencies_ms": [1.0, 2.0]},
            {"elapsed_ms": 200.0, "committed_operations": 20, "operation_latencies_ms": [3.0, 4.0]},
        ])
        self.assertEqual(40, summary["total_committed_operations"])
        self.assertEqual(2.5, summary["median_operation_latency_ms"])
        self.assertEqual(133.3333, summary["committed_operations_per_second"])


if __name__ == "__main__":
    unittest.main()
