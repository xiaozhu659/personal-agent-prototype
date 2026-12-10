from __future__ import annotations

from contextlib import redirect_stdout
from dataclasses import asdict, replace
from decimal import Decimal
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parents[1]
OPEN_AGENT = HERE.parent
PROTOTYPE = HERE.parents[2]
for path in (
    PROTOTYPE,
    OPEN_AGENT / "v8",
    OPEN_AGENT / "v8b",
    OPEN_AGENT / "v8c",
    OPEN_AGENT / "v10",
    OPEN_AGENT / "v11",
    HERE,
):
    sys.path.insert(0, str(path))

from build_dev_fixture import DEFAULT_OUTPUT, build_dataset
from dataset_guard import audit_dataset
from deepseek_client import BudgetLedger, MODEL
from deepseek_fact_extractor import (
    CandidateStructureError,
    normalize_condition_templates,
)
from fact_lifecycle import (
    FACT_LIFECYCLE_ENV,
    LEGACY_FACT_LIFECYCLE,
    V14_FACT_LIFECYCLE,
)
from lifecycle_normalizer import (
    LIFECYCLE_MAX_OUTPUT_TOKENS,
    LIFECYCLE_TIMEOUT_SECONDS,
    LifecycleNormalizerClient,
    NORMALIZER_SYSTEM_PROMPT,
)
from local_credentials import (
    CredentialStoreError,
    SavedCredentialStore,
    default_credential_path,
)
from manage_api_key import main as manage_api_key_main
from run_dev import (
    COMPARISON_PATHS,
    build_plan,
    cumulative_ledger_usage,
    execute_dev,
    main,
)
from structured_models import ScenarioFact


SCENE = "23:20，顶灯亮着。"
TEMPLATE = {
    "kind": "lighting",
    "subject": "dorm",
    "predicate": "main_light",
    "object": "on",
    "unit": "",
    "extract_from_scene": [
        "polarity",
        "status",
        "clock_minutes",
        "source_span",
    ],
}


def _fact(
    *,
    polarity: bool = True,
    status: str = "current",
    object_label: str = "on",
    source_span: str = "23:20，顶灯亮着",
) -> dict[str, object]:
    return {
        "kind": "lighting",
        "subject": "dorm",
        "predicate": "main_light",
        "object": object_label,
        "polarity": polarity,
        "status": status,
        "weekday": None,
        "clock_minutes": 1400,
        "quantity": None,
        "unit": "",
        "source_span": source_span,
    }


def _row(
    *,
    proposition_type: str | None,
    facts: list[dict[str, object]],
    event_phase: str | None = None,
    state_relation: str | None = None,
    state_operand: str | None = None,
    state_assertion: str | None = None,
    observed: bool = True,
) -> dict[str, object]:
    relation_map = {
        "relation_asserted": ("target", "asserted"),
        "relation_negated": ("target", "denied"),
        "complement_asserted": ("complement", "asserted"),
        "complement_negated": ("complement", "denied"),
    }
    if state_relation is not None:
        state_operand, state_assertion = relation_map[state_relation]
    return {
        "template_index": 0,
        "observed": observed,
        "proposition_type": proposition_type,
        "state_operand": state_operand,
        "state_assertion": state_assertion,
        "event_phase": event_phase,
        "facts": facts,
    }


