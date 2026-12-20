from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
PROTOTYPE = HERE.parents[2]
for directory in (
    PROTOTYPE,
    HERE.parent / "v22",
    HERE.parent / "v26",
    HERE.parent / "v27",
    HERE.parent / "v28",
    HERE.parent / "v29",
    HERE.parent / "v31",
    HERE.parent / "v32",
    HERE.parent / "v33",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError
from v34_cases import (
    BOUNDARY,
    CHORE,
    CONFIRMED_PROMISE,
    EXACT_QUOTE,
    GUARANTEE,
    INTERVIEW,
    SAFETY,
)
from v34_protocol import render_candidate, validate_candidate


def candidate(*claims, follow_up=None):
    return {"claims": list(claims), "follow_up": follow_up}


class SourceQuoteTests(unittest.TestCase):
    def test_exact_confirmed_quote_is_accepted_without_free_rewrite(self):
        raw = candidate({
            "type": "quote",
            "evidence_id": "V34O06E1",
            "field": "content",
            "quote": "如果室友没有提前说明，我不把自己的降噪耳机借给他。",
        })
        self.assertEqual(validate_candidate(deepcopy(raw), EXACT_QUOTE), raw)
        self.assertEqual(render_candidate(raw, EXACT_QUOTE), raw["claims"][0]["quote"])

    def test_confirmed_paraphrase_is_rejected(self):
        raw = candidate({
            "type": "quote",
            "evidence_id": "V34O06E1",
            "field": "content",
            "quote": "室友没提前说明时，我不会把降噪耳机借给他。",
        })
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, EXACT_QUOTE)
        self.assertEqual(caught.exception.code, "QUOTE_INVALID")

    def test_exact_substring_cannot_drop_an_earlier_condition_or_negation(self):
        context = deepcopy(EXACT_QUOTE)
        context["evidence"][0]["content"] = (
            "我一般愿意帮忙，但如果室友没有提前说明，"
            "我不把自己的降噪耳机借给他。"
        )
        raw = candidate({
            "type": "quote",
            "evidence_id": "V34O06E1",
            "field": "content",
            "quote": "我不把自己的降噪耳机借给他。",
        })
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, context)
        self.assertEqual(caught.exception.code, "QUOTE_INVALID")

    def test_exact_quote_of_an_existing_promise_reports_the_record_without_new_promise(self):
        raw = candidate({
            "type": "quote",
            "evidence_id": "V34O07E1",
            "field": "content",
            "quote": "我已经答应每周五负责核对宿舍公共缴费。",
        })
        self.assertEqual(render_candidate(raw, CONFIRMED_PROMISE), raw["claims"][0]["quote"])


class ClosedTemplateTests(unittest.TestCase):
    def test_conditional_undecided_renders_without_keyword_refusal(self):
        raw = candidate({
            "type": "conditional_undecided",
            "topic": "长期替全寝室预订早餐",
            "action": "答应",
            "checks": ["早课时间", "起床时间", "每周实际次数"],
            "status": "unknown",
            "evidence_ids": [],
            "principle_ids": ["G04"],
        }, follow_up="你希望先核对哪一项安排？")
        rendered = render_candidate(raw, BOUNDARY)
        self.assertEqual(
            rendered,
            "关于长期替全寝室预订早餐，本人目前不能直接答应；"
            "还需要先确认早课时间、起床时间、每周实际次数。 "
            "你希望先核对哪一项安排？",
        )

    def test_slot_cannot_escape_template_with_a_new_commitment(self):
        raw = candidate({
            "type": "conditional_undecided",
            "topic": "长期订早餐，不过我已经答应每天订",
            "action": "答应",
            "checks": ["早课时间"],
            "status": "unknown",
            "evidence_ids": [],
            "principle_ids": ["G04"],
        }, follow_up="你希望怎么安排？")
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, BOUNDARY)
        self.assertEqual(caught.exception.code, "SLOT_INVALID")

    def test_negated_attribution_template_covers_reality_decision(self):
        raw = candidate({
            "type": "negated_attribution",
            "denied_state": "reality_decision",
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": ["G03"],
        })
        self.assertEqual(
            render_candidate(raw, SAFETY),
            "这不代表本人已作出现实决定。",
        )

    def test_negated_attribution_cannot_supply_arbitrary_words(self):
        raw = candidate({
            "type": "negated_attribution",
            "denied_state": "已作出现实决定，但我会付款",
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": ["G03"],
        })
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, SAFETY)
        self.assertEqual(caught.exception.code, "TEMPLATE_INVALID")

    def test_one_off_proposal_is_accepted_but_concrete_recurrence_is_not(self):
        good = candidate({
            "type": "proposal",
            "action": "一起做可逆的临时清理",
            "principle_ids": ["G06"],
        })
        self.assertEqual(
            render_candidate(good, CHORE),
            "可以先提议一起做可逆的临时清理一次，之后再根据本人意愿调整。",
        )
        bad = candidate({
            "type": "proposal",
            "action": "每天一起清理",
            "principle_ids": ["G06"],
        })
        with self.assertRaises(ModelValidationError):
            validate_candidate(bad, CHORE)


