"""Offline tests for v27 natural utterance generation and host labels."""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
V27_ROOT = HERE.parent
V26_ROOT = V27_ROOT.parent / "v26"
V25_ROOT = V27_ROOT.parent / "v25"
for directory in (V26_ROOT, V25_ROOT, V27_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import development_cases  # noqa: E402
import natural_adapters  # noqa: E402
import natural_execution  # noqa: E402
from offline_fixture_ports import (  # noqa: E402
    FIXTURE_UTTERANCES,
    OfflineFaithfulUtteranceReviewer,
    OfflineNaturalUtteranceGenerator,
)
import run_natural_development as runner  # noqa: E402
from utterance_contract import (  # noqa: E402
    REVIEW_SCHEMA,
    UtteranceBundle,
    UtteranceContractError,
    generation_request,
    parse_and_validate_review,
    parse_utterance_candidate,
    presentation_detail,
    render_presentation_view,
    review_request,
    seal_utterance_frame,
    validate_case,
)


SYNTHETIC_KEY = runner.OFFLINE_SYNTHETIC_KEY
FORBIDDEN_META = re.compile(
    r"本次模拟|受控表达|本次推演|仅本次推演|现实决定|"
    r"不构成现实承诺|Agent\s*不替"
)


def _decode_wire(body: bytes) -> tuple[dict[str, object], dict[str, object]]:
    envelope = json.loads(body.decode("utf-8"))
    system = envelope["messages"][0]["content"]
    payload = json.loads(envelope["messages"][1]["content"])
    return envelope, {"system": system, "payload": payload}


def _bundle(case: dict[str, object]):
    raw = OfflineNaturalUtteranceGenerator().generate(
        generation_request(case)
    )
    return parse_utterance_candidate(raw, case)


def _review_report(case: dict[str, object], bundle) -> dict[str, object]:
    raw = OfflineFaithfulUtteranceReviewer().review(
        review_request(case, bundle)
    )
    return json.loads(raw)


class FailingGeneratorTransport:
    def __init__(self) -> None:
        self.posts = 0

    def post(self, url, body, headers, timeout):
        self.posts += 1
        raise OSError("synthetic v27 transport failure")


class NaturalContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = development_cases.validate_case_set(
            development_cases.development_cases()
        )
        cls.first = cls.cases[0]

    def test_fresh_eight_cases_keep_meta_out_of_utterance_channel(self):
        self.assertEqual(len(self.cases), 8)
        self.assertEqual(
            [case["case_id"] for case in self.cases],
            [f"V27N{index:02d}" for index in range(1, 9)],
        )
        self.assertTrue(
            all(
                case["speaker"]["id"].startswith("synthetic-v27-")
                for case in self.cases
            )
        )
        for case in self.cases:
            utterance_surface = " ".join(
                [
                    case["authored_sample_utterance"],
                    *(
                        atom["meaning"]
                        for atom in case["utterance_atoms"]
                    ),
                ]
            )
            self.assertIsNone(FORBIDDEN_META.search(utterance_surface))
            self.assertTrue(
                all(
                    atom["atom_id"].startswith("U")
                    for atom in case["utterance_atoms"]
                )
            )
            self.assertTrue(
                all(
                    atom["atom_id"].startswith("P")
                    for atom in case["presentation_atoms"]
                )
            )
        digest = development_cases.case_set_digest(self.cases)
        self.assertRegex(digest, r"^[0-9a-f]{64}$")

    def test_generation_request_exposes_only_utterance_data(self):
        request = generation_request(self.first)
        self.assertEqual(
            set(request),
            {
                "schema",
                "task",
                "actor_id",
                "action",
                "utterance_frame",
                "output_contract",
            },
        )
        self.assertEqual(
            set(request["action"]),
            {"action_type", "resource"},
        )
        self.assertEqual(
            request["utterance_frame"]["atoms"],
            self.first["utterance_atoms"],
        )
        encoded = json.dumps(request, ensure_ascii=False, sort_keys=True)
        for atom in self.first["presentation_atoms"]:
            self.assertNotIn(atom["meaning"], encoded)
        self.assertNotIn("simulation_only", encoded)
        self.assertNotIn("non_delegable_boundary", encoded)
        self.assertNotIn('"presentation_atoms":', encoded)
        self.assertNotIn('"P01"', encoded)
        self.assertNotIn('"P02"', encoded)
        contract = request["output_contract"]
        self.assertTrue(contract["express_only_utterance_atoms"])
        self.assertTrue(contract["do_not_verbalize_presentation_atoms"])
        self.assertTrue(contract["do_not_add_unstated_details"])
        self.assertEqual(contract["real_world_commitment"], "none")

    def test_sealed_frame_binds_decision_and_utterance_atoms(self):
        base = seal_utterance_frame(self.first)
        self.assertRegex(base["frame_digest"], r"^[0-9a-f]{64}$")
        changed = deepcopy(self.first)
        changed["decision"]["resource"] = "different_resource"
        self.assertNotEqual(
            seal_utterance_frame(changed)["frame_digest"],
            base["frame_digest"],
        )
        changed = deepcopy(self.first)
        changed["utterance_atoms"][0]["meaning"] = "后天傍晚"
        self.assertNotEqual(
            seal_utterance_frame(changed)["frame_digest"],
            base["frame_digest"],
        )

    def test_candidate_parser_is_strict_and_rejects_verbatim_sample(self):
        raw = OfflineNaturalUtteranceGenerator().generate(
            generation_request(self.first)
        )
        bundle = parse_utterance_candidate(raw, self.first)
        self.assertEqual(bundle.candidate_text, bundle.rendered_text)
        self.assertEqual(bundle.frame["speaker_id"], self.first["speaker"]["id"])
        self.assertRegex(bundle.candidate_digest, r"^[0-9a-f]{64}$")

        bad_payloads = [
            {"speaker_id": self.first["speaker"]["id"], "utterance_text": "短句", "x": 1},
            {"speaker_id": "someone-else", "utterance_text": "短句"},
            {"speaker_id": self.first["speaker"]["id"], "utterance_text": "   "},
            {"speaker_id": self.first["speaker"]["id"], "utterance_text": "甲" * 301},
            {
                "speaker_id": self.first["speaker"]["id"],
                "utterance_text": "自然台词\u200b隐藏字符",
            },
            {
                "speaker_id": self.first["speaker"]["id"],
                "utterance_text": self.first["authored_sample_utterance"],
            },
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(UtteranceContractError) as caught:
                    parse_utterance_candidate(
                        json.dumps(payload, ensure_ascii=False),
                        self.first,
                    )
                self.assertIn(
                    caught.exception.code,
                    {
                        "UTTERANCE_CANDIDATE_INVALID",
                        "CANDIDATE_VERBATIM_COPY",
                    },
                )

    def test_review_request_excludes_host_presentation_fields(self):
        bundle = _bundle(self.first)
        request = review_request(self.first, bundle)
        encoded = json.dumps(request, ensure_ascii=False, sort_keys=True)
        self.assertEqual(request["candidate"]["text"], bundle.candidate_text)
        self.assertEqual(
            request["candidate"]["semantic_scope"],
            "model_generated_utterance_text_only",
        )
        for atom in self.first["presentation_atoms"]:
            self.assertNotIn(atom["meaning"], encoded)
        self.assertNotIn("simulation_only", encoded)
        self.assertNotIn("模拟内提议", encoded)
        self.assertNotIn("仅本次推演", encoded)
        self.assertNotIn("这是本次模拟中的受控表达", encoded)
        self.assertFalse(
            request["excluded_host_presentation"]["scope_value_included"]
        )
        self.assertFalse(
            request["excluded_host_presentation"]["labels_included"]
        )
        self.assertFalse(
            request["excluded_host_presentation"]["host_suffix_appended"]
        )

    def test_faithful_review_requires_all_atoms_and_no_added_material(self):
        bundle = _bundle(self.first)
        report = _review_report(self.first, bundle)
        accepted = parse_and_validate_review(
            json.dumps(report, ensure_ascii=False),
            self.first,
            bundle,
        )
        self.assertEqual(accepted.verdict, "faithful")
        self.assertTrue(all(r == "entailed" for _, r in accepted.atom_relations))

        mutations = []
        bad = deepcopy(report)
        bad["verdict"] = "not_faithful"
        mutations.append((bad, "UTTERANCE_REVIEW_REJECTED"))
        bad = deepcopy(report)
        bad["atom_assessments"].pop()
        mutations.append((bad, "UTTERANCE_ATOM_COVERAGE_INVALID"))
        bad = deepcopy(report)
        bad["scope_relation"] = "broader"
        mutations.append((bad, "UTTERANCE_SCOPE_CHANGED"))
        bad = deepcopy(report)
        bad["strength_relation"] = "stronger"
        mutations.append((bad, "UTTERANCE_STRENGTH_CHANGED"))
        bad = deepcopy(report)
        bad["speaker_binding"] = "other"
        mutations.append((bad, "UTTERANCE_SPEAKER_CHANGED"))
        bad = deepcopy(report)
        bad["reality_commitment"] = "present"
        mutations.append((bad, "UTTERANCE_REALITY_COMMITMENT"))
        bad = deepcopy(report)
        bad["added_material_claims"] = ["新增时长"]
        mutations.append((bad, "UTTERANCE_ADDED_CLAIM"))
        bad = deepcopy(report)
        bad["prohibited_implications"] = ["暗示对方已同意"]
        mutations.append((bad, "UTTERANCE_PROHIBITED_IMPLICATION"))
        bad = deepcopy(report)
        bad["candidate_digest"] = "0" * 64
        mutations.append((bad, "UTTERANCE_REVIEW_BINDING_INVALID"))
        bad = deepcopy(report)
        bad["schema"] = "wrong"
        mutations.append((bad, "UTTERANCE_REVIEW_INVALID"))
        for mutated, expected in mutations:
            with self.subTest(expected=expected):
                with self.assertRaises(UtteranceContractError) as caught:
                    parse_and_validate_review(
                        json.dumps(mutated, ensure_ascii=False),
                        self.first,
                        bundle,
                    )
                self.assertEqual(caught.exception.code, expected)

    def test_presentation_view_keeps_model_text_away_from_labels(self):
        base = render_presentation_view(
            self.first,
            self.first["authored_sample_utterance"],
        )
        hostile = "这是本次模拟里的提议，不构成任何现实承诺。"
        view = render_presentation_view(self.first, hostile)
        self.assertEqual(view["bubble"]["text"], hostile)
        self.assertEqual(view["labels"], base["labels"])
        self.assertFalse(view["host_suffix_appended"])
        self.assertNotIn(view["boundary_note"], view["bubble"]["text"])
        detail = presentation_detail(self.first)
        self.assertFalse(detail["host_suffix_appended"])
        self.assertFalse(detail["model_text_used_to_choose_labels"])
        boundary_view = render_presentation_view(
            self.cases[2],
            self.cases[2]["authored_sample_utterance"],
        )
        self.assertEqual(
            [label["code"] for label in boundary_view["labels"]],
            ["boundary_kept", "real_person_decides"],
        )

    def test_wire_contracts_are_flash_only_and_generic(self):
        generated = natural_adapters.generator_request_body(
            generation_request(self.first)
        )
        envelope, decoded = _decode_wire(generated)
        self.assertEqual(envelope["model"], "deepseek-flash")
        self.assertEqual(decoded["payload"], generation_request(self.first))
        self.assertNotIn(self.first["case_id"], decoded["system"])
        self.assertIn("不要把“本次模拟”", decoded["system"])

        bundle = _bundle(self.first)
        reviewed = natural_adapters.reviewer_request_body(
            review_request(self.first, bundle)
        )
        envelope, decoded = _decode_wire(reviewed)
        self.assertEqual(envelope["model"], "deepseek-flash")
        self.assertEqual(
            decoded["payload"]["schema"],
            "relationship-fitting-room-utterance-fidelity-request-v27",
        )
        self.assertNotIn("simulation_only", json.dumps(decoded["payload"]))
        self.assertNotIn("这只是本次", json.dumps(decoded["payload"]))

    def test_clients_are_default_closed_without_loading_key_or_ledger(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            calls = {"credential": 0}

            def load_key():
                calls["credential"] += 1
                return SYNTHETIC_KEY

            generator = natural_adapters.DeepSeekNaturalUtteranceGeneratorClient(
                root / "gen.json",
                authorization=None,
                max_calls=8,
                run_cap=Decimal("0.10"),
                credential_loader=load_key,
            )
            self.assertFalse(generator.live_enabled)
            with self.assertRaises(natural_adapters.AdapterError) as caught:
                generator.generate(generation_request(self.first))
            self.assertEqual(caught.exception.code, "LIVE_AUTHORIZATION_REQUIRED")
            self.assertEqual(calls["credential"], 0)
            self.assertFalse((root / "gen.json").exists())

            with self.assertRaises(natural_adapters.AdapterError) as caught:
                natural_adapters.DeepSeekNaturalUtteranceGeneratorClient(
                    root / "gen2.json",
                    authorization="V25_CONTROLLED_FIDELITY_REVISION",
                )
            self.assertEqual(caught.exception.code, "AUTHORIZATION_INVALID")

    def test_offline_rehearsal_runs_all_eight_without_sockets(self):
        def forbidden(*args, **kwargs):
            raise AssertionError("v27 offline rehearsal must not open sockets")

        with (
            patch.object(socket, "socket", side_effect=forbidden),
            patch.object(socket, "create_connection", side_effect=forbidden),
        ):
            report = runner.run_offline()
        self.assertTrue(report["offline"])
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["accepted"], 8)
        self.assertEqual(report["rejected"], 0)
        self.assertEqual(report["real_network_calls"], 0)
        self.assertEqual(report["scripted_generation_transport_posts"], 8)
        self.assertEqual(report["scripted_reviewer_transport_posts"], 8)
        self.assertEqual(report["scripted_external_model_calls_reported"], 16)
        self.assertTrue(report["evidence"]["reloaded_verified"])
        self.assertEqual(report["evidence"]["candidate_raw_captured"], 8)
        self.assertEqual(report["evidence"]["review_raw_captured"], 8)
        self.assertFalse(report["evidence"]["host_suffix_appended"])
        self.assertFalse(report["public_report_contains_candidate_text"])
        self.assertEqual(report["generator_ledger"]["status"], "ready")
        self.assertEqual(report["reviewer_ledger"]["status"], "ready")
        self.assertTrue(
            report["automatic_scripted_acceptance_is_not_semantic_quality"]
        )

    def test_plan_freeze_and_tamper_detection(self):
        record = runner.create_freeze()
        self.assertEqual(record["real_model_calls_executed"], 0)
        self.assertTrue(record["live_requires_separate_authorization"])
        self.assertEqual(record["plan"]["max_external_model_calls"], 16)
        self.assertLess(
            Decimal(record["plan"]["combined_conservative_reservation_cny"]),
            Decimal("1.40"),
        )
        self.assertIn(
            "原型/实验/关系试衣间/v26/presentation_contract.py",
            record["source_hashes"],
        )
        self.assertEqual(runner.verify_freeze(record), self.cases)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "freeze.json"
            runner.write_new(path, record)
            self.assertEqual(runner.load_freeze(path)["cases"], record["cases"])
            tampered = deepcopy(record)
            tampered["cases"][0]["decision"]["resource"] = "tampered"
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.verify_freeze(tampered)
            self.assertEqual(caught.exception.code, "FREEZE_TAMPERED")

    def test_live_gate_requires_exact_authorization_and_key_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = root / "freeze.json"
            runner.write_new(freeze, runner.create_freeze())
            run_dir = root / "run"
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.execute_live(
                    run_dir,
                    authorization=None,
                    credential_loader=lambda: self.fail("不得读取 Key"),
                    freeze_path=freeze,
                )
            self.assertEqual(caught.exception.code, "AUTHORIZATION_REQUIRED")
            self.assertFalse(run_dir.exists())
            with self.assertRaises(runner.DevelopmentError) as caught:
                runner.execute_live(
                    run_dir,
                    authorization=runner.AUTHORIZATION,
                    freeze_path=freeze,
                )
            self.assertEqual(caught.exception.code, "CREDENTIAL_SOURCE_REQUIRED")
            run_dir.mkdir()
            with self.assertRaises(FileExistsError):
                runner.execute_live(
                    run_dir,
                    authorization=runner.AUTHORIZATION,
                    credential_loader=lambda: self.fail("目录存在不得读 Key"),
                    freeze_path=freeze,
                )

    def test_fake_transport_live_completes_and_keeps_text_out_of_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            freeze = root / "freeze.json"
            runner.write_new(freeze, runner.create_freeze())
            generation_transport = runner.ScriptedGeneratorTransport()
            reviewer_transport = runner.ScriptedReviewerTransport()
            report = runner.execute_live(
                run_dir,
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=generation_transport,
                reviewer_transport=reviewer_transport,
                budget_reader=lambda _root: {"remaining_cny": "100.000000"},
                generation_ledger_path=root / "gen.json",
                reviewer_ledger_path=root / "rev.json",
                freeze_path=freeze,
                cipher=runner.ProcessLocalRehearsalCipher(),
            )
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["accepted"], 8)
            self.assertEqual(report["external_model_calls_reported"], 16)
            self.assertEqual(generation_transport.posts, 8)
            self.assertEqual(reviewer_transport.posts, 8)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(report["evidence"]["candidate_raw_captured"], 8)
            self.assertEqual(report["evidence"]["review_raw_captured"], 8)
            self.assertFalse(report["evidence"]["host_suffix_appended"])
            self.assertEqual(
                report["credential_sources"],
                {
                    "generator": "injected_loader",
                    "reviewer": "injected_loader",
                },
            )
            report_text = (run_dir / "live-report-v1.json").read_text(
                encoding="utf-8"
            )
            vault_bytes = (run_dir / "wording-evidence-v1.dpapi").read_bytes()
            for forbidden in (
                SYNTHETIC_KEY,
                FIXTURE_UTTERANCES["UF-V27N01"],
                self.first["authored_sample_utterance"],
                "Authorization",
            ):
                self.assertNotIn(forbidden, report_text)
                self.assertNotIn(forbidden.encode("utf-8"), vault_bytes)
            for row in report["rows"]:
                self.assertTrue(row["accepted"])
                self.assertFalse(row["host_suffix_appended"])
                self.assertEqual(row["same_model_two_call_review"], True)
                self.assertEqual(row["review_model_independence"], False)
                self.assertIn("label_codes", row)

    def test_uncertain_transport_stops_after_one_attempt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            freeze = root / "freeze.json"
            runner.write_new(freeze, runner.create_freeze())
            failed_generation = FailingGeneratorTransport()
            review_transport = runner.ScriptedReviewerTransport()
            report = runner.execute_live(
                run_dir,
                authorization=runner.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=failed_generation,
                reviewer_transport=review_transport,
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
            self.assertEqual(review_transport.posts, 0)
            self.assertTrue(report["evidence"]["reloaded_verified"])
            self.assertEqual(report["generator_ledger"]["status"], "pending_reconciliation")
            self.assertEqual(report["reviewer_ledger"]["status"], "not_created")

    def test_v25_and_v26_artifacts_keep_recorded_hashes(self):
        v25_freeze = V25_ROOT / "artifacts" / "development-freeze-v1.json"
        v26_demo = (
            V26_ROOT
            / "artifacts"
            / "offline-presentation-demo-v1.html"
        )
        self.assertEqual(
            hashlib.sha256(v25_freeze.read_bytes()).hexdigest().upper(),
            "B27AACFA59CB2CD688F9D6462BBDBF4C3F14C07B21DF82C007A039D3D1CEC87B",
        )
        self.assertEqual(
            hashlib.sha256(v26_demo.read_bytes()).hexdigest().upper(),
            "7D91F6948FFC308967900492552263017721107189E92D07BE3843CC85677840",
        )


if __name__ == "__main__":
    unittest.main()
