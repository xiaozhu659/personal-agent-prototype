from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest


PROTOTYPE = Path(__file__).resolve().parents[4]
OPEN_AGENT = Path(__file__).resolve().parents[2]
V15 = Path(__file__).resolve().parents[1]
for path in (PROTOTYPE, OPEN_AGENT, V15):
    sys.path.insert(0, str(path))

from persona import DATASET_PATH, PERSONA_PATH, load_dataset, load_persona
from run_dev import build_plan


class V15SyntheticPersonaTests(unittest.TestCase):
    def test_persona_is_complete_synthetic_and_internally_consistent(self):
        persona, records = load_persona(PERSONA_PATH)

        self.assertTrue(persona["synthetic_only"])
        self.assertEqual(persona["persona_id"], "V15-SYNTHETIC-PERSONA-001")
        self.assertEqual(persona["record_count"], 32)
        self.assertEqual(len(records), 32)
        self.assertEqual(
            set(persona["coverage"]),
            {
                "lighting",
                "sound",
                "cleaning",
                "temperature_and_air",
                "visitors_and_privacy",
                "appliances",
                "safety_and_rules",
                "social_reciprocity",
            },
        )
        self.assertTrue(
            all(
                record.record.status == "用户确认"
                and record.record.scene.startswith("大学同居室友")
                for record in records.values()
            )
        )

    def test_every_persona_record_is_exercised_by_a_new_synthetic_case(self):
        data, records, reuse_issues = load_dataset(DATASET_PATH)
        required_ids = {
            evidence_id
            for case in data["cases"]
            for evidence_id in case["required_evidence_ids"]
        }

        self.assertEqual(len(data["cases"]), 36)
        self.assertEqual(len(data["condition_probes"]), 4)
        self.assertEqual(data["_source_bound_fact_count"], 36)
        self.assertEqual(required_ids, set(records))
        self.assertEqual(reuse_issues, [])

    def test_dry_run_plan_has_no_profile_gap_or_real_profile_access(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ledger = root / "v15_attribution_test_budget_ledger.json"
            plan = build_plan(DATASET_PATH, ledger, appdata=root)

        self.assertEqual(plan["persona_records"], 32)
        self.assertEqual(plan["case_count"], 36)
        self.assertEqual(plan["source_bound_fact_count"], 36)
        self.assertEqual(plan["profile_gap_items"], 0)
        self.assertIn("isolated synthetic persona only", plan["run_policy"])
        self.assertIn("no real profile", plan["run_policy"])
        self.assertEqual(plan["maximum_request_count"], 108)
        self.assertTrue(plan["within_cumulative_budget"])

    def test_committed_json_has_no_real_profile_provenance(self):
        persona = json.loads(PERSONA_PATH.read_text(encoding="utf-8"))

        for entry in persona["entries"]:
            provenance = entry["provenance"]
            self.assertEqual(provenance["kind"], "synthetic")
            self.assertFalse(provenance["real_profile"])
            self.assertFalse(provenance["third_party_data"])


if __name__ == "__main__":
    unittest.main()
