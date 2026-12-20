"""Offline tests for the separate Han Xu v3 formal evaluation contract."""

from __future__ import annotations

import csv
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_stage_c as stagec
import run_stage_c_hanxu_v3 as hanxu_run
import stage_c_formal_eval as base
import stage_c_formal_eval_hanxu_v3 as formal


ENTRY_COLUMNS = (
    "id",
    "content",
    "category",
    "status",
    "source_type",
    "source_ref",
    "recorded_at",
    "scene",
    "condition",
    "confidence",
    "sensitivity",
    "last_confirmed_at",
    "expression_kind",
    "source_scope",
    "valid_until",
    "answer_kind",
    "material_kind",
    "one_off",
)


def question_fixture() -> str:
    lines = [
        "# synthetic questions",
        "",
        "| 题号 | 类别 | 问题 | 标签 |",
        "| --- | --- | --- | --- |",
    ]
    for index in range(20):
        category = formal.base.EXPECTED_CATEGORIES[index // 4]
        lines.append(
            f"| C{index + 1:02} | {category} | synthetic question | 首轮 |"
        )
    return "\n".join(lines) + "\n"


def scoring_fixture(*, extra_answer_column: bool = False) -> str:
    columns = list(formal.base.SCORE_COLUMNS)
    if extra_answer_column:
        columns.append("本人答案")
    rows = [columns]
    for question_id in formal.base.EXPECTED_QUESTION_IDS:
        for code in formal.base.EXPECTED_BLIND_CODES:
            rows.append([question_id, code, "", "", "", "", ""])
    return "\n".join(",".join(row) for row in rows) + "\n"


def create_profile(path: Path, *, status: str = "用户确认") -> None:
    database = sqlite3.connect(path)
    try:
        database.execute(
            "CREATE TABLE entries ("
            + ", ".join(f"{column} TEXT NOT NULL" for column in ENTRY_COLUMNS)
            + ")"
        )
        row = (
            "TEST-01",
            "合成测试画像内容",
            "事实",
            status,
            "本人填写",
            "TEST",
            "2026-12-16T00:00:00+00:00",
            "大学宿舍",
            "",
            "高",
            "低",
            "2026-12-16T00:00:00+00:00",
            "不适用",
            "合成测试",
            "",
            "有描述",
            "本人资料",
            "0",
        )
        placeholders = ", ".join("?" for _ in ENTRY_COLUMNS)
        database.execute(
            f"INSERT INTO entries VALUES ({placeholders})",
            row,
        )
        database.commit()
    finally:
        database.close()


class HanxuV3Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "run.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.root / "pkg" / "formal.py").write_text(
            "VALUE = 1\n", encoding="utf-8"
        )
        self.questions = self.root / "questions.md"
        self.questions.write_text(question_fixture(), encoding="utf-8")
        self.profile = self.root / "profile.sqlite3"
        create_profile(self.profile)
        self.scores = self.root / "scores.csv"
        self.scores.write_text(scoring_fixture(), encoding="utf-8")
        profile_sha = hashlib.sha256(self.profile.read_bytes()).hexdigest().upper()
        self.enterContext(patch.object(formal, "PROJECT_ROOT", self.root))
        self.enterContext(patch.object(formal, "PROTOTYPE", self.root / "pkg"))
        self.enterContext(patch.object(
            formal, "INITIAL_QUESTIONS", self.questions,
        ))
        self.enterContext(patch.object(formal, "PROFILE", self.profile))
        self.enterContext(patch.object(
            formal, "SCORING_TEMPLATE", self.scores,
        ))
        self.enterContext(patch.object(
            formal,
            "CODE_FILES",
            (Path("pkg/run.py"), Path("pkg/formal.py")),
        ))
        self.enterContext(patch.object(
            formal, "EXPECTED_PROFILE_ENTRY_COUNT", 1,
        ))
        self.enterContext(patch.object(
            formal, "EXPECTED_PROFILE_SHA256", profile_sha,
        ))

    def freeze(self) -> tuple[Path, dict]:
        path = self.root / "manifest.json"
        manifest = formal.write_manifest(path, self.root)
        return path, manifest

    def write_completed_scores(self) -> Path:
        path = self.root / "completed-scores.csv"
        with path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(formal.base.SCORE_COLUMNS)
            for question_id in formal.base.EXPECTED_QUESTION_IDS:
                writer.writerow(
                    [question_id, "K", 4, 4, "否", "否", "不适用"]
                )
                writer.writerow(
                    [question_id, "R", 3, 3, "否", "否", "不适用"]
                )
        return path

    def write_run_log(self, marker: Path) -> Path:
        claimed_at = json.loads(
            marker.read_text(encoding="utf-8")
        )["claimed_at"]
        path = self.root / "hanxu-v3-runs.jsonl"
        records = []
        for question_id in formal.base.EXPECTED_QUESTION_IDS:
            for code, condition in (("K", "乙"), ("R", "甲")):
                records.append({
                    "event": "condition_result",
                    "at": claimed_at,
                    "question_id": question_id,
                    "condition": condition,
                    "blind_code": code,
                    "condition_mapping": {"甲": "R", "乙": "K"},
                    "retrieved": (
                        [{"id": "TEST-01", "status": "用户确认"}]
                        if question_id == "C01" and condition == "乙"
                        else []
                    ),
                })
        path.write_text(
            "\n".join(
                json.dumps(row, ensure_ascii=False) for row in records
            ) + "\n",
            encoding="utf-8",
        )
        return path


