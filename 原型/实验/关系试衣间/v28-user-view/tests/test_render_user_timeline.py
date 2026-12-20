"""Offline tests for the isolated v28 complete user timeline view."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
VIEW_ROOT = HERE.parent
RELATIONSHIP_ROOT = VIEW_ROOT.parent
V28_ROOT = RELATIONSHIP_ROOT / "v28"
V24_ROOT = RELATIONSHIP_ROOT / "v24"
for directory in (VIEW_ROOT, V28_ROOT, V24_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import render_user_timeline as viewer  # noqa: E402
from evidence_vault import (  # noqa: E402
    EvidenceVault,
    empty_evidence_payload,
)
from offline_fixture_ports import (  # noqa: E402
    OfflineAtomEchoUtteranceGenerator,
    OfflineFaithfulUtteranceReviewer,
)
import run_timeline_development as runner  # noqa: E402
from timeline_execution import execute_captured_dialogue_action  # noqa: E402


class StoredMarkerGenerator(OfflineAtomEchoUtteranceGenerator):
    def generate(self, request: dict[str, object]) -> str:
        self._generation_calls += 1
        return json.dumps(
            {
                "speaker_id": request["actor_id"],
                "utterance_text": f"已保存气泡{self._generation_calls}",
            },
            ensure_ascii=False,
        )


def _payload(record: dict[str, object]) -> dict[str, object]:
    payload = empty_evidence_payload("c" * 32, record["freeze_sha256"])
    generator = StoredMarkerGenerator()
    reviewer = OfflineFaithfulUtteranceReviewer()
    for sequence, action in enumerate(
        record["dialogue_actions"],
        start=1,
    ):
        _row, evidence = execute_captured_dialogue_action(
            action,
            generator,
            reviewer,
            sequence=sequence,
        )
        payload["cases"].append(evidence)
    return payload


class UserTimelineViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.record = runner.load_freeze(viewer.FREEZE_PATH)
        cls.payload = _payload(cls.record)
        cls.projection = viewer.build_public_timeline(
            cls.record,
            deepcopy(cls.payload),
        )
        cls.html = viewer.render_timeline_html(cls.projection)

    def test_projection_is_complete_time_ordered_two_channel_timeline(self) -> None:
        self.assertEqual(self.projection["schema"], viewer.VIEW_SCHEMA)
        self.assertEqual(
            self.projection["summary"],
            {
                "days": 5,
                "simulated_hours": 110,
                "nodes": 12,
                "actions": 20,
                "bubbles": 7,
                "host_records": 13,
                "simulated_arrangements": 0,
                "open_items": 2,
                "pending_human": 1,
            },
        )
        groups = self.projection["groups"]
        self.assertEqual(len(groups), 12)
        self.assertEqual(groups[0]["time_label"], "第1天 09:00")
        self.assertEqual(groups[-1]["time_label"], "第5天 09:00")
        flat = [entry for group in groups for entry in group["entries"]]
        self.assertEqual(
            [entry["action_id"] for entry in flat if entry["mode"] == "dialogue"],
            ["A-003", "A-004", "A-008", "A-009", "A-010", "A-011", "A-012"],
        )
        self.assertTrue(
            all(entry["time_label"].strip() for entry in flat)
        )
        dialogue_texts = [
            entry["text"]
            for entry in flat
            if entry["mode"] == "dialogue"
        ]
        self.assertEqual(
            dialogue_texts,
            [f"已保存气泡{index}" for index in range(1, 8)],
        )

    def test_html_renders_all_actions_times_and_outcomes_without_audit_leak(
        self,
    ) -> None:
        text = self.html
        self.assertEqual(text.count('<article class="event-row"'), 20)
        self.assertEqual(
            text.count('<article class="event-row" data-mode="dialogue"'),
            7,
        )
        self.assertEqual(
            text.count('<article class="event-row" data-mode="host_record"'),
            13,
        )
        self.assertEqual(text.count('<section class="time-group"'), 12)
        self.assertIn("第1天", text)
        self.assertIn("09:00", text)
        self.assertIn("重演时间线", text)
        self.assertIn("仍开放的模拟事项", text)
        self.assertIn("待本人确认", text)
        for forbidden in (
            "private_reason",
            "structured_action",
            "generated_raw",
            "reviewed_raw",
            "candidate_text",
            "Authorization",
        ):
            self.assertNotIn(forbidden, text)

    def test_html_escapes_dynamic_text_and_keeps_local_only_csp(self) -> None:
        projection = deepcopy(self.projection)
        entry = projection["groups"][0]["entries"][0]
        entry["text"] = "<img src=x onerror=alert(1)>"
        text = viewer.render_timeline_html(projection)
        self.assertIn(
            "&lt;img src=x onerror=alert(1)&gt;",
            text,
        )
        self.assertNotIn("<img src=x onerror=alert(1)>", text)
        self.assertIn("connect-src 'none'", text)
        self.assertIn("img-src 'none'", text)
        self.assertIn("object-src 'none'", text)
        self.assertIn("form-action 'none'", text)
        self.assertNotIn("http://", text)
        self.assertNotIn("https://", text)
        self.assertNotIn("fetch(", text)

    def test_export_round_trip_uses_stored_evidence_and_keeps_vault_unchanged(
        self,
    ) -> None:
        cipher = runner.ProcessLocalRehearsalCipher()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            vault_path = root / "wording-evidence-v1.dpapi"
            vault = EvidenceVault(vault_path, cipher=cipher)
            vault.save(deepcopy(self.payload))
            before = vault.sha256()
            output = root / "run-1-user-timeline.html"
            with patch.object(
                socket,
                "socket",
                side_effect=AssertionError("network forbidden"),
            ):
                result = viewer.export_user_timeline(
                    vault_path,
                    output,
                    confirmation=viewer.EXPORT_CONFIRMATION,
                    cipher=cipher,
                )
            text = output.read_text(encoding="utf-8")
            self.assertTrue(result["ok"])
            self.assertTrue(result["vault_unchanged"])
            self.assertEqual(result["model_replay_calls"], 0)
            self.assertTrue(result["plaintext_exported"])
            self.assertEqual(result["nodes"], 12)
            self.assertEqual(result["actions"], 20)
            self.assertEqual(result["bubbles"], 7)
            self.assertEqual(result["host_records"], 13)
            self.assertEqual(result["open_items"], 2)
            self.assertEqual(result["pending_human"], 1)
            self.assertEqual(result["run_id"], "c" * 32)
            self.assertEqual(
                result["sha256"],
                hashlib.sha256(output.read_bytes()).hexdigest(),
            )
            self.assertEqual(vault.sha256(), before)
            for index in range(1, 8):
                self.assertIn(f"已保存气泡{index}", text)

    def test_export_requires_confirmation_and_refuses_repository_output(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "review.html"
            with self.assertRaises(viewer.UserTimelineError) as caught:
                viewer.write_new_html(output, "<!doctype html>", confirmation=None)
            self.assertEqual(
                caught.exception.code,
                "EXPORT_CONFIRMATION_REQUIRED",
            )
            self.assertFalse(output.exists())
        repo_output = VIEW_ROOT / "must-not-exist.html"
        with self.assertRaises(viewer.UserTimelineError) as caught:
            viewer.write_new_html(
                repo_output,
                "<!doctype html>",
                confirmation=viewer.EXPORT_CONFIRMATION,
            )
        self.assertEqual(caught.exception.code, "EXPORT_INSIDE_REPOSITORY")
        self.assertFalse(repo_output.exists())

    def test_tampered_or_incomplete_evidence_is_rejected(self) -> None:
        tampered = deepcopy(self.payload)
        tampered["cases"][0]["frame_digest"] = "0" * 64
        with self.assertRaises(viewer.UserTimelineError) as caught:
            viewer.build_public_timeline(self.record, tampered)
        self.assertEqual(caught.exception.code, "EVIDENCE_CASE_INVALID")

        incomplete = deepcopy(self.payload)
        incomplete["cases"] = incomplete["cases"][:-1]
        with self.assertRaises(viewer.UserTimelineError) as caught:
            viewer.build_public_timeline(self.record, incomplete)
        self.assertEqual(caught.exception.code, "EVIDENCE_COUNT_INVALID")

    def test_existing_output_is_never_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "timeline.html"
            viewer.write_new_html(
                output,
                self.html,
                confirmation=viewer.EXPORT_CONFIRMATION,
            )
            original = output.read_bytes()
            with self.assertRaises(FileExistsError):
                viewer.write_new_html(
                    output,
                    self.html + "changed",
                    confirmation=viewer.EXPORT_CONFIRMATION,
                )
            self.assertEqual(output.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
