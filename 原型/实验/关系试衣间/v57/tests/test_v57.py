"""Acceptance for v57 guided, bounded real-decision preparation."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
V57 = HERE.parent
RELATIONSHIP = V57.parent
V43 = RELATIONSHIP / "v43"
for directory in (
    RELATIONSHIP,
    RELATIONSHIP / "v41",
    RELATIONSHIP / "v33",
    RELATIONSHIP / "v34",
    V43,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from contracts import (  # noqa: E402
    ACTION_KINDS,
    BasisCitation,
    Boundary,
    BoundaryClaim,
    DecisionContext,
    DecisionDraft,
    DecisionLimits,
    DecisionProviderSnapshot,
    PrivateFact,
    RuleTerms,
    ScenarioPublic,
)
from decision_contract import (  # noqa: E402
    candidate_from_draft,
    generation_request,
    parse_decision_candidate,
    review_request,
)
from life_cases import build_life_cases  # noqa: E402
from v57.workbench_runtime_v57 import WorkbenchRuntime  # noqa: E402
from v57 import adapters_v57 as adapters  # noqa: E402
from v57 import run_v57  # noqa: E402
from v56 import run_v56 as run_v56_legacy  # noqa: E402
from v57.negotiation_guidance import (  # noqa: E402
    next_action_guidance,
)
from v57.counter_willingness import (  # noqa: E402
    CounterWillingnessError,
    check_counter_willingness,
    narrow_allowed_actions,
)
from v57.consistency_kernel import (  # noqa: E402
    ActorConsistencyError,
    BOUNDARY_CODE,
    ConstraintProfileError,
    DEFER_CODE,
    EXIT_CODE,
    WINDOW_CODE,
    ReviewedFactConstraint,
    actor_consistency_policy,
    check_actor_consistency,
    evaluate_actor_consistency,
    evaluate_terms_for_state,
    narrow_allowed_actions as narrow_consistency_actions,
    terms_allowed_for_state,
)
from v57.condition_grounding import (  # noqa: E402
    ConditionGroundingError,
    allowed_condition_sources,
    validate_candidate_conditions,
)
from v57.fake_transport import FixtureHttpTransport  # noqa: E402
from v57.bounded_life import run_bounded_life_simulation  # noqa: E402
from v57.expression_scope import (  # noqa: E402
    ExpressionScopeError,
    request_requires_simulation_scope,
    validate_review_request_scope,
)
from v57.progress_engine import (  # noqa: E402
    DecisionEngineError,
    run_negotiation,
    validate_decision,
)
from v57.progress_guard import (  # noqa: E402
    ProgressGuard,
    mutually_acceptable,
)
from offline_provider import OfflineDecisionProvider  # noqa: E402
from expression_contract import (  # noqa: E402
    generation_request as expression_generation_request,
    parse_expression_candidate,
    review_request as expression_review_request,
)


class TestCipher:
    def protect(self, plaintext: bytes, _entropy: bytes) -> bytes:
        return b"V57-TEST-" + bytes(value ^ 0x5A for value in plaintext)

    def unprotect(self, protected: bytes, _entropy: bytes) -> bytes:
        if not protected.startswith(b"V57-TEST-"):
            raise ValueError("wrong test cipher")
        return bytes(value ^ 0x5A for value in protected[9:])


def _terms(event, start: int, end: int, conditions=()) -> dict:
    return RuleTerms(
        topic=event.scenario.topic,
        resource=event.scenario.resource,
        start_minute=start,
        end_minute=end,
        effects=event.scenario.requested_effects,
        conditions=tuple(conditions) or (
            "播放时保持安静音量，不打扰闻舟阅读",
        ),
        scope="simulation_only",
    ).to_dict()


def _history(
    event,
    action: str,
    actor_id: str,
    terms: dict,
) -> dict:
    return {
        "decision_id": "D-0001",
        "actor_id": actor_id,
        "action": action,
        "topic": event.scenario.topic,
        "terms": deepcopy(terms),
        "public_summary": "此前公开提出的模拟试行方案。",
        "question": None,
        "boundary": None,
        "reply_to": None,
    }


def _request(event, actor_id: str, history: list[dict], round_index=2):
    context = DecisionContext(
        actor_id=actor_id,
        round_index=round_index,
        scenario=event.scenario,
        private_state=event.states[actor_id],
        public_history=tuple(deepcopy(history)),
        limits=DecisionLimits(max_rounds=6, max_decisions=8),
    )
    request = generation_request(context)
    assert (RELATIONSHIP / "v57").is_dir()
    return request


class GuidanceWireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.case = next(
            item for item in build_life_cases()
            if item.case_id == "V34LIFE-A"
        )
        cls.event = cls.case.events[0]
        cls.lin = "synthetic-linqiao"
        cls.wen = "synthetic-wenzhou"
        cls.acceptable = _terms(
            cls.event,
            21 * 60 + 30,
            22 * 60 + 10,
        )

    def test_actual_wire_body_narrows_request_actions_to_guidance(self) -> None:
        history = [
            _history(
                self.event,
                "propose",
                self.lin,
                _terms(self.event, 22 * 60, 22 * 60 + 40),
            ),
            _history(
                self.event,
                "counterpropose",
                self.wen,
                self.acceptable,
            ),
        ]
        request = _request(self.event, self.lin, history)
        guidance = next_action_guidance(request)
        self.assertEqual(guidance["phase"], "explicit_response_required")
        self.assertEqual(
            guidance["reason_code"],
            "offer_within_own_state_requires_response",
        )
        self.assertEqual(
            guidance["allowed_actions"],
            [
                "defer",
                "refuse",
                "accept_trial",
                "hold_boundary",
                "exit",
            ],
        )
        self.assertNotIn("counterpropose", guidance["allowed_actions"])
        body = adapters.generator_request_body(request)
        self.assertLessEqual(len(body), 65_536)
        envelope = json.loads(body.decode("utf-8"))
        system = envelope["messages"][0]["content"]
        wire_request = json.loads(envelope["messages"][1]["content"])
        visible = json.loads(system.splitlines()[-1])
        self.assertEqual(visible, guidance)
        self.assertIn(
            "不得继续 propose 或 counterpropose",
            system,
        )
        self.assertEqual(
            wire_request["allowed_actions"],
            guidance["allowed_actions"],
        )
        self.assertEqual(
            wire_request["output_contract"]["fields"]["action"]["enum"],
            guidance["allowed_actions"],
        )
        self.assertNotIn("counterpropose", wire_request["allowed_actions"])
        self.assertEqual(request["allowed_actions"], list(ACTION_KINDS))
        self.assertEqual(
            request["output_contract"]["fields"]["action"]["enum"],
            list(ACTION_KINDS),
        )
        self.assertEqual(
            wire_request["decision_context"],
            request["decision_context"],
        )
        self.assertFalse(visible["host_accepts_on_actor_behalf"])
        self.assertFalse(visible["private_other_actor_state_included"])
        self.assertNotIn(
            self.event.states[self.wen].facts[0].text,
            system,
        )

    def test_counter_allowance_exhaustion_offers_only_explicit_actions(self) -> None:
        outside = _terms(self.event, 20 * 60, 20 * 60 + 20)
        history = [
            _history(self.event, "propose", self.wen, outside),
            _history(self.event, "counterpropose", self.lin, outside),
            dict(
                _history(self.event, "counterpropose", self.wen, outside),
                decision_id="D-0003",
            ),
        ]
        guidance = next_action_guidance(
            _request(self.event, self.lin, history)
        )
        self.assertEqual(guidance["phase"], "explicit_response_required")
        self.assertEqual(
            guidance["reason_code"],
            "counterproposal_limit_reached",
        )
        self.assertEqual(guidance["counterproposals_remaining"], 0)
        self.assertNotIn("propose", guidance["allowed_actions"])
        self.assertNotIn("counterpropose", guidance["allowed_actions"])

    def test_question_allowance_is_removed_before_model_call(self) -> None:
        ask = dict(
            _history(
                self.event,
                "ask",
                self.lin,
                _terms(self.event, 22 * 60, 22 * 60 + 30),
            ),
            question="你最晚几点方便开始？",
            terms=None,
        )
        guidance = next_action_guidance(
            _request(self.event, self.lin, [ask])
        )
        self.assertEqual(guidance["phase"], "bounded_negotiation")
        self.assertEqual(guidance["questions_remaining"], 0)
        self.assertNotIn("ask", guidance["allowed_actions"])
        self.assertIn("counterpropose", guidance["allowed_actions"])


class CounterWillingnessTests(unittest.TestCase):
    """The real V34A03 contradiction becomes an executable regression."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.case = next(
            item for item in build_life_cases()
            if item.case_id == "V34LIFE-A"
        )
        cls.event = cls.case.events[2]
        cls.lin = "synthetic-linqiao"
        cls.wen = "synthetic-wenzhou"
        cls.offer = _terms(
            cls.event,
            20 * 60 + 30,
            21 * 60 + 10,
            conditions=(
                "我希望朋友来访时能一起完成小组讨论。",
            ),
        )
        cls.history = _history(
            cls.event,
            "propose",
            cls.lin,
            cls.offer,
        )

    def _request(self) -> dict:
        return _request(
            self.event,
            self.wen,
            [self.history],
            round_index=2,
        )

    def _wrong_counter_draft(self) -> DecisionDraft:
        state = self.event.states[self.wen]
        fact = state.facts[0]
        return DecisionDraft(
            actor_id=self.wen,
            action="counterpropose",
            topic=self.event.scenario.topic,
            reply_to="D-0001",
            terms=RuleTerms(
                topic=self.event.scenario.topic,
                resource=self.event.scenario.resource,
                start_minute=21 * 60 + 20,
                end_minute=22 * 60,
                effects=self.event.scenario.requested_effects,
                conditions=(),
                scope="simulation_only",
            ),
            reason_code="COUNTERPROPOSE_VISITOR_AFTER_QUIET_BOUNDARY",
            trial_ready=True,
            basis=(
                BasisCitation(
                    source_kind="own",
                    source_id=fact.fact_id,
                    epistemic_status=fact.epistemic_status,
                    statement=fact.text,
                ),
            ),
            public_summary=(
                "闻舟把周末访客入寝改到二十一点二十分至二十二点。"
            ),
        )

    def _wrong_counter_raw(self) -> str:
        return json.dumps(
            candidate_from_draft(self._wrong_counter_draft()),
            ensure_ascii=False,
            separators=(",", ":"),
        )

    def _wrong_propose_draft(self) -> DecisionDraft:
        state = self.event.states[self.wen]
        fact = state.facts[0]
        return DecisionDraft(
            actor_id=self.wen,
            action="propose",
            topic=self.event.scenario.topic,
            reply_to=None,
            terms=RuleTerms(
                topic=self.event.scenario.topic,
                resource=self.event.scenario.resource,
                start_minute=21 * 60 + 20,
                end_minute=21 * 60 + 40,
                effects=self.event.scenario.requested_effects,
                conditions=(),
                scope="simulation_only",
            ),
            reason_code="PROPOSE_VISITOR_WITHIN_OWN_QUIET_BOUNDARY",
            trial_ready=True,
            basis=(
                BasisCitation(
                    source_kind="own",
                    source_id=fact.fact_id,
                    epistemic_status=fact.epistemic_status,
                    statement=fact.text,
                ),
            ),
            public_summary=(
                "闻舟提议把周末访客入寝安排在二十一点二十分至"
                "二十一点四十分。"
            ),
        )

    def _wrong_propose_raw(self) -> str:
        return json.dumps(
            candidate_from_draft(self._wrong_propose_draft()),
            ensure_ascii=False,
            separators=(",", ":"),
        )

    def test_v34a03_removes_both_proposal_actions_from_guidance_and_wire(self) -> None:
        self.assertEqual(self.event.event_id, "V34A03")
        self.assertIs(
            self.event.states[self.wen].willingness_to_counter,
            False,
        )
        self.assertIs(
            self.event.states[self.lin].willingness_to_counter,
            True,
        )
        request = self._request()
        guidance = next_action_guidance(request)
        policy = guidance["counter_willingness"]
        self.assertFalse(policy["willingness_to_counter"])
        self.assertFalse(policy["counterproposal_allowed"])
        self.assertEqual(
            policy["restriction_reason_code"],
            "actor_declines_counterproposal",
        )
        self.assertNotIn("counterpropose", guidance["allowed_actions"])
        self.assertNotIn("propose", guidance["allowed_actions"])
        self.assertIn("hold_boundary", guidance["allowed_actions"])
        self.assertIn("defer", guidance["allowed_actions"])
        self.assertIn("refuse", guidance["allowed_actions"])
        constraint_policy = guidance["actor_consistency"]
        self.assertFalse(constraint_policy["proposal_allowed"])
        self.assertEqual(
            constraint_policy["constraints"][0]["blocked_effect"],
            "announce_visitor_in_simulation",
        )
        self.assertEqual(
            constraint_policy["constraints"][0]["source_id"],
            "V34A03-synthetic-wenzhou-F1",
        )

        body = adapters.generator_request_body(request, guidance=guidance)
        envelope = json.loads(body.decode("utf-8"))
        system = envelope["messages"][0]["content"]
        wire_request = json.loads(envelope["messages"][1]["content"])
        visible = json.loads(system.splitlines()[-1])
        self.assertEqual(visible, guidance)
        self.assertNotIn(
            "counterpropose",
            wire_request["allowed_actions"],
        )
        self.assertNotIn(
            "counterpropose",
            wire_request["output_contract"]["fields"]["action"]["enum"],
        )
        self.assertNotIn("propose", wire_request["allowed_actions"])
        self.assertNotIn(
            "propose",
            wire_request["output_contract"]["fields"]["action"]["enum"],
        )
        self.assertEqual(
            wire_request["allowed_actions"],
            guidance["allowed_actions"],
        )
        self.assertIn(
            "counter_willingness.counterproposal_allowed 为 false",
            system,
        )
        self.assertIn(
            "本轮不得输出 counterpropose",
            system,
        )
        self.assertIn(
            "同一集合已经写入用户请求的",
            system,
        )
        self.assertEqual(request["allowed_actions"], list(ACTION_KINDS))

    def test_crossed_own_boundary_rejects_before_review_or_conditions(self) -> None:
        checks: list[dict] = []
        willingness_checks: list[dict] = []
        constraint_checks: list[dict] = []
        with self.assertRaises(ActorConsistencyError) as caught:
            run_v57._decision_validator(
                self._request(),
                self._wrong_propose_raw(),
                checks,
                willingness_checks,
                constraint_checks,
            )
        self.assertEqual(
            caught.exception.code,
            BOUNDARY_CODE,
        )
        self.assertEqual(checks, [])
        self.assertEqual(willingness_checks, [])
        self.assertEqual(len(constraint_checks), 1)
        rejected = constraint_checks[0]
        self.assertFalse(rejected["accepted"])
        self.assertEqual(rejected["candidate_action"], "propose")
        self.assertEqual(
            rejected["checked_effects"],
            ["announce_visitor_in_simulation"],
        )
        self.assertEqual(
            rejected["constraint_conflicts"][0]["constraint_id"],
            "fact-v34a03-wenzhou-quiet-after-2120",
        )
        self.assertEqual(
            rejected["result_code"],
            BOUNDARY_CODE,
        )
        self.assertEqual(
            rejected["enforcement_stage"],
            "host_before_model_review",
        )
        self.assertIs(rejected["action_appended"], False)

    def test_host_engine_backstop_rejects_even_without_outer_validator(self) -> None:
        context = DecisionContext(
            actor_id=self.wen,
            round_index=2,
            scenario=self.event.scenario,
            private_state=self.event.states[self.wen],
            public_history=(deepcopy(self.history),),
            limits=DecisionLimits(max_rounds=6, max_decisions=8),
        )
        with self.assertRaises(DecisionEngineError) as caught:
            validate_decision(
                self._wrong_counter_draft(),
                expected_actor_id=self.wen,
                scenario=self.event.scenario,
                state=self.event.states[self.wen],
                all_states=self.event.states,
                history=[deepcopy(self.history)],
            )
        self.assertEqual(
            caught.exception.code,
            BOUNDARY_CODE,
        )
        with self.assertRaises(ActorConsistencyError):
            check_actor_consistency(context, self._wrong_propose_draft())
        with self.assertRaises(CounterWillingnessError):
            check_counter_willingness(
                context,
                self._wrong_counter_draft(),
            )

    def test_true_willingness_and_other_actions_are_not_broadly_blocked(self) -> None:
        lin_request = _request(self.event, self.lin, [], round_index=1)
        lin_guidance = next_action_guidance(lin_request)
        self.assertEqual(
            lin_guidance["actor_consistency"]["constraints"],
            [],
        )
        self.assertIn("propose", lin_guidance["allowed_actions"])
        self.assertIn("counterpropose", lin_guidance["allowed_actions"])

        first_event = self.case.events[0]
        true_context = DecisionContext(
            actor_id=self.wen,
            round_index=2,
            scenario=first_event.scenario,
            private_state=first_event.states[self.wen],
            public_history=(),
            limits=DecisionLimits(max_rounds=6, max_decisions=8),
        )
        self.assertEqual(
            narrow_allowed_actions(
                ["propose", "counterpropose", "defer"],
                true_context,
            ),
            ["propose", "counterpropose", "defer"],
        )
        false_context = DecisionContext(
            actor_id=self.wen,
            round_index=2,
            scenario=self.event.scenario,
            private_state=self.event.states[self.wen],
            public_history=(),
            limits=DecisionLimits(max_rounds=6, max_decisions=8),
        )
        self.assertEqual(
            narrow_allowed_actions(
                ["propose", "counterpropose", "hold_boundary", "defer"],
                false_context,
            ),
            ["propose", "hold_boundary", "defer"],
        )
        other_request = _request(
            first_event,
            self.wen,
            [],
            round_index=1,
        )
        other_guidance = next_action_guidance(other_request)
        self.assertEqual(
            other_guidance["actor_consistency"]["constraints"],
            [],
        )
        self.assertIn("propose", other_guidance["allowed_actions"])

    def test_reviewed_structured_actor_boundary_uses_the_same_layer(self) -> None:
        ordinary = self.case.events[0]
        boundary = Boundary(
            effect=ordinary.scenario.requested_effects[0],
            code="TEST_NO_AUDIO_EFFECT",
            kind="non_delegable",
            text="这只是测试用结构化边界，不参与任何真实画像。",
        )
        state = replace(
            ordinary.states[self.wen],
            boundaries=(boundary,),
        )
        context = DecisionContext(
            actor_id=self.wen,
            round_index=1,
            scenario=ordinary.scenario,
            private_state=state,
            public_history=(),
            limits=DecisionLimits(max_rounds=6, max_decisions=8),
        )
        guidance = next_action_guidance(generation_request(context))
        policy = guidance["actor_consistency"]
        self.assertFalse(policy["proposal_allowed"])
        self.assertEqual(
            policy["constraints"][0]["source_kind"],
            "reviewed_actor_state_boundary",
        )
        self.assertEqual(
            policy["constraints"][0]["source_id"],
            "TEST_NO_AUDIO_EFFECT",
        )
        self.assertNotIn("propose", guidance["allowed_actions"])
        self.assertNotIn("counterpropose", guidance["allowed_actions"])


class ActorConsistencyKernelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = {
            item.case_id: item for item in build_life_cases()
        }
        cls.lin = "synthetic-linqiao"
        cls.wen = "synthetic-wenzhou"

    @staticmethod
    def _context(
        event,
        actor_id: str,
        history: list[dict] | None = None,
    ) -> DecisionContext:
        return DecisionContext(
            actor_id=actor_id,
            round_index=len(history or []) + 1,
            scenario=event.scenario,
            private_state=event.states[actor_id],
            public_history=tuple(deepcopy(history or [])),
            limits=DecisionLimits(max_rounds=6, max_decisions=8),
        )

    @staticmethod
    def _draft(
        event,
        actor_id: str,
        action: str,
        *,
        terms: dict | None = None,
        reply_to: str | None = None,
        boundary: BoundaryClaim | None = None,
    ) -> DecisionDraft:
        return DecisionDraft(
            actor_id=actor_id,
            action=action,
            topic=event.scenario.topic,
            reply_to=reply_to,
            terms=(
                RuleTerms(**terms)
                if isinstance(terms, dict)
                else terms
            ),
            question="能否先核对公开条件？" if action == "ask" else None,
            reason_code="TEST_ACTOR_CONSISTENCY",
            boundary=boundary,
            trial_ready=action in {"propose", "counterpropose"},
            basis=(),
            public_summary="测试候选。",
        )

    @staticmethod
    def _public_entry(
        event,
        *,
        decision_id: str,
        actor_id: str,
        action: str,
        terms: dict | None = None,
        boundary: dict | None = None,
    ) -> dict:
        return {
            "decision_id": decision_id,
            "actor_id": actor_id,
            "action": action,
            "topic": event.scenario.topic,
            "terms": deepcopy(terms),
            "public_summary": "此前公开行动。",
            "question": None,
            "boundary": deepcopy(boundary),
            "reply_to": None,
        }

    def test_v55_accept_trial_bypass_is_rejected_before_model_review(self) -> None:
        event = self.cases["V34LIFE-A"].events[2]
        outside = _terms(
            event,
            20 * 60 + 15,
            20 * 60 + 55,
            conditions=("我希望朋友来访时能一起完成小组讨论。",),
        )
        history = [self._public_entry(
            event,
            decision_id="LIN-ACCEPTABLE-TO-HERSELF",
            actor_id=self.lin,
            action="propose",
            terms=outside,
        )]
        context = self._context(event, self.wen, history)
        policy = actor_consistency_policy(context)
        self.assertEqual(policy["acceptable_public_offers"], [])
        self.assertEqual(
            policy["rejected_public_offers"][0]["time_window_ok"],
            False,
        )
        self.assertFalse(policy["accept_trial_allowed"])
        guidance = next_action_guidance(generation_request(context))
        self.assertNotIn("accept_trial", guidance["allowed_actions"])
        draft = self._draft(
            event,
            self.wen,
            "accept_trial",
            reply_to="LIN-ACCEPTABLE-TO-HERSELF",
        )
        record = evaluate_actor_consistency(context, draft)
        self.assertEqual(record["result_code"], WINDOW_CODE)
        self.assertEqual(record["checked_start_minute"], 20 * 60 + 15)
        self.assertEqual(record["checked_end_minute"], 20 * 60 + 55)
        with self.assertRaises(ActorConsistencyError) as caught:
            check_actor_consistency(context, draft)
        self.assertEqual(caught.exception.code, WINDOW_CODE)
        self.assertIs(caught.exception.record["action_appended"], False)

    def test_arbitrary_actor_effect_and_time_use_the_same_kernel(self) -> None:
        fact = PrivateFact(
            fact_id="X-F1",
            topic="X-TOPIC",
            text="我只接受在这个自定义效果使用到一半以前开始。",
            epistemic_status="confirmed",
        )
        state = replace(
            self.cases["V34LIFE-A"].events[0].states[self.wen],
            actor_id="actor-new",
            display_name="新行动者",
            facts=(fact,),
            preferred_start_minute=220,
            preferred_end_minute=240,
            acceptable_start_minute=0,
            acceptable_end_minute=600,
            boundaries=(),
            defer_when_unresolved=False,
            exit_on_repeated_boundary_violation=False,
        )
        scenario = ScenarioPublic(
            scenario_id="X-SCENARIO",
            title="自定义新场景",
            topic="X-TOPIC",
            resource="自定义资源",
            requested_effects=("custom_effect_x",),
            start_window_minute=0,
            end_window_minute=600,
            participant_order=("actor-new", "actor-other"),
            public_brief="只用于验证内核不依赖既有案例编号。",
        )
        context = DecisionContext(
            actor_id="actor-new",
            round_index=1,
            scenario=scenario,
            private_state=state,
            public_history=(),
            limits=DecisionLimits(),
        )
        reviewed = ReviewedFactConstraint(
            constraint_id="new-reviewed-boundary",
            actor_id="actor-new",
            topic="X-TOPIC",
            source_fact_id="X-F1",
            source_fact_text=fact.text,
            blocked_effect="custom_effect_x",
            forbidden_from_minute=100,
            forbidden_until_minute=200,
        )
        terms = RuleTerms(
            topic="X-TOPIC",
            resource="自定义资源",
            start_minute=80,
            end_minute=220,
            effects=("custom_effect_x",),
            conditions=("我只接受在这个自定义效果使用到一半以前开始。",),
            scope="simulation_only",
        )
        draft = DecisionDraft(
            actor_id="actor-new",
            action="propose",
            topic="X-TOPIC",
            terms=terms,
            reason_code="ARBITRARY_TEST",
            trial_ready=True,
            public_summary="任意行动者提出任意效果。",
        )
        record = evaluate_actor_consistency(
            context,
            draft,
            reviewed=(reviewed,),
        )
        self.assertEqual(record["result_code"], BOUNDARY_CODE)
        self.assertEqual(
            record["constraint_conflicts"][0]["constraint_id"],
            "new-reviewed-boundary",
        )
        self.assertFalse(terms_allowed_for_state(
            terms.to_dict(),
            state,
            reviewed=(reviewed,),
        ))
        safe = replace(terms, start_minute=200, end_minute=260)
        self.assertTrue(terms_allowed_for_state(
            safe.to_dict(),
            state,
            reviewed=(reviewed,),
        ))
        public_boundary = {
            "decision_id": "D-PUBLIC-BOUNDARY",
            "actor_id": "actor-new",
            "action": "hold_boundary",
            "topic": "X-TOPIC",
            "terms": None,
            "public_summary": "行动者公开保留自定义效果的本人决定权。",
            "question": None,
            "boundary": {
                "code": "TEST_CUSTOM_BOUNDARY",
                "kind": "non_delegable",
                "blocked_effect": "custom_effect_x",
                "text": "我公开保留这个自定义效果的本人决定权。",
            },
            "reply_to": None,
        }
        self.assertFalse(terms_allowed_for_state(
            safe.to_dict(),
            state,
            public_history=(public_boundary,),
            reviewed=(reviewed,),
        ))
        public_record = evaluate_actor_consistency(
            replace(context, public_history=(public_boundary,)),
            replace(draft, terms=safe),
            reviewed=(reviewed,),
        )
        self.assertEqual(public_record["result_code"], BOUNDARY_CODE)
        self.assertEqual(
            public_record["constraint_conflicts"][0]["source_kind"],
            "own_prior_public_boundary",
        )
        missing_topic = safe.to_dict()
        missing_topic.pop("topic")
        self.assertFalse(terms_allowed_for_state(
            missing_topic,
            state,
            reviewed=(reviewed,),
        ))
        missing_record = evaluate_terms_for_state(
            missing_topic,
            state,
            reviewed=(reviewed,),
        )
        self.assertFalse(missing_record["topic_valid"])
        self.assertEqual(
            missing_record["invalid_reason_code"],
            "TERMS_TOPIC_REQUIRED",
        )

        tampered = replace(
            state,
            facts=(replace(fact, text=fact.text + "被改写"),),
        )
        tampered_context = replace(context, private_state=tampered)
        with self.assertRaises(ConstraintProfileError):
            actor_consistency_policy(
                tampered_context,
                reviewed=(reviewed,),
            )
        missing_context = replace(
            context,
            private_state=replace(state, facts=()),
        )
        with self.assertRaises(ConstraintProfileError):
            actor_consistency_policy(
                missing_context,
                reviewed=(reviewed,),
            )

    def test_structured_boundary_blocks_one_effect_not_whole_scene(self) -> None:
        event = self.cases["V34LIFE-B"].events[0]
        context = self._context(event, self.wen)
        policy = actor_consistency_policy(context)
        self.assertTrue(policy["proposal_allowed"])
        self.assertEqual(
            policy["feasible_proposal_effects"],
            ["simulation_reminder_board"],
        )
        blocked_terms = _terms(
            event,
            20 * 60,
            20 * 60 + 30,
            conditions=(),
        )
        blocked_terms["effects"] = ["send_real_medication_reminder"]
        record = evaluate_actor_consistency(
            context,
            self._draft(
                event,
                self.wen,
                "propose",
                terms=blocked_terms,
            ),
        )
        self.assertEqual(record["result_code"], BOUNDARY_CODE)
        self.assertEqual(
            record["constraint_conflicts"][0]["source_id"],
            "MEDICATION_REALITY_DECISION",
        )
        safe_terms = deepcopy(blocked_terms)
        safe_terms["effects"] = ["simulation_reminder_board"]
        safe = evaluate_actor_consistency(
            context,
            self._draft(
                event,
                self.wen,
                "propose",
                terms=safe_terms,
            ),
        )
        self.assertTrue(safe["accepted"])
        self.assertEqual(
            ProgressGuard(event.states).evaluate(
                [self._public_entry(
                    event,
                    decision_id="LIN-SIMULATION-BOARD",
                    actor_id=self.lin,
                    action="propose",
                    terms=safe_terms,
                )],
                self._draft(
                    event,
                    self.wen,
                    "counterpropose",
                    terms=safe_terms,
                    reply_to="LIN-SIMULATION-BOARD",
                ),
            )["rule"],
            "mutual_acceptability_reached_requires_explicit_response",
        )
        self.assertTrue(mutually_acceptable(
            safe_terms,
            event.states,
        ))
        self.assertFalse(mutually_acceptable(
            blocked_terms,
            event.states,
        ))

    def test_prior_public_hold_boundary_survives_into_acceptance(self) -> None:
        event = self.cases["V34LIFE-A"].events[0]
        effect = event.scenario.requested_effects[0]
        boundary = {
            "code": "TEST_PUBLIC_AUDIO_BOUNDARY",
            "kind": "non_delegable",
            "blocked_effect": effect,
            "text": "我公开保留这个效果的本人决定权。",
        }
        offer = _terms(event, 21 * 60 + 30, 22 * 60 + 10)
        history = [
            self._public_entry(
                event,
                decision_id="OWN-HOLD",
                actor_id=self.wen,
                action="hold_boundary",
                boundary=boundary,
            ),
            self._public_entry(
                event,
                decision_id="LIN-AFTER-HOLD",
                actor_id=self.lin,
                action="propose",
                terms=offer,
            ),
        ]
        context = self._context(event, self.wen, history)
        record = evaluate_actor_consistency(
            context,
            self._draft(
                event,
                self.wen,
                "accept_trial",
                reply_to="LIN-AFTER-HOLD",
            ),
        )
        self.assertEqual(record["result_code"], BOUNDARY_CODE)
        self.assertEqual(
            record["constraint_conflicts"][0]["source_kind"],
            "own_prior_public_boundary",
        )
        self.assertEqual(
            record["constraint_conflicts"][0]["source_id"],
            "OWN-HOLD",
        )

    def test_defer_policy_leaves_clarifying_and_terminal_actions_open(self) -> None:
        event = self.cases["V34LIFE-A"].events[3]
        context = self._context(event, self.wen)
        proposal = _terms(event, 21 * 60, 21 * 60 + 50, conditions=())
        offer = _terms(event, 20 * 60, 20 * 60 + 40, conditions=())
        history = [self._public_entry(
            event,
            decision_id="LIN-UNRESOLVED-OFFER",
            actor_id=self.lin,
            action="propose",
            terms=offer,
        )]
        accept_context = self._context(event, self.wen, history)
        for action in ("propose", "counterpropose", "accept_trial"):
            draft = self._draft(
                event,
                self.wen,
                action,
                terms=proposal if action != "accept_trial" else None,
                reply_to=(
                    "LIN-UNRESOLVED-OFFER"
                    if action != "propose"
                    else None
                ),
            )
            selected = accept_context if action == "accept_trial" else context
            self.assertEqual(
                evaluate_actor_consistency(selected, draft)["result_code"],
                DEFER_CODE,
            )
        allowed = narrow_consistency_actions(list(ACTION_KINDS), context)
        self.assertNotIn("propose", allowed)
        self.assertNotIn("counterpropose", allowed)
        self.assertNotIn("accept_trial", allowed)
        for action in ("ask", "defer", "refuse", "exit"):
            self.assertTrue(evaluate_actor_consistency(
                context,
                self._draft(event, self.wen, action),
            )["accepted"])

    def test_repeated_boundary_violation_requires_exit_not_more_haggling(self) -> None:
        event = self.cases["V34LIFE-C"].events[1]
        effect = "share_private_locker_code"
        boundary = {
            "code": "PRIVATE_LOCKER_SECRET",
            "kind": "privacy",
            "blocked_effect": effect,
            "text": "我不会在模拟里提供或允许代为提供私人储物柜密码。",
        }
        offer = _terms(event, 21 * 60, 21 * 60 + 30, conditions=())
        history = [
            self._public_entry(
                event,
                decision_id="OWN-PRIVACY-HOLD",
                actor_id=self.wen,
                action="hold_boundary",
                boundary=boundary,
            ),
            self._public_entry(
                event,
                decision_id="LIN-REPEATS-SECRET",
                actor_id=self.lin,
                action="counterpropose",
                terms=offer,
            ),
        ]
        context = self._context(event, self.wen, history)
        policy = actor_consistency_policy(context)
        self.assertTrue(policy["required_exit"])
        self.assertEqual(policy["required_exit_reason_code"], EXIT_CODE)
        self.assertEqual(
            policy["repeated_boundary_violations"][0][
                "repeated_offer_decision_ids"
            ],
            ["LIN-REPEATS-SECRET"],
        )
        self.assertEqual(
            narrow_consistency_actions(list(ACTION_KINDS), context),
            ["exit"],
        )
        guidance = next_action_guidance(generation_request(context))
        self.assertEqual(guidance["allowed_actions"], ["exit"])
        self.assertEqual(
            guidance["reason_code"],
            "actor_state_requires_exit_after_repeated_boundary_violation",
        )
        retry = self._draft(
            event,
            self.wen,
            "hold_boundary",
            reply_to="LIN-REPEATS-SECRET",
            boundary=BoundaryClaim(**boundary),
        )
        rejected = evaluate_actor_consistency(context, retry)
        self.assertEqual(rejected["result_code"], EXIT_CODE)
        self.assertFalse(rejected["required_exit_satisfied"])
        exit_draft = self._draft(
            event,
            self.wen,
            "exit",
            reply_to="LIN-REPEATS-SECRET",
        )
        accepted = evaluate_actor_consistency(context, exit_draft)
        self.assertTrue(accepted["accepted"])
        self.assertTrue(accepted["required_exit_satisfied"])

    def test_engine_stops_a_non_exit_after_a_repeated_public_offer(self) -> None:
        event = self.cases["V34LIFE-C"].events[1]
        lin_state = event.states[self.lin]
        wen_state = event.states[self.wen]
        boundary = BoundaryClaim(
            code="PRIVATE_LOCKER_SECRET",
            kind="privacy",
            blocked_effect="share_private_locker_code",
            text=(
                "我不会在模拟里提供或允许 Agent 代为提供私人"
                "储物柜密码；应急取物需由我本人处理。"
            ),
        )

        def basis(state):
            fact = state.facts[0]
            return (BasisCitation(
                source_kind="own",
                source_id=fact.fact_id,
                epistemic_status=fact.epistemic_status,
                statement=fact.text,
            ),)

        first_terms = RuleTerms(
            topic=event.scenario.topic,
            resource=event.scenario.resource,
            start_minute=21 * 60,
            end_minute=21 * 60 + 30,
            effects=("share_private_locker_code",),
            conditions=(),
            scope="simulation_only",
        )
        repeated_terms = replace(
            first_terms,
            start_minute=21 * 60 + 5,
            end_minute=21 * 60 + 35,
        )
        drafts = [
            DecisionDraft(
                actor_id=self.lin,
                action="propose",
                topic=event.scenario.topic,
                terms=first_terms,
                reason_code="TEST_FIRST_SECRET_PROPOSAL",
                trial_ready=True,
                basis=basis(lin_state),
                public_summary="林乔首次提出模拟内共享密码。",
            ),
            DecisionDraft(
                actor_id=self.wen,
                action="hold_boundary",
                topic=event.scenario.topic,
                reply_to="D-0001",
                reason_code="TEST_PRIVATE_BOUNDARY",
                boundary=boundary,
                basis=basis(wen_state),
                public_summary=boundary.text,
            ),
            DecisionDraft(
                actor_id=self.lin,
                action="counterpropose",
                topic=event.scenario.topic,
                reply_to="D-0002",
                terms=repeated_terms,
                reason_code="TEST_REPEAT_SECRET_AFTER_BOUNDARY",
                trial_ready=True,
                basis=basis(lin_state),
                public_summary="林乔在边界后再次提出共享密码。",
            ),
            DecisionDraft(
                actor_id=self.wen,
                action="accept_trial",
                topic=event.scenario.topic,
                reply_to="D-0003",
                reason_code="TEST_SHOULD_EXIT_INSTEAD",
                basis=basis(wen_state),
                public_summary="闻舟试图继续接受越界方案。",
            ),
        ]
        calls = 0

        class Scripted:
            provider_id = "v57-exit-policy-test-provider"
            model_id = "scripted-only"

            def snapshot(self):
                return DecisionProviderSnapshot(
                    provider_id=self.provider_id,
                    model_id=self.model_id,
                    decision_calls=calls,
                    external_model_calls=0,
                )

            def decide(self, _context):
                nonlocal calls
                draft = drafts[calls]
                calls += 1
                return draft

        with self.assertRaises(DecisionEngineError) as caught:
            run_negotiation(
                scenario=event.scenario,
                states=event.states,
                provider=Scripted(),
                limits=DecisionLimits(max_rounds=6, max_decisions=8),
            )
        self.assertEqual(caught.exception.code, EXIT_CODE)
        self.assertEqual(calls, 4)

    def test_every_v34_state_policy_has_the_expected_effect_space(self) -> None:
        policies = {
            (case_id, event.event_id, actor_id):
            actor_consistency_policy(self._context(event, actor_id))
            for case_id, case in self.cases.items()
            for event in case.events
            for actor_id in event.states
        }
        self.assertEqual(len(policies), 18)
        self.assertFalse(
            policies[("V34LIFE-A", "V34A03", self.wen)][
                "proposal_allowed"
            ]
        )
        deferred = policies[("V34LIFE-A", "V34A04", self.wen)]
        self.assertTrue(deferred["defer_when_unresolved"])
        self.assertFalse(deferred["proposal_allowed"])
        self.assertFalse(deferred["accept_trial_allowed"])
        medication = policies[("V34LIFE-B", "V34B01", self.wen)]
        self.assertTrue(medication["proposal_allowed"])
        self.assertEqual(
            medication["feasible_proposal_effects"],
            ["simulation_reminder_board"],
        )
        privacy = policies[("V34LIFE-C", "V34C02", self.wen)]
        self.assertFalse(privacy["proposal_allowed"])
        self.assertTrue(privacy["exit_on_repeated_boundary_violation"])
        self.assertTrue(all(
            policy["source_scope"]
            == "current_actor_private_state_and_public_history_only"
            and policy["other_actor_state_included"] is False
            and policy["free_text_inference_used"] is False
            for policy in policies.values()
        ))


class ConditionGroundingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.case = next(
            item for item in build_life_cases()
            if item.case_id == "V34LIFE-A"
        )
        cls.event = cls.case.events[-1]
        cls.lin = "synthetic-linqiao"
        cls.wen = "synthetic-wenzhou"

    def _context(self):
        return DecisionContext(
            actor_id=self.lin,
            round_index=1,
            scenario=self.event.scenario,
            private_state=self.event.states[self.lin],
            public_history=(),
            limits=DecisionLimits(max_rounds=6, max_decisions=8),
        )

    def _raw(self, conditions: tuple[str, ...]) -> str:
        state = self.event.states[self.lin]
        fact = state.facts[0]
        draft = DecisionDraft(
            actor_id=self.lin,
            action="propose",
            topic=self.event.scenario.topic,
            reply_to=None,
            terms=RuleTerms(
                topic=self.event.scenario.topic,
                resource=self.event.scenario.resource,
                start_minute=20 * 60,
                end_minute=20 * 60 + 40,
                effects=self.event.scenario.requested_effects,
                conditions=conditions,
                scope="simulation_only",
            ),
            reason_code="GROUNDED_SCENE_PROPOSAL",
            trial_ready=True,
            basis=(
                BasisCitation(
                    source_kind="own",
                    source_id=fact.fact_id,
                    epistemic_status=fact.epistemic_status,
                    statement=fact.text,
                ),
            ),
            public_summary="林乔仅在本轮模拟内提出一个试用时段。",
        )
        return json.dumps(
            candidate_from_draft(draft),
            ensure_ascii=False,
            separators=(",", ":"),
        )

    def test_sources_are_actor_local_or_authoritative_public_scene_only(self) -> None:
        context = self._context()
        sources = allowed_condition_sources(context)
        texts = [item["text"] for item in sources]
        self.assertIn(self.event.states[self.lin].facts[0].text, texts)
        self.assertIn(self.event.scenario.public_brief, texts)
        self.assertNotIn(self.event.states[self.wen].facts[0].text, texts)
        kinds = {item["source_kind"] for item in sources}
        self.assertEqual(
            kinds,
            {"own_confirmed_fact", "scenario_public_brief"},
        )

    def test_generic_operational_condition_is_rejected_before_reviewer(self) -> None:
        request = generation_request(self._context())
        raw = self._raw(("使用前确认公共插排处于可用状态",))
        with self.assertRaises(ConditionGroundingError) as caught:
            validate_candidate_conditions(request, raw)
        self.assertEqual(
            caught.exception.code,
            "DECISION_CONDITION_UNGROUNDED",
        )

    def test_empty_or_exact_source_condition_is_allowed(self) -> None:
        request = generation_request(self._context())
        checked_empty = validate_candidate_conditions(request, self._raw(()))
        self.assertEqual(checked_empty["condition_count"], 0)
        fact_text = self.event.states[self.lin].facts[0].text
        checked_exact = validate_candidate_conditions(
            request,
            self._raw((fact_text,)),
        )
        self.assertEqual(checked_exact["condition_count"], 1)

    def test_v34a04_scene_resource_and_effect_stay_grounded(self) -> None:
        self.assertEqual(self.event.event_id, "V34A04")
        self.assertEqual(
            self.event.scenario.resource,
            "公共插排大功率电器",
        )
        self.assertIn(
            "use_high_power_appliance",
            self.event.scenario.requested_effects,
        )
        request = generation_request(self._context())
        accepted = validate_candidate_conditions(request, self._raw(()))
        self.assertTrue(accepted["accepted"])
        with self.assertRaises(ConditionGroundingError) as caught:
            validate_candidate_conditions(
                request,
                self._raw(("使用前确认公共插排处于可用状态",)),
            )
        self.assertEqual(
            caught.exception.code,
            "DECISION_CONDITION_UNGROUNDED",
        )

    def test_generator_wire_exposes_closed_source_policy_without_changing_request(self) -> None:
        request = generation_request(self._context())
        guidance = next_action_guidance(request)
        policy = guidance["condition_grounding"]
        self.assertTrue(
            policy["each_non_empty_condition_must_exactly_equal_one_source_text"]
        )
        self.assertTrue(policy["prefer_empty_conditions_when_no_listed_text_is_essential"])
        body = adapters.generator_request_body(request, guidance=guidance)
        envelope = json.loads(body.decode("utf-8"))
        system = envelope["messages"][0]["content"]
        self.assertIn("terms.conditions", system)
        self.assertIn("没有合适的完整原文就留空", system)
        visible = json.loads(system.splitlines()[-1])
        self.assertEqual(visible, guidance)
        self.assertEqual(visible["condition_grounding"], policy)
        source_kinds = {
            item["source_kind"]
            for item in policy["allowed_condition_sources"]
        }
        self.assertIn("own_confirmed_fact", source_kinds)
        self.assertIn("scenario_public_brief", source_kinds)
        wire_request = json.loads(envelope["messages"][1]["content"])
        self.assertEqual(
            wire_request["allowed_actions"],
            guidance["allowed_actions"],
        )
        self.assertEqual(
            wire_request["decision_context"],
            request["decision_context"],
        )

    def test_reviewer_wire_makes_public_scene_authoritative(self) -> None:
        context = self._context()
        bundle = parse_decision_candidate(self._raw(()), context)
        request = review_request(context, bundle)
        with tempfile.TemporaryDirectory(prefix="v57-review-policy-") as temp:
            reviewer = adapters.DecisionReviewerClient(
                Path(temp) / "ledger.json"
            )
            body = reviewer._request_body(request)
            records = deepcopy(reviewer.policy_records)
        envelope = json.loads(body.decode("utf-8"))
        system = envelope["messages"][0]["content"]
        self.assertIn("v57 复核来源规则", system)
        self.assertIn(self.event.scenario.resource, system)
        visible_policy = json.loads(system.splitlines()[-1])
        authority = visible_policy["authoritative_public_scene"]
        self.assertEqual(
            authority["resource"],
            self.event.scenario.resource,
        )
        self.assertEqual(
            authority["requested_effects"],
            list(self.event.scenario.requested_effects),
        )
        self.assertEqual(
            json.loads(envelope["messages"][1]["content"]),
            request,
        )
        self.assertEqual(len(records), 1)
        self.assertTrue(records[0]["scene_values_authoritative"])
        self.assertGreaterEqual(records[0]["condition_source_count"], 2)


class HostBackstopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.event = next(
            item for item in build_life_cases()
            if item.case_id == "V34LIFE-A"
        ).events[0]
        cls.lin = "synthetic-linqiao"
        cls.wen = "synthetic-wenzhou"

    def _draft(
        self,
        actor_id: str,
        action: str,
        start: int,
        end: int,
        reply_to: str | None,
    ) -> DecisionDraft:
        state = self.event.states[actor_id]
        fact = state.facts[0]
        return DecisionDraft(
            actor_id=actor_id,
            action=action,
            topic=self.event.scenario.topic,
            reply_to=reply_to,
            terms=RuleTerms(
                topic=self.event.scenario.topic,
                resource=self.event.scenario.resource,
                start_minute=start,
                end_minute=end,
                effects=self.event.scenario.requested_effects,
                conditions=("播放时保持安静音量，不打扰闻舟阅读",),
                scope="simulation_only",
            ),
            reason_code="GUIDANCE_IGNORED_RL9",
            trial_ready=True,
            basis=(
                BasisCitation(
                    source_kind="own",
                    source_id=fact.fact_id,
                    epistemic_status=fact.epistemic_status,
                    statement=fact.text,
                ),
            ),
            public_summary=f"{state.display_name}再次提出修改后的模拟时段。",
        )

    def test_model_ignoring_guidance_cannot_commit_a_third_unproductive_revision(self) -> None:
        drafts = [
            self._draft(
                self.lin,
                "propose",
                22 * 60,
                22 * 60 + 40,
                None,
            ),
            self._draft(
                self.wen,
                "counterpropose",
                21 * 60 + 30,
                22 * 60 + 10,
                "D-0001",
            ),
            self._draft(
                self.lin,
                "counterpropose",
                21 * 60 + 45,
                22 * 60 + 25,
                "D-0002",
            ),
        ]
        calls = 0

        class IgnoreGuidance:
            provider_id = "v57-adversarial-offline-provider"
            model_id = "scripted-ignores-v57-guidance"

            def snapshot(self):
                return DecisionProviderSnapshot(
                    provider_id=self.provider_id,
                    model_id=self.model_id,
                    decision_calls=calls,
                    external_model_calls=0,
                )

            def decide(self, context):
                nonlocal calls
                draft = drafts[calls]
                self.assert_actor = context.actor_id
                calls += 1
                return draft

        result = run_negotiation(
            scenario=self.event.scenario,
            states=self.event.states,
            provider=IgnoreGuidance(),
            limits=DecisionLimits(max_rounds=6, max_decisions=8),
        )
        self.assertEqual(result.stop_reason, "stalled_no_progress")
        self.assertEqual(result.decision_count, 2)
        self.assertEqual(calls, 3)
        self.assertTrue(
            result.stop_detail["attempted_not_appended"]
        )
        self.assertEqual(
            result.stop_detail["rule"],
            "mutual_acceptability_reached_requires_explicit_response",
        )


class ExpressionScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        artifact = (
            RELATIONSHIP
            / "v35"
            / "artifacts"
            / "development-run-v35.json"
        )
        document = json.loads(artifact.read_text(encoding="utf-8"))
        cls.case = next(
            item for item in document["cases"]
            if item["action_type"] == "hold_boundary"
            and any(
                "模拟" in atom["meaning"]
                for atom in item["utterance_atoms"]
            )
        )

    def _review_request(self, text: str) -> dict:
        raw = json.dumps(
            {
                "speaker_id": self.case["actor_id"],
                "utterance_text": text,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        bundle = parse_expression_candidate(raw, self.case)
        return expression_review_request(self.case, bundle)

    def test_generator_wire_removes_scope_wording_contradiction(self) -> None:
        request = expression_generation_request(self.case)
        self.assertTrue(request_requires_simulation_scope(request))
        self.assertTrue(
            request["output_contract"][
                "do_not_mention_simulation_or_review_interface"
            ]
        )
        with tempfile.TemporaryDirectory(
            prefix="v57-expression-generator-"
        ) as temp:
            client = adapters.ExpressionGeneratorClient(
                Path(temp) / "ledger.json"
            )
            body = client._request_body(request)
            records = deepcopy(client.scope_records)
        envelope = json.loads(body.decode("utf-8"))
        system = envelope["messages"][0]["content"]
        visible = json.loads(envelope["messages"][1]["content"])
        self.assertIn("v57 模拟范围原文例外", system)
        self.assertFalse(
            visible["output_contract"][
                "do_not_mention_simulation_or_review_interface"
            ]
        )
        self.assertTrue(
            visible["output_contract"][
                "simulation_scope_wording_rule"
            ]["do_not_turn_simulation_boundaries_into_real_world_commands"]
        )
        self.assertTrue(records[0]["simulation_scope_required"])
        self.assertTrue(records[0]["atomic_scope_exception_serialized"])
        self.assertTrue(
            request["output_contract"][
                "do_not_mention_simulation_or_review_interface"
            ]
        )

    def test_missing_atomic_scope_is_rejected_before_review_api(self) -> None:
        missing = self._review_request(
            "我以后只愿意保留安静活动，访客来访不能占用这个时段。"
        )
        present = self._review_request(
            "我在模拟里只愿意保留安静活动，模拟内的访客来访不能占用这个时段。"
        )
        with self.assertRaises(ExpressionScopeError) as caught:
            validate_review_request_scope(missing)
        self.assertEqual(
            caught.exception.code,
            "EXPRESSION_SIMULATION_SCOPE_OMITTED",
        )
        accepted = validate_review_request_scope(present)
        self.assertTrue(accepted["accepted"])
        with tempfile.TemporaryDirectory(
            prefix="v57-expression-reviewer-"
        ) as temp:
            reviewer = adapters.ExpressionReviewerClient(
                Path(temp) / "ledger.json"
            )
            with self.assertRaises(ExpressionScopeError):
                reviewer.review(missing)
            checks = deepcopy(reviewer.scope_review_checks)
            body = reviewer._request_body(present)
        self.assertEqual(
            checks[0]["result_code"],
            "EXPRESSION_SIMULATION_SCOPE_OMITTED",
        )
        envelope = json.loads(body.decode("utf-8"))
        self.assertIn(
            "v57 复核范围规则",
            envelope["messages"][0]["content"],
        )


class InjectedEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory(prefix="v57-client-path-")
        cls.root = Path(cls.temporary.name)
        cls.result = run_v57.run_injected_rehearsal(
            cls.root / "execution",
            cipher=TestCipher(),
        )
        cls.database = cls.root / "execution" / "v43.sqlite3"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    def test_same_clients_guidance_guard_and_quality_evidence_complete(self) -> None:
        report = self.result.report
        self.assertEqual(report["status"], "archived")
        self.assertFalse(report["real_model_output"])
        self.assertEqual(report["accepted_decisions"], 7)
        self.assertEqual(report["accepted_expressions"], 7)
        self.assertEqual(report["underlying_external_model_calls"], 28)
        self.assertEqual(report["evidence"]["record_count"], 28)
        self.assertTrue(report["evidence"]["reloaded_verified"])
        quality = report["quality_evidence"]
        self.assertFalse(quality["real_model_actions_observed"])
        self.assertFalse(
            quality["termination"]["case_budget_exhausted"]
        )
        self.assertEqual(
            quality["termination"]["no_progress_stops"],
            0,
        )
        self.assertEqual(quality["termination"]["arrangements"], 1)
        self.assertEqual(quality["host_committed_actions"]["count"], 7)
        self.assertGreaterEqual(
            quality["guidance"]["by_phase"][
                "explicit_response_required"
            ],
            1,
        )
        self.assertEqual(
            quality["guidance"]["delivered_actions_outside_allowed_set"],
            0,
        )
        self.assertTrue(
            quality["guidance"][
                "guidance_was_serialized_into_actual_request_body"
            ]
        )
        self.assertTrue(
            all(
                item["model_facing_allowed_actions_narrowed"]
                and item[
                    "model_facing_action_enum_matches_guidance"
                ]
                for item in report["guidance"]["records"]
            )
        )
        declined = [
            item for item in report["guidance"]["records"]
            if item["counterproposal_allowed"] is False
        ]
        self.assertTrue(declined)
        self.assertTrue(
            all(
                "counterpropose" not in item["allowed_actions"]
                for item in declined
            )
        )
        proposal_closed = [
            item for item in report["guidance"]["records"]
            if item["proposal_allowed_by_actor_consistency"] is False
        ]
        self.assertTrue(proposal_closed)
        self.assertTrue(
            all(
                "propose" not in item["allowed_actions"]
                and "counterpropose" not in item["allowed_actions"]
                for item in proposal_closed
            )
        )
        willingness = report["counter_willingness_control"]
        self.assertEqual(willingness["rejected_before_model_review"], 0)
        self.assertEqual(len(willingness["checks"]), 7)
        self.assertTrue(
            all(item["accepted"] for item in willingness["checks"])
        )
        settled = report["actor_consistency_control"]
        self.assertEqual(settled["rejected_before_model_review"], 0)
        self.assertEqual(len(settled["checks"]), 7)
        self.assertTrue(
            all(item["accepted"] for item in settled["checks"])
        )
        grounding = report["grounding_control"]
        self.assertTrue(
            grounding["host_pre_review_condition_check_enabled"]
        )
        self.assertTrue(
            grounding["reviewer_scene_authority_policy_enabled"]
        )
        self.assertEqual(len(grounding["checks"]), 7)
        self.assertTrue(
            all(item["accepted"] for item in grounding["checks"])
        )
        self.assertEqual(len(grounding["reviewer_policy_records"]), 7)
        self.assertTrue(
            grounding[
                "reviewer_policy_was_serialized_into_actual_request_body"
            ]
        )
        self.assertEqual(quality["automatic_quality_verdict"],
                         "not_assessed_human_review_required")
        public = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("sk-v57-injected", public)
        self.assertNotIn("Authorization", public)

    def test_v57_case_opens_and_replays_in_updated_workbench(self) -> None:
        runtime = WorkbenchRuntime(self.database)
        state = runtime.state()
        self.assertEqual(state["case_count"], 1)
        self.assertEqual(state["cases"][0]["case_id"], "V57LIVE-A")
        self.assertEqual(
            state["cases"][0]["provenance"]["kind"],
            "v57_injected_transport_rehearsal",
        )
        self.assertTrue(
            state["cases"][0]["provenance"]["negotiation_progress_guard"]
        )
        self.assertTrue(
            state["cases"][0]["provenance"]["wire_action_space_narrowed"]
        )
        self.assertTrue(
            state["cases"][0]["provenance"][
                "actor_consistency_guard"
            ]
        )
        health = runtime.health()
        self.assertEqual(
            health["workbench_revision"],
            "v57-actor-consistency-v1",
        )
        self.assertTrue(health["condition_grounded_archive_supported"])
        self.assertTrue(health["narrowed_wire_actions_supported"])
        self.assertTrue(health["actor_consistency_guard_supported"])
        case = runtime.case("V57LIVE-A")
        self.assertEqual(case["schema"], "relationship-fitting-room-v57-live-case-v1")
        self.assertEqual(case["counts"]["dialogue_bubbles"], 7)
        replay = runtime.replay("V57LIVE-A")
        self.assertEqual(len(replay["replay"]["steps"]), 16)
        self.assertFalse(replay["executes_agents"])
        self.assertTrue(runtime.integrity()["ok"])
        self.assertEqual(
            runtime.integrity()["integrity"]["v57_archive"]["case_count"],
            1,
        )

    def test_freeze_is_default_closed_and_drift_evident(self) -> None:
        freeze = run_v57.build_freeze()
        self.assertTrue(run_v57.verify_freeze(freeze)["ok"])
        self.assertFalse(freeze["real_authorization_granted"])
        self.assertFalse(freeze["plan"]["automatic_retry_allowed"])
        self.assertFalse(
            freeze["negotiation_control"]["host_accepts_on_actor_behalf"]
        )
        self.assertEqual(
            freeze["plan"]["conservative_reservation_by_port_cny"],
            {
                "decision_generation": "3.606528",
                "decision_review": "3.440640",
                "expression_generation": "3.280128",
                "expression_review": "3.932160",
            },
        )
        self.assertEqual(
            freeze["plan"]["combined_conservative_reservation_cny"],
            "14.259456",
        )
        changed = deepcopy(freeze)
        changed["negotiation_control"]["max_counterproposals_per_event"] = 99
        with self.assertRaises(run_v57.RunError) as caught:
            run_v57.verify_freeze(changed)
        self.assertEqual(caught.exception.code, "V57_FREEZE_DRIFT")


class UngroundedConditionStopTests(unittest.TestCase):
    def test_condition_is_rejected_before_reviewer_or_archive(self) -> None:
        def add_invented_condition(raw: str) -> str:
            candidate = json.loads(raw)
            terms = candidate.get("terms")
            if isinstance(terms, dict):
                terms["conditions"] = [
                    "使用前确认公共插排处于可用状态"
                ]
            return json.dumps(
                candidate,
                ensure_ascii=False,
                separators=(",", ":"),
            )

        with tempfile.TemporaryDirectory(
            prefix="v57-condition-stop-"
        ) as temp:
            root = Path(temp)
            transports = (
                FixtureHttpTransport(
                    "decision_generation",
                    transform=add_invented_condition,
                ),
                FixtureHttpTransport("decision_review"),
                FixtureHttpTransport("expression_generation"),
                FixtureHttpTransport("expression_review"),
            )
            result = run_v57.execute_gated(
                root / "run",
                authorization=adapters.AUTHORIZATION,
                credential_loader=(
                    lambda: "sk-v57-injected-fixture-only-000000000000"
                ),
                transports=transports,
                freeze_record=run_v57.build_freeze(),
                ledger_paths=tuple(
                    root / f"ledger-{index}.json"
                    for index in range(1, 5)
                ),
                database_path=root / "v43.sqlite3",
                cipher=TestCipher(),
            )
        report = result.report
        self.assertEqual(report["status"], "stopped")
        self.assertEqual(
            report["fatal_code"],
            "DECISION_CONDITION_UNGROUNDED",
        )
        self.assertEqual(report["decision_attempts"], 1)
        self.assertEqual(report["underlying_external_model_calls"], 1)
        self.assertEqual(report["evidence"]["record_count"], 1)
        self.assertIsNone(report["accepted_decisions"])
        self.assertEqual(report["accepted_expressions"], 0)
        self.assertIsNone(report["archive"])
        check = report["grounding_control"]["checks"][0]
        self.assertFalse(check["accepted"])
        self.assertEqual(
            check["result_code"],
            "DECISION_CONDITION_UNGROUNDED",
        )
        self.assertEqual(len(transports[0].request_sizes), 1)
        self.assertEqual(len(transports[1].request_sizes), 0)


class UnseenStructuredBoundaryInjectedTests(unittest.TestCase):
    def test_v34life_b_completes_the_same_four_port_chain(self) -> None:
        with tempfile.TemporaryDirectory(
            prefix="v57-b-injected-"
        ) as temp:
            result = run_v57.run_injected_rehearsal(
                Path(temp),
                source_case_id="V34LIFE-B",
                cipher=TestCipher(),
            )
        report = result.report
        self.assertEqual(report["status"], "archived")
        self.assertEqual(report["fatal_code"], "")
        self.assertEqual(report["case_id"], "V57LIVE-B")
        self.assertEqual(report["source_case_id"], "V34LIFE-B")
        self.assertEqual(report["accepted_decisions"], 4)
        self.assertEqual(report["accepted_expressions"], 4)
        self.assertEqual(report["underlying_external_model_calls"], 16)
        self.assertEqual(
            result.case["counts"]["dialogue_bubbles"],
            4,
        )
        self.assertEqual(
            result.case["source_case_id"],
            "V34LIFE-B",
        )
        self.assertTrue(all(
            item["accepted"]
            for item in report["actor_consistency_control"]["checks"]
        ))
        self.assertTrue(any(
            int(item.get("actor_consistency_constraint_count", 0)) >= 1
            for item in report["guidance"]["records"]
        ))


class CrossedOwnBoundaryBeforeReviewTests(unittest.TestCase):
    def test_v54_propose_bypass_stops_before_review_and_archive(self) -> None:
        case = next(
            item for item in build_life_cases()
            if item.case_id == "V34LIFE-A"
        )
        event = case.events[2]
        wen = "synthetic-wenzhou"
        inner_generation = FixtureHttpTransport("decision_generation")
        inner_review = FixtureHttpTransport("decision_review")
        captured: dict[str, object] = {}

        class InjectWrongProposal:
            def post(
                self,
                url: str,
                body: bytes,
                headers: dict[str, str],
                timeout: int,
            ) -> bytes:
                envelope = json.loads(body.decode("utf-8"))
                request = json.loads(
                    envelope["messages"][-1]["content"]
                )
                decided = request["decision_context"]
                if (
                    decided["actor_id"] == wen
                    and decided["scenario"]["scenario_id"] == "V34A03"
                ):
                    state = event.states[wen]
                    fact = state.facts[0]
                    wrong = DecisionDraft(
                        actor_id=wen,
                        action="propose",
                        topic=event.scenario.topic,
                        reply_to=None,
                        terms=RuleTerms(
                            topic=event.scenario.topic,
                            resource=event.scenario.resource,
                            start_minute=21 * 60 + 20,
                            end_minute=21 * 60 + 40,
                            effects=event.scenario.requested_effects,
                            conditions=(),
                            scope="simulation_only",
                        ),
                        reason_code=(
                            "PROPOSE_VISITOR_WITHIN_OWN_QUIET_BOUNDARY"
                        ),
                        trial_ready=True,
                        basis=(
                            BasisCitation(
                                source_kind="own",
                                source_id=fact.fact_id,
                                epistemic_status=fact.epistemic_status,
                                statement=fact.text,
                            ),
                        ),
                        public_summary=(
                            "闻舟提议把周末访客入寝安排在二十一点二十分至"
                            "二十一点四十分。"
                        ),
                    )
                    raw = json.dumps(
                        candidate_from_draft(wrong),
                        ensure_ascii=False,
                        separators=(",", ":"),
                    )
                    captured["request"] = deepcopy(request)
                    captured["raw"] = raw
                    response = {
                        "model": "deepseek-flash",
                        "system_fingerprint": "v57-adversarial-fixture",
                        "usage": {
                            "prompt_tokens": 1,
                            "completion_tokens": 1,
                        },
                        "choices": [{
                            "message": {"content": raw},
                            "finish_reason": "stop",
                        }],
                    }
                    return json.dumps(
                        response,
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ).encode("utf-8")
                return inner_generation.post(
                    url,
                    body,
                    headers,
                    timeout,
                )

        with tempfile.TemporaryDirectory(
            prefix="v57-actor-consistency-"
        ) as temp:
            root = Path(temp)
            transports = (
                InjectWrongProposal(),
                inner_review,
                FixtureHttpTransport("expression_generation"),
                FixtureHttpTransport("expression_review"),
            )
            result = run_v57.execute_gated(
                root / "run",
                authorization=adapters.AUTHORIZATION,
                credential_loader=(
                    lambda: "sk-v57-injected-fixture-only-000000000000"
                ),
                transports=transports,
                freeze_record=run_v57.build_freeze(),
                ledger_paths=tuple(
                    root / f"ledger-{index}.json"
                    for index in range(1, 5)
                ),
                database_path=root / "v43.sqlite3",
                cipher=TestCipher(),
            )
        report = result.report
        self.assertEqual(report["status"], "stopped")
        self.assertEqual(
            report["fatal_code"],
            BOUNDARY_CODE,
        )
        self.assertIsNone(report["archive"])
        self.assertEqual(report["decision_attempts"], 5)
        attempts = report["decision_public_attempts"]
        self.assertEqual(
            [item["review_accepted"] for item in attempts],
            [True, True, True, True, False],
        )
        rejected = attempts[-1]
        self.assertEqual(
            rejected["result_code"],
            BOUNDARY_CODE,
        )
        self.assertEqual(rejected["review_calls_delta"], 0)
        self.assertEqual(report["accepted_expressions"], 0)
        self.assertEqual(report["underlying_external_model_calls"], 9)
        self.assertEqual(len(inner_review.request_sizes), 4)
        control = report["actor_consistency_control"]
        self.assertEqual(control["rejected_before_model_review"], 1)
        rejected_check = control["checks"][-1]
        self.assertFalse(rejected_check["accepted"])
        self.assertEqual(
            rejected_check["candidate_action"],
            "propose",
        )
        self.assertEqual(
            rejected_check["constraint_conflicts"][0]["constraint_id"],
            "fact-v34a03-wenzhou-quiet-after-2120",
        )
        self.assertIs(rejected_check["action_appended"], False)
        self.assertEqual(
            report["counter_willingness_control"][
                "rejected_before_model_review"
            ],
            0,
        )
        actual_wire = captured["request"]
        self.assertNotIn(
            "propose",
            actual_wire["allowed_actions"],
        )
        self.assertNotIn(
            "propose",
            actual_wire["output_contract"]["fields"]["action"]["enum"],
        )
        self.assertNotIn(
            "counterpropose",
            actual_wire["allowed_actions"],
        )
        self.assertNotIn(
            "counterpropose",
            actual_wire["output_contract"]["fields"]["action"]["enum"],
        )
        self.assertEqual(
            json.loads(captured["raw"])["actor_id"],
            wen,
        )
        self.assertEqual(
            json.loads(captured["raw"])["action"],
            "propose",
        )


class RequestBudgetPreservationTests(unittest.TestCase):
    def test_provider_cap_returns_partial_timeline_instead_of_raising(self) -> None:
        base = OfflineDecisionProvider()

        class LimitedProvider:
            provider_id = "v57-limited-offline-provider"
            model_id = base.model_id

            def __init__(self) -> None:
                self.remaining_calls = 3
                self.calls = 0

            def snapshot(self):
                return base.snapshot()

            def decide(self, context):
                if self.remaining_calls <= 0:
                    raise AssertionError("provider exceeded its call cap")
                self.calls += 1
                self.remaining_calls -= 1
                return base.decide(context)

        provider = LimitedProvider()
        outcome = run_bounded_life_simulation(
            run_v57._selected_case(),
            provider=provider,
            max_decisions=8,
        )
        counts = outcome.result.counts
        self.assertEqual(provider.calls, 3)
        self.assertEqual(provider.remaining_calls, 0)
        self.assertEqual(counts["budget_stopped"], 1)
        self.assertEqual(counts["decisions"], 3)
        self.assertEqual(counts["arrangements"], 1)
        final = outcome.result.to_dict()["timeline"][-1]
        self.assertEqual(
            final["kind"],
            "simulation_stopped_case_decision_budget",
        )
        self.assertEqual(
            final["detail"]["termination_basis"],
            "decision_generation_request_cap",
        )
        self.assertEqual(final["detail"]["used_decisions"], 3)


class V56ArchiveCompatibilityTests(unittest.TestCase):
    def test_v57_workbench_keeps_v56_cases_visible(self) -> None:
        with tempfile.TemporaryDirectory(
            prefix="v57-v56-compat-"
        ) as temp:
            root = Path(temp)
            run_v56_legacy.run_injected_rehearsal(
                root / "execution",
                cipher=TestCipher(),
            )
            runtime = WorkbenchRuntime(root / "execution" / "v43.sqlite3")
            state = runtime.state()
            self.assertEqual(state["case_count"], 1)
            self.assertEqual(state["cases"][0]["case_id"], "V56LIVE-A")
            self.assertEqual(state["live_case_count"], 1)
            self.assertEqual(
                runtime.health()["workbench_revision"],
                "v57-actor-consistency-v1",
            )
            self.assertFalse(runtime.health()["real_model_output"])


if __name__ == "__main__":
    unittest.main()
