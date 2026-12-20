from __future__ import annotations

from pathlib import Path
import sys
import unittest


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build_report


class TestDataReportTests(unittest.TestCase):
    def test_current_runs_use_actual_result_files(self):
        rows = build_report.build_current_runs()
        self.assertEqual(len(rows), 6)
        self.assertEqual(
            [(row["version"], row["split"]) for row in rows],
            [
                ("v16", "dev"),
                ("v16", "fresh"),
                ("v17", "dev"),
                ("v17", "fresh"),
                ("v19", "dev"),
                ("v19", "fresh"),
            ],
        )
        for row in rows:
            with self.subTest(version=row["version"], split=row["split"]):
                self.assertTrue((build_report.ROOT / row["source"]).is_file())

    def test_v16_fresh_is_failure_closed_without_metrics(self):
        row = build_report.build_current_runs()[1]
        self.assertEqual(row["status"], "失败关闭")
        self.assertEqual(row["items"], 40)
        self.assertIsNone(row["exact"])
        self.assertIsNone(row["false_support"])
        self.assertEqual(row["spent_cny"], "0.176933")

    def test_v19_fresh_current_values(self):
        row = build_report.build_current_runs()[-1]
        self.assertEqual(row["exact"], 22)
        self.assertEqual(row["items"], 22)
        self.assertEqual(row["supported_accepted"], 11)
        self.assertEqual(row["unsupported_rejected"], 11)
        self.assertEqual(row["chain_exact"], 11)
        self.assertEqual(row["probes_exact"], 6)
        self.assertEqual(row["false_support"], 0)
        self.assertEqual(row["missed_support"], 0)
        self.assertEqual(row["grounding"], 0)
        self.assertEqual(row["requests"], 3)
        self.assertEqual(row["spent_cny"], "0.112016")

    def test_current_budget_uses_v19_ledger(self):
        self.assertEqual(build_report.PRODUCTION_TESTS["passed"], 349)
        self.assertEqual(build_report.USED_CNY, "43.434666")
        self.assertEqual(build_report.REMAINING_CNY, "56.565334")
        self.assertAlmostEqual(
            float(build_report.USED_CNY)
            + float(build_report.REMAINING_CNY),
            100.0,
        )

    def test_case_inventory_contains_current_datasets(self):
        rows = build_report.build_case_inventory()
        keys = {(row["version"], row["split"]) for row in rows}
        self.assertIn(("v16", "fresh"), keys)
        self.assertIn(("v17", "fresh"), keys)
        self.assertIn(("v19", "dev"), keys)
        self.assertIn(("v19", "fresh"), keys)
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(row["sha256"] for row in rows))

    def test_historical_results_are_separate_from_current(self):
        rows = build_report.build_historical_results()
        self.assertEqual(rows[0]["version"], "v3")
        self.assertEqual(rows[-1]["version"], "v14")
        self.assertEqual(len(rows), 14)

    def test_generated_assets_exist(self):
        for name in (
            "README.md",
            "index.html",
            "current-results.csv",
            "historical-fresh-results.csv",
            "dataset-inventory.csv",
            "artifact-manifest.csv",
            "charts/current-v19.svg",
            "charts/test-suites.svg",
            "charts/budget.svg",
        ):
            with self.subTest(name=name):
                path = HERE / name
                self.assertTrue(path.is_file())
                self.assertGreater(path.stat().st_size, 0)

    def test_generated_text_has_no_stale_current_claims(self):
        combined = "\n".join(
            (HERE / name).read_text(encoding="utf-8")
            for name in ("README.md", "index.html", "budget.csv")
        )
        self.assertNotIn("342/342", combined)
        self.assertNotIn("30.885347", combined)
        self.assertNotIn("69.114653", combined)
        self.assertIn("349/349", combined)
        self.assertIn("43.434666", combined)
        self.assertIn("v19", combined)


if __name__ == "__main__":
    unittest.main()
