"""Offline contract, strict-parser and fake-transport tests for v40."""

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
V40_ROOT = HERE.parent
if str(V40_ROOT) not in sys.path:
    sys.path.insert(0, str(V40_ROOT))

import cases as v40_cases  # noqa: E402
from contracts import BasisCitation, DecisionContext  # noqa: E402
from controlled_provider import ControlledDecisionProvider  # noqa: E402
import decision_contract  # noqa: E402
from decision_contract import (  # noqa: E402
    DecisionContractError,
    candidate_from_draft,
    generation_request,
    parse_decision_candidate,
)
from engine import DecisionEngineError, run_negotiation  # noqa: E402
import natural_adapters  # noqa: E402
from offline_ports import (  # noqa: E402
    OfflineDecisionGenerator,
    OfflineDecisionReviewer,
)
import run_decision_development as full_runner  # noqa: E402
import run_decision_smoke as runner  # noqa: E402


SYNTHETIC_KEY = "sk-v40-offline-fixture-00000001"
BASIS_KEYS = [
    "source_kind",
    "source_id",
    "epistemic_status",
    "statement",
]


def _context(case_id: str = "V40D01", *, history=()) -> DecisionContext:
    case = next(
        item
        for item in v40_cases.build_cases()
        if item.scenario.scenario_id == case_id
    )
    actor_id = case.scenario.participant_order[0]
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
    provider_id = "test-v40-static-generator"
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


class V40ContractAndSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.freeze = runner.create_freeze()

    def _write_freeze(self, root: Path) -> Path:
        path = root / "freeze-v1.json"
        full_runner.write_new(path, self.freeze)
        return path

    def test_plan_is_one_action_with_dynamic_v40_bounds(self) -> None:
        plan = self.freeze["plan"]
        self.assertEqual(self.freeze["authorization_marker"], runner.AUTHORIZATION)
        self.assertEqual(
            runner.AUTHORIZATION,
            "V40_MINIMAL_DECISION_SMOKE",
        )
        self.assertEqual(
            natural_adapters.AUTHORIZATION,
            "V40_CONTROLLED_AUTONOMOUS_DECISION",
        )
        self.assertEqual(plan["case_count"], 1)
        self.assertEqual(plan["case_id"], "V40D01")
        self.assertEqual(plan["planned_max_decisions"], 1)
        self.assertEqual(plan["planned_max_generator_calls"], 1)
        self.assertEqual(plan["planned_max_reviewer_calls"], 1)
        self.assertEqual(plan["max_external_model_calls"], 2)
        self.assertEqual(plan["generator_request_upper_bound_bytes"], 39_877)
        self.assertEqual(plan["reviewer_request_upper_bound_bytes"], 48_720)
        self.assertEqual(
            plan["generator"]["provider_id"],
            "v40-autonomous-decision-deepseek-flash-generator",
        )
        self.assertEqual(
            plan["reviewer"]["reviewer_id"],
            "v40-autonomous-decision-deepseek-flash-reviewer",
        )
        self.assertEqual(plan["generator"]["model_id"], "deepseek-flash")
        self.assertEqual(plan["reviewer"]["model_id"], "deepseek-flash")
        self.assertEqual(
            Decimal(plan["generator"]["conservative_reservation_cny"]),
            Decimal("0.296862"),
        )
        self.assertEqual(
            Decimal(plan["reviewer"]["conservative_reservation_cny"]),
            Decimal("0.329184"),
        )
        self.assertEqual(
            Decimal(plan["combined_conservative_reservation_cny"]),
            Decimal("0.626046"),
        )
        self.assertTrue(
            plan["reviewer"]["only_called_after_candidate_parse"]
        )
        self.assertFalse(plan["boundary"]["full_case_completion_claimed"])
        self.assertEqual(self.freeze["real_model_calls_executed"], 0)

    def test_model_visible_contract_and_prompt_explain_exact_basis(self) -> None:
        request = generation_request(_context())
        contract = request["output_contract"]
        self.assertNotIn("basis_sources", contract)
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
        self.assertEqual(user_request["output_contract"]["basis"], basis)
        self.assertLessEqual(len(body), 39_877)

    def test_request_rebuild_rejects_tampered_basis_contract(self) -> None:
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

    def test_offline_smoke_is_network_free_and_stops_after_one_action(self) -> None:
        def forbidden(*args, **kwargs):
            raise AssertionError("v40 offline smoke must not open sockets")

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
        self.assertNotIn("v40_freeze_sha256", report)

    def test_host_still_rejects_rewritten_basis_after_scripted_review(self) -> None:
        case = runner._single_case()
        context = _context("V40D01")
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

    def test_full_v40_offline_compatibility_still_passes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="dorm-v40-test-") as temporary:
            cipher = full_runner.ProcessLocalRehearsalCipher()
            full_freeze = full_runner.create_freeze()
            self.assertEqual(
                full_freeze["plan"]["generator"]["max_calls"],
                24,
            )
            self.assertEqual(
                full_freeze["plan"]["combined_conservative_reservation_cny"],
                "15.025104",
            )
            self.assertEqual(
                full_freeze["plan"]["combined_run_cap_cny"],
                "16.00",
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
        relationship = V40_ROOT.parent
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
        }
        for path, digest in expected.items():
            with self.subTest(path=str(path)):
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                    digest,
                )


if __name__ == "__main__":
    unittest.main()
