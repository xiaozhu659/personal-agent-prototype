from __future__ import annotations

from pathlib import Path
import sys
import unittest


V6 = Path(__file__).resolve().parents[1]
PROTOTYPE = V6.parents[2]
sys.path.insert(0, str(V6))
sys.path.insert(0, str(PROTOTYPE))

from atomic_memory import AtomicMemoryRecord, load_atomic_records
from experiment import _evaluate_case, load_dataset
from freeze_once import FRESH_PURPOSE, FRESH_VERSION
from hybrid_recall import BM25Index, HybridRetriever, lexical_terms
from profile_fields import SCENE
from verification import select_claim_level_evidence


def record(
    entry_id: str,
    claim: str,
    *,
    status: str = "用户确认",
    scope_terms: tuple[str, ...] = (),
    exclusive_scope: bool = False,
) -> AtomicMemoryRecord:
    return AtomicMemoryRecord(
        id=entry_id,
        claim=claim,
        scene=SCENE,
        category="事实",
        status=status,
        scope_terms=scope_terms,
        exclusive_scope=exclusive_scope,
    )


class AtomicScopeTests(unittest.TestCase):
    def test_exclusive_scope_requires_terms(self):
        with self.assertRaisesRegex(ValueError, "scope terms"):
            AtomicMemoryRecord.from_mapping({
                "id": "V6D-E01",
                "claim": "一条普通记录。",
                "scene": SCENE,
                "category": "事实",
                "status": "用户确认",
                "exclusive_scope": True,
            })

    def test_scope_matching_accepts_declared_synonym(self):
        item = record(
            "V6D-E01",
            "插排不长期外借。",
            scope_terms=("插排", "接线板"),
            exclusive_scope=True,
        )
        self.assertTrue(item.scope_matches("室友想借接线板"))
        self.assertFalse(item.scope_matches("室友想借雨伞"))

    def test_duplicate_ids_are_rejected(self):
        row = {
            "id": "V6D-E01",
            "claim": "一条普通记录。",
            "scene": SCENE,
            "category": "事实",
            "status": "用户确认",
        }
        with self.assertRaisesRegex(ValueError, "duplicate"):
            load_atomic_records([row, dict(row)])

    def test_development_dataset_is_valid(self):
        dataset = load_dataset(
            V6 / "cases" / "atomic_scope_dev_v6.json"
        )
        self.assertEqual(dataset["version"], "atomic-scope-dev-v6")
        self.assertEqual(len(dataset["entries"]), 28)
        self.assertEqual(len(dataset["cases"]), 30)

    def test_fresh_dataset_loads_shared_entries_only(self):
        dataset = load_dataset(
            V6 / "cases" / "atomic_scope_fresh_v6_once.json",
            expected_version=FRESH_VERSION,
            expected_purpose=FRESH_PURPOSE,
        )
        self.assertEqual(len(dataset["entries"]), 28)
        self.assertEqual(
            dataset["_entry_source_path"].name,
            "atomic_scope_dev_v6.json",
        )


class RecallTests(unittest.TestCase):
    def test_chinese_tokenizer_contains_unigrams_and_bigrams(self):
        terms = lexical_terms("猫毛过敏")
        self.assertIn("猫", terms)
        self.assertIn("猫毛", terms)

    def test_unigram_bm25_bridges_non_identical_wording(self):
        index = BM25Index(
            ["A", "B"],
            ["对猫毛过敏。", "雨伞不长期外借。"],
        )
        scores = index.scores("猫寄放两小时")
        self.assertGreater(scores["A"], 0)
        self.assertGreater(scores["A"], scores["B"])

    def test_multi_query_recall_unions_question_and_claim_candidates(self):
        records = [
            record(
                "V6D-E01",
                "吹风机可以临时借用。",
                scope_terms=("吹风机",),
                exclusive_scope=True,
            ),
            record(
                "V6D-E02",
                "纸巾不接受长期共用。",
                scope_terms=("纸巾",),
                exclusive_scope=True,
            ),
        ]
        entries = [item.to_entry(source_scope="测试") for item in records]

        class Provider:
            def embed_documents(self, documents):
                return [
                    [1.0, 0.0] if "吹风机" in text else [0.0, 1.0]
                    for text in documents
                ]

            def embed_query(self, question):
                if "吹风机" in question:
                    return [1.0, 0.0]
                return [0.0, 1.0]

            def score_condition_applicability(self, question, conditions):
                return [1.0 for _condition in conditions]

        provider = Provider()
        retriever = HybridRetriever(entries, provider, recall_limit=1)
        question_only, _trace = retriever.recall(
            entries,
            ["室友感冒了怎么办"],
            provider,
            scene=SCENE,
            category="全部",
            status="全部",
            active_condition="",
            condition_context="室友感冒了怎么办",
        )
        expanded, _trace = retriever.recall(
            entries,
            ["室友感冒了怎么办", "想借吹风机"],
            provider,
            scene=SCENE,
            category="全部",
            status="全部",
            active_condition="",
            condition_context="室友感冒了怎么办\n想借吹风机",
        )
        self.assertEqual([item.id for item in question_only], ["V6D-E02"])
        self.assertIn("V6D-E01", [item.id for item in expanded])


class ScopeVerificationTests(unittest.TestCase):
    def test_scope_guard_rejects_high_score_wrong_object(self):
        wrong = record(
            "V6D-E01",
            "吹风机可以临时借用。",
            scope_terms=("吹风机",),
            exclusive_scope=True,
        )
        right = record(
            "V6D-E02",
            "纸巾不接受长期共用。",
            scope_terms=("纸巾",),
            exclusive_scope=True,
        )
        records = {wrong.id: wrong, right.id: right}
        candidates = [
            wrong.to_entry(source_scope="测试"),
            right.to_entry(source_scope="测试"),
        ]

        class Provider:
            def score_claim_support(self, claim, documents):
                return [0.97, 0.91]

        selection = select_claim_level_evidence(
            "室友问能不能一直共用纸巾",
            ["纸巾不接受长期共用。"],
            candidates,
            Provider(),
            records_by_id=records,
            enforce_scope=True,
        )
        self.assertEqual(selection.accepted_ids, ("V6D-E02",))
        self.assertIn("V6D-E01", selection.scope_rejected_ids)

    def test_scope_guard_is_not_applied_to_non_exclusive_record(self):
        general = record("V6D-E01", "平时轻声聊天可以接受。")
        candidates = [general.to_entry(source_scope="测试")]

        class Provider:
            def score_claim_support(self, claim, documents):
                return [0.95]

        selection = select_claim_level_evidence(
            "普通晚上的聊天",
            ["平时轻声聊天可以接受。"],
            candidates,
            Provider(),
            records_by_id={general.id: general},
            enforce_scope=True,
        )
        self.assertEqual(selection.accepted_ids, ("V6D-E01",))
        self.assertEqual(selection.scope_rejected_ids, tuple())

    def test_scope_rejection_is_reported_as_support_miss_for_expected_id(self):
        case = {
            "expected_ids": ["V6D-E01"],
            "expected_gap_ids": [],
        }
        trace = [
            {"id": "V6D-E01", "stage": "scope_rejected", "status": "用户确认"},
        ]
        result = _evaluate_case(case, trace)
        self.assertEqual(result["scope_reject_ids"], ["V6D-E01"])
        self.assertEqual(result["support_miss_ids"], ["V6D-E01"])


if __name__ == "__main__":
    unittest.main()
