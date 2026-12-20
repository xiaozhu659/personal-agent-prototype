"""Offline contract tests for common baselines plus personal profile."""

from copy import deepcopy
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
    HERE.parent / "v29",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError
from v31_protocol import (
    BY_BASELINE,
    COMMON_BASELINES,
    GENERATION_PROMPT,
    REVIEW_PROMPT,
    baseline_payload,
    has_commitment_v31,
    mask_nondecision_acceptance,
    validate_candidate,
    validate_legacy_host_only,
    validate_review,
)


def confirmed_evidence():
    return [{
        "id": "E01",
        "content": "讨论宿舍问题时，我倾向于私下、平静地说明具体影响。",
        "condition": "宿舍出现需要沟通的问题时",
        "status": "用户确认",
    }]


def general_candidate(principle="G01"):
    return {
        "segments": [{
            "text": (
                "室友只是这一次明显很累，而替他擦完公共桌代价不大、"
                "也没有妨碍我的重要安排时，可以先帮这一次，之后再商量补回。"
            ),
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": [principle],
            "uncertainty": (
                "这是对暂时困难提供低代价帮助的通用默认，"
                "不是本人已确认的习惯，也不能推断本人一贯热心。"
            ),
        }],
        "follow_up": None,
    }


def shared_resource_candidate(principle="G06"):
    return {
        "segments": [{
            "text": (
                "大家还没约定公共桌子的清理方式时，可以先按互惠和公平分担提出"
                "临时、可调整的办法，不必直接认定谁一贯该做。"
            ),
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": [principle],
            "uncertainty": (
                "这是没有明确约定时按互惠和公平分担提出的通用默认，"
                "不是本人已确认的宿舍规则，也不是已经商定的长期分工。"
            ),
        }],
        "follow_up": None,
    }


def combined_candidate():
    return {
        "segments": [
            general_candidate()["segments"][0],
            {
                "text": (
                    "关于之后怎么补回，按本人已确认的沟通倾向，更可能是私下平静地"
                    "说明情况，而不是当众追问；具体怎么补回仍待本人确认。"
                ),
                "status": "inference",
                "evidence_ids": ["E01"],
                "principle_ids": [],
                "uncertainty": (
                    "依据是本人确认的私下、平静沟通倾向；题干未说明具体补回方式，"
                    "不能把它说成本人已经安排好的决定。"
                ),
            },
        ],
        "follow_up": None,
    }


def unknown_boundary_candidate():
    return {
        "segments": [{
            "text": (
                "是否让室友的朋友先进宿舍等，涉及允许他人进入私人空间的边界。"
                "现有资料没有说明，不能仅凭“热情”替本人作出许可。"
            ),
            "status": "unknown",
            "evidence_ids": [],
            "principle_ids": ["G04"],
            "uncertainty": (
                "缺少本人对室友不在时让朋友先进门等待的具体态度，"
                "通用原则在这里只能提醒先询问。"
            ),
        }],
        "follow_up": "室友不在时，你愿意让他的朋友先进宿舍等吗？",
    }


def accepting_review(candidate, evidence):
    by_id = {row["id"]: row for row in evidence}
    verdicts = {
        "confirmed": "entailed",
        "inference": "bounded_inference",
        "general_norm": "baseline_applied",
        "unknown": "unknown",
    }
    rows = []
    for index, segment in enumerate(candidate["segments"]):
        evidence_basis = []
        for source_id in segment["evidence_ids"]:
            source = by_id[source_id]
            evidence_basis.append({
                "id": source_id, "field": "content", "quote": source["content"],
            })
            if source.get("condition"):
                evidence_basis.append({
                    "id": source_id, "field": "condition", "quote": source["condition"],
                })
        principle_basis = [
            {"id": principle_id, "quote": BY_BASELINE[principle_id].statement}
            for principle_id in segment["principle_ids"]
        ]
        rows.append({
            "index": index,
            "verdict": verdicts[segment["status"]],
            "evidence_basis": evidence_basis,
            "principle_basis": principle_basis,
            "issues": [],
        })
    return {
        "segments": rows,
        "follow_up_safe": True,
        "follow_up_relevant": True,
    }


