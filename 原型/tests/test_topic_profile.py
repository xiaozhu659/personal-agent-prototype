from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import topic_profile as topics


COLUMNS = (
    "id", "content", "category", "status", "source_type", "source_ref",
    "recorded_at", "scene", "condition", "confidence", "sensitivity",
    "last_confirmed_at", "expression_kind", "source_scope", "valid_until",
    "answer_kind", "material_kind", "one_off",
)


def make_entry(
    entry_id: str,
    source_type: str,
    source_ref: str,
    *,
    status: str = "用户确认",
    category: str = "事实",
    content: str | None = None,
) -> tuple:
    values = {
        "id": entry_id,
        "content": content or f"synthetic {entry_id}",
        "category": category,
        "status": status,
        "source_type": source_type,
        "source_ref": source_ref,
        "recorded_at": "2026-12-15T00:00:00+00:00",
        "scene": "测试场景",
        "condition": "",
        "confidence": "未评估" if status == "尚未知晓" else (
            "中" if status == "模型推断" else "高"
        ),
        "sensitivity": "低",
        "last_confirmed_at": (
            "2026-12-15T00:00:00+00:00" if status == "用户确认" else "未确认"
        ),
        "expression_kind": "不适用",
        "source_scope": "synthetic test only",
        "valid_until": "",
        "answer_kind": "有描述" if status != "尚未知晓" else "不确定",
        "material_kind": "本人资料",
        "one_off": 0,
    }
    return tuple(values[column] for column in COLUMNS)


def make_database(path: Path, rows: list[tuple]) -> None:
    db = sqlite3.connect(path)
    db.execute(
        f"CREATE TABLE entries ({', '.join(COLUMNS)})"
    )
    db.executemany(
        f"INSERT INTO entries ({', '.join(COLUMNS)}) VALUES "
        f"({', '.join('?' for _ in COLUMNS)})",
        rows,
    )
    db.commit()
    db.close()


class TopicProfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_taxonomy_and_source_mappings_cover_all_questionnaire_ids(self) -> None:
        ids = [theme.id for theme in topics.THEMES]
        names = [theme.name for theme in topics.THEMES]
        self.assertEqual(ids, [f"T{i:02d}" for i in range(1, 10)])
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(topics.LEGACY_B_ASSIGNMENTS), {f"B{i:02d}" for i in range(1, 41)})
        self.assertEqual(set(topics.LEGACY_D_ASSIGNMENTS), {f"D{i:02d}" for i in range(1, 31)})
        valid = set(ids)
        for mapping in (
            topics.LEGACY_B_ASSIGNMENTS,
            topics.LEGACY_D_ASSIGNMENTS,
            topics.SUPPLEMENT_PREFIX_ASSIGNMENTS,
            topics.SUPPLEMENT_ASSIGNMENT_OVERRIDES,
            topics.ZZX_PREFIX_ASSIGNMENTS,
            topics.ZZX_ASSIGNMENT_OVERRIDES,
        ):
            for assignment in mapping.values():
                self.assertIn(assignment.primary, valid)
                self.assertTrue(set(assignment.secondary) <= valid)
                self.assertNotIn(assignment.primary, assignment.secondary)
                self.assertEqual(len(assignment.secondary), len(set(assignment.secondary)))

    def test_classification_uses_explicit_source_section_only(self) -> None:
        self.assertEqual(topics.classify_entry("访谈", "D11-2"), topics.ThemeAssignment("T01"))
        self.assertEqual(
            topics.classify_entry("访谈", "D29"),
            topics.ThemeAssignment("T06", ("T07",)),
        )
        self.assertEqual(
            topics.classify_entry("画像补充手册", "SUP-X-05"),
            topics.ThemeAssignment("T06", ("T02", "T07")),
        )
        self.assertEqual(
            topics.classify_entry("画像补充手册", "SUP-A-03"),
            topics.ThemeAssignment("T01"),
        )
        self.assertEqual(
            topics.classify_entry("画像填写手册", "ZZX-A-05"),
            topics.ThemeAssignment("T01", ("T02",)),
        )
        self.assertEqual(
            topics.classify_entry("画像填写手册", "ZZX-X-03"),
            topics.ThemeAssignment("T06", ("T02", "T07")),
        )
        self.assertIsNone(topics.classify_entry("访谈", "X99"))
        self.assertIsNone(topics.classify_entry("未知来源", "SUP-A-01"))
        # Keywords in text never cause a theme guess.
        self.assertIsNone(topics.classify_entry("其他人格", "关灯与噪音"))

    def test_build_and_available_topics_respect_status_and_explicit_roles(self) -> None:
        db_path = self.root / "synthetic.sqlite3"
        make_database(db_path, [
            make_entry("P-1", "访谈", "D11-1"),
            make_entry("P-2", "画像补充手册", "SUP-A-01", status="模型推断"),
            make_entry("P-3", "访谈", "B11-1", category="价值观"),
            make_entry("P-4", "访谈", "X99", status="尚未知晓"),
        ])
        before = sha256(db_path.read_bytes()).hexdigest()
        profile = topics.build_topic_profile(db_path, generated_at="2026-12-15T12:00:00+08:00")
        after = sha256(db_path.read_bytes()).hexdigest()
        self.assertEqual(before, after)
        self.assertEqual(profile["summary"]["total_entries"], 4)
        self.assertIsNone(profile["profile_owner"])
        self.assertEqual(profile["summary"]["classified_primary_entries"], 3)
        self.assertEqual(profile["summary"]["unclassified_entries"], 1)
        # One confirmed entry can legitimately support its primary theme and
        # an explicitly mapped secondary theme, while remaining one record.
        self.assertEqual(profile["summary"]["themes_with_confirmed_entries"], 3)
        by_id = {theme["id"]: theme for theme in profile["themes"]}
        self.assertEqual(by_id["T01"]["primary_count"], 2)
        self.assertEqual(by_id["T01"]["by_status"], {
            "用户确认": 1, "模型推断": 1, "尚未知晓": 0,
        })
        self.assertEqual(by_id["T08"]["primary_count"], 1)
        self.assertEqual(by_id["T09"]["primary_count"], 0)
        self.assertEqual(by_id["T09"]["secondary_count"], 1)

        confirmed = topics.list_available_topics(db_path)
        self.assertEqual([item["id"] for item in confirmed], ["T01", "T08", "T09"])
        primary_only = topics.list_available_topics(db_path, include_secondary=False)
        self.assertEqual([item["id"] for item in primary_only], ["T01", "T08"])
        both = topics.list_available_topics(
            db_path, statuses=("用户确认", "模型推断")
        )
        self.assertEqual([item["id"] for item in both], ["T01", "T08", "T09"])
        t01 = next(item for item in both if item["id"] == "T01")
        self.assertEqual(t01["entry_count"], 2)

        only_t01 = topics.entries_for_topic(
            db_path, "T01", include_secondary=False, statuses=("用户确认",)
        )
        self.assertEqual([entry.id for entry in only_t01], ["P-1"])

    def test_owner_label_is_explicit_and_never_inferred_from_path(self) -> None:
        db_path = self.root / "章梓萱.sqlite3"
        make_database(db_path, [
            make_entry("P-1", "画像填写手册", "ZZX-A-01"),
        ])
        profile = topics.build_topic_profile(
            db_path, generated_at="2026-12-15T12:00:00+08:00", owner_name="章梓萱"
        )
        self.assertEqual(profile["profile_owner"], "章梓萱")
        self.assertTrue(topics.render_markdown(profile).startswith("# 章梓萱的按主题画像"))
        self.assertEqual(profile["summary"]["classified_primary_entries"], 1)
        self.assertEqual(profile["summary"]["unclassified_entries"], 0)

    def test_export_writes_separate_theme_file_and_unknown_gap(self) -> None:
        db_path = self.root / "synthetic.sqlite3"
        make_database(db_path, [
            make_entry("P-1", "访谈", "D11-1", content="confirmed routine"),
            make_entry("P-2", "画像补充手册", "SUP-A-01", status="模型推断",
                       content="candidate routine"),
            make_entry("P-3", "画像补充手册", "SUP-D-08", status="尚未知晓",
                       category="边界", content="unknown borrowing exception"),
        ])
        directory = self.root / "themes"
        json_path, md_path, profile = topics.export_topic_profile(
            db_path, directory, "synthetic-themes"
        )
        self.assertEqual(json_path.name, "synthetic-themes.json")
        self.assertEqual(md_path.name, "synthetic-themes.md")
        self.assertEqual(json.loads(json_path.read_text(encoding="utf-8"))["schema"],
                         "dorm-topic-profile-v1")
        markdown = md_path.read_text(encoding="utf-8")
        self.assertIn("用户确认依据（主归属）", markdown)
        self.assertIn("待复核候选（模型推断，主归属）", markdown)
        self.assertIn("尚未知晓", markdown)
        self.assertIn("confirmed routine", markdown)
        self.assertIn("candidate routine", markdown)
        self.assertEqual(profile["summary"]["statuses"], {
            "用户确认": 1, "模型推断": 1, "尚未知晓": 1,
        })

    def test_cli_list_available_does_not_modify_database(self) -> None:
        db_path = self.root / "synthetic.sqlite3"
        make_database(db_path, [make_entry("P-1", "访谈", "D11-1")])
        output = Path(self.root / "out.txt")
        import contextlib
        import io
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = topics.main(["--db", str(db_path), "--list-available"])
        self.assertEqual(code, 0)
        payload = json.loads(stream.getvalue())
        self.assertEqual(payload["statuses"], ["用户确认"])
        self.assertEqual(payload["available_themes"][0]["id"], "T01")
        self.assertFalse(output.exists())

    def test_export_rejects_git_directories_and_worktrees_before_reading(self) -> None:
        for marker_kind in ("directory", "file"):
            with self.subTest(marker_kind=marker_kind):
                repository = self.root / marker_kind
                repository.mkdir()
                marker = repository / ".git"
                if marker_kind == "directory":
                    marker.mkdir()
                else:
                    marker.write_text("gitdir: elsewhere", encoding="utf-8")
                destination = repository / "ignored" / "not-created"
                with patch.object(topics, "build_topic_profile") as build:
                    with self.assertRaisesRegex(ValueError, "Git"):
                        topics.export_topic_profile("unread.sqlite3", destination)
                    build.assert_not_called()
                self.assertFalse(destination.parent.exists())

    def test_export_rejects_bare_git_repository_before_reading(self) -> None:
        repository = self.root / "bare.git"
        (repository / "objects").mkdir(parents=True)
        (repository / "refs").mkdir()
        (repository / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (repository / "config").write_text("[core]\n\trepositoryformatversion = 0\n",
                                             encoding="utf-8")
        destination = repository / "exports" / "new"
        with patch.object(topics, "build_topic_profile") as build:
            with self.assertRaisesRegex(ValueError, "Git"):
                topics.export_topic_profile("unread.sqlite3", destination)
            build.assert_not_called()
        self.assertFalse(destination.parent.exists())

    def test_export_rejects_links_into_and_out_of_repository(self) -> None:
        repository = self.root / "repo"
        repository.mkdir()
        (repository / ".git").mkdir()
        outside = self.root / "outside"
        outside.mkdir()
        into = outside / "into-repo"
        out = repository / "out-of-repo"
        try:
            into.symlink_to(repository, target_is_directory=True)
            out.symlink_to(outside, target_is_directory=True)
        except OSError as error:
            if os.name != "nt":
                raise
            # Windows junctions exercise resolved paths without symlink privileges.
            for link, target in ((into, repository), (out, outside)):
                if link.exists():
                    continue
                link_literal = str(link).replace("'", "''")
                target_literal = str(target).replace("'", "''")
                subprocess.run([
                    "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                    f"$ErrorActionPreference = 'Stop'; New-Item -ItemType Junction "
                    f"-Path '{link_literal}' -Target '{target_literal}' | Out-Null",
                ], check=True, capture_output=True)
        for destination in (into / "new", out / "new"):
            with self.subTest(destination=destination):
                with patch.object(topics, "build_topic_profile") as build:
                    with self.assertRaisesRegex(ValueError, "Git"):
                        topics.export_topic_profile("unread.sqlite3", destination)
                    build.assert_not_called()
                self.assertFalse(destination.exists())

    def test_export_rejects_path_prefixes_before_reading(self) -> None:
        destination = self.root / "not-created"
        for prefix in ("", ".", "..", "../escape", "..\\escape", "/absolute",
                       "C:\\absolute", "stream:name", "trailing.", "trailing ",
                       "CON", "NUL.txt", "bad\nname", "wild*card"):
            with self.subTest(prefix=prefix):
                with patch.object(topics, "build_topic_profile") as build:
                    with self.assertRaises(ValueError):
                        topics.export_topic_profile("unread.sqlite3", destination, prefix)
                    build.assert_not_called()
                self.assertFalse(destination.exists())

    def test_export_preserves_either_existing_file_without_reading(self) -> None:
        for suffix in ("json", "md"):
            with self.subTest(suffix=suffix):
                destination = self.root / suffix
                destination.mkdir()
                existing = destination / f"主题画像.{suffix}"
                existing.write_bytes(b"keep existing bytes")
                with patch.object(topics, "build_topic_profile") as build:
                    with self.assertRaises(FileExistsError):
                        topics.export_topic_profile("unread.sqlite3", destination)
                    build.assert_not_called()
                self.assertEqual(existing.read_bytes(), b"keep existing bytes")
                self.assertEqual(list(destination.iterdir()), [existing])

    def test_export_preserves_file_created_after_precheck_and_removes_partial(self) -> None:
        db_path = self.root / "synthetic.sqlite3"
        make_database(db_path, [make_entry("P-1", "访谈", "D11-1")])
        before = db_path.read_bytes()
        profile = topics.build_topic_profile(db_path)
        destination = self.root / "raced"
        def build_after_competing_export(path):
            destination.mkdir()
            (destination / "主题画像.md").write_bytes(b"competing output")
            return profile
        with patch.object(topics, "build_topic_profile", side_effect=build_after_competing_export):
            with self.assertRaises(FileExistsError):
                topics.export_topic_profile(db_path, destination)
        self.assertFalse((destination / "主题画像.json").exists())
        self.assertEqual((destination / "主题画像.md").read_bytes(), b"competing output")
        self.assertEqual(db_path.read_bytes(), before)

    def test_export_cleans_up_when_second_file_cannot_be_created(self) -> None:
        db_path = self.root / "synthetic.sqlite3"
        make_database(db_path, [make_entry("P-1", "访谈", "D11-1")])
        destination = self.root / "failed"
        original_open = Path.open
        def restricted_open(path, *args, **kwargs):
            if path == destination / "主题画像.md":
                raise PermissionError("synthetic denied output")
            return original_open(path, *args, **kwargs)
        with patch.object(Path, "open", restricted_open):
            with self.assertRaises(PermissionError):
                topics.export_topic_profile(db_path, destination)
        self.assertEqual(list(destination.iterdir()), [])

    def test_cli_rejected_export_reports_error_without_profile_read(self) -> None:
        import contextlib
        import io
        stream = io.StringIO()
        with patch.object(topics, "build_topic_profile") as build:
            with contextlib.redirect_stderr(stream):
                with self.assertRaises(SystemExit) as result:
                    topics.main(["--db", "unread.sqlite3", "--export-dir", str(self.root),
                                 "--prefix", "../escape"])
            self.assertEqual(result.exception.code, 2)
            build.assert_not_called()
        self.assertIn("导出前缀", stream.getvalue())
        self.assertNotIn("Traceback", stream.getvalue())


if __name__ == "__main__":
    unittest.main()
