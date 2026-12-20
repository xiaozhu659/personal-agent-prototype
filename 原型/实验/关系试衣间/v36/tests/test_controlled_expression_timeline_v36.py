"""Offline tests for v36 two-channel life timeline integration and archive."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
V36_ROOT = HERE.parent
if str(V36_ROOT) not in sys.path:
    sys.path.insert(0, str(V36_ROOT))

from demo_v36 import run_all  # noqa: E402
from timeline_archive import (  # noqa: E402
    ArchiveError,
    TimelineArchive,
)
from timeline_integration import (  # noqa: E402
    BOUNDARY,
    EXPECTED_V34_ARTIFACT_SHA256,
    EXPECTED_V34_FILE_SHA256,
    EXPECTED_V35_ARTIFACT_SHA256,
    EXPECTED_V35_FILE_SHA256,
    PresentationError,
    assemble_timeline,
    canonical_sha256,
    load_and_assemble,
    replay_case,
    validate_bundle,
    validate_case_bundle,
)


def _reseal_entry(entry: dict) -> None:
    entry["presentation_entry_sha256"] = canonical_sha256({
        key: value
        for key, value in entry.items()
        if key != "presentation_entry_sha256"
    })


def _reseal_case(case: dict) -> None:
    for entry in case["timeline"]:
        _reseal_entry(entry)
    case["artifact_sha256"] = canonical_sha256({
        key: value
        for key, value in case.items()
        if key != "artifact_sha256"
    })


def _reseal_bundle(bundle: dict) -> None:
    for case in bundle["cases"]:
        _reseal_case(case)
    bundle["artifact_sha256"] = canonical_sha256({
        key: value
        for key, value in bundle.items()
        if key != "artifact_sha256"
    })


class ControlledExpressionTimelineV36Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.bundle = load_and_assemble()

    def test_default_assembly_preserves_all_decisions_memories_and_channels(self) -> None:
        validate_bundle(self.bundle)
        self.assertEqual(
            self.bundle["source"]["v34"],
            {
                "file_sha256": EXPECTED_V34_FILE_SHA256,
                "artifact_sha256": EXPECTED_V34_ARTIFACT_SHA256,
                "schema": "relationship-fitting-room-v34-development-run-v1",
            },
        )
        self.assertEqual(
            self.bundle["source"]["v35"],
            {
                "file_sha256": EXPECTED_V35_FILE_SHA256,
                "artifact_sha256": EXPECTED_V35_ARTIFACT_SHA256,
                "schema": (
                    "relationship-fitting-room-v35-controlled-expression-"
                    "development-run-v1"
                ),
            },
        )
        self.assertEqual(self.bundle["boundary"], BOUNDARY)
        self.assertEqual(
            self.bundle["counts"],
            {
                "case_count": 3,
                "timeline_entry_count": 38,
                "dialogue_bubble_count": 18,
                "host_record_count": 20,
                "public_decision_count": 18,
                "arrangement_count": 3,
                "open_item_count": 3,
                "pending_human_count": 2,
            },
        )
        self.assertEqual(
            [
                (
                    case["case_id"],
                    case["counts"]["timeline_entries"],
                    case["counts"]["dialogue_bubbles"],
                    case["counts"]["host_records"],
                    case["counts"]["arrangements"],
                    case["counts"]["open_items"],
                    case["counts"]["pending_human"],
                )
                for case in self.bundle["cases"]
            ],
            [
                ("V34LIFE-A", 16, 7, 9, 1, 2, 0),
                ("V34LIFE-B", 9, 4, 5, 1, 0, 1),
                ("V34LIFE-C", 13, 7, 6, 1, 1, 1),
            ],
        )
        self.assertEqual(
            [
                case["completion"]["completed_planned_period"]
                for case in self.bundle["cases"]
            ],
            [True, True, False],
        )
        self.assertTrue(
            self.bundle["cases"][2]["completion"][
                "stopped_by_explicit_exit"
            ]
        )
        self.assertFalse(self.bundle["boundary"]["real_model_output"])
        self.assertEqual(self.bundle["external_model_calls"], 0)
        self.assertTrue(self.bundle["simulation_only"])

    def test_every_dialogue_is_the_reviewed_bubble_with_labels_outside(self) -> None:
        seen: set[str] = set()
        for case in self.bundle["cases"]:
            self.assertEqual(
                case["replay"]["step_count"],
                len(case["timeline"]),
            )
            self.assertFalse(case["replay"]["executes_agents"])
            for entry, step in zip(
                case["timeline"],
                case["replay"]["steps"],
            ):
                self.assertEqual(step["step"], entry["sequence"])
                self.assertEqual(step["entry_id"], entry["entry_id"])
                self.assertEqual(step["time_label"], entry["time_label"])
                self.assertEqual(step["channel"], entry["channel"])
                if entry["channel"] != "dialogue":
                    continue
                view = entry["owner_detail"]["expression_view"]
                public = entry["public_presentation"]
                source_entry = entry["owner_detail"]["source_entry"]
                self.assertEqual(source_entry["kind"], "public_decision")
                self.assertEqual(
                    entry["owner_detail"]["visibility"],
                    "project_lead_only",
                )
                self.assertEqual(public["type"], "character_bubble")
                self.assertEqual(public["speaker_id"], view["actor_id"])
                self.assertEqual(public["speaker_name"], view["actor_name"])
                self.assertEqual(public["text"], view["utterance"]["text"])
                self.assertEqual(public["labels"], view["labels"])
                self.assertEqual(
                    public["expression_evidence"]["kind"],
                    "offline_controlled_expression_fixture",
                )
                self.assertFalse(
                    public["expression_evidence"]["real_model_output"]
                )
                self.assertTrue(public["expression_evidence"]["reviewed"])
                self.assertEqual(
                    public["expression_evidence"]["verdict"],
                    "faithful",
                )
                self.assertEqual(
                    public["expression_evidence"]["view_digest"],
                    view["view_digest"],
                )
                self.assertFalse(view["host_suffix_appended"])
                self.assertFalse(view["model_text_used_to_choose_labels"])
                self.assertEqual(
                    view["decision_id"],
                    source_entry["decision_id"],
                )
                self.assertEqual(view["action_type"], source_entry["action"])
                self.assertNotIn("source_entry", public)
                self.assertNotIn("expression_view", public)
                seen.add(view["decision_id"])
        self.assertEqual(len(seen), 18)

    def test_all_other_positions_remain_complete_host_records(self) -> None:
        host_kinds: list[str] = []
        prior_time = {}
        for case in self.bundle["cases"]:
            prior = (-1, -1)
            for entry in case["timeline"]:
                source_entry = entry["owner_detail"]["source_entry"]
                public = entry["public_presentation"]
                now = (entry["day"], entry["minute"])
                self.assertGreaterEqual(now, prior)
                prior = now
                self.assertEqual(
                    entry["source_entry_sha256"],
                    canonical_sha256(source_entry),
                )
                if entry["source_kind"] == "public_decision":
                    self.assertEqual(entry["channel"], "dialogue")
                    continue
                self.assertEqual(entry["channel"], "host_record")
                self.assertIsNone(entry["actor"])
                self.assertNotIn(
                    "expression_view",
                    entry["owner_detail"],
                )
                self.assertEqual(public["type"], "host_record")
                self.assertEqual(public["title"], source_entry["title"])
                self.assertEqual(public["text"], source_entry["text"])
                self.assertEqual(
                    public["labels"],
                    source_entry["labels"],
                )
                host_kinds.append(entry["source_kind"])
            prior_time[case["case_id"]] = prior
        self.assertEqual(len(host_kinds), 20)
        for required in (
            "simulation_event",
            "arrangement_created",
            "arrangement_started",
            "arrangement_observed",
            "standing_arrangement_applied",
            "simulation_period_complete",
            "simulation_stopped_explicit_exit",
        ):
            self.assertIn(required, host_kinds)
        self.assertEqual(prior_time["V34LIFE-C"][0], 2)
        outcomes = {
            case["case_id"]: case["outcomes"]
            for case in self.bundle["cases"]
        }
        self.assertTrue(
            all(
                not item["human_confirmed"]
                and item["terms"]["scope"] == "simulation_only"
                for case in outcomes.values()
                for item in case["arrangements"]
            )
        )
        self.assertEqual(
            len(outcomes["V34LIFE-A"]["open_items"]),
            2,
        )
        self.assertEqual(
            outcomes["V34LIFE-B"]["pending_human"][0]["kind"],
            "reality_decision",
        )
        self.assertEqual(
            outcomes["V34LIFE-C"]["pending_human"][0]["kind"],
            "privacy",
        )

    def test_default_bundle_is_deterministic_and_replay_is_read_only(self) -> None:
        again = load_and_assemble()
        self.assertEqual(
            again["artifact_sha256"],
            self.bundle["artifact_sha256"],
        )
        replay = replay_case(self.bundle["cases"][0])
        self.assertEqual(replay["case_id"], "V34LIFE-A")
        self.assertFalse(replay["executes_agents"])
        self.assertEqual(replay["external_model_calls"], 0)
        self.assertEqual(len(replay["steps"]), 16)
        self.assertEqual(
            replay["steps"][0]["channel"],
            "host_record",
        )
        self.assertEqual(
            replay["steps"][1]["channel"],
            "dialogue",
        )
        self.assertEqual(
            replay["source_case_artifact_sha256"],
            self.bundle["cases"][0]["artifact_sha256"],
        )
        self.assertEqual(
            replay["outcomes"],
            self.bundle["cases"][0]["outcomes"],
        )

    def test_presentation_tampering_fails_closed_even_if_resealed(self) -> None:
        tampered = deepcopy(self.bundle)
        dialogue = next(
            entry
            for entry in tampered["cases"][0]["timeline"]
            if entry["channel"] == "dialogue"
        )
        dialogue["public_presentation"]["text"] = "被改写的气泡"
        with self.assertRaises(PresentationError) as caught:
            validate_bundle(tampered)
        self.assertEqual(caught.exception.code, "BUNDLE_TAMPERED")

        _reseal_bundle(tampered)
        with self.assertRaises(PresentationError) as caught:
            validate_bundle(tampered)
        self.assertEqual(caught.exception.code, "ENTRY_TAMPERED")

        fake_host = deepcopy(self.bundle)
        host = next(
            entry
            for entry in fake_host["cases"][0]["timeline"]
            if entry["channel"] == "host_record"
        )
        host["channel"] = "dialogue"
        _reseal_bundle(fake_host)
        with self.assertRaises(PresentationError) as caught:
            validate_bundle(fake_host)
        self.assertEqual(caught.exception.code, "ENTRY_TAMPERED")

    def test_replay_or_outcome_tampering_fails_after_reseal(self) -> None:
        bad_replay = deepcopy(self.bundle)
        bad_replay["cases"][1]["replay"]["steps"].reverse()
        _reseal_bundle(bad_replay)
        with self.assertRaises(PresentationError) as caught:
            validate_case_bundle(bad_replay["cases"][1])
        self.assertEqual(caught.exception.code, "CASE_INVALID")

        bad_outcome = deepcopy(self.bundle)
        bad_outcome["cases"][0]["outcomes"]["open_items"].pop()
        _reseal_bundle(bad_outcome)
        with self.assertRaises(PresentationError) as caught:
            validate_bundle(bad_outcome)
        self.assertEqual(caught.exception.code, "CASE_INVALID")

        bad_boundary = deepcopy(self.bundle)
        bad_boundary["boundary"]["real_model_output"] = True
        _reseal_bundle(bad_boundary)
        with self.assertRaises(PresentationError) as caught:
            validate_bundle(bad_boundary)
        self.assertEqual(caught.exception.code, "BUNDLE_BOUNDARY_INVALID")

    def test_v34_v35_source_tampering_and_wrong_file_hashes_reject(self) -> None:
        v34 = json.loads(
            (V36_ROOT.parent / "v34" / "artifacts" / "development-run-v34.json")
            .read_text(encoding="utf-8")
        )
        v35 = json.loads(
            (V36_ROOT.parent / "v35" / "artifacts" / "development-run-v35.json")
            .read_text(encoding="utf-8")
        )
        bad_v34 = deepcopy(v34)
        bad_v34["cases"][0]["report"]["timeline"][0]["text"] += "篡改"
        bad_v34["artifact_sha256"] = canonical_sha256({
            key: value
            for key, value in bad_v34.items()
            if key != "artifact_sha256"
        })
        with self.assertRaises(PresentationError) as caught:
            assemble_timeline(
                bad_v34,
                v35,
                v34_file_sha256=EXPECTED_V34_FILE_SHA256,
                v35_file_sha256=EXPECTED_V35_FILE_SHA256,
            )
        self.assertEqual(caught.exception.code, "V34_REPORT_TAMPERED")

        bad_v35 = deepcopy(v35)
        bad_v35["views"][0]["utterance"]["text"] += "篡改"
        bad_v35["artifact_sha256"] = canonical_sha256({
            key: value
            for key, value in bad_v35.items()
            if key != "artifact_sha256"
        })
        with self.assertRaises(PresentationError) as caught:
            assemble_timeline(
                v34,
                bad_v35,
                v34_file_sha256=EXPECTED_V34_FILE_SHA256,
                v35_file_sha256=EXPECTED_V35_FILE_SHA256,
            )
        self.assertEqual(caught.exception.code, "V35_VIEW_TAMPERED")

        with self.assertRaises(PresentationError) as caught:
            assemble_timeline(
                v34,
                v35,
                v34_file_sha256="0" * 64,
                v35_file_sha256=EXPECTED_V35_FILE_SHA256,
            )
        self.assertEqual(caught.exception.code, "SOURCE_FILE_MISMATCH")

        wrong_decision = deepcopy(v35)
        first_two_views = wrong_decision["views"][:2]
        first_two_views[0]["decision_id"], first_two_views[1]["decision_id"] = (
            first_two_views[1]["decision_id"],
            first_two_views[0]["decision_id"],
        )
        for view in first_two_views:
            view["view_digest"] = canonical_sha256({
                key: value
                for key, value in view.items()
                if key != "view_digest"
            })
        wrong_decision["artifact_sha256"] = canonical_sha256({
            key: value
            for key, value in wrong_decision.items()
            if key != "artifact_sha256"
        })
        with self.assertRaises(PresentationError) as caught:
            assemble_timeline(
                v34,
                wrong_decision,
                v34_file_sha256=EXPECTED_V34_FILE_SHA256,
                v35_file_sha256=EXPECTED_V35_FILE_SHA256,
            )
        self.assertEqual(caught.exception.code, "CROSS_SOURCE_MISMATCH")

    def test_sqlite_append_restart_list_replay_and_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "timeline-v36.sqlite3"
            archive = TimelineArchive(path)
            saved = archive.save_bundle(self.bundle)
            self.assertEqual(saved["status"], "saved")
            self.assertEqual(saved["case_ids"], [
                "V34LIFE-A",
                "V34LIFE-B",
                "V34LIFE-C",
            ])
            metadata = archive.list_cases()
            self.assertEqual(len(metadata), 3)
            self.assertTrue(all(
                set(item) == {
                    "case_id",
                    "record_sha256",
                    "sealed_artifact_sha256",
                    "created_at",
                }
                for item in metadata
            ))
            self.assertNotIn("text", json.dumps(metadata))
            reopened = TimelineArchive(path)
            integrity = reopened.integrity_check()
            self.assertEqual(integrity["status"], "ok")
            self.assertEqual(integrity["case_count"], 3)
            self.assertEqual(integrity["audit_event_count"], 3)
            self.assertEqual(integrity["timeline_entry_count"], 38)
            self.assertEqual(integrity["dialogue_bubble_count"], 18)
            self.assertEqual(integrity["host_record_count"], 20)
            self.assertFalse(integrity["executes_agents"])
            self.assertEqual(integrity["external_model_calls"], 0)
            loaded = reopened.load_all_cases()
            self.assertEqual(
                [item["artifact_sha256"] for item in loaded],
                [item["artifact_sha256"] for item in self.bundle["cases"]],
            )
            self.assertEqual(
                reopened.load_case("V34LIFE-B"),
                self.bundle["cases"][1],
            )
            replay = reopened.replay("V34LIFE-C")
            self.assertEqual(len(replay["steps"]), 13)
            self.assertEqual(
                reopened.integrity_check(),
                integrity,
            )
            with self.assertRaises(ArchiveError) as caught:
                archive.save_bundle(self.bundle)
            self.assertEqual(caught.exception.code, "CASE_EXISTS")
            self.assertEqual(archive.integrity_check()["audit_event_count"], 3)

    def test_sqlite_capacity_is_atomic_and_tampering_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            limited = TimelineArchive(root / "limited.sqlite3", max_cases=2)
            with self.assertRaises(ArchiveError) as caught:
                limited.save_bundle(self.bundle)
            self.assertEqual(caught.exception.code, "ARCHIVE_CAPACITY")
            self.assertEqual(limited.list_cases(), [])
            self.assertEqual(
                limited.integrity_check()["audit_event_count"],
                0,
            )

            tampered_path = root / "tampered.sqlite3"
            archive = TimelineArchive(tampered_path)
            archive.save_bundle(self.bundle)
            connection = sqlite3.connect(tampered_path)
            try:
                connection.execute(
                    "UPDATE timeline_cases SET artifact_json = "
                    "REPLACE(artifact_json, 'V34LIFE-A', 'V34LIFE-X') "
                    "WHERE case_id = 'V34LIFE-A'"
                )
                connection.commit()
            finally:
                connection.close()
            with self.assertRaises(ArchiveError) as caught:
                TimelineArchive(tampered_path).load_case("V34LIFE-A")
            self.assertEqual(caught.exception.code, "ARCHIVE_TAMPERED")
            with self.assertRaises(ArchiveError):
                TimelineArchive(tampered_path).integrity_check()

            audit_path = root / "audit.sqlite3"
            audit_archive = TimelineArchive(audit_path)
            audit_archive.save_bundle(self.bundle)
            connection = sqlite3.connect(audit_path)
            try:
                connection.execute(
                    "UPDATE timeline_audit_events SET prev_hash = ? "
                    "WHERE event_seq = 2",
                    ("0" * 64,),
                )
                connection.commit()
            finally:
                connection.close()
            with self.assertRaises(ArchiveError) as caught:
                TimelineArchive(audit_path).integrity_check()
            self.assertEqual(caught.exception.code, "AUDIT_CHAIN_INVALID")

    def test_demo_rehearsal_needs_no_socket_and_summary_has_no_bubble_text(self) -> None:
        def forbidden(*args, **kwargs):
            raise AssertionError("v36 offline integration must not use sockets")

        with (
            patch.object(socket, "socket", side_effect=forbidden),
            patch.object(socket, "create_connection", side_effect=forbidden),
        ):
            bundle, summary = run_all()
        self.assertEqual(
            bundle["artifact_sha256"],
            self.bundle["artifact_sha256"],
        )
        self.assertTrue(summary["temporary_sqlite_restart_recovery"])
        self.assertEqual(
            summary["temporary_sqlite_integrity"]["status"],
            "ok",
        )
        self.assertTrue(summary["temporary_database_deleted"])
        self.assertEqual(summary["external_model_calls"], 0)
        self.assertFalse(summary["real_model_output"])
        self.assertFalse(summary["network_access"])
        self.assertFalse(summary["api_key_access"])
        encoded = json.dumps(summary, ensure_ascii=False)
        for case in bundle["cases"]:
            for entry in case["timeline"]:
                if entry["channel"] == "dialogue":
                    self.assertNotIn(
                        entry["public_presentation"]["text"],
                        encoded,
                    )
                else:
                    self.assertNotIn(
                        entry["public_presentation"]["text"],
                        encoded,
                    )

    def test_v34_and_v35_frozen_artifacts_remain_unchanged(self) -> None:
        root = V36_ROOT.parent
        expected = {
            (
                root
                / "v34"
                / "artifacts"
                / "development-run-v34.json"
            ): EXPECTED_V34_FILE_SHA256,
            (
                root
                / "v35"
                / "artifacts"
                / "development-run-v35.json"
            ): EXPECTED_V35_FILE_SHA256,
        }
        for path, digest in expected.items():
            with self.subTest(path=path.name):
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                    digest,
                )


if __name__ == "__main__":
    unittest.main()
