"""Offline contract tests for unified v6 negotiation-turn candidates."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from demo_v6 import (  # noqa: E402
    _accept_initiative,
    run_scripted_demo,
    save_outputs,
)
from development_cases import (  # noqa: E402
    EVENT_ID,
    LU,
    LU_CONTENT,
    TOPIC,
    XU,
    XU_CONDITION,
    XU_CONTENT,
    build_room,
)
from protocol import (  # noqa: E402
    AuthorizedSupplement,
    DeliberationContext,
    ExpressionKind,
)
from turn_contract import (  # noqa: E402
    ModelValidationError,
    SCHEMA_ID,
)


def _event_ready_room():
    room, coordinator = build_room()
    _accept_initiative(room)
    room.run_event(EVENT_ID)
    return room, coordinator


def _quote_xu(field: str = "content") -> dict[str, object]:
    quote = XU_CONDITION if field == "condition" else XU_CONTENT
    return {
        "type": "quote",
        "evidence_id": "xu-power-1",
        "field": field,
        "quote": quote,
    }


def _base_turn() -> dict[str, object]:
    return {
        "topic": TOPIC,
        "kind": "preference",
        "stance": "concern",
        "reply_to": "",
        "ready_for_rules": False,
        "terms": None,
    }


def _base_candidate() -> dict[str, object]:
    return {
        "claims": [_quote_xu()],
        "follow_up": None,
        "turn": _base_turn(),
    }


def _proposal_terms(*, scope: str = "仅用于本轮宿舍模拟，不自动成为现实承诺。") -> dict[str, str]:
    return {
        "title": "测试充电时段",
        "trigger": "测试中的公共桌充电",
        "action": "测试中由最后使用者拔掉电源",
        "exception": "额外设备先询问对方",
        "scope": scope,
    }


def _proposal_candidate() -> dict[str, object]:
    raw = _base_candidate()
    raw["claims"].append(
        {
            "type": "proposal",
            "action": "给公共插线板设定学习充电时段",
            "principle_ids": ["G06"],
        }
    )
    raw["turn"] = {
        "topic": TOPIC,
        "kind": "proposal",
        "stance": "support",
        "reply_to": "",
        "ready_for_rules": True,
        "terms": _proposal_terms(),
    }
    return raw


def _unknown_candidate() -> dict[str, object]:
    return {
        "claims": [
            {
                "type": "unknown_text",
                "text": "我还没有确认自己愿意接受的连续充电上限。",
                "status": "unknown",
                "evidence_ids": [],
                "principle_ids": [],
                "uncertainty": "这里仍有私人接受范围需要本人确认。",
            }
        ],
        "follow_up": "你希望最多连续给笔记本电脑充电多久？",
        "turn": {
            "topic": TOPIC,
            "kind": "question",
            "stance": "ask",
            "reply_to": "",
            "ready_for_rules": False,
            "terms": None,
        },
    }


class UnifiedTurnContractV6Tests(unittest.TestCase):
    def test_complete_demo_uses_one_unified_candidate_per_turn(self):
        with patch.object(
            socket,
            "socket",
            side_effect=AssertionError("v6 离线演示不允许创建套接字"),
        ):
            room = run_scripted_demo()
            with tempfile.TemporaryDirectory() as temp:
                state_path, trace_path, report_path = save_outputs(
                    room,
                    Path(temp),
                )
                state = json.loads(state_path.read_text(encoding="utf-8"))
                trace = json.loads(trace_path.read_text(encoding="utf-8"))
                reports = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(state["turn_contract"], SCHEMA_ID)
        self.assertEqual(state["external_model_calls"], 0)
        self.assertEqual(len(trace["entries"]), 3)
        for entry in trace["entries"]:
            self.assertEqual(
                set(entry["candidate"]),
                {"claims", "follow_up", "turn"},
            )
        self.assertEqual(
            [entry["candidate"]["turn"]["kind"] for entry in trace["entries"]],
            ["preference", "proposal", "response"],
        )
        self.assertEqual(
            [len(entry["conditions"]) for entry in trace["entries"]],
            [0, 0, 1],
        )
        self.assertEqual(trace["entries"][2]["conditions"], [XU_CONDITION])
        session = state["room"]["negotiation_sessions"][0]
        self.assertEqual(session["status"], "converged")
        self.assertEqual(session["ready_by"], [XU, LU])
        self.assertEqual(len(state["room"]["rules"]), 1)
        self.assertEqual(state["room"]["rules"][0]["status"], "confirmed")
        self.assertEqual(reports["reports"][0]["rule_ids"], ["rule-001"])

    def test_v38_validator_rejects_rewritten_quote_before_room_changes(self):
        room, _ = _event_ready_room()
        raw = _base_candidate()
        raw["claims"][0]["quote"] = XU_CONTENT + "改写"
        room.agents[XU] = replace(
            room.agents[XU],
            provider=lambda context, typed_context: raw,
        )
        with self.assertRaises(ModelValidationError) as caught:
            room.run_negotiation(EVENT_ID)
        self.assertEqual(caught.exception.code, "QUOTE_INVALID")
        self.assertEqual(room.negotiation_sessions, {})
        self.assertEqual(room.messages, [])

    def test_other_owners_evidence_cannot_enter_the_unified_candidate(self):
        room, _ = _event_ready_room()
        raw = _base_candidate()
        raw["claims"] = [
            {
                "type": "quote",
                "evidence_id": "lu-power-1",
                "field": "content",
                "quote": LU_CONTENT,
            }
        ]
        room.agents[XU] = replace(
            room.agents[XU],
            provider=lambda context, typed_context: raw,
        )
        with self.assertRaises(ModelValidationError) as caught:
            room.run_negotiation(EVENT_ID)
        self.assertEqual(caught.exception.code, "SOURCE_INVALID")
        self.assertEqual(room.messages, [])

    def test_unknown_candidate_cannot_mark_ready_or_claim_to_be_response(self):
        room, _ = _event_ready_room()
        original = room.agents[XU]
        ready = _unknown_candidate()
        ready["turn"]["ready_for_rules"] = True
        room.agents[XU] = replace(
            original,
            provider=lambda context, typed_context: ready,
        )
        with self.assertRaisesRegex(Exception, "不能标记可起草"):
            room.run_negotiation(EVENT_ID)

        response = _unknown_candidate()
        response["turn"]["kind"] = "response"
        response["turn"]["stance"] = "support"
        room.agents[XU] = replace(
            original,
            provider=lambda context, typed_context: response,
        )
        with self.assertRaisesRegex(Exception, "ask 公开追问"):
            room.run_negotiation(EVENT_ID)
        self.assertEqual(room.messages, [])

    def test_valid_unknown_is_one_public_question_and_blocks_rules(self):
        room, coordinator = _event_ready_room()
        raw = _unknown_candidate()
        room.agents[XU] = replace(
            room.agents[XU],
            provider=lambda context, typed_context: raw,
        )
        created = room.run_negotiation(EVENT_ID, max_turns=2)
        self.assertEqual(created[0].kind, ExpressionKind.QUESTION)
        self.assertEqual(created[0].source_refs, ())
        self.assertIn("你希望最多连续", created[0].summary)
        self.assertEqual(
            room.negotiation_sessions[EVENT_ID].status,
            "max_turns_reached",
        )
        self.assertEqual(
            room.propose_structured_rules(EVENT_ID, coordinator),
            (),
        )

    def test_proposal_turn_requires_both_typed_proposal_and_terms(self):
        room, _ = _event_ready_room()
        original = room.agents[XU]
        no_terms = _proposal_candidate()
        no_terms["turn"]["terms"] = None
        room.agents[XU] = replace(
            original,
            provider=lambda context, typed_context: no_terms,
        )
        with self.assertRaisesRegex(Exception, "同时含类型化 proposal"):
            room.run_negotiation(EVENT_ID)

        no_claim = _base_candidate()
        no_claim["turn"] = {
            "topic": TOPIC,
            "kind": "proposal",
            "stance": "support",
            "reply_to": "",
            "ready_for_rules": True,
            "terms": _proposal_terms(),
        }
        room.agents[XU] = replace(
            original,
            provider=lambda context, typed_context: no_claim,
        )
        with self.assertRaisesRegex(Exception, "同时含类型化 proposal"):
            room.run_negotiation(EVENT_ID)
        self.assertEqual(room.messages, [])

    def test_non_proposal_turn_cannot_carry_terms_or_proposal_claim(self):
        room, _ = _event_ready_room()
        original = room.agents[XU]
        with_terms = _base_candidate()
        with_terms["turn"]["terms"] = _proposal_terms()
        room.agents[XU] = replace(
            original,
            provider=lambda context, typed_context: with_terms,
        )
        with self.assertRaisesRegex(Exception, "非 proposal"):
            room.run_negotiation(EVENT_ID)

        with_claim = _base_candidate()
        with_claim["claims"].append(
            {
                "type": "proposal",
                "action": "给公共插线板设定学习充电时段",
                "principle_ids": ["G06"],
            }
        )
        room.agents[XU] = replace(
            original,
            provider=lambda context, typed_context: with_claim,
        )
        with self.assertRaisesRegex(Exception, "只能出现在 proposal"):
            room.run_negotiation(EVENT_ID)

    def test_scope_ready_and_exact_envelope_shapes_fail_closed(self):
        room, _ = _event_ready_room()
        original = room.agents[XU]
        cases = []
        bad_scope = _proposal_candidate()
        bad_scope["turn"]["terms"]["scope"] = "适用于现实生活"
        cases.append((bad_scope, "仅限模拟"))
        bad_ready = _base_candidate()
        bad_ready["turn"]["ready_for_rules"] = 1
        cases.append((bad_ready, "布尔值"))
        extra = _base_candidate()
        extra["adapter_frame"] = {}
        cases.append((extra, "顶层必须恰有"))
        for raw, pattern in cases:
            with self.subTest(pattern=pattern):
                room.agents[XU] = replace(
                    original,
                    provider=lambda context, typed_context, value=raw: value,
                )
                with self.assertRaisesRegex(Exception, pattern):
                    room.run_negotiation(EVENT_ID)
        self.assertEqual(room.messages, [])

    def test_general_norm_cannot_pose_as_personal_preference(self):
        room, _ = _event_ready_room()
        raw = {
            "claims": [
                {
                    "type": "general_norm_text",
                    "text": "可以先把公共充电安排说清楚再决定。",
                    "status": "general_norm",
                    "evidence_ids": [],
                    "principle_ids": ["G06"],
                    "uncertainty": "这只是可纠正的通用默认，不是本人已经确认的特色或现实决定。",
                }
            ],
            "follow_up": None,
            "turn": _base_turn(),
        }
        room.agents[XU] = replace(
            room.agents[XU],
            provider=lambda context, typed_context: raw,
        )
        with self.assertRaisesRegex(Exception, "自己的来源"):
            room.run_negotiation(EVENT_ID)

    def test_authorized_supplement_is_ephemeral_evidence_in_unified_turn(self):
        room, _ = _event_ready_room()
        answer = "这次模拟里，我愿意在23:00后把自己那台电脑拔掉。"
        context = DeliberationContext(
            owner_id=XU,
            event=room.events[EVENT_ID],
            topics=(TOPIC,),
            transcript=(),
            own_authorized=(
                AuthorizedSupplement(
                    "clarification-v6-test",
                    TOPIC,
                    "最后离开时谁负责拔电源？",
                    answer,
                ),
            ),
            confirmed_rules=(),
            turn_index=0,
            max_turns=8,
        )
        raw = {
            "claims": [
                {
                    "type": "quote",
                    "evidence_id": "clarification-v6-test",
                    "field": "content",
                    "quote": answer,
                }
            ],
            "follow_up": None,
            "turn": _base_turn(),
        }
        room.agents[XU] = replace(
            room.agents[XU],
            provider=lambda deliberation, typed_context: raw,
        )
        draft = room.agents[XU].deliberate(context)
        self.assertEqual(draft.source_refs, ("clarification-v6-test",))
        self.assertIn(answer, draft.summary)
        self.assertEqual(room.profiles[XU].records[0].record_id, "xu-power-1")

    def test_prompt_uses_closed_unified_schema_without_authorizing_calls(self):
        from turn_contract import GENERATION_PROMPT

        self.assertIn("顶层恰有 claims、follow_up、turn", GENERATION_PROMPT)
        self.assertIn("kind 为 proposal", GENERATION_PROMPT)
        self.assertIn("ready_for_rules 必须是 false", GENERATION_PROMPT)
        self.assertIn("外部模型", GENERATION_PROMPT)


if __name__ == "__main__":
    unittest.main()