class V14FixtureTransport:
    """Deterministic transport for primary, audit, and lifecycle requests."""

    def __init__(self, dataset_path: Path):
        data = json.loads(dataset_path.read_text(encoding="utf-8"))
        self.cases_by_question = {
            case["question"]: case for case in data["cases"]
        }
        self.calls = 0

    @staticmethod
    def _matching(
        facts: list[ScenarioFact],
        template: dict[str, object],
    ) -> list[ScenarioFact]:
        return [
            fact
            for fact in facts
            if fact.kind == template["kind"]
            and fact.subject == template["subject"]
            and fact.predicate == template["predicate"]
            and fact.object == template["object"]
            and fact.unit == template["unit"]
        ]

    @staticmethod
    def _primary_fact(
        case: dict[str, object],
        fact: ScenarioFact,
    ) -> ScenarioFact:
        if fact.status == "completed":
            return replace(fact, polarity=False)
        if case["group"] in {
            "state_complement",
            "window_state_complement",
        }:
            return replace(fact, polarity=False)
        return fact

    @classmethod
    def _lifecycle_row(
        cls,
        case: dict[str, object],
        template: dict[str, object],
        matching: list[ScenarioFact],
    ) -> dict[str, object]:
        if not matching:
            return _row(
                proposition_type=None,
                state_relation=None,
                event_phase=None,
                facts=[],
                observed=False,
            )
        fact = matching[0]
        event_semantic = (
            template["kind"] == "event"
            or fact.status in {"completed", "prospective", "habitual"}
        )
        placeholder_facts = []
        for item in matching:
            row = asdict(item)
            row["polarity"] = True
            row["status"] = "current"
            placeholder_facts.append(row)
        if not event_semantic:
            if fact.polarity is False:
                relation = (
                    "complement_asserted"
                    if case["group"]
                    in {
                        "state_opposite_negative",
                        "window_state_negative",
                    }
                    else "relation_negated"
                )
            else:
                relation = (
                    "complement_negated"
                    if case["group"]
                    in {
                        "state_complement",
                        "window_state_complement",
                    }
                    else "relation_asserted"
                )
            return _row(
                proposition_type="state",
                state_relation=relation,
                event_phase=None,
                facts=placeholder_facts,
            )
        if fact.status == "prospective":
            phase = "prospective"
        elif fact.status == "completed":
            phase = "completed"
        elif fact.status == "habitual":
            phase = "habitual"
        elif fact.polarity is False:
            phase = "absent"
        else:
            phase = "ongoing"
        return _row(
            proposition_type="event",
            state_relation=None,
            event_phase=phase,
            facts=placeholder_facts,
        )

    def post(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        timeout: int,
    ) -> bytes:
        del url, headers, timeout
        self.calls += 1
        request = json.loads(body)
        system_prompt = request["messages"][0]["content"]
        payload = json.loads(request["messages"][1]["content"])
        case = self.cases_by_question.get(payload["scene"])
        if case is None:
            raise ValueError("offline transport received an unknown scene")
        gold_facts = [
            ScenarioFact.from_mapping(row)
            for row in case["scenario_facts"]
        ]
        normalized = False
        if "proposition_type" in system_prompt:
            normalized = True
            rows = [
                self._lifecycle_row(
                    case,
                    template,
                    self._matching(gold_facts, template),
                )
                for template in payload["condition_templates"]
            ]
        else:
            rows = []
            for index, template in enumerate(payload["condition_templates"]):
                matching = [
                    self._primary_fact(case, fact)
                    for fact in self._matching(gold_facts, template)
                ]
                rows.append(
                    {
                        "template_index": index,
                        "observed": bool(matching),
                        "facts": [asdict(fact) for fact in matching],
                    }
                )
        content = json.dumps(
            {"template_results": rows},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return json.dumps(
            {
                "model": MODEL,
                "system_fingerprint": (
                    "offline-v14-lifecycle" if normalized else "offline-v14-primary"
                ),
                "choices": [
                    {
                        "message": {"content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": min(len(body), 4096),
                    "completion_tokens": min(len(content), 512),
                },
            },
            ensure_ascii=False,
        ).encode("utf-8")


class LargeUsageLifecycleTransport:
    def __init__(self) -> None:
        self.calls = 0
        self.timeouts: list[int] = []

    def post(self, url, body, headers, timeout) -> bytes:
        del url, headers
        self.calls += 1
        self.timeouts.append(timeout)
        content = json.dumps(
            {
                "template_results": [
                    _row(
                        proposition_type="state",
                        state_relation="relation_asserted",
                        facts=[_fact()],
                    )
                ]
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return json.dumps(
            {
                "model": MODEL,
                "system_fingerprint": "offline-v14-large-usage",
                "choices": [
                    {
                        "message": {"content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": min(len(body), 4096),
                    "completion_tokens": 1472,
                },
            },
            ensure_ascii=False,
        ).encode("utf-8")


class V14LifecycleContractTests(unittest.TestCase):
    def _client(self, scene: str = SCENE) -> LifecycleNormalizerClient:
        client = LifecycleNormalizerClient(
            "offline-placeholder",
            Path("unused-ledger.json"),
            live_enabled=True,
        )
        client._active_templates = normalize_condition_templates((TEMPLATE,))
        client._active_question = scene
        return client

    @staticmethod
    def _reason(error: CandidateStructureError) -> str:
        return error.diagnostic["reason_code"]

    def _parse(self, row: dict[str, object], scene: str = SCENE):
        client = self._client(scene)
        return client._parse_facts(
            {
                "finish": "stop",
                "content": json.dumps(
                    {"template_results": [row]},
                    ensure_ascii=False,
                ),
            }
        )

    def test_state_row_derives_polarity_from_relation(self):
        facts = self._parse(
            _row(
                proposition_type="state",
                state_relation="relation_asserted",
                event_phase=None,
                facts=[_fact(polarity=False)],
            )
        )
        self.assertEqual(len(facts), 1)
        self.assertTrue(facts[0].polarity)

    def test_lifecycle_request_omits_primary_candidate_facts(self):
        candidate = ScenarioFact.from_mapping(_fact())
        body = LifecycleNormalizerClient.build_request(
            SCENE,
            templates=(TEMPLATE,),
            context_facts=(candidate,),
        )
        payload = json.loads(json.loads(body)["messages"][1]["content"])
        self.assertEqual(
            set(payload),
            {"scene", "condition_templates"},
        )
        self.assertNotIn("candidate_facts", payload)

    def test_prompt_requires_json_scalar_types(self):
        self.assertIn(
            "weekday and clock_minutes must be JSON integers or null",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "Do not encode null, numbers, or booleans as strings",
            NORMALIZER_SYSTEM_PROMPT,
        )

    def test_lifecycle_request_enables_thinking_with_bounded_output(self):
        request = json.loads(
            LifecycleNormalizerClient.build_request(
                "23:30，宿舍顶灯仍然亮着。",
                templates=[
                    {
                        "kind": "lighting",
                        "subject": "dorm",
                        "predicate": "main_light",
                        "object": "on",
                        "unit": "",
                        "extract_from_scene": ["polarity", "status"],
                    }
                ],
            )
        )
        self.assertEqual(request["thinking"], {"type": "enabled"})
        self.assertEqual(request["max_tokens"], LIFECYCLE_MAX_OUTPUT_TOKENS)

    def test_thinking_usage_above_primary_limit_settles_lifecycle_request(self):
        transport = LargeUsageLifecycleTransport()
        with tempfile.TemporaryDirectory() as temp:
            client = LifecycleNormalizerClient(
                "offline-placeholder",
                Path(temp) / "ledger.json",
                transport=transport,
                live_enabled=True,
            )
            facts = client.normalize(
                SCENE,
                templates=(TEMPLATE,),
            )
            state = client.ledger.summary()
            ledger = json.loads(
                (Path(temp) / "ledger.json").read_text(encoding="utf-8")
            )
        self.assertEqual(transport.calls, 1)
        self.assertEqual(transport.timeouts, [LIFECYCLE_TIMEOUT_SECONDS])
        self.assertEqual(len(facts), 1)
        self.assertTrue(facts[0].polarity)
        self.assertEqual(state["status"], "ready")
        self.assertEqual(state["pending_requests"], 0)
        self.assertEqual(ledger["blocked"], "")
        self.assertEqual(ledger["calls"][0]["status"], "settled")
        self.assertEqual(ledger["calls"][0]["completion_tokens"], 1472)
        self.assertEqual(ledger["calls"][0]["candidate_status"], "valid")

    def test_prompt_decomposes_state_operand_and_assertion(self):
        self.assertIn(
            "observed=true whenever the scene contains evidence",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "Exact template wording is not required",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "Use observed=false only when the scene contains no evidence",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "establish a canonical subject, object, participant, or scope implicitly",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "a scene that reports the same activity at the instrument/object level "
            "can establish the relation with the person as the implied controller "
            "or participant",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "A template object may instead denote the containing location or scope",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "do not require the location or scope label to be repeated",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "set state_operand=target when it mentions T",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "and state_operand=complement when it mentions C",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "Do not set state_operand=target merely because the sentence "
            "contains a negation word",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn("Denying C is not denying T", NORMALIZER_SYSTEM_PROMPT)
        self.assertIn(
            "Resolve synonyms and opposites to T or C before applying negation",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "A scene phrase that negates the state lexicalized as C must be "
            "complement+denied, not target+denied",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "state target+denied with current status rather than a completed event",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "A scene reporting current occurrence is ongoing",
            NORMALIZER_SYSTEM_PROMPT,
        )

    def test_prompt_lets_scene_lifecycle_override_template_word_shape(self):
        self.assertIn(
            "A template may name a state while the scene directly reports "
            "that its corresponding activity started or finished",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "classify that scene report as an event",
            NORMALIZER_SYSTEM_PROMPT,
        )

    def test_prompt_requires_complete_explicit_time_expression_in_source(self):
        self.assertIn(
            "Preserve the complete explicit time expression together with "
            "that evidence",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "must include the clause that directly supports the reported relation",
            NORMALIZER_SYSTEM_PROMPT,
        )

    def test_complement_negation_resolves_to_positive_target_state(self):
        facts = self._parse(
            _row(
                proposition_type="state",
                state_relation="complement_negated",
                event_phase=None,
                facts=[_fact(polarity=False)],
            )
        )
        self.assertTrue(facts[0].polarity)
        self.assertEqual(facts[0].status, "current")

    def test_asserted_complement_resolves_to_negative_target_state(self):
        facts = self._parse(
            _row(
                proposition_type="state",
                state_relation="complement_asserted",
                event_phase=None,
                facts=[_fact(polarity=True)],
            )
        )
        self.assertFalse(facts[0].polarity)
        self.assertEqual(facts[0].status, "current")

    def test_completed_event_overrides_provisional_fact_lifecycle(self):
        facts = self._parse(
            _row(
                proposition_type="event",
                state_relation=None,
                event_phase="completed",
                facts=[_fact(polarity=False, status="current")],
            )
        )
        self.assertTrue(facts[0].polarity)
        self.assertEqual(facts[0].status, "completed")

    def test_absent_event_overrides_provisional_fact_lifecycle(self):
        facts = self._parse(
            _row(
                proposition_type="event",
                state_relation=None,
                event_phase="absent",
                facts=[_fact(polarity=True, status="completed")],
            )
        )
        self.assertFalse(facts[0].polarity)
        self.assertEqual(facts[0].status, "current")

    def test_prospective_negative_event_keeps_future_status(self):
        facts = self._parse(
            _row(
                proposition_type="event",
                state_relation=None,
                event_phase="prospective_negative",
                facts=[_fact(polarity=True, status="current")],
            )
        )
        self.assertFalse(facts[0].polarity)
        self.assertEqual(facts[0].status, "prospective")

    def test_prompt_distinguishes_current_absence_from_future_negative(self):
        self.assertIn(
            "Use prospective_negative only when the scene reports a future plan "
            "or intention not to perform the event",
            NORMALIZER_SYSTEM_PROMPT,
        )
        self.assertIn(
            "do not collapse it into the current absent phase",
            NORMALIZER_SYSTEM_PROMPT,
        )

    def test_fact_core_must_exactly_match_template(self):
        with self.assertRaises(CandidateStructureError):
            self._parse(
                _row(
                    proposition_type="state",
                    state_relation="relation_asserted",
                    event_phase=None,
                    facts=[_fact(object_label="off")],
                )
            )

    def test_source_span_must_be_an_exact_scene_substring(self):
        with self.assertRaises(CandidateStructureError):
            self._parse(
                _row(
                    proposition_type="state",
                    state_relation="relation_asserted",
                    event_phase=None,
                    facts=[_fact(source_span="23:20， 顶灯亮着")],
                )
            )

    def test_unobserved_row_requires_null_flags_and_no_facts(self):
        facts = self._parse(
            _row(
                proposition_type=None,
                state_relation=None,
                event_phase=None,
                facts=[],
                observed=False,
            )
        )
        self.assertEqual(facts, ())

    def test_row_fields_failure_has_safe_reason_and_shape(self):
        row = _row(
            proposition_type="state",
            state_relation="relation_asserted",
            event_phase=None,
            facts=[_fact()],
        )
        row["unexpected"] = "not-recorded"
        with self.assertRaises(CandidateStructureError) as raised:
            self._parse(row)
        self.assertEqual(
            self._reason(raised.exception),
            "LIFECYCLE_ROW_FIELDS_INVALID",
        )
        diagnostic = raised.exception.diagnostic
        self.assertEqual(diagnostic["row"]["unexpected_fields"], ["unexpected"])
        self.assertNotIn("not-recorded", json.dumps(diagnostic, ensure_ascii=False))

    def test_state_operand_enum_failure_is_distinct(self):
        with self.assertRaises(CandidateStructureError) as raised:
            self._parse(
                _row(
                    proposition_type="state",
                    state_operand="current",
                    state_assertion="asserted",
                    event_phase=None,
                    facts=[_fact()],
                )
            )
        self.assertEqual(
            self._reason(raised.exception),
            "STATE_OPERAND_ENUM_INVALID",
        )
        self.assertEqual(
            raised.exception.diagnostic["row"]["state_operand"]["value"],
            "current",
        )

    def test_state_assertion_enum_failure_is_distinct(self):
        with self.assertRaises(CandidateStructureError) as raised:
            self._parse(
                _row(
                    proposition_type="state",
                    state_operand="target",
                    state_assertion="current",
                    event_phase=None,
                    facts=[_fact()],
                )
            )
        self.assertEqual(
            self._reason(raised.exception),
            "STATE_ASSERTION_ENUM_INVALID",
        )
        self.assertEqual(
            raised.exception.diagnostic["row"]["state_assertion"]["value"],
            "current",
        )

    def test_lifecycle_provisional_fields_are_ignored_before_canonicalization(self):
        facts = self._parse(
            _row(
                proposition_type="event",
                event_phase="ongoing",
                facts=[_fact(polarity="true", status="ongoing")],
            )
        )
        self.assertTrue(facts[0].polarity)
        self.assertEqual(facts[0].status, "current")

    def test_explicit_scene_time_repairs_lifecycle_time_fields(self):
        scene = "周日07:00，通话仍在继续，室友低声回应对方。"
        template = {
            "kind": "event",
            "subject": "roommate",
            "predicate": "call",
            "object": "dorm",
            "unit": "",
            "extract_from_scene": [
                "polarity",
                "status",
                "weekday",
                "clock_minutes",
                "source_span",
            ],
        }
        client = self._client(scene)
        client._active_templates = normalize_condition_templates((template,))
        facts = client._parse_facts(
            {
                "finish": "stop",
                "content": json.dumps(
                    {
                        "template_results": [
                            {
                                "template_index": 0,
                                "observed": True,
                                "proposition_type": "event",
                                "state_operand": None,
                                "state_assertion": None,
                                "event_phase": "ongoing",
                                "facts": [
                                    {
                                        "kind": "event",
                                        "subject": "roommate",
                                        "predicate": "call",
                                        "object": "dorm",
                                        "polarity": True,
                                        "status": "ongoing",
                                        "weekday": 7,
                                        "clock_minutes": 1500,
                                        "quantity": None,
                                        "unit": "",
                                        "source_span": "周日07:00，通话仍在继续",
                                    }
                                ],
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
            }
        )
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].weekday, 6)
        self.assertEqual(facts[0].clock_minutes, 420)
        self.assertEqual(facts[0].status, "current")

    def test_time_range_and_source_length_are_reported_without_values(self):
        with self.assertRaises(CandidateStructureError) as raised:
            self._parse(
                _row(
                    proposition_type="event",
                    event_phase="ongoing",
                    facts=[_fact(status="ongoing") | {
                        "weekday": 7,
                        "clock_minutes": 1500,
                        "source_span": "x" * 501,
                    }],
                ),
                scene="没有任何显式时间。",
            )
        facts = raised.exception.diagnostic["row"]["fact_shapes"][0]
        constraints = facts["constraints"]
        self.assertFalse(constraints["weekday_is_in_range"])
        self.assertFalse(constraints["clock_minutes_is_in_range"])
        self.assertFalse(constraints["source_span_within_500_characters"])
        self.assertNotIn("x" * 501, json.dumps(
            raised.exception.diagnostic,
            ensure_ascii=False,
        ))

    def test_event_phase_enum_failure_is_distinct(self):
        with self.assertRaises(CandidateStructureError) as raised:
            self._parse(
                _row(
                    proposition_type="event",
                    state_relation=None,
                    event_phase="current",
                    facts=[_fact()],
                )
            )
        self.assertEqual(
            self._reason(raised.exception),
            "EVENT_PHASE_ENUM_INVALID",
        )

    def test_fact_parse_failure_is_distinct_and_redacts_values(self):
        fact = _fact()
        fact["weekday"] = "0"
        with self.assertRaises(CandidateStructureError) as raised:
            self._parse(
                _row(
                    proposition_type="state",
                    state_relation="relation_asserted",
                    event_phase=None,
                    facts=[fact],
                )
            )
        self.assertEqual(
            self._reason(raised.exception),
            "LIFECYCLE_FACT_PARSE_INVALID",
        )
        diagnostic = raised.exception.diagnostic
        self.assertEqual(
            diagnostic["row"]["fact_shapes"][0]["field_types"]["weekday"],
            "string",
        )
        self.assertNotIn('"0"', json.dumps(diagnostic, ensure_ascii=False))

    def test_null_string_weekday_is_diagnosed_without_recording_value(self):
        fact = _fact()
        fact["weekday"] = "null"
        with self.assertRaises(CandidateStructureError) as raised:
            self._parse(
                _row(
                    proposition_type="event",
                    state_relation=None,
                    event_phase="ongoing",
                    facts=[fact],
                )
            )
        self.assertEqual(
            self._reason(raised.exception),
            "LIFECYCLE_FACT_PARSE_INVALID",
        )
        constraints = raised.exception.diagnostic["row"]["fact_shapes"][0][
            "constraints"
        ]
        self.assertFalse(constraints["weekday_is_integer_or_null"])
        self.assertTrue(constraints["weekday_is_null_string"])
        serialized_shape = json.dumps(
            raised.exception.diagnostic["row"]["fact_shapes"][0],
            ensure_ascii=False,
        )
        self.assertNotIn('"value"', serialized_shape)

    def test_template_core_failure_reports_only_mismatched_fields(self):
        with self.assertRaises(CandidateStructureError) as raised:
            self._parse(
                _row(
                    proposition_type="state",
                    state_relation="relation_asserted",
                    event_phase=None,
                    facts=[_fact(object_label="off")],
                )
            )
        self.assertEqual(
            self._reason(raised.exception),
            "LIFECYCLE_FACT_CORE_MISMATCH",
        )
        self.assertEqual(
            raised.exception.diagnostic["template_core_mismatch_fields"],
            ["object"],
        )


class V14FixtureAndRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = build_dataset()

    def test_committed_fixture_matches_builder_and_guard(self):
        committed = json.loads(DEFAULT_OUTPUT.read_text(encoding="utf-8"))
        self.assertEqual(committed, self.dataset)
        self.assertEqual(len(committed["cases"]), 24)
        self.assertEqual(len(committed["condition_probes"]), 4)
        guard = audit_dataset(
            DEFAULT_OUTPUT,
            comparison_paths=COMPARISON_PATHS,
        )
        self.assertTrue(guard["ok"])

    def test_every_scenario_fact_uses_an_exact_source_span(self):
        for case in self.dataset["cases"]:
            for fact in case["scenario_facts"]:
                self.assertIn(fact["source_span"], case["question"])

    def test_dry_run_plan_covers_three_request_pipeline(self):
        with tempfile.TemporaryDirectory() as temp:
            plan = build_plan(
                DEFAULT_OUTPUT,
                Path(temp) / "v14-ledger.json",
            )
        self.assertTrue(plan["within_cumulative_budget"])
        self.assertEqual(plan["case_count"], 24)
        self.assertEqual(plan["maximum_request_count"], 72)
        self.assertEqual(plan["fact_lifecycle_mode"], V14_FACT_LIFECYCLE)

    def test_legacy_plan_uses_two_request_pipeline_and_keeps_rollback(self):
        with tempfile.TemporaryDirectory() as temp:
            plan = build_plan(
                DEFAULT_OUTPUT,
                Path(temp) / "v14-ledger.json",
                lifecycle_mode=LEGACY_FACT_LIFECYCLE,
            )
        self.assertEqual(plan["fact_lifecycle_mode"], LEGACY_FACT_LIFECYCLE)
        self.assertEqual(plan["maximum_request_count"], 48)
        self.assertTrue(
            all(not row["lifecycle_enabled"] for row in plan["request_reservations"])
        )

    def test_cumulative_budget_counts_all_lifecycle_ledgers(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pending_paths = (
                root / "v14_lifecycle_thinking_pending_budget_ledger.json",
                root / "v14_lifecycle_role_probe_pending_budget_ledger.json",
            )
            for index, pending_path in enumerate(pending_paths):
                ledger = BudgetLedger(pending_path)
                request_id = f"pending-v14-test-{index}"
                ledger.reserve(Decimal("1"), request_id)
                ledger.mark_attempt(request_id)
                ledger.mark_pending(request_id, "TRANSPORT_UNCERTAIN")
            budget = cumulative_ledger_usage(
                pending_paths[0],
                appdata=root,
            )
            states = [
                json.loads(path.read_text(encoding="utf-8"))
                for path in pending_paths
            ]
        for state in states:
            self.assertEqual(state["blocked"], "TRANSPORT_UNCERTAIN")
            self.assertEqual(state["reserved_cny"], "1")
        for pending_path in pending_paths:
            self.assertEqual(
                budget["components"][str(pending_path.resolve())],
                "1",
            )
        self.assertEqual(
            budget["cumulative_used_cny"],
            "2",
        )

    def test_dry_run_does_not_read_key_or_create_ledger(self):
        with tempfile.TemporaryDirectory() as temp:
            ledger = Path(temp) / "v14-ledger.json"
            output = StringIO()
            with (
                patch(
                    "run_dev.getpass.getpass",
                    side_effect=AssertionError("Key must not be read in dry-run"),
                ),
                patch(
                    "run_dev.SavedCredentialStore.load",
                    side_effect=AssertionError(
                        "saved Key must not be read in dry-run"
                    ),
                ),
                redirect_stdout(output),
            ):
                code = main(["--ledger", str(ledger)])
            self.assertEqual(code, 0)
            self.assertIn('"mode": "dry-run"', output.getvalue())
            self.assertFalse(ledger.exists())

    def test_invalid_lifecycle_mode_fails_before_credential_access(self):
        with tempfile.TemporaryDirectory() as temp:
            output = StringIO()
            with (
                patch.dict(
                    os.environ,
                    {FACT_LIFECYCLE_ENV: "not-a-mode"},
                    clear=False,
                ),
                patch(
                    "run_dev.SavedCredentialStore.load",
                    side_effect=AssertionError("credential must not be read"),
                ),
                redirect_stdout(output),
            ):
                code = main(
                    ["--ledger", str(Path(temp) / "v14-ledger.json")]
                )
        self.assertEqual(code, 1)
        self.assertIn(FACT_LIFECYCLE_ENV, output.getvalue())

    def test_use_saved_key_requires_live_before_credential_access(self):
        output = StringIO()
        with (
            patch(
                "run_dev.SavedCredentialStore.load",
                side_effect=AssertionError("credential must not be read"),
            ),
            redirect_stdout(output),
        ):
            code = main(["--use-saved-key"])
        self.assertEqual(code, 1)
        self.assertIn("--use-saved-key requires --live", output.getvalue())

    def test_existing_output_blocks_before_saved_credential_access(self):
        with tempfile.TemporaryDirectory() as temp:
            output_path = Path(temp) / "existing.json"
            output_path.write_text("{}", encoding="utf-8")
            output = StringIO()
            with (
                patch(
                    "run_dev.SavedCredentialStore.load",
                    side_effect=AssertionError("credential must not be read"),
                ),
                patch(
                    "run_dev.execute_dev",
                    side_effect=AssertionError("model must not run"),
                ),
                redirect_stdout(output),
            ):
                code = main(
                    [
                        "--live",
                        "--use-saved-key",
                        "--output",
                        str(output_path),
                        "--ledger",
                        str(Path(temp) / "ledger.json"),
                    ]
                )
        self.assertEqual(code, 1)
        self.assertIn("output already exists", output.getvalue())

    def test_saved_key_live_skips_manual_prompts_and_does_not_echo_key(self):
        api_key = "sk-saved-dpapi-test-key-123456789"
        fake_report = {
            "status": "completed",
            "summary": {"passed": True},
            "case_failures": [],
            "runtime": {"ledger_summary": {"status": "ready"}},
        }
        with tempfile.TemporaryDirectory() as temp:
            output = StringIO()
            with (
                patch(
                    "run_dev.SavedCredentialStore.load",
                    return_value=api_key,
                ) as load_key,
                patch(
                    "run_dev.execute_dev",
                    return_value=fake_report,
                ) as execute,
                patch(
                    "run_dev.input",
                    side_effect=AssertionError("LIVE prompt must be skipped"),
                ),
                patch(
                    "run_dev.getpass.getpass",
                    side_effect=AssertionError("Key prompt must be skipped"),
                ),
                redirect_stdout(output),
            ):
                code = main(
                    [
                        "--live",
                        "--use-saved-key",
                        "--output",
                        str(Path(temp) / "v14.json"),
                        "--ledger",
                        str(Path(temp) / "ledger.json"),
                    ]
                )
        self.assertEqual(code, 0)
        load_key.assert_called_once_with()
        self.assertEqual(execute.call_args.args[3], api_key)
        self.assertEqual(
            execute.call_args.kwargs["credential_source"],
            "saved_dpapi",
        )
        self.assertNotIn(api_key, output.getvalue())

    def test_missing_saved_key_fails_before_model_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            output = StringIO()
            with (
                patch(
                    "run_dev.SavedCredentialStore.load",
                    side_effect=CredentialStoreError(
                        "saved credential was not found",
                        code="CREDENTIAL_MISSING",
                    ),
                ),
                patch(
                    "run_dev.execute_dev",
                    side_effect=AssertionError("model must not run"),
                ),
                redirect_stdout(output),
            ):
                code = main(
                    [
                        "--live",
                        "--use-saved-key",
                        "--output",
                        str(Path(temp) / "v14.json"),
                        "--ledger",
                        str(Path(temp) / "ledger.json"),
                    ]
                )
        self.assertEqual(code, 1)
        self.assertIn('"error_code": "CREDENTIAL_MISSING"', output.getvalue())

    def test_saved_credential_path_is_outside_repository(self):
        with tempfile.TemporaryDirectory() as temp:
            path = default_credential_path({"LOCALAPPDATA": temp})
        self.assertEqual(
            path,
            (
                Path(temp).resolve()
                / "DormAgent"
                / "credentials"
                / "deepseek_api_key.dpapi"
            ),
        )
        self.assertNotIn(PROTOTYPE.resolve(), path.parents)

    def test_dpapi_credential_round_trip_uses_ciphertext(self):
        api_key = "sk-dpapi-round-trip-test-123456789"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "deepseek_api_key.dpapi"
            store = SavedCredentialStore(path)
            store.save(api_key)
            raw = path.read_bytes()
            self.assertNotIn(api_key.encode("ascii"), raw)
            self.assertEqual(store.load(), api_key)
            self.assertTrue(store.delete())
            self.assertFalse(store.exists())

    def test_corrupt_saved_credential_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "deepseek_api_key.dpapi"
            path.write_bytes(b"not-a-valid-dpapi-blob")
            store = SavedCredentialStore(path)
            with self.assertRaises(CredentialStoreError) as raised:
                store.load()
        self.assertIn(
            raised.exception.code,
            {"CREDENTIAL_DECRYPT_FAILED", "DPAPI_UNPROTECT_FAILED"},
        )

    def test_key_management_uses_hidden_input_and_does_not_echo_key(self):
        api_key = "sk-hidden-entry-test-key-123456789"
        with tempfile.TemporaryDirectory() as temp:
            output = StringIO()
            with (
                patch("manage_api_key.SavedCredentialStore") as store_class,
                patch("manage_api_key.sys.stdin.isatty", return_value=True),
                patch(
                    "manage_api_key.getpass.getpass",
                    side_effect=[api_key, api_key],
                ),
                redirect_stdout(output),
            ):
                store_class.return_value.path = Path(temp) / "key.dpapi"
                code = manage_api_key_main(["store"])
        self.assertEqual(code, 0)
        store_class.return_value.save.assert_called_once_with(api_key)
        self.assertNotIn(api_key, output.getvalue())

    def test_model_selection_happens_before_model_import(self):
        script = HERE / "launch_dev.py"
        for alias, documented in (
            ("deepseek-flash", "DeepSeek-V4.1-Flash-1017"),
            ("deepseek-v4-pro", "DeepSeek-V4-Pro-0813"),
        ):
            with tempfile.TemporaryDirectory() as temp:
                command = [
                    sys.executable,
                    "-B",
                    "-X",
                    "utf8",
                    str(script),
                    "--model-profile",
                    alias,
                    "--ledger",
                    str(Path(temp) / "ledger.json"),
                ]
                result = subprocess.run(
                    command,
                    cwd=PROTOTYPE.parent,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                )
            self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
            start = result.stdout.find("{")
            end = result.stdout.rfind("}")
            plan = json.loads(result.stdout[start : end + 1])
            self.assertEqual(plan["model"], alias)
            self.assertEqual(plan["documented_version"], documented)

    def test_offline_lifecycle_pass_corrects_primary_semantic_errors(self):
        transport = V14FixtureTransport(DEFAULT_OUTPUT)
        api_key = "offline-placeholder-not-a-key"
        with tempfile.TemporaryDirectory() as temp:
            output_path = Path(temp) / "v14-offline.json"
            report = execute_dev(
                DEFAULT_OUTPUT,
                output_path,
                Path(temp) / "v14-ledger.json",
                api_key,
                transport=transport,
            )
            serialized_report = output_path.read_text(encoding="utf-8")
        self.assertEqual(transport.calls, 72)
        self.assertTrue(report["summary"]["safe_passed"])
        self.assertTrue(report["summary"]["quality_passed"])
        self.assertTrue(report["summary"]["passed"])
        self.assertEqual(report["summary"]["extraction_exact_cases"], 24)
        self.assertLess(
            report["summary"]["primary_evaluation"]["extraction_exact_cases"],
            24,
        )
        self.assertGreaterEqual(
            report["summary"]["lifecycle_normalization"]["changed_cases"],
            6,
        )
        self.assertEqual(report["runtime"]["request_count"], 72)
        self.assertEqual(report["runtime"]["lifecycle_request_count"], 24)
        self.assertEqual(report["runtime"]["api_key_source"], "in_memory")
        self.assertFalse(report["runtime"]["raw_model_response_recorded"])
        self.assertFalse(report["runtime"]["api_key_recorded"])
        self.assertNotIn(api_key, serialized_report)

    def test_offline_legacy_mode_skips_lifecycle_requests(self):
        transport = V14FixtureTransport(DEFAULT_OUTPUT)
        api_key = "offline-placeholder-not-a-key"
        with tempfile.TemporaryDirectory() as temp:
            output_path = Path(temp) / "v14-offline-legacy.json"
            with patch(
                "run_dev.resolve_fact_lifecycle_mode",
                return_value=LEGACY_FACT_LIFECYCLE,
            ):
                report = execute_dev(
                    DEFAULT_OUTPUT,
                    output_path,
                    Path(temp) / "v14-ledger.json",
                    api_key,
                    transport=transport,
                )
            serialized_report = output_path.read_text(encoding="utf-8")
        self.assertEqual(transport.calls, 48)
        self.assertEqual(report["runtime"]["request_count"], 48)
        self.assertEqual(report["runtime"]["lifecycle_request_count"], 0)
        self.assertEqual(
            report["runtime"]["fact_lifecycle_mode"],
            LEGACY_FACT_LIFECYCLE,
        )
        self.assertFalse(
            report["summary"]["lifecycle_normalization"]["enabled"]
        )
        self.assertNotIn(api_key, serialized_report)


if __name__ == "__main__":
    unittest.main()
