"""Offline contract, strict-parser and fake-transport tests for v41."""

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
V41_ROOT = HERE.parent
if str(V41_ROOT) not in sys.path:
    sys.path.insert(0, str(V41_ROOT))

import cases as v41_cases  # noqa: E402
from contracts import (  # noqa: E402
    ACTION_KINDS,
    BasisCitation,
    BoundaryClaim,
    DecisionContext,
    DecisionDraft,
    RuleTerms,
)
from controlled_provider import ControlledDecisionProvider  # noqa: E402
import decision_contract  # noqa: E402
from decision_contract import (  # noqa: E402
    DecisionContractError,
    candidate_from_draft,
    generation_request,
    parse_decision_candidate,
)
from engine import (  # noqa: E402
    DecisionEngineError,
    run_negotiation,
    validate_decision,
)
import natural_adapters  # noqa: E402
from offline_ports import (  # noqa: E402
    OfflineDecisionGenerator,
    OfflineDecisionReviewer,
)
import run_decision_development as full_runner  # noqa: E402
import run_decision_smoke as runner  # noqa: E402


SYNTHETIC_KEY = "sk-v41-offline-fixture-00000001"
BASIS_KEYS = [
    "source_kind",
    "source_id",
    "epistemic_status",
    "statement",
]


def _context(
    case_id: str = "V41D01",
    *,
    history=(),
    actor_index: int = 0,
) -> DecisionContext:
    case = next(
        item
        for item in v41_cases.build_cases()
        if item.scenario.scenario_id == case_id
    )
    actor_id = case.scenario.participant_order[actor_index]
    return DecisionContext(
        actor_id=actor_id,
        round_index=1,
        scenario=case.scenario,
        private_state=case.states[actor_id],
        public_history=tuple(history),
        limits=case.limits,
    )


def _valid_candidate(context: DecisionContext) -> dict:
    request = generation_request(context)
    return json.loads(OfflineDecisionGenerator().generate(request))


def _case(context: DecisionContext):
    return next(
        item
        for item in v41_cases.build_cases()
        if item.scenario.scenario_id == context.scenario.scenario_id
    )


def _terms(context: DecisionContext, *, start_shift: int = 0) -> RuleTerms:
    scenario = context.scenario
    start = scenario.start_window_minute + start_shift
    end = min(scenario.end_window_minute, start + 30)
    return RuleTerms(
        topic=scenario.topic,
        resource=scenario.resource,
        start_minute=start,
        end_minute=end,
        effects=(scenario.requested_effects[0],),
        conditions=("仅限本次模拟讨论。",),
        scope="simulation_only",
    )


def _action_draft(
    context: DecisionContext,
    action: str,
) -> tuple[DecisionDraft, tuple[dict, ...]]:
    scenario = context.scenario
    state = context.private_state
    fact = state.facts[0]
    other_actor = next(
        actor_id
        for actor_id in scenario.participant_order
        if actor_id != context.actor_id
    )
    history: tuple[dict, ...] = ()
    reply_to = None
    if action in {"counterpropose", "accept_trial", "hold_boundary"}:
        target = {
            "decision_id": "H-OTHER-0001",
            "actor_id": other_actor,
            "action": "propose",
            "terms": _terms(context, start_shift=1).to_dict(),
        }
        history = (target,)
        reply_to = target["decision_id"]
    terms = _terms(context) if action in {
        "propose",
        "counterpropose",
    } else None
    question = "本轮模拟中，你希望怎样安排这一事项？" if action == "ask" else None
    boundary = None
    if action in {"hold_boundary", "exit"}:
        private_boundary = next(
            (
                item
                for item in state.boundaries
                if item.effect in scenario.requested_effects
            ),
            None,
        )
        boundary = BoundaryClaim(
            code=(
                private_boundary.code
                if private_boundary is not None
                else "TEST_PUBLIC_BOUNDARY"
            ),
            kind=(
                private_boundary.kind
                if private_boundary is not None
                else "privacy"
            ),
            blocked_effect=scenario.requested_effects[0],
            text=(
                private_boundary.text
                if private_boundary is not None
                else "本轮模拟中不由 Agent 代为决定这一事项。"
            ),
        )
    draft = DecisionDraft(
        actor_id=context.actor_id,
        action=action,
        topic=scenario.topic,
        reply_to=reply_to,
        terms=terms,
        question=question,
        reason_code=action.upper(),
        boundary=boundary,
        trial_ready=action in {"propose", "counterpropose"},
        basis=(
            BasisCitation(
                source_kind="own",
                source_id=fact.fact_id,
                epistemic_status=fact.epistemic_status,
                statement=fact.text,
            ),
        ),
        public_summary=f"本轮模拟中的{action}行动。",
    )
    return draft, history


def _action_candidate(action: str) -> dict:
    base = _context("V41D04", actor_index=1)
    draft, _ = _action_draft(base, action)
    return candidate_from_draft(draft)