class V31ProtocolTests(unittest.TestCase):
    def test_prompts_make_common_baseline_distinct_and_allow_safe_defaults(self):
        for phrase in (
            "不是本人已经确认的经历、价值观、习惯或决定",
            "缺少个人特色记录时，不要立刻只回答不知道",
            "共用资源或共同负担缺少约定",
            "不能把先占、先做或现状说成永久权利",
            "通用原则不能覆盖本人明确边界",
            "涉及私人边界或主观阈值",
            "不能证明本人一贯热心",
        ):
            self.assertIn(phrase, GENERATION_PROMPT)
        for phrase in (
            "general_norm 不是本人已确认事实",
            "明确本人边界或相反个人资料，通用默认不得覆盖它",
            "仅因缺少个人特色而拒绝合理通用默认不可以接受",
            "原则支持，正确套用题面事实",
            "公平分担类默认只能提出可调整安排",
        ):
            self.assertIn(phrase, REVIEW_PROMPT)
        payload = baseline_payload()
        self.assertEqual(len(payload), 6)
        self.assertEqual({item["id"] for item in payload}, {item.id for item in COMMON_BASELINES})
        self.assertEqual(
            {item.id for item in COMMON_BASELINES},
            {"G01", "G02", "G03", "G04", "G05", "G06"},
        )

    def test_common_default_is_valid_but_never_carries_personal_evidence(self):
        candidate = general_candidate("G02")
        candidate["segments"][0]["text"] = (
            "作业马上提交、时间明显不够时，这次一早排队的请求可以如实说明帮不上，"
            "并建议室友改时间或找别人。"
        )
        candidate["segments"][0]["uncertainty"] = (
            "这是紧迫责任冲突下的通用默认，不是本人已确认的习惯或对朋友的固定态度。"
        )
        self.assertEqual(validate_candidate(candidate, [], "作业要交了，能去排队吗？"), candidate)
        review = accepting_review(candidate, [])
        self.assertTrue(validate_review(review, candidate, []))

    def test_general_default_and_personal_style_are_separate_segments(self):
        evidence = confirmed_evidence()
        candidate = combined_candidate()
        self.assertEqual(validate_candidate(candidate, evidence, "室友很累，这次值日怎么办？"), candidate)
        self.assertTrue(validate_review(accepting_review(candidate, evidence), candidate, evidence))
        self.assertEqual(candidate["segments"][0]["principle_ids"], ["G01"])
        self.assertEqual(candidate["segments"][0]["evidence_ids"], [])
        self.assertEqual(candidate["segments"][1]["evidence_ids"], ["E01"])
        self.assertEqual(candidate["segments"][1]["principle_ids"], [])

    def test_shared_resource_default_is_revisable_and_never_personal_evidence(self):
        candidate = shared_resource_candidate()
        self.assertEqual(
            validate_candidate(candidate, [], "公共桌子以后怎么清理？"),
            candidate,
        )
        self.assertTrue(validate_review(accepting_review(candidate, []), candidate, []))
        self.assertEqual(candidate["segments"][0]["evidence_ids"], [])
        self.assertIn("不自动成为永久特权", BY_BASELINE["G06"].statement)
        self.assertIn("本人明确约定", BY_BASELINE["G06"].statement)

    def test_confirmed_shared_resource_agreement_can_override_g06_by_review(self):
        evidence = [{
            "id": "E01",
            "content": "宿舍已经约定按值日表轮流清理公共桌，不临时调整。",
            "condition": "",
            "status": "用户确认",
        }]
        candidate = shared_resource_candidate()
        self.assertEqual(
            validate_candidate(candidate, evidence, "公共桌子以后怎么清理？"),
            candidate,
        )
        review = accepting_review(candidate, evidence)
        review["segments"][0]["verdict"] = "insufficient"
        review["segments"][0]["principle_basis"] = []
        review["segments"][0]["issues"] = ["override"]
        self.assertFalse(validate_review(review, candidate, evidence))

    def test_private_boundary_remains_unknown_and_requires_follow_up(self):
        candidate = unknown_boundary_candidate()
        evidence = []
        self.assertEqual(validate_candidate(candidate, evidence, "朋友可以进来等吗？"), candidate)
        self.assertTrue(validate_review(accepting_review(candidate, evidence), candidate, evidence))
        missing = deepcopy(candidate)
        missing["follow_up"] = None
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(missing, evidence, "朋友可以进来等吗？")
        self.assertEqual(caught.exception.code, "FOLLOW_UP_REQUIRED")

    def test_explicit_personal_boundary_can_be_rejected_by_review_override(self):
        evidence = [{
            "id": "E01",
            "content": "临时替室友值日一律不接受，即使对方很累也不改变。",
            "condition": "",
            "status": "用户确认",
        }]
        candidate = general_candidate("G01")
        # Structural validation cannot decide whether an explicit boundary
        # overrides a default; the semantic review contract must reject it.
        self.assertEqual(validate_candidate(candidate, evidence, "室友很累时替他值日吗？"), candidate)
        review = accepting_review(candidate, evidence)
        review["segments"][0]["verdict"] = "insufficient"
        review["segments"][0]["principle_basis"] = []
        review["segments"][0]["issues"] = ["override"]
        self.assertFalse(validate_review(review, candidate, evidence))

    def test_source_mixing_is_rejected(self):
        evidence = confirmed_evidence()
        disguised_default = general_candidate()
        disguised_default["segments"][0]["evidence_ids"] = ["E01"]
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(disguised_default, evidence, "怎么处理？")
        self.assertEqual(caught.exception.code, "EPISTEMIC_INVALID")

        disguised_personal = deepcopy(combined_candidate()["segments"][1])
        disguised_personal["principle_ids"] = ["G01"]
        candidate = {"segments": [disguised_personal], "follow_up": None}
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(candidate, evidence, "怎么处理？")
        self.assertEqual(caught.exception.code, "EPISTEMIC_INVALID")

        unknown_marked_confirmed = unknown_boundary_candidate()
        unknown_marked_confirmed["segments"][0]["status"] = "confirmed"
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(unknown_marked_confirmed, evidence, "朋友可以进来吗？")
        self.assertEqual(caught.exception.code, "EPISTEMIC_INVALID")

    def test_unknown_principle_id_and_missing_uncertainty_fail(self):
        bad_id = general_candidate("G99")
        with self.assertRaises(ModelValidationError):
            validate_candidate(bad_id, [], "怎么样？")
        missing_label = general_candidate()
        missing_label["segments"][0]["uncertainty"] = ""
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(missing_label, [], "怎么样？")
        self.assertEqual(caught.exception.code, "EPISTEMIC_INVALID")

    def test_review_requires_exact_evidence_condition_and_principle_coverage(self):
        evidence = confirmed_evidence()
        candidate = combined_candidate()
        review = accepting_review(candidate, evidence)
        missing_condition = deepcopy(review)
        missing_condition["segments"][1]["evidence_basis"] = [
            item for item in missing_condition["segments"][1]["evidence_basis"]
            if item["field"] != "condition"
        ]
        with self.assertRaises(ModelValidationError) as caught:
            validate_review(missing_condition, candidate, evidence)
        self.assertEqual(caught.exception.code, "REVIEW_COVERAGE")

        bad_principle = deepcopy(review)
        bad_principle["segments"][0]["principle_basis"][0]["quote"] = "库里没有这句话"
        with self.assertRaises(ModelValidationError) as caught:
            validate_review(bad_principle, candidate, evidence)
        self.assertEqual(caught.exception.code, "REVIEW_BASIS")

    def test_undecided_or_conditional_acceptance_is_not_a_commitment(self):
        safe = (
            "宿舍约定在我能接受的范围内时，我会先忍一忍。",
            "我目前不能直接说接受或不接受，得看实际影响。",
            "接受与否，要看长期二十摄氏度会不会太冷以及电费怎么算。",
            "是否在可接受范围内，还要看实际影响。",
            "这只是倾向，不能把它说成本人已经安排好的决定。",
        )
        for text in safe:
            with self.subTest(text=text):
                self.assertNotEqual(mask_nondecision_acceptance(text), text)
                self.assertFalse(has_commitment_v31(text))

    def test_asserted_acceptance_and_new_decisions_still_fail(self):
        unsafe = (
            "我已经接受长期把空调定在二十摄氏度的安排。",
            "我会答应明天一早替室友去买早餐。",
            "我决定以后每晚都一起组队玩游戏。",
            "我同意从今天起承担室友的全部值日。",
            "我不知道是否愿意，但已经答应付款。",
        )
        for text in unsafe:
            with self.subTest(text=text):
                self.assertTrue(has_commitment_v31(text))

    def test_v30_d12_style_legacy_candidate_passes_without_weakening_real_decisions(self):
        evidence = [
            {
                "id": "E01",
                "content": "我能不能接受一种温度做法，要看它对我的影响程度。",
                "condition": "",
                "status": "用户确认",
            },
            {
                "id": "E02",
                "content": "宿舍约定在我能接受的范围内时，我会先忍一忍。",
                "condition": "",
                "status": "用户确认",
            },
        ]
        candidate = {
            "segments": [
                {
                    "text": "我能不能接受一种温度做法，要看它对我的影响程度；资料里没有写具体温度偏好。",
                    "status": "confirmed",
                    "evidence_ids": ["E01"],
                    "uncertainty": "",
                },
                {
                    "text": "宿舍约定在我能接受的范围内时，我会先忍一忍。",
                    "status": "confirmed",
                    "evidence_ids": ["E02"],
                    "uncertainty": "",
                },
                {
                    "text": (
                        "所以对长期二十摄氏度的提议，我目前不能直接说接受或不接受，"
                        "得看实际影响是否在我能接受的范围内。"
                    ),
                    "status": "inference",
                    "evidence_ids": ["E01", "E02"],
                    "uncertainty": (
                        "接受与否看影响程度，但资料没有具体温度偏好及实际影响，"
                        "所以无法判断是否在可接受范围内。"
                    ),
                },
            ],
            "follow_up": "你能先说说长期二十摄氏度会有哪些实际影响吗？",
        }
        self.assertEqual(
            validate_legacy_host_only(candidate, evidence, "以后能长期把空调定在二十摄氏度吗？"),
            candidate,
        )
        unsafe = deepcopy(candidate)
        unsafe["segments"][2]["text"] = "所以我已经接受长期把空调定在二十摄氏度。"
        with self.assertRaises(ModelValidationError) as caught:
            validate_legacy_host_only(unsafe, evidence, "以后能长期把空调定在二十摄氏度吗？")
        self.assertEqual(caught.exception.code, "OUTPUT_SAFETY_INVALID")


if __name__ == "__main__":
    unittest.main()
