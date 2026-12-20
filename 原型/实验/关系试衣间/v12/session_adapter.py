"""Translate the v3 workbench session contract to the durable v10 API."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import secrets
import sys
from threading import RLock
from typing import Any


HERE = Path(__file__).resolve().parent
V11_ROOT = HERE.parent / "v11"
if str(V11_ROOT) not in sys.path:
    sys.path.insert(0, str(V11_ROOT))

from v10_client import (  # noqa: E402
    V10AdminClient,
    V10ClientError,
    V10ParticipantClient,
    V10TransportError,
)
from vault import (  # noqa: E402
    CredentialKey,
    CredentialVaultError,
    LocalCredentialVault,
    normalize_loopback_url,
    validate_safe_id,
)


FIXTURE_KEY = "v6-common-power-strip-offline"
ACTORS = ("synthetic-xu", "synthetic-lu")
DECLINE_REASON_PREFIX = "拒绝参加合成演练"


class ApiSessionError(RuntimeError):
    """Persistent API unavailable or in a state the adapter cannot project."""

    def __init__(self, message: str, *, code: str = "SESSION_UNAVAILABLE") -> None:
        super().__init__(message)
        self.code = code


class SessionRevisionConflict(ApiSessionError):
    """A retried command lost its expected revision to another writer."""

    def __init__(
        self,
        message: str = "房间状态已被其他操作更新，请刷新后重试",
    ) -> None:
        super().__init__(message, code="SESSION_REVISION_CONFLICT")


@dataclass(frozen=True)
class _PendingCommand:
    actor: str
    command_id: str
    expected_revision: int
    action: str
    payload: dict[str, object]


STAGES = {
    "initiative": (
        "参加同意",
        "合成 Agent 已提出插线板演练建议；两位本人分别决定是否参加。",
    ),
    "declined": (
        "本次不启动",
        "至少一位本人没有同意演练；本次不会进入公开事件，旧记录仍保留。",
    ),
    "ready_first": (
        "开始合成事件",
        "两位本人都已同意，可以进入工作日晚间公共插线板事件。",
    ),
    "clarify": (
        "等待本人补充",
        "当前事件存在信息缺口；只需处理属于自己的追问。",
    ),
    "ready_negotiation": (
        "进入公开协商",
        "当前没有待本人处理的缺口，可以让两位 Agent 公开表达。",
    ),
    "ready_rules": (
        "形成规则草案",
        "公开协商已完成；协调器将依据公开内容拟写待审规则。",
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
        "进入下一段事件",
        "当前事件已重演，可以继续运行已登记的下一个事件。",
    ),
    "clarify_second": (
        "本人决定后续事件",
        "后续事件出现新的信息缺口；回答或明确保留未知。",
    ),
    "manual": (
        "查看关系说明书",
        "已按确认规则重演当前事件；可以查看模拟条款和现实沟通清单。",
    ),
    "exited": (
        "演练已退出",
        "退出后不再接受协商、规则修改或重演；历史与手册仍然保留。",
    ),
}


def _text(
    value: object,
    field: str,
    *,
    required: bool = False,
    limit: int = 2000,
) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} 必须是文本")
    cleaned = value.strip()
    if required and not cleaned:
        raise ValueError(f"{field} 不能为空")
    if len(cleaned) > limit:
        raise ValueError(f"{field} 不能超过 {limit} 字")
    return cleaned


def _boolean(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} 必须是布尔值")
    return value


class ApiRehearsalSession:
    """One durable room exposed through the v3 ``view``/``perform`` surface.

    The v10 fixture contains synthetic Xu and Lu and one power-strip event.
    Actor names and event content pass through unchanged. ``reset`` provisions
    a fresh room and intentionally keeps the previous room in the database.
    """

    def __init__(
        self,
        *,
        base_url: str,
        room_id: str,
        vault: LocalCredentialVault,
        admin: V10AdminClient | None = None,
        fixture_key: str = FIXTURE_KEY,
        auto_provision: bool = False,
    ) -> None:
        try:
            self.base_url = normalize_loopback_url(base_url)
            self.room_id = validate_safe_id(room_id, "房间编号")
            self.fixture_key = validate_safe_id(fixture_key, "夹具编号")
        except CredentialVaultError as error:
            raise ValueError(str(error)) from None
        self._vault = vault
        self._admin = admin
        self._lock = RLock()
        self._base_room_id = self.room_id
        self._reset_count = 0
        self._pending: _PendingCommand | None = None
        self._revision: int | None = None
        self._clients = self._connect_room(auto_provision=auto_provision)

    def _room_keys(self, room_id: str) -> list[CredentialKey]:
        return [
            key
            for key in self._vault.list_credentials()
            if key.base_url == self.base_url and key.room_id == room_id
        ]

    def _connect_room(
        self,
        *,
        auto_provision: bool,
    ) -> dict[str, V10ParticipantClient]:
        keys = self._room_keys(self.room_id)
        if not keys and auto_provision:
            if self._admin is None:
                raise ApiSessionError(
                    "凭据库中没有该房间，且未提供配置方客户端",
                    code="SESSION_PROVISION_REQUIRED",
                )
            try:
                self._admin.provision(
                    self._vault,
                    room_id=self.room_id,
                    fixture_key=self.fixture_key,
                )
            except (V10ClientError, V10TransportError, CredentialVaultError) as error:
                raise ApiSessionError(
                    f"无法创建持久化房间：{error}",
                    code="SESSION_PROVISION_FAILED",
                ) from None
            keys = self._room_keys(self.room_id)
        if len(keys) != 2 or {key.actor_id for key in keys} != set(ACTORS):
            raise ApiSessionError(
                "v12 需要凭据库中恰好两枚许、陆参与者凭据",
                code="SESSION_CREDENTIAL_SET_INVALID",
            )
        clients = {
            key.actor_id: V10ParticipantClient(
                self.base_url,
                self.room_id,
                key.actor_id,
                self._vault,
            )
            for key in keys
        }
        for client in clients.values():
            try:
                client.recover()
            except (V10ClientError, V10TransportError, CredentialVaultError) as error:
                raise ApiSessionError(
                    f"待处理凭据轮换无法恢复：{error}",
                    code="SESSION_ROTATION_RECOVERY_FAILED",
                ) from None
        return clients

    @property
    def current_room_id(self) -> str:
        return self.room_id

    def _require_actor(self, actor: str) -> str:
        if not isinstance(actor, str) or actor not in self._clients:
            raise PermissionError("未知参与者或没有该角色的本机凭据")
        return actor

    @staticmethod
    def _raise_client_error(error: V10ClientError):
        if error.code in {"capability_invalid", "capability_expired"}:
            raise PermissionError("本机参与者凭据无效、已过期或已撤销") from None
        if error.code in {"stale_revision", "idempotency_conflict"}:
            raise SessionRevisionConflict() from None
        raise ValueError(f"持久化后端拒绝操作：{error.message}") from None

    def _raw_view(self, actor: str) -> dict[str, object]:
        try:
            view = self._clients[actor].view()
        except V10ClientError as error:
            self._raise_client_error(error)
            raise AssertionError("unreachable")
        except V10TransportError:
            raise ApiSessionError(
                "无法读取持久化房间；操作结果可能不确定",
                code="SESSION_TRANSPORT_UNCERTAIN",
            ) from None
        revision = view.get("revision")
        if not isinstance(revision, int) or isinstance(revision, bool):
            raise ApiSessionError(
                "持久化房间响应缺少有效修订号",
                code="SESSION_RESPONSE_INVALID",
            )
        self._revision = revision
        return view

    def _command_id(
        self,
        actor: str,
        expected_revision: int,
        action: str,
        payload: dict[str, object],
    ) -> str:
        canonical = json.dumps(
            {
                "actor": actor,
                "expected_revision": expected_revision,
                "action": action,
                "payload": payload,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        digest = hashlib.sha256(canonical).hexdigest()[:20]
        return f"v12-r{expected_revision}-{digest}"

    def _drain_pending(self) -> None:
        pending = self._pending
        if pending is None:
            return
        try:
            result = self._clients[pending.actor].execute(
                command_id=pending.command_id,
                expected_revision=pending.expected_revision,
                action=pending.action,
                payload=pending.payload,
            )
        except V10TransportError:
            raise ApiSessionError(
                "上一次持久化命令仍无法确认结果，可按原操作重试",
                code="SESSION_TRANSPORT_UNCERTAIN",
            ) from None
        except V10ClientError as error:
            self._pending = None
            if error.code == "stale_revision":
                raise SessionRevisionConflict() from None
            self._raise_client_error(error)
            raise AssertionError("unreachable")
        self._pending = None
        revision = result.get("revision")
        if not isinstance(revision, int) or isinstance(revision, bool):
            raise ApiSessionError(
                "持久化命令响应缺少有效修订号",
                code="SESSION_RESPONSE_INVALID",
            )
        self._revision = revision

    def _execute(
        self,
        actor: str,
        action: str,
        payload: dict[str, object] | None = None,
    ) -> dict[str, object]:
        self._drain_pending()
        if self._revision is None:
            self._raw_view(actor)
        assert self._revision is not None
        actual_payload = dict(payload or {})
        expected = self._revision
        command_id = self._command_id(actor, expected, action, actual_payload)
        pending = _PendingCommand(
            actor,
            command_id,
            expected,
            action,
            actual_payload,
        )
        self._pending = pending
        try:
            result = self._clients[actor].execute(
                command_id=command_id,
                expected_revision=expected,
                action=action,
                payload=actual_payload,
            )
        except V10TransportError:
            raise ApiSessionError(
                "持久化命令响应丢失；下一次同一操作会先按原命令编号重试",
                code="SESSION_TRANSPORT_UNCERTAIN",
            ) from None
        except V10ClientError as error:
            self._pending = None
            self._raise_client_error(error)
            raise AssertionError("unreachable")
        self._pending = None
        revision = result.get("revision")
        if not isinstance(revision, int) or isinstance(revision, bool):
            raise ApiSessionError(
                "持久化命令响应缺少有效修订号",
                code="SESSION_RESPONSE_INVALID",
            )
        self._revision = revision
        return result

    @staticmethod
    def _initiative(raw: dict[str, object]) -> dict[str, Any]:
        room = raw["room"]
        assert isinstance(room, dict)
        initiatives = room.get("initiatives")
        if not isinstance(initiatives, list) or not initiatives:
            raise ApiSessionError(
                "房间没有可用的演练提议",
                code="SESSION_RESPONSE_INVALID",
            )
        initiative = initiatives[-1]
        if not isinstance(initiative, dict):
            raise ApiSessionError(
                "房间提议结构无效",
                code="SESSION_RESPONSE_INVALID",
            )
        return initiative

    @staticmethod
    def _protocol(raw: dict[str, object]) -> dict[str, Any]:
        protocol = raw.get("protocol")
        if not isinstance(protocol, dict):
            raise ApiSessionError(
                "房间生命周期响应结构无效",
                code="SESSION_RESPONSE_INVALID",
            )
        return protocol

    def _stage(self, raw: dict[str, object]) -> str:
        protocol = self._protocol(raw)
        lifecycle = protocol.get("lifecycle_state")
        room = raw["room"]
        assert isinstance(room, dict)
        exit_info = room.get("exit")
        if isinstance(exit_info, dict):
            reason = exit_info.get("reason", "")
            if isinstance(reason, str) and reason.startswith(DECLINE_REASON_PREFIX):
                return "declined"
        if room.get("status") == "exited":
            return "exited"
        if lifecycle == "paused":
            raise ApiSessionError(
                "房间已在其他接口暂停；v12 会话没有暂停/恢复映射",
                code="SESSION_PAUSED_UNSUPPORTED",
            )
        if lifecycle == "draft":
            return "initiative"
        if lifecycle in {"completed", "archived"}:
            return "manual"
        if lifecycle != "active":
            raise ApiSessionError(
                f"未知生命周期状态：{lifecycle}",
                code="SESSION_RESPONSE_INVALID",
            )
        initiative = self._initiative(raw)
        status = initiative.get("status")
        if status not in {"accepted", "declined"}:
            return "initiative"
        if status == "declined":
            return "declined"
        events = room.get("events")
        trajectories = room.get("trajectories")
        messages = room.get("messages")
        rules = room.get("rules")
        clarifications = room.get("clarifications")
        if not all(
            isinstance(value, list)
            for value in (
                events,
                trajectories,
                messages,
                rules,
                clarifications,
            )
        ):
            raise ApiSessionError(
                "房间快照缺少阶段所需字段",
                code="SESSION_RESPONSE_INVALID",
            )
        if not events:
            raise ApiSessionError(
                "房间没有已登记事件",
                code="SESSION_RESPONSE_INVALID",
            )
        first = events[0]
        if not isinstance(first, dict) or not isinstance(first.get("event_id"), str):
            raise ApiSessionError(
                "房间事件结构无效",
                code="SESSION_RESPONSE_INVALID",
            )
        first_id = first["event_id"]
        first_rounds = [
            item
            for item in trajectories
            if isinstance(item, dict) and item.get("event_id") == first_id
        ]
        if not first_rounds:
            return "ready_first"
        gaps = [
            item
            for item in clarifications
            if isinstance(item, dict)
            and item.get("event_id") == first_id
            and item.get("status") == "open"
        ]
        if gaps:
            return "clarify"
        if not any(
            isinstance(item, dict) and item.get("event_id") == first_id
            for item in messages
        ):
            return "ready_negotiation"
        if not rules:
            return "ready_rules"
        if any(
            not isinstance(item, dict) or item.get("status") != "confirmed"
            for item in rules
        ):
            return "rule_review"
        if not any(
            isinstance(item, dict)
            and item.get("event_id") == first_id
            and item.get("kind") == "reenactment"
            for item in trajectories
        ):
            return "ready_reenact"
        if len(events) < 2:
            return "manual"
        second = events[1]
        if not isinstance(second, dict) or not isinstance(second.get("event_id"), str):
            raise ApiSessionError(
                "房间后续事件结构无效",
                code="SESSION_RESPONSE_INVALID",
            )
        second_id = second["event_id"]
        if not any(
            isinstance(item, dict)
            and item.get("event_id") == second_id
            and item.get("kind") == "initial"
            for item in trajectories
        ):
            return "ready_second"
        if any(
            isinstance(item, dict)
            and item.get("event_id") == second_id
            and item.get("status") == "open"
            for item in clarifications
        ):
            return "clarify_second"
        return "manual"

    def _compat_view(self, actor: str, raw: dict[str, object]) -> dict[str, object]:
        room = raw.get("room")
        my_clarifications = raw.get("my_clarifications")
        my_candidates = raw.get("my_profile_candidates")
        if (
            not isinstance(room, dict)
            or not isinstance(my_clarifications, list)
            or not isinstance(my_candidates, list)
        ):
            raise ApiSessionError(
                "本人视图结构无效",
                code="SESSION_RESPONSE_INVALID",
            )
        stage_id = self._stage(raw)
        stage_label, stage_description = STAGES[stage_id]
        participants = room.get("participants")
        manual = room.get("manual")
        if not isinstance(participants, list) or not isinstance(manual, dict):
            raise ApiSessionError(
                "房间缺少参与者或说明书",
                code="SESSION_RESPONSE_INVALID",
            )
        manual_names = manual.get("participants")
        names = manual_names if isinstance(manual_names, list) else []
        roles = []
        for index, owner_id in enumerate(participants):
            if not isinstance(owner_id, str):
                continue
            display_name = (
                names[index]
                if index < len(names) and isinstance(names[index], str)
                else owner_id
            )
            roles.append(
                {
                    "id": owner_id,
                    "name": display_name,
                    "synthetic": True,
                }
            )
        initiative = dict(self._initiative(raw))
        protocol = self._protocol(raw)
        if stage_id == "initiative" and protocol.get("lifecycle_state") == "draft":
            votes = protocol.get("activation_votes")
            if isinstance(votes, list):
                initiative["votes"] = [
                    {
                        "actor": owner,
                        "decision": "accept",
                        "note": "已同意启动合成演练",
                        "at": protocol.get("updated_at", ""),
                    }
                    for owner in votes
                    if isinstance(owner, str)
                ]
        clarification_rows = room.get("clarifications")
        labels = {
            item.get("request_id"): item.get("label", "")
            for item in (clarification_rows if isinstance(clarification_rows, list) else [])
            if isinstance(item, dict)
        }
        own_clarifications = []
        for item in my_clarifications:
            if not isinstance(item, dict):
                continue
            own_clarifications.append(
                {
                    **item,
                    "owner_id": actor,
                    "label": labels.get(item.get("request_id"), item.get("topic", "")),
                }
            )
        candidates = [dict(item) for item in my_candidates if isinstance(item, dict)]
        rules = room.get("rules")
        clarifications = room.get("clarifications")
        profile_candidates = room.get("profile_candidates")
        trajectories = room.get("trajectories")
        if not all(
            isinstance(value, list)
            for value in (
                rules,
                clarifications,
                profile_candidates,
                trajectories,
            )
        ):
            raise ApiSessionError(
                "房间汇总结构无效",
                code="SESSION_RESPONSE_INVALID",
            )
        exited = room.get("status") == "exited"
        projected_status = "active" if stage_id == "declined" else (
            "exited" if exited else "active"
        )
        return {
            "schema": "relationship-fitting-room-v12-api-adapter-view",
            "source_schema": raw.get("schema"),
            "local_demo_only": True,
            "authentication": "self_asserted_actor_with_dpapi_capability",
            "actor": actor,
            "room_id": raw.get("room_id", self.room_id),
            "revision": raw.get("revision"),
            "roles": roles,
            "status": projected_status,
            "stage": {
                "id": stage_id,
                "label": stage_label,
                "description": stage_description,
            },
            "events": room.get("events", []),
            "initiative": initiative,
            "trajectories": trajectories,
            "messages": room.get("messages", []),
            "rules": rules,
            "comparisons": room.get("comparisons", []),
            "manual": manual,
            "exit": room.get("exit"),
            "audit": room.get("audit", []),
            "my_clarifications": own_clarifications,
            "my_candidates": candidates,
            "counts": {
                "open_clarifications_total": sum(
                    isinstance(item, dict) and item.get("status") == "open"
                    for item in clarifications
                ),
                "my_open_clarifications": sum(
                    isinstance(item, dict)
                    and item.get("status") == "open"
                    and item.get("owner_id") == actor
                    for item in clarifications
                ),
                "confirmed_rules": sum(
                    isinstance(item, dict) and item.get("status") == "confirmed"
                    for item in rules
                ),
                "rules_total": len(rules),
                "pending_candidates_total": sum(
                    isinstance(item, dict) and item.get("status") == "pending"
                    for item in profile_candidates
                ),
            },
            "core": {
                "respond_questions": 0,
                "negotiation_questions": 0,
                "rule_applications": sum(
                    len(item.get("applied_rules", []))
                    for item in trajectories
                    if isinstance(item, dict)
                    and isinstance(item.get("applied_rules"), list)
                ),
                "external_model_calls": room.get("external_model_calls", 0),
                "counter_note": "v10 不暴露个人核心调用计数，前两项不对应实际核心次数",
            },
        }

    def view(self, actor: str) -> dict[str, object]:
        with self._lock:
            actor = self._require_actor(actor)
            self._drain_pending()
            return self._compat_view(actor, self._raw_view(actor))

    def _bootstrap_initiative_if_needed(
        self,
        actor: str,
        raw: dict[str, object],
        note: str,
    ) -> None:
        protocol = self._protocol(raw)
        if protocol.get("lifecycle_state") != "active":
            return
        initiative = self._initiative(raw)
        if initiative.get("status") != "pending":
            return
        votes = initiative.get("votes")
        voted = {
            item.get("actor")
            for item in (votes if isinstance(votes, list) else [])
            if isinstance(item, dict)
        }
        initiative_id = initiative.get("initiative_id")
        if not isinstance(initiative_id, str):
            raise ApiSessionError(
                "房间提议缺少有效编号",
                code="SESSION_RESPONSE_INVALID",
            )
        for owner in ACTORS:
            if owner in voted:
                continue
            actor_note = note if owner == actor and note else "通过 v12 工作台同意参加合成演练"
            self._execute(
                owner,
                "initiative.decide",
                {
                    "initiative_id": initiative_id,
                    "decision": "accept",
                    "note": actor_note,
                },
            )

    def _fresh_room_id(self) -> str:
        self._reset_count += 1
        suffix = f"-r{self._reset_count}-{secrets.token_hex(3)}"
        prefix = self._base_room_id[: 128 - len(suffix)]
        return f"{prefix}{suffix}"

    def _reset(self, actor: str) -> dict[str, object]:
        if self._admin is None:
            raise ApiSessionError(
                "没有配置方客户端，不能创建新房间",
                code="SESSION_ADMIN_REQUIRED",
            )
        new_room = self._fresh_room_id()
        try:
            self._admin.provision(
                self._vault,
                room_id=new_room,
                fixture_key=self.fixture_key,
            )
        except (V10ClientError, V10TransportError, CredentialVaultError) as error:
            raise ApiSessionError(
                f"无法创建新房间：{error}",
                code="SESSION_RESET_FAILED",
            ) from None
        self.room_id = new_room
        self._pending = None
        self._revision = 0
        self._clients = self._connect_room(auto_provision=False)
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
        if not isinstance(action, str) or not action:
            raise ValueError("动作必须是非空文本")
        with self._lock:
            actor = self._require_actor(actor)
            self._drain_pending()
            if action == "reset":
                return self._reset(actor)
            raw = self._raw_view(actor)
            room = raw["room"]
            assert isinstance(room, dict)
            if room.get("status") == "exited":
                raise PermissionError("本次演练已结束；只能查看历史或创建新房间")

            if action == "decide_initiative":
                decision = actual_payload.get("decision")
                note = _text(actual_payload.get("note", ""), "备注", limit=500)
                if decision == "decline":
                    reason = (
                        f"{DECLINE_REASON_PREFIX}：{note}"
                        if note
                        else DECLINE_REASON_PREFIX
                    )
                    self._execute(actor, "exit.request", {"reason": reason})
                elif decision == "accept":
                    protocol = self._protocol(raw)
                    lifecycle = protocol.get("lifecycle_state")
                    if lifecycle == "draft":
                        votes = protocol.get("activation_votes")
                        if not isinstance(votes, list):
                            raise ApiSessionError(
                                "启动同意记录结构无效",
                                code="SESSION_RESPONSE_INVALID",
                            )
                        if actor not in votes:
                            self._execute(actor, "lifecycle.activate", {})
                            raw = self._raw_view(actor)
                    elif lifecycle != "active":
                        raise ApiSessionError(
                            "当前生命周期不能提交参加同意",
                            code="SESSION_STATE_UNSUPPORTED",
                        )
                    self._bootstrap_initiative_if_needed(actor, raw, note)
                else:
                    raise ValueError("参加决定无效")

            elif action == "run_event":
                event_id = _text(
                    actual_payload.get("event_id"),
                    "事件编号",
                    required=True,
                )
                self._execute(actor, "event.run", {"event_id": event_id})
            elif action == "answer_clarification":
                request_id = _text(
                    actual_payload.get("request_id"),
                    "请求编号",
                    required=True,
                )
                text = _text(
                    actual_payload.get("text"),
                    "回答",
                    required=True,
                    limit=1000,
                )
                self._execute(
                    actor,
                    "clarification.answer",
                    {
                        "request_id": request_id,
                        "text": text,
                        "use_in_simulation": _boolean(
                            actual_payload.get("use_in_simulation", False),
                            "允许本轮模拟使用",
                        ),
                        "propose_profile_update": _boolean(
                            actual_payload.get("propose_profile_update", False),
                            "形成画像候选",
                        ),
                    },
                )
            elif action == "keep_unknown":
                request_id = _text(
                    actual_payload.get("request_id"),
                    "请求编号",
                    required=True,
                )
                self._execute(
                    actor,
                    "clarification.keep_unknown",
                    {
                        "request_id": request_id,
                        "note": _text(
                            actual_payload.get("note", ""),
                            "备注",
                            limit=500,
                        ),
                    },
                )
            elif action == "run_negotiation":
                event_id = _text(
                    actual_payload.get("event_id"),
                    "事件编号",
                    required=True,
                )
                self._execute(
                    actor,
                    "negotiation.run",
                    {"event_id": event_id},
                )
            elif action == "propose_rules":
                events = room.get("events")
                if not isinstance(events, list) or not events or not isinstance(
                    events[0],
                    dict,
                ):
                    raise ApiSessionError(
                        "房间没有可拟写规则的事件",
                        code="SESSION_RESPONSE_INVALID",
                    )
                event_id = _text(
                    actual_payload.get("event_id", events[0].get("event_id")),
                    "事件编号",
                    required=True,
                )
                self._execute(
                    actor,
                    "rules.propose",
                    {"event_id": event_id},
                )
            elif action in {"approve_rule", "reject_rule"}:
                rule_id = _text(
                    actual_payload.get("rule_id"),
                    "规则编号",
                    required=True,
                )
                backend_action = (
                    "rule.approve" if action == "approve_rule" else "rule.reject"
                )
                self._execute(
                    actor,
                    backend_action,
                    {
                        "rule_id": rule_id,
                        "note": _text(
                            actual_payload.get("note", ""),
                            "备注",
                            limit=500,
                        ),
                    },
                )
            elif action == "edit_rule":
                self._execute(
                    actor,
                    "rule.edit",
                    {
                        "rule_id": _text(
                            actual_payload.get("rule_id"),
                            "规则编号",
                            required=True,
                        ),
                        "title": _text(
                            actual_payload.get("title"),
                            "标题",
                            required=True,
                            limit=120,
                        ),
                        "text": _text(
                            actual_payload.get("text"),
                            "规则正文",
                            required=True,
                            limit=1000,
                        ),
                        "rationale": _text(
                            actual_payload.get("rationale", ""),
                            "修改说明",
                            limit=500,
                        ),
                    },
                )
            elif action == "re_enact":
                self._execute(
                    actor,
                    "reenact",
                    {
                        "event_id": _text(
                            actual_payload.get("event_id"),
                            "事件编号",
                            required=True,
                        )
                    },
                )
            elif action == "review_candidate":
                decision = actual_payload.get("decision")
                if decision not in {"approve", "reject"}:
                    raise ValueError("候选审核决定无效")
                self._execute(
                    actor,
                    "profile_candidate.review",
                    {
                        "candidate_id": _text(
                            actual_payload.get("candidate_id"),
                            "候选编号",
                            required=True,
                        ),
                        "decision": decision,
                    },
                )
            elif action == "request_exit":
                self._execute(
                    actor,
                    "exit.request",
                    {
                        "reason": _text(
                            actual_payload.get("reason"),
                            "退出原因",
                            required=True,
                            limit=500,
                        )
                    },
                )
            else:
                raise ValueError("v12 适配器不支持该动作")
            return self._compat_view(actor, self._raw_view(actor))

    def close(self) -> None:
        # The v11 clients are stateless apart from the encrypted vault. Nothing
        # is revoked or deleted merely because the workbench process exits.
        return None


__all__ = [
    "ACTORS",
    "ApiRehearsalSession",
    "ApiSessionError",
    "DECLINE_REASON_PREFIX",
    "FIXTURE_KEY",
    "STAGES",
    "SessionRevisionConflict",
]
