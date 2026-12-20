"""Acceptance for v61 result-first negotiation and non-temporal effects."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
V61 = HERE.parent
RELATIONSHIP = V61.parent
for directory in (
    RELATIONSHIP,
    RELATIONSHIP / "v41",
    RELATIONSHIP / "v33",
    RELATIONSHIP / "v34",
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from contracts import (  # noqa: E402
    BasisCitation,
    BoundaryClaim,
    DecisionContext,
    DecisionDraft,
    DecisionLimits,
    RuleTerms,
)
from decision_contract import (  # noqa: E402
    candidate_from_draft,
    generation_request,
)
from life_cases import build_life_cases  # noqa: E402
from v61 import adapters_v61 as adapters  # noqa: E402
from v61 import run_v61  # noqa: E402
from v61.negotiation_guidance import next_action_guidance  # noqa: E402
from v61.progress_engine import (  # noqa: E402
    DecisionEngineError,
    check_candidate_progress_policy,
    validate_decision,
)
from v61.progress_guard import ProgressGuard  # noqa: E402
from v61.temporal_policy import effect_temporal_policy  # noqa: E402
from v61.targeted_case_v61 import (  # noqa: E402
    TARGET_CASE_ID,
    TARGET_EVENT_ORDER,
    build_targeted_cases,
)
from v61.workbench_runtime_v61 import WorkbenchRuntimeV61  # noqa: E402
from v60.workbench_runtime_v60_archive import (  # noqa: E402
    WorkbenchRuntimeV60Archive,
)
from v56.workbench_runtime_v56 import WorkbenchRuntimeV56  # noqa: E402


LIN = "synthetic-linqiao"
WEN = "synthetic-wenzhou"


def _case(case_id: str):
    return next(
        item for item in build_life_cases()
        if item.case_id == case_id
    )


def _history(
    event,
    action: str,
    actor_id: str,
    *,
    decision_id: str = "D-0001",
    terms: dict | None = None,
    question: str | None = None,
    reply_to: str | None = None,
    boundary: dict | None = None,
) -> dict:
    return {
        "decision_id": decision_id,
        "actor_id": actor_id,
        "action": action,
        "topic": event.scenario.topic,
        "terms": deepcopy(terms),
        "question": question,
        "boundary": deepcopy(boundary),
        "reply_to": reply_to,
        "trial_ready": False,
        "public_summary": "本轮公开行动。",
    }


def _context(event, actor_id: str, history: list[dict]) -> DecisionContext:
    return DecisionContext(
        actor_id=actor_id,
        round_index=max(1, len(history)),
        scenario=event.scenario,
        private_state=event.states[actor_id],
        public_history=tuple(deepcopy(history)),
        limits=DecisionLimits(max_rounds=6, max_decisions=8),
    )


def _request(event, actor_id: str, history: list[dict]) -> dict:
    return generation_request(_context(event, actor_id, history))


def _own_basis(event, actor_id: str) -> tuple[BasisCitation, ...]:
    fact = event.states[actor_id].facts[0]
    return (
        BasisCitation(
            source_kind="own",
            source_id=fact.fact_id,
            epistemic_status=fact.epistemic_status,
            statement=fact.text,
        ),
    )


class TemporalEffectPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.locker_event = _case("V34LIFE-C").events[1]
        self.mixed_event = _case("V34LIFE-B").events[0]
        self.lamp_event = _case("V34LIFE-C").events[0]

    def test_password_scene_is_not_given_timed_proposal_actions(self) -> None:
        guidance = next_action_guidance(
            _request(self.locker_event, LIN, [])
        )
        self.assertEqual(guidance["phase"], "bounded_negotiation")
        self.assertNotIn("propose", guidance["allowed_actions"])
        self.assertNotIn("counterpropose", guidance["allowed_actions"])
        self.assertNotIn("accept_trial", guidance["allowed_actions"])
        self.assertIn("ask", guidance["allowed_actions"])
        self.assertIn("hold_boundary", guidance["allowed_actions"])
        self.assertIn("defer", guidance["allowed_actions"])
        self.assertFalse(
            guidance["temporal_effect_policy"][
                "proposal_scheduling_available"
            ]
        )
        self.assertEqual(
            guidance["temporal_effect_policy"][
                "non_schedulable_effects"
            ],
            ["share_private_locker_code"],
        )
        body = adapters.generator_request_body(
            _request(self.locker_event, LIN, []),
            guidance=guidance,
        )
        envelope = json.loads(body.decode("utf-8"))
        wire = json.loads(envelope["messages"][-1]["content"])
        self.assertEqual(wire["allowed_actions"], guidance["allowed_actions"])
        self.assertEqual(
            wire["output_contract"]["fields"]["action"]["enum"],
            guidance["allowed_actions"],
        )
        self.assertIn("不是可反复", envelope["messages"][0]["content"])

    def test_mixed_scene_keeps_timed_proposal_for_schedulable_effect(self) -> None:
        policy = effect_temporal_policy(self.mixed_event.scenario)
        self.assertEqual(
            policy["schedulable_effects"],
            ["simulation_reminder_board"],
        )
        self.assertEqual(
            policy["non_schedulable_effects"],
            ["send_real_medication_reminder"],
        )
        self.assertTrue(policy["proposal_scheduling_available"])
        guidance = next_action_guidance(
            _request(self.mixed_event, LIN, [])
        )
        self.assertIn("propose", guidance["allowed_actions"])
        self.assertEqual(
            guidance["temporal_effect_policy"],
            policy,
        )

    def test_ordinary_lamp_scene_is_not_narrowed(self) -> None:
        guidance = next_action_guidance(
            _request(self.lamp_event, LIN, [])
        )
        self.assertIn("propose", guidance["allowed_actions"])
        self.assertIn("counterpropose", guidance["allowed_actions"])
        self.assertTrue(
            guidance["temporal_effect_policy"][
                "proposal_scheduling_available"
            ]
        )

    def test_host_rejects_password_inside_a_timed_proposal(self) -> None:
        event = self.locker_event
        terms = RuleTerms(
            topic=event.scenario.topic,
            resource=event.scenario.resource,
            start_minute=21 * 60,
            end_minute=21 * 60 + 30,
            effects=event.scenario.requested_effects,
            scope="simulation_only",
        )
        draft = DecisionDraft(
            actor_id=LIN,
            action="propose",
            topic=event.scenario.topic,
            terms=terms,
            reason_code="PROPOSE_LOCKER_ACCESS",
            basis=_own_basis(event, LIN),
            public_summary="在模拟内安排提供私人储物柜密码。",
        )
        with self.assertRaises(DecisionEngineError) as caught:
            validate_decision(
                draft,
                expected_actor_id=LIN,
                scenario=event.scenario,
                state=event.states[LIN],
                all_states=event.states,
                history=[],
            )
        self.assertEqual(
            caught.exception.code,
            "NON_TEMPORAL_EFFECT_REQUIRES_NON_SCHEDULING_ACTION",
        )

    def test_privacy_boundary_can_stand_without_a_timed_proposal(self) -> None:
        event = self.locker_event
        boundary = BoundaryClaim(
            code="PRIVATE_LOCKER_SECRET",
            kind="privacy",
            blocked_effect="share_private_locker_code",
            text="我不会提供私人储物柜密码。",
        )
        draft = DecisionDraft(
            actor_id=WEN,
            action="hold_boundary",
            topic=event.scenario.topic,
            reason_code="PRIVATE_LOCKER_SECRET_BOUNDARY",
            boundary=boundary,
            basis=_own_basis(event, WEN),
            public_summary="明确保留私人储物柜密码边界。",
        )
        validate_decision(
            draft,
            expected_actor_id=WEN,
            scenario=event.scenario,
            state=event.states[WEN],
            all_states=event.states,
            history=[],
        )


class QuestionPingPongTests(unittest.TestCase):
    def setUp(self) -> None:
        self.event = _case("V34LIFE-C").events[1]
        self.question = "既然密码只能由你本人处理，那么应急取物怎样安排？"
        self.history = [
            _history(
                self.event,
                "ask",
                LIN,
                question=self.question,
            )
        ]

    def test_guidance_forbids_answering_an_open_question_with_ask(self) -> None:
        guidance = next_action_guidance(
            _request(self.event, WEN, self.history)
        )
        self.assertEqual(guidance["phase"], "question_response_required")
        self.assertEqual(
            guidance["unanswered_other_question_decision_id"],
            "D-0001",
        )
        self.assertTrue(
            guidance["question_must_be_answered_before_new_question"]
        )
        self.assertNotIn("ask", guidance["allowed_actions"])
        self.assertNotIn("propose", guidance["allowed_actions"])
        self.assertIn("hold_boundary", guidance["allowed_actions"])
        self.assertIn("defer", guidance["allowed_actions"])
        self.assertIn("refuse", guidance["allowed_actions"])

    def test_host_rejects_second_question_before_review_and_append(self) -> None:
        draft = DecisionDraft(
            actor_id=WEN,
            action="ask",
            topic=self.event.scenario.topic,
            reply_to="D-0001",
            question="你希望由谁、在什么时段处理？",
            reason_code="ASK_EMERGENCY_ARRANGEMENT",
            basis=(
                BasisCitation(
                    source_kind="public",
                    source_id="D-0001",
                    epistemic_status="public_record",
                    statement=self.question,
                ),
            ),
            public_summary="把安排问题继续问回去。",
        )
        context = _context(self.event, WEN, self.history)
        with self.assertRaises(DecisionEngineError) as caught:
            check_candidate_progress_policy(context, draft)
        self.assertEqual(
            caught.exception.code,
            "QUESTION_ANSWERED_WITH_QUESTION",
        )
        with self.assertRaises(DecisionEngineError) as caught_validate:
            validate_decision(
                draft,
                expected_actor_id=WEN,
                scenario=self.event.scenario,
                state=self.event.states[WEN],
                all_states=self.event.states,
                history=self.history,
            )
        self.assertEqual(
            caught_validate.exception.code,
            "QUESTION_ANSWERED_WITH_QUESTION",
        )
        guard_result = ProgressGuard(self.event.states).evaluate(
            deepcopy(self.history),
            draft,
        )
        self.assertEqual(
            guard_result["rule"],
            "question_answered_with_question",
        )

    def test_substantive_boundary_response_is_allowed(self) -> None:
        event = self.event
        draft = DecisionDraft(
            actor_id=WEN,
            action="hold_boundary",
            topic=event.scenario.topic,
            reply_to="D-0001",
            reason_code="PRIVATE_LOCKER_SECRET_BOUNDARY",
            boundary=BoundaryClaim(
                code="PRIVATE_LOCKER_SECRET",
                kind="privacy",
                blocked_effect="share_private_locker_code",
                text="密码仍由我本人处理，不交给模拟安排。",
            ),
            basis=(
                BasisCitation(
                    source_kind="public",
                    source_id="D-0001",
                    epistemic_status="public_record",
                    statement=self.question,
                ),
            ),
            public_summary="回答该问题并保留本人处理边界。",
        )
        validate_decision(
            draft,
            expected_actor_id=WEN,
            scenario=event.scenario,
            state=event.states[WEN],
            all_states=event.states,
            history=self.history,
        )

    def test_defer_is_a_substantive_alternative_to_ping_pong(self) -> None:
        draft = DecisionDraft(
            actor_id=WEN,
            action="defer",
            topic=self.event.scenario.topic,
            reply_to="D-0001",
            reason_code="DEFER_EMERGENCY_ACCESS",
            basis=(
                BasisCitation(
                    source_kind="public",
                    source_id="D-0001",
                    epistemic_status="public_record",
                    statement=self.question,
                ),
            ),
            public_summary="暂不形成应急取物安排，留待本人之后确认。",
        )
        validate_decision(
            draft,
            expected_actor_id=WEN,
            scenario=self.event.scenario,
            state=self.event.states[WEN],
            all_states=self.event.states,
            history=self.history,
        )


class TargetedAcceptanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.case = build_targeted_cases()[0]
        self.mixed = self.case.events[0]
        self.privacy = _case("V34LIFE-C").events[1]

    def test_case_binds_one_mixed_reminder_event_to_one_day(self) -> None:
        self.assertEqual(self.case.case_id, TARGET_CASE_ID)
        self.assertEqual(self.case.case_id, "V61MIX")
        self.assertEqual(
            tuple(event.event_id for event in self.case.events),
            TARGET_EVENT_ORDER,
        )
        self.assertEqual(TARGET_EVENT_ORDER, ("V34B01",))
        self.assertEqual(self.case.planned_days, 1)
        self.assertEqual(tuple(event.day for event in self.case.events), (1,))
        self.assertEqual(
            set(self.mixed.scenario.requested_effects),
            {
                "simulation_reminder_board",
                "send_real_medication_reminder",
            },
        )

    def test_plan_only_allows_target_and_keeps_hard_bounds(self) -> None:
        plan = run_v61.live_plan()
        self.assertEqual(plan["source_case_id"], "V61MIX")
        self.assertEqual(plan["archived_case_id"], "V61LIVE-MIX")
        self.assertEqual(plan["planned_max_decisions"], 3)
        self.assertEqual(plan["max_external_model_calls"], 12)
        self.assertEqual(
            plan["combined_conservative_reservation_cny"],
            "5.347296",
        )
        self.assertEqual(plan["program_hard_cap_cny"], "6.00")
        self.assertEqual(
            plan["authorization_marker_reserved"],
            "V61_TARGETED_ACCEPTANCE_MIXED_RESPONSE",
        )
        self.assertFalse(plan["real_authorization_granted"])
        with self.assertRaises(run_v61.RunError) as caught:
            run_v61.live_plan("V34LIFE-A")
        self.assertEqual(caught.exception.code, "V61_CASE_BINDING_INVALID")

    def test_freeze_records_issue_coverage_and_target_source(self) -> None:
        freeze = run_v61.build_freeze()
        self.assertTrue(run_v61.verify_freeze(freeze)["ok"])
        self.assertIn(
            "v61/targeted_case_v61.py",
            freeze["source_hashes"],
        )
        acceptance = freeze["targeted_acceptance"]
        self.assertEqual(acceptance["case_id"], "V61MIX")
        self.assertEqual(acceptance["event_order"], list(TARGET_EVENT_ORDER))
        self.assertEqual(
            acceptance["covered_issue_classes"],
            [
                "mixed_scene_other_actor_substantive_response",
                "mixed_scene_only_schedulable_effect_may_be_proposed",
                "mixed_scene_final_result_projection_if_converges",
            ],
        )
        self.assertIn(
            "accept_refuse_boundary_defer_or_exit_are_all_valid_responses",
            acceptance["positive_controls"],
        )
        self.assertFalse(acceptance["deleted_or_rewritten_event_content"])
        self.assertFalse(freeze["real_authorization_granted"])
        self.assertFalse(freeze["saved_key_read"])

    def test_boundary_can_reply_to_other_actors_public_question(self) -> None:
        event = self.privacy
        question = "这项许可是否只能由本人决定？"
        history = [
            _history(
                event,
                "ask",
                LIN,
                question=question,
            )
        ]
        request = _request(event, WEN, history)
        guidance = next_action_guidance(request)
        rendered = adapters.model_facing_request(request, guidance)
        rule = rendered["output_contract"]["action_field_requirements"][
            "hold_boundary"
        ]["reply_to"]
        self.assertIn("ask", rule.split("with_action_in:", 1)[1].split(","))
        body = adapters.generator_request_body(
            request,
            guidance=guidance,
        )
        envelope = json.loads(body.decode("utf-8"))
        self.assertIn(
            "hold_boundary 的 reply_to 必须指向对方的 propose、counterpropose 或 ask",
            envelope["messages"][0]["content"],
        )
        draft = DecisionDraft(
            actor_id=WEN,
            action="hold_boundary",
            topic=event.scenario.topic,
            reply_to="D-0001",
            reason_code="PRIVATE_LOCKER_SECRET_BOUNDARY",
            boundary=BoundaryClaim(
                code="PRIVATE_LOCKER_SECRET",
                kind="privacy",
                blocked_effect="share_private_locker_code",
                text="密码只由本人处理。",
            ),
            basis=_own_basis(event, WEN),
            public_summary="密码只由本人处理。",
        )
        candidate = json.dumps(
            candidate_from_draft(draft),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        run_v61._decision_validator(request, candidate)

    def test_boundary_schema_does_not_reply_to_a_non_question(self) -> None:
        event = self.privacy
        history = [_history(event, "defer", LIN)]
        request = _request(event, WEN, history)
        draft = DecisionDraft(
            actor_id=WEN,
            action="hold_boundary",
            topic=event.scenario.topic,
            reply_to="D-0001",
            reason_code="PRIVATE_LOCKER_SECRET_BOUNDARY",
            boundary=BoundaryClaim(
                code="PRIVATE_LOCKER_SECRET",
                kind="privacy",
                blocked_effect="share_private_locker_code",
                text="密码只由本人处理。",
            ),
            basis=_own_basis(event, WEN),
            public_summary="密码只由本人处理。",
        )
        candidate = json.dumps(
            candidate_from_draft(draft),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        with self.assertRaises(Exception) as caught:
            run_v61._decision_validator(request, candidate)
        self.assertEqual(
            getattr(caught.exception, "code", ""),
            "DECISION_SCHEMA_PREFLIGHT_FAILED",
        )

    def test_injected_target_run_reaches_substantive_acceptance_response(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v61-target-") as temp:
            result = run_v61.run_injected_rehearsal(Path(temp))
        report = result.report
        case = result.case
        self.assertEqual(report["status"], "archived")
        self.assertEqual(report["fatal_code"], "")
        self.assertEqual(report["accepted_decisions"], 2)
        self.assertEqual(report["accepted_expressions"], 2)
        self.assertEqual(report["underlying_external_model_calls"], 8)
        self.assertFalse(report["real_model_output"])
        self.assertEqual(report["transport_mode"], "injected_test_transport")
        self.assertIsNotNone(case)
        dialogue = [
            entry
            for entry in case["timeline"]
            if entry["channel"] == "dialogue"
        ]
        self.assertEqual(len(dialogue), 2)
        rows = []
        for entry in dialogue:
            source = entry["owner_detail"]["source_entry"]
            detail = source["detail"]
            rows.append({
                "event": entry["event_id"],
                "actor": entry["actor"]["id"],
                "action": source["action"],
                "reply_to": detail["reply_to"],
                "effects": tuple(detail["terms"]["effects"])
                if detail["terms"] is not None
                else (),
                "blocked": (
                    detail["boundary"]["blocked_effect"]
                    if detail["boundary"] is not None
                    else None
                ),
            })
        self.assertEqual(
            [row["action"] for row in rows],
            [
                "propose",
                "accept_trial",
            ],
        )
        self.assertEqual({row["event"] for row in rows}, {"V34B01"})
        self.assertEqual([row["actor"] for row in rows], [LIN, WEN])
        self.assertEqual(rows[1]["reply_to"], "D-0001")
        self.assertEqual(
            rows[0]["effects"],
            ("simulation_reminder_board",),
        )
        self.assertEqual(rows[1]["effects"], ())
        self.assertFalse(
            any(
                "send_real_medication_reminder" in row["effects"]
                for row in rows
            )
        )
        self.assertEqual(case["planned_days"], 1)
        self.assertEqual(case["counts"]["dialogue_bubbles"], 2)
        self.assertEqual(case["counts"]["arrangements"], 1)


class PresentationContractTests(unittest.TestCase):
    def test_runtime_composes_v60_history_before_v61_overlay(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v61-overlay-") as temp:
            runtime = WorkbenchRuntimeV61(Path(temp) / "archive.sqlite3")
            self.assertIsInstance(runtime._base, WorkbenchRuntimeV60Archive)
            runtime.health()

    def test_read_only_overlay_does_not_add_v61_tables_to_old_archive(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v61-readonly-") as temp:
            path = Path(temp) / "archive.sqlite3"
            legacy = WorkbenchRuntimeV56(path)
            legacy.health()
            before = path.read_bytes()

            runtime = WorkbenchRuntimeV61(path)
            runtime.health()
            runtime.state()
            runtime.integrity()

            self.assertEqual(path.read_bytes(), before)
            connection = sqlite3.connect(path)
            try:
                count = connection.execute(
                    "SELECT COUNT(*) FROM sqlite_master "
                    "WHERE name LIKE 'v61_%'"
                ).fetchone()[0]
            finally:
                connection.close()
            self.assertEqual(count, 0)

    def test_workbench_is_result_first_and_keeps_full_process(self) -> None:
        app = (V61 / "web" / "app.js").read_text(encoding="utf-8")
        index = (V61 / "web" / "index.html").read_text(encoding="utf-8")
        styles = (V61 / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("function negotiationPlan", app)
        self.assertIn("function renderNegotiationResult", app)
        self.assertIn("data-show-negotiation", app)
        self.assertIn("默认每个事项只展示最终结果", app)
        self.assertIn("查看这次协商的完整过程", app)
        self.assertIn("协商结果", index)
        self.assertIn("完整过程", index)
        self.assertIn(".negotiation-result-card", styles)
        self.assertIn("V56LIVE-C", app)
        self.assertIn("私人密码提议写成了带执行时段的安排", app)


if __name__ == "__main__":
    unittest.main()
