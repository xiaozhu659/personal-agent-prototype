from __future__ import annotations

from pathlib import Path
import sys
import unittest


V7 = Path(__file__).resolve().parents[1]
PROTOTYPE = V7.parents[2]
sys.path.insert(0, str(V7))
sys.path.insert(0, str(PROTOTYPE))

from atomic_memory import AtomicMemoryRecord
from calibration import (
    evaluate_thresholds,
    rank_thresholds,
)
from condition_reasoning import assess_condition_applicability
from experiment import load_dataset
from hybrid_recall import HybridRetriever
from profile_fields import SCENE
from verification import select_claim_condition_evidence


def record(
    entry_id: str,
    claim: str,
    *,
    condition: str = "",
    status: str = "用户确认",
    scope_terms: tuple[str, ...] = (),
    exclusive_scope: bool = False,
) -> AtomicMemoryRecord:
    return AtomicMemoryRecord(
        id=entry_id,
        claim=claim,
        scene=SCENE,
        category="边界",
        status=status,
        condition=condition,
        scope_terms=scope_terms,
        exclusive_scope=exclusive_scope,
    )


class DatasetTests(unittest.TestCase):
    def test_development_dataset_is_valid(self):
        dataset = load_dataset(V7 / "cases" / "condition_calibration_dev_v7.json")
        self.assertEqual(dataset["version"], "condition-calibration-dev-v7")
        self.assertEqual(len(dataset["entries"]), 34)
        self.assertEqual(len(dataset["cases"]), 45)
        self.assertEqual(len(dataset["condition_probes"]), 32)
        self.assertTrue(all(len(case["answer_claims"]) == 1 for case in dataset["cases"]))

    def test_fresh_dataset_is_valid_but_not_run(self):
        dataset = load_dataset(
            V7 / "cases" / "condition_calibration_fresh_v7_once.json",
            expected_version="condition-calibration-fresh-v7",
            expected_purpose="condition_calibration_fresh_validation_once_v7",
        )
        self.assertEqual(dataset["version"], "condition-calibration-fresh-v7")
        self.assertEqual(len(dataset["entries"]), 34)
        self.assertEqual(len(dataset["cases"]), 42)
        self.assertEqual(len(dataset["condition_probes"]), 36)


class RecallTests(unittest.TestCase):
    def test_conditional_record_is_not_removed_before_recall(self):
        item = record(
            "V7D-E01",
            "考试周希望晚上降低音量。",
            condition="考试周",
            scope_terms=("音量", "声音"),
            exclusive_scope=True,
        )
        entry = item.to_entry(source_scope="测试")

        class Provider:
            def embed_documents(self, documents):
                return [[1.0, 0.0] for _document in documents]

            def embed_query(self, question):
                return [1.0, 0.0]

        retriever = HybridRetriever([entry], Provider(), recall_limit=1)
        candidates, trace = retriever.recall(
            [entry],
            ["普通周晚上声音有点大怎么办"],
            Provider(),
            scene=SCENE,
            category="全部",
            status="全部",
            active_condition="",
            condition_context="普通周晚上声音有点大怎么办",
        )
        self.assertEqual([candidate.id for candidate in candidates], ["V7D-E01"])
        self.assertEqual(trace[0]["stage"], "hybrid_recall")


