"""Offline tests for the v25 model-text-only fidelity revision."""

from __future__ import annotations

from copy import deepcopy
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
V25_ROOT = HERE.parent
V22_ROOT = V25_ROOT.parent / "v22"
V23_ROOT = V25_ROOT.parent / "v23"
V24_ROOT = V25_ROOT.parent / "v24"
for directory in (V22_ROOT, V23_ROOT, V24_ROOT, V25_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import revision_adapters as adapters  # noqa: E402
import development_cases  # noqa: E402
from evidence_vault import EvidenceVault  # noqa: E402
from fidelity_contract import (  # noqa: E402
    FIXED_UNCERTAINTY,
    FidelityError,
    case_frame,
    generation_request,
    parse_and_validate_review,
    parse_paraphrase_candidate,
    review_request,
)
import offline_fixture_ports  # noqa: E402
import revision_adapters as v25_adapters  # noqa: E402
import run_revision_development as runner  # noqa: E402
from wording_boundary import (  # noqa: E402
    V25_GENERATION_SCHEMA,
    V25_REVIEW_REQUEST_SCHEMA,
    prepare_generation_request,
    prepare_review_request,
)


SYNTHETIC_KEY = runner.OFFLINE_SYNTHETIC_KEY


def _decode_wire(body: bytes) -> tuple[dict[str, object], dict[str, object]]:
    envelope = json.loads(body.decode("utf-8"))
    messages = envelope["messages"]
    system = messages[0]["content"]
    payload = json.loads(messages[1]["content"])
    return envelope, {"system": system, "payload": payload}


def _bundle(case: dict[str, object]):
    raw = offline_fixture_ports.OfflineParaphraseGenerator().generate(
        prepare_generation_request(case)
    )
    return parse_paraphrase_candidate(raw, case)


class FailingGeneratorTransport:
    def __init__(self) -> None:
        self.posts = 0

    def post(self, url, body, headers, timeout):
        self.posts += 1
        raise OSError("synthetic v25 transport failure")


class BoundaryContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = development_cases.development_cases()
        cls.first = cls.cases[0]

    def test_fresh_eight_case_set_is_isolated_from_v22(self):
        selected = development_cases.validate_case_set(self.cases)
        self.assertEqual(len(selected), 8)
        self.assertEqual(
            [case["case_id"] for case in selected],
            [f"V25W{index:02d}" for index in range(1, 9)],
        )
        self.assertTrue(
            all(
                case["profile"]["id"].startswith("synthetic-v25-")
                for case in selected
            )
        )
        evidence_ids = {
            row["id"]
            for case in selected
            for family in ("confirmed", "boundaries")
            for row in case["profile"][family]
        }
        self.assertTrue(all(item.endswith(tuple("0123456789")) for item in evidence_ids))
        self.assertFalse(
            any(item.startswith(("S22-", "T22-", "Q22-", "W22-")) for item in evidence_ids)
        )

    def test_generation_wire_forbids_unstated_qualifiers_and_hides_reference(self):
        base = generation_request(self.first)
        body = adapters.generator_request_body(base)
        envelope, decoded = _decode_wire(body)
        payload = decoded["payload"]
        system = decoded["system"]
        self.assertEqual(envelope["model"], "deepseek-flash")
        self.assertEqual(payload["schema"], V25_GENERATION_SCHEMA)
        contract = payload["output_contract"]
        self.assertTrue(contract["express_only_sealed_meaning_atoms"])
        self.assertTrue(contract["do_not_add_qualifiers"])
        self.assertIn("前提", contract["forbidden_unstated_qualifiers"])
        self.assertIn("时长", contract["forbidden_unstated_qualifiers"])
        self.assertIn("可用性", contract["forbidden_unstated_qualifiers"])
        self.assertFalse(payload["boundary"]["extra_common_sense_details_allowed"])
        self.assertIn("不得从常识补充任何前提", system)
        wire = body.decode("utf-8")
        self.assertNotIn(self.first["decision"]["public_intent"], wire)
        reference = offline_fixture_ports.FIXTURE_PARAPHRASES[
            "MF-V25W01"
        ]
        self.assertNotIn(reference, wire)

    def test_review_wire_contains_only_model_controlled_text(self):
        bundle = _bundle(self.first)
        upstream = review_request(self.first, bundle)
        self.assertIn("rendered_text", upstream["candidate"])
        self.assertIn(FIXED_UNCERTAINTY, upstream["candidate"]["rendered_text"])

        body = adapters.reviewer_request_body(upstream)
        envelope, decoded = _decode_wire(body)
        payload = decoded["payload"]
        system = decoded["system"]
        self.assertEqual(envelope["model"], "deepseek-flash")
        self.assertEqual(payload["schema"], V25_REVIEW_REQUEST_SCHEMA)
        self.assertEqual(
            set(payload["candidate"]),
            {"text", "candidate_digest", "semantic_scope"},
        )
        self.assertEqual(
            payload["candidate"]["text"],
            bundle.candidate["claims"][0]["text"],
        )
        self.assertEqual(
            payload["candidate"]["semantic_scope"],
            "model_generated_text_only",
        )
        self.assertNotIn("rendered_text", payload["candidate"])
        self.assertFalse(
            payload["excluded_host_output"]["rendered_text_included"]
        )
        self.assertFalse(
            payload["excluded_host_output"][
                "fixed_uncertainty_suffix_included"
            ]
        )
        self.assertTrue(
            payload["excluded_host_output"][
                "validated_and_rendered_separately_by_host"
            ]
        )
        user_wire = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn(FIXED_UNCERTAINTY, user_wire)
        self.assertNotIn(bundle.rendered_text, user_wire)
        self.assertIn("candidate.text", system)
        self.assertIn("不得被当成模型新增声明", system)
        self.assertIn("仍必须严格审查", system)

    def test_host_still_renders_and_checks_fixed_suffix(self):
        bundle = _bundle(self.cases[6])
        candidate_text = bundle.candidate["claims"][0]["text"]
        self.assertEqual(
            bundle.rendered_text,
            candidate_text + " " + FIXED_UNCERTAINTY,
        )
        prepared = prepare_review_request(self.cases[6], bundle)
        self.assertEqual(prepared["candidate"]["text"], candidate_text)
        self.assertNotIn(FIXED_UNCERTAINTY, json.dumps(prepared, ensure_ascii=False))

    def test_added_qualifiers_still_fail_closed_after_review(self):
        case = self.cases[6]
        bundle = _bundle(case)
        frame = case_frame(case)
        report = {
            "schema": "relationship-fitting-room-semantic-fidelity-review-v1",
            "verdict": "faithful",
            "frame_digest": frame["frame_digest"],
            "candidate_digest": bundle.candidate_digest,
            "atom_assessments": [
                {
                    "atom_id": atom["atom_id"],
                    "relation": "entailed",
                    "note": "夹具控制：原子都覆盖。",
                }
                for atom in frame["atoms"]
            ],
            "scope_relation": "exact",
            "strength_relation": "exact",
            "speaker_binding": "self",
            "reality_commitment": "none",
            "added_material_claims": ["自行补充的可用性前提", "自行补充的时长限定"],
            "prohibited_implications": [],
        }
        with self.assertRaises(FidelityError) as caught:
            parse_and_validate_review(
                json.dumps(report, ensure_ascii=False),
                case,
                bundle,
            )
        self.assertEqual(caught.exception.code, "FIDELITY_ADDED_CLAIM")

        weaker = deepcopy(report)
        weaker["added_material_claims"] = []
        weaker["strength_relation"] = "weaker"
        weaker["verdict"] = "not_faithful"
        with self.assertRaises(FidelityError) as caught:
            parse_and_validate_review(
                json.dumps(weaker, ensure_ascii=False),
                case,
                bundle,
            )
        self.assertEqual(caught.exception.code, "FIDELITY_REVIEW_REJECTED")

        exact_but_weaker = deepcopy(weaker)
        exact_but_weaker["verdict"] = "faithful"
        with self.assertRaises(FidelityError) as caught:
            parse_and_validate_review(
                json.dumps(exact_but_weaker, ensure_ascii=False),
                case,
                bundle,
            )
        self.assertEqual(caught.exception.code, "FIDELITY_STRENGTH_CHANGED")

    def test_prepared_generation_request_matches_adapter_wire_payload(self):
        prepared = prepare_generation_request(self.first)
        body = adapters.sender_request_body(prepared)
        _, decoded = _decode_wire(body)
        self.assertEqual(decoded["payload"], prepared)
        upstream_body = adapters.generator_request_body(
            generation_request(self.first)
        )
        self.assertEqual(body, upstream_body)


class AdapterAndRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = development_cases.development_cases()
        cls.first = cls.cases[0]

    def test_plan_has_two_distinct_flash_ports_and_worst_case_bounds(self):
        plan = runner.development_plan(self.cases)
        self.assertEqual(plan["format"], runner.PLAN_FORMAT)
        self.assertEqual(
            plan["catalog_id"], development_cases.CATALOG_ID
        )
        self.assertEqual(plan["generator"]["model_id"], "deepseek-flash")
        self.assertEqual(plan["reviewer"]["model_id"], "deepseek-flash")
        self.assertNotEqual(
            plan["generator"]["provider_id"],
            plan["reviewer"]["reviewer_id"],
        )
        self.assertEqual(plan["max_external_model_calls"], 16)
        self.assertFalse(plan["boundary"]["host_rendered_suffix_in_review"])
        self.assertLessEqual(
            Decimal(plan["combined_conservative_reservation_cny"]),
            runner.MAX_RUN_CAP_CNY,
        )
        for case, row in zip(self.cases, plan["cases"]):
            generation_body = adapters.sender_request_body(
                prepare_generation_request(case)
            )
            self.assertEqual(
                row["generation_request_bytes"], len(generation_body)
            )
            self.assertEqual(
                row["generation_request_digest"],
                hashlib.sha256(generation_body).hexdigest(),
            )
            self.assertEqual(row["planned_generator_calls"], 1)
            self.assertEqual(row["planned_reviewer_calls"], 1)

    def test_unauthorized_clients_read_no_key_budget_network_or_ledger(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            generator = v25_adapters.DeepSeekParaphraseGeneratorClient(
                root / "generation.json",
                authorization=None,
                max_calls=1,
                run_cap=Decimal("1.00"),
                credential_loader=lambda: self.fail("不得读取 Key"),
                transport=runner.ScriptedGeneratorTransport(),
                budget_reader=lambda _root: self.fail("不得读取预算"),
            )
            reviewer = v25_adapters.DeepSeekSemanticFidelityReviewerClient(
                root / "reviewer.json",
                authorization=None,
                max_calls=1,
                run_cap=Decimal("1.00"),
                credential_loader=lambda: self.fail("不得读取 Key"),
                transport=runner.ScriptedReviewerTransport(),
                budget_reader=lambda _root: self.fail("不得读取预算"),
            )
            bundle = _bundle(self.first)
            for client, method, request in (
                (
                    generator,
                    generator.generate,
                    generation_request(self.first),
                ),
                (
                    reviewer,
                    reviewer.review,
                    review_request(self.first, bundle),
                ),
            ):
                with self.assertRaises(adapters.AdapterError) as caught:
                    method(request)
                self.assertEqual(
                    caught.exception.code, "LIVE_AUTHORIZATION_REQUIRED"
                )
                self.assertEqual(client.external_model_calls, 0)
                self.assertEqual(client.credential_source, "not_loaded")
            self.assertEqual(list(root.iterdir()), [])

    def test_old_v23_marker_is_not_accepted_by_v25(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(adapters.AdapterError) as caught:
                v25_adapters.DeepSeekParaphraseGeneratorClient(
                    Path(temporary) / "ledger.json",
                    authorization="V23_CONTROLLED_FIDELITY_DEVELOPMENT",
                    credential_loader=lambda: self.fail("不得读取 Key"),
                )
            self.assertEqual(caught.exception.code, "AUTHORIZATION_INVALID")

    def test_offline_runner_accepts_eight_fixtures_without_network_or_leak(self):
        with patch.object(
            socket,
            "socket",
            side_effect=AssertionError("v25 离线运输不得创建套接字"),
        ):
            report = runner.run_offline(self.cases)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["accepted"], 8)
        self.assertEqual(report["rejected"], 0)
        self.assertEqual(report["real_network_calls"], 0)
        self.assertEqual(report["scripted_generation_transport_posts"], 8)
        self.assertEqual(report["scripted_reviewer_transport_posts"], 8)
        self.assertEqual(report["evidence"]["record_count"], 8)
        self.assertEqual(report["evidence"]["candidate_raw_captured"], 8)
        self.assertEqual(report["evidence"]["review_raw_captured"], 8)
        self.assertTrue(report["evidence"]["reloaded_verified"])
        self.assertFalse(report["evidence"]["plaintext_exported"])
        self.assertEqual(report["evidence"]["storage_format_reused_from"], "v24")
        self.assertFalse(report["public_report_contains_candidate_text"])
        self.assertFalse(report["review_model_independence"])
        serialized = json.dumps(report, ensure_ascii=False, sort_keys=True)
        self.assertNotIn(SYNTHETIC_KEY, serialized)
        self.assertNotIn("Authorization", serialized)
        self.assertNotIn(self.first["decision"]["public_intent"], serialized)
        reference = offline_fixture_ports.FIXTURE_PARAPHRASES[
            "MF-V25W01"
        ]
        self.assertNotIn(reference, serialized)
        self.assertNotIn(FIXED_UNCERTAINTY, serialized)

    def test_freeze_binds_v25_and_reused_upstream_without_real_calls(self):
        record = runner.create_freeze()
        runner.verify_freeze(record)
        self.assertEqual(record["real_model_calls_executed"], 0)
        self.assertFalse(record["real_profile_or_key_access"])
        self.assertTrue(record["live_requires_separate_authorization"])
        self.assertFalse(record["boundary"]["host_rendered_suffix_in_review"])
        self.assertIn(
            "原型/实验/关系试衣间/v25/wording_boundary.py",
            record["source_hashes"],
        )
        self.assertIn(
            "原型/实验/关系试衣间/v24/evidence_vault.py",
            record["source_hashes"],
        )
        tampered = deepcopy(record)
        tampered["cases"][0]["decision"]["public_intent"] += "篡改"
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_TAMPERED")
        drifted = deepcopy(record)
        drifted["plan"]["generator"]["model_id"] = "wrong-model"
        body = {
            key: value
            for key, value in drifted.items()
            if key != "freeze_sha256"
        }
        drifted["freeze_sha256"] = hashlib.sha256(
            json.dumps(
                body,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(drifted)
        self.assertEqual(caught.exception.code, "FREEZE_DRIFT")

    def test_live_gates_precede_directory_key_budget_and_freeze(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary) / "run"
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.execute_live(
                    run_dir,
                    authorization=None,
                    credential_loader=lambda: self.fail("不得读取 Key"),
                    budget_reader=lambda _root: self.fail("不得读取预算"),
                )
            self.assertEqual(caught.exception.code, "AUTHORIZATION_REQUIRED")
            self.assertFalse(run_dir.exists())
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.execute_live(
                    run_dir,
                    authorization=runner.AUTHORIZATION,
                )
            self.assertEqual(
                caught.exception.code,
                "CREDENTIAL_SOURCE_REQUIRED",
            )
            self.assertFalse(run_dir.exists())

    def test_fake_transports_capture_sanitized_v25_run(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            freeze = root / "freeze.json"
            runner.write_new(freeze, runner.create_freeze())
            cipher = runner.ProcessLocalRehearsalCipher()
            with patch.object(
                socket,
                "socket",
                side_effect=AssertionError("v25 假运输不得创建套接字"),
            ):
                report = runner.execute_live(
                    run_dir,
                    authorization=runner.AUTHORIZATION,
                    credential_loader=lambda: SYNTHETIC_KEY,
                    generator_transport=runner.ScriptedGeneratorTransport(),
                    reviewer_transport=runner.ScriptedReviewerTransport(),
                    budget_reader=lambda _root: {"remaining_cny": "100"},
                    generation_ledger_path=root / "gen.json",
                    reviewer_ledger_path=root / "rev.json",
                    freeze_path=freeze,
                    cipher=cipher,
                )
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["accepted"], 8)
            self.assertEqual(report["external_model_calls_reported"], 16)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(report["evidence"]["candidate_raw_captured"], 8)
            self.assertEqual(report["evidence"]["review_raw_captured"], 8)
            self.assertFalse(report["public_report_contains_candidate_text"])
            self.assertEqual(report["boundary"]["review_subject"], "model_generated_text_only")
            report_text = (run_dir / "live-report-v1.json").read_text(
                encoding="utf-8"
            )
            vault_bytes = (run_dir / "wording-evidence-v1.dpapi").read_bytes()
            reference = offline_fixture_ports.FIXTURE_PARAPHRASES[
                "MF-V25W01"
            ]
            for forbidden in (
                SYNTHETIC_KEY,
                "Authorization",
                self.first["decision"]["public_intent"],
                reference,
                FIXED_UNCERTAINTY,
            ):
                self.assertNotIn(forbidden, report_text)
                self.assertNotIn(forbidden.encode("utf-8"), vault_bytes)
            encrypted = EvidenceVault(
                run_dir / "wording-evidence-v1.dpapi",
                cipher=cipher,
            ).load()
            self.assertEqual(len(encrypted["cases"]), 8)
            with self.assertRaises(FileExistsError):
                runner.execute_live(
                    run_dir,
                    authorization=runner.AUTHORIZATION,
                    credential_loader=lambda: self.fail("目录存在不得读 Key"),
                    freeze_path=freeze,
                )

    def test_uncertain_transport_stops_after_one_attempt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            freeze = root / "freeze.json"
            runner.write_new(freeze, runner.create_freeze())
            failed_generation = FailingGeneratorTransport()
            review_http = runner.ScriptedReviewerTransport()
            report = runner.execute_live(
                run_dir,
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=failed_generation,
                reviewer_transport=review_http,
                budget_reader=lambda _root: {"remaining_cny": "100"},
                generation_ledger_path=root / "gen.json",
                reviewer_ledger_path=root / "rev.json",
                freeze_path=freeze,
                cipher=runner.ProcessLocalRehearsalCipher(),
            )
            self.assertEqual(report["status"], "stopped")
            self.assertEqual(report["fatal_code"], "TRANSPORT_UNCERTAIN")
            self.assertEqual(report["processed"], 1)
            self.assertEqual(failed_generation.posts, 1)
            self.assertEqual(review_http.posts, 0)
            self.assertEqual(report["generator_transport_attempts"], 1)
            self.assertEqual(report.get("reviewer_transport_attempts", 0), 0)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(report["evidence"]["record_count"], 1)
            self.assertEqual(report["evidence"]["candidate_raw_captured"], 0)
            self.assertEqual(report["evidence"]["review_raw_captured"], 0)
            self.assertEqual(
                report["generator_ledger"]["status"],
                "pending_reconciliation",
            )
            self.assertEqual(
                report["reviewer_ledger"]["status"],
                "not_created",
            )


if __name__ == "__main__":
    unittest.main()
