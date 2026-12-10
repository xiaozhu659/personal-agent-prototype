from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROTOTYPE = Path(__file__).resolve().parents[1]
EXPERIMENT = PROTOTYPE / "实验" / "开源分身"
sys.path.insert(0, str(EXPERIMENT))
sys.path.insert(0, str(PROTOTYPE))

import reranker_retrieval_diagnostic as diagnostic
from profile_fields import SCENE, Entry, timestamp
from retrieval import search_entries


def entry(identifier: str, *, status: str = "用户确认") -> Entry:
    return Entry(
        identifier,
        "虚构事项的共同协调方式",
        "偏好",
        status,
        "虚构测试",
        f"TEST-{identifier}",
        timestamp(),
        SCENE,
        "",
        "中",
        "低",
        timestamp(),
        source_scope="仅虚构评测口径测试",
    )


def row(
    identifier: str,
    expected_count: int,
    *,
    exact: bool = False,
    gate_misses: int = 0,
    recall_misses: int = 0,
    judge_misses: int = 0,
    false_positive_ids: tuple[str, ...] = (),
    gap_routed_ids: tuple[str, ...] = (),
) -> dict:
    return {
        "id": identifier,
        "expected_ids": [f"{identifier}-E{index}" for index in range(expected_count)],
        "missed_at_applicability_gate": [
            f"{identifier}-GATE{index}" for index in range(gate_misses)
        ],
        "missed_at_embedding_recall": [
            f"{identifier}-RECALL{index}" for index in range(recall_misses)
        ],
        "missed_at_support_rerank": [
            f"{identifier}-JUDGE{index}" for index in range(judge_misses)
        ],
        "two_stage_outcome": {
            "exact": exact,
            "false_positive_ids": list(false_positive_ids),
            "gap_routed_ids": list(gap_routed_ids),
        },
    }


class RetrievalEvaluationTests(unittest.TestCase):
    def test_gap_is_routed_separately_and_remains_in_search_results(self) -> None:
        gap = entry("EVAL-GAP", status="尚未知晓")
        unexpected = entry("EVAL-FALSE")

        outcome = diagnostic._outcome(
            ["EVAL-DIRECT"], [gap, unexpected],
        )
        results = search_entries(
            [gap], "虚构事项的共同协调方式", retrieval_mode="keyword",
        )

        self.assertEqual(outcome["gap_routed_ids"], [gap.id])
        self.assertEqual(outcome["false_positive_ids"], [unexpected.id])
        self.assertEqual([item.id for item, _score in results], [gap.id])

    def test_four_primary_metrics_and_multi_evidence_rate_are_separate(self) -> None:
        rows = [
            row("A", 2, exact=True),
            row(
                "B", 2, gate_misses=1, judge_misses=1,
                false_positive_ids=("B-EXTRA",),
            ),
            row("C", 2, recall_misses=1, judge_misses=2),
            row(
                "D", 2, false_positive_ids=("D-EXTRA",),
                gap_routed_ids=("D-GAP",),
            ),
            row("E", 2, exact=True),
            row("F", 1, judge_misses=1),
        ]

        summary = diagnostic._evaluation_summary(rows)

        self.assertEqual(
            summary["recall_miss"],
            {
                "items": 2,
                "by_stage": {"applicability_gate": 1, "embedding_top8": 1},
            },
        )
        self.assertEqual(summary["judge_missed_acceptance"]["items"], 4)
        self.assertEqual(
            summary["judge_false_acceptance"], {"cases": 2, "items": 2},
        )
        self.assertEqual(summary["gap_routed"], {"cases": 1, "items": 1})
        self.assertEqual(
            summary["multi_evidence"],
            {
                "reported": True,
                "case_count": 5,
                "exact_cases": 2,
                "pass_rate": 0.4,
            },
        )

    def test_multi_evidence_rate_is_not_reported_below_five_cases(self) -> None:
        rows = [row(str(index), 2, exact=index < 2) for index in range(4)]

        summary = diagnostic._multi_evidence_summary(rows)

        self.assertFalse(summary["reported"])
        self.assertEqual(summary["case_count"], 4)
        self.assertEqual(summary["exact_cases"], 2)
        self.assertIsNone(summary["pass_rate"])


if __name__ == "__main__":
    unittest.main()