class HanxuV3FreezeTests(HanxuV3Fixture):
    def test_manifest_binds_confirmed_v3_profile_and_excludes_answers(self):
        path, manifest = self.freeze()
        self.assertEqual(manifest["format"], formal.MANIFEST_FORMAT)
        self.assertEqual(manifest["evaluation_id"], formal.EVALUATION_ID)
        self.assertEqual(manifest["profile_owner"], "韩旭")
        self.assertEqual(manifest["profile_version"], "v3")
        self.assertEqual(manifest["profile"]["entry_count"], 1)
        self.assertEqual(manifest["profile"]["confirmed_entry_count"], 1)
        self.assertEqual(
            manifest["profile"]["sha256"],
            formal.EXPECTED_PROFILE_SHA256,
        )
        self.assertFalse(manifest["answer_files_read"])
        self.assertFalse(manifest["reserve_questions_read"])
        self.assertTrue(
            all("答案" not in key and "阶段D" not in key
                for key in manifest["fixed_inputs"])
        )
        self.assertEqual(manifest["scoring_schema"]["row_count"], 40)
        verified = formal.verify_manifest(path, self.root)
        self.assertEqual(verified["format"], formal.MANIFEST_FORMAT)

    def test_code_question_or_profile_change_after_freeze_blocks(self):
        path, _ = self.freeze()

        code = self.root / "pkg" / "run.py"
        original_code = code.read_text(encoding="utf-8")
        code.write_text("VALUE = 2\n", encoding="utf-8")
        with self.assertRaises(formal.FormalEvaluationError):
            formal.verify_manifest(path, self.root)
        code.write_text(original_code, encoding="utf-8")

        original_questions = self.questions.read_text(encoding="utf-8")
        self.questions.write_text(
            original_questions + "changed\n", encoding="utf-8"
        )
        with self.assertRaises(formal.FormalEvaluationError):
            formal.verify_manifest(path, self.root)
        self.questions.write_text(original_questions, encoding="utf-8")

        original_profile = self.profile.read_bytes()
        self.profile.write_bytes(b"changed")
        with self.assertRaises(formal.FormalEvaluationError):
            formal.verify_manifest(path, self.root)
        self.profile.write_bytes(original_profile)
        formal.verify_manifest(path, self.root)

    def test_manifest_already_exists_is_not_overwritten(self):
        path, _ = self.freeze()
        original = path.read_bytes()
        with self.assertRaises(FileExistsError):
            formal.write_manifest(path, self.root)
        self.assertEqual(path.read_bytes(), original)

    def test_profile_validator_rejects_unconfirmed_or_changed_profile(self):
        details = formal.validate_profile(self.profile)
        self.assertEqual(details["entry_count"], 1)
        self.assertEqual(details["status_counts"], {"用户确认": 1})

        unconfirmed = self.root / "unconfirmed.sqlite3"
        create_profile(unconfirmed, status="尚未知晓")
        unconfirmed_sha = hashlib.sha256(
            unconfirmed.read_bytes()
        ).hexdigest().upper()
        with patch.object(
            formal, "EXPECTED_PROFILE_SHA256", unconfirmed_sha
        ):
            with self.assertRaises(formal.FormalEvaluationError):
                formal.validate_profile(unconfirmed)

        with patch.object(formal, "EXPECTED_PROFILE_SHA256", "A" * 64):
            with self.assertRaises(formal.FormalEvaluationError):
                formal.validate_profile(self.profile)

        sidecar = Path(str(self.profile) + "-wal")
        sidecar.write_bytes(b"sidecar")
        try:
            with self.assertRaises(formal.FormalEvaluationError):
                formal.validate_profile(self.profile)
        finally:
            sidecar.unlink()