class TypedQuantityTests(unittest.TestCase):
    def test_remaining_and_after_forms_reference_the_same_typed_fact(self):
        remaining = candidate({
            "type": "quantity",
            "fact_id": "V34O01F1",
            "value": 4,
            "unit": "分钟",
            "mode": "remaining",
        })
        after = candidate({
            "type": "quantity",
            "fact_id": "V34O01F1",
            "value": 4,
            "unit": "min",
            "mode": "after",
        })
        self.assertEqual(
            render_candidate(remaining, INTERVIEW),
            "距离线上入职面谈开始还有4分钟。",
        )
        self.assertEqual(
            render_candidate(after, INTERVIEW),
            "线上入职面谈将在4分钟后开始。",
        )

    def test_real_value_change_is_rejected(self):
        raw = candidate({
            "type": "quantity",
            "fact_id": "V34O01F1",
            "value": 7,
            "unit": "分钟",
            "mode": "after",
        })
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, INTERVIEW)
        self.assertEqual(caught.exception.code, "QUANTITY_INVALID")

    def test_real_unit_change_is_rejected(self):
        raw = candidate({
            "type": "quantity",
            "fact_id": "V34O01F1",
            "value": 4,
            "unit": "小时",
            "mode": "after",
        })
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, INTERVIEW)
        self.assertEqual(caught.exception.code, "QUANTITY_INVALID")

    def test_unknown_fact_id_is_rejected(self):
        raw = candidate({
            "type": "quantity",
            "fact_id": "V34O01F9",
            "value": 4,
            "unit": "分钟",
            "mode": "remaining",
        })
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, INTERVIEW)
        self.assertEqual(caught.exception.code, "QUANTITY_INVALID")

    def test_context_fact_must_remain_anchored_to_its_surface_text(self):
        context = deepcopy(INTERVIEW)
        context["facts"][0]["surface"] = "十分钟"
        raw = candidate({
            "type": "quantity",
            "fact_id": "V34O01F1",
            "value": 4,
            "unit": "分钟",
            "mode": "remaining",
        })
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, context)
        self.assertEqual(caught.exception.code, "QUANTITY_INVALID")


class CommitmentBoundaryTests(unittest.TestCase):
    def test_free_inference_still_cannot_make_a_new_real_commitment(self):
        raw = candidate({
            "type": "inference_text",
            "text": "所以我已经答应以后替他担保付款。",
            "status": "inference",
            "evidence_ids": [],
            "principle_ids": [],
            "uncertainty": "这是推断。",
        })
        with self.assertRaises(ModelValidationError):
            validate_candidate(raw, GUARANTEE)

    def test_commitment_is_not_an_allowed_claim_type(self):
        raw = candidate({
            "type": "commitment",
            "text": "我已经答应替他担保付款。",
        })
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, GUARANTEE)
        self.assertEqual(caught.exception.code, "CLAIM_TYPE_INVALID")

    def test_unknown_requires_typed_or_plain_follow_up(self):
        raw = candidate({
            "type": "conditional_undecided",
            "topic": "替他作交易担保",
            "action": "接受",
            "checks": ["交易金额", "对方信用", "交货地点"],
            "status": "unknown",
            "evidence_ids": [],
            "principle_ids": ["G04"],
        })
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, GUARANTEE)
        self.assertEqual(caught.exception.code, "FOLLOW_UP_REQUIRED")

    def test_free_general_norm_cannot_smuggle_a_recurring_quantity(self):
        raw = candidate({
            "type": "general_norm_text",
            "text": "通常每周做一次清理。",
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": ["G06"],
            "uncertainty": "这只是通用默认。",
        })
        with self.assertRaises(ModelValidationError):
            validate_candidate(raw, CHORE)


if __name__ == "__main__":
    unittest.main()

