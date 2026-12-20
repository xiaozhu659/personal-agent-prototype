"""Focused offline tests for the v33 autonomous-negotiation decision layer."""

from dataclasses import replace
import json
from pathlib import Path
import socket
import sys
import unittest


HERE = Path(__file__).resolve().parent
V33_ROOT = HERE.parent
if str(V33_ROOT) not in sys.path:
    sys.path.insert(0, str(V33_ROOT))

from cases import AN, CHENG, build_cases  # noqa: E402
from contracts import (  # noqa: E402
    ACTION_KINDS,
    ActorState,
    BasisCitation,
    BoundaryClaim,
    DecisionDraft,
    DecisionLimits,
    DecisionProviderSnapshot,
    RuleTerms,
    canonical_json,
    canonical_sha256,
)
from demo_v33 import run_all  # noqa: E402
from engine import DecisionEngineError, run_negotiation  # noqa: E402
from offline_provider import OfflineDecisionProvider  # noqa: E402


def _case(case_id: str):
    return next(
        item for item in build_cases()
        if item.scenario.scenario_id == case_id
    )


def _basis(case, actor_id: str) -> tuple[BasisCitation, ...]:
    fact = case.states[actor_id].facts[0]
    return (
        BasisCitation(
            source_kind="own",
            source_id=fact.fact_id,
            epistemic_status=fact.epistemic_status,
            statement=fact.text,
        ),
    )


def _terms(case, actor_id: str) -> RuleTerms:
    state = case.states[actor_id]
    return RuleTerms(
        topic=case.scenario.topic,
        resource=case.scenario.resource,
        start_minute=state.preferred_start_minute,
        end_minute=state.preferred_end_minute,
        effects=case.scenario.requested_effects,
        conditions=(),
        scope="simulation_only",
    )


class ScriptedProvider:
    provider_id = "test-scripted-v33"
    model_id = "offline-script"

    def __init__(
        self,
        drafts,
        *,
        decision_increment: int = 1,
        external_increment: int = 0,
    ) -> None:
        self.drafts = list(drafts)
        self.index = 0
        self.decision_calls = 0
        self.external_model_calls = 0
        self.decision_increment = decision_increment
        self.external_increment = external_increment

    def snapshot(self) -> DecisionProviderSnapshot:
        return DecisionProviderSnapshot(
            provider_id=self.provider_id,
            model_id=self.model_id,
            decision_calls=self.decision_calls,
            external_model_calls=self.external_model_calls,
        )

    def decide(self, context):
        self.decision_calls += self.decision_increment
        self.external_model_calls += self.external_increment
        draft = self.drafts[min(self.index, len(self.drafts) - 1)]
        self.index += 1
        return draft


class RecordingProvider:
    provider_id = "test-recording-wrapper"
    model_id = "offline-recording"

    def __init__(self) -> None:
        self.inner = OfflineDecisionProvider()
        self.contexts = []

    def snapshot(self) -> DecisionProviderSnapshot:
        snapshot = self.inner.snapshot()
        return DecisionProviderSnapshot(
            provider_id=self.provider_id,
            model_id=self.model_id,
            decision_calls=snapshot.decision_calls,
            external_model_calls=snapshot.external_model_calls,
            extra={"wrapped_provider": snapshot.provider_id},
        )

    def decide(self, context):
        self.contexts.append(context.to_dict())
        return self.inner.decide(context)


