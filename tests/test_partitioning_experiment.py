import unittest

from scripts.run_partition_experiment import create_partitioned_sql, make_names, query_for


BOUNDS = ["2020-04-01", "2020-07-01", "2020-10-01", "2021-01-01"]
EXPERIMENT = {
    "id": "orders-by-quarter",
    "query_start": "2020-07-01 00:00:00",
    "query_end": "2020-10-01 00:00:00",
}


class PartitioningExperimentTests(unittest.TestCase):
    def test_temporary_names_are_unique_and_in_the_expected_namespace(self):
        first = make_names()
        second = make_names()
        self.assertNotEqual(first, second)
        self.assertRegex(first[0], r"^lab_orders_heap_[a-f0-9]{12}$")
        self.assertRegex(first[1], r"^lab_orders_part_[a-f0-9]{12}$")

    def test_database_specific_ddl_declares_range_partitioning(self):
        postgres = create_partitioned_sql("postgres", "lab_orders_part_0123456789ab", BOUNDS)
        mysql = create_partitioned_sql("mysql", "lab_orders_part_0123456789ab", BOUNDS)
        oracle = create_partitioned_sql("oracle", "lab_orders_part_0123456789ab", BOUNDS)
        self.assertIn("PARTITION BY RANGE (ordered_at)", postgres[0])
        self.assertIn("PARTITION BY RANGE COLUMNS (ordered_at)", mysql[0])
        self.assertIn("PARTITION BY RANGE (ordered_at)", oracle[0])
        self.assertIn("MAXVALUE", postgres[-1])
        self.assertIn("MAXVALUE", mysql[0])
        self.assertIn("MAXVALUE", oracle[0])

    def test_query_uses_half_open_date_interval_and_guards_table_name(self):
        sql = query_for("lab_orders_heap_0123456789ab", EXPERIMENT)
        self.assertIn("ordered_at >= TIMESTAMP '2020-07-01 00:00:00'", sql)
        self.assertIn("ordered_at < TIMESTAMP '2020-10-01 00:00:00'", sql)
        with self.assertRaises(ValueError):
            query_for("orders", EXPERIMENT)


if __name__ == "__main__":
    unittest.main()
