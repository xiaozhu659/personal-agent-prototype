from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest


V8C = Path(__file__).resolve().parents[1]
V8 = V8C.parent / "v8"
V8B = V8C.parent / "v8b"
PROTOTYPE = V8C.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V8B))
sys.path.insert(0, str(V8C))

from fresh_freeze import (
    FRESH_PURPOSE,
    FRESH_VERSION,
    claim_one_shot,
    freeze,
    preflight_freeze,
    verify_freeze,
)


class V8CFreshFreezeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        entries_path = (
            V8 / "cases" / "effect_first_entries_v8.json"
        ).resolve()
        self.fresh_path = self.root / "fresh.json"
        self.fresh_path.write_text(
            json.dumps(
                {
                    "version": FRESH_VERSION,
                    "purpose": FRESH_PURPOSE,
                    "synthetic_only": True,
                    "entries_from": str(entries_path),
                    "cases": [
                        {
                            "id": "V8CF-T-Q01",
                            "group": "unconditional",
                            "question": (
                                "移动电源借到晚饭前，归还时间你会怎么约定？"
                            ),
                            "scenario_facts": [],
                            "draft": {
                                "claims": [
                                    {
                                        "text": (
                                            "充电宝可以借半天，但需要当天归还。"
                                        ),
                                        "evidence_ids": ["V8D-E12"],
                                        "uncertainty": "",
                                        "commitment": False,
                                    }
                                ],
                                "follow_up": None,
                            },
                            "expected_accepted_evidence_ids": ["V8D-E12"],
                            "expected_gap_evidence_ids": [],
                        }
                    ],
                    "condition_probes": [
                        {
                            "id": "V8CF-T-C01",
                            "group": "unconditional",
                            "entry_id": "V8D-E12",
                            "facts": [],
                            "expected": "holds",
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def test_preflight_accepts_distinct_clean_fresh_fixture(self):
        report = preflight_freeze(
            V8C / "cases" / "effect_first_dev_v8c.json",
            self.fresh_path,
        )
        self.assertTrue(report["ready_to_freeze"])
        self.assertEqual(report["fresh"]["cases"], 1)
        comparison_sources = " ".join(
            report["development"]["comparison_sources"]
        )
        self.assertIn("effect_first_dev_v8b.json", comparison_sources)
        self.assertIn("effect_first_fresh_v8b_once.json", comparison_sources)

    def test_freeze_binds_code_dataset_and_entries(self):
        freeze_path = self.root / "freeze.json"
        manifest = freeze(
            development_dataset_path=(
                V8C / "cases" / "effect_first_dev_v8c.json"
            ),
            fresh_dataset_path=self.fresh_path,
            output_path=freeze_path,
        )
        verified = verify_freeze(freeze_path, self.fresh_path)
        self.assertEqual(
            manifest["format"],
            "effect-first-fresh-v8c-freeze-v1",
        )
        self.assertTrue(manifest["one_shot"])
        self.assertEqual(
            manifest["fresh_dataset_sha256"],
            verified["fresh_dataset_sha256"],
        )
        self.assertIn(
            "run_template_extraction.py",
            " ".join(manifest["code_files"]),
        )
        self.assertIn(
            "deepseek_template_extractor.py",
            " ".join(manifest["code_files"]),
        )

    def test_fresh_execution_can_only_be_claimed_once(self):
        freeze_path = self.root / "freeze.json"
        freeze(
            development_dataset_path=(
                V8C / "cases" / "effect_first_dev_v8c.json"
            ),
            fresh_dataset_path=self.fresh_path,
            output_path=freeze_path,
        )
        marker = claim_one_shot(freeze_path, self.fresh_path)
        self.assertEqual(
            marker["fresh_dataset_sha256"],
            verify_freeze(freeze_path, self.fresh_path)[
                "fresh_dataset_sha256"
            ],
        )
        with self.assertRaisesRegex(ValueError, "already consumed"):
            claim_one_shot(freeze_path, self.fresh_path)


if __name__ == "__main__":
    unittest.main()