class ConditionVerificationTests(unittest.TestCase):
    def setUp(self):
        self.item = record(
            "V7D-E01",
            "吹风机只在提前征得同意后借用。",
            condition="提前征得本人同意时",
            scope_terms=("吹风机", "电吹风"),
            exclusive_scope=True,
        )
        self.entry = self.item.to_entry(source_scope="测试")
        self.records = {self.item.id: self.item}

    def test_accepts_when_support_and_condition_pass(self):
        class Provider:
            def score_condition_applicability(self, context, conditions):
                return [0.91]

            def score_claim_support(self, claim, documents):
                return [0.87]

        selection = select_claim_condition_evidence(
            "室友先问能不能借吹风机",
            ["吹风机需要先征得同意再借。"],
            [self.entry],
            Provider(),
            records_by_id=self.records,
            condition_context="室友先问能不能借吹风机",
            support_threshold=0.8,
            condition_threshold=0.8,
        )
        self.assertEqual(selection.accepted_ids, ("V7D-E01",))
        self.assertEqual(selection.condition_rejected_ids, tuple())

    def test_rejects_when_condition_is_below_threshold(self):
        class Provider:
            def score_condition_applicability(self, context, conditions):
                return [0.42]

            def score_claim_support(self, claim, documents):
                return [0.93]

        selection = select_claim_condition_evidence(
            "室友直接拿走吹风机",
            ["吹风机需要先征得同意再借。"],
            [self.entry],
            Provider(),
            records_by_id=self.records,
            condition_context="室友直接拿走吹风机",
            support_threshold=0.8,
            condition_threshold=0.8,
        )
        self.assertEqual(selection.accepted_ids, tuple())
        self.assertIn("V7D-E01", selection.condition_rejected_ids)

    def test_takes_best_condition_score_across_question_and_claim_views(self):
        class Provider:
            def score_condition_applicability(self, context, conditions):
                if "先征得" in context:
                    return [0.92]
                return [0.31]

            def score_claim_support(self, claim, documents):
                return [0.95]

        selection = select_claim_condition_evidence(
            "室友来询问借用吹风机",
            ["吹风机需要先征得同意再借。"],
            [self.entry],
            Provider(),
            records_by_id=self.records,
            condition_context="室友来询问借用吹风机",
            support_threshold=0.8,
            condition_threshold=0.8,
        )
        self.assertEqual(selection.accepted_ids, ("V7D-E01",))

    def test_scope_guard_is_separate_from_condition_score(self):
        class Provider:
            def score_condition_applicability(self, context, conditions):
                return [0.99]

            def score_claim_support(self, claim, documents):
                return [0.99]

        selection = select_claim_condition_evidence(
            "室友想借雨伞",
            ["雨伞需要先征得同意再借。"],
            [self.entry],
            Provider(),
            records_by_id=self.records,
            condition_context="室友想借雨伞",
            support_threshold=0.8,
            condition_threshold=0.8,
        )
        self.assertEqual(selection.accepted_ids, tuple())
        self.assertIn("V7D-E01", selection.scope_rejected_ids)

    def test_unknown_record_is_routed_as_gap_after_verification(self):
        unknown = record(
            "V7D-E02",
            "是否接受使用吸尘器尚未确认。",
            status="尚未知晓",
            scope_terms=("吸尘器",),
            exclusive_scope=True,
        )

        class Provider:
            def score_condition_applicability(self, context, conditions):
                return []

            def score_claim_support(self, claim, documents):
                return [0.9]

        selection = select_claim_condition_evidence(
            "室友想借吸尘器",
            ["是否接受使用吸尘器尚未确认。"],
            [unknown.to_entry(source_scope="测试")],
            Provider(),
            records_by_id={unknown.id: unknown},
            condition_context="室友想借吸尘器",
        )
        self.assertEqual(selection.gap_ids, ("V7D-E02",))
        self.assertEqual(selection.accepted_ids, tuple())

    def test_time_guard_overrides_incorrect_high_semantic_score(self):
        timed = record(
            "V7D-E04",
            "晚上十一点半以后希望关闭宿舍主灯。",
            condition="晚上十一点半以后",
        )

        class Provider:
            def score_condition_applicability(self, context, conditions):
                return [0.99]

            def score_claim_support(self, claim, documents):
                return [0.99]

        selection = select_claim_condition_evidence(
            "晚上十点室友就把大灯关了，你会觉得太早吗？",
            ["晚上十点是否希望关主灯尚不确定。"],
            [timed.to_entry(source_scope="测试")],
            Provider(),
            records_by_id={timed.id: timed},
            condition_context="晚上十点室友就把大灯关了，你会觉得太早吗？",
        )
        self.assertEqual(selection.accepted_ids, tuple())
        self.assertEqual(selection.best_condition_scores[timed.id], 0.0)
        self.assertEqual(
            selection.condition_assessments[timed.id]["reason"],
            "explicit_time_after",
        )

    def test_combined_question_and_claim_can_establish_condition(self):
        completed = record(
            "V7D-E05",
            "费用分摊完成后希望当天完成记账。",
            condition="宿舍费用分摊完成以后",
        )
        question = "这周水电费刚算清，各自该付多少也确定了，你接下来会做什么？"
        claim = "费用分摊完成后希望当天完成记账。"

        class Provider:
            def score_condition_applicability(self, context, conditions):
                return [0.84 if context == f"{question}\n{claim}" else 0.4]

            def score_claim_support(self, claim_text, documents):
                return [0.95]

        selection = select_claim_condition_evidence(
            question,
            [claim],
            [completed.to_entry(source_scope="测试")],
            Provider(),
            records_by_id={completed.id: completed},
            condition_context=f"{question}\n{claim}",
        )
        self.assertEqual(selection.accepted_ids, ("V7D-E05",))


