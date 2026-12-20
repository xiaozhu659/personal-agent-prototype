"""Offline tests for the model-first Han Xu v3 evaluation."""

from __future__ import annotations

from contextlib import redirect_stdout
import csv
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_stage_c_hanxu_v3_model_first as model_first_run
import stage_c_formal_eval as base
import stage_c_formal_eval_hanxu_v3 as profile_formal
import stage_c_formal_eval_hanxu_v3_model_first as formal
import stage_c_hanxu_v3_compare as compare


ENTRY_COLUMNS = (
    "id", "content", "category", "status", "source_type", "source_ref",
    "recorded_at", "scene", "condition", "confidence", "sensitivity",
    "last_confirmed_at", "expression_kind", "source_scope", "valid_until",
    "answer_kind", "material_kind", "one_off",
)


def question_fixture() -> str:
    lines = [
        "# synthetic questions", "",
        "| 题号 | 类别 | 问题 | 标签 |",
        "| --- | --- | --- | --- |",
    ]
    for index in range(20):
        category = base.EXPECTED_CATEGORIES[index // 4]
        lines.append(
            f"| C{index + 1:02} | {category} | 冻结问题 {index + 1:02} | 首轮 |"
        )
    return "\n".join(lines) + "\n"


def scoring_fixture() -> str:
    lines = [",".join(base.SCORE_COLUMNS)]
    for question_id in base.EXPECTED_QUESTION_IDS:
        for code in base.EXPECTED_BLIND_CODES:
            lines.append(f"{question_id},{code},,,,,")
    return "\n".join(lines) + "\n"


def create_profile(path: Path) -> None:
    database = sqlite3.connect(path)
    try:
        database.execute(
            "CREATE TABLE entries ("
            + ", ".join(f"{column} TEXT NOT NULL" for column in ENTRY_COLUMNS)
            + ")"
        )
        placeholders = ", ".join("?" for _ in ENTRY_COLUMNS)
        database.execute(
            f"INSERT INTO entries VALUES ({placeholders})",
            (
                "TEST-01", "合成测试画像", "事实", "用户确认", "本人填写",
                "TEST", "2026-12-16T00:00:00+00:00", "大学宿舍", "", "高",
                "低", "2026-12-16T00:00:00+00:00", "不适用", "合成测试",
                "", "有描述", "本人资料", "0",
            ),
        )
        database.commit()
    finally:
        database.close()


def complete_items() -> list[dict[str, str]]:
    items = []
    for index, question_id in enumerate(base.EXPECTED_QUESTION_IDS):
        items.append({
            "question_id": question_id,
            "condition": "乙",
            "blind_code": "K",
            "answer": f"MODEL-K-{index + 1:02}",
        })
        items.append({
            "question_id": question_id,
            "condition": "甲",
            "blind_code": "R",
            "answer": f"MODEL-R-{index + 1:02}",
        })
    return items


class ModelFirstFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.sandbox = Path(self.temp.name)
        self.root = self.sandbox / "project"
        self.local = self.sandbox / "local"
        (self.root / "pkg").mkdir(parents=True)
        (self.root / "留出").mkdir()
        (self.root / "画像").mkdir()
        (self.root / "评分").mkdir()
        for name in ("contract.py", "runner.py", "compare.py"):
            (self.root / "pkg" / name).write_text(
                f"NAME = {name!r}\n", encoding="utf-8",
            )
        self.questions = self.root / "留出" / "questions.md"
        self.questions.write_text(question_fixture(), encoding="utf-8")
        self.profile = self.root / "画像" / "profile.sqlite3"
        create_profile(self.profile)
        self.scores = self.root / "评分" / "scores.csv"
        self.scores.write_text(scoring_fixture(), encoding="utf-8")
        profile_sha = hashlib.sha256(self.profile.read_bytes()).hexdigest().upper()
        self.enterContext(patch.object(formal, "PROJECT_ROOT", self.root))
        self.enterContext(patch.object(formal, "PROTOTYPE", self.root / "pkg"))
        self.enterContext(patch.object(
            formal,
            "CODE_FILES",
            (
                Path("pkg/contract.py"),
                Path("pkg/runner.py"),
                Path("pkg/compare.py"),
            ),
        ))
        self.enterContext(patch.object(
            profile_formal, "PROJECT_ROOT", self.root,
        ))
        self.enterContext(patch.object(
            profile_formal, "PROTOTYPE", self.root / "pkg",
        ))
        self.enterContext(patch.object(
            profile_formal, "INITIAL_QUESTIONS", self.questions,
        ))
        self.enterContext(patch.object(
            profile_formal, "PROFILE", self.profile,
        ))
        self.enterContext(patch.object(
            profile_formal, "SCORING_TEMPLATE", self.scores,
        ))
        self.enterContext(patch.object(
            profile_formal, "EXPECTED_PROFILE_ENTRY_COUNT", 1,
        ))
        self.enterContext(patch.object(
            profile_formal, "EXPECTED_PROFILE_SHA256", profile_sha,
        ))
        self.enterContext(patch.object(
            formal, "_local_appdata", return_value=self.local,
        ))

    def freeze(self) -> tuple[Path, str]:
        path = self.root / "manifest.json"
        formal.write_manifest(path, self.root)
        return path, base._sha256(path)

    def archive_path(self) -> Path:
        return self.local / "model-answers.json"

    def complete_archive(self) -> tuple[Path, Path]:
        manifest, manifest_sha = self.freeze()
        path = self.archive_path()
        archive = formal.ModelAnswerArchive(
            path,
            manifest_sha256=manifest_sha,
            marker_claimed_at=base._utc_now(),
        )
        for item in complete_items():
            archive.append(item)
        archive.finalize(SimpleNamespace(
            status="completed",
            completed_questions=20,
            reason_code="none",
        ))
        return manifest, path


class ManifestTests(ModelFirstFixture):
    def test_manifest_freezes_model_first_order_and_excludes_answers(self):
        path, _ = self.freeze()
        manifest = formal.verify_manifest(path, self.root)
        self.assertEqual(manifest["evaluation_id"], formal.EVALUATION_ID)
        self.assertEqual(manifest["workflow_order"], [
            "model_answers_sealed",
            "participant_answers_completed",
            "offline_comparison",
            "blind_scoring",
        ])
        self.assertFalse(manifest["answer_files_read"])
        self.assertFalse(manifest["reserve_questions_read"])
        self.assertFalse(manifest["model_answers_in_participant_materials"])
        self.assertFalse(
            manifest["model_answers_exposed_before_participant_completion"]
        )
        self.assertTrue(all(
            "答案" not in name and "阶段D" not in name
            for name in manifest["fixed_inputs"]
        ))

    def test_code_change_after_freeze_blocks(self):
        path, _ = self.freeze()
        code = self.root / "pkg" / "runner.py"
        original = code.read_text(encoding="utf-8")
        code.write_text("changed\n", encoding="utf-8")
        try:
            with self.assertRaises(formal.FormalEvaluationError):
                formal.verify_manifest(path, self.root)
        finally:
            code.write_text(original, encoding="utf-8")
        formal.verify_manifest(path, self.root)


class MarkerAndLiveTests(ModelFirstFixture):
    def test_marker_is_model_first_specific_and_not_reusable(self):
        manifest, manifest_sha = self.freeze()
        marker = self.local / "once.marker"
        payload = formal.claim_one_shot_marker(
            marker, manifest_sha256=manifest_sha,
        )
        self.assertEqual(payload["evaluation_id"], formal.EVALUATION_ID)
        self.assertEqual(
            formal.read_owned_marker(marker, manifest_path=manifest)[
                "manifest_sha256"
            ],
            manifest_sha,
        )
        with self.assertRaises(FileExistsError):
            formal.claim_one_shot_marker(
                marker, manifest_sha256=manifest_sha,
            )
        wrong = dict(payload)
        wrong["evaluation_id"] = profile_formal.EVALUATION_ID
        marker.write_text(json.dumps(wrong), encoding="utf-8")
        with self.assertRaises(formal.FormalEvaluationError):
            formal.read_owned_marker(marker, manifest_path=manifest)

    def test_live_wrapper_claims_marker_then_launches_model_first_runner(self):
        manifest, _ = self.freeze()
        marker = self.local / "once.marker"
        answers = self.local / "answers.json"
        launched: list[list[str]] = []

        def launch(command, *, cwd):
            self.assertTrue(marker.is_file())
            self.assertEqual(Path(command[4]).name, "run_stage_c_hanxu_v3_model_first.py")
            self.assertIn("--answers", command)
            self.assertEqual(Path(command[command.index("--answers") + 1]), answers)
            self.assertEqual(cwd, self.root)
            launched.append(command)
            return 9

        with patch.object(
            formal.subprocess, "call", side_effect=launch,
        ), redirect_stdout(io.StringIO()):
            result = formal.main([
                "live", "--manifest", str(manifest),
                "--marker", str(marker), "--answers", str(answers),
            ])
        self.assertEqual(result, 9)
        self.assertEqual(len(launched), 1)
        formal.read_owned_marker(marker, manifest_path=manifest)

    def test_live_wrapper_refuses_existing_archive_before_claiming_marker(self):
        manifest, _ = self.freeze()
        marker = self.local / "once.marker"
        answers = self.local / "answers.json"
        answers.parent.mkdir(parents=True, exist_ok=True)
        answers.write_text("{}", encoding="utf-8")
        with patch.object(
            formal.subprocess, "call",
            side_effect=AssertionError("must not launch"),
        ), redirect_stdout(io.StringIO()):
            result = formal.main([
                "live", "--manifest", str(manifest),
                "--marker", str(marker), "--answers", str(answers),
            ])
        self.assertEqual(result, 1)
        self.assertFalse(marker.exists())


class ArchiveTests(ModelFirstFixture):
    def test_answers_are_incomplete_until_all_pairs_finish(self):
        _, manifest_sha = self.freeze()
        path = self.archive_path()
        archive = formal.ModelAnswerArchive(
            path,
            manifest_sha256=manifest_sha,
            marker_claimed_at=base._utc_now(),
        )
        items = complete_items()
        for item in items[:-1]:
            archive.append(item)
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["status"], "incomplete")
        self.assertEqual(len(payload["answers"]), 39)
        with self.assertRaises(formal.FormalEvaluationError):
            formal.read_answer_archive(path, require_complete=True)
        archive.append(items[-1])
        archive.finalize(SimpleNamespace(
            status="completed", completed_questions=20, reason_code="none",
        ))
        checked = formal.read_answer_archive(path, require_complete=True)
        self.assertEqual(checked["status"], "complete")
        self.assertEqual(len(checked["answers"]), 40)
        self.assertFalse(checked["participant_answers_read"])
        self.assertFalse(checked["contains_api_key"])
        self.assertNotIn("fictional-key", path.read_text(encoding="utf-8"))

    def test_archive_cannot_be_written_inside_project(self):
        with self.assertRaises(formal.FormalEvaluationError):
            formal.ModelAnswerArchive(
                self.root / "answers.json",
                manifest_sha256="A" * 64,
                marker_claimed_at=base._utc_now(),
            )

    def test_archive_must_match_current_manifest(self):
        manifest, path_answers = self.complete_archive()
        other_manifest = self.local / "other-manifest.json"
        other_manifest.write_text("{}", encoding="utf-8")
        with self.assertRaises(formal.FormalEvaluationError):
            formal.read_answer_archive(
                path_answers, manifest_path=other_manifest,
            )
        formal.read_answer_archive(path_answers, manifest_path=manifest)

    def test_execute_live_buffers_answers_and_never_prints_them(self):
        manifest, _ = self.freeze()
        marker = self.local / "once.marker"
        formal.claim_one_shot_marker(
            marker, manifest_sha256=base._sha256(manifest),
        )
        answers = self.archive_path()
        run_log = self.local / "runs.jsonl"

        def fake_run(questions, api_key, ledger, profile, **kwargs):
            buffered = kwargs["buffered_results"]
            for item in complete_items():
                buffered.append(item)
            return SimpleNamespace(
                status="completed",
                completed_questions=20,
                reason_code="none",
                exit_code=0,
            )

        output = io.StringIO()
        with patch.object(
            model_first_run.profile_run,
            "run_live_for_profile",
            side_effect=fake_run,
        ), patch.object(
            formal, "default_run_log_path", return_value=run_log,
        ), redirect_stdout(output):
            result = model_first_run.execute_live(
                [{"id": "ignored", "text": "ignored"}],
                "fictional-key",
                self.local / "ledger.json",
                self.profile,
                manifest_path=manifest,
                marker_path=marker,
                answers_path=answers,
            )
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(output.getvalue(), "")
        self.assertNotIn("MODEL-K-01", output.getvalue())
        self.assertEqual(
            formal.read_answer_archive(answers)["status"], "complete",
        )

    def test_runner_dry_run_reads_no_profile_or_credential(self):
        with patch.object(
            formal.profile_contract, "validate_profile",
            side_effect=AssertionError("profile read"),
        ), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(model_first_run.main([]), 0)
        self.assertIn("model_answers_exposed=no", output.getvalue())
        self.assertIn("profile_owner=韩旭", output.getvalue())


