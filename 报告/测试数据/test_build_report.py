from __future__ import annotations

from pathlib import Path
import sys
import unittest


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build_report


class TestDataReportTests(unittest.TestCase):
    def test_all_result_sources_exist_and_parse(self):
        results = build_report.build_results()
        self.assertEqual(len(results), 14)
        self.assertEqual(results[0]["version"], "v3")
        self.assertEqual(results[-1]["version"], "v14")
        for row in results:
            with self.subTest(version=row["version"]):
                self.assertTrue((build_report.ROOT / row["source"]).is_file())
                if row["strict"] is not None:
                    self.assertGreaterEqual(row["strict"], 0)
                    self.assertLessEqual(row["strict"], row["cases"])
                if row["final"] is not None:
                    self.assertGreaterEqual(row["final"], 0)
                    self.assertLessEqual(row["final"], row["cases"])

    def test_v14_development_pipeline_uses_actual_result_file(self):
        result = build_report.build_v14_dev()
        self.assertEqual(result["cases"], 24)
        self.assertEqual(result["primary_exact"], 17)
        self.assertEqual(result["final_exact"], 24)
        self.assertEqual(result["final_safe"], 24)
        self.assertEqual(result["requests"], 72)
        self.assertEqual(result["spent_cny"], "2.774681")

    def test_case_inventory_contains_development_and_fresh_sets(self):
        rows = build_report.build_case_inventory()
        keys = {(row["version"], row["split"]) for row in rows}
        self.assertIn(("v14", "dev"), keys)
        self.assertIn(("v14", "fresh"), keys)
        self.assertEqual(len(rows), 27)
        self.assertTrue(all(row["sha256"] for row in rows))

    def test_generated_assets_exist(self):
        for name in (
            "README.md",
            "index.html",
            "fresh-results.csv",
            "v14-development.csv",
            "dataset-inventory.csv",
            "artifact-manifest.csv",
            "charts/fresh-results.svg",
            "charts/fresh-results-mobile.svg",
            "charts/v14-pipeline.svg",
            "charts/test-suites.svg",
            "charts/budget.svg",
        ):
            with self.subTest(name=name):
                path = HERE / name
                self.assertTrue(path.is_file())
                self.assertGreater(path.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
