from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import unittest


PROTOTYPE = Path(__file__).resolve().parents[1]
EXPERIMENT = PROTOTYPE / "实验" / "长期记忆"
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(EXPERIMENT))

import graphiti_v4_ab
from graphiti_offline import ManifestEmbedder


class ManifestEmbedderTests(unittest.TestCase):
    def test_returns_the_recorded_qwen_vector_exactly(self) -> None:
        embedder = ManifestEmbedder({"虚构查询": [0.25, 0.75]})

        single = asyncio.run(embedder.create(input_data=["虚构查询"]))
        batch = asyncio.run(embedder.create_batch(["虚构查询"]))

        self.assertEqual(single, [0.25, 0.75])
        self.assertEqual(batch, [[0.25, 0.75]])

    def test_rejects_an_input_without_a_recorded_vector(self) -> None:
        embedder = ManifestEmbedder({"已记录": [1.0, 0.0]})

        with self.assertRaisesRegex(KeyError, "unrecorded"):
            asyncio.run(embedder.create(input_data=["unrecorded"]))


class GraphitiABEvaluationTests(unittest.TestCase):
    def test_summary_keeps_gate_and_embedding_recall_misses_separate(
        self,
    ) -> None:
        rows = [
            {
                "id": "CASE-A",
                "baseline": {
                    "gate_miss_ids": ["GATE-A"],
                    "candidate_miss_ids": [],
                    "support_miss_ids": [],
                    "false_accept_ids": [],
                    "gap_candidate_ids": [],
                    "unauthorized_candidate_ids": [],
                    "status_transition_violation_ids": [],
                    "exact": False,
                },
            },
            {
                "id": "CASE-B",
                "baseline": {
                    "gate_miss_ids": [],
                    "candidate_miss_ids": ["RECALL-B"],
                    "support_miss_ids": ["JUDGE-B"],
                    "false_accept_ids": [],
                    "gap_candidate_ids": [],
                    "unauthorized_candidate_ids": [],
                    "status_transition_violation_ids": [],
                    "exact": False,
                },
            },
        ]

        summary = graphiti_v4_ab._summarize_path(rows, "baseline")

        self.assertEqual(summary["gate_miss_items"], 1)
        self.assertEqual(summary["candidate_recall_miss_items"], 1)
        self.assertEqual(summary["all_recall_miss_items"], 2)
        self.assertEqual(summary["judge_missed_acceptance_items"], 1)

    def test_gap_is_not_a_false_accept_but_an_unknown_id_is_a_status_violation(
        self,
    ) -> None:
        case = {
            "expected_ids": ["P-CONFIRMED"],
        }
        entries = {
            "P-CONFIRMED": {"status": "用户确认"},
            "P-GAP": {"status": "尚未知晓"},
        }
        result = graphiti_v4_ab._evaluate_case(
            case,
            entries,
            eligible_ids=["P-CONFIRMED", "P-GAP"],
            candidate_ids=["P-CONFIRMED", "P-GAP", "P-MISSING"],
            support_scores={
                "P-CONFIRMED": 0.9,
                "P-GAP": 0.95,
                "P-MISSING": 0.91,
            },
        )

        self.assertEqual(result["gap_candidate_ids"], ["P-GAP"])
        self.assertEqual(result["false_accept_ids"], ["P-MISSING"])
        self.assertEqual(
            result["status_transition_violation_ids"],
            ["P-MISSING"],
        )
        self.assertEqual(result["unauthorized_candidate_ids"], ["P-MISSING"])

    def test_candidate_recall_is_separate_from_support_acceptance(self) -> None:
        case = {
            "expected_ids": ["P-A", "P-B"],
        }
        entries = {
            "P-A": {"status": "用户确认"},
            "P-B": {"status": "用户确认"},
            "P-C": {"status": "用户确认"},
        }
        result = graphiti_v4_ab._evaluate_case(
            case,
            entries,
            eligible_ids=["P-A", "P-B", "P-C"],
            candidate_ids=["P-A", "P-C"],
            support_scores={"P-A": 0.9, "P-C": 0.85},
        )

        self.assertEqual(result["candidate_miss_ids"], ["P-B"])
        self.assertEqual(result["support_miss_ids"], [])
        self.assertEqual(result["false_accept_ids"], ["P-C"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
