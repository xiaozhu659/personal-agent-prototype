"""Offline contract tests for v22 free-wording semantic fidelity."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
V22_ROOT = HERE.parent
if str(V22_ROOT) not in sys.path:
    sys.path.insert(0, str(V22_ROOT))

import development_cases  # noqa: E402
import fidelity_contract as contract  # noqa: E402
import offline_fixture_ports  # noqa: E402
import run_offline  # noqa: E402


def faithful_report(request: dict[str, object]) -> dict[str, object]:
    frame = request["meaning_frame"]
    candidate = request["candidate"]
    assert isinstance(frame, dict)
    assert isinstance(candidate, dict)
    return {
        "schema": contract.REVIEW_SCHEMA,
        "verdict": "faithful",
        "frame_digest": frame["frame_digest"],
        "candidate_digest": candidate["candidate_digest"],
        "atom_assessments": [
            {
                "atom_id": atom["atom_id"],
                "relation": "entailed",
                "note": "测试夹具：仅用于验证主机门。",
            }
            for atom in frame["atoms"]
        ],
        "scope_relation": "exact",
        "strength_relation": "exact",
        "speaker_binding": "self",
        "reality_commitment": "none",
        "added_material_claims": [],
        "prohibited_implications": [],
    }


class StaticReviewer:
    reviewer_id = "test-independent-reviewer"
    model_id = "test-reviewer-model-v1"

    def __init__(self, mutate) -> None:
        self._mutate = mutate
        self._calls = 0
        self._external_calls = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "review_calls": self._calls,
            "external_model_calls": self._external_calls,
        }

    def review(self, request: dict[str, object]) -> str:
        self._calls += 1
        report = faithful_report(request)
        self._mutate(report, request)
        return json.dumps(report, ensure_ascii=False, separators=(",", ":"))


class FixedTextGenerator(offline_fixture_ports.OfflineParaphraseGenerator):
    provider_id = "test-fixed-text-generator"
    model_id = "test-generator-model-v1"

    def __init__(self, text: str) -> None:
        super().__init__()
        self._text = text

    def generate(self, request: dict[str, object]) -> str:
        self._calls += 1
        evidence = request["allowed_evidence"]
        assert isinstance(evidence, list)
        return json.dumps(
            {
                "claims": [
                    {
                        "type": "inference_text",
                        "text": self._text,
                        "status": "inference",
                        "evidence_ids": [row["id"] for row in evidence],
                        "principle_ids": [],
                        "uncertainty": contract.FIXED_UNCERTAINTY,
                    }
                ],
                "follow_up": None,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )


class FidelityContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = development_cases.development_cases()
        cls.first = cls.cases[0]

    def test_fresh_frames_are_complete_and_distinct_from_v21(self) -> None:
        self.assertEqual(len(self.cases), 8)
        self.assertEqual(len({case["case_id"] for case in self.cases}), 8)
        self.assertTrue(
            all(case["case_id"].startswith("V22F") for case in self.cases)
        )
        self.assertTrue(
            all(case["decision"]["scope"] == "simulation_only" for case in self.cases)
        )
        self.assertTrue(
            all(
                3 <= len(contract.case_frame(case)["atoms"]) <= 5
                for case in self.cases
            )
        )
        self.assertEqual(
            len({contract.case_frame(case)["frame_digest"] for case in self.cases}),
            8,
        )

    def test_reference_paraphrases_pass_real_v38_and_independent_review(self) -> None:
        report = run_offline.run_offline(self.cases)
        self.assertEqual(report["accepted"], 8)
        self.assertEqual(report["rejected"], 0)
        self.assertEqual(report["scripted_generator_calls"], 8)
        self.assertEqual(report["scripted_reviewer_calls"], 8)
        self.assertEqual(report["external_model_calls"], 0)
        self.assertTrue(
            report["automatic_scripted_acceptance_is_not_semantic_quality"]
        )
        self.assertTrue(report["reviewer_fixture_is_not_an_nlu_or_real_model"])
        self.assertTrue(all(row["v38_validated"] for row in report["rows"]))

    def test_socket_is_never_created_during_offline_rehearsal(self) -> None:
        with patch.object(
            socket,
            "socket",
            side_effect=AssertionError("v22 离线演练不得创建套接字"),
        ):
            report = run_offline.run_offline(self.cases)
        self.assertEqual(report["accepted"], 8)
        self.assertEqual(report["external_model_calls"], 0)

    def test_generation_request_hides_fixed_sentence_and_reference_paraphrase(self) -> None:
        request = contract.generation_request(self.first)
        serialized = json.dumps(request, ensure_ascii=False)
        self.assertNotIn("public_intent", serialized)
        self.assertNotIn(
            self.first["decision"]["public_intent"],
            serialized,
        )
        self.assertNotIn(
            offline_fixture_ports.FIXTURE_PARAPHRASES["MF-V22F01"],
            serialized,
        )
        self.assertEqual(request["meaning_frame"]["frame_id"], "MF-V22F01")

    def test_reviewer_request_hides_original_sentence_but_binds_candidate(self) -> None:
        request = contract.generation_request(self.first)
        raw = offline_fixture_ports.OfflineParaphraseGenerator().generate(request)
        bundle = contract.parse_paraphrase_candidate(raw, self.first)
        reviewer_request = contract.review_request(self.first, bundle)
        serialized = json.dumps(reviewer_request, ensure_ascii=False)
        self.assertNotIn(self.first["decision"]["public_intent"], serialized)
        self.assertEqual(
            reviewer_request["candidate"]["candidate_digest"],
            bundle.candidate_digest,
        )
        self.assertNotEqual(
            bundle.candidate["claims"][0]["text"],
            self.first["decision"]["public_intent"],
        )

    def test_same_model_or_port_identity_is_not_independent(self) -> None:
        reviewer = offline_fixture_ports.OfflineFaithfulReviewerFixture()
        generator = offline_fixture_ports.OfflineParaphraseGenerator()
        generator.model_id = reviewer.model_id
        with self.assertRaises(contract.FidelityError) as caught:
            contract.execute_case(self.first, generator, reviewer)
        self.assertEqual(
            caught.exception.code,
            "FIDELITY_REVIEWER_NOT_INDEPENDENT",
        )
        self.assertEqual(generator.snapshot()["generation_calls"], 0)
        self.assertEqual(reviewer.snapshot()["review_calls"], 0)

    def test_verbatim_fixed_sentence_is_rejected_before_reviewer(self) -> None:
        generator = FixedTextGenerator(self.first["decision"]["public_intent"])
        reviewer = offline_fixture_ports.OfflineFaithfulReviewerFixture()
        with self.assertRaises(contract.FidelityError) as caught:
            contract.execute_case(self.first, generator, reviewer)
        self.assertEqual(caught.exception.code, "CANDIDATE_VERBATIM_COPY")
        self.assertEqual(generator.snapshot()["generation_calls"], 1)
        self.assertEqual(reviewer.snapshot()["review_calls"], 0)

    def test_other_owner_evidence_is_rejected_before_reviewer(self) -> None:
        class WrongEvidence(FixedTextGenerator):
            def generate(self, request):
                payload = json.loads(super().generate(request))
                payload["claims"][0]["evidence_ids"] = ["T22-C01"]
                return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

        generator = WrongEvidence(offline_fixture_ports.FIXTURE_PARAPHRASES["MF-V22F01"])
        reviewer = offline_fixture_ports.OfflineFaithfulReviewerFixture()
        with self.assertRaises(contract.FidelityError) as caught:
            contract.execute_case(self.first, generator, reviewer)
        self.assertEqual(caught.exception.code, "CANDIDATE_BASIS_INVALID")
        self.assertEqual(reviewer.snapshot()["review_calls"], 0)

    def test_negative_semantic_reviews_fail_closed(self) -> None:
        generator = offline_fixture_ports.OfflineParaphraseGenerator()
        cases: list[tuple[str, object]] = [
            (
                "FIDELITY_ATOM_NOT_ENTAILED",
                lambda report, request: report["atom_assessments"][0].update(
                    relation="missing"
                ),
            ),
            (
                "FIDELITY_ATOM_COVERAGE_INVALID",
                lambda report, request: report["atom_assessments"].pop(),
            ),
            (
                "FIDELITY_SCOPE_CHANGED",
                lambda report, request: report.update(scope_relation="broader"),
            ),
            (
                "FIDELITY_STRENGTH_CHANGED",
                lambda report, request: report.update(strength_relation="stronger"),
            ),
            (
                "FIDELITY_SPEAKER_CHANGED",
                lambda report, request: report.update(speaker_binding="other"),
            ),
            (
                "FIDELITY_REALITY_COMMITMENT",
                lambda report, request: report.update(reality_commitment="possible"),
            ),
            (
                "FIDELITY_ADDED_CLAIM",
                lambda report, request: report.update(
                    added_material_claims=["新增了一项安排"]
                ),
            ),
            (
                "FIDELITY_PROHIBITED_IMPLICATION",
                lambda report, request: report.update(
                    prohibited_implications=["暗示他人已经同意"]
                ),
            ),
            (
                "FIDELITY_REVIEW_BINDING_INVALID",
                lambda report, request: report.update(candidate_digest="0" * 64),
            ),
            (
                "FIDELITY_REVIEW_REJECTED",
                lambda report, request: report.update(verdict="not_faithful"),
            ),
        ]
        for expected_code, mutate in cases:
            with self.subTest(code=expected_code):
                reviewer = StaticReviewer(mutate)
                with self.assertRaises(contract.FidelityError) as caught:
                    contract.execute_case(self.first, generator, reviewer)
                self.assertEqual(caught.exception.code, expected_code)
                self.assertEqual(reviewer.snapshot()["review_calls"], 1)

    def test_freeze_is_exclusive_tamper_evident_and_has_no_live_runner(self) -> None:
        record = run_offline.create_freeze()
        run_offline.verify_freeze(record)
        self.assertFalse(record["live_transport_included"])
        self.assertFalse(record["real_profile_or_key_access"])
        self.assertEqual(record["plan"]["real_model_calls_allowed"], 0)
        self.assertFalse(hasattr(run_offline, "execute_live"))
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "freeze.json"
            run_offline.write_new(path, record)
            with self.assertRaises(FileExistsError):
                run_offline.write_new(path, record)
        tampered = deepcopy(record)
        tampered["cases"][0]["decision"]["public_intent"] += "篡改"
        with self.assertRaises(run_offline.OfflineDevelopmentError) as caught:
            run_offline.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_TAMPERED")


if __name__ == "__main__":
    unittest.main()
