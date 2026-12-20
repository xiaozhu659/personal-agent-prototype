"""Thread-safe local session for the v3 two-person rehearsal workbench."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import RLock
from typing import Any
import sys

V3_ROOT = Path(__file__).resolve().parent
V2_ROOT = V3_ROOT.parent / "v2"

if str(V2_ROOT) not in sys.path:
    sys.path.insert(0, str(V2_ROOT))

from core_report import adapter_summary  # noqa: E402
from engine import RelationshipRoom  # noqa: E402
from models import (  # noqa: E402
    ApprovalDecision,
    CandidateStatus,
    ClarificationStatus,
    InitiativeDecision,
    InitiativeStatus,
)
from run_core_demo import build_room  # noqa: E402


STAGES = {
    "initiative": (
        "参加同意",
        "合成 Agent 已提出演练建议；两位本人分别决定是否参加。",
    ),
    "declined": (
        "本次不启动",
        "至少一位本人未同意演练。已有提议保留，本次不会进入公开事件。",
    ),
    "ready_first": (
        "开始第一段事件",
        "两位本人都已同意，可以进入周五观影与访客想法。",
    ),
    "clarify": (
        "等待本人补充",
        "个人核心在关键缺口处暂停；只需处理属于自己的追问。",
    ),
    "ready_negotiation": (
        "进入公开协商",
        "当前没有待本人处理的缺口，可以让两位 Agent 依次公开表达。",
    ),
    "ready_rules": (
        "形成规则草案",
        "公开协商已完成；合成协调器将依据公开差异拟写待审规则。",
    ),
    "rule_review": (
        "真人确认规则",
        "每条规则都要得到双方本人分别批准；修改会使旧批准失效。",
    ),
    "ready_reenact": (
        "按规则重演",
        "当前规则已由双方确认，可以按精确版本重演同一事件。",
    ),
    "ready_second": (
        "进入次日收尾",
        "观演事件已重演；可以继续进入访客离开后的公共桌面事件。",
    ),
    "clarify_second": (
        "本人决定收尾事项",
        "次日事件出现新的信息缺口；回答或明确保留未知，不自动写成责任。",
    ),
    "manual": (
        "查看关系说明书",
        "次日事件的新缺口已由本人处理；可以查看当前模拟条款和现实沟通清单。",
    ),
    "exited": (
        "演练已退出",
        "退出后不再接受新的协商、规则修改或重演；历史与手册仍然保留。",
    ),
}


def _clean_text(value: Any, field: str, *, required: bool = False, limit: int = 2000) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} 必须是文本")
    cleaned = value.strip()
    if required and not cleaned:
        raise ValueError(f"{field} 不能为空")
    if len(cleaned) > limit:
        raise ValueError(f"{field} 不能超过 {limit} 字")
    return cleaned


def _require_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} 必须是布尔值")
    return value


class _RoomSession:
    """One shared, in-memory room plus role-filtered views.

    Role names are self-asserted local demo identities. This class filters
    private fields for the active role, but it is not an authentication system.
    """

    def __init__(self) -> None:
        self._lock = RLock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.room, self.fixture = build_room()
            self.initiative = self.room.propose_initiative(self.fixture.initiative)

    def _require_actor(self, actor: str) -> str:
        if actor not in self.room.participants:
            raise PermissionError("未知的本机演示角色")
        return actor

    def _stage_id(self) -> str:
        room = self.room
        if room.exited:
            return "exited"
        status = room.initiative_status(room.latest_initiative)
        if status is InitiativeStatus.DECLINED:
            return "declined"
        if status is not InitiativeStatus.ACCEPTED:
            return "initiative"
        first, second = self.fixture.events
        first_rounds = [item for item in room.trajectories if item.event_id == first.event_id]
        if not first_rounds:
            return "ready_first"
        if room._event_has_open_gaps(first.event_id):
            return "clarify"
        if not any(item.event_id == first.event_id for item in room.messages):
            return "ready_negotiation"
        if not room.rules:
            return "ready_rules"
        if len(room.confirmed_rules()) != len(room.rules):
            return "rule_review"
        if not any(
            item.event_id == first.event_id and item.kind == "reenactment"
            for item in room.trajectories
        ):
            return "ready_reenact"
        if not any(
            item.event_id == second.event_id and item.kind == "initial"
            for item in room.trajectories
        ):
            return "ready_second"
        if room._event_has_open_gaps(second.event_id):
            return "clarify_second"
        return "manual"

    def _view_unlocked(self, actor: str) -> dict[str, Any]:
        actor = self._require_actor(actor)
        snapshot = self.room.snapshot()
        stage_id = self._stage_id()
        stage_label, stage_description = STAGES[stage_id]
        roles = [
            {
                "id": owner_id,
                "name": self.room.profiles[owner_id].display_name,
                "synthetic": True,
            }
            for owner_id in self.room.participants
        ]
        own_clarifications = [
            {
                "request_id": item.request_id,
                "owner_id": item.owner_id,
                "event_id": item.event_id,
                "topic": item.topic,
                "label": item.label,
                "question": item.question,
                "status": item.status.value,
                "reply": item.reply.text if item.reply else "",
                "use_in_simulation": bool(item.reply and item.reply.use_in_simulation),
                "profile_update_requested": bool(
                    item.reply and item.reply.propose_profile_update
                ),
            }
            for item in self.room.clarifications
            if item.owner_id == actor
        ]
        own_candidates = [
            {
                "candidate_id": item.candidate_id,
                "source_request_id": item.source_request_id,
                "text": item.text,
                "status": item.status.value,
                "applied_to_profile": item.applied_to_profile,
            }
            for item in self.room.profile_candidates
            if item.owner_id == actor
        ]
        totals = adapter_summary(self.room)["totals"]
        return {
            "schema": "relationship-fitting-room-v3-workbench-view",
            "local_demo_only": True,
            "authentication": "self_asserted_local_role",
            "actor": actor,
            "roles": roles,
            "status": "exited" if self.room.exited else "active",
            "stage": {
                "id": stage_id,
                "label": stage_label,
                "description": stage_description,
            },
            "events": snapshot["events"],
            "initiative": snapshot["initiatives"][-1],
            "trajectories": snapshot["trajectories"],
            "messages": snapshot["messages"],
            "rules": snapshot["rules"],
            "comparisons": snapshot["comparisons"],
            "manual": snapshot["manual"],
            "exit": snapshot["exit"],
            "audit": snapshot["audit"],
            "my_clarifications": own_clarifications,
            "my_candidates": own_candidates,
            "counts": {
                "open_clarifications_total": sum(
                    item.status is ClarificationStatus.OPEN
                    for item in self.room.clarifications
                ),
                "my_open_clarifications": sum(
                    item.status is ClarificationStatus.OPEN
                    and item.owner_id == actor
                    for item in self.room.clarifications
                ),
                "confirmed_rules": len(self.room.confirmed_rules()),
                "rules_total": len(self.room.rules),
                "pending_candidates_total": sum(
                    item.status is CandidateStatus.PENDING
                    for item in self.room.profile_candidates
                ),
            },
            "core": {
                "respond_questions": totals["respond_questions"],
                "negotiation_questions": totals["negotiation_questions"],
                "rule_applications": totals["rule_applications"],
                "external_model_calls": totals["external_model_calls"],
            },
        }

    def view(self, actor: str) -> dict[str, Any]:
        with self._lock:
            return self._view_unlocked(actor)

    def perform(self, actor: str, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        if not isinstance(payload, dict):
            raise ValueError("动作参数必须是对象")
        with self._lock:
            actor = self._require_actor(actor)
            if action == "reset":
                self.reset()
                return self._view_unlocked(actor)
            if self.room.exited:
                raise PermissionError("本次演练已退出；只能查看历史或重新开始")

            if action == "decide_initiative":
                decision = payload.get("decision")
                if decision not in ("accept", "decline"):
                    raise ValueError("参加决定无效")
                self.room.decide_initiative(
                    self.room.human_control(actor),
                    self.initiative.initiative_id,
                    InitiativeDecision(decision),
                    _clean_text(payload.get("note", ""), "备注", limit=500),
                )
            elif action == "run_event":
                self.room.run_event(_clean_text(payload.get("event_id"), "事件编号", required=True))
            elif action == "answer_clarification":
                request_id = _clean_text(payload.get("request_id"), "请求编号", required=True)
                request = next(
                    (item for item in self.room.clarifications if item.request_id == request_id),
                    None,
                )
                if request is None:
                    raise ValueError("澄清请求不存在")
                if request.owner_id != actor:
                    raise PermissionError("只有被追问的本人可以回答")
                self.room.answer_clarification(
                    self.room.human_control(actor),
                    request_id,
                    _clean_text(payload.get("text"), "回答", required=True, limit=1000),
                    use_in_simulation=_require_bool(
                        payload.get("use_in_simulation", False),
                        "允许本轮模拟使用",
                    ),
                    propose_profile_update=_require_bool(
                        payload.get("propose_profile_update", False),
                        "形成画像候选",
                    ),
                )
            elif action == "keep_unknown":
                request_id = _clean_text(payload.get("request_id"), "请求编号", required=True)
                request = next(
                    (item for item in self.room.clarifications if item.request_id == request_id),
                    None,
                )
                if request is None:
                    raise ValueError("澄清请求不存在")
                if request.owner_id != actor:
                    raise PermissionError("只有被追问的本人可以保留未知")
                self.room.keep_unknown(
                    self.room.human_control(actor),
                    request_id,
                    _clean_text(payload.get("note", ""), "备注", limit=500),
                )
            elif action == "run_negotiation":
                event_id = _clean_text(payload.get("event_id"), "事件编号", required=True)
                if any(item.event_id == event_id for item in self.room.messages):
                    raise ValueError("该事件已经完成公开协商")
                self.room.run_negotiation(event_id)
            elif action == "propose_rules":
                if self.room.rules:
                    raise ValueError("规则草案已经生成")
                first_event = self.fixture.events[0].event_id
                if not any(item.event_id == first_event for item in self.room.messages):
                    raise ValueError("先完成公开协商，再生成规则草案")
                self.room.propose_from(self.fixture.coordinator)
            elif action in ("approve_rule", "reject_rule"):
                rule_id = _clean_text(payload.get("rule_id"), "规则编号", required=True)
                decision = (
                    ApprovalDecision.APPROVE
                    if action == "approve_rule"
                    else ApprovalDecision.REJECT
                )
                if decision is ApprovalDecision.APPROVE:
                    self.room.approve_rule(
                        self.room.human_control(actor),
                        rule_id,
                        _clean_text(payload.get("note", ""), "备注", limit=500),
                    )
                else:
                    self.room.reject_rule(
                        self.room.human_control(actor),
                        rule_id,
                        _clean_text(payload.get("note", ""), "备注", limit=500),
                    )
            elif action == "edit_rule":
                self.room.edit_rule(
                    self.room.human_control(actor),
                    _clean_text(payload.get("rule_id"), "规则编号", required=True),
                    _clean_text(payload.get("title"), "标题", required=True, limit=120),
                    _clean_text(payload.get("text"), "规则正文", required=True, limit=1000),
                    _clean_text(payload.get("rationale", ""), "修改说明", limit=500),
                )
            elif action == "re_enact":
                self.room.re_enact(_clean_text(payload.get("event_id"), "事件编号", required=True))
            elif action == "review_candidate":
                candidate_id = _clean_text(payload.get("candidate_id"), "候选编号", required=True)
                decision = payload.get("decision")
                if decision == "approve":
                    status = CandidateStatus.APPROVED_FOR_PROFILE_WORKFLOW
                elif decision == "reject":
                    status = CandidateStatus.REJECTED
                else:
                    raise ValueError("候选审核决定无效")
                self.room.review_profile_candidate(
                    self.room.human_control(actor),
                    candidate_id,
                    status,
                )
            elif action == "request_exit":
                self.room.request_exit(
                    self.room.human_control(actor),
                    _clean_text(payload.get("reason"), "退出原因", required=True, limit=500),
                )
            else:
                raise ValueError("不支持的动作")
            return self._view_unlocked(actor)


class RehearsalSession:
    """Public facade that runs the SQLite-backed room on one owned thread."""

    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="relationship-room-v3",
        )
        self._inner = self._executor.submit(_RoomSession).result()
        self._closed = False

    def _call(self, method: str, *args: Any) -> Any:
        if self._closed:
            raise RuntimeError("本机会话已经关闭")
        return self._executor.submit(getattr(self._inner, method), *args).result()

    def reset(self) -> None:
        self._call("reset")

    def view(self, actor: str) -> dict[str, Any]:
        return self._call("view", actor)

    def perform(
        self,
        actor: str,
        action: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self._call("perform", actor, action, payload)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._executor.shutdown(wait=True, cancel_futures=True)