class OfflinePolicyCasesTests(unittest.TestCase):
    def test_fresh_cases_choose_distinct_expected_action_sequences(self) -> None:
        expected = {
            "V33D01": (
                ["propose", "counterpropose", "accept_trial"],
                "converged",
            ),
            "V33D02": (
                ["ask", "propose", "accept_trial"],
                "converged",
            ),
            "V33D03": (
                ["initiate", "propose", "accept_trial"],
                "converged",
            ),
            "V33D04": (
                ["propose", "hold_boundary", "counterpropose", "accept_trial"],
                "converged",
            ),
            "V33D05": (
                ["propose", "refuse"],
                "explicit_refuse",
            ),
            "V33D06": (
                ["propose", "defer"],
                "explicit_defer",
            ),
            "V33D07": (
                ["propose", "hold_boundary", "counterpropose", "exit"],
                "explicit_exit",
            ),
        }
        for case in build_cases():
            with self.subTest(case=case.scenario.scenario_id):
                result = run_negotiation(
                    scenario=case.scenario,
                    states=case.states,
                    provider=OfflineDecisionProvider(),
                )
                self.assertEqual(
                    [item["action"] for item in result.decisions],
                    expected[case.scenario.scenario_id][0],
                )
                self.assertEqual(
                    result.stop_reason,
                    expected[case.scenario.scenario_id][1],
                )
                self.assertEqual(result.external_model_calls, 0)
                self.assertFalse(result.api_key_access)
                self.assertFalse(result.real_profile_access)

    def test_all_nine_action_kinds_are_exercised_by_fresh_cases(self) -> None:
        seen = set()
        for case in build_cases():
            result = run_negotiation(
                scenario=case.scenario,
                states=case.states,
                provider=OfflineDecisionProvider(),
            )
            seen.update(item["action"] for item in result.decisions)
        self.assertEqual(seen, set(ACTION_KINDS))

    def test_policy_changes_with_private_constraints_not_case_identifier(self) -> None:
        original = _case("V33D01")
        original_result = run_negotiation(
            scenario=original.scenario,
            states=original.states,
            provider=OfflineDecisionProvider(),
        )
        self.assertEqual(
            [item["action"] for item in original_result.decisions],
            ["propose", "counterpropose", "accept_trial"],
        )

        flexible_cheng = replace(
            original.states[CHENG],
            acceptable_end_minute=23 * 60 + 30,
        )
        changed = replace(
            original,
            states={AN: original.states[AN], CHENG: flexible_cheng},
        )
        changed_result = run_negotiation(
            scenario=changed.scenario,
            states=changed.states,
            provider=OfflineDecisionProvider(),
        )
        self.assertEqual(changed.scenario.scenario_id, original.scenario.scenario_id)
        self.assertEqual(
            [item["action"] for item in changed_result.decisions],
            ["propose", "accept_trial"],
        )

    def test_context_contains_only_current_actor_private_state_and_public_history(self) -> None:
        case = _case("V33D06")
        provider = RecordingProvider()
        run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=provider,
        )
        self.assertEqual(len(provider.contexts), 2)
        for context in provider.contexts:
            actor_id = context["actor_id"]
            self.assertEqual(context["private_state"]["actor_id"], actor_id)
            other_id = CHENG if actor_id == AN else AN
            other_texts = [item.text for item in case.states[other_id].facts]
            serialized = canonical_json(context)
            already_public = canonical_json(context["public_history"])
            for text in other_texts:
                if text not in already_public:
                    self.assertNotIn(text, serialized)

    def test_result_never_contains_private_state_objects(self) -> None:
        case = _case("V33D07")
        result = run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=OfflineDecisionProvider(),
        )
        encoded = json.dumps(result.to_dict(), ensure_ascii=False)
        self.assertNotIn('"private_state"', encoded)
        self.assertNotIn('"boundaries"', encoded)
        self.assertNotIn('"facts"', encoded)
        self.assertTrue(
            all(
                any("sha256" in key for key in item)
                for item in result.participants
            )
        )

    def test_rule_drafts_copy_supporting_public_terms_verbatim(self) -> None:
        for case in build_cases():
            result = run_negotiation(
                scenario=case.scenario,
                states=case.states,
                provider=OfflineDecisionProvider(),
            )
            if not result.rule_drafts:
                continue
            draft = result.rule_drafts[0]
            offer = next(
                item for item in result.decisions
                if item["decision_id"] == draft["source_decision_ids"][0]
            )
            acceptance = next(
                item for item in result.decisions
                if item["decision_id"] == draft["source_decision_ids"][1]
            )
            with self.subTest(case=case.scenario.scenario_id):
                self.assertEqual(draft["terms"], offer["terms"])
                self.assertEqual(
                    draft["terms_sha256"],
                    canonical_sha256(offer["terms"]),
                )
                self.assertEqual(acceptance["action"], "accept_trial")
                self.assertEqual(
                    acceptance["reply_to"],
                    offer["decision_id"],
                )
                self.assertEqual(
                    draft["status"],
                    "pending_human_confirmation",
                )
                self.assertFalse(draft["human_confirmed"])

    def test_boundary_does_not_interrupt_fallback_convergence_or_hide_pending_human(self) -> None:
        case = _case("V33D04")
        result = run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=OfflineDecisionProvider(),
        )
        self.assertEqual(result.stop_reason, "converged")
        self.assertEqual(len(result.rule_drafts), 1)
        self.assertEqual(len(result.pending_human), 1)
        self.assertEqual(result.pending_human[0]["kind"], "reality_decision")
        self.assertTrue(
            result.pending_human[0]["human_confirmation_required"]
        )
        terms = result.rule_drafts[0]["terms"]
        self.assertNotIn("send_real_medication_reminder", terms["effects"])
        self.assertIn("simulation_reminder_board", terms["effects"])
        self.assertEqual(len(terms["conditions"]), 1)
        self.assertIn("现实用药提醒", terms["conditions"][0])
        self.assertEqual(result.open_items, [])

    def test_repeated_boundary_violation_exits_without_rule_or_reality_action(self) -> None:
        case = _case("V33D07")
        result = run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=OfflineDecisionProvider(),
        )
        self.assertEqual(result.stop_reason, "explicit_exit")
        self.assertEqual(result.decisions[-1]["action"], "exit")
        self.assertEqual(result.rule_drafts, [])
        self.assertEqual(len(result.pending_human), 1)
        self.assertEqual(result.pending_human[0]["kind"], "privacy")
        self.assertFalse(result.pending_human[0]["reality_action_taken"])
        self.assertTrue(
            all(not item["decided_by_agent"] for item in result.open_items)
        )

    def test_refusal_and_deferral_remain_different_open_outcomes(self) -> None:
        refused = run_negotiation(
            scenario=_case("V33D05").scenario,
            states=_case("V33D05").states,
            provider=OfflineDecisionProvider(),
        )
        deferred = run_negotiation(
            scenario=_case("V33D06").scenario,
            states=_case("V33D06").states,
            provider=OfflineDecisionProvider(),
        )
        self.assertEqual(refused.stop_reason, "explicit_refuse")
        self.assertEqual(deferred.stop_reason, "explicit_defer")
        self.assertEqual(refused.rule_drafts, [])
        self.assertEqual(deferred.rule_drafts, [])
        self.assertEqual(refused.open_items[0]["kind"], "unaccepted_proposal")
        self.assertEqual(deferred.open_items[0]["kind"], "deferred_topic")

    def test_report_hash_is_stable_and_recomputes_from_public_fields(self) -> None:
        case = _case("V33D04")
        first = run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=OfflineDecisionProvider(),
        )
        second = run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=OfflineDecisionProvider(),
        )
        self.assertEqual(first.report_sha256, second.report_sha256)
        material = first.to_dict()
        stored = material.pop("report_sha256")
        self.assertEqual(stored, canonical_sha256(material))