class HanxuV3OneShotTests(HanxuV3Fixture):
    def test_marker_is_owned_atomic_manifest_bound_and_not_reusable(self):
        manifest_path, _ = self.freeze()
        manifest_sha = formal.base._sha256(manifest_path)
        marker = self.root / "once.marker"
        payload = formal.claim_one_shot_marker(
            marker, manifest_sha256=manifest_sha,
        )
        self.assertEqual(payload["evaluation_id"], formal.EVALUATION_ID)
        self.assertEqual(payload["profile_owner"], "韩旭")
        self.assertEqual(payload["profile_version"], "v3")
        self.assertEqual(
            formal.read_owned_marker(
                marker, manifest_path=manifest_path,
            )["manifest_sha256"],
            manifest_sha,
        )
        with self.assertRaises(FileExistsError):
            formal.claim_one_shot_marker(
                marker, manifest_sha256="B" * 64,
            )
        with self.assertRaises(formal.FormalEvaluationError):
            formal.read_owned_marker(
                marker, manifest_sha256="B" * 64,
            )

    def test_live_claims_new_marker_before_launching_v3_entry(self):
        manifest_path, _ = self.freeze()
        marker = self.root / "once.marker"
        launched: list[list[str]] = []

        def launch(command, *, cwd):
            self.assertTrue(marker.is_file())
            self.assertTrue(Path(command[4]).name == "run_stage_c_hanxu_v3.py")
            self.assertEqual(cwd, self.root)
            launched.append(command)
            return 7

        output = io.StringIO()
        with patch.object(
            formal.subprocess, "call", side_effect=launch,
        ), redirect_stdout(output):
            result = formal.main([
                "live",
                "--manifest", str(manifest_path),
                "--marker", str(marker),
            ])
        self.assertEqual(result, 7)
        self.assertEqual(len(launched), 1)
        self.assertIn("--manifest", launched[0])
        self.assertIn("--marker", launched[0])
        formal.read_owned_marker(marker, manifest_path=manifest_path)

        with patch.object(
            formal.subprocess, "call",
            side_effect=AssertionError("must not relaunch"),
        ), redirect_stdout(io.StringIO()):
            second = formal.main([
                "live",
                "--manifest", str(manifest_path),
                "--marker", str(marker),
            ])
        self.assertEqual(second, 1)
        self.assertEqual(len(launched), 1)


class HanxuV3ReportTests(HanxuV3Fixture):
    def test_report_uses_blind_mapping_and_never_contains_answers(self):
        manifest_path, _ = self.freeze()
        marker = self.root / "once.marker"
        formal.claim_one_shot_marker(
            marker,
            manifest_sha256=formal.base._sha256(manifest_path),
        )
        run_log = self.write_run_log(marker)
        scores_path = self.write_completed_scores()
        scores = formal.base.read_scores(scores_path)
        mappings = formal.load_condition_mappings(
            run_log, marker, manifest_path,
        )
        report = formal.build_report(
            scores=scores,
            mappings=mappings,
            categories=formal.base.read_question_metadata(self.questions),
            manifest_path=manifest_path,
            marker_path=marker,
        )
        self.assertEqual(report["format"], formal.REPORT_FORMAT)
        self.assertEqual(report["evaluation"]["profile_owner"], "韩旭")
        self.assertEqual(report["evaluation"]["profile_version"], "v3")
        self.assertFalse(report["score_rows_include_answer_text"])
        self.assertEqual(report["by_condition"]["有画像"]["count"], 20)
        self.assertEqual(report["by_condition"]["无画像对照"]["count"], 20)
        serialized = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("synthetic question", serialized)
        self.assertNotIn("本人答案", serialized)
        rendered = formal.render_markdown(report)
        self.assertIn("# 韩旭 v3 正式评测报告", rendered)
        self.assertIn("被测者：韩旭", rendered)
        self.assertIn(formal.EXPECTED_PROFILE_SHA256, rendered)


class HanxuV3RunEntryTests(HanxuV3Fixture):
    def test_dry_run_does_not_read_profile_or_prompt(self):
        with patch.object(
            formal, "validate_profile",
            side_effect=AssertionError("profile read"),
        ), patch.object(
            hanxu_run.getpass, "getpass",
            side_effect=AssertionError("key prompt"),
        ), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(hanxu_run.main([]), 0)
        self.assertIn("profile_owner=韩旭 profile_version=v3", output.getvalue())
        self.assertIn("reserve=0 requests=0", output.getvalue())

    def test_live_entry_refuses_when_owned_marker_is_missing(self):
        with patch.object(
            hanxu_run.contract, "verify_manifest", return_value={},
        ), patch.object(
            hanxu_run.contract, "read_owned_marker",
            side_effect=formal.FormalEvaluationError("marker missing"),
        ), patch.object(
            hanxu_run, "load_local_retrieval_provider",
            side_effect=AssertionError("retrieval loaded"),
        ), patch.object(
            hanxu_run.getpass, "getpass",
            side_effect=AssertionError("key prompt"),
        ):
            with self.assertRaises(formal.FormalEvaluationError):
                hanxu_run.main([
                    "--live",
                    "--manifest", str(self.root / "manifest.json"),
                    "--marker", str(self.root / "missing.marker"),
                ])

    def test_profile_override_is_used_only_during_run_and_then_restored(self):
        original = stagec.FROZEN_V1
        v3_profile = self.profile.resolve()
        observed: list[tuple[Path, Path | None]] = []
        sentinel = object()

        def fake_run_live(*args, **kwargs):
            observed.append((stagec.FROZEN_V1, kwargs.get("run_log_path")))
            return sentinel

        run_log = self.root / "dedicated.jsonl"
        with patch.object(stagec, "run_live", side_effect=fake_run_live):
            result = hanxu_run.run_live_for_profile(
                [],
                "fictional-key",
                self.root / "ledger.json",
                v3_profile,
                run_log_path=run_log,
            )
        self.assertIs(result, sentinel)
        self.assertEqual(observed, [(v3_profile, run_log)])
        self.assertEqual(stagec.FROZEN_V1, original)


if __name__ == "__main__":
    unittest.main()
