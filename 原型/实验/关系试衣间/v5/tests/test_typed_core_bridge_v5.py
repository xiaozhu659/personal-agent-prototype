"""Offline contract tests for the v38-to-v4 typed negotiation bridge."""

from __future__ import annotations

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

from demo_v5 import (  # noqa: E402
    _accept_initiative,
    run_scripted_demo,
    save_outputs,
)
from development_fixtures import (  # noqa: E402
    CHEN,
    CHEN_CONTENT,
    EVENT_ID,
    SHEN,
    SHEN_CONDITION,
    SHEN_CONTENT,
    TOPIC,
    build_room,
)
from protocol import (  # noqa: E402
    AuthorizedSupplement,
    DeliberationContext,
    ExpressionKind,
    ExpressionStance,
    ProtocolViolation,
    RuleTerms,
)
from typed_core_bridge import (  # noqa: E402
    ModelValidationError,
    TypedTurn,
    TypedTurnDirective,
)


def _event_ready_room():
    room, coordinator = build_room()
    _accept_initiative(room)
    room.run_event(EVENT_ID)
    return room, coordinator


def _proposal_terms() -> RuleTerms:
    return RuleTerms(
        title="测试照明条款",
        trigger="测试时间段使用公共桌",
        action="测试中关闭顶灯并改用局部桌灯",
    )


