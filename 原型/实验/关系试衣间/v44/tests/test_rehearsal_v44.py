"""Focused offline tests for the v44 one-case live-call preparation."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
V44_ROOT = HERE.parent
V43_ROOT = HERE.parent.parent / "v43"
V41_ROOT = HERE.parent.parent / "v41"
V34_ROOT = HERE.parent.parent / "v34"
V35_ROOT = HERE.parent.parent / "v35"
V42_ROOT = HERE.parent.parent / "v42"
V33_ROOT = HERE.parent.parent / "v33"
for directory in (
    V44_ROOT,
    V43_ROOT,
    V41_ROOT,
    V34_ROOT,
    V35_ROOT,
    V42_ROOT,
    V33_ROOT,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from controlled_provider import (  # noqa: E402
    ControlledDecisionProvider,
    DecisionPortError,
)
from life_engine import run_life_simulation  # noqa: E402
from preview_archive import seed_preview  # noqa: E402
import run_rehearsal  # noqa: E402
from schema_preflight import validate_candidate_against_schema  # noqa: E402
from wire_fixtures import (  # noqa: E402
    DecisionReviewWireFixture,
    SchemaPreflightDecisionGenerator,
)
from workbench_runtime import WorkbenchRuntime  # noqa: E402


class SchemaPreflightTests(unittest.TestCase):
    def test_schema_validator_reports_exact_structural_paths(self) -> None:
        schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": "urn:test",
            "type": "object",
            "additionalProperties": False,
            "required": ["action", "items"],
            "properties": {
                "action": {"enum": ["ask"]},
                "items": {
                    "type": "array",
                    "minItems": 1,
                    "uniqueItems": True,
                    "items": {"type": "string", "pattern": "^[A-Z]+$"},
                },
            },
            "allOf": [{
                "if": {
                    "properties": {"action": {"const": "ask"}},
                    "required": ["action"],
                },
                "then": {
                    "properties": {"extra": {"const": False}},
                },
            }],
        }
        valid = validate_candidate_against_schema(
            {"action": "ask", "items": ["ABC"]},
            schema,
        )
        self.assertTrue(valid["accepted"])
        invalid = validate_candidate_against_schema(
            {"action": "bad", "items": ["abc", "abc"], "extra": True},
            schema,
        )
        self.assertFalse(invalid["accepted"])
        details = {
            (item["path"], item["keyword"])
            for item in invalid["issues"]
        }
        self.assertIn(("action", "enum"), details)
        self.assertIn(("items[0]", "pattern"), details)
        self.assertIn(("items[1]", "uniqueItems"), details)
        self.assertIn(("extra", "additionalProperties"), details)
        conditional = validate_candidate_against_schema(
            {"action": "ask", "items": ["ABC"], "extra": True},
            schema,
        )
        conditional_details = {
            (item["path"], item["keyword"])
            for item in conditional["issues"]
        }
        self.assertIn(("extra", "const"), conditional_details)


class DecisionWireFailureTests(unittest.TestCase):
    def test_bad_candidate_fails_local_schema_before_any_review_call(self) -> None:
        def break_action(raw: str) -> str:
            candidate = json.loads(raw)
            candidate["action"] = "not_in_action_enum"
            return json.dumps(
                candidate,
                ensure_ascii=False,
                separators=(",", ":"),
            )

        generator = SchemaPreflightDecisionGenerator(
            candidate_transform=break_action,
        )
        reviewer = DecisionReviewWireFixture()
        provider = ControlledDecisionProvider(
            generator,
            reviewer,
            allow_external_model_calls=False,
        )
        case = run_rehearsal._selected_case()
        with self.assertRaises(Exception) as caught:
            run_life_simulation(case, provider=provider)
        cause = caught.exception.__cause__
        self.assertIsInstance(cause, DecisionPortError)
        self.assertEqual(cause.code, "DECISION_SCHEMA_PREFLIGHT_FAILED")
        self.assertEqual(generator.snapshot()["generation_calls"], 1)
        self.assertEqual(reviewer.snapshot()["review_calls"], 0)
        self.assertEqual(generator.snapshot()["external_model_calls"], 0)


class RehearsalAndFreezeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = run_rehearsal.run_offline_rehearsal()
        cls.rehearsal = cls.result["rehearsal"]
        cls.case = cls.result["prepared_case"]
        cls.freeze = run_rehearsal.build_freeze(cls.result)

    def test_single_case_full_chain_runs_without_network(self) -> None:
        original_connect = socket.socket.connect
        original_create = socket.create_connection

        def denied(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("network access is forbidden")

        socket.socket.connect = denied  # type: ignore[method-assign]
        socket.create_connection = denied  # type: ignore[assignment]
        try:
            result = run_rehearsal.run_offline_rehearsal()
        finally:
            socket.socket.connect = original_connect  # type: ignore[method-assign]
            socket.create_connection = original_create  # type: ignore[assignment]
        rehearsal = result["rehearsal"]
        self.assertEqual(rehearsal["decision"]["accepted_count"], 7)
        self.assertEqual(rehearsal["expression"]["accepted_count"], 7)
        self.assertEqual(rehearsal["life"]["counts"]["timeline_entries"], 16)
        self.assertEqual(rehearsal["external_model_calls"], 0)
        self.assertFalse(rehearsal["real_model_output"])
        self.assertTrue(rehearsal["decision"]["schema_preflight_before_scripted_review"])
        generator = rehearsal["decision"]["ports"]["generator"]
        reviewer = rehearsal["decision"]["ports"]["reviewer"]
        self.assertEqual(generator["generation_calls"], 7)
        self.assertEqual(reviewer["review_calls"], 7)
        self.assertEqual(generator["local_schema_preflight_calls"], 7)
        self.assertEqual(generator["frozen_parser_checked_calls"], 7)
        self.assertFalse(generator["native_json_schema_sent"])
        self.assertEqual(generator["response_format_used"], "json_object")

    def test_plan_is_bounded_and_never_claims_authorization(self) -> None:
        plan = self.result["plan"]
        self.assertEqual(plan["planned_max_decisions"], 8)
        self.assertEqual(plan["max_external_model_calls"], 32)
        self.assertEqual(plan["combined_conservative_reservation_cny"], "14.259456")
        self.assertEqual(plan["program_hard_cap_cny"], "15.00")
        self.assertFalse(plan["real_authorization_granted"])
        self.assertFalse(plan["automatic_retry_allowed"])
        self.assertFalse(plan["repair_or_rewrite_allowed"])
        self.assertFalse(plan["saved_key_read"])
        proposal = run_rehearsal.authorization_proposal(self.freeze)
        self.assertFalse(proposal["real_authorization_granted"])
        self.assertIn("等待负责人另行明确批准", proposal["decision"])

    def test_freeze_detects_source_or_record_drift(self) -> None:
        verification = run_rehearsal.verify_freeze(self.freeze)
        self.assertTrue(verification["ok"])
        tampered = deepcopy(self.freeze)
        tampered["plan"]["program_hard_cap_cny"] = "99.00"
        with self.assertRaises(run_rehearsal.RehearsalError) as caught:
            run_rehearsal.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "V44_FREEZE_DRIFT")

    def test_prepared_case_reopens_in_v43_without_executing_agents(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v44-preview-") as temporary:
            database = Path(temporary) / "preview.sqlite3"
            seeded = seed_preview(database, self.case)
            runtime = WorkbenchRuntime(database)
            state = runtime.state()
            self.assertEqual(state["case_count"], 1)
            self.assertEqual(state["cases"][0]["case_id"], "V34LIFE-A")
            restored = runtime.case("V34LIFE-A")
            self.assertEqual(len(restored["timeline"]), 16)
            self.assertEqual(runtime.case("V34LIFE-A"), self.case)
            integrity = runtime.integrity()
            self.assertTrue(integrity["ok"])
            self.assertFalse(integrity["integrity"]["executes_agents"])
            replay = runtime.replay("V34LIFE-A")
            self.assertEqual(len(replay["replay"]["steps"]), 16)
            self.assertEqual(replay["external_model_calls"], 0)
            self.assertEqual(seeded["case_count"], 1)


if __name__ == "__main__":
    unittest.main()