class ComparisonPageTests(ModelFirstFixture):
    def test_page_contains_only_anonymous_k_r_model_answers(self):
        _, answers = self.complete_archive()
        archive = formal.read_answer_archive(answers)
        html = compare.build_comparison_html(archive, root=self.root)
        self.assertIn("MODEL-K-01", html)
        self.assertIn("MODEL-R-20", html)
        self.assertIn("dorm-holdout-answers-v1", html)
        self.assertIn("韩旭-v3-首轮模型先答评分量表.csv", html)
        self.assertNotIn('"condition"', html)
        self.assertNotIn("fictional-key", html)
        self.assertNotIn("MODEL-K-01</script>", html)

    def test_script_payload_escapes_closing_script(self):
        archive = {
            "status": "complete",
            "answers": [
                item | {
                    "answer": item["answer"] + "</script><script>alert(1)</script>",
                }
                for item in complete_items()
            ],
        }
        html = compare.build_comparison_html(archive, root=self.root)
        self.assertNotIn("</script><script>alert(1)</script>", html)
        self.assertIn("\\u003c/script\\u003e", html)

    def test_page_output_must_be_outside_project_and_never_overwritten(self):
        _, answers = self.complete_archive()
        archive = formal.read_answer_archive(answers)
        with self.assertRaises(formal.FormalEvaluationError):
            compare.write_comparison_page(
                archive, self.root / "page.html", root=self.root,
            )
        destination = self.local / "page.html"
        compare.write_comparison_page(archive, destination, root=self.root)
        original = destination.read_bytes()
        with self.assertRaises(FileExistsError):
            compare.write_comparison_page(
                archive, destination, root=self.root,
            )
        self.assertEqual(destination.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
