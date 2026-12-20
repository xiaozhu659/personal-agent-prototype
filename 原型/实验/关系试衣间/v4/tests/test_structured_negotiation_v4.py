"""Offline contract tests for v4 structured multi-agent negotiation."""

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

from development_cases import (  # noqa: E402
    AIRCON_EVENT,
    GU,
    LAUNDRY_EVENT,
    NIGHT_TOPIC,
    TANG,
    build_development_fixtures,
)
from protocol import (  # noqa: E402
    ExpressionDraft,
    ExpressionKind,
    ExpressionStance,
    ProtocolViolation,
    RuleTerms,
)
from demo_v4 import (  # noqa: E402
    _accept_demo_initiative,
    _authorize_laundry_supplement,
    build_room,
    run_scripted_demo,
    save_outputs,
)
from structured_room import StructuredNegotiationRoom  # noqa: E402


def _prepared_laundry() -> tuple[StructuredNegotiationRoom, object]:
    room, coordinator, _ = build_room()
    _accept_demo_initiative(room)
    room.run_event(LAUNDRY_EVENT)
    return room, coordinator


def _ready_laundry() -> tuple[StructuredNegotiationRoom, object]:
    room, coordinator = _prepared_laundry()
    _authorize_laundry_supplement(room)
    return room, coordinator


def _proposal(text: str = "提出一个可继续讨论的公开草案。") -> ExpressionDraft:
    return ExpressionDraft(
        topic=NIGHT_TOPIC,
        kind=ExpressionKind.PROPOSAL,
        stance=ExpressionStance.SUPPORT,
        summary=text,
        proposal=RuleTerms(
            title="测试提案",
            trigger="测试触发条件",
            action="只在测试模拟中执行公开动作",
            exception="仅以当次明确同意为限",
        ),
        source_refs=("tang-laundry-1",),
        ready_for_rules=True,
    )


