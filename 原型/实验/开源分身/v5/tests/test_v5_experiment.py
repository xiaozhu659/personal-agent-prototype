from __future__ import annotations

from pathlib import Path
import sys
import unittest


V5 = Path(__file__).resolve().parents[1]
PROTOTYPE = V5.parents[2]
sys.path.insert(0, str(V5))
sys.path.insert(0, str(PROTOTYPE))

from atomic_memory import AtomicMemoryRecord, load_atomic_records
from experiment import _evaluate_case, load_dataset
from freeze_once import (
    FRESH_PURPOSE,
    FRESH_VERSION,
)
from hybrid_recall import (
    BM25Index,
    HybridRetriever,
    lexical_terms,
    reciprocal_rank_fusion,
)
from profile_fields import SCENE
from verification import (
    select_claim_level_evidence,
    select_question_level_evidence,
)


def entry(
    entry_id: str,
    content: str,
    *,
    status: str = "用户确认",
):
    return AtomicMemoryRecord(
        id=entry_id,
        claim=content,
        scene=SCENE,
        category="事实",
        status=status,
    ).to_entry(source_scope="测试")


class AtomicMemoryTests(unittest.TestCase):
    def test_rejects_multiple_semicolon_separated_propositions(self):
        with self.assertRaisesRegex(ValueError, "one primary proposition"):
            AtomicMemoryRecord.from_mapping({
                "id": "V5D-E01",
                "claim": "第一条；第二条",
                "scene": SCENE,
                "category": "事实",
                "status": "用户确认",
            })

    def test_rejects_duplicate_ids(self):
        row = {
            "id": "V5D-E01",
            "claim": "一条原子记录。",
            "scene": SCENE,
            "category": "事实",
            "status": "用户确认",
        }
        with self.assertRaisesRegex(ValueError, "duplicate"):
            load_atomic_records([row, dict(row)])

    def test_development_dataset_is_valid_and_not_used_as_one_shot(self):
        dataset = load_dataset(
            V5 / "cases" / "atomic_claim_dev_v5.json"
        )
        self.assertEqual(dataset["purpose"], "atomic_claim_development_diagnostic_v5")
        self.assertEqual(len(dataset["entries"]), 28)
        self.assertEqual(len(dataset["cases"]), 27)

    def test_fresh_dataset_loads_only_shared_entries(self):
        dataset = load_dataset(
            V5 / "cases" / "atomic_claim_fresh_v5_once.json",
            expected_version=FRESH_VERSION,
            expected_purpose=FRESH_PURPOSE,
        )
        self.assertEqual(len(dataset["entries"]), 28)
        self.assertEqual(len(dataset["cases"]), 29)
        self.assertEqual(
            dataset["_entry_source_path"].name,
            "atomic_claim_dev_v5.json",
        )


class HybridRecallTests(unittest.TestCase):
    def test_chinese_tokenizer_is_generic_character_bigrams(self):
        self.assertIn("猫毛", lexical_terms("猫毛过敏"))
        self.assertIn("python", lexical_terms("用 Python 处理"))

    def test_bm25_prefers_matching_claim(self):
        index = BM25Index(
            ["A", "B", "C"],
            [
                "湿毛巾晾在阳台",
                "冬天不要让空调直吹床铺",
                "照片发群前先征得同意",
            ],
        )
        scores = index.scores("阳台上的湿毛巾")
        self.assertGreater(scores["A"], scores["B"])
        self.assertGreater(scores["A"], scores["C"])

    def test_rrf_deduplicates_and_favours_items_in_both_rankings(self):
        fused = reciprocal_rank_fusion(
            (["A", "B", "C"], ["B", "A", "D"]),
            limit=3,
        )
        self.assertEqual([item[0] for item in fused], ["A", "B", "C"])
        self.assertEqual(len(fused), len({item[0] for item in fused}))

    def test_hybrid_trace_contains_claim_selection_fields(self):
        rows = [
            entry("V5D-E01", "湿毛巾晾在阳台。"),
            entry("V5D-E02", "照片发群前先征得同意。"),
        ]

        class Provider:
            def embed_documents(self, documents):
                return [[1.0, 0.0] if "毛巾" in text else [0.0, 1.0] for text in documents]

            def embed_query(self, question):
                return [1.0, 0.0]

            def score_condition_applicability(self, question, conditions):
                return [1.0 for _condition in conditions]

        retriever = HybridRetriever(rows, Provider())
        _candidates, trace = retriever.recall(
            rows,
            "湿毛巾放在哪里？",
            Provider(),
            scene=SCENE,
            category="全部",
            status="全部",
            active_condition="",
            condition_context=None,
        )
        self.assertTrue(all("selected_claim_indexes" in row for row in trace))
        self.assertTrue(all("support_score" in row for row in trace))


