"""Offline acceptance for the v48 no-progress negotiation guard."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys
import unittest


HERE = Path(__file__).resolve().parent
V48_ROOT = HERE.parent
RELATIONSHIP = V48_ROOT.parent
for directory in (
    V48_ROOT,
    RELATIONSHIP / "v33",
    RELATIONSHIP / "v34",
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from contracts import (  # noqa: E402
    BasisCitation,
    BoundaryClaim,
    DecisionDraft,
    DecisionLimits,
    DecisionProviderSnapshot,
    RuleTerms,
)
from life_cases import build_life_cases  # noqa: E402
from progress_engine import run_negotiation  # noqa: E402
from progress_guard import ProgressGuard  # noqa: E402
from bounded_life import run_bounded_life_simulation  # noqa: E402
from offline_provider import OfflineDecisionProvider  # noqa: E402


def _draft(
    event,
    *,
    actor_id: str,
    action: str,
    start: int,
    end: int,
    reply_to: str | None,
    reason_code: str,
) -> DecisionDraft:
    state = event.states[actor_id]
    fact = state.facts[0]
    return DecisionDraft(
        actor_id=actor_id,
        action=action,
        topic=event.scenario.topic,
        reply_to=reply_to,
        terms=RuleTerms(
            topic=event.scenario.topic,
            resource=event.scenario.resource,
            start_minute=start,
            end_minute=end,
            effects=event.scenario.requested_effects,
            conditions=("播放时保持安静音量，不打扰闻舟阅读",),
            scope="simulation_only",
        ),
        reason_code=reason_code,
        trial_ready=True,
        basis=(
            BasisCitation(
                source_kind="own",
                source_id=fact.fact_id,
                epistemic_status=fact.epistemic_status,
                statement=fact.text,
            ),
        ),
        public_summary=f"{state.display_name}提出修改后的模拟试行时段。",
    )


def _answer(
    event,
    *,
    actor_id: str,
    action: str,
    reply_to: str | None,
    reason_code: str,
    question: str | None = None,
    boundary: BoundaryClaim | None = None,
) -> DecisionDraft:
    state = event.states[actor_id]
    fact = state.facts[0]
    return DecisionDraft(
        actor_id=actor_id,
        action=action,
        topic=event.scenario.topic,
        reply_to=reply_to,
        question=question,
        reason_code=reason_code,
        boundary=boundary,
        basis=(
            BasisCitation(
                source_kind="own",
                source_id=fact.fact_id,
                epistemic_status=fact.epistemic_status,
                statement=fact.text,
            ),
        ),
        public_summary=f"{state.display_name}对当前议题作出{action}行动。",
    )


class _ReplayProvider:
    provider_id = "v48-offline-recorded-decision-replay"
    model_id = "recorded-public-v47-decisions"

    def __init__(self, drafts: list[DecisionDraft]) -> None:
        self._drafts = drafts
        self._calls = 0

    def snapshot(self) -> DecisionProviderSnapshot:
        return DecisionProviderSnapshot(
            provider_id=self.provider_id,
            model_id=self.model_id,
            decision_calls=self._calls,
            external_model_calls=0,
            extra={"recorded_replay": True},
        )

    def decide(self, context):
        if self._calls >= len(self._drafts):
            raise AssertionError("replay provider received an unexpected call")
        draft = self._drafts[self._calls]
        if draft.actor_id != context.actor_id:
            raise AssertionError("recorded actor order does not match host order")
        self._calls += 1
        return draft


class _HybridProvider:
    """Replay the unproductive v47 prefix, then use v33's offline policy."""

    provider_id = "v48-hybrid-recorded-prefix-and-offline-policy"
    model_id = "recorded-prefix-plus-offline-policy"

    def __init__(self, prefix: list[DecisionDraft]) -> None:
        self._prefix = prefix
        self._offline = OfflineDecisionProvider()
        self._replayed = 0

    def snapshot(self) -> DecisionProviderSnapshot:
        delegated = self._offline.snapshot()
        return DecisionProviderSnapshot(
            provider_id=self.provider_id,
            model_id=self.model_id,
            decision_calls=self._replayed + delegated.decision_calls,
            external_model_calls=0,
            extra={
                "recorded_prefix_calls": self._replayed,
                "delegated_offline_calls": delegated.decision_calls,
            },
        )

    def decide(self, context):
        if self._replayed < len(self._prefix):
            draft = self._prefix[self._replayed]
            if draft.actor_id != context.actor_id:
                raise AssertionError("recorded prefix actor mismatch")
            self._replayed += 1
            return draft
        return self._offline.decide(context)


class ProgressGuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        case = next(
            item for item in build_life_cases()
            if item.case_id == "V34LIFE-A"
        )
        cls.case = case
        cls.event = case.events[0]
        lin = "synthetic-linqiao"
        wen = "synthetic-wenzhou"
        cls.replay = [
            _draft(
                cls.event,
                actor_id=lin,
                action="propose",
                start=22 * 60,
                end=22 * 60 + 40,
                reply_to=None,
                reason_code="PROPOSE_TRIAL_AUDIO_SLOT",
            ),
            _draft(
                cls.event,
                actor_id=wen,
                action="counterpropose",
                start=21 * 60 + 30,
                end=22 * 60 + 10,
                reply_to="D-0001",
                reason_code="COUNTERPROPOSE_EARLIER_QUIET_SLOT",
            ),
            _draft(
                cls.event,
                actor_id=lin,
                action="counterpropose",
                start=21 * 60 + 45,
                end=22 * 60 + 25,
                reply_to="D-0002",
                reason_code="COUNTERPROPOSE_MIDPOINT_QUIET_SLOT",
            ),
        ]

    def test_v47_small_changes_stop_after_two_committed_decisions(self) -> None:
        provider = _ReplayProvider(self.replay)
        result = run_negotiation(
            scenario=self.event.scenario,
            states=self.event.states,
            provider=provider,
            limits=DecisionLimits(max_rounds=6, max_decisions=8),
        )
        self.assertEqual(result.stop_reason, "stalled_no_progress")
        self.assertEqual(result.decision_count, 2)
        self.assertEqual(
            result.stop_detail["rule"],
            "mutual_acceptability_reached_requires_explicit_response",
        )
        self.assertEqual(result.stop_detail["prior_decision_id"], "D-0002")
        self.assertTrue(result.stop_detail["attempted_not_appended"])
        self.assertEqual(provider.snapshot().decision_calls, 3)
        self.assertEqual(
            [item["action"] for item in result.decisions],
            ["propose", "counterpropose"],
        )
        self.assertEqual(result.open_items[0]["kind"], "unresolved_topic")

    def test_explicit_acceptance_still_reaches_a_trial_arrangement(self) -> None:
        self.assertEqual(
            ProgressGuard(self.event.states).required_actions(
                [{"action": "propose", "terms": self.replay[1].terms.to_dict()}]
            ),
            ("accept_trial", "defer", "refuse", "hold_boundary", "exit"),
        )
        acceptance = _answer(
            self.event,
            actor_id="synthetic-linqiao",
            action="accept_trial",
            reply_to="D-0002",
            reason_code="ACCEPT_MUTUALLY_ACCEPTABLE_SLOT",
        )
        provider = _ReplayProvider([*self.replay[:2], acceptance])
        result = run_negotiation(
            scenario=self.event.scenario,
            states=self.event.states,
            provider=provider,
            limits=DecisionLimits(max_rounds=6, max_decisions=8),
        )
        self.assertEqual(result.stop_reason, "converged")
        self.assertEqual(result.decision_count, 3)
        self.assertEqual(len(result.rule_drafts), 1)
        self.assertEqual(
            result.rule_drafts[0]["terms"],
            self.replay[1].terms.to_dict(),
        )

    def test_life_timeline_records_result_without_pretending_acceptance(self) -> None:
        case = replace(self.case, events=(self.event,))
        provider = _ReplayProvider(self.replay)
        outcome = run_bounded_life_simulation(
            case,
            provider=provider,
            max_decisions=8,
        )
        report = outcome.to_public_dict()
        self.assertEqual(report["counts"]["decisions"], 2)
        self.assertEqual(report["counts"]["arrangements"], 0)
        self.assertEqual(report["counts"]["no_progress_stops"], 1)
        self.assertEqual(report["open_items"][0]["kind"], "unresolved_topic")
        stop = [
            item for item in report["timeline"]
            if item["kind"] == "negotiation_stopped_no_progress"
        ]
        self.assertEqual(len(stop), 1)
        self.assertIn("不代替任何人接受", stop[0]["text"])
        self.assertNotIn(
            "双方已经同意",
            "".join(item["text"] for item in report["timeline"]),
        )

    def test_threshold_is_per_event_and_later_life_events_continue(self) -> None:
        provider = _HybridProvider(self.replay)
        outcome = run_bounded_life_simulation(
            self.case,
            provider=provider,
            max_decisions=8,
        )
        report = outcome.to_public_dict()
        self.assertEqual(report["counts"]["no_progress_stops"], 1)
        self.assertGreater(report["counts"]["events_negotiated"], 1)
        self.assertGreater(report["counts"]["decisions"], 2)
        stop_index = next(
            index for index, item in enumerate(report["timeline"])
            if item["kind"] == "negotiation_stopped_no_progress"
        )
        later_decisions = [
            item for item in report["timeline"][stop_index + 1:]
            if item["kind"] == "public_decision"
        ]
        self.assertTrue(later_decisions)

    def test_semantic_repeat_ignores_explanatory_fields(self) -> None:
        draft = _draft(
            self.event,
            actor_id="synthetic-wenzhou",
            action="counterpropose",
            start=21 * 60 + 40,
            end=22 * 60 + 20,
            reply_to="D-0003",
            reason_code="COUNTERPROPOSE_KEEP_EARLIER_QUIET_SLOT",
        )
        terms = draft.terms.to_dict()
        history = [
            {
                "decision_id": "D-0001",
                "action": "propose",
                "topic": draft.topic,
                "terms": self.replay[0].terms.to_dict(),
            },
            {
                "decision_id": "D-0004",
                "action": "counterpropose",
                "topic": draft.topic,
                "terms": terms,
            },
        ]
        states = {
            "a": replace(
                self.event.states["synthetic-linqiao"],
                acceptable_start_minute=21 * 60,
                acceptable_end_minute=21 * 60 + 30,
            ),
            "b": replace(
                self.event.states["synthetic-wenzhou"],
                acceptable_start_minute=22 * 60 + 30,
                acceptable_end_minute=23 * 60,
            ),
        }
        finding = ProgressGuard(states).evaluate(history, draft)
        self.assertIsNotNone(finding)
        self.assertEqual(finding["rule"], "substantive_terms_repeated")
        self.assertEqual(finding["prior_decision_id"], "D-0004")

    def test_three_unproductive_revisions_are_not_allowed_forever(self) -> None:
        lin = self.event.states["synthetic-linqiao"]
        wen = self.event.states["synthetic-wenzhou"]
        states = {
            lin.actor_id: replace(
                lin,
                acceptable_start_minute=21 * 60,
                acceptable_end_minute=21 * 60 + 40,
            ),
            wen.actor_id: replace(
                wen,
                acceptable_start_minute=22 * 60 + 20,
                acceptable_end_minute=23 * 60,
            ),
        }
        draft = self.replay[2]
        history = [
            {
                "decision_id": "D-0001",
                "action": "propose",
                "topic": draft.topic,
                "terms": self.replay[0].terms.to_dict(),
            },
            {
                "decision_id": "D-0002",
                "action": "counterpropose",
                "topic": draft.topic,
                "terms": self.replay[1].terms.to_dict(),
            },
            {
                "decision_id": "D-0003",
                "action": "counterpropose",
                "topic": draft.topic,
                "terms": replace(
                    draft.terms,
                    start_minute=21 * 60 + 35,
                    end_minute=22 * 60 + 15,
                ).to_dict(),
            },
        ]
        finding = ProgressGuard(states).evaluate(history, draft)
        self.assertIsNotNone(finding)
        self.assertEqual(finding["rule"], "counterproposal_limit_reached")
        self.assertEqual(finding["limit"], 2)

    def test_questions_are_bounded_and_repetition_is_not_progress(self) -> None:
        first = _answer(
            self.event,
            actor_id="synthetic-wenzhou",
            action="ask",
            reply_to="D-0001",
            reason_code="ASK_AVAILABLE_RANGE",
            question="你能够接受的最早开始时间是什么？",
        )
        guard = ProgressGuard(self.event.states)
        self.assertIsNone(guard.evaluate([], first))
        repeated = _answer(
            self.event,
            actor_id="synthetic-wenzhou",
            action="ask",
            reply_to="D-0001",
            reason_code="ASK_AVAILABLE_RANGE_AGAIN",
            question="你能够接受的最早开始时间是什么？",
        )
        history = [{
            "decision_id": "D-0001",
            "actor_id": first.actor_id,
            "action": "ask",
            "topic": first.topic,
            "question": first.question,
        }]
        finding = guard.evaluate(history, repeated)
        self.assertEqual(finding["rule"], "actor_question_limit_reached")
        other_actor_same_question = _answer(
            self.event,
            actor_id="synthetic-linqiao",
            action="ask",
            reply_to="D-0001",
            reason_code="ASK_AVAILABLE_RANGE",
            question="你能够接受的最早开始时间是什么？",
        )
        finding = guard.evaluate(history, other_actor_same_question)
        self.assertEqual(finding["rule"], "question_repeated")
        different = replace(
            other_actor_same_question,
            question="你最晚几点需要开始阅读？",
            reason_code="ASK_LATEST_READING_TIME",
        )
        self.assertIsNone(guard.evaluate(history, different))
        second_history = history + [{
            "decision_id": "D-0003",
            "actor_id": other_actor_same_question.actor_id,
            "action": "ask",
            "topic": other_actor_same_question.topic,
            "question": different.question,
        }]
        third_actor = replace(
            first,
            question="是否还有别的可行办法？",
            reason_code="ASK_OTHER_OPTIONS",
        )
        finding = guard.evaluate(second_history, third_actor)
        self.assertEqual(finding["rule"], "question_limit_reached")

    def test_repeating_the_same_boundary_is_not_new_progress(self) -> None:
        boundary = BoundaryClaim(
            code="NO_REALITY_COMMITMENT",
            kind="reality_decision",
            blocked_effect="quiet_audio_in_simulation",
            text="这只能用于本次模拟，不能替我作现实承诺。",
        )
        first = _answer(
            self.event,
            actor_id="synthetic-wenzhou",
            action="hold_boundary",
            reply_to="D-0001",
            reason_code="HOLD_REALITY_BOUNDARY",
            boundary=boundary,
        )
        repeated = _answer(
            self.event,
            actor_id="synthetic-wenzhou",
            action="hold_boundary",
            reply_to="D-0002",
            reason_code="HOLD_REALITY_BOUNDARY_AGAIN",
            boundary=replace(boundary, text="这只能用于本次模拟，不能替我作现实承诺。"),
        )
        history = [{
            "decision_id": "D-0001",
            "actor_id": first.actor_id,
            "action": "hold_boundary",
            "topic": first.topic,
            "boundary": first.boundary.to_dict(),
        }]
        finding = ProgressGuard(self.event.states).evaluate(history, repeated)
        self.assertEqual(finding["rule"], "boundary_already_stated")


if __name__ == "__main__":
    unittest.main()
