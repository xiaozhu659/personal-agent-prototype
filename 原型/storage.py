"""Local SQLite storage for the dorm-agent prototype."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
import json
import sqlite3
import uuid
from profile_fields import Entry, USER, timestamp


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


EXTERNAL_POINTS = (1, 4, 5, 6)


@dataclass
class Proposal:
    id: str
    target_entry_id: str
    content: str
    category: str
    source_type: str
    source_ref: str
    scene: str
    condition: str
    confidence: str
    sensitivity: str
    expression_kind: str
    entry_status: str
    review_status: str
    created_at: str
    decided_at: str
    source_scope: str = ""
    valid_until: str = ""
    answer_kind: str = "有描述"
    material_kind: str = "本人资料"
    one_off: bool = False
    target_revision: int = 0

    def as_entry(self, entry_id: str = "", recorded_at: str = "") -> Entry:
        return Entry(
            entry_id, self.content, self.category, "模型推断", self.source_type,
            self.source_ref, recorded_at, self.scene, self.condition, self.confidence,
            self.sensitivity, "未确认", self.expression_kind, self.source_scope,
            self.valid_until, self.answer_kind, self.material_kind, self.one_off,
        )


class Storage:
    """A single local database; deletion removes historical content first."""

    def __init__(self, path: str, *, check_same_thread: bool = True):
        # A caller disabling this check must serialize every use of this store.
        self.db = sqlite3.connect(path, check_same_thread=check_same_thread)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA secure_delete = ON")
        self.session_id = uuid.uuid4().hex
        self._initialize()

    def close(self) -> None:
        self.db.close()

    def _initialize(self) -> None:
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS entries (
                id TEXT PRIMARY KEY, content TEXT NOT NULL, category TEXT NOT NULL,
                status TEXT NOT NULL, source_type TEXT NOT NULL, source_ref TEXT NOT NULL,
                recorded_at TEXT NOT NULL, scene TEXT NOT NULL, condition TEXT NOT NULL,
                confidence TEXT NOT NULL, sensitivity TEXT NOT NULL,
                last_confirmed_at TEXT NOT NULL, expression_kind TEXT NOT NULL,
                source_scope TEXT NOT NULL, valid_until TEXT NOT NULL,
                answer_kind TEXT NOT NULL, material_kind TEXT NOT NULL, one_off INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS history (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT, entry_id TEXT NOT NULL,
                occurred_at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
                before_json TEXT, after_json TEXT, reason TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS proposals (
                id TEXT PRIMARY KEY, target_entry_id TEXT NOT NULL, content TEXT NOT NULL,
                category TEXT NOT NULL, source_type TEXT NOT NULL, source_ref TEXT NOT NULL,
                scene TEXT NOT NULL, condition TEXT NOT NULL, confidence TEXT NOT NULL,
                sensitivity TEXT NOT NULL, expression_kind TEXT NOT NULL,
                entry_status TEXT NOT NULL, review_status TEXT NOT NULL,
                created_at TEXT NOT NULL, decided_at TEXT NOT NULL,
                source_scope TEXT NOT NULL, valid_until TEXT NOT NULL,
                answer_kind TEXT NOT NULL, material_kind TEXT NOT NULL, one_off INTEGER NOT NULL,
                target_revision INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY, value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS feedback_sources (
                proposal_id TEXT PRIMARY KEY REFERENCES proposals(id) ON DELETE CASCADE,
                fingerprint TEXT NOT NULL UNIQUE,
                context_json TEXT NOT NULL,
                approval_event_id INTEGER
            );
            """
        )
        defaults = {"external_enabled": "0", **{f"point_{n}": "0" for n in EXTERNAL_POINTS}}
        self.db.executemany(
            "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", defaults.items()
        )
        self.db.commit()

    @contextmanager
    def _write(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            yield

    @staticmethod
    def _snapshot(record: Entry | Proposal | None) -> str | None:
        return json.dumps(asdict(record), ensure_ascii=False, sort_keys=True) if record else None

    def _event(self, entry_id: str, action: str, actor: str, reason: str,
               before: Entry | Proposal | None = None, after: Entry | Proposal | None = None) -> None:
        self.db.execute(
            """INSERT INTO history(entry_id, occurred_at, actor, action,
               before_json, after_json, reason) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (entry_id, timestamp(), actor, action, self._snapshot(before),
             self._snapshot(after), reason),
        )

    def _insert(self, table: str, record: Entry | Proposal) -> None:
        fields = asdict(record)
        columns = ", ".join(fields)
        placeholders = ", ".join("?" for _ in fields)
        self.db.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(fields.values()))

    def _update(self, table: str, record: Entry | Proposal) -> None:
        fields = asdict(record)
        record_id = fields.pop("id")
        assignments = ", ".join(f"{column}=?" for column in fields)
        self.db.execute(f"UPDATE {table} SET {assignments} WHERE id=?", (*fields.values(), record_id))

    def add_entry(self, entry: Entry, actor: str = "整理者", reason: str = "手工录入") -> str:
        if entry.status == "用户确认":
            raise ValueError("新增条目需先保存，再由用户逐条确认")
        entry = replace(entry, id=entry.id or _id("P"), recorded_at=entry.recorded_at or timestamp(),
                        last_confirmed_at="未确认")
        entry.validate()
        with self._write():
            self._insert("entries", entry)
            self._event(entry.id, "created", actor, reason, after=entry)
        return entry.id

    def get_entry(self, entry_id: str) -> Entry | None:
        row = self.db.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        return Entry(**dict(row)) if row else None

    def list_entries(self) -> list[Entry]:
        rows = self.db.execute("SELECT * FROM entries ORDER BY recorded_at DESC, id").fetchall()
        return [Entry(**dict(row)) for row in rows]

    def update_entry(self, entry: Entry, actor: str, reason: str) -> None:
        with self._write():
            old = self.get_entry(entry.id)
            if old is None:
                raise KeyError(entry.id)
            if entry.status == "用户确认" and old.status != "用户确认":
                raise ValueError("状态只能通过逐条确认操作升级")
            claim_fields = ("content", "category", "source_type", "source_ref", "source_scope",
                            "scene", "condition", "valid_until", "expression_kind",
                            "answer_kind", "material_kind", "one_off")
            changed = any(getattr(old, field) != getattr(entry, field) for field in claim_fields)
            status = entry.status
            if old.status == "用户确认" and status == "用户确认" and changed:
                status = "模型推断"
            confidence = entry.confidence
            if status == "模型推断" and confidence == "高":
                confidence = "中"
            entry = replace(entry, status=status, confidence=confidence, recorded_at=old.recorded_at,
                            last_confirmed_at=old.last_confirmed_at if status == "用户确认" else "未确认")
            entry.validate()
            self._update("entries", entry)
            self._event(entry.id, "updated", actor, reason, before=old, after=entry)

    @staticmethod
    def _require_user(actor: str, reason: str) -> None:
        if actor != USER or not reason.strip():
            raise ValueError("请由被测用户逐条核对并填写理由")

    def confirm_entry(self, entry_id: str, actor: str, reason: str) -> None:
        self._require_user(actor, reason)
        with self._write():
            old = self.get_entry(entry_id)
            if old is None:
                raise KeyError(entry_id)
            if old.status == "尚未知晓":
                raise ValueError("请先填写可核对的内容并保存，再逐条确认")
            new = replace(old, status="用户确认", last_confirmed_at=timestamp())
            new.validate()
            self._update("entries", new)
            self._event(entry_id, "user_confirmed", actor, reason, before=old, after=new)

    def delete_entry(self, entry_id: str, actor: str) -> None:
        with self._write():
            if self.get_entry(entry_id) is None:
                raise KeyError(entry_id)
            self._delete_entry_data(entry_id, actor)

    def _delete_entry_data(self, entry_id: str, actor: str) -> None:
        """Inside an existing write transaction, purge entry and linked copies."""
        self.db.execute(
            "DELETE FROM history WHERE entry_id IN "
            "(SELECT 'proposal:' || id FROM proposals WHERE target_entry_id=?)", (entry_id,),
        )
        self.db.execute("DELETE FROM proposals WHERE target_entry_id=?", (entry_id,))
        self.db.execute("DELETE FROM history WHERE entry_id=?", (entry_id,))
        self.db.execute("DELETE FROM entries WHERE id=?", (entry_id,))
        self._event(entry_id, "deleted", actor, "本人请求删除")

    def history_for(self, entry_id: str) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM history WHERE entry_id = ? ORDER BY event_id", (entry_id,)
        ).fetchall()

    def permissions(self) -> dict[str, bool]:
        values = dict(self.db.execute("SELECT key, value FROM settings"))
        return {key: value == "1" for key, value in values.items()}

    def set_permission(self, point: int | None, enabled: bool) -> None:
        if point is None:
            key = "external_enabled"
        elif point in EXTERNAL_POINTS:
            key = f"point_{point}"
        else:
            raise ValueError("外部点 2、3 不在本原型调用范围内")
        self.db.execute("UPDATE settings SET value=? WHERE key=?",
                        ("1" if enabled else "0", key))
        self.db.commit()

    def can_call(self, point: int) -> bool:
        if point not in EXTERNAL_POINTS:
            return False
        state = self.permissions()
        return state.get("external_enabled", False) and state.get(f"point_{point}", False)

    def _revision(self, entry_id: str) -> int:
        row = self.db.execute(
            "SELECT COALESCE(MAX(event_id), 0) FROM history WHERE entry_id=?", (entry_id,),
        ).fetchone()
        return row[0]

    def profile_version(self) -> int:
        """Monotonic local audit version, including deletions and reversals."""
        row = self.db.execute("SELECT seq FROM sqlite_sequence WHERE name='history'").fetchone()
        return row[0] if row else 0

    def create_proposal(self, candidate: Entry, target_entry_id: str = "",
                        actor: str = "整理者", *,
                        feedback_source: dict | None = None, fingerprint: str = "") -> str:
        if feedback_source is not None:
            self._require_user(actor, "本人提交反馈候选")
            if not fingerprint:
                raise ValueError("反馈候选缺少重复提交标识")
        proposal_id = _id("T")
        candidate = replace(candidate, status="模型推断",
                            confidence="中" if candidate.confidence == "高" else candidate.confidence)
        candidate.validate()
        created = timestamp()
        with self._write():
            if feedback_source is not None:
                duplicate = self.db.execute(
                    "SELECT proposal_id FROM feedback_sources WHERE fingerprint=?", (fingerprint,),
                ).fetchone()
                if duplicate:
                    return duplicate[0]
            revision = self._revision(target_entry_id) if target_entry_id else 0
            if target_entry_id and self.get_entry(target_entry_id) is None:
                raise ValueError("目标画像条目不存在")
            row = Proposal(
                id=proposal_id, target_entry_id=target_entry_id, content=candidate.content,
                category=candidate.category, source_type=candidate.source_type,
                source_ref=candidate.source_ref, scene=candidate.scene, condition=candidate.condition,
                confidence=candidate.confidence, sensitivity=candidate.sensitivity,
                expression_kind=candidate.expression_kind, entry_status="模型推断", review_status="待审核",
                created_at=created, decided_at="未处理", source_scope=candidate.source_scope,
                valid_until=candidate.valid_until, answer_kind=candidate.answer_kind,
                material_kind=candidate.material_kind, one_off=candidate.one_off, target_revision=revision,
            )
            self._insert("proposals", row)
            if feedback_source is not None:
                self.db.execute(
                    "INSERT INTO feedback_sources(proposal_id, fingerprint, context_json) VALUES (?, ?, ?)",
                    (proposal_id, fingerprint, json.dumps(feedback_source, ensure_ascii=False)),
                )
            self._event(f"proposal:{proposal_id}", "proposal_created", actor, "候选条目，等待逐条复核")
        return proposal_id

    def get_proposal(self, proposal_id: str) -> Proposal | None:
        row = self.db.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
        return Proposal(**dict(row)) if row else None

    def list_proposals(self, pending_only: bool = False) -> list[Proposal]:
        where = " WHERE review_status='待审核'" if pending_only else ""
        rows = self.db.execute(
            "SELECT * FROM proposals" + where + " ORDER BY created_at, id"
        ).fetchall()
        return [Proposal(**dict(row)) for row in rows]

    def edit_proposal(self, proposal: Proposal, actor: str, reason: str) -> None:
        self._require_user(actor, reason)
        with self._write():
            old = self._pending_proposal(proposal.id)
            if proposal.target_entry_id != old.target_entry_id:
                raise ValueError("变更目标条目时请新建一条提议")
            proposal = replace(
                proposal, entry_status="模型推断", review_status=old.review_status,
                created_at=old.created_at, decided_at=old.decided_at, target_revision=old.target_revision,
                confidence="中" if proposal.confidence == "高" else proposal.confidence,
            )
            proposal.as_entry().validate()
            self._update("proposals", proposal)
            self._event(f"proposal:{proposal.id}", "proposal_edited", actor, reason, old, proposal)

    def _pending_proposal(self, proposal_id: str) -> Proposal:
        proposal = self.get_proposal(proposal_id)
        if proposal is None or proposal.review_status != "待审核":
            raise ValueError("请选择一条待审核提议")
        return proposal

    def approve_proposal(self, proposal_id: str, actor: str, reason: str) -> str:
        self._require_user(actor, reason)
        with self._write():
            proposal = self._pending_proposal(proposal_id)
            now = timestamp()
            entry_id = proposal.target_entry_id or _id("P")
            old = self.get_entry(entry_id) if proposal.target_entry_id else None
            if proposal.target_entry_id and (old is None or self._revision(entry_id) != proposal.target_revision):
                raise ValueError("目标条目已变更，请核对当前画像后新建提议")
            entry = replace(
                proposal.as_entry(entry_id, old.recorded_at if old else now),
                status="用户确认", last_confirmed_at=now,
            )
            entry.validate()
            if old:
                self._update("entries", entry)
            else:
                self._insert("entries", entry)
            self._event(entry_id, "proposal_approved", actor, reason, old, entry)
            self.db.execute(
                "UPDATE feedback_sources SET approval_event_id=? WHERE proposal_id=?",
                (self._revision(entry_id), proposal_id),
            )
            self.db.execute(
                "UPDATE proposals SET review_status='已批准', decided_at=?, target_entry_id=? WHERE id=?",
                (now, entry_id, proposal_id),
            )
            self._event(f"proposal:{proposal_id}", "proposal_approved", actor, reason)
        return entry_id

    def feedback_source(self, proposal_id: str) -> dict | None:
        row = self.db.execute(
            "SELECT context_json FROM feedback_sources WHERE proposal_id=?", (proposal_id,),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def undo_feedback_approval(self, proposal_id: str, actor: str, reason: str) -> None:
        """Restore the preceding entry only if no later edit would be lost."""
        self._require_user(actor, reason)
        with self._write():
            proposal = self.get_proposal(proposal_id)
            source = self.db.execute(
                "SELECT approval_event_id FROM feedback_sources WHERE proposal_id=?", (proposal_id,),
            ).fetchone()
            if proposal is None or proposal.review_status != "已批准" or not source or not source[0]:
                raise ValueError("请选择已批准的追问反馈提议")
            event_id = source[0]
            entry_id = proposal.target_entry_id
            if self._revision(entry_id) != event_id:
                raise ValueError("画像后来已有变更，请核对后另建更正提议，不能直接撤销")
            event = self.db.execute("SELECT * FROM history WHERE event_id=?", (event_id,)).fetchone()
            current = self.get_entry(entry_id)
            if current is None or event is None:
                raise ValueError("原批准记录或画像已不存在")
            previous = Entry(**json.loads(event["before_json"])) if event["before_json"] else None
            if previous:
                self._update("entries", previous)
            else:
                self.db.execute("DELETE FROM entries WHERE id=?", (entry_id,))
            self._event(entry_id, "feedback_approval_undone", actor, reason, current, previous)
            self.db.execute(
                "UPDATE proposals SET review_status='已撤销', decided_at=? WHERE id=?",
                (timestamp(), proposal_id),
            )
            self._event(f"proposal:{proposal_id}", "feedback_approval_undone", actor, reason)

    def reject_proposal(self, proposal_id: str, actor: str, reason: str) -> None:
        self._require_user(actor, reason)
        with self._write():
            self._pending_proposal(proposal_id)
            self.db.execute("UPDATE proposals SET review_status='已驳回', decided_at=? WHERE id=?",
                            (timestamp(), proposal_id))
            self._event(f"proposal:{proposal_id}", "proposal_rejected", actor, reason)

    def delete_proposal(self, proposal_id: str, actor: str) -> None:
        with self._write():
            proposal = self.get_proposal(proposal_id)
            if proposal is None:
                raise KeyError(proposal_id)
            # Undoing an addition removes the current entry but keeps audit
            # snapshots. Explicit deletion must also purge those orphan copies.
            if (proposal.review_status == "已撤销"
                    and self.feedback_source(proposal_id) is not None
                    and self.get_entry(proposal.target_entry_id) is None):
                self._delete_entry_data(proposal.target_entry_id, actor)
            self.db.execute("DELETE FROM proposals WHERE id=?", (proposal_id,))
            self.db.execute("DELETE FROM history WHERE entry_id=?", (f"proposal:{proposal_id}",))
            self._event(f"proposal:{proposal_id}", "proposal_deleted", actor, "本人请求删除")
