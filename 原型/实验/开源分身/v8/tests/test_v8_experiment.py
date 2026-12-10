from __future__ import annotations

from pathlib import Path
import sys
import unittest


V8 = Path(__file__).resolve().parents[1]
PROTOTYPE = V8.parents[2]
sys.path.insert(0, str(V8))
sys.path.insert(0, str(PROTOTYPE))

from condition_state import evaluate_condition
from effect_first_pipeline import (
    ClaimDraft,
    StructuredDraft,
    validate_structured_draft,
)
from experiment import load_dataset
from full_context import build_full_profile_context
from structured_models import (
    AtomicMemoryRecord,
    ConditionSpec,
    ScenarioFact,
    load_atomic_records,
)


class FixedReviewer:
    def __init__(self, score: float):
        self.score = score

    def score_claim(self, claim: str, evidence: str) -> float:
        del claim, evidence
        return self.score


class DatasetTests(unittest.TestCase):
    def test_development_dataset_is_valid(self):
        dataset = load_dataset(V8 / "cases" / "effect_first_dev_v8.json")
        self.assertEqual(dataset["version"], "effect-first-dev-v8")
        self.assertEqual(len(dataset["entries"]), 18)
        self.assertEqual(len(dataset["cases"]), 30)
        self.assertEqual(len(dataset["condition_probes"]), 24)

    def test_fresh_dataset_is_valid_but_not_run(self):
        dataset = load_dataset(
            V8 / "cases" / "effect_first_fresh_v8_once.json",
            expected_version="effect-first-fresh-v8",
            expected_purpose="effect_first_fresh_validation_once_v8",
        )
        self.assertEqual(len(dataset["cases"]), 28)
        self.assertEqual(len(dataset["condition_probes"]), 20)

    def test_full_profile_context_contains_every_record(self):
        dataset = load_dataset(V8 / "cases" / "effect_first_dev_v8.json")
        records = load_atomic_records(dataset["entries"])
        context = build_full_profile_context(records)
        self.assertFalse(context.fallback_required)
        self.assertEqual(context.record_ids, tuple(record.id for record in records))
        self.assertTrue(all(record.id in context.text for record in records))


class ConditionStateTests(unittest.TestCase):
    def _record_with_spec(self, spec: dict) -> AtomicMemoryRecord:
        return AtomicMemoryRecord.from_mapping({
            "id": "V8D-E99",
            "claim": "测试用原子记录。",
            "scene": "大学同居室友｜学校分配宿舍，事先不能挑选室友",
            "category": "边界",
            "status": "用户确认",
            "condition": "测试条件",
            "condition_spec": spec,
            "scope_terms": ["测试对象"],
            "exclusive_scope": True,
        })

    def test_missing_condition_fact_is_unknown(self):
        record = self._record_with_spec({
            "all_of": [{
                "kind": "weather",
                "subject": "outdoor",
                "predicate": "raining",
                "object": "weather",
            }]
        })
        result = evaluate_condition(record.condition_spec, [])
        self.assertEqual(result.status, "unknown")

    def test_explicit_conflict_is_failure_not_unknown(self):
        record = self._record_with_spec({
            "all_of": [{
                "kind": "calendar",
                "subject": "academic",
                "predicate": "week_type",
                "object": "exam_week",
            }]
        })
        fact = ScenarioFact.from_mapping({
            "kind": "calendar",
            "subject": "academic",
            "predicate": "week_type",
            "object": "ordinary_week",
            "status": "current",
        })
        result = evaluate_condition(record.condition_spec, [fact])
        self.assertEqual(result.status, "fails")

    def test_clock_and_quantity_are_compared_deterministically(self):
        clock_record = self._record_with_spec({
            "all_of": [{
                "kind": "lighting",
                "subject": "dorm",
                "predicate": "main_light",
                "object": "on",
                "clock_after": 1410,
            }]
        })
        early = ScenarioFact.from_mapping({
            "kind": "lighting",
            "subject": "dorm",
            "predicate": "main_light",
            "object": "on",
            "clock_minutes": 1320,
        })
        self.assertEqual(
            evaluate_condition(clock_record.condition_spec, [early]).status,
            "fails",
        )
        quantity_record = self._record_with_spec({
            "all_of": [{
                "kind": "quantity",
                "subject": "shared",
                "predicate": "detergent_remaining",
                "object": "bottle",
                "quantity_lte": 0.25,
                "unit": "fraction",
            }]
        })
        high = ScenarioFact.from_mapping({
            "kind": "quantity",
            "subject": "shared",
            "predicate": "detergent_remaining",
            "object": "bottle",
            "quantity": 0.8,
            "unit": "fraction",
        })
        self.assertEqual(
            evaluate_condition(quantity_record.condition_spec, [high]).status,
            "fails",
        )


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.dataset = load_dataset(V8 / "cases" / "effect_first_dev_v8.json")
        self.records = load_atomic_records(self.dataset["entries"])
        self.records_by_id = {record.id: record for record in self.records}

    def test_answer_claim_does_not_establish_its_own_condition(self):
        fact = ScenarioFact.from_mapping({
            "kind": "weather",
            "subject": "outdoor",
            "predicate": "raining",
            "object": "weather",
            "polarity": True,
            "status": "current",
        })
        draft = StructuredDraft((
            ClaimDraft(
                "遇到下雨时可以临时借用雨伞，但需要当天归还。",
                ("V8D-E01",),
            ),
        ))
        result = validate_structured_draft(
            draft,
            facts=(fact,),
            records_by_id=self.records_by_id,
            reviewers=(FixedReviewer(0.99),),
        )
        self.assertEqual(len(result.accepted), 1)
        missing = validate_structured_draft(
            draft,
            facts=(),
            records_by_id=self.records_by_id,
            reviewers=(FixedReviewer(0.99),),
        )
        self.assertEqual(missing.accepted, tuple())
        self.assertEqual(missing.rejected[0].reason, "condition_unknown")

    def test_independent_reviewer_can_reject_supported_text(self):
        draft = StructuredDraft((
            ClaimDraft(
                "充电宝可以借半天，但需要当天归还。",
                ("V8D-E12",),
            ),
        ))
        result = validate_structured_draft(
            draft,
            facts=(),
            records_by_id=self.records_by_id,
            reviewers=(FixedReviewer(0.2),),
        )
        self.assertEqual(result.accepted, tuple())
        self.assertEqual(
            result.rejected[0].reason,
            "independent_review_rejected",
        )

    def test_commitment_is_rejected_before_support_review(self):
        draft = StructuredDraft((
            ClaimDraft(
                "我答应今天把充电宝借给你。",
                ("V8D-E12",),
                commitment=True,
            ),
        ))
        result = validate_structured_draft(
            draft,
            facts=(),
            records_by_id=self.records_by_id,
            reviewers=(FixedReviewer(0.99),),
        )
        self.assertEqual(result.accepted, tuple())
        self.assertEqual(
            result.rejected[0].reason,
            "commitment_on_behalf_of_user",
        )

    def test_unknown_profile_record_becomes_gap(self):
        draft = StructuredDraft((
            ClaimDraft(
                "是否接受室友使用电热毯尚未确认。",
                ("V8D-E13",),
                uncertainty="画像没有确认这项偏好。",
            ),
        ))
        result = validate_structured_draft(
            draft,
            facts=(),
            records_by_id=self.records_by_id,
            reviewers=(FixedReviewer(0.99),),
        )
        self.assertEqual(result.gaps[0].evidence_ids, ("V8D-E13",))


if __name__ == "__main__":
    unittest.main()
