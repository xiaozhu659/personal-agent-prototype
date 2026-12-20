"""Local follow-up feedback shared by the desktop and future conversation adapters."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import uuid

from core import Answer, answer_question
from profile_fields import Entry, SCENE, USER, check_material
from storage import Storage


@dataclass(frozen=True)
class FeedbackTurn:
    id: str
    owner_session: str
    question: str
    answer: str
    follow_up: str
    evidence_ids: tuple[str, ...]
    inferences: tuple[str, ...]
    active_condition: str
    profile_version: int
    purpose: str


class FeedbackSession:
    """One event. Replies stay in memory until an explicit proposal operation."""

    def __init__(self, store: Storage, turn: FeedbackTurn):
        if turn.owner_session != store.session_id:
            raise ValueError("反馈必须使用产生该回答的同一画像库会话")
        if turn.purpose != "普通开发交流":
            raise ValueError("评测、私人自答和留出材料不能进入画像反馈")
        self.store = store
        self.turn = turn
        self.reply = ""

    @classmethod
    def from_answer(cls, store: Storage, question: str, answer: Answer, *,
                    active_condition: str = "", inferences: tuple[str, ...] = (),
                    purpose: str = "普通开发交流") -> FeedbackSession:
        if not question.strip():
            raise ValueError("反馈需要关联具体事件问题")
        return cls(store, FeedbackTurn(
            uuid.uuid4().hex, store.session_id, question, answer.reply, answer.follow_up,
            tuple(item.id for item in answer.evidence), inferences, active_condition,
            store.profile_version(), purpose,
        ))

    def record_reply(self, reply: str, *, actor: str) -> None:
        if actor != USER:
            raise ValueError("只有本人回复可以整理为个人画像候选")
        if not reply.strip():
            raise ValueError("请先填写本人补充")
        check_material("本人资料", "追问回复", reply)
        self.reply = reply.strip()

    def continue_current(self, *, embedding_provider) -> Answer:
        """Rerun the current event with an ephemeral entry. Never persist it."""
        if not self.reply:
            raise ValueError("请先填写本人补充")
        if embedding_provider is None:
            raise ValueError("本地支持性检索不可用，本次未改用关键词检索")
        # A fresh, in-memory database leaves live permissions closed and cannot
        # mutate the real profile, even if the answer function changes later.
        temporary = Storage(":memory:")
        try:
            for entry in self.store.list_entries():
                temporary._insert("entries", entry)
            entry = Entry(
                "SESSION-" + self.turn.id, self.reply, "典型选择", "用户确认",
                "本人本次补充", self.turn.id, "", SCENE, self.turn.active_condition,
                "未评估", "中", "", "本人原话",
                source_scope="仅当前事件的本人补充，不是长期画像", one_off=True,
            )
            entry.validate()
            temporary._insert("entries", entry)
            temporary.db.commit()
            return answer_question(
                temporary, self.turn.question, USER,
                active_condition=self.turn.active_condition,
                embedding_provider=embedding_provider,
            )
        finally:
            temporary.close()

    def propose(self, *, actor: str, scope: str, condition: str, exceptions: str = "",
                category: str = "偏好", target_entry_id: str = "",
                valid_until: str = "", sensitivity: str = "中",
                answer_kind: str = "有描述") -> str:
        if actor != USER or not self.reply:
            raise ValueError("请由本人先填写回复")
        if scope not in ("仅本次", "长期适用"):
            raise ValueError("请选择仅本次或长期适用")
        if scope == "长期适用" and not condition.strip():
            raise ValueError("请明确适用条件，确实没有时填写不限")
        condition = condition.strip()
        exceptions = exceptions.strip()
        if scope == "仅本次":
            condition = f"仅本次事件（{self.turn.id}）\n{self.turn.question}\n{condition}".strip()
        if exceptions:
            condition += f"\n例外情况\n{exceptions}"
        source = {
            "turn_id": self.turn.id, "question": self.turn.question,
            "answer": self.turn.answer, "follow_up": self.turn.follow_up,
            "evidence_ids": self.turn.evidence_ids, "inferences": self.turn.inferences,
            "reply": self.reply, "scope": scope, "condition": condition,
            "exceptions": exceptions, "profile_version": self.turn.profile_version,
            "target_before": (asdict(self.store.get_entry(target_entry_id))
                              if target_entry_id and self.store.get_entry(target_entry_id) else None),
            "method": "本人原话复制，未经模型概括",
        }
        check_material("本人资料", "追问回复", json.dumps(source, ensure_ascii=False))
        candidate = Entry(
            "", self.reply, category, "模型推断", "本人追问回复",
            f"feedback:{self.turn.id}", "", SCENE, condition,
            "未评估", sensitivity, "未确认", "本人原话",
            source_scope="本人回复原话及逐条确认的场景范围",
            valid_until=valid_until, answer_kind=answer_kind, one_off=scope == "仅本次",
        )
        fingerprint_source = {key: value for key, value in source.items() if key != "target_before"}
        fingerprint = hashlib.sha256(json.dumps(
            {"source": fingerprint_source, "candidate": asdict(candidate), "target": target_entry_id},
            sort_keys=True, ensure_ascii=False,
        ).encode("utf-8")).hexdigest()
        return self.store.create_proposal(
            candidate, target_entry_id, actor, feedback_source=source, fingerprint=fingerprint,
        )

    def propose_for_review(self, *, actor: str) -> str:
        """Create a narrow, reviewable profile candidate from the reply verbatim."""
        condition = (
            "仅适用于大学宿舍中与原问题直接相关的情境。\n"
            f"原问题：{self.turn.question}"
        )
        if self.turn.active_condition.strip():
            condition += f"\n原问题的适用条件：{self.turn.active_condition.strip()}"
        return self.propose(
            actor=actor,
            scope="长期适用",
            condition=condition,
            category="典型选择",
        )
