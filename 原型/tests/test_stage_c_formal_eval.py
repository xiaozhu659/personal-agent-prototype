"""Offline tests for formal Stage C freezing, one-shot state, and reports."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import stage_c_formal_eval as formal


def question_fixture() -> str:
    lines = [
        "# synthetic questions",
        "",
        "| 题号 | 类别 | 问题 | 标签 |",
        "| --- | --- | --- | --- |",
    ]
    for index in range(20):
        category = formal.EXPECTED_CATEGORIES[index // 4]
        lines.append(
            f"| C{index + 1:02} | {category} | synthetic question | 首轮 |"
        )
    return "\n".join(lines) + "\n"


def scoring_fixture(*, extra_answer_column: bool = False) -> str:
    columns = list(formal.SCORE_COLUMNS)
    if extra_answer_column:
        columns.append("本人答案")
    rows = [columns]
    for question_id in formal.EXPECTED_QUESTION_IDS:
        for code in formal.EXPECTED_BLIND_CODES:
            rows.append([question_id, code, "", "", "", "", ""])
    output = []
    for row in rows:
        output.append(",".join(row))
    return "\n".join(output) + "\n"


class FormalStageCFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "run.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.root / "pkg" / "formal.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.root / "questions.md").write_text(question_fixture(), encoding="utf-8")
        (self.root / "profile.sqlite3").write_bytes(b"synthetic-profile")
        (self.root / "scores.csv").write_text(scoring_fixture(), encoding="utf-8")
        self.enterContext(patch.object(formal, "PROJECT_ROOT", self.root))
        self.enterContext(patch.object(formal, "PROTOTYPE", self.root / "pkg"))
        self.enterContext(patch.object(
            formal, "CODE_FILES", (Path("pkg/run.py"), Path("pkg/formal.py")),
        ))
        self.enterContext(patch.object(
            formal, "FIXED_INPUT_FILES",
            (Path("questions.md"), Path("profile.sqlite3")),
        ))
        self.enterContext(patch.object(
            formal, "INITIAL_QUESTIONS", self.root / "questions.md",
        ))
        self.enterContext(patch.object(
            formal, "SCORING_TEMPLATE", self.root / "scores.csv",
        ))

    def freeze(self) -> tuple[Path, dict]:
        path = self.root / "manifest.json"
        manifest = formal.write_manifest(path, self.root)
        return path, manifest

    def write_scores(self) -> Path:
        path = self.root / "scores.csv"
        with path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(formal.SCORE_COLUMNS)
            for question_id in formal.EXPECTED_QUESTION_IDS:
                writer.writerow([question_id, "K", 4, 4, "否", "否", "不适用"])
                writer.writerow([question_id, "R", 3, 3, "否", "否", "不适用"])
        return path

    def write_run_log(self, marker: Path, *, c01_fact_error: bool = True) -> Path:
        marker_payload = json.loads(marker.read_text(encoding="utf-8"))
        claimed_at = marker_payload["claimed_at"]
        path = self.root / "runs.jsonl"
        records = []
        for question_id in formal.EXPECTED_QUESTION_IDS:
            for code, condition in (("K", "乙"), ("R", "甲")):
                retrieved = (
                    [{"id": "F-01", "status": "用户确认"}]
                    if question_id == "C01" and condition == "乙" and c01_fact_error
                    else []
                )
                records.append({
                    "event": "condition_result",
                    "at": claimed_at,
                    "question_id": question_id,
                    "condition": condition,
                    "blind_code": code,
                    "condition_mapping": {"甲": "R", "乙": "K"},
                    "retrieved": retrieved,
                })
        path.write_text(
            "\n".join(json.dumps(row, ensure_ascii=False) for row in records) + "\n",
            encoding="utf-8",
        )
        return path


class FormalStageCFreezeTests(FormalStageCFixture):
    def test_freeze_verifies_before_run_and_ignores_filled_score_values(self):
        path, manifest = self.freeze()
        self.assertFalse(manifest["answer_files_included"])
        self.assertFalse(manifest["answer_files_read"])
        self.assertEqual(manifest["scoring_schema"]["row_count"], 40)
        self.write_scores()
        verified = formal.verify_manifest(path, self.root)
        self.assertEqual(verified["scoring_schema"], manifest["scoring_schema"])

    def test_code_or_profile_change_after_freeze_blocks(self):
        path, _ = self.freeze()
        (self.root / "pkg" / "run.py").write_text("VALUE = 2\n", encoding="utf-8")
        with self.assertRaises(formal.FormalEvaluationError):
            formal.verify_manifest(path, self.root)

        (self.root / "pkg" / "run.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.root / "profile.sqlite3").write_bytes(b"changed")
        with self.assertRaises(formal.FormalEvaluationError):
            formal.verify_manifest(path, self.root)

    def test_manifest_already_exists_is_not_overwritten(self):
        path, _ = self.freeze()
        original = path.read_bytes()
        with self.assertRaises(FileExistsError):
            formal.write_manifest(path, self.root)
        self.assertEqual(path.read_bytes(), original)

    def test_one_shot_marker_is_atomic_and_cannot_be_reused(self):
        path = self.root / "once.marker"
        payload = formal.claim_one_shot_marker(
            path, manifest_sha256="A" * 64,
        )
        self.assertEqual(payload["status"], "consumed")
        with self.assertRaises(FileExistsError):
            formal.claim_one_shot_marker(path, manifest_sha256="B" * 64)
        self.assertEqual(formal.read_marker(path)["manifest_sha256"], "A" * 64)


class FormalStageCScoreTests(FormalStageCFixture):
    def test_score_reader_rejects_answer_column_and_partial_sheet(self):
        extra = self.root / "extra.csv"
        extra.write_text(
            scoring_fixture(extra_answer_column=True), encoding="utf-8",
        )
        with self.assertRaises(formal.FormalEvaluationError):
            formal.read_scores(extra)
        with self.assertRaises(formal.FormalEvaluationError):
            formal.read_scores(self.root / "scores.csv")

    def test_report_uses_blind_mapping_and_separates_dimensions(self):
        manifest_path, _ = self.freeze()
        marker = self.root / "once.marker"
        formal.claim_one_shot_marker(
            marker,
            manifest_sha256=formal._sha256(manifest_path),
        )
        run_log = self.write_run_log(marker)

        scores_path = self.root / "completed-scores.csv"
        with scores_path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(formal.SCORE_COLUMNS)
            for question_id in formal.EXPECTED_QUESTION_IDS:
                profile_values = [4, 4, "否", "否", "不适用"]
                if question_id == "C01":
                    profile_values = [4, 4, "是", "否", "不适用"]
                if question_id == "C02":
                    profile_values = [2, 2, "否", "否", "不适用"]
                writer.writerow([question_id, "K", *profile_values])
                writer.writerow([question_id, "R", 3, 3, "否", "否", "不适用"])

        scores = formal.read_scores(scores_path)
        mappings = formal.load_condition_mappings(run_log, marker)
        categories = formal.read_question_metadata(self.root / "questions.md")
        report = formal.build_report(
            scores=scores,
            mappings=mappings,
            categories=categories,
            manifest_path=manifest_path,
            marker_path=marker,
        )

        self.assertFalse(report["score_rows_include_answer_text"])
        self.assertEqual(report["by_condition"]["有画像"]["count"], 20)
        self.assertEqual(report["by_condition"]["无画像对照"]["count"], 20)
        self.assertEqual(report["by_condition"]["有画像"]["fact_error_count"], 1)
        self.assertEqual(
            report["diagnosis_counts"]["有召回但事实判断或表达错误"], 1,
        )
        self.assertEqual(report["diagnosis_counts"]["表达或本人相似度偏差"], 1)
        serialized = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("synthetic question", serialized)
        self.assertNotIn("本人答案", serialized)

    def test_mapping_loader_ignores_events_before_marker_and_requires_all_rows(self):
        marker = self.root / "once.marker"
        formal.claim_one_shot_marker(marker, manifest_sha256="A" * 64)
        run_log = self.write_run_log(marker)
        lines = run_log.read_text(encoding="utf-8").splitlines()
        before = json.loads(lines[0])
        before["at"] = "2000-01-01T00:00:00+00:00"
        before["condition"] = "甲"
        before["blind_code"] = "R"
        before["condition_mapping"] = {"甲": "R", "乙": "K"}
        lines.insert(0, json.dumps(before, ensure_ascii=False))
        run_log.write_text("\n".join(lines) + "\n", encoding="utf-8")
        mappings = formal.load_condition_mappings(run_log, marker)
        self.assertEqual(len(mappings), 40)

        run_log.write_text("\n".join(lines[1:-1]) + "\n", encoding="utf-8")
        with self.assertRaises(formal.FormalEvaluationError):
            formal.load_condition_mappings(run_log, marker)


if __name__ == "__main__":
    unittest.main()