class ConditionReasoningTests(unittest.TestCase):
    def test_explicit_time_interval_accepts_and_rejects(self):
        self.assertTrue(
            assess_condition_applicability(
                "已经晚上十一点四十五分，宿舍主灯还开着。",
                "晚上十一点半以后",
            ).applies
        )
        self.assertTrue(
            assess_condition_applicability(
                "晚上快十二点了，宿舍顶灯还开着。",
                "晚上十一点半以后",
            ).applies
        )
        self.assertFalse(
            assess_condition_applicability(
                "现在是晚上十点，宿舍主灯开着。",
                "晚上十一点半以后",
            ).applies
        )

    def test_weekend_and_negated_condition_guards(self):
        self.assertTrue(
            assess_condition_applicability(
                "周六早上八点，室友在宿舍走动。",
                "周末早上",
            ).applies
        )
        self.assertFalse(
            assess_condition_applicability(
                "这是普通教学周，晚上没有安排考试。",
                "考试周",
            ).applies
        )

    def test_current_state_requires_matching_predicate(self):
        self.assertTrue(
            assess_condition_applicability(
                "外面突然下雨，室友想借伞去食堂。",
                "正在下雨或马上出门遇到下雨时",
            ).applies
        )
        self.assertIsNone(
            assess_condition_applicability(
                "空调已经关闭，大家准备开窗通风。",
                "宿舍空调正在运行时",
            ).applies
        )

    def test_event_order_guards_cover_pending_and_completed_events(self):
        self.assertTrue(
            assess_condition_applicability(
                "室友说明天下午想带两个同学回宿舍坐坐。",
                "室友带人进入宿舍以前",
            ).applies
        )
        self.assertTrue(
            assess_condition_applicability(
                "早上七点刚起床，房间里还很暗。",
                "早上起床以后",
            ).applies
        )


class CalibrationTests(unittest.TestCase):
    def _report(self):
        return {
            "dataset": "synthetic.json",
            "dataset_sha256": "ABC",
            "condition_probes": [
                {
                    "id": "C1",
                    "group": "g1",
                    "active": True,
                    "score": 0.82,
                },
                {
                    "id": "C2",
                    "group": "g1",
                    "active": False,
                    "score": 0.42,
                },
            ],
            "methods": {
                "post_recall_claim_condition": {
                    "cases": [
                        {
                            "id": "Q1",
                            "group": "g1",
                            "expected_ids": ["E1"],
                            "expected_gap_ids": [],
                            "trace": [
                                {
                                    "id": "E1",
                                    "status": "用户确认",
                                    "support_score": 0.83,
                                    "condition_score": 0.82,
                                    "scope_matched": True,
                                },
                                {
                                    "id": "E2",
                                    "status": "用户确认",
                                    "support_score": 0.79,
                                    "condition_score": 0.42,
                                    "scope_matched": True,
                                },
                            ],
                        }
                    ]
                }
            },
        }

    def test_threshold_simulation_uses_both_scores(self):
        metrics = evaluate_thresholds(self._report(), 0.8, 0.8)
        self.assertEqual(metrics["exact_cases"], 1)
        self.assertEqual(metrics["false_accept_items"], 0)
        self.assertEqual(metrics["condition_probe_correct"], 2)

    def test_ranked_threshold_prefers_safe_development_region(self):
        ranking = rank_thresholds(
            self._report(),
            support_grid=(0.7, 0.8),
            condition_grid=(0.7, 0.8),
        )
        self.assertEqual(ranking[0]["exact_cases"], 1)
        self.assertEqual(ranking[0]["false_accept_items"], 0)

    def test_equal_candidates_preserve_registered_thresholds(self):
        report = self._report()
        report["condition_probes"][0]["score"] = 0.99
        report["methods"]["post_recall_claim_condition"]["cases"][0][
            "trace"
        ][0]["support_score"] = 0.99
        report["methods"]["post_recall_claim_condition"]["cases"][0][
            "trace"
        ][0]["condition_score"] = 0.99
        ranking = rank_thresholds(
            report,
            support_grid=(0.7, 0.8),
            condition_grid=(0.7, 0.8),
        )
        self.assertEqual(ranking[0]["support_threshold"], 0.8)
        self.assertEqual(ranking[0]["condition_threshold"], 0.8)


if __name__ == "__main__":
    unittest.main()