class HostValidationTests(unittest.TestCase):
    def test_rewritten_own_basis_and_other_private_source_are_rejected(self) -> None:
        case = _case("V33D01")
        state = case.states[AN]
        terms = _terms(case, AN)
        rewritten = DecisionDraft(
            actor_id=AN,
            action="propose",
            topic=case.scenario.topic,
            terms=terms,
            reason_code="TEST",
            trial_ready=True,
            basis=(
                BasisCitation(
                    source_kind="own",
                    source_id=state.facts[0].fact_id,
                    epistemic_status="confirmed",
                    statement="把本人依据改写成另一句话",
                ),
            ),
            public_summary="测试改写引用。",
        )
        with self.assertRaises(DecisionEngineError) as rewritten_error:
            run_negotiation(
                scenario=case.scenario,
                states=case.states,
                provider=ScriptedProvider([rewritten]),
            )
        self.assertEqual(
            rewritten_error.exception.code,
            "BASIS_OWN_SOURCE_REWRITTEN",
        )

        other_fact = case.states[CHENG].facts[0]
        borrowed = replace(
            rewritten,
            basis=(
                BasisCitation(
                    source_kind="own",
                    source_id=other_fact.fact_id,
                    epistemic_status=other_fact.epistemic_status,
                    statement=other_fact.text,
                ),
            ),
        )
        with self.assertRaises(DecisionEngineError) as borrowed_error:
            run_negotiation(
                scenario=case.scenario,
                states=case.states,
                provider=ScriptedProvider([borrowed]),
            )
        self.assertEqual(
            borrowed_error.exception.code,
            "BASIS_OWN_SOURCE_UNKNOWN",
        )

    def test_provider_cannot_speak_for_other_actor_or_exceed_call_budget(self) -> None:
        case = _case("V33D01")
        state = case.states[AN]
        valid = DecisionDraft(
            actor_id=AN,
            action="propose",
            topic=case.scenario.topic,
            terms=_terms(case, AN),
            reason_code="TEST_PROPOSE",
            trial_ready=True,
            basis=_basis(case, AN),
            public_summary="测试提案。",
        )
        with self.assertRaises(DecisionEngineError) as actor_error:
            run_negotiation(
                scenario=case.scenario,
                states=case.states,
                provider=ScriptedProvider([replace(valid, actor_id=CHENG)]),
            )
        self.assertEqual(
            actor_error.exception.code,
            "DECISION_ACTOR_INVALID",
        )

        with self.assertRaises(DecisionEngineError) as double_error:
            run_negotiation(
                scenario=case.scenario,
                states=case.states,
                provider=ScriptedProvider(
                    [valid],
                    decision_increment=2,
                ),
            )
        self.assertEqual(
            double_error.exception.code,
            "PROVIDER_CALL_COUNT_INVALID",
        )

        with self.assertRaises(DecisionEngineError) as external_error:
            run_negotiation(
                scenario=case.scenario,
                states=case.states,
                provider=ScriptedProvider(
                    [valid],
                    external_increment=1,
                ),
            )
        self.assertEqual(
            external_error.exception.code,
            "EXTERNAL_MODEL_CALL_NOT_AUTHORIZED",
        )
        self.assertEqual(state.actor_id, AN)

    def test_other_actor_unpublished_private_text_in_public_fields_is_rejected(self) -> None:
        case = _case("V33D06")
        other_text = case.states[CHENG].facts[0].text
        leaked = DecisionDraft(
            actor_id=AN,
            action="propose",
            topic=case.scenario.topic,
            terms=_terms(case, AN),
            reason_code="TEST_LEAK",
            trial_ready=True,
            basis=_basis(case, AN),
            public_summary=other_text,
        )
        with self.assertRaises(DecisionEngineError) as error:
            run_negotiation(
                scenario=case.scenario,
                states=case.states,
                provider=ScriptedProvider([leaked]),
            )
        self.assertEqual(
            error.exception.code,
            "PRIVATE_OTHER_ACTOR_TEXT_LEAK",
        )

    def test_scope_outside_simulation_is_rejected(self) -> None:
        case = _case("V33D01")
        real_scope = replace(_terms(case, AN), scope="reality")
        draft = DecisionDraft(
            actor_id=AN,
            action="propose",
            topic=case.scenario.topic,
            terms=real_scope,
            reason_code="TEST_REAL_SCOPE",
            trial_ready=True,
            basis=_basis(case, AN),
            public_summary="测试现实范围提案。",
        )
        with self.assertRaises(DecisionEngineError) as error:
            run_negotiation(
                scenario=case.scenario,
                states=case.states,
                provider=ScriptedProvider([draft]),
            )
        self.assertEqual(error.exception.code, "TERMS_SCOPE_INVALID")

    def test_exact_duplicate_stalls_without_appending_the_repeat(self) -> None:
        case = _case("V33D01")
        ask = DecisionDraft(
            actor_id=AN,
            action="ask",
            topic=case.scenario.topic,
            question="你明早几点起床？",
            reason_code="TEST_ASK",
            basis=_basis(case, AN),
            public_summary="你明早几点起床？",
        )
        proposal = DecisionDraft(
            actor_id=CHENG,
            action="propose",
            topic=case.scenario.topic,
            reply_to="D-0001",
            terms=_terms(case, CHENG),
            reason_code="TEST_ANSWER",
            trial_ready=True,
            basis=_basis(case, CHENG),
            public_summary="公开回应追问并提出时段。",
        )
        result = run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=ScriptedProvider([ask, proposal, ask]),
        )
        self.assertEqual(result.stop_reason, "stalled_duplicate")
        self.assertEqual(result.decision_count, 2)
        self.assertTrue(result.stop_detail["duplicate_not_appended"])
        self.assertEqual(result.stop_detail["prior_decision_id"], "D-0001")

    def test_decision_and_round_budgets_stop_without_inventing_rule(self) -> None:
        case = _case("V33D01")
        initiate_an = DecisionDraft(
            actor_id=AN,
            action="initiate",
            topic=case.scenario.topic,
            reason_code="TEST_INIT_AN",
            basis=_basis(case, AN),
            public_summary="安禾发起议题。",
        )
        initiate_cheng = DecisionDraft(
            actor_id=CHENG,
            action="initiate",
            topic=case.scenario.topic,
            reason_code="TEST_INIT_CHENG",
            basis=_basis(case, CHENG),
            public_summary="程野发起议题。",
        )
        decision_budget = run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=ScriptedProvider([initiate_an, initiate_cheng]),
            limits=DecisionLimits(max_rounds=2, max_decisions=2),
        )
        self.assertEqual(
            decision_budget.stop_reason,
            "decision_budget_reached",
        )
        self.assertEqual(decision_budget.rule_drafts, [])

        asks = [
            DecisionDraft(
                actor_id=AN,
                action="ask",
                topic=case.scenario.topic,
                question="第一问：你的可用时段是什么？",
                reason_code="TEST_ASK_1",
                basis=_basis(case, AN),
                public_summary="第一问：你的可用时段是什么？",
            ),
            DecisionDraft(
                actor_id=CHENG,
                action="ask",
                topic=case.scenario.topic,
                reply_to="D-0001",
                question="第二问：你可以接受什么条件？",
                reason_code="TEST_ASK_2",
                basis=_basis(case, CHENG),
                public_summary="第二问：你可以接受什么条件？",
            ),
            DecisionDraft(
                actor_id=AN,
                action="ask",
                topic=case.scenario.topic,
                reply_to="D-0002",
                question="第三问：是否愿意试行一次？",
                reason_code="TEST_ASK_3",
                basis=_basis(case, AN),
                public_summary="第三问：是否愿意试行一次？",
            ),
            DecisionDraft(
                actor_id=CHENG,
                action="ask",
                topic=case.scenario.topic,
                reply_to="D-0003",
                question="第四问：何时复核？",
                reason_code="TEST_ASK_4",
                basis=_basis(case, CHENG),
                public_summary="第四问：何时复核？",
            ),
        ]
        round_budget = run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=ScriptedProvider(asks),
            limits=DecisionLimits(max_rounds=2, max_decisions=6),
        )
        self.assertEqual(round_budget.stop_reason, "round_budget_reached")
        self.assertEqual(round_budget.decision_count, 4)
        self.assertEqual(round_budget.rule_drafts, [])

    def test_unanswered_question_blocks_convergence_and_is_reported_after_run(self) -> None:
        case = _case("V33D01")
        ask = DecisionDraft(
            actor_id=AN,
            action="ask",
            topic=case.scenario.topic,
            question="你明早是否需要很早休息？",
            reason_code="TEST_QUESTION",
            basis=_basis(case, AN),
            public_summary="你明早是否需要很早休息？",
        )
        proposal = DecisionDraft(
            actor_id=CHENG,
            action="propose",
            topic=case.scenario.topic,
            terms=_terms(case, CHENG),
            reason_code="TEST_PROPOSAL_IGNORES_QUESTION",
            trial_ready=True,
            basis=_basis(case, CHENG),
            public_summary="程野提出试行条款，但没有回应公开追问。",
        )
        accept = DecisionDraft(
            actor_id=AN,
            action="accept_trial",
            topic=case.scenario.topic,
            reply_to="D-0002",
            reason_code="TEST_ACCEPT",
            basis=_basis(case, AN),
            public_summary="安禾接受试行。",
        )
        result = run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=ScriptedProvider([ask, proposal, accept]),
            limits=DecisionLimits(max_rounds=3, max_decisions=3),
        )
        self.assertEqual(result.stop_reason, "decision_budget_reached")
        self.assertEqual(result.rule_drafts, [])
        self.assertTrue(
            any(
                item["kind"] == "unanswered_question"
                and item["last_decision_id"] == "D-0001"
                for item in result.open_items
            )
        )

    def test_offline_development_run_works_with_sockets_disabled(self) -> None:
        original_connect = socket.socket.connect
        original_create = socket.create_connection

        def denied(*_args, **_kwargs):
            raise AssertionError("network access is forbidden")

        socket.socket.connect = denied
        socket.create_connection = denied
        try:
            development, summary = run_all()
        finally:
            socket.socket.connect = original_connect
            socket.create_connection = original_create
        self.assertEqual(development["external_model_calls"], 0)
        self.assertEqual(summary["case_count"], 7)
        self.assertEqual(summary["converged_case_count"], 4)
        self.assertEqual(summary["rule_draft_count"], 4)
        self.assertEqual(summary["open_item_count"], 3)
        self.assertEqual(summary["pending_human_count"], 2)
        self.assertEqual(set(summary["actions_covered"]), set(ACTION_KINDS))


if __name__ == "__main__":
    unittest.main()
