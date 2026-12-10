from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from memory_backend import (
    MemoryBackendError,
    MemoryDocument,
    MemoryHit,
    VerifiedMemoryIndex,
)
from profile_fields import SCENE, USER, Entry, timestamp
from storage import Storage


class FakeBackend:
    name = "fake-graph"

    def __init__(self):
        self.documents: tuple[MemoryDocument, ...] = ()
        self.hits: list[MemoryHit] = []
        self.last_allowed: frozenset[str] = frozenset()
        self.last_limit = 0
        self.deleted: tuple[str, ...] = ()
        self.query_error: Exception | None = None

    def rebuild(self, documents):
        self.documents = tuple(documents)

    def query(self, question, *, allowed_ids, limit):
        if self.query_error is not None:
            raise self.query_error
        self.last_allowed = frozenset(allowed_ids)
        self.last_limit = limit
        return list(self.hits)

    def delete(self, entry_ids):
        self.deleted = tuple(entry_ids)


class MemoryBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = Storage(str(Path(self.temp.name) / "profile.sqlite3"))
        self.backend = FakeBackend()
        self.index = VerifiedMemoryIndex(self.store, self.backend)

    def tearDown(self) -> None:
        self.store.close()
        self.temp.cleanup()

    def add_entry(
        self,
        content: str,
        *,
        status: str = "用户确认",
        sensitivity: str = "低",
        valid_until: str = "",
    ) -> Entry:
        stored_status = "模型推断" if status == "用户确认" else status
        entry_id = self.store.add_entry(Entry(
            "", content, "偏好", stored_status, "虚构访谈", "F-MEMORY", "",
            SCENE, "", "中", sensitivity, "未确认", source_scope="仅虚构情形",
            valid_until=valid_until,
        ), USER, "虚构记忆后端测试")
        if status == "用户确认":
            self.store.confirm_entry(entry_id, USER, "虚构逐条确认")
        return self.store.get_entry(entry_id)

    def test_rebuild_excludes_sensitive_and_expired_records(self) -> None:
        normal = self.add_entry("希望先商量公共区清洁安排")
        sensitive = self.add_entry("虚构高敏感费用明细", sensitivity="高")
        expired = self.add_entry(
            "只在旧日期适用的虚构偏好",
            valid_until=(date.today() - timedelta(days=1)).isoformat(),
        )

        count = self.index.rebuild()

        self.assertEqual(count, 1)
        self.assertEqual(
            [document.entry_id for document in self.backend.documents],
            [normal.id],
        )
        self.assertNotIn(sensitive.id, self.backend.last_allowed)
        self.assertNotIn(expired.id, self.backend.last_allowed)

    def test_search_filters_phantom_duplicate_and_ineligible_hits(self) -> None:
        accepted = self.add_entry("希望提前商量宿舍关灯时间")
        other = self.add_entry("希望提前商量公共区清洁时间")
        sensitive = self.add_entry("虚构高敏感费用明细", sensitivity="高")
        self.backend.hits = [
            MemoryHit("P-NOT-CANONICAL", 0.99),
            MemoryHit(sensitive.id, 0.98),
            MemoryHit(accepted.id, 0.70),
            MemoryHit(accepted.id, 0.95),
            MemoryHit(other.id, 0.80),
        ]

        result = self.index.search("宿舍怎么商量", [accepted, other, sensitive])

        self.assertEqual([(entry.id, score) for entry, score in result], [
            (other.id, 0.80),
            (accepted.id, 0.70),
        ])
        self.assertEqual(self.backend.last_allowed, frozenset({accepted.id, other.id}))
        self.assertNotIn(sensitive.id, self.backend.last_allowed)

    def test_backend_cannot_upgrade_status_or_restore_deleted_entry(self) -> None:
        inferred = self.add_entry(
            "可能希望先商量宿舍外放音量",
            status="模型推断",
        )
        deleted = self.add_entry("希望先商量宿舍访客安排")
        self.store.delete_entry(deleted.id, USER)
        self.backend.hits = [
            MemoryHit(inferred.id, 0.90),
            MemoryHit(deleted.id, 0.95),
        ]

        result = self.index.search(
            "宿舍音量或访客怎么商量",
            [inferred, deleted],
        )

        self.assertEqual([(entry.id, entry.status) for entry, _score in result], [
            (inferred.id, "模型推断"),
        ])

    def test_backend_failure_fails_closed(self) -> None:
        entry = self.add_entry("希望先商量公共区清洁安排")
        self.backend.query_error = OSError("虚构连接失败")

        with self.assertRaisesRegex(MemoryBackendError, "无法检索"):
            self.index.search("清洁怎么安排", [entry])

    def test_changed_condition_invalidates_a_stale_gate_snapshot(self) -> None:
        entry = self.add_entry("希望先商量公共区清洁安排")
        stale = self.store.get_entry(entry.id)
        self.store.update_entry(
            replace(stale, condition="仅周末", status="模型推断"),
            USER,
            "虚构条件更新",
        )
        self.backend.hits = [MemoryHit(entry.id, 0.90)]

        self.assertEqual(self.index.search("清洁怎么安排", [stale]), [])

    def test_delete_only_targets_derived_copies(self) -> None:
        entry = self.add_entry("希望先商量公共区清洁安排")
        original = self.store.get_entry(entry.id)

        self.index.delete((entry.id, entry.id, ""))

        self.assertEqual(self.backend.deleted, (entry.id,))
        self.assertEqual(self.store.get_entry(entry.id), original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
