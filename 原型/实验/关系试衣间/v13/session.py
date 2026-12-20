"""v13 session extensions: lifecycle controls and active-room persistence."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V11_ROOT = HERE.parent / "v11"
V12_ROOT = HERE.parent / "v12"
for path in (V12_ROOT, V11_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from session_adapter import (  # noqa: E402
    ApiRehearsalSession,
    ApiSessionError,
    STAGES as BASE_STAGES,
)
from workspace_state import LocalWorkspaceState  # noqa: E402


STAGES = {
    **BASE_STAGES,
    "paused": (
        "演练已暂停",
        "暂停期间不能继续事件、协商或规则动作；双方恢复同意后回到原阶段。",
    ),
    "completing": (
        "等待双方确认完成",
        "一位本人已提交完成确认，仍需另一方本人独立确认。",
    ),
    "completed": (
        "演练已完成",
        "双方本人已确认结束本次模拟；历史保留，可进一步归档。",
    ),
    "archived": (
        "演练已归档",
        "房间已归档并保持只读；需要继续演练时应创建新房间。",
    ),
}
LIFECYCLE_ACTIONS = {
    "pause_protocol",
    "resume_protocol",
    "complete_protocol",
    "archive_protocol",
}


class RecoverableApiSession(ApiRehearsalSession):
    """Extends the v12 adapter without changing its frozen source."""

    def __init__(
        self,
        *,
        workspace_state: LocalWorkspaceState | None = None,
        workspace_scope: str | None = None,
        workspace_api_port: int | None = None,
        **kwargs,
    ) -> None:
        self._workspace_state = workspace_state
        self._workspace_scope = workspace_scope
        self._workspace_api_port = workspace_api_port
        self._legacy_projection = False
        super().__init__(**kwargs)

    def _stage(self, raw: dict[str, object]) -> str:
        if self._legacy_projection:
            return super()._stage(raw)
        protocol = self._protocol(raw)
        lifecycle = protocol.get("lifecycle_state")
        room = raw["room"]
        assert isinstance(room, dict)
        exit_info = room.get("exit")
        declined = (
            isinstance(exit_info, dict)
            and isinstance(exit_info.get("reason"), str)
            and exit_info["reason"].startswith("拒绝参加合成演练")
        )
        if declined:
            return "declined"
        if lifecycle == "archived":
            return "archived"
        if lifecycle == "completed":
            return "completed"
        if lifecycle == "paused":
            return "paused"
        votes = protocol.get("completion_votes")
        if lifecycle == "active" and isinstance(votes, list) and votes:
            return "completing"
        return super()._stage(raw)

    def _compat_view(self, actor: str, raw: dict[str, object]) -> dict[str, object]:
        actual_stage = self._stage(raw)
        if actual_stage in BASE_STAGES:
            view = super()._compat_view(actor, raw)
        else:
            projected = deepcopy(raw)
            protocol = projected.get("protocol")
            if isinstance(protocol, dict):
                protocol["lifecycle_state"] = "active"
            self._legacy_projection = True
            try:
                view = super()._compat_view(actor, projected)
            finally:
                self._legacy_projection = False
            label, description = STAGES[actual_stage]
            view["stage"] = {
                "id": actual_stage,
                "label": label,
                "description": description,
            }
        view["schema"] = "relationship-fitting-room-v13-api-adapter-view"
        protocol = self._protocol(raw)
        view["lifecycle"] = {
            "lifecycle_state": protocol.get("lifecycle_state"),
            "activation_votes": list(protocol.get("activation_votes", [])),
            "resume_votes": list(protocol.get("resume_votes", [])),
            "completion_votes": list(protocol.get("completion_votes", [])),
            "lifecycle_reason": protocol.get("lifecycle_reason", ""),
            "updated_at": protocol.get("updated_at", ""),
        }
        lifecycle = protocol.get("lifecycle_state")
        if lifecycle in {"paused", "completed", "archived"}:
            view["status"] = lifecycle
        return view

    def _remember_room(self) -> None:
        if (
            self._workspace_state is not None
            and self._workspace_scope is not None
            and self._workspace_api_port is not None
        ):
            self._workspace_state.set_active_room(
                self._workspace_scope,
                self.current_room_id,
                api_port=self._workspace_api_port,
            )

    def _reset(self, actor: str) -> dict[str, object]:
        view = super()._reset(actor)
        self._remember_room()
        return view

    def _perform_lifecycle(
        self,
        actor: str,
        action: str,
        payload: dict[str, object],
    ) -> dict[str, object]:
        actor = self._require_actor(actor)
        self._drain_pending()
        if action == "pause_protocol":
            if set(payload) - {"reason"}:
                raise ValueError("暂停动作包含未知字段")
            reason = payload.get("reason", "")
            if not isinstance(reason, str) or len(reason.strip()) > 500:
                raise ValueError("暂停原因必须是五百字以内的文本")
            self._execute(actor, "lifecycle.pause", {"reason": reason.strip()})
        elif action == "resume_protocol":
            if payload:
                raise ValueError("恢复动作不接受参数")
            self._execute(actor, "lifecycle.resume", {})
        elif action == "complete_protocol":
            if payload:
                raise ValueError("完成确认不接受参数")
            self._execute(actor, "lifecycle.complete", {})
        elif action == "archive_protocol":
            if payload:
                raise ValueError("归档动作不接受参数")
            self._execute(actor, "lifecycle.archive", {})
        else:
            raise ValueError("未知生命周期动作")
        return self._compat_view(actor, self._raw_view(actor))

    def perform(
        self,
        actor: str,
        action: str,
        payload: dict[str, object] | None = None,
    ) -> dict[str, object]:
        actual_payload = payload or {}
        if not isinstance(actual_payload, dict):
            raise ValueError("动作参数必须是对象")
        if action in LIFECYCLE_ACTIONS:
            with self._lock:
                return self._perform_lifecycle(actor, action, actual_payload)
        if action == "reset":
            with self._lock:
                return self._reset(self._require_actor(actor))
        return super().perform(actor, action, actual_payload)


__all__ = [
    "LIFECYCLE_ACTIONS",
    "RecoverableApiSession",
    "STAGES",
]