class LegacyBasisTransport:
    """A model-shaped response using the old descriptive source label."""

    def __init__(self) -> None:
        self.posts = 0

    def post(self, url, body, headers, timeout):
        self.posts += 1
        envelope = json.loads(body.decode("utf-8"))
        request = json.loads(envelope["messages"][1]["content"])
        candidate = json.loads(OfflineDecisionGenerator().generate(request))
        candidate["basis"][0]["source_kind"] = "own_private_fact"
        response = {
            "model": natural_adapters.GENERATOR_MODEL_ID,
            "choices": [{
                "message": {
                    "content": json.dumps(
                        candidate,
                        ensure_ascii=False,
                        separators=(",", ":"),
                    )
                },
                "finish_reason": "stop",
            }],
            "usage": {
                "prompt_tokens": 1,
                "completion_tokens": 1,
            },
        }
        return json.dumps(response).encode("utf-8")


class StaticGenerator:
    provider_id = "test-v41-static-generator"
    model_id = "test-decision-model"

    def __init__(self, raw: str) -> None:
        self.raw = raw
        self.calls = 0

    def snapshot(self):
        return {
            "generation_calls": self.calls,
            "external_model_calls": 0,
        }

    def generate(self, request):
        self.calls += 1
        return self.raw


class V41ContractAndSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.freeze = runner.create_freeze()

    def _write_freeze(self, root: Path) -> Path:
        path = root / "freeze-v1.json"
        full_runner.write_new(path, self.freeze)
        return path

    def test_plan_is_one_action_with_dynamic_v41_bounds(self) -> None:
        plan = self.freeze["plan"]
        self.assertNotEqual(full_runner.FREEZE_PATH, runner.FREEZE_PATH)
        self.assertNotEqual(full_runner.OFFLINE_PATH, runner.OFFLINE_PATH)
        self.assertEqual(self.freeze["authorization_marker"], runner.AUTHORIZATION)
        self.assertEqual(
            runner.AUTHORIZATION,
            "V41_MINIMAL_DECISION_SMOKE",
        )
        self.assertEqual(
            natural_adapters.AUTHORIZATION,
            "V41_CONTROLLED_AUTONOMOUS_DECISION",
        )
        self.assertEqual(plan["case_count"], 1)
        self.assertEqual(plan["case_id"], "V41D01")
        self.assertEqual(plan["planned_max_decisions"], 1)
        self.assertEqual(plan["planned_max_generator_calls"], 1)
        self.assertEqual(plan["planned_max_reviewer_calls"], 1)
        self.assertEqual(plan["max_external_model_calls"], 2)
        self.assertEqual(plan["generator_request_upper_bound_bytes"], 49_707)
        self.assertEqual(plan["reviewer_request_upper_bound_bytes"], 48_720)
        self.assertEqual(
            plan["generator"]["provider_id"],
            "v41-autonomous-decision-deepseek-flash-generator",
        )
        self.assertEqual(
            plan["reviewer"]["reviewer_id"],
            "v41-autonomous-decision-deepseek-flash-reviewer",
        )
        self.assertEqual(plan["generator"]["model_id"], "deepseek-flash")
        self.assertEqual(plan["reviewer"]["model_id"], "deepseek-flash")
        self.assertEqual(
            Decimal(plan["generator"]["conservative_reservation_cny"]),
            Decimal("0.355842"),
        )
        self.assertEqual(
            Decimal(plan["reviewer"]["conservative_reservation_cny"]),
            Decimal("0.329184"),
        )
        self.assertEqual(
            Decimal(plan["combined_conservative_reservation_cny"]),
            Decimal("0.685026"),
        )
        self.assertTrue(
            plan["reviewer"]["only_called_after_candidate_parse"]
        )
        self.assertFalse(plan["boundary"]["full_case_completion_claimed"])
        self.assertEqual(self.freeze["real_model_calls_executed"], 0)

    def test_model_visible_contract_and_prompt_explain_complete_schema(self) -> None:
        request = generation_request(_context())
        contract = request["output_contract"]
        self.assertNotIn("basis_sources", contract)
        self.assertEqual(
            sorted(contract["fields"]),
            sorted(decision_contract._CANDIDATE_KEYS),
        )
        self.assertEqual(
            contract["terms_schema"][
                "when_non_null_must_be_object_with_exact_keys"
            ],
            [
                "topic",
                "resource",
                "start_minute",
                "end_minute",
                "effects",
                "conditions",
                "scope",
            ],
        )
        self.assertEqual(
            contract["boundary_schema"][
                "when_non_null_must_be_object_with_exact_keys"
            ],
            ["code", "kind", "blocked_effect", "text"],
        )
        self.assertEqual(
            set(contract["action_field_requirements"]),
            set(ACTION_KINDS),
        )
        self.assertEqual(
            contract["always_required_non_null_fields"],
            [
                "schema",
                "actor_id",
                "action",
                "topic",
                "reason_code",
                "trial_ready",
                "basis",
                "public_summary",
            ],
        )
        self.assertEqual(
            contract["nullable_fields"],
            ["reply_to", "terms", "question", "boundary"],
        )
        self.assertTrue(contract["public_summary_is_always_required_text"])
        self.assertTrue(contract["text_rules"]["must_equal_its_own_trimmed_value"])
        self.assertTrue(contract["text_rules"]["forbid_unicode_category_C_characters"])
        basis = contract["basis"]
        self.assertEqual(basis["type"], "array")
        self.assertEqual(basis["min_items"], 1)
        self.assertEqual(basis["max_items"], 3)
        self.assertFalse(basis["each_item"]["additional_properties"])
        self.assertEqual(basis["each_item"]["exact_keys"], BASIS_KEYS)
        properties = basis["each_item"]["properties"]
        self.assertEqual(
            properties["source_kind"]["enum"],
            ["own", "public"],
        )
        self.assertIn(
            "own_private_fact",
            properties["source_kind"]["description"],
        )
        self.assertIn(
            "existing_public_decision",
            properties["source_kind"]["description"],
        )
        self.assertEqual(properties["statement"]["max_length"], 200)
        self.assertEqual(properties["epistemic_status"]["max_length"], 24)

        body = natural_adapters.generator_request_body(request)
        envelope = json.loads(body.decode("utf-8"))
        system = envelope["messages"][0]["content"]
        user_request = json.loads(envelope["messages"][1]["content"])
        self.assertIn("source_kind", system)
        self.assertIn("source_id", system)
        self.assertIn("epistemic_status", system)
        self.assertIn("statement", system)
        self.assertIn("own_private_fact", system)
        self.assertIn("existing_public_decision", system)
        self.assertIn("Unicode C*", system)
        self.assertIn("action_field_requirements", system)
        for action in ACTION_KINDS:
            self.assertIn(action, system)
        self.assertIn("start_minute", system)
        self.assertIn("blocked_effect", system)
        self.assertIn("public_summary 必须始终", system)
        self.assertEqual(user_request["output_contract"]["basis"], basis)
        self.assertEqual(user_request["output_contract"], contract)
        self.assertLessEqual(len(body), 49_707)

    def test_request_rebuild_rejects_tampered_contract_rules(self) -> None:
        request = generation_request(_context())
        tampered = deepcopy(request)
        tampered["output_contract"]["basis"]["each_item"]["properties"][
            "source_kind"
        ]["enum"].append("own_private_fact")
        with self.assertRaises(DecisionContractError) as caught:
            decision_contract.context_from_generation_request(tampered)
        self.assertEqual(caught.exception.code, "DECISION_REQUEST_INVALID")

        legacy = deepcopy(request)
        legacy["output_contract"].pop("basis")
        legacy["output_contract"]["basis_sources"] = [
            "own_private_fact",
            "existing_public_decision",
        ]
        with self.assertRaises(DecisionContractError) as caught:
            decision_contract.context_from_generation_request(legacy)
        self.assertEqual(caught.exception.code, "DECISION_REQUEST_INVALID")

        mutations = []
        changed = deepcopy(request)
        changed["output_contract"]["action_field_requirements"]["ask"][
            "question"
        ] = "must_be_null"
        mutations.append(changed)
        changed = deepcopy(request)
        changed["output_contract"]["boundary_schema"]["properties"]["kind"][
            "enum"
        ].append("invented_kind")
        mutations.append(changed)
        changed = deepcopy(request)
        changed["output_contract"]["terms_schema"]["properties"]["scope"][
            "exact_value"
        ] = "real_world"
        mutations.append(changed)
        changed = deepcopy(request)
        changed["output_contract"]["text_rules"][
            "must_equal_its_own_trimmed_value"
        ] = False
        mutations.append(changed)
        for candidate_request in mutations:
            with self.assertRaises(DecisionContractError) as caught:
                decision_contract.context_from_generation_request(
                    candidate_request
                )
            self.assertEqual(caught.exception.code, "DECISION_REQUEST_INVALID")

    def test_exact_shape_parses_and_legacy_or_extra_shapes_stay_rejected(self) -> None:
        context = _context()
        valid = _valid_candidate(context)
        self.assertEqual(sorted(valid["basis"][0]), sorted(BASIS_KEYS))
        bundle = parse_decision_candidate(
            json.dumps(valid, ensure_ascii=False),
            context,
        )
        self.assertEqual(bundle.draft.basis[0].source_kind, "own")

        cases = {}
        legacy_enum = deepcopy(valid)
        legacy_enum["basis"][0]["source_kind"] = "own_private_fact"
        cases["legacy_enum"] = legacy_enum
        legacy_enum_public = deepcopy(valid)
        legacy_enum_public["basis"][0]["source_kind"] = (
            "existing_public_decision"
        )
        cases["legacy_enum_public"] = legacy_enum_public
        extra_key = deepcopy(valid)
        extra_key["basis"][0]["origin"] = "own_private_fact"
        cases["extra_key"] = extra_key
        missing_key = deepcopy(valid)
        missing_key["basis"][0].pop("epistemic_status")
        cases["missing_key"] = missing_key
        wrong_container = deepcopy(valid)
        wrong_container["basis"] = wrong_container["basis"][0]
        cases["wrong_container"] = wrong_container

        for name, candidate in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(DecisionContractError) as caught:
                    parse_decision_candidate(
                        json.dumps(candidate, ensure_ascii=False),
                        context,
                    )
                self.assertEqual(
                    caught.exception.code,
                    "DECISION_BASIS_INVALID",
                )

    def test_all_nine_action_shapes_parse_and_pass_unchanged_host(self) -> None:
        base = _context("V41D04", actor_index=1)
        requirements = generation_request(base)["output_contract"][
            "action_field_requirements"
        ]
        self.assertEqual(set(requirements), set(ACTION_KINDS))
        self.assertEqual(
            requirements["ask"]["question"],
            "must_be_non_null_text",
        )
        self.assertEqual(
            requirements["accept_trial"]["reply_to"],
            "required_existing_other_actor_decision_with_action_in:"
            "propose,counterpropose",
        )
        self.assertEqual(
            requirements["exit"]["boundary"],
            "null_or_object",
        )
        for action in ACTION_KINDS:
            with self.subTest(action=action):
                draft, history = _action_draft(base, action)
                context = _context(
                    "V41D04",
                    history=history,
                    actor_index=1,
                )
                bundle = parse_decision_candidate(
                    json.dumps(
                        candidate_from_draft(draft),
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                    context,
                )
                self.assertEqual(bundle.draft, draft)
                case = _case(context)
                validate_decision(
                    bundle.draft,
                    expected_actor_id=context.actor_id,
                    scenario=context.scenario,
                    state=context.private_state,
                    all_states=case.states,
                    history=list(history),
                )

    def test_every_model_text_field_rejects_edge_space_empty_overrun_and_C(self) -> None:
        propose = _action_candidate("propose")
        ask = _action_candidate("ask")
        hold = _action_candidate("hold_boundary")
        fields = [
            ("topic", propose, ("topic",), 120),
            ("reason_code", propose, ("reason_code",), 80),
            ("public_summary", propose, ("public_summary",), 200),
            ("basis.source_kind", propose, ("basis", 0, "source_kind"), 24),
            (
                "basis.epistemic_status",
                propose,
                ("basis", 0, "epistemic_status"),
                24,
            ),
            ("basis.statement", propose, ("basis", 0, "statement"), 200),
            ("terms.topic", propose, ("terms", "topic"), 120),
            ("terms.resource", propose, ("terms", "resource"), 120),
            ("terms.effects", propose, ("terms", "effects", 0), 80),
            (
                "terms.conditions",
                propose,
                ("terms", "conditions", 0),
                120,
            ),
            ("question", ask, ("question",), 200),
            ("boundary.code", hold, ("boundary", "code"), 64),
            ("boundary.kind", hold, ("boundary", "kind"), 32),
            (
                "boundary.blocked_effect",
                hold,
                ("boundary", "blocked_effect"),
                64,
            ),
            ("boundary.text", hold, ("boundary", "text"), 180),
        ]
        for name, original, path, limit in fields:
            for case_name, replacement in (
                ("leading_space", lambda value: " " + value),
                ("trailing_newline", lambda value: value + "\n"),
                ("trailing_tab", lambda value: value + "\t"),
                ("empty", lambda value: ""),
                ("over_limit", lambda value: "界" * (limit + 1)),
                ("zero_width", lambda value: "\u200b" + value),
            ):
                with self.subTest(field=name, case=case_name):
                    candidate = deepcopy(original)
                    target = candidate
                    for key in path[:-1]:
                        target = target[key]
                    current = target[path[-1]]
                    target[path[-1]] = replacement(current)
                    with self.assertRaises(DecisionContractError) as caught:
                        parse_decision_candidate(
                            json.dumps(
                                candidate,
                                ensure_ascii=False,
                                separators=(",", ":"),
                            ),
                            _context("V41D04", actor_index=1),
                        )
                    self.assertEqual(
                        caught.exception.code,
                        "DECISION_TEXT_INVALID",
                    )

    def test_internal_tab_is_the_only_unicode_C_exception(self) -> None:
        candidate = _action_candidate("propose")
        candidate["public_summary"] = "内部\t制表符按当前规则保留。"
        bundle = parse_decision_candidate(
            json.dumps(
                candidate,
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            _context("V41D04", actor_index=1),
        )
        self.assertEqual(
            bundle.draft.public_summary,
            "内部\t制表符按当前规则保留。",
        )

    def test_public_summary_null_stays_rejected_for_question_action(self) -> None:
        candidate = _action_candidate("ask")
        self.assertIsInstance(candidate["question"], str)
        candidate["public_summary"] = None
        with self.assertRaises(DecisionContractError) as caught:
            parse_decision_candidate(
                json.dumps(
                    candidate,
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
                _context("V41D04", actor_index=1),
            )
        self.assertEqual(caught.exception.code, "DECISION_TEXT_INVALID")

    def test_terms_and_boundary_strict_shapes_and_host_rules(self) -> None:
        context = _context("V41D04", actor_index=1)
        propose = _action_candidate("propose")
        parser_cases: dict[str, tuple[dict, str]] = {}

        candidate = deepcopy(propose)
        candidate["terms"]["extra"] = "not allowed"
        parser_cases["terms_extra_key"] = candidate, "DECISION_TERMS_INVALID"
        candidate = deepcopy(propose)
        candidate["terms"].pop("scope")
        parser_cases["terms_missing_key"] = candidate, "DECISION_TERMS_INVALID"
        candidate = deepcopy(propose)
        candidate["terms"] = ["not", "an", "object"]
        parser_cases["terms_wrong_container"] = candidate, "DECISION_TERMS_INVALID"
        candidate = deepcopy(propose)
        candidate["terms"]["start_minute"] = True
        parser_cases["terms_boolean_minute"] = candidate, "DECISION_TERMS_INVALID"
        candidate = deepcopy(propose)
        candidate["terms"]["start_minute"] = 0
        candidate["terms"]["end_minute"] = 481
        parser_cases["terms_too_long"] = candidate, "DECISION_TERMS_INVALID"
        candidate = deepcopy(propose)
        candidate["terms"]["scope"] = "real_world"
        parser_cases["terms_scope"] = candidate, "DECISION_TERMS_INVALID"
        candidate = deepcopy(propose)
        candidate["terms"]["effects"] = ["a", "b", "c", "d", "e"]
        parser_cases["terms_effect_count"] = candidate, "DECISION_TERMS_INVALID"
        candidate = deepcopy(propose)
        candidate["terms"]["conditions"] = ["甲", "乙", "丙"]
        parser_cases["terms_condition_count"] = candidate, "DECISION_TERMS_INVALID"
        candidate = deepcopy(propose)
        candidate["terms"]["effects"] = ["同一效果", "同一效果"]
        parser_cases["terms_duplicate"] = candidate, "DECISION_TERMS_INVALID"
        candidate = deepcopy(propose)
        candidate["terms"]["effects"] = []
        candidate["terms"]["conditions"] = []
        parser_cases["terms_empty"] = candidate, "DECISION_TERMS_INVALID"

        hold_context = _context(
            "V41D04",
            history=_action_draft(context, "hold_boundary")[1],
            actor_index=1,
        )
        hold = _action_candidate("hold_boundary")
        candidate = deepcopy(hold)
        candidate["boundary"]["extra"] = "not allowed"
        parser_cases["boundary_extra_key"] = candidate, "DECISION_BOUNDARY_INVALID"
        candidate = deepcopy(hold)
        candidate["boundary"].pop("text")
        parser_cases["boundary_missing_key"] = candidate, "DECISION_BOUNDARY_INVALID"
        candidate = deepcopy(hold)
        candidate["boundary"] = ["not", "an", "object"]
        parser_cases["boundary_wrong_container"] = (
            candidate,
            "DECISION_BOUNDARY_INVALID",
        )

        for name, (candidate, code) in parser_cases.items():
            with self.subTest(name=name):
                target_context = hold_context if "boundary" in name else context
                with self.assertRaises(DecisionContractError) as caught:
                    parse_decision_candidate(
                        json.dumps(
                            candidate,
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ),
                        target_context,
                    )
                self.assertEqual(caught.exception.code, code)

        host_cases: list[tuple[str, dict, DecisionContext, str]] = []
        candidate = deepcopy(propose)
        candidate["terms"]["topic"] = "另一个主题"
        host_cases.append(
            ("terms_topic", candidate, context, "TERMS_TOPIC_INVALID")
        )
        candidate = deepcopy(propose)
        candidate["terms"]["resource"] = "另一项资源"
        host_cases.append(
            ("terms_resource", candidate, context, "TERMS_RESOURCE_INVALID")
        )
        candidate = deepcopy(propose)
        candidate["terms"]["start_minute"] = 0
        candidate["terms"]["end_minute"] = 480
        host_cases.append(
            ("terms_window", candidate, context, "TERMS_TIME_INVALID")
        )
        candidate = deepcopy(propose)
        candidate["terms"]["effects"] = ["invented_effect"]
        host_cases.append(
            ("terms_effect", candidate, context, "TERMS_EFFECTS_INVALID")
        )
        candidate = deepcopy(hold)
        candidate["boundary"]["kind"] = "invented"
        host_cases.append((
            "boundary_kind",
            candidate,
            hold_context,
            "DECISION_BOUNDARY_KIND_INVALID",
        ))
        candidate = deepcopy(hold)
        candidate["boundary"]["blocked_effect"] = "invented_effect"
        host_cases.append((
            "boundary_effect",
            candidate,
            hold_context,
            "DECISION_BOUNDARY_EFFECT_INVALID",
        ))
        case = _case(context)
        for name, candidate, target_context, code in host_cases:
            with self.subTest(host=name):
                bundle = parse_decision_candidate(
                    json.dumps(
                        candidate,
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                    target_context,
                )
                with self.assertRaises(DecisionEngineError) as caught:
                    validate_decision(
                        bundle.draft,
                        expected_actor_id=target_context.actor_id,
                        scenario=target_context.scenario,
                        state=target_context.private_state,
                        all_states=case.states,
                        history=list(target_context.public_history),
                    )
                self.assertEqual(caught.exception.code, code)

    def test_action_field_matrix_and_reply_targets_remain_host_enforced(self) -> None:
        base = _context("V41D04", actor_index=1)
        context = _context("V41D04", actor_index=1)
        case = _case(base)

        def assert_host_error(
            name: str,
            candidate: dict,
            target_context: DecisionContext,
            code: str,
        ) -> None:
            with self.subTest(name=name):
                bundle = parse_decision_candidate(
                    json.dumps(
                        candidate,
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                    target_context,
                )
                with self.assertRaises(DecisionEngineError) as caught:
                    validate_decision(
                        bundle.draft,
                        expected_actor_id=target_context.actor_id,
                        scenario=target_context.scenario,
                        state=target_context.private_state,
                        all_states=case.states,
                        history=list(target_context.public_history),
                    )
                self.assertEqual(caught.exception.code, code)

        ask = _action_candidate("ask")
        ask["question"] = None
        assert_host_error(
            "ask_missing_question",
            ask,
            context,
            "DECISION_QUESTION_REQUIRED",
        )
        propose = _action_candidate("propose")
        propose["question"] = "提案不应夹带追问"
        assert_host_error(
            "proposal_with_question",
            propose,
            context,
            "DECISION_FIELDS_INVALID",
        )
        initiate = _action_candidate("initiate")
        initiate["boundary"] = deepcopy(
            _action_candidate("hold_boundary")["boundary"]
        )
        assert_host_error(
            "initiate_with_boundary",
            initiate,
            context,
            "DECISION_FIELDS_INVALID",
        )
        defer = _action_candidate("defer")
        defer["boundary"] = deepcopy(
            _action_candidate("hold_boundary")["boundary"]
        )
        assert_host_error(
            "defer_with_boundary",
            defer,
            context,
            "DECISION_FIELDS_INVALID",
        )
        exit_candidate = _action_candidate("exit")
        exit_candidate["question"] = "退出不应夹带追问"
        assert_host_error(
            "exit_with_question",
            exit_candidate,
            context,
            "DECISION_FIELDS_INVALID",
        )

        accept_draft, accept_history = _action_draft(base, "accept_trial")
        accept_context = _context(
            "V41D04",
            history=accept_history,
            actor_index=1,
        )
        accept = candidate_from_draft(accept_draft)
        accept["trial_ready"] = True
        assert_host_error(
            "accept_trial_ready",
            accept,
            accept_context,
            "DECISION_FIELDS_INVALID",
        )
        competitor_draft, competitor_history = _action_draft(
            base,
            "counterpropose",
        )
        competitor_context = _context(
            "V41D04",
            history=competitor_history,
            actor_index=1,
        )
        unchanged = candidate_from_draft(competitor_draft)
        unchanged["terms"] = deepcopy(
            competitor_history[0]["terms"]
        )
        assert_host_error(
            "counter_unchanged",
            unchanged,
            competitor_context,
            "DECISION_COUNTER_UNCHANGED",
        )
        hold_draft, hold_history = _action_draft(base, "hold_boundary")
        hold_context = _context(
            "V41D04",
            history=hold_history,
            actor_index=1,
        )
        missing_boundary = candidate_from_draft(hold_draft)
        missing_boundary["boundary"] = None
        assert_host_error(
            "hold_missing_boundary",
            missing_boundary,
            hold_context,
            "DECISION_BOUNDARY_REQUIRED",
        )

        reply_cases = [
            ("ask", "accept_trial", "DECISION_ASK_TARGET_INVALID"),
            ("propose", "propose", "DECISION_PROPOSAL_TARGET_INVALID"),
            ("counterpropose", "ask", "DECISION_COUNTER_TARGET_INVALID"),
            ("accept_trial", "ask", "DECISION_ACCEPT_TARGET_INVALID"),
            ("hold_boundary", "ask", "DECISION_BOUNDARY_TARGET_INVALID"),
        ]
        for action, target_action, code in reply_cases:
            draft = _action_candidate(action)
            target = {
                "decision_id": "H-OTHER-BAD-TARGET",
                "actor_id": base.scenario.participant_order[0],
                "action": target_action,
                "terms": None,
            }
            draft["reply_to"] = target["decision_id"]
            target_context = _context(
                "V41D04",
                history=(target,),
                actor_index=1,
            )
            assert_host_error(
                f"{action}_target_{target_action}",
                draft,
                target_context,
                code,
            )

        allowed_replies = [
            ("propose", "ask"),
            ("ask", "initiate"),
            ("defer", "accept_trial"),
            ("refuse", "accept_trial"),
            ("exit", "accept_trial"),
        ]
        for action, target_action in allowed_replies:
            with self.subTest(action=action, reply_to=target_action):
                candidate = _action_candidate(action)
                target = {
                    "decision_id": "H-OTHER-ALLOWED",
                    "actor_id": base.scenario.participant_order[0],
                    "action": target_action,
                    "terms": None,
                }
                candidate["reply_to"] = target["decision_id"]
                target_context = _context(
                    "V41D04",
                    history=(target,),
                    actor_index=1,
                )
                bundle = parse_decision_candidate(
                    json.dumps(
                        candidate,
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                    target_context,
                )
                validate_decision(
                    bundle.draft,
                    expected_actor_id=target_context.actor_id,
                    scenario=target_context.scenario,
                    state=target_context.private_state,
                    all_states=case.states,
                    history=list(target_context.public_history),
                )

    def test_offline_smoke_is_network_free_and_stops_after_one_action(self) -> None:
        def forbidden(*args, **kwargs):
            raise AssertionError("v41 offline smoke must not open sockets")

        with (
            patch.object(socket, "socket", side_effect=forbidden),
            patch.object(socket, "create_connection", side_effect=forbidden),
        ):
            report = runner.run_offline(self.freeze)
        self.assertEqual(report["status"], "accepted")
        self.assertTrue(report["offline"])
        self.assertEqual(report["decision_attempts"], 1)
        self.assertEqual(report["generator_attempts"], 1)
        self.assertEqual(report["reviewer_attempts"], 1)
        self.assertEqual(report["host_validated_action"], "ask")
        self.assertEqual(report["engine_completed_decisions"], 1)
        self.assertEqual(report["stop_reason"], "decision_budget_reached")
        self.assertEqual(
            report["underlying_external_model_calls_reported"],
            0,
        )
        self.assertEqual(report["evidence"]["record_count"], 1)
        self.assertTrue(report["evidence"]["reloaded_verified"])
        self.assertFalse(
            report["public_report_contains_candidate_text_or_raw_review"]
        )
        self.assertNotIn("v41_freeze_sha256", report)

    def test_host_still_rejects_rewritten_basis_after_scripted_review(self) -> None:
        case = runner._single_case()
        context = _context("V41D01")
        baseline = OfflineDecisionGenerator().generate(
            generation_request(context)
        )
        valid = parse_decision_candidate(baseline, context).draft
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
        provider = ControlledDecisionProvider(
            StaticGenerator(json.dumps(
                candidate_from_draft(rewritten),
                ensure_ascii=False,
                separators=(",", ":"),
            )),
            OfflineDecisionReviewer(),
        )
        with self.assertRaises(DecisionEngineError) as caught:
            run_negotiation(
                scenario=case.scenario,
                states=case.states,
                provider=provider,
                limits=case.limits,
            )
        self.assertEqual(caught.exception.code, "BASIS_OWN_SOURCE_REWRITTEN")
        self.assertEqual(provider.snapshot().decision_calls, 1)
        self.assertEqual(provider.public_attempts[0]["review_accepted"], True)

    def test_full_v41_offline_compatibility_still_passes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="dorm-v41-test-") as temporary:
            cipher = full_runner.ProcessLocalRehearsalCipher()
            full_freeze = full_runner.create_freeze()
            self.assertEqual(
                full_freeze["plan"]["generator"]["max_calls"],
                24,
            )
            self.assertEqual(
                full_freeze["plan"]["combined_conservative_reservation_cny"],
                "16.440624",
            )
            self.assertEqual(
                full_freeze["plan"]["combined_run_cap_cny"],
                "17.00",
            )
            report = full_runner.run_offline(full_freeze)
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["cases_completed"], 6)
            self.assertEqual(report["decision_attempts"], 19)
            self.assertEqual(report["accepted_by_model_review"], 19)
            self.assertEqual(report["generator_attempts"], 19)
            self.assertEqual(report["reviewer_attempts"], 19)
            self.assertEqual(
                report["underlying_external_model_calls_reported"],
                0,
            )
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertIsNotNone(cipher)

    def test_wrong_authorization_or_missing_credential_stops_before_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            calls = {"key": 0, "budget": 0}

            def load_key():
                calls["key"] += 1
                return SYNTHETIC_KEY

            def read_budget(_root):
                calls["budget"] += 1
                return {"remaining_cny": "100"}

            for authorization in (
                None,
                natural_adapters.AUTHORIZATION,
                runner.AUTHORIZATION + "_EXTRA",
            ):
                with self.subTest(authorization=authorization):
                    run_dir = root / "wrong-auth"
                    with self.assertRaises(runner.SmokeError) as caught:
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

            run_dir = root / "no-credential"
            with self.assertRaises(runner.SmokeError) as caught:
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

    def test_existing_paths_or_short_budget_stop_before_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            calls = {"key": 0}

            def load_key():
                calls["key"] += 1
                return SYNTHETIC_KEY

            existing = root / "existing"
            existing.mkdir()
            with self.assertRaises(FileExistsError):
                runner.execute_live(
                    existing,
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                )

            budgets = root / "budgets"
            budgets.mkdir()
            generation = budgets / "gen.json"
            reviewer = budgets / "rev.json"
            generation.write_text("{}", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                runner.execute_live(
                    root / "ledger-run",
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                    generation_ledger_path=generation,
                    reviewer_ledger_path=reviewer,
                )
            generation.unlink()
            with self.assertRaises(runner.SmokeError) as caught:
                runner.execute_live(
                    root / "short-run",
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                    generation_ledger_path=generation,
                    reviewer_ledger_path=reviewer,
                    budget_reader=lambda _root: {
                        "remaining_cny": "0.626045"
                    },
                )
            self.assertEqual(caught.exception.code, "BUDGET_LIMIT")
            with self.assertRaises(runner.SmokeError) as caught:
                runner.execute_live(
                    runner.PROJECT / "forbidden-run-dir",
                    authorization=runner.AUTHORIZATION,
                    credential_loader=load_key,
                    freeze_path=freeze,
                )
            self.assertEqual(caught.exception.code, "RUN_DIRECTORY_INVALID")
            self.assertEqual(calls["key"], 0)

    def test_fake_transport_live_accepts_one_exact_basis_action(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            generator_transport = full_runner.ScriptedGeneratorTransport()
            reviewer_transport = full_runner.ScriptedReviewerTransport()
            report = runner.execute_live(
                root / "run",
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=generator_transport,
                reviewer_transport=reviewer_transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
                generation_ledger_path=root / "budgets" / "gen.json",
                reviewer_ledger_path=root / "budgets" / "rev.json",
                freeze_path=freeze,
                cipher=full_runner.ProcessLocalRehearsalCipher(),
            )
            self.assertEqual(report["status"], "accepted")
            self.assertEqual(report["fatal_code"], "")
            self.assertEqual(report["generator_attempts"], 1)
            self.assertEqual(report["reviewer_attempts"], 1)
            self.assertEqual(
                report["underlying_external_model_calls_reported"],
                2,
            )
            self.assertEqual(generator_transport.posts, 1)
            self.assertEqual(reviewer_transport.posts, 1)
            self.assertEqual(report["host_validated_action"], "ask")
            self.assertEqual(report["stop_reason"], "decision_budget_reached")
            self.assertEqual(report["evidence"]["record_count"], 1)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertTrue(report["same_flash_model_two_call_review"])
            self.assertEqual(report["generator_ledger"]["status"], "ready")
            self.assertEqual(report["reviewer_ledger"]["status"], "ready")

    def test_v41_client_ceiling_accepts_full_generation_plan_without_key(self) -> None:
        self.assertEqual(
            natural_adapters.MAX_PORT_RUN_CAP_CNY,
            Decimal("10.00"),
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = natural_adapters.DeepSeekAutonomousDecisionGeneratorClient(
                root / "generator.json",
                authorization=natural_adapters.AUTHORIZATION,
                max_calls=24,
                run_cap=Decimal("8.540208"),
            )
            self.assertEqual(client.run_cap, Decimal("8.540208"))
            self.assertEqual(client.credential_source, "not_loaded")
            self.assertEqual(client.external_model_calls, 0)
            for client_type in (
                natural_adapters.DeepSeekAutonomousDecisionGeneratorClient,
                natural_adapters.DeepSeekAutonomousDecisionReviewerClient,
            ):
                with self.subTest(client=client_type.__name__):
                    with self.assertRaises(natural_adapters.AdapterError) as caught:
                        client_type(
                            root / f"{client_type.__name__}.json",
                            run_cap=Decimal("10.01"),
                        )
                    self.assertEqual(
                        caught.exception.code,
                        "BUDGET_LIMIT_INVALID",
                    )

    def test_legacy_basis_fails_after_generation_without_reviewer(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = self._write_freeze(root)
            generator_transport = LegacyBasisTransport()
            reviewer_transport = full_runner.ScriptedReviewerTransport()
            report = runner.execute_live(
                root / "run",
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=generator_transport,
                reviewer_transport=reviewer_transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
                generation_ledger_path=root / "budgets" / "gen.json",
                reviewer_ledger_path=root / "budgets" / "rev.json",
                freeze_path=freeze,
                cipher=full_runner.ProcessLocalRehearsalCipher(),
            )
            self.assertEqual(report["status"], "stopped")
            self.assertEqual(report["fatal_code"], "DECISION_BASIS_INVALID")
            self.assertEqual(generator_transport.posts, 1)
            self.assertEqual(reviewer_transport.posts, 0)
            self.assertEqual(report["generator_attempts"], 1)
            self.assertEqual(report["reviewer_attempts"], 0)
            self.assertEqual(report["accepted_by_model_review"], 0)
            self.assertEqual(report["host_validated_action"], None)
            self.assertEqual(
                report["credential_sources"]["reviewer"],
                "not_loaded",
            )
            self.assertEqual(report["reviewer_ledger"]["status"], "not_created")
            self.assertEqual(report["evidence"]["record_count"], 1)
            self.assertTrue(report["evidence"]["reloaded_verified"])

    def test_freeze_detects_tamper_and_source_drift(self) -> None:
        tampered = deepcopy(self.freeze)
        tampered["plan"]["case_count"] = 6
        with self.assertRaises(runner.SmokeError) as caught:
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
        drifted["freeze_sha256"] = decision_contract.canonical_sha256(body)
        with self.assertRaises(runner.SmokeError) as caught:
            runner.verify_freeze(drifted)
        self.assertEqual(caught.exception.code, "FREEZE_DRIFT")

    def test_previous_version_artifacts_remain_unchanged(self) -> None:
        relationship = V41_ROOT.parent
        expected = {
            relationship / "v38" / "artifacts" /
            "development-freeze-v1.json":
                "7ac9a198dd93a3f98e8814f6a7c7bea548ebbfcc25b2c2629e730e5b633a9b0c",
            relationship / "v38" / "artifacts" /
            "offline-development-rehearsal-v1.json":
                "f3497641ea32ec8fc14636c9feb85c125e40650f5107a02b826069dd3b8b03cc",
            relationship / "v39" / "artifacts" /
            "development-freeze-v2.json":
                "8d98bce52a88bb5f0cef3bcc4d829681f25769eb36679778701b43727f02bd70",
            relationship / "v39" / "artifacts" /
            "offline-development-rehearsal-v2.json":
                "21da572e81c5c56a87f5bab2d07bf6f2d90751c7a53b9ca8c1b225dbc6d60569",
            relationship / "v40" / "artifacts" /
            "development-freeze-v1.json":
                "a380d5dbd2b36d512e331f41cc04ab5830ad792edb3d0ca5e9fba0153091c2a0",
            relationship / "v40" / "artifacts" /
            "offline-development-rehearsal-v1.json":
                "4a47992e5083f6bcc8e2776f4607aec4166fc824ee19abc8632ac2685bf22cd9",
        }
        for path, digest in expected.items():
            with self.subTest(path=str(path)):
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                    digest,
                )


if __name__ == "__main__":
    unittest.main()