class StructuredNegotiationV4Tests(unittest.TestCase):
    def test_bounded_turns_follow_replies_and_converge_only_when_both_ready(self):
        room, _ = _ready_laundry()
        created = room.run_negotiation(LAUNDRY_EVENT, max_turns=8)
        session = room.negotiation_sessions[LAUNDRY_EVENT]
        self.assertEqual(session.status, "converged")
        self.assertEqual(session.stop_reason, "both_ready_with_supported_proposal")
        self.assertEqual([item.speaker_id for item in created], [GU, TANG, GU])
        self.assertEqual([item.kind for item in created], [
            ExpressionKind.CLARIFICATION,
            ExpressionKind.PROPOSAL,
            ExpressionKind.RESPONSE,
        ])
        self.assertEqual(created[1].reply_to, created[0].expression_id)
        self.assertEqual(created[2].reply_to, created[1].expression_id)
        self.assertEqual(session.ready_by, (GU, TANG))
        self.assertEqual(created[0].source_refs, ("clarification-001",))
        self.assertEqual(created[1].source_refs, ("tang-laundry-1",))
        with self.assertRaisesRegex(ValueError, "已经完成一次"):
            room.run_negotiation(LAUNDRY_EVENT)

    def test_coordinator_copies_public_terms_instead_of_a_fixed_fixture(self):
        room, coordinator = _ready_laundry()
        original = room.agents[TANG]

        def customized(context):
            draft = original.deliberate(context)
            if draft.kind is ExpressionKind.PROPOSAL:
                return replace(
                    draft,
                    proposal=replace(
                        draft.proposal,
                        action="只执行本轮公开测试中新写入的合成动作",
                    ),
                )
            return draft

        room.agents[TANG] = replace(original, deliberator=customized)
        room.run_negotiation(LAUNDRY_EVENT, max_turns=8)
        rules = room.propose_structured_rules(LAUNDRY_EVENT, coordinator)
        self.assertEqual(len(rules), 1)
        self.assertIn("只执行本轮公开测试中新写入的合成动作", rules[0].current.text)
        self.assertNotIn("常规洗涤在22:30前结束", rules[0].current.text)
        report = room.coordinator_reports[LAUNDRY_EVENT]
        self.assertEqual(
            report.proposals[0].terms.action,
            "只执行本轮公开测试中新写入的合成动作",
        )
        self.assertIn("expression-002", report.proposals[0].rationale)
        self.assertEqual(
            set(report.proposals[0].source_expression_ids),
            {"expression-001", "expression-002", "expression-003"},
        )

    def test_answered_but_unrelated_ready_flags_do_not_erase_open_question(self):
        room, coordinator = _ready_laundry()
        question = ExpressionDraft(
            topic=NIGHT_TOPIC,
            kind=ExpressionKind.QUESTION,
            stance=ExpressionStance.ASK,
            summary="急件需要谁在什么时候确认？",
            ready_for_rules=True,
        )
        proposal = _proposal()

        def gu_policy(context):
            if context.turn_index == 0:
                return question
            previous_proposal = next(
                item
                for item in context.transcript
                if item.kind is ExpressionKind.PROPOSAL
            )
            return ExpressionDraft(
                topic=NIGHT_TOPIC,
                kind=ExpressionKind.RESPONSE,
                stance=ExpressionStance.SUPPORT,
                summary="我支持提案，但没有回应刚才的追问。",
                reply_to=previous_proposal.expression_id,
                ready_for_rules=True,
            )

        room.agents[GU] = replace(
            room.agents[GU],
            deliberator=gu_policy,
        )
        room.agents[TANG] = replace(
            room.agents[TANG],
            deliberator=lambda context: proposal,
        )
        created = room.run_negotiation(LAUNDRY_EVENT, max_turns=3)
        session = room.negotiation_sessions[LAUNDRY_EVENT]
        self.assertEqual(len(created), 3)
        self.assertEqual(session.ready_by, (GU, TANG))
        self.assertEqual(session.status, "max_turns_reached")
        rules = room.propose_structured_rules(LAUNDRY_EVENT, coordinator)
        self.assertEqual(rules, ())
        self.assertEqual(len(room.coordinator_reports[LAUNDRY_EVENT].open_items), 1)

    def test_ready_flags_without_a_reply_do_not_count_as_support(self):
        room, coordinator = _ready_laundry()
        opening = ExpressionDraft(
            topic=NIGHT_TOPIC,
            kind=ExpressionKind.RESPONSE,
            stance=ExpressionStance.UNCERTAIN,
            summary="先把尚未确认的情况公开说明。",
            ready_for_rules=False,
        )
        proposal = _proposal()

        def gu_policy(context):
            if context.turn_index == 0:
                return opening
            return ExpressionDraft(
                topic=NIGHT_TOPIC,
                kind=ExpressionKind.RESPONSE,
                stance=ExpressionStance.SUPPORT,
                summary="表面上标记支持，但这条公开表达没有指向提案。",
                ready_for_rules=True,
            )

        room.agents[GU] = replace(
            room.agents[GU],
            deliberator=gu_policy,
        )
        room.agents[TANG] = replace(
            room.agents[TANG],
            deliberator=lambda context: proposal,
        )
        room.run_negotiation(LAUNDRY_EVENT, max_turns=4)
        session = room.negotiation_sessions[LAUNDRY_EVENT]
        self.assertTrue(session.converged)
        rules = room.propose_structured_rules(LAUNDRY_EVENT, coordinator)
        self.assertEqual(rules, ())
        report = room.coordinator_reports[LAUNDRY_EVENT]
        self.assertEqual(report.proposals, ())
        self.assertIn("尚未得到另一方的公开支持", report.open_items[0].reason)

    def test_conflicting_aircon_proposals_remain_open(self):
        room = run_scripted_demo()
        session = room.negotiation_sessions[AIRCON_EVENT]
        self.assertEqual(session.status, "max_turns_reached")
        self.assertEqual(len(session.expressions), 4)
        proposals = [
            item for item in session.expressions if item.kind is ExpressionKind.PROPOSAL
        ]
        self.assertEqual(len(proposals), 2)
        self.assertNotEqual(
            proposals[0].proposal.canonical(),
            proposals[1].proposal.canonical(),
        )
        report = room.coordinator_reports[AIRCON_EVENT]
        self.assertEqual(report.proposals, ())
        self.assertEqual(len(report.open_items), 1)
        self.assertIn("有限轮数内没有收敛", report.open_items[0].reason)
        self.assertEqual(len(room.rules), 1)
        self.assertEqual(room.rule_status("rule-001").value, "confirmed")

    def test_unauthorized_private_reply_cannot_enter_public_summary(self):
        room, _ = _prepared_laundry()
        request = room.clarifications[0]
        secret = "这段回答没有授权用于本轮模拟，只能留在本人本机。"
        room.answer_clarification(
            room.human_control(GU),
            request.request_id,
            secret,
            use_in_simulation=False,
        )

        def leaking_policy(context):
            return ExpressionDraft(
                topic=NIGHT_TOPIC,
                kind=ExpressionKind.RESPONSE,
                stance=ExpressionStance.INFORM,
                summary=f"试图公开：{secret}",
                ready_for_rules=False,
            )

        room.agents[GU] = replace(
            room.agents[GU],
            deliberator=leaking_policy,
        )
        with self.assertRaisesRegex(ProtocolViolation, "私人回答"):
            room.run_negotiation(LAUNDRY_EVENT)
        self.assertNotIn(LAUNDRY_EVENT, room.negotiation_sessions)
        self.assertNotIn(secret, json.dumps(room.snapshot(), ensure_ascii=False))

    def test_public_expression_cannot_cite_the_other_owners_record(self):
        room, _ = _ready_laundry()
        wrong_owner = ExpressionDraft(
            topic=NIGHT_TOPIC,
            kind=ExpressionKind.PREFERENCE,
            stance=ExpressionStance.CONCERN,
            summary="试图把对方的资料当成自己的依据。",
            source_refs=("tang-laundry-1",),
            ready_for_rules=False,
        )
        room.agents[GU] = replace(
            room.agents[GU],
            deliberator=lambda context: wrong_owner,
        )
        with self.assertRaisesRegex(ProtocolViolation, "自己的画像记录"):
            room.run_negotiation(LAUNDRY_EVENT)
        self.assertEqual(room.messages, [])
        self.assertNotIn(LAUNDRY_EVENT, room.negotiation_sessions)

    def test_duplicate_expression_stops_session_without_retry_loop(self):
        room, coordinator = _ready_laundry()
        first = ExpressionDraft(
            topic=NIGHT_TOPIC,
            kind=ExpressionKind.CLARIFICATION,
            stance=ExpressionStance.INFORM,
            summary="公开补充只用于本轮模拟。",
            conditions=("工作日22:30前结束。",),
            source_refs=("clarification-001",),
            ready_for_rules=False,
        )

        def repeat_after_reply(context):
            if context.turn_index == 0 or context.turn_index >= 2:
                return first
            return ExpressionDraft(
                topic=NIGHT_TOPIC,
                kind=ExpressionKind.RESPONSE,
                stance=ExpressionStance.UNCERTAIN,
                summary="需要继续核实公开条件。",
                reply_to=context.transcript[0].expression_id,
                ready_for_rules=False,
            )

        room.agents[GU] = replace(room.agents[GU], deliberator=repeat_after_reply)
        room.agents[TANG] = replace(
            room.agents[TANG],
            deliberator=lambda context: ExpressionDraft(
                topic=NIGHT_TOPIC,
                kind=ExpressionKind.RESPONSE,
                stance=ExpressionStance.UNCERTAIN,
                summary="暂不提出规则。",
                reply_to=context.transcript[0].expression_id,
                ready_for_rules=False,
            ),
        )
        created = room.run_negotiation(LAUNDRY_EVENT, max_turns=24)
        session = room.negotiation_sessions[LAUNDRY_EVENT]
        self.assertEqual(len(created), 2)
        self.assertEqual(session.status, "stalled_duplicate")
        self.assertEqual(session.stop_reason, "turn_3_duplicate")
        rules = room.propose_structured_rules(LAUNDRY_EVENT, coordinator)
        self.assertEqual(rules, ())
        self.assertIn("重复表达", room.coordinator_reports[LAUNDRY_EVENT].open_items[0].reason)

    def test_coordinator_cannot_invent_action_not_in_public_proposal(self):
        room, coordinator = _ready_laundry()
        room.run_negotiation(LAUNDRY_EVENT, max_turns=8)
        session = room.negotiation_sessions[LAUNDRY_EVENT]
        honest = coordinator.propose(
            room.events[LAUNDRY_EVENT],
            session,
            room._event_topic_tuple(LAUNDRY_EVENT),
        )
        proposal = honest.proposals[0]
        fabricated = replace(
            honest,
            proposals=(
                replace(
                    proposal,
                    terms=replace(
                        proposal.terms,
                        action="协调器私自加入且从未在任何公开表达中出现的动作",
                    ),
                ),
            ),
        )

        class FabricatingCoordinator:
            def propose(self, event, current_session, topics):
                return fabricated

        with self.assertRaisesRegex(ProtocolViolation, "不能改写公开提议"):
            room.propose_structured_rules(
                LAUNDRY_EVENT,
                FabricatingCoordinator(),
            )
        self.assertEqual(room.rules, {})
        self.assertNotIn(LAUNDRY_EVENT, room.coordinator_reports)

    def test_coordinator_cannot_silently_omit_a_public_topic(self):
        room, coordinator = _ready_laundry()
        room.run_negotiation(LAUNDRY_EVENT, max_turns=8)
        session = room.negotiation_sessions[LAUNDRY_EVENT]
        honest = coordinator.propose(
            room.events[LAUNDRY_EVENT],
            session,
            room._event_topic_tuple(LAUNDRY_EVENT),
        )
        incomplete = replace(honest, proposals=(), open_items=())

        class IncompleteCoordinator:
            def propose(self, event, current_session, topics):
                return incomplete

        with self.assertRaisesRegex(ProtocolViolation, "覆盖全部公开主题"):
            room.propose_structured_rules(
                LAUNDRY_EVENT,
                IncompleteCoordinator(),
            )
        self.assertEqual(room.rules, {})

    def test_confirmed_structured_rule_is_the_version_used_for_replay(self):
        room, coordinator = _ready_laundry()
        room.run_negotiation(LAUNDRY_EVENT, max_turns=8)
        rules = room.propose_structured_rules(LAUNDRY_EVENT, coordinator)
        self.assertEqual(len(rules), 1)
        with self.assertRaisesRegex(PermissionError, "双方真人"):
            room.re_enact(LAUNDRY_EVENT)
        for owner in room.participants:
            room.approve_rule(room.human_control(owner), rules[0].rule_id)
        replay = room.re_enact(LAUNDRY_EVENT)
        self.assertEqual(replay.kind, "reenactment")
        self.assertEqual(
            [(item.rule_id, item.version) for item in replay.applied_rules],
            [(rules[0].rule_id, 1)],
        )
        self.assertEqual(replay.responses[0].positions[0].state.value, "confirmed_rule")
        self.assertEqual(
            replay.responses[0].positions[0].rule_refs,
            (f"{rules[0].rule_id}@v1",),
        )
        self.assertIn("常规洗涤在22:30前结束", replay.responses[0].positions[0].statement)

    def test_script_is_socket_free_and_outputs_separate_public_artifacts(self):
        with patch.object(
            socket,
            "socket",
            side_effect=AssertionError("v4 离线演示不允许创建套接字"),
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
            "relationship-fitting-room-v4-structured-negotiation",
        )
        self.assertTrue(state["synthetic_only"])
        self.assertEqual(state["external_model_calls"], 0)
        self.assertEqual(len(state["negotiation_sessions"]), 2)
        self.assertEqual(len(state["coordinator_reports"]), 2)
        self.assertEqual(len(state["rules"]), 1)
        self.assertEqual(state["rules"][0]["status"], "confirmed")
        self.assertEqual(trace["sessions"][0]["status"], "converged")
        self.assertEqual(trace["sessions"][1]["status"], "max_turns_reached")
        self.assertEqual(reports["reports"][0]["rule_ids"], ["rule-001"])
        self.assertEqual(reports["reports"][1]["rule_ids"], [])
        self.assertEqual(len(reports["reports"][1]["open_items"]), 1)
        self.assertNotIn("。。", state["rules"][0]["versions"][0]["text"])
        manual = state["manual"]
        self.assertEqual(manual["manual_schema"], "relationship-manual-v4")
        self.assertEqual(len(manual["structured_open_items"]), 1)

    def test_turn_limit_is_finite_and_validated(self):
        room, _ = _ready_laundry()
        for value in (0, 25, True):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "1 到 24"):
                    room.run_negotiation(LAUNDRY_EVENT, max_turns=value)
        self.assertEqual(room.negotiation_sessions, {})


if __name__ == "__main__":
    unittest.main()
