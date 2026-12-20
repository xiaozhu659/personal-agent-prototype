"""Offline integration tests for the v28 two-channel timeline."""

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
V28_ROOT = HERE.parent
V20_ROOT = V28_ROOT.parent / "v20"
V27_ROOT = V28_ROOT.parent / "v27"
for directory in (V28_ROOT, V20_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import contracts as v20_contracts  # noqa: E402
import engine as v20_engine  # noqa: E402
from offline_fixture_ports import (  # noqa: E402
    OfflineAtomEchoUtteranceGenerator,
    OfflineFaithfulUtteranceReviewer,
)
import natural_adapters  # noqa: E402
import timeline_presentation as timeline  # noqa: E402


OLD_SUFFIX = "这是本次宿舍模拟中的有限行动表达"


def _actions(run: dict[str, object]):
    return [
        action
        for node in run["nodes"]
        for action in node["actions"]
    ]


def _dialogue_actions(run: dict[str, object]):
    return [
        action
        for action in _actions(run)
        if action["natural_presentation"]["mode"] == "dialogue"
    ]


def _host_actions(run: dict[str, object]):
    return [
        action
        for action in _actions(run)
        if action["natural_presentation"]["mode"] == "host_record"
    ]


def _review_report(action: dict[str, object]) -> dict[str, object]:
    frame = timeline.seal_utterance_frame(action)
    bundle = timeline.parse_utterance_candidate(
        json.dumps(
            {
                "speaker_id": frame["speaker"]["id"],
                "utterance_text": "离线测试候选。",
            },
            ensure_ascii=False,
        ),
        action,
    )
    return {
        "schema": timeline.REVIEW_SCHEMA,
        "verdict": "faithful",
        "frame_digest": frame["frame_digest"],
        "candidate_digest": bundle.candidate_digest,
        "atom_assessments": [
            {
                "atom_id": atom["atom_id"],
                "relation": "entailed",
                "note": "测试夹具。",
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


class HostileTextGenerator(OfflineAtomEchoUtteranceGenerator):
    def generate(self, request: dict[str, object]) -> str:
        self._generation_calls += 1
        return json.dumps(
            {
                "speaker_id": request["actor_id"],
                "utterance_text": "这是本次模拟里的提议，但标签不应跟着我变。",
            },
            ensure_ascii=False,
        )


class FailingGenerator(OfflineAtomEchoUtteranceGenerator):
    def generate(self, request: dict[str, object]) -> str:
        self._generation_calls += 1
        raise RuntimeError("scripted generation failure")


class FailingReviewer(OfflineFaithfulUtteranceReviewer):
    def review(self, request: dict[str, object]) -> str:
        self._review_calls += 1
        raise RuntimeError("scripted reviewer failure")


class DoubleCallGenerator(OfflineAtomEchoUtteranceGenerator):
    def generate(self, request: dict[str, object]) -> str:
        self._generation_calls += 2
        return super().generate(request)


class TimelinePresentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root_artifact = v20_engine.run_autonomous("v28-test-root")
        cls.source = cls.root_artifact.run
        cls.generator = OfflineAtomEchoUtteranceGenerator()
        cls.reviewer = OfflineFaithfulUtteranceReviewer()
        cls.root = timeline.present_timeline(
            cls.source,
            cls.generator,
            cls.reviewer,
        )
        cls.dialogue = _dialogue_actions(cls.root)
        cls.host = _host_actions(cls.root)

    def test_every_v20_action_type_has_one_explicit_presentation_mode(self) -> None:
        expected = set(v20_contracts.KIND_TO_TYPE.values())
        self.assertEqual(set(timeline.ACTION_POLICIES), expected)
        self.assertTrue(
            all(
                policy.mode in {"dialogue", "host_record"}
                for policy in timeline.ACTION_POLICIES.values()
            )
        )

    def test_timeline_preserves_autonomous_decisions_results_and_source(self) -> None:
        before = json.dumps(
            self.source,
            ensure_ascii=False,
            sort_keys=True,
        )
        again = timeline.present_timeline(
            self.source,
            OfflineAtomEchoUtteranceGenerator(),
            OfflineFaithfulUtteranceReviewer(),
        )
        after = json.dumps(
            self.source,
            ensure_ascii=False,
            sort_keys=True,
        )
        self.assertEqual(before, after)
        self.assertEqual(again["trace_sha256"], self.root["trace_sha256"])
        self.assertEqual(len(self.root["nodes"]), 12)
        self.assertEqual(len(_actions(self.root)), 20)
        self.assertEqual(self.root["result"]["stats"]["new_memories"], 7)
        self.assertEqual(
            self.root["result"]["stats"]["pending_human_items"],
            1,
        )
        self.assertEqual(
            self.root["natural_presentation"]["source_trace_sha256"],
            self.source["trace_sha256"],
        )
        timeline.verify_natural_timeline_trace(self.root)
        for source_node, output_node in zip(
            self.source["nodes"],
            self.root["nodes"],
        ):
            for source_action, output_action in zip(
                source_node["actions"],
                output_node["actions"],
            ):
                self.assertEqual(
                    source_action["structured_action"],
                    output_action["structured_action"],
                )
                self.assertEqual(
                    source_action["public_text"],
                    output_action["public_text"],
                )
                self.assertIn("natural_presentation", output_action)

    def test_dialogue_and_host_records_stay_in_separate_channels(self) -> None:
        summary = self.root["natural_presentation"]
        self.assertEqual(summary["by_mode"], {"dialogue": 7, "host_record": 13})
        self.assertEqual(len(self.dialogue), 7)
        self.assertEqual(len(self.host), 13)
        for action in self.dialogue:
            view = action["natural_presentation"]
            self.assertIsNone(view["host_record"])
            self.assertFalse(view["bubble"]["host_suffix_appended"])
            self.assertNotIn(OLD_SUFFIX, view["bubble"]["text"])
            self.assertNotRegex(
                view["bubble"]["text"],
                r"本次模拟|这次模拟|模拟里|受控表达|现实承诺|现实关系决定",
            )
            self.assertEqual(
                view["utterance_review"]["verdict"],
                "faithful",
            )
        for action in self.host:
            view = action["natural_presentation"]
            self.assertIsNone(view["bubble"])
            self.assertEqual(
                view["host_record"]["source"],
                "fixed_mechanism_intent",
            )
            self.assertNotIn(OLD_SUFFIX, view["host_record"]["text"])
            self.assertIsNone(view["ports"])

    def test_user_visible_timeline_keeps_time_nodes_and_all_actions_in_order(self) -> None:
        expected = [
            (
                node["id"],
                node["time_label"],
                action["id"],
                action["actor_name"],
                action["natural_presentation"]["mode"],
            )
            for node in self.root["nodes"]
            for action in node["actions"]
        ]
        entries = self.root["natural_timeline_entries"]
        self.assertEqual(
            [
                (
                    entry["node_id"],
                    entry["time_label"],
                    entry["action_id"],
                    entry["actor_name"],
                    entry["mode"],
                )
                for entry in entries
            ],
            expected,
        )
        self.assertEqual(len(entries), 20)
        self.assertTrue(
            all(
                isinstance(entry["time_label"], str)
                and entry["time_label"].strip()
                for entry in entries
            )
        )
        self.assertEqual(
            [entry["action_id"] for entry in entries if entry["mode"] == "dialogue"],
            [action["id"] for action in self.dialogue],
        )
        self.assertEqual(
            [entry["action_id"] for entry in entries if entry["mode"] == "host_record"],
            [action["id"] for action in self.host],
        )
        for entry in entries:
            if entry["mode"] == "dialogue":
                self.assertIsInstance(entry["bubble_text"], str)
                self.assertTrue(entry["bubble_text"].strip())
                self.assertIsNone(entry["host_record_text"])
            else:
                self.assertIsNone(entry["bubble_text"])
                self.assertIsInstance(entry["host_record_text"], str)
                self.assertTrue(entry["host_record_text"].strip())

    def test_host_labels_come_from_structure_and_boundaries_never_enter_bubble(self) -> None:
        boundary = next(
            action
            for action in self.dialogue
            if action["structured_action"]["action_type"]
            == "hold_non_delegable_boundary"
        )
        codes = [
            label["code"]
            for label in boundary["natural_presentation"]["labels"]
        ]
        self.assertEqual(codes, ["boundary_kept", "real_person_decides"])
        self.assertNotIn(
            "现实决定由本人确认",
            boundary["natural_presentation"]["bubble"]["text"],
        )
        self.assertIn(
            "现实决定由本人确认",
            boundary["natural_presentation"]["boundary_note"]
            + json.dumps(
                boundary["natural_presentation"]["labels"],
                ensure_ascii=False,
            ),
        )

        hostile = timeline.execute_dialogue_action(
            boundary,
            HostileTextGenerator(),
            OfflineFaithfulUtteranceReviewer(),
        ).view
        self.assertEqual(
            hostile["labels"],
            boundary["natural_presentation"]["labels"],
        )
        self.assertFalse(hostile["model_text_used_to_choose_labels"])
        self.assertEqual(
            hostile["label_source"],
            "host_structured_decision_only",
        )

    def test_generation_request_contains_no_host_metadata_private_reason_or_labels(self) -> None:
        action = self.dialogue[0]
        request = timeline.generation_request(action)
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
            [atom["dimension"] for atom in request["utterance_frame"]["atoms"]],
            ["action_content"],
        )
        encoded = json.dumps(request, ensure_ascii=False, sort_keys=True)
        for forbidden in (
            "private_reason",
            "structured_action",
            "simulation_only",
            "non_delegable_boundary",
            '"labels":',
            '"presentation_atoms":',
            "现实决定由本人确认",
            "仅本次推演",
            "synthetic_profile",
            "message_noise",
        ):
            self.assertNotIn(forbidden, encoded)
        self.assertNotIn(action["private_reason"], encoded)

    def test_candidate_parser_is_strict_and_speaker_bound(self) -> None:
        action = self.dialogue[0]
        speaker = timeline.seal_utterance_frame(action)["speaker"]["id"]
        good = json.dumps(
            {"speaker_id": speaker, "utterance_text": "我先试试看。"},
            ensure_ascii=False,
        )
        bundle = timeline.parse_utterance_candidate(good, action)
        self.assertEqual(bundle.rendered_text, bundle.candidate_text)
        self.assertRegex(bundle.candidate_digest, r"^[0-9a-f]{64}$")
        bad_payloads = [
            {"speaker_id": speaker, "utterance_text": "短句", "extra": 1},
            {"speaker_id": "another-actor", "utterance_text": "短句"},
            {"speaker_id": speaker, "utterance_text": "   "},
            {"speaker_id": speaker, "utterance_text": "甲" * 301},
            {"speaker_id": speaker, "utterance_text": "文本\u200b隐藏"},
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(
                    timeline.TimelinePresentationError
                ) as caught:
                    timeline.parse_utterance_candidate(
                        json.dumps(payload, ensure_ascii=False),
                        action,
                    )
                self.assertEqual(
                    caught.exception.code,
                    "UTTERANCE_CANDIDATE_INVALID",
                )

    def test_review_request_excludes_host_presentation_and_model_is_second_gate(self) -> None:
        action = self.dialogue[0]
        frame = timeline.seal_utterance_frame(action)
        bundle = timeline.parse_utterance_candidate(
            json.dumps(
                {
                    "speaker_id": frame["speaker"]["id"],
                    "utterance_text": "测试候选。",
                },
                ensure_ascii=False,
            ),
            action,
        )
        request = timeline.review_request(action, bundle)
        encoded = json.dumps(request, ensure_ascii=False, sort_keys=True)
        self.assertEqual(
            request["candidate"]["semantic_scope"],
            timeline.REVIEW_SUBJECT,
        )
        for forbidden in (
            "simulation_only",
            "non_delegable_boundary",
            "现实决定由本人确认",
            "仅本次推演",
            OLD_SUFFIX,
        ):
            self.assertNotIn(forbidden, encoded)
        self.assertTrue(
            all(
                value is False
                for value in request["excluded_host_presentation"].values()
            )
        )
        self.assertNotIn('"labels":', encoded)
        self.assertNotIn('"presentation_atoms":', encoded)

    def test_faithful_review_rejects_every_material_or_binding_drift(self) -> None:
        action = self.dialogue[0]
        frame = timeline.seal_utterance_frame(action)
        bundle = timeline.parse_utterance_candidate(
            json.dumps(
                {
                    "speaker_id": frame["speaker"]["id"],
                    "utterance_text": "测试候选。",
                },
                ensure_ascii=False,
            ),
            action,
        )
        report = _review_report(action)
        report["frame_digest"] = bundle.frame["frame_digest"]
        report["candidate_digest"] = bundle.candidate_digest
        accepted = timeline.parse_and_validate_review(
            json.dumps(report, ensure_ascii=False),
            action,
            bundle,
        )
        self.assertEqual(accepted.verdict, "faithful")

        mutations: list[tuple[dict[str, object], str]] = []
        for key, value, code in (
            ("verdict", "not_faithful", "UTTERANCE_REVIEW_REJECTED"),
            ("scope_relation", "broader", "UTTERANCE_SCOPE_CHANGED"),
            ("strength_relation", "stronger", "UTTERANCE_STRENGTH_CHANGED"),
            ("speaker_binding", "other", "UTTERANCE_SPEAKER_CHANGED"),
            ("reality_commitment", "present", "UTTERANCE_REALITY_COMMITMENT"),
        ):
            bad = deepcopy(report)
            bad[key] = value
            mutations.append((bad, code))
        bad = deepcopy(report)
        bad["atom_assessments"][0]["relation"] = "missing"
        mutations.append((bad, "UTTERANCE_ATOM_NOT_ENTAILED"))
        bad = deepcopy(report)
        bad["atom_assessments"] = []
        mutations.append((bad, "UTTERANCE_ATOM_COVERAGE_INVALID"))
        bad = deepcopy(report)
        bad["added_material_claims"] = ["新增时长"]
        mutations.append((bad, "UTTERANCE_ADDED_CLAIM"))
        bad = deepcopy(report)
        bad["prohibited_implications"] = ["暗示已经同意"]
        mutations.append((bad, "UTTERANCE_PROHIBITED_IMPLICATION"))
        bad = deepcopy(report)
        bad["candidate_digest"] = "0" * 64
        mutations.append((bad, "UTTERANCE_REVIEW_BINDING_INVALID"))
        for mutated, expected in mutations:
            with self.subTest(expected=expected):
                with self.assertRaises(
                    timeline.TimelinePresentationError
                ) as caught:
                    timeline.parse_and_validate_review(
                        json.dumps(mutated, ensure_ascii=False),
                        action,
                        bundle,
                    )
                self.assertEqual(caught.exception.code, expected)

    def test_host_records_never_call_generation_or_review_ports(self) -> None:
        generator = OfflineAtomEchoUtteranceGenerator()
        reviewer = OfflineFaithfulUtteranceReviewer()
        for action in self.host:
            with self.subTest(action=action["id"]):
                with self.assertRaises(
                    timeline.TimelinePresentationError
                ) as caught:
                    timeline.execute_dialogue_action(
                        action,
                        generator,
                        reviewer,
                    )
                self.assertEqual(
                    caught.exception.code,
                    "HOST_RECORD_GENERATION_FORBIDDEN",
                )
        self.assertEqual(generator.snapshot()["generation_calls"], 0)
        self.assertEqual(reviewer.snapshot()["review_calls"], 0)

    def test_generation_and_review_fail_closed_without_retry(self) -> None:
        action = self.dialogue[0]
        generator = FailingGenerator()
        reviewer = OfflineFaithfulUtteranceReviewer()
        with self.assertRaises(timeline.TimelinePresentationError):
            timeline.execute_dialogue_action(action, generator, reviewer)
        self.assertEqual(generator.snapshot()["generation_calls"], 1)
        self.assertEqual(reviewer.snapshot()["review_calls"], 0)

        generator = OfflineAtomEchoUtteranceGenerator()
        reviewer = FailingReviewer()
        with self.assertRaises(timeline.TimelinePresentationError):
            timeline.execute_dialogue_action(action, generator, reviewer)
        self.assertEqual(generator.snapshot()["generation_calls"], 1)
        self.assertEqual(reviewer.snapshot()["review_calls"], 1)

    def test_port_must_call_exactly_once_and_identities_stay_distinct(self) -> None:
        action = self.dialogue[0]
        with self.assertRaises(timeline.TimelinePresentationError) as caught:
            timeline.execute_dialogue_action(
                action,
                DoubleCallGenerator(),
                OfflineFaithfulUtteranceReviewer(),
            )
        self.assertEqual(
            caught.exception.code,
            "UTTERANCE_PORT_AUDIT_INVALID",
        )
        reviewer = OfflineFaithfulUtteranceReviewer()
        reviewer.reviewer_id = OfflineAtomEchoUtteranceGenerator.provider_id
        with self.assertRaises(timeline.TimelinePresentationError) as caught:
            timeline.execute_dialogue_action(
                action,
                OfflineAtomEchoUtteranceGenerator(),
                reviewer,
            )
        self.assertEqual(
            caught.exception.code,
            "UTTERANCE_PORTS_NOT_DISTINCT",
        )

    def test_duplicate_action_ids_are_rejected_before_any_call(self) -> None:
        source = deepcopy(self.source)
        first = source["nodes"][0]["actions"][0]
        source["nodes"][0]["actions"][1]["id"] = first["id"]
        source.pop("trace_sha256")
        source["trace_sha256"] = hashlib.sha256(
            json.dumps(
                source,
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        generator = OfflineAtomEchoUtteranceGenerator()
        with self.assertRaises(timeline.TimelinePresentationError) as caught:
            timeline.present_timeline(
                source,
                generator,
                OfflineFaithfulUtteranceReviewer(),
            )
        self.assertEqual(caught.exception.code, "DUPLICATE_ACTION_ID")
        self.assertEqual(generator.snapshot()["generation_calls"], 0)

    def test_tampered_source_contract_is_rejected_before_generation(self) -> None:
        source = deepcopy(self.source)
        action = _dialogue_actions_from_source(source)[0]
        action["structured_action"]["scope"] = "real_world"
        source.pop("trace_sha256")
        source["trace_sha256"] = hashlib.sha256(
            json.dumps(
                source,
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        generator = OfflineAtomEchoUtteranceGenerator()
        with self.assertRaises(timeline.TimelinePresentationError) as caught:
            timeline.present_timeline(
                source,
                generator,
                OfflineFaithfulUtteranceReviewer(),
            )
        self.assertEqual(
            caught.exception.code,
            "SOURCE_ACTION_CONTRACT_INVALID",
        )
        self.assertEqual(generator.snapshot()["generation_calls"], 0)

    def test_offline_timeline_runs_with_sockets_forbidden(self) -> None:
        forbidden_message = "v28 offline timeline must not open sockets"

        def forbidden(*args, **kwargs):
            raise AssertionError(forbidden_message)

        with (
            patch.object(socket, "socket", side_effect=forbidden),
            patch.object(socket, "create_connection", side_effect=forbidden),
        ):
            artifact = v20_engine.run_autonomous("v28-test-root")
            output = timeline.present_timeline(
                artifact.run,
                OfflineAtomEchoUtteranceGenerator(),
                OfflineFaithfulUtteranceReviewer(),
            )
        self.assertEqual(output["trace_sha256"], self.root["trace_sha256"])
        self.assertEqual(output["external_model_calls"], 0)

    def test_branch_is_presented_without_rewriting_parent_or_prefix(self) -> None:
        source_before = json.dumps(
            self.source,
            ensure_ascii=False,
            sort_keys=True,
        )
        branch_artifact = v20_engine.branch_from_node(
            self.root_artifact,
            run_id="v28-test-branch",
            from_node="N01",
            changes=[
                {
                    "actor_id": v20_engine.TANG,
                    "traits": {"fairness": 0.85, "generosity": 0.85},
                }
            ],
        )
        branch = timeline.present_timeline(
            branch_artifact.run,
            OfflineAtomEchoUtteranceGenerator(),
            OfflineFaithfulUtteranceReviewer(),
        )
        self.assertEqual(
            source_before,
            json.dumps(
                self.source,
                ensure_ascii=False,
                sort_keys=True,
            ),
        )
        self.assertEqual(
            branch["natural_presentation"]["by_action_type"],
            {
                "accept_simulated_option": 1,
                "acknowledge_alternative": 1,
                "act_directly": 3,
                "communicate_concern": 1,
                "hold_non_delegable_boundary": 2,
                "observe_prior_decision": 1,
                "offer_bounded_alternative": 1,
                "propose_option": 1,
                "set_plan": 10,
            },
        )
        self.assertEqual(len(branch["nodes"]), 12)
        timeline.verify_natural_timeline_trace(branch)
        for action in _dialogue_actions(branch):
            self.assertNotIn(
                OLD_SUFFIX,
                action["natural_presentation"]["bubble"]["text"],
            )
            self.assertNotRegex(
                action["natural_presentation"]["bubble"]["text"],
                r"本次模拟|这次模拟|模拟里|受控表达|现实承诺|现实关系决定",
            )

    def test_saved_replay_is_a_deep_copy_and_v27_freeze_is_unchanged(self) -> None:
        replayed = timeline.replay_saved(self.root)
        self.assertEqual(replayed, self.root)
        self.assertIsNot(replayed, self.root)
        changed = deepcopy(replayed)
        changed["result"]["stats"]["agent_actions"] = 0
        with self.assertRaises(timeline.TimelinePresentationError) as caught:
            timeline.verify_natural_timeline_trace(changed)
        self.assertEqual(caught.exception.code, "TIMELINE_TRACE_MISMATCH")

        frozen = V27_ROOT / "artifacts" / "development-freeze-v1.json"
        self.assertEqual(
            hashlib.sha256(frozen.read_bytes()).hexdigest().upper(),
            "F10AD0EF16CA29A38320468B75443DB6A9072FBC1C8222B877753BD114956CDA",
        )
        report = (
            V28_ROOT
            / "artifacts"
            / "offline-timeline-rehearsal-v1.json"
        )
        self.assertEqual(report.stat().st_size, 35_564)
        self.assertEqual(
            hashlib.sha256(report.read_bytes()).hexdigest().upper(),
            "1F429B26B9E9F2AA278F5FD5A59875B0F34246F1031C29EA6F5E4F3999BED6EF",
        )
        report_text = report.read_text(encoding="utf-8")
        self.assertNotIn("private_reason", report_text)
        self.assertNotIn("artifact_path", report_text)

    def test_flash_only_v28_wire_contracts_and_default_closed_clients(self) -> None:
        action = self.dialogue[0]
        request = timeline.generation_request(action)
        generated_body = natural_adapters.generator_request_body(request)
        generated = json.loads(generated_body.decode("utf-8"))
        self.assertEqual(generated["model"], "deepseek-flash")
        self.assertEqual(
            json.loads(generated["messages"][1]["content"]),
            request,
        )
        self.assertIn(
            "不要把“本次模拟”",
            generated["messages"][0]["content"],
        )

        frame = timeline.seal_utterance_frame(action)
        bundle = timeline.parse_utterance_candidate(
            json.dumps(
                {
                    "speaker_id": frame["speaker"]["id"],
                    "utterance_text": "测试候选。",
                },
                ensure_ascii=False,
            ),
            action,
        )
        review_request = timeline.review_request(action, bundle)
        reviewed_body = natural_adapters.reviewer_request_body(review_request)
        reviewed = json.loads(reviewed_body.decode("utf-8"))
        self.assertEqual(reviewed["model"], "deepseek-flash")
        self.assertEqual(
            json.loads(reviewed["messages"][1]["content"]),
            review_request,
        )
        self.assertIn(
            timeline.REVIEW_SCHEMA,
            reviewed["messages"][0]["content"],
        )

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            calls = {"credential": 0}

            def forbidden_loader() -> str:
                calls["credential"] += 1
                raise AssertionError("default-closed adapter must not load a key")

            generator = (
                natural_adapters.DeepSeekTimelineUtteranceGeneratorClient(
                    root / "generation.json",
                    authorization=None,
                    max_calls=7,
                    run_cap=Decimal("0.10"),
                    credential_loader=forbidden_loader,
                )
            )
            self.assertFalse(generator.live_enabled)
            with self.assertRaises(natural_adapters.AdapterError) as caught:
                generator.generate(request)
            self.assertEqual(
                caught.exception.code,
                "LIVE_AUTHORIZATION_REQUIRED",
            )
            self.assertEqual(calls["credential"], 0)
            self.assertFalse((root / "generation.json").exists())

            with self.assertRaises(natural_adapters.AdapterError) as caught:
                natural_adapters.DeepSeekTimelineUtteranceReviewerClient(
                    root / "review.json",
                    authorization="V27_CONTROLLED_NATURAL_UTTERANCE",
                )
            self.assertEqual(
                caught.exception.code,
                "AUTHORIZATION_INVALID",
            )
            self.assertFalse((root / "review.json").exists())


def _dialogue_actions_from_source(run: dict[str, object]):
    return [
        action
        for node in run["nodes"]
        for action in node["actions"]
        if timeline.presentation_mode(
            action["structured_action"]["action_type"]
        )
        == "dialogue"
    ]


if __name__ == "__main__":
    unittest.main()
