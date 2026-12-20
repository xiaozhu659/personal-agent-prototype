"""Acceptance for v49 guided, bounded real-decision preparation."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
V49 = HERE.parent
RELATIONSHIP = V49.parent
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
    BasisCitation,
    DecisionContext,
    DecisionDraft,
    DecisionLimits,
    DecisionProviderSnapshot,
    RuleTerms,
)
from decision_contract import generation_request  # noqa: E402
from life_cases import build_life_cases  # noqa: E402
from workbench_runtime import WorkbenchRuntime  # noqa: E402
from v49 import adapters_v49 as adapters  # noqa: E402
from v49 import run_v49  # noqa: E402
from v49.negotiation_guidance import (  # noqa: E402
    next_action_guidance,
)
from v49.progress_engine import run_negotiation  # noqa: E402


class TestCipher:
    def protect(self, plaintext: bytes, _entropy: bytes) -> bytes:
        return b"V49-TEST-" + bytes(value ^ 0x5A for value in plaintext)

    def unprotect(self, protected: bytes, _entropy: bytes) -> bytes:
        if not protected.startswith(b"V49-TEST-"):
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
    assert (RELATIONSHIP / "v49").is_dir()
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

    def test_actual_wire_body_contains_dynamic_guidance_and_unchanged_request(self) -> None:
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
            "offer_within_own_time_range_requires_response",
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
        visible = json.loads(system.splitlines()[-1])
        self.assertEqual(visible, guidance)
        self.assertIn(
            "不得继续 propose 或 counterpropose",
            system,
        )
        self.assertEqual(
            json.loads(envelope["messages"][1]["content"]),
            request,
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
            provider_id = "v49-adversarial-offline-provider"
            model_id = "scripted-ignores-v49-guidance"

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


class InjectedEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory(prefix="v49-client-path-")
        cls.root = Path(cls.temporary.name)
        cls.result = run_v49.run_injected_rehearsal(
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
        self.assertEqual(quality["automatic_quality_verdict"],
                         "not_assessed_human_review_required")
        public = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("sk-v49-injected", public)
        self.assertNotIn("Authorization", public)

    def test_v49_case_opens_and_replays_in_updated_workbench(self) -> None:
        runtime = WorkbenchRuntime(self.database)
        state = runtime.state()
        self.assertEqual(state["case_count"], 1)
        self.assertEqual(state["cases"][0]["case_id"], "V49LIVE-A")
        self.assertEqual(
            state["cases"][0]["provenance"]["kind"],
            "v49_injected_transport_rehearsal",
        )
        self.assertTrue(
            state["cases"][0]["provenance"]["negotiation_progress_guard"]
        )
        health = runtime.health()
        self.assertEqual(
            health["workbench_revision"],
            "v49-guided-negotiation-v1",
        )
        case = runtime.case("V49LIVE-A")
        self.assertEqual(case["schema"], "relationship-fitting-room-v49-live-case-v1")
        self.assertEqual(case["counts"]["dialogue_bubbles"], 7)
        replay = runtime.replay("V49LIVE-A")
        self.assertEqual(len(replay["replay"]["steps"]), 16)
        self.assertFalse(replay["executes_agents"])
        self.assertTrue(runtime.integrity()["ok"])
        self.assertEqual(
            runtime.integrity()["integrity"]["v49_archive"]["case_count"],
            1,
        )

    def test_freeze_is_default_closed_and_drift_evident(self) -> None:
        freeze = run_v49.build_freeze()
        self.assertTrue(run_v49.verify_freeze(freeze)["ok"])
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
        with self.assertRaises(run_v49.RunError) as caught:
            run_v49.verify_freeze(changed)
        self.assertEqual(caught.exception.code, "V49_FREEZE_DRIFT")


if __name__ == "__main__":
    unittest.main()
