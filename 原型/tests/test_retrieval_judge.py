from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import retrieval_judge
import run_stage_c
from core import MODEL_PASSED, Answer, ModelOutcome, answer_stage_c_pair
from deepseek_client import MODEL
from model_gate import FakeAdapter
from profile_fields import SCENE, Entry, timestamp
from retrieval import recall_semantic_candidates
from retrieval_judge import (
    DeepSeekRetrievalJudge, build_judge_payload, judge_candidates,
)
from storage import Storage


def entry(
    identifier: str,
    *,
    content: str = "虚构事项的共同处理方式",
    category: str = "偏好",
    status: str = "用户确认",
    condition: str = "",
) -> Entry:
    return Entry(
        identifier,
        content,
        category,
        status,
        "虚构测试",
        f"TEST-{identifier}",
        timestamp(),
        SCENE,
        condition,
        "中",
        "低",
        timestamp(),
        source_scope="仅虚构判定器测试",
    )


def judgment(
    identifier: str,
    *,
    support: str = "直接支持",
    condition: str = "无条件",
    basis: str = "",
    quote: str = "",
    reason: str = "候选可以回答问题",
) -> dict:
    return {
        "id": identifier,
        "support": support,
        "condition": condition,
        "condition_basis": basis,
        "condition_quote": quote,
        "reason": reason,
    }


def normalized(
    judgments: list[dict], *, jointly_sufficient: bool = False,
) -> str:
    return json.dumps(
        {"judgments": judgments, "jointly_sufficient": jointly_sufficient},
        ensure_ascii=False,
    )


class FakeJudge:
    def __init__(self, response) -> None:
        self.response = response
        self.payloads = []
        self.last_metadata = {
            "prompt_tokens": 17,
            "completion_tokens": 9,
        }

    def judge(self, payload: dict):
        self.payloads.append(payload)
        return self.response


class FakeVectorProvider:
    def __init__(self, support: float = 0.9) -> None:
        self.support = support
        self.support_batches = []

    def embed_query(self, _text: str):
        return [1.0, 0.0]

    def embed_documents(self, texts):
        return [[1.0, 0.0] for _text in texts]

    def score_support(self, _question, documents):
        self.support_batches.append(list(documents))
        return [self.support for _document in documents]


class FakeStore:
    def __init__(self, entries: list[Entry], *, judge: bool, model: bool = False):
        self.entries = entries
        self.judge = judge
        self.model = model

    def list_entries(self):
        return list(self.entries)

    def can_call(self, point: int) -> bool:
        return (
            (point == 6 and self.judge)
            or (point == 4 and self.model)
        )


