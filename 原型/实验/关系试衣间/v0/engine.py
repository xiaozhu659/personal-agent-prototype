"""Offline state machine for two-person rule negotiation and replay."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import Protocol

from models import (
    AgentContext,
    AgentResponse,
    AppliedRule,
    ApprovalDecision,
    AuditEvent,
    CommunicationItem,
    ConfirmedRule,
    ExitRecord,
    HumanControl,
    Position,
    PositionState,
    RuleApproval,
    RuleDraft,
    RuleProposal,
    RuleStatus,
    RuleVersion,
    SharedEvent,
    SyntheticProfile,
    Trajectory,
)


class AgentPort(Protocol):
    owner_id: str

    def respond(self, context: AgentContext) -> AgentResponse:
        ...


class CoordinatorPort(Protocol):
    def propose(
        self,
        event: SharedEvent,
        items: tuple[CommunicationItem, ...],
    ) -> tuple[RuleProposal, ...]:
        ...


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class RelationshipRoom:
    """Explicit, inspectable negotiation flow; it never approves for a human."""

    def __init__(
        self,
        profiles: tuple[SyntheticProfile, SyntheticProfile],
        event: SharedEvent,
        agents: dict[str, AgentPort],
    ) -> None:
        if len({profile.owner_id for profile in profiles}) != 2:
            raise ValueError("需要两个不同的合成参与者")
        owners = tuple(profile.owner_id for profile in profiles)
        if set(owners) != set(event.participants):
            raise ValueError("事件参与者与画像所有人必须完全一致")
        if set(agents) != set(owners):
            raise ValueError("每位参与者必须且只能绑定一个 Agent")
        for owner_id, agent in agents.items():
            if agent.owner_id != owner_id or not getattr(agent, "offline_synthetic", False):
                raise ValueError("v0 只接受与本人编号一致的离线合成 Agent")

        self.profiles = {profile.owner_id: profile for profile in profiles}
        self.participants = owners
        self.event = event
        self.agents = dict(agents)
        self.trajectories: list[Trajectory] = []
        self.rules: dict[str, RuleDraft] = {}
        self.communication_items: tuple[CommunicationItem, ...] = ()
        self.audit: list[AuditEvent] = []
        self.exit_record: ExitRecord | None = None
        self._rule_sequence = 0
        self._trajectory_sequence = 0
        self._audit_sequence = 0
        self._owner_capabilities = {
            owner_id: object() for owner_id in self.participants
        }

    @property
    def exited(self) -> bool:
        return self.exit_record is not None

    @property
    def latest_trajectory(self) -> Trajectory:
        if not self.trajectories:
            raise ValueError("尚未开始演练")
        return self.trajectories[-1]

    def _record_audit(self, event_type: str, actor: str, detail: str) -> None:
        self._audit_sequence += 1
        self.audit.append(
            AuditEvent(
                sequence=self._audit_sequence,
                event_type=event_type,
                actor=actor,
                detail=detail,
                at=_now(),
            )
        )

    def _require_active(self) -> None:
        if self.exited:
            raise PermissionError("本次演练已退出，不能继续修改或重演")

    def human_control(self, owner_id: str) -> HumanControl:
        """Issue a control capability to the owner-facing UI, never to an agent."""
        try:
            capability = self._owner_capabilities[owner_id]
        except KeyError as exc:
            raise PermissionError("只有本次演练的参与者本人可以获得控制权") from exc
        return HumanControl(owner_id=owner_id, _capability=capability)

    def _require_owner(self, control: HumanControl) -> str:
        if not isinstance(control, HumanControl) or control.owner_id not in self.participants:
            raise PermissionError("只有参与关系演练的真人本人可以执行此操作")
        if control._capability is not self._owner_capabilities.get(control.owner_id):
            raise PermissionError("本人控制凭据与当前演练不匹配")
        return control.owner_id

    def _validate_response(self, response: AgentResponse, owner_id: str) -> None:
        if response.owner_id != owner_id or response.event_id != self.event.event_id:
            raise ValueError("Agent 回答与本次参与者或公开事件不匹配")
        profile = self.profiles[owner_id]
        for position in response.positions:
            unknown_refs = [ref for ref in position.evidence_refs if not profile.has_record(ref)]
            if unknown_refs:
                raise ValueError(f"{owner_id} 引用了不属于自己的画像记录")

    def _compare(self) -> tuple[CommunicationItem, ...]:
        first, second = self.trajectories[-1].responses
        first_by_topic = {item.topic: item for item in first.positions}
        second_by_topic = {item.topic: item for item in second.positions}
        topics = list(first_by_topic)
        topics.extend(topic for topic in second_by_topic if topic not in first_by_topic)
        items: list[CommunicationItem] = []

        for topic in topics:
            left = first_by_topic.get(topic)
            right = second_by_topic.get(topic)
            label = (left or right).label  # type: ignore[union-attr]
            first_view = left.statement if left else "本轮未作答"
            second_view = right.statement if right else "本轮未作答"
            if left is None or right is None:
                classification = "missing"
                needs_conversation = True
                prompt = f"请双方补齐并确认「{label}」，未回答不能视为同意。"
            elif left.state is PositionState.UNKNOWN and right.state is PositionState.UNKNOWN:
                classification = "shared_unknown"
                needs_conversation = True
                prompt = f"双方都未确认「{label}」；先澄清真实偏好，不能直接写成共识。"
            elif PositionState.UNKNOWN in (left.state, right.state):
                classification = "missing_information"
                needs_conversation = True
                prompt = f"「{label}」仍有一方未知；先追问，再由真人决定是否形成规则。"
            elif left.stance is right.stance and left.state is right.state:
                classification = "aligned"
                needs_conversation = False
                prompt = f"公开立场暂时一致；涉及本人偏好的措辞仍由本人核对。"
            else:
                classification = "disagreement"
                needs_conversation = True
                prompt = f"围绕「{label}」的公开立场仍有差异；请说明条件、例外和优先级。"
            items.append(
                CommunicationItem(
                    topic=topic,
                    label=label,
                    classification=classification,
                    first_view=first_view,
                    second_view=second_view,
                    needs_conversation=needs_conversation,
                    prompt_to_owners=prompt,
                )
            )
        return tuple(items)

    def _speak(self, kind: str) -> Trajectory:
        self._trajectory_sequence += 1
        round_number = self._trajectory_sequence
        applied = tuple(
            AppliedRule(rule.rule_id, rule.current.version, rule.current.title)
            for rule in sorted(self.rules.values(), key=lambda item: item.rule_id)
            if self.rule_status(rule) is RuleStatus.CONFIRMED
        )
        confirmed_versions = tuple(
            ConfirmedRule(
                rule_id=rule.rule_id,
                topic=rule.topic,
                version=rule.current.version,
                title=rule.current.title,
                text=rule.current.text,
            )
            for rule in sorted(self.rules.values(), key=lambda item: item.rule_id)
            if self.rule_status(rule) is RuleStatus.CONFIRMED
        )
        responses: list[AgentResponse] = []
        for owner_id in self.participants:
            context = AgentContext(
                owner_id=owner_id,
                profile=self.profiles[owner_id],
                event=self.event,
                confirmed_rules=confirmed_versions,
                round_kind=kind,
                round_number=round_number,
            )
            response = self.agents[owner_id].respond(context)
            self._validate_response(response, owner_id)
            self._validate_rule_refs(response, confirmed_versions)
            responses.append(response)
        trajectory = Trajectory(
            trajectory_id=f"trajectory-{round_number:03d}",
            round_number=round_number,
            kind=kind,
            event_id=self.event.event_id,
            responses=tuple(responses),
            items=(),
            applied_rules=applied,
            created_at=_now(),
        )
        self.trajectories.append(trajectory)
        items = self._compare()
        complete = replace(trajectory, items=items)
        self.trajectories[-1] = complete
        self.communication_items = items
        return complete

    def _validate_rule_refs(
        self,
        response: AgentResponse,
        confirmed_rules: tuple[ConfirmedRule, ...],
    ) -> None:
        expected = {
            f"{rule.rule_id}@v{rule.version}": rule.topic for rule in confirmed_rules
        }
        for position in response.positions:
            if position.state is not PositionState.CONFIRMED_RULE:
                if position.rule_refs:
                    raise ValueError("非规则化表达不能引用规则")
                continue
            for reference in position.rule_refs:
                if reference not in expected:
                    raise ValueError("Agent 引用了尚未经双方真人确认的规则")
                if expected[reference] != position.topic:
                    raise ValueError("Agent 把规则应用到了不相关的公开主题")

    def run_initial(self) -> Trajectory:
        self._require_active()
        if self.trajectories:
            raise ValueError("初始表达只运行一次；修改规则后应使用重演")
        trajectory = self._speak("initial")
        self._record_audit("initial_round", "orchestrator", "两位 Agent 分别基于自己的画像作答")
        return trajectory

    def propose_rule(self, proposal: RuleProposal, *, actor: str = "synthetic-coordinator") -> RuleDraft:
        self._require_active()
        if not self.trajectories:
            raise ValueError("需要先完成各自表达，再提出规则草案")
        if proposal.topic not in {item.topic for item in self.communication_items}:
            raise ValueError("规则草案必须对应一个已公开的待讨论主题")
        self._rule_sequence += 1
        rule_id = f"rule-{self._rule_sequence:03d}"
        draft = RuleDraft(
            rule_id=rule_id,
            topic=proposal.topic,
            versions=(
                RuleVersion(
                    version=1,
                    title=proposal.title,
                    text=proposal.text,
                    rationale=proposal.rationale,
                    created_by=actor,
                    created_at=_now(),
                ),
            ),
        )
        self.rules[rule_id] = draft
        self._record_audit("rule_proposed", actor, f"{rule_id} v1 等待双方真人确认")
        return draft

    def _get_rule(self, rule_id: str) -> RuleDraft:
        try:
            return self.rules[rule_id]
        except KeyError as exc:
            raise ValueError("规则不存在") from exc

    def _current_decision(self, rule: RuleDraft, actor: str) -> RuleApproval | None:
        version = rule.current.version
        for approval in reversed(rule.approvals):
            if approval.actor == actor and approval.version == version:
                return approval
        return None

    def rule_status(self, rule: RuleDraft | str) -> RuleStatus:
        if isinstance(rule, str):
            rule = self._get_rule(rule)
        current = tuple(
            self._current_decision(rule, actor)
            for actor in self.participants
            if self._current_decision(rule, actor) is not None
        )
        if any(item.decision is ApprovalDecision.REJECT for item in current):
            return RuleStatus.REJECTED
        approved = {
            item.actor
            for item in current
            if item.decision is ApprovalDecision.APPROVE
        }
        if approved == set(self.participants):
            return RuleStatus.CONFIRMED
        if approved:
            return RuleStatus.PARTIALLY_APPROVED
        return RuleStatus.PENDING

    def current_approvals(self, rule_id: str) -> tuple[RuleApproval, ...]:
        rule = self._get_rule(rule_id)
        return tuple(
            approval
            for actor in self.participants
            if (approval := self._current_decision(rule, actor)) is not None
        )

    def confirmed_rules(self) -> tuple[RuleDraft, ...]:
        return tuple(
            rule
            for rule in sorted(self.rules.values(), key=lambda item: item.rule_id)
            if self.rule_status(rule) is RuleStatus.CONFIRMED
        )

    def _decide(
        self,
        control: HumanControl,
        rule_id: str,
        decision: ApprovalDecision,
        note: str,
    ) -> RuleDraft:
        self._require_active()
        actor = self._require_owner(control)
        rule = self._get_rule(rule_id)
        existing = self._current_decision(rule, actor)
        if existing and existing.decision is decision:
            return rule
        approval = RuleApproval(
            actor=actor,
            version=rule.current.version,
            decision=decision,
            note=note.strip(),
            at=_now(),
        )
        updated = replace(rule, approvals=rule.approvals + (approval,))
        self.rules[rule_id] = updated
        status = self.rule_status(updated)
        self._record_audit(
            f"rule_{decision.value}",
            actor,
            f"{rule_id} v{rule.current.version} -> {status.value}",
        )
        return updated

    def approve_rule(self, control: HumanControl, rule_id: str, note: str = "") -> RuleDraft:
        return self._decide(control, rule_id, ApprovalDecision.APPROVE, note)

    def reject_rule(self, control: HumanControl, rule_id: str, note: str = "") -> RuleDraft:
        return self._decide(control, rule_id, ApprovalDecision.REJECT, note)

    def edit_rule(
        self,
        control: HumanControl,
        rule_id: str,
        title: str,
        text: str,
        rationale: str = "",
    ) -> RuleDraft:
        self._require_active()
        actor = self._require_owner(control)
        rule = self._get_rule(rule_id)
        version = replace(
            rule.current,
            version=rule.current.version + 1,
            title=title.strip(),
            text=text.strip(),
            rationale=rationale.strip() or "由本人在原草案上修改",
            created_by=actor,
            created_at=_now(),
        )
        updated = replace(rule, versions=rule.versions + (version,))
        self.rules[rule_id] = updated
        self._record_audit(
            "rule_edited",
            actor,
            f"{rule_id} 从 v{version.version - 1} 改为 v{version.version}，旧批准失效",
        )
        return updated

    def propose_from(self, coordinator: CoordinatorPort) -> tuple[RuleDraft, ...]:
        self._require_active()
        if not self.trajectories:
            raise ValueError("需要先完成各自表达")
        proposals = coordinator.propose(self.event, self.communication_items)
        return tuple(self.propose_rule(proposal) for proposal in proposals)

    def re_enact(self) -> Trajectory:
        self._require_active()
        if not self.trajectories:
            raise ValueError("尚未完成初始表达")
        if not self.confirmed_rules():
            raise PermissionError("只有双方真人都已确认的规则才能用于重演")
        trajectory = self._speak("reenactment")
        versions = ", ".join(
            f"{item.rule_id}@v{item.version}" for item in trajectory.applied_rules
        )
        self._record_audit("reenactment", "orchestrator", f"按已确认规则重演：{versions}")
        return trajectory

    def request_exit(self, control: HumanControl, reason: str) -> ExitRecord:
        self._require_active()
        actor = self._require_owner(control)
        if not reason.strip():
            raise ValueError("退出时请说明原因，便于留下清楚的记录")
        record = ExitRecord(actor=actor, reason=reason.strip(), at=_now())
        self.exit_record = record
        self._record_audit("session_exited", actor, record.reason)
        return record

    def snapshot(self) -> dict[str, object]:
        return {
            "schema": "relationship-fitting-room-v0",
            "synthetic_only": True,
            "external_model_calls": 0,
            "event": {
                "event_id": self.event.event_id,
                "title": self.event.title,
                "description": self.event.description,
                "participants": list(self.event.participants),
            },
            "participants": list(self.participants),
            "status": "exited" if self.exited else "active",
            "exit": (
                {
                    "actor": self.exit_record.actor,
                    "reason": self.exit_record.reason,
                    "at": self.exit_record.at,
                }
                if self.exit_record
                else None
            ),
            "trajectories": [
                {
                    "trajectory_id": item.trajectory_id,
                    "round_number": item.round_number,
                    "kind": item.kind,
                    "created_at": item.created_at,
                    "applied_rules": [
                        {
                            "rule_id": rule.rule_id,
                            "version": rule.version,
                            "title": rule.title,
                        }
                        for rule in item.applied_rules
                    ],
                    "responses": [
                        {
                            "owner_id": response.owner_id,
                            "positions": [
                                {
                                    "topic": position.topic,
                                    "label": position.label,
                                    "stance": position.stance.value,
                                    "statement": position.statement,
                                    "state": position.state.value,
                                    "evidence_refs": list(position.evidence_refs),
                                    "rule_refs": list(position.rule_refs),
                                    "follow_up": position.follow_up,
                                }
                                for position in response.positions
                            ],
                        }
                        for response in item.responses
                    ],
                    "items": [
                        {
                            "topic": item.topic,
                            "label": item.label,
                            "classification": item.classification,
                            "first_view": item.first_view,
                            "second_view": item.second_view,
                            "needs_conversation": item.needs_conversation,
                            "prompt_to_owners": item.prompt_to_owners,
                        }
                        for item in item.items
                    ],
                }
                for item in self.trajectories
            ],
            "rules": [
                {
                    "rule_id": rule.rule_id,
                    "topic": rule.topic,
                    "status": self.rule_status(rule).value,
                    "current_version": rule.current.version,
                    "versions": [
                        {
                            "version": version.version,
                            "title": version.title,
                            "text": version.text,
                            "rationale": version.rationale,
                            "created_by": version.created_by,
                            "created_at": version.created_at,
                        }
                        for version in rule.versions
                    ],
                    "approval_history": [
                        {
                            "actor": approval.actor,
                            "version": approval.version,
                            "decision": approval.decision.value,
                            "note": approval.note,
                            "at": approval.at,
                        }
                        for approval in rule.approvals
                    ],
                }
                for rule in sorted(self.rules.values(), key=lambda item: item.rule_id)
            ],
            "audit": [
                {
                    "sequence": event.sequence,
                    "event_type": event.event_type,
                    "actor": event.actor,
                    "detail": event.detail,
                    "at": event.at,
                }
                for event in self.audit
            ],
        }
