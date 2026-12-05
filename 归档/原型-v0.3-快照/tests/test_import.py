"""访谈导入的本机自测，所有候选和数据库均在临时目录内。"""

from contextlib import closing, redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import import_candidates
from profile_fields import Entry, SCENE
from storage import Storage


def fictional(ref="D02", **changes):
    row = dict(id="", content="虚构练习中希望先整理共用台面。", category="偏好",
               status="模型推断", source_type="访谈", source_ref=ref, recorded_at="",
               scene=SCENE, condition="仅限虚构练习", confidence="中", sensitivity="低",
               last_confirmed_at="未确认", expression_kind="不适用", source_scope="虚构练习范围",
               valid_until="", answer_kind="有描述", material_kind="本人资料", one_off=True)
    return row | changes


class ImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "虚构 候选.json"
        self.db = Path(temp.name) / "临时 画像.sqlite3"

    def run_file(self, *flags):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            rc = import_candidates.main([str(self.file), "--db", str(self.db), *flags])
        return rc, output.getvalue()

    def submit(self, rows, *flags):
        self.file.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        return self.run_file(*flags)

    def test_cli_adds_inference_with_source_and_created_history(self):
        row = fictional()
        self.file.write_text(json.dumps([row], ensure_ascii=False), encoding="utf-8-sig")
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", import_candidates.__file__,
             str(self.file), "--db", str(self.db)],
            capture_output=True, encoding="utf-8", check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("已新增 1 条", proc.stdout)
        with closing(Storage(str(self.db))) as store:
            [saved] = store.list_entries()
            self.assertEqual((saved.status, saved.confidence, saved.source_ref, saved.last_confirmed_at),
                             ("模型推断", "中", "D02", "未确认"))
            self.assertEqual(saved.content, row["content"])
            self.assertTrue(saved.id and saved.recorded_at)
            self.assertEqual([(h["action"], h["actor"]) for h in store.history_for(saved.id)],
                             [("created", "整理者")])

    def test_confirmed_row_rejects_batch_and_reports_each_result(self):
        rc, text = self.submit([fictional("B02", status="用户确认"), fictional()])
        self.assertEqual(rc, 1)
        self.assertIn("第 1 条（B02） 不合格：拒绝「用户确认」", text)
        self.assertIn("第 2 条（D02） 合格", text)
        self.assertNotIn(fictional()["content"], text)
        self.assertFalse(self.db.exists())

    def test_high_confidence_is_rejected(self):
        rc, text = self.submit([fictional(confidence="高")])
        self.assertEqual(rc, 1)
        self.assertIn("置信度上限为中", text)
        self.assertFalse(self.db.exists())

    def test_each_entry_field_is_required(self):
        for field in fictional():
            with self.subTest(field=field):
                row = fictional()
                del row[field]
                rc, text = self.submit([row])
                self.assertEqual(rc, 1)
                self.assertIn("缺少字段 " + field, text)
                self.assertFalse(self.db.exists())

    def test_check_only_never_creates_or_changes_database(self):
        rc, text = self.submit([fictional()], "--check-only")
        self.assertEqual(rc, 0)
        self.assertIn("合格", text)
        self.assertFalse(self.db.exists())
        self.assertEqual(self.submit([fictional()])[0], 0)
        contents = self.db.read_bytes()
        modified = self.db.stat().st_mtime_ns
        self.assertEqual(self.submit([fictional("B02")], "--check-only")[0], 0)
        self.assertEqual(self.submit([fictional()], "--check-only")[0], 1)
        self.assertEqual((self.db.read_bytes(), self.db.stat().st_mtime_ns), (contents, modified))
        self.assertEqual(set(self.db.parent.iterdir()), {self.file, self.db})

    def test_reimport_does_not_overwrite_content_or_history(self):
        self.assertEqual(self.submit([fictional()])[0], 0)
        contents = self.db.read_bytes()
        rc, text = self.submit([fictional(content="虚构的另一种说法。")])
        self.assertEqual(rc, 1)
        self.assertIn("库中已有同一访谈题号", text)
        self.assertEqual(self.db.read_bytes(), contents)

    def test_duplicate_refs_in_file_reject_both_rows(self):
        rc, text = self.submit([fictional(), fictional(), fictional("B02")])
        self.assertEqual(rc, 1)
        self.assertEqual(text.count("同一文件中题号重复"), 2)
        self.assertIn("第 3 条（B02） 合格", text)
        self.assertFalse(self.db.exists())


    def test_gap_rows_keep_reason_and_no_preference(self):
        cases = [("B01", "不确定"), ("B02", "跳过"), ("D20", "不适用")]
        rows = [fictional(ref, status="尚未知晓", category="事实", confidence="未评估",
                          content=f"{ref} 所问事项：无已知值", answer_kind=kind,
                          source_scope=f"虚构作答标记为{kind}，缺乏内容依据")
                for ref, kind in cases]
        self.assertEqual(self.submit(rows)[0], 0)
        with closing(Storage(str(self.db))) as store:
            records = {entry.source_ref: entry for entry in store.list_entries()}
            for ref, kind in cases:
                entry = records[ref]
                self.assertEqual((entry.status, entry.category, entry.confidence, entry.answer_kind),
                                 ("尚未知晓", "事实", "未评估", kind))
                self.assertEqual(entry.content, f"{ref} 所问事项：无已知值")
                self.assertIn(kind, entry.source_scope)

    def test_gap_does_not_import_a_guess(self):
        for kind in ("不确定", "跳过", "不适用"):
            with self.subTest(kind=kind):
                self.assertEqual(self.submit([fictional(answer_kind=kind)])[0], 1)
        guess = fictional(status="尚未知晓", category="事实", confidence="未评估")
        self.assertEqual(self.submit([guess])[0], 1)
        self.assertEqual(self.submit([fictional(answer_kind="视情况而定", condition="")])[0], 1)
        self.assertFalse(self.db.exists())

    def test_expression_keeps_authorship_and_draft_scope(self):
        quote = fictional("B10", category="表达示例", expression_kind="本人原话",
                          content="（虚构引语）我们换个时间谈好吗？")
        draft = fictional("D30", category="表达示例", expression_kind="临时拟写",
                          content="（虚构拟话）等练习结束再谈。")
        for invalid in ("不适用", "整理者概括"):
            self.assertEqual(self.submit([quote | {"expression_kind": invalid}])[0], 1)
        self.assertEqual(self.submit([quote, draft])[0], 0)
        with closing(Storage(str(self.db))) as store:
            result = {e.source_ref: (e.expression_kind, bool(e.one_off)) for e in store.list_entries()}
            self.assertEqual(result, {"B10": ("本人原话", True), "D30": ("临时拟写", True)})

    def test_invalid_source_or_forged_metadata_is_rejected(self):
        for invalid in ({"source_ref": "B00"}, {"source_ref": "B41"}, {"source_ref": "D31"},
                        {"source_ref": ["D02"]}, {"source_type": "聊天"},
                        {"material_kind": "涉及他人，待处理"}, {"status": "待审核"},
                        {"last_confirmed_at": "2000-01-01"}, {"id": "P-FAKE"},
                        {"recorded_at": "2000-01-01"}, {"one_off": "false"}, {"extra": ""}):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.submit([fictional() | invalid])[0], 1)
        self.assertFalse(self.db.exists())

    def test_duplicate_json_key_cannot_hide_confirmation(self):
        record = json.dumps(fictional(), ensure_ascii=False)
        self.file.write_text('[{"status": "用户确认", ' + record[1:] + ']', encoding="utf-8")
        rc, text = self.run_file("--check-only")
        self.assertEqual(rc, 1)
        self.assertIn("重复字段", text)
        self.assertFalse(self.db.exists())

    def test_ref_added_after_precheck_cannot_be_imported_again(self):
        read_before_write = import_candidates._inspect_db

        def other_writer(path):
            refs = read_before_write(path)
            with closing(Storage(str(path))) as store:
                store.add_entry(Entry(**fictional(content="先入库的虚构条目。")))
            return refs

        with patch.object(import_candidates, "_inspect_db", side_effect=other_writer):
            rc, text = self.submit([fictional("B02"), fictional()])
        self.assertEqual(rc, 1)
        self.assertIn("库中已有访谈题号 D02", text)
        with closing(Storage(str(self.db))) as store:
            [saved] = store.list_entries()
            self.assertEqual(saved.content, "先入库的虚构条目。")
            self.assertEqual(len(store.history_for(saved.id)), 1)

    def test_database_error_rolls_back_entries_and_history_together(self):
        with closing(Storage(str(self.db))) as store:
            store.db.execute("""CREATE TRIGGER fail_second BEFORE INSERT ON entries
                                WHEN NEW.source_ref = 'D02'
                                BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END""")
        rc, text = self.submit([fictional("B02"), fictional()])
        self.assertEqual(rc, 1)
        self.assertIn("simulated write failure", text)
        with closing(sqlite3.connect(self.db)) as db:
            for table in ("entries", "history"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)


    def test_numbered_claims_keep_separate_ids_status_and_history(self):
        first = fictional("D02-1")
        second = fictional("D02-2", category="典型选择", content="虚构练习结束后把工具放回原位。")
        rc, text = self.submit([second, first])
        self.assertEqual(rc, 0, text)
        with closing(Storage(str(self.db))) as store:
            entries = {entry.source_ref: entry for entry in store.list_entries()}
            self.assertEqual(set(entries), {"D02-1", "D02-2"})
            self.assertNotEqual(entries["D02-1"].id, entries["D02-2"].id)
            for source in (first, second):
                entry = entries[source["source_ref"]]
                self.assertEqual((entry.content, entry.category), (source["content"], source["category"]))
                self.assertEqual((entry.status, entry.last_confirmed_at), ("模型推断", "未确认"))
                self.assertEqual([event["action"] for event in store.history_for(entry.id)], ["created"])

    def test_plain_and_numbered_claims_cannot_mix_in_file(self):
        rc, text = self.submit([fictional("D02-1"), fictional("D02")])
        self.assertEqual(rc, 1)
        self.assertEqual(text.count("同一题不能混用"), 2)
        self.assertFalse(self.db.exists())

    def test_sequence_starts_at_one_and_has_no_holes(self):
        for refs, missing in ((["D02-2"], "D02-1"), (["D02-1", "D02-3"], "D02-2")):
            with self.subTest(refs=refs):
                rc, text = self.submit([fictional(ref) for ref in refs])
                self.assertEqual(rc, 1)
                self.assertIn("缺少 " + missing, text)
                self.assertFalse(self.db.exists())

    def test_invalid_suffix_or_question_is_rejected(self):
        for ref in ("D02-0", "D02-甲", "D02-01", "D02-", "D02--1", "D02-1-1",
                    "B00-1", "B41-1", "D31-1"):
            with self.subTest(ref=ref):
                rc, text = self.submit([fictional(ref)])
                self.assertEqual(rc, 1)
                self.assertIn("来源引用须为", text)
                self.assertFalse(self.db.exists())

    def test_repeated_numbered_ref_in_file_rejects_both_rows(self):
        rc, text = self.submit([fictional("D02-1"), fictional("D02-1"), fictional("D02-2")])
        self.assertEqual(rc, 1)
        self.assertEqual(text.count("完整来源引用相同"), 2)
        self.assertIn("第 3 条（D02-2） 合格", text)
        self.assertFalse(self.db.exists())

    def test_stored_full_ref_rejects_replacement_and_new_sibling(self):
        self.assertEqual(self.submit([fictional("D02-1")])[0], 0)
        before = self.db.read_bytes()
        rc, text = self.submit([fictional("D02-1", content="虚构替代内容。"), fictional("D02-2")])
        self.assertEqual(rc, 1)
        self.assertIn("第 1 条（D02-1） 不合格", text)
        self.assertIn("第 2 条（D02-2） 合格", text)
        self.assertEqual(self.db.read_bytes(), before)

    def test_next_batch_can_extend_only_a_contiguous_sequence(self):
        self.assertEqual(self.submit([fictional("D02-1")])[0], 0)
        rc, text = self.submit([fictional("D02-3")])
        self.assertEqual(rc, 1)
        self.assertIn("缺少 D02-2", text)
        rc, text = self.submit([fictional("D02-3"), fictional("D02-2"), fictional("B40-1")])
        self.assertEqual(rc, 0, text)
        with closing(Storage(str(self.db))) as store:
            self.assertEqual({e.source_ref for e in store.list_entries()},
                             {"D02-1", "D02-2", "D02-3", "B40-1"})


    def test_stored_question_cannot_switch_notation_in_either_direction(self):
        self.assertEqual(self.submit([fictional("D02"), fictional("B02-1")])[0], 0)
        before = self.db.read_bytes()
        rc, text = self.submit([fictional("D02-1"), fictional("B02")])
        self.assertEqual(rc, 1)
        self.assertEqual(text.count("同一题不能混用"), 2)
        self.assertEqual(self.db.read_bytes(), before)

    @staticmethod
    def gap(ref):
        return fictional(ref, status="尚未知晓", category="事实", confidence="未评估",
                         content=f"{ref} 所问事项：无已知值", answer_kind="跳过",
                         source_scope="虚构练习选择跳过，未提供依据")

    def test_gap_uses_plain_ref_and_never_shares_question_with_claim(self):
        rc, text = self.submit([self.gap("D02-1")])
        self.assertEqual(rc, 1)
        self.assertIn("缺口必须使用不带序号的题号", text)
        for claim in ("D02", "D02-1"):
            with self.subTest(claim=claim):
                rc, text = self.submit([self.gap("D02"), fictional(claim)])
                self.assertEqual(rc, 1)
                self.assertEqual(text.count("缺口条目和候选主张不能并存"), 2)
                self.assertFalse(self.db.exists())

    def test_stored_gap_and_claim_exclude_each_other_in_either_direction(self):
        self.assertEqual(self.submit([self.gap("D02"), fictional("B02-1")])[0], 0)
        before = self.db.read_bytes()
        rc, text = self.submit([fictional("D02-1"), self.gap("B02")])
        self.assertEqual(rc, 1)
        self.assertEqual(text.count("缺口条目和候选主张不能并存"), 2)
        self.assertEqual(self.db.read_bytes(), before)

    def test_all_bad_rows_reported_once_in_preview_and_import(self):
        self.assertEqual(self.submit([fictional("B05")])[0], 0)
        before = self.db.read_bytes()
        rows = [fictional("B05", confidence="高"), fictional("B01"),
                fictional("D02-0"), None, fictional("D30", status="用户确认")]
        for flags in (("--check-only",), ()):
            with self.subTest(flags=flags):
                rc, text = self.submit(rows, *flags)
                self.assertEqual(rc, 1)
                lines = text.splitlines()
                self.assertEqual(len(lines), 6)
                for index, outcome in enumerate(("不合格", "合格", "不合格", "不合格", "不合格"), 1):
                    self.assertTrue(lines[index - 1].startswith(f"第 {index} 条（"))
                    self.assertIn(f"） {outcome}：", lines[index - 1])
                self.assertIn("置信度", lines[0])
                self.assertIn("库中已有", lines[0])
                self.assertIn("来源引用", lines[2])
                self.assertIn("对象", lines[3])
                self.assertIn("用户确认", lines[4])
                self.assertEqual(lines[-1], "共 5 条，不合格 4 条。整批未写入。")
                self.assertEqual(self.db.read_bytes(), before)

    def test_write_lock_rechecks_group_rules_and_reports_all_conflicts(self):
        read_before_write = import_candidates._inspect_db

        def other_writer(path):
            refs = read_before_write(path)
            with closing(Storage(str(path))) as store:
                for row in (fictional("D02"), self.gap("B02")):
                    store.add_entry(Entry(**row))
            return refs

        with patch.object(import_candidates, "_inspect_db", side_effect=other_writer):
            rc, text = self.submit([fictional("D02-1"), fictional("D02-2"),
                                    fictional("B02-1"), fictional("B03")])
        self.assertEqual(rc, 1)
        self.assertEqual(text.count("同一题不能混用"), 2)
        self.assertIn("缺口条目和候选主张不能并存", text)
        self.assertIn("第 4 条（B03） 合格", text)
        self.assertTrue(text.rstrip().endswith("共 4 条，不合格 3 条。整批未写入。"))
        with closing(Storage(str(self.db))) as store:
            self.assertEqual({e.source_ref for e in store.list_entries()}, {"D02", "B02"})
