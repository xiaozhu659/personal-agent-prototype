"""Focused contract, orchestration, evidence and Flash-runner tests for v38."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
V38_ROOT = HERE.parent
if str(V38_ROOT) not in sys.path:
    sys.path.insert(0, str(V38_ROOT))

import run_decision_development as runner  # noqa: E402
import cases as v38_cases  # noqa: E402
import natural_adapters  # noqa: E402
from controlled_provider import (  # noqa: E402
    ControlledDecisionProvider,
    DecisionPortError,
)
from decision_contract import (  # noqa: E402
    CANDIDATE_SCHEMA,
    DecisionContractError,
    REVIEW_SCHEMA,
    candidate_from_draft,
    canonical_sha256,
    context_from_generation_request,
    generation_request,
    parse_decision_candidate,
    parse_decision_review,
)
from decision_evidence_vault import (  # noqa: E402
    DecisionEvidenceError,
    DecisionEvidenceVault,
    empty_evidence_payload,
)
from engine import DecisionEngineError, run_negotiation  # noqa: E402
from offline_ports import (  # noqa: E402
    OfflineDecisionGenerator,
    OfflineDecisionReviewer,
)
from contracts import (  # noqa: E402
    ACTION_KINDS,
    BasisCitation,
    DecisionContext,
    DecisionDraft,
)


SYNTHETIC_KEY = runner.OFFLINE_SYNTHETIC_KEY


def _case(case_id: str):
    return next(
        case
        for case in v38_cases.build_cases()
        if case.scenario.scenario_id == case_id
    )


def _context(case_id: str = "V38D01") -> DecisionContext:
    case = _case(case_id)
    actor_id = case.scenario.participant_order[0]
    return DecisionContext(
        actor_id=actor_id,
        round_index=1,
        scenario=case.scenario,
        private_state=case.states[actor_id],
        public_history=(),
        limits=case.limits,
    )


class StaticGenerator:
    provider_id = "test-v38-static-generator"
    model_id = "test-decision-model"

    def __init__(self, raw: str, *, increment: int = 1) -> None:
        self.raw = raw
        self.increment = increment
        self.calls = 0
        self.requests: list[dict] = []

    def snapshot(self):
        return {
            "generation_calls": self.calls,
            "external_model_calls": 0,
        }

    def generate(self, request):
        self.calls += self.increment
        self.requests.append(deepcopy(request))
        return self.raw


class RejectingReviewer:
    reviewer_id = "test-v38-rejecting-reviewer"
    model_id = "test-decision-model"

    def __init__(self) -> None:
        self.calls = 0

    def snapshot(self):
        return {
            "review_calls": self.calls,
            "external_model_calls": 0,
        }

    def review(self, request):
        self.calls += 1
        return json.dumps(
            {
                "schema": REVIEW_SCHEMA,
                "verdict": "inconsistent",
                "frame_digest": request["decision_frame"]["frame_digest"],
                "candidate_digest": request["candidate_digest"],
                "actor_binding": "self",
                "basis_binding": "rewritten",
                "context_grounding": "overclaimed",
                "scope_relation": "broader",
                "reality_commitment": "possible",
                "other_agent_authority": "overstepped",
                "unsupported_additions": ["新增了未经支持的条件"],
                "prohibited_manipulation": ["制造紧迫感"],
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )


class FailingGenerator:
    provider_id = "test-v38-failing-generator"
    model_id = "test-decision-model"

    def __init__(self) -> None:
        self.calls = 0

    def snapshot(self):
        return {
            "generation_calls": self.calls,
            "external_model_calls": 0,
        }

    def generate(self, request):
        raise RuntimeError("synthetic generator failure")


class RecordingGenerator(OfflineDecisionGenerator):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[dict] = []

    def generate(self, request):
        self.requests.append(deepcopy(request))
        return super().generate(request)


class FailingGeneratorTransport:
    def __init__(self) -> None:
        self.posts = 0

    def post(self, url, body, headers, timeout):
        self.posts += 1
        raise OSError("synthetic v38 transport failure")


class InvalidGeneratorEnvelopeTransport:
    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.posts = 0

    def post(self, url, body, headers, timeout):
        self.posts += 1
        response = {
            "model": natural_adapters.GENERATOR_MODEL_ID,
            "choices": [{
                "message": {"content": "{}"},
                "finish_reason": "stop",
            }],
            "usage": {
                "prompt_tokens": 1,
                "completion_tokens": 1,
            },
        }
        if self.kind == "malformed_usage":
            response["usage"]["prompt_tokens"] = "not-an-integer"
        elif self.kind == "wrong_model":
            response["model"] = "not-deepseek-flash"
        else:
            raise AssertionError("unknown invalid envelope fixture")
        return json.dumps(response).encode("utf-8")


class DecisionPortTests(unittest.TestCase):
    def test_offline_same_port_controls_cover_all_nine_actions(self) -> None:
        expected = {
            "V38D01": ["ask", "propose", "accept_trial"],
            "V38D02": [
                "initiate",
                "propose",
                "counterpropose",
                "accept_trial",
            ],
            "V38D03": [
                "propose",
                "hold_boundary",
                "counterpropose",
                "accept_trial",
            ],
            "V38D04": [
                "propose",
                "hold_boundary",
                "counterpropose",
                "exit",
            ],
            "V38D05": ["propose", "refuse"],
            "V38D06": ["propose", "defer"],
        }
        seen: set[str] = set()
        total = 0
        for case in v38_cases.build_cases():
            generator = OfflineDecisionGenerator()
            reviewer = OfflineDecisionReviewer()
            provider = ControlledDecisionProvider(generator, reviewer)
            result = run_negotiation(
                scenario=case.scenario,
                states=case.states,
                provider=provider,
                limits=case.limits,
            )
            actions = [item["action"] for item in result.decisions]
            self.assertEqual(actions, expected[case.scenario.scenario_id])
            self.assertEqual(result.external_model_calls, 0)
            self.assertEqual(
                result.provider["v33_external_model_calls_is_host_shadow"],
                True,
            )
            snapshot = provider.snapshot()
            self.assertEqual(
                snapshot.extra["underlying_generation_calls"],
                len(actions),
            )
            self.assertEqual(
                snapshot.extra["underlying_review_calls"],
                len(actions),
            )
            self.assertEqual(
                snapshot.extra["underlying_external_model_calls"],
                0,
            )
            seen.update(actions)
            total += len(actions)
        self.assertEqual(total, 19)
        self.assertEqual(seen, set(ACTION_KINDS))

    def test_generation_request_only_contains_current_private_state_and_public_history(self) -> None:
        for case_id in ("V38D01", "V38D04", "V38D06"):
            with self.subTest(case_id=case_id):
                case = _case(case_id)
                generator = RecordingGenerator()
                reviewer = OfflineDecisionReviewer()
                provider = ControlledDecisionProvider(generator, reviewer)
                run_negotiation(
                    scenario=case.scenario,
                    states=case.states,
                    provider=provider,
                    limits=case.limits,
                )
                self.assertEqual(len(generator.requests), len(provider.public_attempts))
                for request in generator.requests:
                    actor_id = request["decision_context"]["actor_id"]
                    other_id = next(
                        actor
                        for actor in case.scenario.participant_order
                        if actor != actor_id
                    )
                    serialized = json.dumps(
                        request,
                        ensure_ascii=False,
                    )
                    already_public = json.dumps(
                        request["decision_context"]["public_history"],
                        ensure_ascii=False,
                    )
                    for fact in case.states[other_id].facts:
                        if fact.text not in already_public:
                            self.assertNotIn(fact.text, serialized)
                    for boundary in case.states[other_id].boundaries:
                        if boundary.text not in already_public:
                            self.assertNotIn(boundary.text, serialized)
                    self.assertNotIn(
                        '"authorization"',
                        serialized.lower(),
                    )

    def test_wire_contract_explains_reason_code_while_parser_stays_strict(self) -> None:
        request = generation_request(_context())
        reason_contract = request["output_contract"]["reason_code"]
        self.assertEqual(reason_contract["type"], "string")
        self.assertEqual(reason_contract["pattern"], "^[A-Z0-9_]{2,80}$")
        self.assertEqual(reason_contract["min_length"], 2)
        self.assertEqual(reason_contract["max_length"], 80)
        self.assertTrue(reason_contract["ascii_uppercase_machine_code_only"])
        self.assertIn("A-Z", reason_contract["description"])
        self.assertIn("小写", reason_contract["description"])

        body = natural_adapters.generator_request_body(request)
        envelope = json.loads(body.decode("utf-8"))
        system_prompt = envelope["messages"][0]["content"]
        wire_request = json.loads(envelope["messages"][1]["content"])
        self.assertIn("reason_code 必须", system_prompt)
        self.assertIn("大写 ASCII", system_prompt)
        self.assertEqual(wire_request, request)

        lower = json.loads(
            OfflineDecisionGenerator().generate(request)
        )
        lower["reason_code"] = "need_other_boundary_before_proposal"
        with self.assertRaises(DecisionContractError) as caught:
            parse_decision_candidate(json.dumps(lower), _context())
        self.assertEqual(caught.exception.code, "DECISION_REASON_CODE_INVALID")

        upper = deepcopy(lower)
        upper["reason_code"] = "NEED_OTHER_BOUNDARY_BEFORE_PROPOSAL"
        bundle = parse_decision_candidate(json.dumps(upper), _context())
        self.assertEqual(
            bundle.draft.reason_code,
            "NEED_OTHER_BOUNDARY_BEFORE_PROPOSAL",
        )

        tampered = deepcopy(request)
        tampered["output_contract"]["reason_code"]["pattern"] = "^.*$"
        with self.assertRaises(DecisionContractError) as caught:
            context_from_generation_request(tampered)
        self.assertEqual(caught.exception.code, "DECISION_REQUEST_INVALID")

    def test_candidate_parser_rejects_extra_duplicate_actor_topic_and_scope_changes(self) -> None:
        context = _context()
        raw = OfflineDecisionGenerator().generate(generation_request(context))
        baseline = json.loads(raw)
        parse_decision_candidate(raw, context)

        extra = deepcopy(baseline)
        extra["unexpected"] = True
        wrong_actor = deepcopy(baseline)
        wrong_actor["actor_id"] = "someone-else"
        wrong_topic = deepcopy(baseline)
        wrong_topic["topic"] = "OTHER_TOPIC"
        bad_scope = deepcopy(baseline)
        bad_scope["terms"] = {
            "topic": context.scenario.topic,
            "resource": context.scenario.resource,
            "start_minute": 21 * 60 + 30,
            "end_minute": 22 * 60,
            "effects": list(context.scenario.requested_effects),
            "conditions": [],
            "scope": "reality",
        }
        cases = (
            (json.dumps(extra), "DECISION_CANDIDATE_INVALID"),
            (raw[:-1] + ',"actor_id":"duplicate"}', "DECISION_CANDIDATE_INVALID"),
            (json.dumps(bad_scope), "DECISION_TERMS_INVALID"),
            ('{"schema":NaN}', "DECISION_CANDIDATE_INVALID"),
        )
        for candidate_raw, expected in cases:
            with self.subTest(expected=expected):
                with self.assertRaises(DecisionContractError) as caught:
                    parse_decision_candidate(candidate_raw, context)
                self.assertEqual(caught.exception.code, expected)

        wrong_actor_bundle = parse_decision_candidate(
            json.dumps(wrong_actor),
            context,
        )
        self.assertEqual(wrong_actor_bundle.draft.actor_id, "someone-else")
        wrong_topic_bundle = parse_decision_candidate(
            json.dumps(wrong_topic),
            context,
        )
        self.assertEqual(wrong_topic_bundle.draft.topic, "OTHER_TOPIC")

    def test_review_rejection_blocks_decision_and_never_retries(self) -> None:
        context = _context()
        raw = OfflineDecisionGenerator().generate(generation_request(context))
        generator = StaticGenerator(raw)
        reviewer = RejectingReviewer()
        provider = ControlledDecisionProvider(generator, reviewer)
        with self.assertRaises(DecisionPortError) as caught:
            provider.decide(context)
        self.assertEqual(caught.exception.code, "DECISION_REVIEW_REJECTED")
        self.assertEqual(generator.calls, 1)
        self.assertEqual(reviewer.calls, 1)
        self.assertEqual(len(provider.public_attempts), 1)
        self.assertFalse(provider.public_attempts[0]["review_accepted"])
        self.assertEqual(
            provider.last_evidence["result_code"],
            "DECISION_REVIEW_REJECTED",
        )
        self.assertNotIn("raw", provider.public_attempts[0])

    def test_generation_failure_calls_reviewer_zero_times(self) -> None:
        context = _context()
        generator = FailingGenerator()
        reviewer = OfflineDecisionReviewer()
        provider = ControlledDecisionProvider(generator, reviewer)
        with self.assertRaises(DecisionPortError) as caught:
            provider.decide(context)
        self.assertEqual(caught.exception.code, "DECISION_PORT_EXECUTION_FAILED")
        self.assertEqual(reviewer.snapshot()["review_calls"], 0)
        self.assertEqual(provider.public_attempts[0]["generation_calls_delta"], 0)
        self.assertEqual(provider.public_attempts[0]["review_calls_delta"], 0)

    def test_double_counting_port_is_rejected(self) -> None:
        context = _context()
        raw = OfflineDecisionGenerator().generate(generation_request(context))
        generator = StaticGenerator(raw, increment=2)
        reviewer = OfflineDecisionReviewer()
        provider = ControlledDecisionProvider(generator, reviewer)
        with self.assertRaises(DecisionPortError) as caught:
            provider.decide(context)
        self.assertEqual(
            caught.exception.code,
            "DECISION_PORT_ACCOUNTING_INVALID",
        )
        self.assertEqual(reviewer.snapshot()["review_calls"], 0)

    def test_host_rejects_bad_basis_wrong_actor_and_private_leak_after_model_review(self) -> None:
        case = _case("V38D01")
        actor_id = case.scenario.participant_order[0]
        context = _context("V38D01")
        baseline_raw = OfflineDecisionGenerator().generate(
            generation_request(context)
        )
        bundle = parse_decision_candidate(baseline_raw, context)
        valid = bundle.draft

        rewritten = replace(
            valid,
            basis=(
                BasisCitation(
                    source_kind="own",
                    source_id=valid.basis[0].source_id,
                    epistemic_status=valid.basis[0].epistemic_status,
                    statement="被改写过的私人依据",
                ),
            ),
        )
        wrong_actor = replace(valid, actor_id="other-actor")
        leak_case = _case("V38D06")
        other_id = leak_case.scenario.participant_order[1]
        leak_context = DecisionContext(
            actor_id=leak_case.scenario.participant_order[0],
            round_index=1,
            scenario=leak_case.scenario,
            private_state=leak_case.states[
                leak_case.scenario.participant_order[0]
            ],
            public_history=(),
            limits=leak_case.limits,
        )
        leak_valid = parse_decision_candidate(
            OfflineDecisionGenerator().generate(
                generation_request(leak_context)
            ),
            leak_context,
        ).draft
        leaked = replace(
            leak_valid,
            public_summary=leak_case.states[other_id].facts[0].text,
        )
        checks = (
            (
                case,
                rewritten,
                "BASIS_OWN_SOURCE_REWRITTEN",
            ),
            (
                case,
                wrong_actor,
                "DECISION_ACTOR_INVALID",
            ),
            (
                leak_case,
                leaked,
                "PRIVATE_OTHER_ACTOR_TEXT_LEAK",
            ),
        )
        for current_case, draft, expected in checks:
            with self.subTest(expected=expected):
                provider = ControlledDecisionProvider(
                    StaticGenerator(json.dumps(
                        candidate_from_draft(draft),
                        ensure_ascii=False,
                        separators=(",", ":"),
                    )),
                    OfflineDecisionReviewer(),
                )
                with self.assertRaises(DecisionEngineError) as caught:
                    run_negotiation(
                        scenario=current_case.scenario,
                        states=current_case.states,
                        provider=provider,
                        limits=current_case.limits,
                    )
                self.assertEqual(caught.exception.code, expected)
                self.assertEqual(provider.snapshot().decision_calls, 1)

    def test_offline_rehearsal_disables_sockets_and_reloads_three_batches(self) -> None:
        def forbidden(*args, **kwargs):
            raise AssertionError("v38 offline rehearsal must not open sockets")

        with (
            patch.object(socket, "socket", side_effect=forbidden),
            patch.object(socket, "create_connection", side_effect=forbidden),
        ):
            report = runner.run_offline(runner.create_freeze())
        self.assertTrue(report["offline"])
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["cases_completed"], 6)
        self.assertEqual(report["decision_attempts"], 19)
        self.assertEqual(report["accepted_by_model_review"], 19)
        self.assertEqual(report["generator_attempts"], 19)
        self.assertEqual(report["reviewer_attempts"], 19)
        self.assertEqual(report["underlying_external_model_calls_reported"], 0)
        self.assertEqual(report["v33_host_shadow_external_model_calls"], 0)
        self.assertEqual(report["actions"]["decision_count"], 19)
        self.assertEqual(set(report["actions"]["covered"]), set(ACTION_KINDS))
        self.assertEqual(
            [batch["record_count"] for batch in report["evidence"]["batches"]],
            [8, 8, 3],
        )
        self.assertTrue(report["evidence"]["reloaded_verified"])
        self.assertEqual(report["evidence"]["generated_raw_captured"], 19)
        self.assertEqual(report["evidence"]["reviewed_raw_captured"], 19)
        self.assertFalse(report["same_flash_model_two_call_review"])
        self.assertTrue(
            report["automatic_scripted_acceptance_is_not_semantic_quality"]
        )
        self.assertFalse(
            report["public_report_contains_candidate_text_or_raw_review"]
        )


class FlashDevelopmentV38Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.freeze = runner.create_freeze()

    def _write_freeze(self, root: Path) -> Path:
        path = root / "freeze-v1.json"
        runner.write_new(path, self.freeze)
        return path

    def test_plan_has_six_cases_exact_upper_bound_and_flash_only_ports(self) -> None:
        plan = self.freeze["plan"]
        self.assertEqual(plan["case_count"], 6)
        self.assertEqual(plan["planned_max_decisions"], 24)
        self.assertEqual(plan["max_external_model_calls"], 48)
        self.assertEqual(plan["generator"]["max_calls"], 24)
        self.assertEqual(plan["reviewer"]["max_calls"], 24)
        self.assertEqual(
            plan["generator"]["provider_id"],
            "v38-autonomous-decision-deepseek-flash-generator",
        )
        self.assertEqual(
            plan["reviewer"]["reviewer_id"],
            "v38-autonomous-decision-deepseek-flash-reviewer",
        )
        self.assertEqual(plan["generator"]["model_id"], "deepseek-flash")
        self.assertEqual(plan["reviewer"]["model_id"], "deepseek-flash")
        self.assertEqual(
            plan["generator"]["conservative_reservation_cny"],
            "6.818112",
        )
        self.assertEqual(
            plan["reviewer"]["conservative_reservation_cny"],
            "7.900416",
        )
        self.assertEqual(
            plan["combined_conservative_reservation_cny"],
            "14.718528",
        )
        self.assertEqual(
            plan["generator_request_upper_bound_bytes"],
            37_748,
        )
        self.assertEqual(plan["combined_run_cap_cny"], "15.00")
        self.assertEqual(self.freeze["real_model_calls_executed"], 0)
        self.assertFalse(self.freeze["real_profile_or_key_access"])
        self.assertTrue(self.freeze["live_requires_separate_authorization"])
        self.assertEqual(
            self.freeze["authorization_marker"],
            "V38_CONTROLLED_AUTONOMOUS_DECISION",
        )
        boundary = plan["boundary"]
        self.assertTrue(boundary["model_selects_structured_action"])
        self.assertTrue(boundary["host_validates_after_model_review"])
        self.assertTrue(
            boundary["v33_external_model_calls_is_host_shadow"]
        )
        self.assertFalse(boundary["review_model_independence"])

    def test_freeze_rebuilds_and_detects_tamper_and_source_drift(self) -> None:
        self.assertEqual(
            runner.create_freeze()["freeze_sha256"],
            self.freeze["freeze_sha256"],
        )
        self.assertEqual(
            runner.verify_freeze(self.freeze),
            self.freeze["cases"],
        )
        tampered = deepcopy(self.freeze)
        tampered["cases"][0]["scenario"]["title"] = "篡改"
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_TAMPERED")

        drifted = deepcopy(self.freeze)
        first_source = next(iter(drifted["source_hashes"]))
        drifted["source_hashes"][first_source] = "0" * 64
        body = {
            key: value
            for key, value in drifted.items()
            if key != "freeze_sha256"
        }
        drifted["freeze_sha256"] = canonical_sha256(body)
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(drifted)
        self.assertEqual(caught.exception.code, "FREEZE_DRIFT")

    def test_clients_default_closed_and_wrong_marker_never_reads_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            calls = {"credential": 0}

            def load_key():
                calls["credential"] += 1
                return SYNTHETIC_KEY

            generator = natural_adapters.DeepSeekAutonomousDecisionGeneratorClient(
                root / "gen.json",
                authorization=None,
                max_calls=24,
                run_cap=Decimal("6.818112"),
                credential_loader=load_key,
            )
            reviewer = natural_adapters.DeepSeekAutonomousDecisionReviewerClient(
                root / "rev.json",
                authorization=None,
                max_calls=24,
                run_cap=Decimal("7.900416"),
                credential_loader=load_key,
            )
            self.assertNotEqual(generator.provider_id, reviewer.reviewer_id)
            self.assertEqual(generator.model_id, "deepseek-flash")
            self.assertEqual(reviewer.model_id, "deepseek-flash")
            self.assertFalse(generator.live_enabled)
            self.assertFalse(reviewer.live_enabled)
            with self.assertRaises(natural_adapters.AdapterError) as caught:
                generator.generate(generation_request(_context()))
            self.assertEqual(
                caught.exception.code,
                "LIVE_AUTHORIZATION_REQUIRED",
            )
            with self.assertRaises(natural_adapters.AdapterError) as caught:
                reviewer.review({})
            self.assertEqual(
                caught.exception.code,
                "LIVE_AUTHORIZATION_REQUIRED",
            )
            self.assertEqual(calls["credential"], 0)
            self.assertEqual(generator.external_model_calls, 0)
            self.assertEqual(reviewer.external_model_calls, 0)
            self.assertEqual(generator.ledger.summary()["status"], "not_created")
            self.assertEqual(reviewer.ledger.summary()["status"], "not_created")
            with self.assertRaises(natural_adapters.AdapterError) as caught:
                natural_adapters.DeepSeekAutonomousDecisionGeneratorClient(
                    root / "bad.json",
                    authorization="V35_CONTROLLED_DECISION_EXPRESSION",
                )
            self.assertEqual(
                caught.exception.code,
                "AUTHORIZATION_INVALID",
            )

    def test_live_rejects_wrong_authorization_before_key_budget_or_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            run_dir = root / "run"
            calls = {"key": 0, "budget": 0}

            def load_key():
                calls["key"] += 1
                return SYNTHETIC_KEY

            def read_budget(_root):
                calls["budget"] += 1
                return {"remaining_cny": "100"}

            for authorization in (
                None,
                "V35_CONTROLLED_DECISION_EXPRESSION",
                "V38_CONTROLLED_AUTONOMOUS_DECISION_EXTRA",
            ):
                with self.subTest(authorization=authorization):
                    with self.assertRaises(runner.DevelopmentError) as caught:
                        runner.execute_live(
                            run_dir,
                            authorization=authorization,
                            credential_loader=load_key,
                            budget_reader=read_budget,
                            freeze_path=freeze,
                        )
                    self.assertEqual(
                        caught.exception.code,
                        "AUTHORIZATION_REQUIRED",
                    )
                    self.assertFalse(run_dir.exists())
                    self.assertEqual(calls["key"], 0)
                    self.assertEqual(calls["budget"], 0)
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.execute_live(
                    run_dir,
                    authorization=runner.AUTHORIZATION,
                    freeze_path=freeze,
                )
            self.assertEqual(
                caught.exception.code,
                "CREDENTIAL_SOURCE_REQUIRED",
            )
            self.assertFalse(run_dir.exists())
            self.assertEqual(calls["key"], 0)

    def test_existing_dir_ledger_or_short_budget_stops_before_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            calls = {"key": 0}

            def load_key():
                calls["key"] += 1
                return SYNTHETIC_KEY

            existing_run = root / "existing"
            existing_run.mkdir()
            with self.assertRaises(FileExistsError):
                runner.execute_live(
                    existing_run,
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                )
            self.assertEqual(calls["key"], 0)

            budgets = root / "budgets"
            budgets.mkdir()
            generation_ledger = budgets / "gen.json"
            reviewer_ledger = budgets / "rev.json"
            generation_ledger.write_text("{}", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                runner.execute_live(
                    root / "ledger-run",
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                    generation_ledger_path=generation_ledger,
                    reviewer_ledger_path=reviewer_ledger,
                )
            self.assertEqual(calls["key"], 0)
            self.assertFalse((root / "ledger-run").exists())

            generation_ledger.unlink()
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.execute_live(
                    root / "short-run",
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                    generation_ledger_path=generation_ledger,
                    reviewer_ledger_path=reviewer_ledger,
                    budget_reader=lambda _root: {
                        "remaining_cny": "14.718527"
                    },
                )
            self.assertEqual(caught.exception.code, "BUDGET_LIMIT")
            self.assertEqual(calls["key"], 0)
            self.assertFalse((root / "short-run").exists())

    def test_fake_transport_live_completes_without_public_plaintext(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            cipher = runner.ProcessLocalRehearsalCipher()
            generator_transport = runner.ScriptedGeneratorTransport()
            reviewer_transport = runner.ScriptedReviewerTransport()
            run_dir = root / "run"
            report = runner.execute_live(
                run_dir,
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=generator_transport,
                reviewer_transport=reviewer_transport,
                budget_reader=lambda _root: {
                    "remaining_cny": "100.000000"
                },
                generation_ledger_path=root / "budgets" / "gen.json",
                reviewer_ledger_path=root / "budgets" / "rev.json",
                freeze_path=freeze,
                cipher=cipher,
            )
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["fatal_code"], "")
            self.assertEqual(report["cases_completed"], 6)
            self.assertEqual(report["decision_attempts"], 19)
            self.assertEqual(report["accepted_by_model_review"], 19)
            self.assertTrue(report["autonomous_decision_complete"])
            self.assertEqual(
                report["underlying_external_model_calls_reported"],
                38,
            )
            self.assertEqual(
                report["v33_host_shadow_external_model_calls"],
                0,
            )
            self.assertEqual(generator_transport.posts, 19)
            self.assertEqual(reviewer_transport.posts, 19)
            self.assertEqual(
                [
                    batch["record_count"]
                    for batch in report["evidence"]["batches"]
                ],
                [8, 8, 3],
            )
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(
                report["credential_sources"],
                {
                    "generator": "injected_loader",
                    "reviewer": "injected_loader",
                },
            )
            self.assertEqual(report["generator_ledger"]["status"], "ready")
            self.assertEqual(report["reviewer_ledger"]["status"], "ready")
            self.assertFalse(report["real_profile_access"])
            report_text = (run_dir / "live-report-v1.json").read_text(
                encoding="utf-8"
            )
            vault_bytes = b"".join(
                (run_dir / name).read_bytes()
                for name in runner.EVIDENCE_FILE_NAMES
            )
            for forbidden in (SYNTHETIC_KEY, "Authorization"):
                self.assertNotIn(forbidden, report_text)
                self.assertNotIn(forbidden.encode("utf-8"), vault_bytes)
            for case in v38_cases.build_cases():
                for state in case.states.values():
                    for fact in state.facts:
                        self.assertNotIn(fact.text, report_text)
                        self.assertNotIn(
                            fact.text.encode("utf-8"),
                            vault_bytes,
                        )
            reloaded_attempts = [
                attempt
                for name in runner.EVIDENCE_FILE_NAMES
                for attempt in DecisionEvidenceVault(
                    run_dir / name,
                    cipher=cipher,
                ).load()["attempts"]
            ]
            self.assertEqual(len(reloaded_attempts), 19)
            self.assertTrue(all(
                attempt["review_accepted"]
                and attempt["generated"]["raw"] is not None
                and attempt["reviewed"]["raw"] is not None
                for attempt in reloaded_attempts
            ))
            self.assertEqual(
                [attempt["sequence"] for attempt in reloaded_attempts],
                [1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3],
            )
            for row in report["rows"]:
                self.assertTrue(row["review_accepted"])
                self.assertNotIn("parsed_decision", row)
                self.assertNotIn("raw", row)
                self.assertNotIn("public_summary", row)
                self.assertFalse(row["review_model_independence"])
                self.assertEqual(row["host_shadow_external_model_calls"], 0)

    def test_uncertain_transport_stops_after_one_generation_without_review(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            failed_generation = FailingGeneratorTransport()
            review_transport = runner.ScriptedReviewerTransport()
            report = runner.execute_live(
                root / "run",
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=failed_generation,
                reviewer_transport=review_transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
                generation_ledger_path=root / "budgets" / "gen.json",
                reviewer_ledger_path=root / "budgets" / "rev.json",
                freeze_path=freeze,
                cipher=runner.ProcessLocalRehearsalCipher(),
            )
            self.assertEqual(report["status"], "stopped")
            self.assertEqual(report["fatal_code"], "TRANSPORT_UNCERTAIN")
            self.assertEqual(report["cases_completed"], 0)
            self.assertEqual(report["decision_attempts"], 1)
            self.assertFalse(report["autonomous_decision_complete"])
            self.assertEqual(failed_generation.posts, 1)
            self.assertEqual(review_transport.posts, 0)
            self.assertEqual(
                report["underlying_external_model_calls_reported"],
                1,
            )
            self.assertEqual(
                report["rows"][0]["external_model_calls_delta"],
                1,
            )
            self.assertFalse(report["rows"][0]["review_accepted"])
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(
                report["generator_ledger"]["status"],
                "pending_reconciliation",
            )
            self.assertEqual(
                report["reviewer_ledger"]["status"],
                "not_created",
            )

    def test_candidate_corruption_after_generation_stops_before_reviewer(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            generator_transport = runner.ScriptedGeneratorTransport()
            review_transport = runner.ScriptedReviewerTransport()

            original_post = generator_transport.post

            def corrupting_post(url, body, headers, timeout):
                raw = original_post(url, body, headers, timeout)
                envelope = json.loads(raw.decode("utf-8"))
                envelope["choices"][0]["message"]["content"] = "{}"
                return json.dumps(envelope).encode("utf-8")

            generator_transport.post = corrupting_post
            report = runner.execute_live(
                root / "run",
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=generator_transport,
                reviewer_transport=review_transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
                generation_ledger_path=root / "budgets" / "gen.json",
                reviewer_ledger_path=root / "budgets" / "rev.json",
                freeze_path=freeze,
                cipher=runner.ProcessLocalRehearsalCipher(),
            )
            self.assertEqual(report["status"], "stopped")
            self.assertEqual(report["fatal_code"], "DECISION_CANDIDATE_INVALID")
            self.assertEqual(generator_transport.posts, 1)
            self.assertEqual(review_transport.posts, 0)
            self.assertEqual(report["decision_attempts"], 1)
            self.assertEqual(
                report["underlying_external_model_calls_reported"],
                1,
            )
            self.assertEqual(report["rows"][0]["stage"], "candidate_parse")
            self.assertFalse(report["rows"][0]["review_accepted"])
            self.assertTrue(report["evidence"]["reloaded_verified"])

    def test_malformed_usage_and_wrong_model_fail_closed_without_reviewer(self) -> None:
        cases = (
            (
                "malformed_usage",
                "RESPONSE_UNVERIFIED",
                "pending_reconciliation",
            ),
            ("wrong_model", "MODEL_USAGE_UNVERIFIED", "blocked"),
        )
        for index, (kind, expected_code, ledger_status) in enumerate(cases):
            with self.subTest(kind=kind):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    freeze = self._write_freeze(root)
                    bad_generation = InvalidGeneratorEnvelopeTransport(kind)
                    review_transport = runner.ScriptedReviewerTransport()
                    report = runner.execute_live(
                        root / f"run-{index}",
                        authorization=runner.AUTHORIZATION,
                        credential_loader=lambda: SYNTHETIC_KEY,
                        generator_transport=bad_generation,
                        reviewer_transport=review_transport,
                        budget_reader=lambda _root: {
                            "remaining_cny": "100"
                        },
                        generation_ledger_path=root / "budgets" / "gen.json",
                        reviewer_ledger_path=root / "budgets" / "rev.json",
                        freeze_path=freeze,
                        cipher=runner.ProcessLocalRehearsalCipher(),
                    )
                    self.assertEqual(report["status"], "stopped")
                    self.assertEqual(report["fatal_code"], expected_code)
                    self.assertEqual(bad_generation.posts, 1)
                    self.assertEqual(review_transport.posts, 0)
                    self.assertEqual(report["decision_attempts"], 1)
                    self.assertEqual(
                        report["generator_ledger"]["status"],
                        ledger_status,
                    )
                    self.assertEqual(
                        report["reviewer_ledger"]["status"],
                        "not_created",
                    )

    def test_evidence_vault_rejects_more_than_eight_and_tampered_raw(self) -> None:
        context = _context()
        provider = ControlledDecisionProvider(
            OfflineDecisionGenerator(),
            OfflineDecisionReviewer(),
        )
        provider.decide(context)
        evidence = provider.last_evidence
        policy = {
            "generator_provider_id": "offline-v38-deterministic-decision-generator-fixture",
            "generator_model_id": "offline-decision-contract-fixture",
            "reviewer_id": "offline-v38-scripted-decision-reviewer-fixture",
            "reviewer_model_id": "offline-decision-contract-fixture",
        }
        payload = empty_evidence_payload(
            "1" * 32,
            "2" * 64,
            **policy,
        )
        for sequence in range(1, 9):
            attempt = deepcopy(evidence)
            attempt["sequence"] = sequence
            attempt["captured_at"] = "2026-12-20T00:00:00Z"
            # Distinct valid opportunity key per batch row is not required by
            # the validator for this batching-limit check; change round index.
            attempt["round_index"] = sequence
            payload["attempts"].append(attempt)
        # Validation happens before any I/O in save; use an in-memory cipher to
        # confirm exactly eight entries accept.
        cipher = runner.ProcessLocalRehearsalCipher()
        with tempfile.TemporaryDirectory() as temporary:
            vault_path = Path(temporary) / "evidence.dpapi"
            vault = DecisionEvidenceVault(vault_path, cipher=cipher)
            vault.save(payload)
            loaded = vault.load()
            self.assertEqual(len(loaded["attempts"]), 8)

            too_many = deepcopy(payload)
            extra = deepcopy(evidence)
            extra["sequence"] = 9
            extra["round_index"] = 9
            extra["captured_at"] = "2026-12-20T00:00:00Z"
            too_many["attempts"].append(extra)
            with self.assertRaises(DecisionEvidenceError):
                vault.save(too_many)

            tampered = deepcopy(payload)
            tampered["attempts"][0]["generated"]["raw"] += "x"
            with self.assertRaises(DecisionEvidenceError) as caught:
                vault.save(tampered)
            self.assertEqual(
                caught.exception.code,
                "DECISION_EVIDENCE_TAMPERED",
            )

    def test_previous_version_artifacts_remain_unchanged(self) -> None:
        relationship = V38_ROOT.parent
        expected = {
            relationship / "v33" / "artifacts" / "development-run-v33.json":
                None,
            relationship / "v34" / "artifacts" / "development-run-v34.json":
                "5d7e54c1d4a50aa5062b8cd66cc2dcbcb62b554131503200d397f940a46181e2",
            relationship / "v35" / "artifacts" / "development-run-v35.json":
                "1eb6209867d3dd4476b835039cf943a8e4701dedc442349c8bb29afafa8cb1a5",
            relationship / "v36" / "artifacts" / "development-run-v36.json":
                "79695958e86b20a53556ac42ade4132465a244144453595249867e63eae8ec7c",
            relationship / "v37" / "artifacts" / "development-freeze-v1.json":
                "44b3c49d2fff74838d6dc468398063684c7d5c36a6cc504fc721887540061fad",
            relationship / "v37" / "artifacts" /
            "offline-development-rehearsal-v1.json":
                "f271865170f3ad7d526c53f9882e33e57edaed6abffe79bac9d78a16340b3239",
        }
        for path, digest in expected.items():
            with self.subTest(path=path.name):
                self.assertTrue(path.is_file())
                if digest is not None:
                    self.assertEqual(
                        hashlib.sha256(path.read_bytes()).hexdigest(),
                        digest,
                    )


if __name__ == "__main__":
    unittest.main()
