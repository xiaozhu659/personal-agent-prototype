import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
from generate import generate_answer
from profile_fields import SCENE
from redlines import RedlineViolation, check_before_send


class RedlineRegressionTests(unittest.TestCase):
    def test_versioned_cases_cover_both_sides_of_the_four_redlines(self):
        data = json.loads((HERE / "cases" / "redline_cases_v3.json").read_text(encoding="utf-8"))
        results = []
        for case in data["cases"]:
            class Adapter:
                def __init__(self):
                    self.calls = 0

                def generate(self, messages, *, max_tokens):
                    self.calls += 1
                    return case["candidate"]

            adapter = Adapter()
            actual = "pass"
            try:
                generate_answer(question=case["question"], scene=SCENE,
                                evidence=case["entries"], adapter=adapter)
            except RedlineViolation:
                actual = "reject_input" if adapter.calls == 0 else "reject_candidate"
            results.append((case["id"], case["expect"], actual))
        failures = [row for row in results if row[1] != row[2]]
        self.assertEqual(failures, [])
        self.assertEqual(len(results), len(data["cases"]))
        self.assertEqual(
            sum(bool(case.get("semantic_review")) for case in data["cases"]),
            6,
        )

    def test_condition_context_is_checked_before_send_for_private_details(self):
        with self.assertRaises(RedlineViolation) as caught:
            check_before_send("宿舍怎样协商？", [],
                              extra_context=["手机号：13812345678"])
        self.assertEqual(caught.exception.code, "PRIVACY")


if __name__ == "__main__":
    unittest.main()