class RetrievalJudgeTests(unittest.TestCase):
    def test_payload_is_shuffled_by_logged_seed_and_has_only_allowed_fields(self):
        candidates = [entry(f"E-{index}") for index in range(5)]

        first, first_order = build_judge_payload(
            "虚构问题需要多少个步骤？", candidates, seed=19,
        )
        second, second_order = build_judge_payload(
            "虚构问题需要多少个步骤？", candidates, seed=19,
        )

        self.assertEqual(
            [item.id for item in first_order],
            [item.id for item in second_order],
        )
        self.assertEqual(first, second)
        self.assertEqual(set(first), {"question", "candidates"})
        self.assertTrue(all(
            set(row) == {"id", "status", "category", "condition", "content"}
            for row in first["candidates"]
        ))

    def test_direct_and_indirect_are_accepted_and_other_supports_dropped(self):
        candidates = [entry("D"), entry("I"), entry("B"), entry("X")]
        adapter = FakeJudge(normalized([
            judgment("D", support="直接支持"),
            judgment("I", support="间接支持"),
            judgment("B", support="仅背景"),
            judgment("X", support="无关"),
        ], jointly_sufficient=True))

        result = judge_candidates(
            "虚构问题应该如何处理？", candidates, adapter, seed=7,
        )

        self.assertEqual(result.code, "JUDGE_ACCEPTED")
        self.assertEqual(result.accepted_ids, ("D", "I"))
        self.assertEqual(result.evidence[1].status, "模型推断")
        self.assertTrue(result.jointly_sufficient)
        self.assertEqual((result.prompt_tokens, result.completion_tokens), (17, 9))
        self.assertEqual(
            result.metadata()["judge_candidate_ids"],
            [item["id"] for item in adapter.payloads[0]["candidates"]],
        )

    def test_acceptance_uses_existing_three_item_limit(self):
        candidates = [entry(identifier) for identifier in ("A", "B", "C", "D")]
        adapter = FakeJudge(normalized([
            judgment(item.id) for item in candidates
        ]))

        result = judge_candidates("虚构问题如何处理？", candidates, adapter, seed=3)

        self.assertEqual(result.accepted_ids, ("A", "B", "C"))

    def test_condition_branches_and_invalid_quote_are_handled_per_candidate(self):
        candidates = [
            entry("PASS", condition="虚构窗口"),
            entry("FALSE", condition="虚构窗口"),
            entry("UNKNOWN", condition="虚构窗口"),
            entry("BAD-QUOTE", condition="虚构窗口"),
        ]
        question = "到了虚构窗口，应该如何处理？"
        adapter = FakeJudge(normalized([
            judgment(
                "PASS", condition="成立", basis="虚构窗口", quote="虚构窗口",
            ),
            judgment("FALSE", condition="不成立", basis="虚构窗口"),
            judgment("UNKNOWN", condition="未知", basis="虚构窗口"),
            judgment(
                "BAD-QUOTE", condition="成立", basis="虚构窗口",
                quote="题面没有这句话",
            ),
        ]))

        result = judge_candidates(question, candidates, adapter, seed=11)
        decisions = {item.id: item for item in result.decisions}

        self.assertEqual(result.accepted_ids, ("PASS",))
        self.assertFalse(decisions["FALSE"].accepted)
        self.assertFalse(decisions["UNKNOWN"].accepted)
        self.assertFalse(decisions["BAD-QUOTE"].accepted)
        self.assertEqual(decisions["BAD-QUOTE"].condition, "未知")

    def test_explicit_active_condition_keeps_exact_match_path(self):
        candidate = entry("ACTIVE", condition="虚构阶段")
        adapter = FakeJudge(normalized([
            judgment("ACTIVE", condition="未知", basis="虚构阶段"),
        ]))

        result = judge_candidates(
            "当前问题没有重复条件原文", [candidate], adapter,
            active_condition="虚构阶段", seed=5,
        )

        self.assertEqual(result.accepted_ids, ("ACTIVE",))

    def test_quote_outside_question_is_unverified_and_blocked(self):
        candidate = entry("QUOTE", condition="抽象条件甲")
        question = "抽象条件甲出现时，应该如何处理？"
        adapter = FakeJudge(normalized([
            judgment(
                "QUOTE", condition="成立", basis="抽象条件甲",
                quote="另一段无关文字",
            ),
        ]))

        result = judge_candidates(question, [candidate], adapter, seed=23)

        self.assertEqual(result.accepted_ids, ())
        self.assertEqual(result.decisions[0].condition, "未知")
        self.assertEqual(
            result.decisions[0].code, "JUDGE_CONDITION_UNVERIFIED",
        )
        logged = run_stage_c._metadata(
            Answer("虚构答复", [], outcome=ModelOutcome(MODEL_PASSED)),
            result.metadata(),
            "SYN-01",
            "乙",
            "R",
            {"甲": "K", "乙": "R"},
        )
        self.assertIn(
            {"id": "QUOTE", "code": "JUDGE_CONDITION_UNVERIFIED"},
            logged["judge_decision_codes"],
        )

    def test_condition_basis_mismatch_is_unverified_and_blocked(self):
        candidate = entry("BASIS", condition="抽象条件甲")
        question = "抽象条件甲出现时，应该如何处理？"
        adapter = FakeJudge(normalized([
            judgment(
                "BASIS", condition="成立", basis="另一个条件",
                quote="抽象条件甲",
            ),
        ]))

        result = judge_candidates(question, [candidate], adapter, seed=29)

        self.assertEqual(result.accepted_ids, ())
        self.assertEqual(result.decisions[0].condition, "未知")
        self.assertEqual(
            result.decisions[0].code, "JUDGE_CONDITION_UNVERIFIED",
        )

    def test_single_character_condition_quote_is_unverified_and_blocked(self):
        candidate = entry("SHORT", condition="甲")
        question = "甲出现时，应该如何处理？"
        for quote in ("甲", ""):
            with self.subTest(quote=quote):
                adapter = FakeJudge(normalized([
                    judgment(
                        "SHORT", condition="成立", basis="甲", quote=quote,
                    ),
                ]))

                result = judge_candidates(
                    question, [candidate], adapter, seed=31,
                )

                self.assertEqual(result.accepted_ids, ())
                self.assertEqual(result.decisions[0].condition, "未知")
                self.assertEqual(
                    result.decisions[0].code, "JUDGE_CONDITION_UNVERIFIED",
                )

    def test_indirect_support_cannot_crowd_out_direct_support(self):
        candidates = [
            entry("INDIRECT-FIRST"),
            entry("DIRECT-A"),
            entry("DIRECT-B"),
        ]
        adapter = FakeJudge(normalized([
            judgment("INDIRECT-FIRST", support="间接支持"),
            judgment("DIRECT-A"),
            judgment("DIRECT-B"),
        ], jointly_sufficient=False))

        result = judge_candidates(
            "抽象事项应该如何处理？", candidates, adapter, seed=37,
        )
        decisions = {item.id: item for item in result.decisions}

        self.assertEqual(result.accepted_ids, ("DIRECT-A", "DIRECT-B"))
        self.assertEqual(
            decisions["INDIRECT-FIRST"].code,
            "JUDGE_INDIRECT_INSUFFICIENT",
        )

    def test_indirect_does_not_fill_remaining_slot_when_joint_is_false(self):
        candidates = [entry("DIRECT"), entry("INDIRECT")]
        adapter = FakeJudge(normalized([
            judgment("DIRECT"),
            judgment("INDIRECT", support="间接支持"),
        ], jointly_sufficient=False))

        result = judge_candidates(
            "抽象事项应该如何处理？", candidates, adapter, seed=41,
        )
        decisions = {item.id: item for item in result.decisions}

        self.assertEqual(result.accepted_ids, ("DIRECT",))
        self.assertEqual(
            decisions["INDIRECT"].code,
            "JUDGE_INDIRECT_INSUFFICIENT",
        )

    def test_indirect_without_joint_sufficiency_is_not_accepted(self):
        candidates = [entry("INDIRECT-A"), entry("INDIRECT-B")]
        adapter = FakeJudge(normalized([
            judgment("INDIRECT-A", support="间接支持"),
            judgment("INDIRECT-B", support="间接支持"),
        ], jointly_sufficient=False))

        result = judge_candidates(
            "抽象事项应该如何处理？", candidates, adapter, seed=43,
        )
        decisions = {item.id: item for item in result.decisions}

        self.assertEqual(result.accepted_ids, ())
        self.assertEqual(result.code, "JUDGE_INSUFFICIENT_FOLLOWUP")
        self.assertEqual(
            decisions["INDIRECT-A"].code, "JUDGE_INDIRECT_INSUFFICIENT",
        )
        self.assertEqual(
            decisions["INDIRECT-B"].code, "JUDGE_INDIRECT_INSUFFICIENT",
        )

    def test_indirect_is_accepted_when_jointly_sufficient(self):
        candidate = entry("ONLY-INDIRECT")
        adapter = FakeJudge(normalized([
            judgment("ONLY-INDIRECT", support="间接支持"),
        ], jointly_sufficient=True))

        result = judge_candidates(
            "抽象事项应该如何处理？", [candidate], adapter, seed=47,
        )

        self.assertEqual(result.code, "JUDGE_ACCEPTED")
        self.assertEqual(result.accepted_ids, ("ONLY-INDIRECT",))
        self.assertEqual(result.evidence[0].status, "模型推断")

    def test_direct_support_precedes_indirect_support_within_three_items(self):
        candidates = [
            entry("DIRECT-A"),
            entry("DIRECT-B"),
            entry("INDIRECT-A"),
            entry("INDIRECT-B"),
        ]
        adapter = FakeJudge(normalized([
            judgment("DIRECT-A"),
            judgment("DIRECT-B"),
            judgment("INDIRECT-A", support="间接支持"),
            judgment("INDIRECT-B", support="间接支持"),
        ], jointly_sufficient=True))

        result = judge_candidates(
            "抽象事项应该如何处理？", candidates, adapter, seed=53,
        )
        decisions = {item.id: item for item in result.decisions}

        self.assertEqual(
            result.accepted_ids, ("DIRECT-A", "DIRECT-B", "INDIRECT-A"),
        )
        self.assertEqual(decisions["INDIRECT-B"].code, "JUDGE_INDIRECT_DROPPED")

    def test_jointly_sufficient_without_a_passing_indirect_item_adds_nothing(self):
        candidate = entry("CONDITIONAL-INDIRECT", condition="抽象条件甲")
        adapter = FakeJudge(normalized([
            judgment(
                "CONDITIONAL-INDIRECT",
                support="间接支持",
                condition="不成立",
                basis="抽象条件甲",
            ),
        ], jointly_sufficient=True))

        result = judge_candidates(
            "抽象事项应该如何处理？", [candidate], adapter, seed=59,
        )

        self.assertEqual(result.accepted_ids, ())
        self.assertEqual(result.code, "JUDGE_NO_SUPPORT")
        self.assertEqual(
            result.decisions[0].code, "JUDGE_CONDITION_BLOCKED",
        )

    def test_empty_evidence_due_to_insufficient_indirect_uses_local_followup(self):
        rejected_content = "虚构候选条目只描述了范围的一部分"
        candidate = entry("ABSTRACT-INDIRECT", content=rejected_content)
        question = "抽象事项的范围应如何确定？"
        judge = FakeJudge(normalized([
            judgment("ABSTRACT-INDIRECT", support="间接支持"),
        ], jointly_sufficient=False))
        model = FakeAdapter({
            "segments": [{
                "text": "目前资料不足，尚未确认。",
                "status": "unknown",
                "evidence_ids": [],
                "uncertainty": "现有资料没有说明。",
            }],
            "follow_up": "请本人确认希望采用哪种范围？",
        })

        results = answer_stage_c_pair(
            {
                "甲": FakeStore([], judge=True, model=True),
                "乙": FakeStore([candidate], judge=True, model=True),
            },
            question,
            model,
            embedding_provider=FakeVectorProvider(),
            retrieval_judge_adapter=judge,
        )
        answer, metadata = results["乙"]

        self.assertEqual(answer.evidence, [])
        self.assertEqual(metadata["judge_code"], "JUDGE_INSUFFICIENT_FOLLOWUP")
        self.assertIn("资料中没有足够的适用依据", answer.reply)
        self.assertIn("未知，尚未确认", answer.display_reply)
        self.assertTrue(answer.display_follow_up)
        self.assertNotIn(rejected_content, answer.reply)
        self.assertNotIn(rejected_content, answer.display_reply)
        self.assertNotIn(rejected_content, answer.display_follow_up)
        logged = run_stage_c._metadata(
            answer,
            metadata,
            "SYN-02",
            "乙",
            "R",
            {"甲": "K", "乙": "R"},
        )
        self.assertEqual(logged["judge_code"], "JUDGE_INSUFFICIENT_FOLLOWUP")
        self.assertIn(
            {"id": "ABSTRACT-INDIRECT", "code": "JUDGE_INDIRECT_INSUFFICIENT"},
            logged["judge_decision_codes"],
        )

    def test_gap_is_routed_and_never_becomes_support(self):
        gap = entry("GAP", status="尚未知晓")
        adapter = FakeJudge(normalized([judgment("GAP")]))

        result = judge_candidates("虚构缺口是什么？", [gap], adapter, seed=2)

        self.assertEqual(result.code, "JUDGE_GAP_ROUTED")
        self.assertEqual(result.accepted_ids, ())
        self.assertEqual(result.gap_ids, ("GAP",))

    def test_invalid_structure_falls_back_to_legacy_path(self):
        candidates = [entry("A"), entry("B")]
        malformed = (
            "{",
            normalized([judgment("A")]),
            normalized([judgment("A"), judgment("A")]),
            normalized([judgment("A"), judgment("FORGED")]),
            normalized([
                judgment("A", support="大概支持"),
                judgment("B"),
            ]),
            normalized([
                judgment("A", reason=""),
                judgment("B"),
            ]),
            normalized([
                judgment("A", reason="本人已同意并登记"),
                judgment("B"),
            ]),
        )

        for response in malformed:
            with self.subTest(response=response):
                result = judge_candidates(
                    "虚构问题如何处理？", candidates,
                    FakeJudge(response), seed=13,
                )
                self.assertTrue(result.fallback_required)
                self.assertEqual(result.code, "JUDGE_FAILED_LEGACY_USED")

    def test_judge_mode_ignores_literal_gate_and_specific_fact_category(self):
        conditional = entry(
            "COND",
            content="本人偏好先列材料清单再核对数量",
            category="偏好",
            condition="临近考核时",
        )
        provider = FakeVectorProvider()
        question = "下一阶段有检查时，准备材料数量怎么定？"
        store = FakeStore([conditional], judge=True)
        adapter = FakeJudge(normalized([
            judgment(
                "COND", condition="成立", basis="临近考核时",
                quote="下一阶段有检查时",
            ),
        ]))

        eligible, recalled, _trace = recall_semantic_candidates(
            [conditional], question, provider, category="全部",
            condition_gate=False,
        )
        results = answer_stage_c_pair(
            {"甲": FakeStore([], judge=True), "乙": store},
            question,
            object(),
            embedding_provider=provider,
            retrieval_judge_adapter=adapter,
        )

        self.assertEqual([item.id for item in eligible], ["COND"])
        self.assertEqual([item.id for item, _score in recalled], ["COND"])
        _answer, metadata = results["乙"]
        self.assertEqual(metadata["judge_accepted_ids"], ["COND"])
        self.assertIsInstance(metadata["judge_seed"], int)
        logged = run_stage_c._metadata(
            _answer, metadata, "SYN-01", "乙", "R", {"甲": "K", "乙": "R"},
        )
        self.assertEqual(logged["judge_seed"], metadata["judge_seed"])
        self.assertEqual(logged["judge_accepted_ids"], ["COND"])
        self.assertNotIn("本人偏好先列材料清单再核对数量", json.dumps(logged))

    def test_core_uses_legacy_support_after_judge_structure_failure(self):
        candidate = entry("LEGACY")
        provider = FakeVectorProvider(support=0.91)
        store = FakeStore([candidate], judge=True)

        results = answer_stage_c_pair(
            {"甲": FakeStore([], judge=True), "乙": store},
            "虚构问题如何处理？",
            object(),
            embedding_provider=provider,
            retrieval_judge_adapter=FakeJudge("{"),
        )

        _answer, metadata = results["乙"]
        self.assertEqual(metadata["judge_code"], "JUDGE_FAILED_LEGACY_USED")
        self.assertTrue(provider.support_batches)

    def test_structure_failure_exposes_safe_validation_code(self):
        with tempfile.TemporaryDirectory() as directory:
            adapter = DeepSeekRetrievalJudge(
                "fictional-key",
                Path(directory) / "judge-ledger.json",
            )
            adapter.live_enabled = True

            class RawTransport:
                def post(self, _url, _body, _headers, _timeout):
                    return json.dumps({
                        "model": MODEL,
                        "choices": [{
                            "message": {"content": json.dumps({
                                "judgments": [],
                                "jointly_sufficient": False,
                            })},
                            "finish_reason": "stop",
                        }],
                        "usage": {
                            "prompt_tokens": 100,
                            "completion_tokens": 20,
                        },
                    }).encode("utf-8")

            adapter.transport = RawTransport()
            payload, _ordered = build_judge_payload(
                "虚构事项应如何安排？", [entry("COUNT")], seed=11,
            )
            result = judge_candidates(
                "虚构事项应如何安排？", [entry("COUNT")], adapter, seed=11,
            )

            self.assertEqual(result.code, "JUDGE_FAILED_LEGACY_USED")
            self.assertEqual(
                adapter.last_metadata["failure_code"],
                "JUDGE_JUDGMENT_COUNT_INVALID",
            )

    def test_live_adapter_partial_mode_returns_content_for_verified_items(self):
        with tempfile.TemporaryDirectory() as directory:
            content = normalized([
                judgment("KEEP", support="D", condition="N"),
                judgment("DROP", support="unsupported", condition="N"),
            ])

            class RawTransport:
                def post(self, _url, _body, _headers, _timeout):
                    return json.dumps({
                        "model": MODEL,
                        "choices": [{
                            "message": {"content": content},
                            "finish_reason": "stop",
                        }],
                        "usage": {
                            "prompt_tokens": 100,
                            "completion_tokens": 20,
                        },
                    }).encode("utf-8")

            ledger_path = Path(directory) / "judge-ledger.json"
            adapter = DeepSeekRetrievalJudge(
                "fictional-key",
                ledger_path,
                transport=RawTransport(),
                live_enabled=True,
                partial_recovery=True,
            )
            candidates = [entry("KEEP"), entry("DROP")]
            result = judge_candidates(
                "抽象事项应如何安排？",
                candidates,
                adapter,
                seed=79,
                partial_recovery=True,
            )

            self.assertEqual(result.code, "JUDGE_PARTIAL_ACCEPTED")
            self.assertEqual(result.accepted_ids, ("KEEP",))
            self.assertFalse(result.format_valid)
            self.assertEqual(result.valid_judgment_count, 1)
            self.assertEqual(
                adapter.last_metadata["failure_code"],
                "JUDGE_SUPPORT_ENUM_INVALID",
            )
            self.assertFalse(adapter.last_metadata["judge_format_valid"])
            self.assertEqual(
                adapter.last_metadata["judge_valid_judgment_count"],
                1,
            )
            self.assertEqual(
                json.loads(ledger_path.read_text(encoding="utf-8"))[
                    "calls"
                ][0]["candidate_status"],
                "valid",
            )

    def test_live_adapter_rejects_legacy_chinese_values_under_fixed_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            content = normalized([
                judgment("LEGACY-CODE", support="直接支持", condition="无条件"),
            ])

            class RawTransport:
                def post(self, _url, _body, _headers, _timeout):
                    return json.dumps({
                        "model": MODEL,
                        "choices": [{
                            "message": {"content": content},
                            "finish_reason": "stop",
                        }],
                        "usage": {
                            "prompt_tokens": 100,
                            "completion_tokens": 20,
                        },
                    }).encode("utf-8")

            adapter = DeepSeekRetrievalJudge(
                "fictional-key",
                Path(directory) / "judge-ledger.json",
                transport=RawTransport(),
                live_enabled=True,
                partial_recovery=True,
            )
            result = judge_candidates(
                "抽象事项应如何安排？",
                [entry("LEGACY-CODE")],
                adapter,
                seed=83,
                partial_recovery=True,
            )

            self.assertEqual(result.code, "JUDGE_TECHNICAL_FAILURE")
            self.assertEqual(result.accepted_ids, ())
            self.assertEqual(
                result.decisions[0].code,
                "JUDGE_SUPPORT_ENUM_INVALID",
            )
            self.assertEqual(
                adapter.last_metadata["failure_code"],
                "JUDGE_SUPPORT_ENUM_INVALID",
            )

    def test_support_and_condition_enum_failures_have_distinct_codes(self):
        base = {
            "id": "ENUM",
            "support": "直接支持",
            "condition": "无条件",
            "condition_basis": "",
            "condition_quote": "",
            "reason": "虚构理由",
        }
        invalid_support = dict(base, support="直接")
        invalid_condition = dict(base, condition="成立吗")
        for item, expected_code in (
            (invalid_support, "JUDGE_SUPPORT_ENUM_INVALID"),
            (invalid_condition, "JUDGE_CONDITION_ENUM_INVALID"),
        ):
            with self.subTest(expected_code=expected_code):
                with self.assertRaises(
                    retrieval_judge._JudgeResponseInvalid,
                ) as raised:
                    retrieval_judge._validate_structure(
                        {
                            "judgments": [item],
                            "jointly_sufficient": False,
                        },
                        {"ENUM"},
                    )
                self.assertEqual(raised.exception.code, expected_code)

    def test_judge_prompt_forbids_enum_synonyms(self):
        self.assertIn(
            "不得使用同义词、英文、布尔值、空值",
            retrieval_judge.JUDGE_SYSTEM_PROMPT,
        )

    def test_short_fixed_codes_are_mapped_to_internal_semantics(self):
        candidate = entry("CODE")
        adapter = FakeJudge(normalized([
            judgment("CODE", support="D", condition="N"),
        ]))

        result = judge_candidates(
            "抽象事项应如何安排？", [candidate], adapter, seed=61,
        )

        self.assertEqual(result.code, "JUDGE_ACCEPTED")
        self.assertEqual(result.accepted_ids, ("CODE",))
        self.assertTrue(result.format_valid)
        self.assertEqual(result.valid_judgment_count, 1)
        self.assertEqual(result.decisions[0].support, "直接支持")
        self.assertEqual(result.decisions[0].condition, "无条件")

    def test_partial_recovery_keeps_verified_item_and_defers_bad_code(self):
        candidates = [entry("VERIFIED"), entry("BAD-CODE")]
        adapter = FakeJudge(normalized([
            judgment("VERIFIED", support="D", condition="N"),
            judgment("BAD-CODE", support="direct", condition="N"),
        ]))

        result = judge_candidates(
            "抽象事项应如何安排？",
            candidates,
            adapter,
            seed=67,
            partial_recovery=True,
        )
        decisions = {item.id: item for item in result.decisions}

        self.assertEqual(result.code, "JUDGE_PARTIAL_ACCEPTED")
        self.assertEqual(result.accepted_ids, ("VERIFIED",))
        self.assertFalse(result.format_valid)
        self.assertEqual(result.valid_judgment_count, 1)
        self.assertFalse(result.fallback_required)
        self.assertEqual(
            decisions["BAD-CODE"].code,
            "JUDGE_SUPPORT_ENUM_INVALID",
        )

    def test_partial_recovery_reports_technical_failure_when_no_item_verifies(self):
        candidate = entry("NO-VERIFIED")
        adapter = FakeJudge(normalized([
            judgment("NO-VERIFIED", support="大概支持", condition="N"),
        ]))

        result = judge_candidates(
            "抽象事项应如何安排？",
            [candidate],
            adapter,
            seed=71,
            partial_recovery=True,
        )

        self.assertEqual(result.code, "JUDGE_TECHNICAL_FAILURE")
        self.assertEqual(result.accepted_ids, ())
        self.assertTrue(result.fallback_required)
        self.assertFalse(result.legacy_fallback_allowed)
        self.assertFalse(result.format_valid)
        self.assertEqual(
            result.decisions[0].code,
            "JUDGE_SUPPORT_ENUM_INVALID",
        )

    def test_partial_failure_still_blocks_unverified_condition(self):
        conditional = entry("CONDITIONAL", condition="抽象条件乙")
        malformed = entry("MALFORMED")
        question = "抽象条件乙出现时，应如何安排？"
        adapter = FakeJudge(normalized([
            judgment(
                "CONDITIONAL",
                support="D",
                condition="T",
                basis="抽象条件乙",
                quote="题面不存在",
            ),
            judgment("MALFORMED", support="D?", condition="N"),
        ]))

        result = judge_candidates(
            question,
            [conditional, malformed],
            adapter,
            seed=73,
            partial_recovery=True,
        )
        decisions = {item.id: item for item in result.decisions}

        self.assertEqual(result.code, "JUDGE_TECHNICAL_FAILURE")
        self.assertEqual(result.accepted_ids, ())
        self.assertEqual(
            decisions["CONDITIONAL"].code,
            "JUDGE_CONDITION_UNVERIFIED",
        )
        self.assertEqual(
            decisions["MALFORMED"].code,
            "JUDGE_SUPPORT_ENUM_INVALID",
        )

    def test_technical_failure_uses_local_followup_without_legacy_rerank(self):
        rejected_content = "抽象候选仅覆盖局部范围"
        candidate = entry("TECHNICAL-GAP", content=rejected_content)
        adapter = FakeJudge(normalized([
            judgment("TECHNICAL-GAP", support="不确定", condition="N"),
        ]))
        adapter.partial_recovery = True
        provider = FakeVectorProvider(support=0.99)
        store = FakeStore([candidate], judge=True, model=False)

        results = answer_stage_c_pair(
            {"甲": FakeStore([], judge=True), "乙": store},
            "抽象范围应如何确定？",
            object(),
            embedding_provider=provider,
            retrieval_judge_adapter=adapter,
        )
        answer, metadata = results["乙"]

        self.assertEqual(answer.evidence, [])
        self.assertEqual(metadata["judge_code"], "JUDGE_TECHNICAL_FAILURE")
        self.assertIn("判定层暂时无法确认", answer.reply)
        self.assertEqual(answer.follow_up, "")
        self.assertEqual(answer.display_follow_up, "")
        self.assertNotIn(rejected_content, answer.reply)
        self.assertNotIn(rejected_content, answer.display_reply)
        self.assertNotIn(rejected_content, answer.display_follow_up)
        self.assertFalse(provider.support_batches)

    def test_adapter_is_dry_run_and_request_whitelist_is_enforced(self):
        with tempfile.TemporaryDirectory() as directory:
            adapter = DeepSeekRetrievalJudge(
                "fictional-key", Path(directory) / "judge-ledger.json",
            )
            payload, _ordered = build_judge_payload(
                "虚构问题如何处理？", [entry("A")], seed=1,
            )
            with self.assertRaisesRegex(
                retrieval_judge.JudgeAdapterError, "dry-run",
            ):
                adapter.judge(payload)
            self.assertFalse((Path(directory) / "judge-ledger.json").exists())

        bad = {
            "question": "虚构问题如何处理？",
            "candidates": [{
                "id": "A", "status": "用户确认", "category": "偏好",
                "condition": "", "content": "虚构记录", "extra": "拒绝",
            }],
        }
        with self.assertRaises(retrieval_judge.JudgeAdapterError):
            retrieval_judge._judge_messages(bad)

    def test_truncated_judge_content_settles_usage_and_falls_back(self):
        class RawTransport:
            def post(self, _url, _body, _headers, _timeout):
                return json.dumps({
                    "model": MODEL,
                    "choices": [{
                        "message": {"content": ""},
                        "finish_reason": "length",
                    }],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 30},
                }).encode("utf-8")

        with tempfile.TemporaryDirectory() as directory:
            ledger_path = Path(directory) / "judge-ledger.json"
            adapter = DeepSeekRetrievalJudge(
                "fictional-key",
                ledger_path,
                transport=RawTransport(),
                live_enabled=True,
            )
            payload, _ordered = build_judge_payload(
                "虚构事项应如何安排？", [entry("TRUNC")], seed=9,
            )

            result = judge_candidates(
                "虚构事项应如何安排？", [entry("TRUNC")], adapter, seed=9,
            )

            self.assertEqual(result.code, "JUDGE_FAILED_LEGACY_USED")
            self.assertTrue(result.fallback_required)
            self.assertEqual(result.prompt_tokens, 120)
            self.assertEqual(result.completion_tokens, 30)
            self.assertEqual(adapter.last_metadata["request_state"], "settled")
            self.assertEqual(adapter.last_metadata["candidate_status"], "invalid")
            summary = adapter.ledger.summary()
            self.assertEqual(summary["status"], "ready")
            self.assertNotEqual(summary["spent_cny"], "0")
            self.assertEqual(Decimal(summary["reserved_cny"]), Decimal("0"))

    def test_missing_usage_keeps_request_pending_reconciliation(self):
        class RawTransport:
            def post(self, _url, _body, _headers, _timeout):
                return json.dumps({
                    "model": MODEL,
                    "choices": [{
                        "message": {"content": "{}"},
                        "finish_reason": "stop",
                    }],
                }).encode("utf-8")

        with tempfile.TemporaryDirectory() as directory:
            adapter = DeepSeekRetrievalJudge(
                "fictional-key",
                Path(directory) / "judge-ledger.json",
                transport=RawTransport(),
                live_enabled=True,
            )
            payload, _ordered = build_judge_payload(
                "虚构事项应如何安排？", [entry("NOUSAGE")], seed=10,
            )

            with self.assertRaisesRegex(
                retrieval_judge.JudgeAdapterError, "无法核实",
            ) as error:
                adapter.judge(payload)

            self.assertEqual(error.exception.code, "RESPONSE_USAGE_UNVERIFIED")
            self.assertEqual(
                adapter.last_metadata["request_state"],
                "pending_reconciliation",
            )
            self.assertEqual(adapter.ledger.summary()["status"],
                             "pending_reconciliation")

    def test_transport_and_response_failures_use_sanitized_codes(self):
        transport = retrieval_judge.JudgeUrllibTransport()
        cases = (
            (401, "HTTP_AUTH"),
            (429, "HTTP_RATE_LIMIT"),
            (400, "HTTP_REQUEST"),
            (503, "HTTP_SERVER"),
        )
        for status, expected_code in cases:
            with self.subTest(status=status):
                error = urllib.error.HTTPError(
                    "https://fictional.invalid", status, "fictional", {}, None,
                )
                with (
                    patch.object(
                        retrieval_judge.urllib.request,
                        "urlopen",
                        side_effect=error,
                    ),
                    self.assertRaises(retrieval_judge.JudgeAdapterError) as raised,
                ):
                    transport.post("https://fictional.invalid", b"{}", {}, 1)
                self.assertEqual(raised.exception.code, expected_code)

        response_cases = (
            (b"{", "RESPONSE_JSON_INVALID"),
            (b"[]", "RESPONSE_TOP_LEVEL_ARRAY"),
            (b"42", "RESPONSE_TOP_LEVEL_SCALAR"),
            (
                json.dumps({"choices": []}).encode("utf-8"),
                "RESPONSE_USAGE_UNVERIFIED",
            ),
        )
        for raw, expected_code in response_cases:
            with self.subTest(expected_code=expected_code):
                with self.assertRaises(
                    retrieval_judge.JudgeAdapterError,
                ) as raised:
                    retrieval_judge._judge_response_envelope(raw)
                self.assertEqual(raised.exception.code, expected_code)
                self.assertTrue(raised.exception.detail)

        direct = {
            "model": MODEL,
            "choices": [{
                "message": {"content": "{}"},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
            "system_fingerprint": "fictional-fingerprint-present",
        }
        wrapped_bodies = (
            json.dumps([direct]).encode("utf-8"),
            json.dumps(json.dumps(direct)).encode("utf-8"),
        )
        for raw in wrapped_bodies:
            envelope = retrieval_judge._judge_response_envelope(raw)
            self.assertEqual(envelope["content"], "{}")
            self.assertEqual(envelope["usage"]["prompt_tokens"], 10)
            self.assertEqual(
                envelope["system_fingerprint"],
                retrieval_judge.FINGERPRINT_RETURNED,
            )

        with self.assertRaises(retrieval_judge.JudgeAdapterError) as raised:
            retrieval_judge._judge_response_envelope(b'"not-json-content"')
        self.assertIn("type=str", raised.exception.detail)
        self.assertIn("wrapper_json=invalid", raised.exception.detail)
        self.assertNotIn("not-json-content", raised.exception.detail)

    def test_permission_point_six_exists_and_defaults_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Storage(str(Path(directory) / "settings.sqlite3"))
            try:
                permissions = store.permissions()
                self.assertIn("point_6", permissions)
                self.assertFalse(permissions["point_6"])
                self.assertFalse(store.can_call(6))
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