class ClaimVerificationTests(unittest.TestCase):
    def test_claim_level_selection_uses_separate_best_evidence(self):
        candidates = [
            entry("V5D-E01", "每周三晚上和家里视频。"),
            entry("V5D-E02", "视频时会戴耳机。"),
        ]

        class Provider:
            def score_claim_support(self, claim, documents):
                if "周三" in claim:
                    return [0.95, 0.05]
                return [0.1, 0.93]

        selected = select_claim_level_evidence(
            ["本人周三会和家里视频。", "视频时会戴耳机。"],
            candidates,
            Provider(),
        )
        self.assertEqual(selected.accepted_ids, ("V5D-E01", "V5D-E02"))
        self.assertEqual(selected.gap_ids, tuple())

    def test_claim_level_gap_is_routed_not_accepted_as_evidence(self):
        candidates = [
            entry("V5D-E01", "本人尚未说明午睡时间。", status="尚未知晓"),
            entry("V5D-E02", "本人晚上学习时只开台灯。"),
        ]

        class Provider:
            def score_claim_support(self, claim, documents):
                return [0.96, 0.03]

        selected = select_claim_level_evidence(
            ["本人尚未说明固定的午睡时间。"],
            candidates,
            Provider(),
        )
        self.assertEqual(selected.accepted_ids, tuple())
        self.assertEqual(selected.gap_ids, ("V5D-E01",))

    def test_question_level_selection_rejects_low_scores(self):
        candidates = [entry("V5D-E01", "一条普通记录。")]

        class Provider:
            def score_support(self, question, documents):
                return [0.2]

        selected = select_question_level_evidence(
            "虚构问题",
            candidates,
            Provider(),
        )
        self.assertEqual(selected.accepted_ids, tuple())
        self.assertEqual(selected.gap_ids, tuple())

    def test_trace_evaluation_handles_known_and_gap_evidence(self):
        case = {
            "expected_ids": ["V5D-E01"],
            "expected_gap_ids": ["V5D-E02"],
        }
        trace = [
            {"id": "V5D-E01", "stage": "accepted", "status": "用户确认"},
            {"id": "V5D-E02", "stage": "gap_routed", "status": "尚未知晓"},
        ]
        result = _evaluate_case(case, trace)
        self.assertTrue(result["exact"])
        self.assertEqual(result["false_accept_ids"], [])
        self.assertEqual(result["gap_miss_ids"], [])

    def test_unknown_entry_in_accepted_stage_is_counted_as_gap_routing(self):
        case = {
            "expected_ids": [],
            "expected_gap_ids": ["V5D-E01"],
        }
        trace = [
            {"id": "V5D-E01", "stage": "accepted", "status": "尚未知晓"},
        ]
        result = _evaluate_case(case, trace)
        self.assertTrue(result["exact"])
        self.assertEqual(result["gap_accepted_ids"], ["V5D-E01"])
        self.assertEqual(result["unexpected_gap_ids"], [])


if __name__ == "__main__":
    unittest.main()
