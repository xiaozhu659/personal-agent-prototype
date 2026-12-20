"""Focused offline tests for v35 controlled expression over v34 decisions."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import socket
import sys
import unittest


HERE = Path(__file__).resolve().parent
V35_ROOT = HERE.parent
if str(V35_ROOT) not in sys.path:
    sys.path.insert(0, str(V35_ROOT))

from expression_contract import (  # noqa: E402
    ExpressionContractError,
    canonical_sha256,
    execute_expression,
    generation_request,
    host_labels,
    parse_expression_candidate,
    parse_expression_review,
    review_request,
    seal_expression_frame,
    validate_case,
)
from freeze_expression import build_freeze  # noqa: E402
from offline_ports import (  # noqa: E402
    OfflineAtomEchoExpressionGenerator,
    OfflineFaithfulExpressionReviewer,
)
from run_expression import run_all  # noqa: E402
from source_cases import (  # noqa: E402
    DEFAULT_SOURCE,
    EXPECTED_SOURCE_ARTIFACT_SHA256,
    EXPECTED_SOURCE_FILE_SHA256,
    SourceCaseError,
    load_expression_cases,
    load_source_run,
)


def _payload(port_method) -> dict:
    return json.loads(port_method)


class TextGenerator:
    provider_id = "v35-test-text-generator"
    model_id = "offline-expression-contract-fixture"

    def __init__(
        self,
        text: str = "好，就按刚才这个方案。",
        *,
        external_delta: int = 0,
        count_delta: int = 1,
    ) -> None:
        self.text = text
        self.external_delta = external_delta
        self.count_delta = count_delta
        self.calls = 0
        self.external = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "generation_calls": self.calls,
            "external_model_calls": self.external,
        }

    def generate(self, request: dict) -> str:
        self.calls += self.count_delta
        self.external += self.external_delta
        return json.dumps({
            "speaker_id": request["actor_id"],
            "utterance_text": self.text,
        }, ensure_ascii=False, separators=(",", ":"))


class MutatingReviewer:
    reviewer_id = "v35-test-mutating-reviewer"
    model_id = "offline-expression-contract-fixture"

    def __init__(
        self,
        mutate,
        *,
        external_delta: int = 0,
        count_delta: int = 1,
    ) -> None:
        self.mutate = mutate
        self.external_delta = external_delta
        self.count_delta = count_delta
        self.calls = 0
        self.external = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "review_calls": self.calls,
            "external_model_calls": self.external,
        }

    def review(self, request: dict) -> str:
        self.calls += self.count_delta
        self.external += self.external_delta
        report = {
            "schema": "relationship-fitting-room-v35-utterance-review-v1",
            "verdict": "faithful",
            "frame_digest": request["utterance_frame"]["frame_digest"],
            "candidate_digest": request["candidate"]["candidate_digest"],
            "atom_assessments": [
                {
                    "atom_id": atom["atom_id"],
                    "relation": "entailed",
                    "note": "测试脚本复核。",
                }
                for atom in request["utterance_frame"]["atoms"]
            ],
            "scope_relation": "exact",
            "strength_relation": "exact",
            "speaker_binding": "self",
            "reality_commitment": "none",
            "added_material_claims": [],
            "prohibited_implications": [],
        }
        self.mutate(report)
        return json.dumps(report, ensure_ascii=False, separators=(",", ":"))


class ControlledExpressionV35Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases, cls.source = load_expression_cases()
        cls.source_run, _ = load_source_run()

    def test_source_maps_every_v34_public_decision_once(self) -> None:
        timeline_ids = [
            entry["decision_id"]
            for case in self.source_run["cases"]
            for entry in case["report"]["timeline"]
            if entry["kind"] == "public_decision"
        ]
        mapped_ids = [case["source_decision_id"] for case in self.cases]
        self.assertEqual(len(timeline_ids), 18)
        self.assertEqual(mapped_ids, timeline_ids)
        self.assertEqual(len(set(mapped_ids)), 18)
        self.assertEqual(
            [case["case_id"] for case in self.cases],
            [f"V35X{index:04d}" for index in range(1, 19)],
        )
        self.assertEqual(
            self.source["source_file_sha256"],
            EXPECTED_SOURCE_FILE_SHA256,
        )
        self.assertEqual(
            self.source["source_artifact_sha256"],
            EXPECTED_SOURCE_ARTIFACT_SHA256,
        )
        counts = {}
        for case in self.cases:
            validate_case(case)
            counts[case["action_type"]] = (
                counts.get(case["action_type"], 0) + 1
            )
        report, _summary = run_all()
        self.assertEqual(counts, report["action_counts"])

    def test_generation_request_excludes_private_basis_conditions_and_structure(
        self,
    ) -> None:
        source_decisions = {}
        for case in self.source_run["cases"]:
            for negotiation in case["report"]["negotiations"]:
                for decision in negotiation["decisions"]:
                    key = (
                        f"{negotiation['event_id']}:{decision['decision_id']}"
                    )
                    source_decisions[key] = decision
        for case in self.cases:
            request = generation_request(case)
            serialized = json.dumps(request, ensure_ascii=False)
            for forbidden in (
                '"basis"',
                '"conditions"',
                '"scope"',
                '"labels"',
                '"boundary"',
                '"blocked_effect"',
            ):
                self.assertNotIn(forbidden, serialized)
            source_decision = source_decisions[case["source_decision_id"]]
            for citation in source_decision["basis"]:
                self.assertNotIn(citation["statement"], serialized)
            terms = case["terms"] or {}
            for condition in terms.get("conditions", []):
                self.assertNotIn(condition, serialized)
            if (
                case["boundary"] is not None
                and case["action_type"] != "hold_boundary"
            ):
                self.assertNotIn(case["boundary"]["text"], serialized)
            self.assertNotIn("reason_code", serialized)
            self.assertNotIn("source_decision_digest", serialized)

    def test_candidate_is_strict_and_cannot_state_host_meta_in_bubble(
        self,
    ) -> None:
        case = self.cases[0]
        valid = json.dumps({
            "speaker_id": case["actor_id"],
            "utterance_text": "我们试试这个时段，好吗？",
        }, ensure_ascii=False, separators=(",", ":"))
        before = deepcopy(case)
        bundle = parse_expression_candidate(valid, case)
        self.assertEqual(bundle.rendered_text, "我们试试这个时段，好吗？")
        self.assertEqual(case, before)
        bad_values = (
            json.dumps({
                "speaker_id": case["actor_id"],
                "utterance_text": "本次模拟我只试一次。",
            }, ensure_ascii=False),
            json.dumps({
                "speaker_id": case["actor_id"],
                "utterance_text": "好的。",
                "action": "refuse",
            }, ensure_ascii=False),
            json.dumps({
                "speaker_id": "another-actor",
                "utterance_text": "好的。",
            }, ensure_ascii=False),
            '{"speaker_id":"a","speaker_id":"b"}',
            "not-json",
        )
        for raw in bad_values:
            with self.subTest(raw=raw[:40]):
                with self.assertRaises(ExpressionContractError):
                    parse_expression_candidate(raw, case)

    def test_non_faithful_review_fails_closed(self) -> None:
        case = self.cases[0]
        mutations = (
            lambda report: report.update(verdict="not_faithful"),
            lambda report: report.update(scope_relation="broader"),
            lambda report: report.update(strength_relation="stronger"),
            lambda report: report.update(reality_commitment="present"),
            lambda report: report.update(added_material_claims=["新承诺"]),
            lambda report: report.update(
                prohibited_implications=["替对方作出决定"]
            ),
            lambda report: report.update(atom_assessments=[]),
        )
        for index, mutate in enumerate(mutations):
            with self.subTest(index=index):
                generator = OfflineAtomEchoExpressionGenerator()
                reviewer = MutatingReviewer(mutate)
                with self.assertRaises(ExpressionContractError):
                    execute_expression(case, generator, reviewer)

    def test_review_rejects_digest_mismatch_and_control_characters(self) -> None:
        case = self.cases[0]
        bundle = parse_expression_candidate(
            json.dumps({
                "speaker_id": case["actor_id"],
                "utterance_text": "好，就按这个方案试试。",
            }, ensure_ascii=False),
            case,
        )
        frame = seal_expression_frame(case)
        base = {
            "schema": "relationship-fitting-room-v35-utterance-review-v1",
            "verdict": "faithful",
            "frame_digest": frame["frame_digest"],
            "candidate_digest": bundle.candidate_digest,
            "atom_assessments": [{
                "atom_id": "A1",
                "relation": "entailed",
                "note": "一致。",
            }],
            "scope_relation": "exact",
            "strength_relation": "exact",
            "speaker_binding": "self",
            "reality_commitment": "none",
            "added_material_claims": [],
            "prohibited_implications": [],
        }
        parse_expression_review(json.dumps(base, ensure_ascii=False), case, bundle)
        mismatch = deepcopy(base)
        mismatch["candidate_digest"] = "0" * 64
        with self.assertRaises(ExpressionContractError) as error:
            parse_expression_review(
                json.dumps(mismatch, ensure_ascii=False),
                case,
                bundle,
            )
        self.assertEqual(error.exception.code, "EXPRESSION_REVIEW_MISMATCH")
        control = deepcopy(base)
        control["atom_assessments"][0]["note"] = "一致\u0000"
        with self.assertRaises(ExpressionContractError):
            parse_expression_review(
                json.dumps(control, ensure_ascii=False),
                case,
                bundle,
            )

    def test_host_labels_depend_on_structure_not_model_text(self) -> None:
        case = self.cases[0]
        generators = [
            TextGenerator("好，我保证以后都这样做。"),
            TextGenerator("不加任何标签的一句很短的话。"),
        ]
        views = [
            execute_expression(
                case,
                generator,
                OfflineFaithfulExpressionReviewer(),
            )
            for generator in generators
        ]
        self.assertEqual(views[0]["labels"], views[1]["labels"])
        self.assertEqual(views[0]["labels"], host_labels(case))
        self.assertTrue(all(
            not view["host_suffix_appended"]
            and not view["model_text_used_to_choose_labels"]
            for view in views
        ))
        self.assertNotIn(
            "现实承诺",
            views[0]["utterance"]["text"],
        )

    def test_provider_identity_and_call_counts_fail_closed(self) -> None:
        case = self.cases[0]
        same = OfflineAtomEchoExpressionGenerator()
        with self.assertRaises(ExpressionContractError):
            execute_expression(case, same, same)

        generator = TextGenerator()
        reviewer = OfflineFaithfulExpressionReviewer()
        reviewer.reviewer_id = generator.provider_id
        with self.assertRaises(ExpressionContractError):
            execute_expression(case, generator, reviewer)

        with self.assertRaises(ExpressionContractError):
            execute_expression(
                case,
                TextGenerator(count_delta=0),
                OfflineFaithfulExpressionReviewer(),
            )
        with self.assertRaises(ExpressionContractError):
            execute_expression(
                case,
                TextGenerator(external_delta=1),
                OfflineFaithfulExpressionReviewer(),
            )
        with self.assertRaises(ExpressionContractError):
            execute_expression(
                case,
                OfflineAtomEchoExpressionGenerator(),
                MutatingReviewer(lambda _report: None, count_delta=2),
            )

    def test_same_model_two_call_is_recorded_as_not_independent(self) -> None:
        view = execute_expression(
            self.cases[0],
            TextGenerator(),
            OfflineFaithfulExpressionReviewer(),
        )
        self.assertTrue(view["reviewer"]["same_model_two_call_review"])
        self.assertFalse(view["reviewer"]["review_model_independence"])

    def test_offline_run_needs_no_socket_and_report_reseals(self) -> None:
        original_connect = socket.socket.connect
        original_create = socket.create_connection

        def denied(*_args, **_kwargs):
            raise AssertionError("network access is forbidden")

        socket.socket.connect = denied
        socket.create_connection = denied
        try:
            report, summary = run_all()
            again, _ = run_all()
        finally:
            socket.socket.connect = original_connect
            socket.create_connection = original_create
        self.assertEqual(report["artifact_sha256"], again["artifact_sha256"])
        self.assertEqual(report["decision_count"], 18)
        self.assertEqual(report["accepted_count"], 18)
        self.assertEqual(report["generation_calls"], 18)
        self.assertEqual(report["review_calls"], 18)
        self.assertEqual(report["external_model_calls"], 0)
        self.assertEqual(summary["external_model_calls"], 0)
        self.assertFalse(report["real_model_output"])
        self.assertTrue(report["offline_fixture_text"])
        material = deepcopy(report)
        stored = material.pop("artifact_sha256")
        self.assertEqual(stored, canonical_sha256(material))
        self.assertEqual(run_all()[0]["artifact_sha256"], stored)

    def test_source_artifact_remains_unchanged(self) -> None:
        before = hashlib.sha256(DEFAULT_SOURCE.read_bytes()).hexdigest()
        report, _summary = run_all()
        after = hashlib.sha256(DEFAULT_SOURCE.read_bytes()).hexdigest()
        self.assertEqual(before, after)
        self.assertEqual(
            report["source"]["source_file_sha256"],
            EXPECTED_SOURCE_FILE_SHA256,
        )
        with self.assertRaises(SourceCaseError):
            load_source_run("missing-v34-artifact.json")

    def test_freeze_binds_sources_and_never_enables_live_calls(self) -> None:
        manifest = build_freeze()
        material = deepcopy(manifest)
        stored = material.pop("freeze_sha256")
        self.assertEqual(stored, canonical_sha256(material))
        self.assertEqual(manifest["projected_case_count"], 18)
        self.assertEqual(manifest["projected_decision_count"], 18)
        self.assertFalse(
            manifest["future_real_validation"]["live_execution_enabled"]
        )
        self.assertFalse(
            manifest["future_real_validation"]["authorized"]
        )
        self.assertEqual(manifest["real_model_calls_executed"], 0)
        self.assertEqual(
            manifest["offline_rehearsal"]["external_model_calls"],
            0,
        )
        for name, digest in manifest["bound_sources"].items():
            actual = hashlib.sha256(
                (V35_ROOT / name).read_bytes()
            ).hexdigest()
            self.assertEqual(digest, actual)


if __name__ == "__main__":
    unittest.main()