class TypedCoreBridgeV5Tests(unittest.TestCase):
    def test_complete_demo_validates_each_turn_with_v38_before_negotiation(self):
        with patch.object(
            socket,
            "socket",
            side_effect=AssertionError("v5 离线演示不允许创建套接字"),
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
        self.assertEqual(
            state["schema"],
            "relationship-fitting-room-v5-typed-core-bridge",
        )
        self.assertEqual(state["typed_validator"], "v38_protocol.review_candidate")
        self.assertEqual(state["external_model_calls"], 0)
        self.assertEqual(len(trace["entries"]), 3)
        self.assertEqual(
            [item["directive"]["kind"] for item in trace["entries"]],
            ["preference", "proposal", "response"],
        )
        self.assertEqual(
            [item["rendered_statuses"][0]["status"] for item in trace["entries"]],
            ["confirmed", "confirmed", "confirmed"],
        )
        self.assertIn(
            "proposal",
            [claim["type"] for claim in trace["entries"][1]["validated_candidate"]["claims"]],
        )
        self.assertEqual(trace["entries"][0]["conditions"], [])
        self.assertEqual(trace["entries"][1]["conditions"], [])
        self.assertEqual(trace["entries"][2]["conditions"], [SHEN_CONDITION])
        session = state["room"]["negotiation_sessions"][0]
        self.assertEqual(session["status"], "converged")
        self.assertEqual(session["ready_by"], [SHEN, CHEN])
        self.assertEqual(len(state["room"]["rules"]), 1)
        self.assertEqual(state["room"]["rules"][0]["status"], "confirmed")
        replay = [
            item
            for item in state["room"]["trajectories"]
            if item["kind"] == "reenactment"
        ]
        self.assertEqual(len(replay), 1)
        self.assertEqual(replay[0]["applied_rules"][0]["rule_id"], "rule-001")
        self.assertEqual(reports["reports"][0]["rule_ids"], ["rule-001"])

    def test_real_v38_validator_rejects_a_quote_not_in_owner_evidence(self):
        room, _ = _event_ready_room()
        agent = room.agents[SHEN]

        def invalid_quote(context, typed_context):
            return TypedTurn(
                candidate={
                    "claims": [
                        {
                            "type": "quote",
                            "evidence_id": "shen-light-1",
                            "field": "content",
                            "quote": SHEN_CONTENT + "改写",
                        }
                    ],
                    "follow_up": None,
                },
                directive=TypedTurnDirective(
                    TOPIC,
                    ExpressionKind.PREFERENCE,
                    ExpressionStance.CONCERN,
                ),
            )

        room.agents[SHEN] = replace(agent, provider=invalid_quote)
        with self.assertRaises(ModelValidationError) as caught:
            room.run_negotiation(EVENT_ID)
        self.assertEqual(caught.exception.code, "QUOTE_INVALID")
        self.assertEqual(room.negotiation_sessions, {})
        self.assertEqual(room.messages, [])

    def test_other_owners_evidence_never_enters_type_context(self):
        room, _ = _event_ready_room()
        agent = room.agents[SHEN]

        def wrong_owner(context, typed_context):
            return TypedTurn(
                candidate={
                    "claims": [
                        {
                            "type": "quote",
                            "evidence_id": "chen-light-1",
                            "field": "content",
                            "quote": CHEN_CONTENT,
                        }
                    ],
                    "follow_up": None,
                },
                directive=TypedTurnDirective(
                    TOPIC,
                    ExpressionKind.PREFERENCE,
                    ExpressionStance.CONCERN,
                ),
            )

        room.agents[SHEN] = replace(agent, provider=wrong_owner)
        with self.assertRaises(ModelValidationError) as caught:
            room.run_negotiation(EVENT_ID)
        self.assertEqual(caught.exception.code, "SOURCE_INVALID")
        self.assertEqual(room.messages, [])

    def test_unknown_typed_claim_cannot_be_marked_ready(self):
        room, _ = _event_ready_room()
        agent = room.agents[SHEN]

        def unknown_ready(context, typed_context):
            return TypedTurn(
                candidate={
                    "claims": [
                        {
                            "type": "unknown_text",
                            "text": "我还没有确认自己愿意接受的顶灯关闭时点。",
                            "status": "unknown",
                            "evidence_ids": [],
                            "principle_ids": [],
                            "uncertainty": "这里仍有私人偏好需要本人确认。",
                        }
                    ],
                    "follow_up": "你希望最晚几点关闭顶灯？",
                },
                directive=TypedTurnDirective(
                    TOPIC,
                    ExpressionKind.QUESTION,
                    ExpressionStance.ASK,
                    ready_for_rules=True,
                ),
            )

        room.agents[SHEN] = replace(agent, provider=unknown_ready)
        with self.assertRaisesRegex(ProtocolViolation, "不能标记可起草"):
            room.run_negotiation(EVENT_ID)
        self.assertEqual(room.negotiation_sessions, {})

    def test_valid_unknown_maps_to_public_question_and_blocks_convergence(self):
        room, coordinator = _event_ready_room()
        agent = room.agents[SHEN]

        def unknown_question(context, typed_context):
            return TypedTurn(
                candidate={
                    "claims": [
                        {
                            "type": "unknown_text",
                            "text": "我还没有确认自己愿意接受的顶灯关闭时点。",
                            "status": "unknown",
                            "evidence_ids": [],
                            "principle_ids": [],
                            "uncertainty": "这里仍有私人偏好需要本人确认。",
                        }
                    ],
                    "follow_up": "你希望最晚几点关闭顶灯？",
                },
                directive=TypedTurnDirective(
                    TOPIC,
                    ExpressionKind.QUESTION,
                    ExpressionStance.ASK,
                    ready_for_rules=False,
                ),
            )

        room.agents[SHEN] = replace(agent, provider=unknown_question)
        created = room.run_negotiation(EVENT_ID, max_turns=2)
        self.assertEqual(created[0].kind, ExpressionKind.QUESTION)
        self.assertEqual(created[0].stance, ExpressionStance.ASK)
        self.assertEqual(created[0].source_refs, ())
        self.assertIn("你希望最晚几点关闭顶灯？", created[0].summary)
        session = room.negotiation_sessions[EVENT_ID]
        self.assertEqual(session.status, "max_turns_reached")
        rules = room.propose_structured_rules(EVENT_ID, coordinator)
        self.assertEqual(rules, ())
        self.assertEqual(len(room.coordinator_reports[EVENT_ID].open_items), 1)

    def test_structured_proposal_requires_a_validated_proposal_claim(self):
        room, _ = _event_ready_room()
        agent = room.agents[SHEN]

        def frame_without_claim(context, typed_context):
            return TypedTurn(
                candidate={
                    "claims": [
                        {
                            "type": "quote",
                            "evidence_id": "shen-light-1",
                            "field": "content",
                            "quote": SHEN_CONTENT,
                        }
                    ],
                    "follow_up": None,
                },
                directive=TypedTurnDirective(
                    TOPIC,
                    ExpressionKind.PROPOSAL,
                    ExpressionStance.SUPPORT,
                    proposal=_proposal_terms(),
                    ready_for_rules=True,
                ),
            )

        room.agents[SHEN] = replace(agent, provider=frame_without_claim)
        with self.assertRaisesRegex(ProtocolViolation, "必须伴随"):
            room.run_negotiation(EVENT_ID)
        self.assertEqual(room.negotiation_sessions, {})

    def test_general_norm_cannot_be_disguised_as_personal_preference(self):
        room, _ = _event_ready_room()
        agent = room.agents[SHEN]

        def general_only(context, typed_context):
            return TypedTurn(
                candidate={
                    "claims": [
                        {
                            "type": "general_norm_text",
                            "text": "可以先把公共照明改成可调整的局部安排。",
                            "status": "general_norm",
                            "evidence_ids": [],
                            "principle_ids": ["G06"],
                            "uncertainty": "这只是可纠正的通用默认，不是本人已经确认的特色或现实决定。",
                        }
                    ],
                    "follow_up": None,
                },
                directive=TypedTurnDirective(
                    TOPIC,
                    ExpressionKind.PREFERENCE,
                    ExpressionStance.CONCERN,
                ),
            )

        room.agents[SHEN] = replace(agent, provider=general_only)
        with self.assertRaisesRegex(ProtocolViolation, "自己的来源"):
            room.run_negotiation(EVENT_ID)
        self.assertEqual(room.negotiation_sessions, {})

    def test_authorized_simulation_supplement_is_ephemeral_typed_evidence(self):
        room, _ = _event_ready_room()
        answer = "这次模拟里，如果22:30前有早课，我愿意关闭顶灯。"
        context = DeliberationContext(
            owner_id=SHEN,
            event=room.events[EVENT_ID],
            topics=(TOPIC,),
            transcript=(),
            own_authorized=(
                AuthorizedSupplement(
                    "clarification-test-001",
                    TOPIC,
                    "你愿意怎样处理早课时的关灯？",
                    answer,
                ),
            ),
            confirmed_rules=(),
            turn_index=0,
            max_turns=8,
        )
        agent = room.agents[SHEN]

        def supplement_answer(deliberation_context, typed_context):
            row = next(
                item
                for item in typed_context["evidence"]
                if item["id"] == "clarification-test-001"
            )
            self.assertEqual(row["status"], "用户确认")
            self.assertEqual(row["content"], answer)
            return TypedTurn(
                candidate={
                    "claims": [
                        {
                            "type": "quote",
                            "evidence_id": "clarification-test-001",
                            "field": "content",
                            "quote": answer,
                        }
                    ],
                    "follow_up": None,
                },
                directive=TypedTurnDirective(
                    TOPIC,
                    ExpressionKind.PREFERENCE,
                    ExpressionStance.CONCERN,
                ),
            )

        room.agents[SHEN] = replace(agent, provider=supplement_answer)
        draft = room.agents[SHEN].deliberate(context)
        self.assertEqual(draft.source_refs, ("clarification-test-001",))
        self.assertIn(answer, draft.summary)
        self.assertEqual(room.profiles[SHEN].records[0].record_id, "shen-light-1")

    def test_provider_must_return_a_typed_turn_and_not_a_bare_directive(self):
        room, _ = _event_ready_room()
        agent = room.agents[SHEN]
        room.agents[SHEN] = replace(
            agent,
            provider=lambda context, typed_context: TypedTurnDirective(
                TOPIC,
                ExpressionKind.RESPONSE,
                ExpressionStance.INFORM,
            ),
        )
        with self.assertRaisesRegex(ProtocolViolation, "必须返回 TypedTurn"):
            room.run_negotiation(EVENT_ID)


if __name__ == "__main__":
    unittest.main()
