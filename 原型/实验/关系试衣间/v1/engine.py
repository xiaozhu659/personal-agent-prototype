"""Offline state machine for initiative, negotiation, clarification and replay."""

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
    CandidateStatus,
    ClarificationReply,
    ClarificationRequest,
    ClarificationStatus,
    CommunicationItem,
    ConfirmedRule,
    EpisodeSummary,
    ExitRecord,
    HumanControl,
    InitiativeDecision,
    InitiativeProposal,
    InitiativeStatus,
    InitiativeVote,
    MessageKind,
    OwnerClarification,
    PositionState,
    ProfileCandidate,
    PublicMessage,
    PublicMessageDraft,
    RuleApproval,
    RuleDraft,
    RuleProposal,
    RuleStatus,
    RuleVersion,
    SharedEvent,
    SimulationInitiative,
    SyntheticProfile,
    Trajectory,
    TrajectoryDelta,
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
        messages: tuple[PublicMessage, ...],
    ) -> tuple[RuleProposal, ...]:
        ...


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class RelationshipRoom:
    """A durable, inspectable synthetic rehearsal; it never acts for a human."""

    def __init__(
        self,
        profiles: tuple[SyntheticProfile, SyntheticProfile],
        agents: dict[str, AgentPort],
    ) -> None:
        if len({profile.owner_id for profile in profiles}) != 2:
            raise ValueError("需要两个不同的合成参与者")
        owners = tuple(profile.owner_id for profile in profiles)
        if set(agents) != set(owners):
            raise ValueError("每位参与者必须且只能绑定一个 Agent")
        for owner_id, agent in agents.items():
            if agent.owner_id != owner_id or not getattr(agent, "offline_synthetic", False):
                raise ValueError("v1 只接受与本人编号一致的离线合成 Agent")
        self.profiles = {profile.owner_id: profile for profile in profiles}
        self.participants = owners
        self.agents = dict(agents)
        self.events: dict[str, SharedEvent] = {}
        self.initiatives: list[SimulationInitiative] = []
        self.trajectories: list[Trajectory] = []
        self.messages: list[PublicMessage] = []
        self.clarifications: list[ClarificationRequest] = []
        self.profile_candidates: list[ProfileCandidate] = []
        self.rules: dict[str, RuleDraft] = {}
        self.audit: list[AuditEvent] = []
        self.exit_record: ExitRecord | None = None
        self._rule_sequence = 0
        self._trajectory_sequence = 0
        self._message_sequence = 0
        self._clarification_sequence = 0
        self._candidate_sequence = 0
        self._initiative_sequence = 0
        self._audit_sequence = 0
        self._owner_capabilities = {owner_id: object() for owner_id in self.participants}

    @property
    def exited(self) -> bool:
        return self.exit_record is not None

    @property
    def latest_initiative(self) -> SimulationInitiative:
        if not self.initiatives:
            raise ValueError("尚无演练提议")
        return self.initiatives[-1]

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
            raise PermissionError("本次演练已退出，不能继续修改、协商或重演")

    def human_control(self, owner_id: str) -> HumanControl:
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

    def register_event(self, event: SharedEvent) -> None:
        self._require_active()
        if set(event.participants) != set(self.participants):
            raise ValueError("公开事件的参与者与本次房间不一致")
        if event.event_id in self.events:
            raise ValueError("事件编号不能重复")
        self.events[event.event_id] = event
        self._record_audit("event_registered", "orchestrator", f"登记公开事件：{event.title}")

    def propose_initiative(self, proposal: InitiativeProposal) -> SimulationInitiative:
        """Record an invitation initiated by one participant's own agent."""
        self._require_active()
        if proposal.owner_id not in self.participants:
            raise PermissionError("只有本次演练中的 Agent 可以发起提议")
        if any(event_id not in self.events for event_id in proposal.event_ids):
            raise ValueError("主动提议包含尚未登记的公开事件")
        if len(set(proposal.event_ids)) != len(proposal.event_ids) or not proposal.event_ids:
            raise ValueError("主动提议的事件编号不能重复或为空")
        self._initiative_sequence += 1
        initiative = SimulationInitiative(
            initiative_id=f"initiative-{self._initiative_sequence:03d}",
            proposer_id=proposal.owner_id,
            title=proposal.title.strip(),
            reason=proposal.reason.strip(),
            event_ids=proposal.event_ids,
        )
        self.initiatives.append(initiative)
        self._record_audit(
            "simulation_initiated",
            proposal.owner_id,
            f"{initiative.initiative_id}：{initiative.title}，等待双方真人决定是否参加",
        )
        return initiative

    def initiative_status(self, initiative: SimulationInitiative | str) -> InitiativeStatus:
        if isinstance(initiative, str):
            initiative = next(
                (item for item in self.initiatives if item.initiative_id == initiative),
                None,
            )
            if initiative is None:
                raise ValueError("演练提议不存在")
        else:
            initiative = next(
                (
                    item
                    for item in self.initiatives
                    if item.initiative_id == initiative.initiative_id
                ),
                initiative,
            )
        latest = {vote.actor: vote for vote in initiative.votes}
        if any(vote.decision is InitiativeDecision.DECLINE for vote in latest.values()):
            return InitiativeStatus.DECLINED
        accepted = {
            actor
            for actor, vote in latest.items()
            if vote.decision is InitiativeDecision.ACCEPT
        }
        if accepted == set(self.participants):
            return InitiativeStatus.ACCEPTED
        if accepted:
            return InitiativeStatus.PARTIALLY_ACCEPTED
        return InitiativeStatus.PENDING

    def _get_initiative(self, initiative_id: str) -> SimulationInitiative:
        for initiative in self.initiatives:
            if initiative.initiative_id == initiative_id:
                return initiative
        raise ValueError("演练提议不存在")

    def decide_initiative(
        self,
        control: HumanControl,
        initiative_id: str,
        decision: InitiativeDecision,
        note: str = "",
    ) -> SimulationInitiative:
        self._require_active()
        actor = self._require_owner(control)
        initiative = self._get_initiative(initiative_id)
        existing = next((vote for vote in initiative.votes if vote.actor == actor), None)
        if existing and existing.decision is decision:
            return initiative
        vote = InitiativeVote(actor, decision, note.strip(), _now())
        updated = replace(initiative, votes=initiative.votes + (vote,))
        index = self.initiatives.index(initiative)
        self.initiatives[index] = updated
        self._record_audit(
            "initiative_vote",
            actor,
            f"{initiative_id}：{'参加' if decision is InitiativeDecision.ACCEPT else '不参加'}",
        )
        return updated

    def _authorized_initiative_for(self, event_id: str) -> SimulationInitiative:
        for initiative in reversed(self.initiatives):
            if (
                event_id in initiative.event_ids
                and self.initiative_status(initiative) is InitiativeStatus.ACCEPTED
            ):
                return initiative
        raise PermissionError("事件所属演练必须先得到双方真人同意")

    def run_event(self, event_id: str) -> Trajectory:
        self._require_active()
        if event_id not in self.events:
            raise ValueError("公开事件不存在")
        self._authorized_initiative_for(event_id)
        if any(item.event_id == event_id for item in self.trajectories):
            raise ValueError("每个公开事件的首轮只运行一次；之后使用重演")
        if any(
            item.status is ClarificationStatus.OPEN and item.event_id != event_id
            for item in self.clarifications
        ):
            raise PermissionError("上一事件仍有待本人澄清的缺口；先回答或明确保留未知")
        trajectory = self._speak(self.events[event_id], "initial")
        self._record_audit("initial_round", "orchestrator", f"双方分别表达：{event_id}")
        return trajectory

    def _event_summaries(self) -> tuple[EpisodeSummary, ...]:
        summaries: list[EpisodeSummary] = []
        for trajectory in self.trajectories:
            summaries.append(
                EpisodeSummary(
                    event_id=trajectory.event_id,
                    trajectory_id=trajectory.trajectory_id,
                    kind=trajectory.kind,
                    applied_rules=tuple(
                        f"{rule.rule_id}@v{rule.version}" for rule in trajectory.applied_rules
                    ),
                    open_topics=tuple(
                        item.topic for item in trajectory.items if item.needs_conversation
                    ),
                    aligned_topics=tuple(
                        item.topic for item in trajectory.items if not item.needs_conversation
                    ),
                )
            )
        return tuple(summaries)

    def _owner_clarifications(self, owner_id: str, event_id: str) -> tuple[OwnerClarification, ...]:
        return tuple(
            OwnerClarification(
                request_id=item.request_id,
                topic=item.topic,
                question=item.question,
                answer=item.reply.text,
            )
            for item in self.clarifications
            if item.owner_id == owner_id
            and item.event_id == event_id
            and item.status is ClarificationStatus.ANSWERED
            and item.reply is not None
            and item.reply.use_in_simulation
        )

    def _speak(self, event: SharedEvent, kind: str) -> Trajectory:
        self._trajectory_sequence += 1
        round_number = self._trajectory_sequence
        confirmed = self._confirmed_versions()
        applied = tuple(
            AppliedRule(rule.rule_id, rule.version, rule.title) for rule in confirmed
        )
        responses: list[AgentResponse] = []
        history = self._event_summaries()
        public_messages = tuple(
            message for message in self.messages if message.event_id == event.event_id
        )
        for owner_id in self.participants:
            context = AgentContext(
                owner_id=owner_id,
                profile=self.profiles[owner_id],
                event=event,
                confirmed_rules=confirmed,
                round_kind=kind,
                round_number=round_number,
                public_history=history,
                public_messages=public_messages,
                owner_clarifications=self._owner_clarifications(owner_id, event.event_id),
            )
            response = self.agents[owner_id].respond(context)
            self._validate_response(response, owner_id)
            self._validate_rule_refs(response, confirmed)
            responses.append(response)
        trajectory = Trajectory(
            trajectory_id=f"trajectory-{round_number:03d}",
            round_number=round_number,
            kind=kind,
            event_id=event.event_id,
            responses=tuple(responses),
            items=(),
            applied_rules=applied,
            created_at=_now(),
        )
        self.trajectories.append(trajectory)
        items = self._compare(trajectory)
        complete = replace(trajectory, items=items)
        self.trajectories[-1] = complete
        self._create_gap_requests(complete)
        return complete

    def _validate_response(self, response: AgentResponse, owner_id: str) -> None:
        event = self.events[response.event_id]
        if response.owner_id != owner_id or owner_id not in event.participants:
            raise ValueError("Agent 回答与本次参与者或公开事件不匹配")
        profile = self.profiles[owner_id]
        for position in response.positions:
            unknown_refs = [ref for ref in position.evidence_refs if not profile.has_record(ref)]
            if unknown_refs:
                raise ValueError(f"{owner_id} 引用了不属于自己的画像记录")

    def _confirmed_versions(self) -> tuple[ConfirmedRule, ...]:
        return tuple(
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

    def _validate_rule_refs(
        self,
        response: AgentResponse,
        confirmed_rules: tuple[ConfirmedRule, ...],
    ) -> None:
        expected = {f"{rule.rule_id}@v{rule.version}": rule.topic for rule in confirmed_rules}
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

    def _compare(self, trajectory: Trajectory) -> tuple[CommunicationItem, ...]:
        first, second = trajectory.responses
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
                classification, needed = "missing", True
                prompt = f"请双方补齐并确认「{label}」，未回答不能视为同意。"
            elif left.state is PositionState.UNKNOWN and right.state is PositionState.UNKNOWN:
                classification, needed = "shared_unknown", True
                prompt = f"双方都未确认「{label}」；先澄清真实偏好，不能直接写成共识。"
            elif PositionState.UNKNOWN in (left.state, right.state):
                classification, needed = "missing_information", True
                prompt = f"「{label}」仍有一方未知；先追问，再由真人决定是否形成规则。"
            elif left.stance is right.stance and left.state is right.state:
                classification, needed = "aligned", False
                prompt = "公开立场暂时一致；涉及本人偏好的措辞仍由本人核对。"
            else:
                classification, needed = "disagreement", True
                prompt = f"围绕「{label}」的公开立场仍有差异；请说明条件、例外和优先级。"
            items.append(
                CommunicationItem(
                    topic,
                    label,
                    classification,
                    first_view,
                    second_view,
                    needed,
                    prompt,
                )
            )
        return tuple(items)

    def _create_gap_requests(self, trajectory: Trajectory) -> None:
        existing = {
            (item.event_id, item.owner_id, item.topic) for item in self.clarifications
        }
        for response in trajectory.responses:
            for position in response.positions:
                key = (trajectory.event_id, response.owner_id, position.topic)
                if (
                    position.state is not PositionState.UNKNOWN
                    or not position.follow_up
                    or key in existing
                ):
                    continue
                self._clarification_sequence += 1
                request = ClarificationRequest(
                    request_id=f"clarification-{self._clarification_sequence:03d}",
                    owner_id=response.owner_id,
                    event_id=trajectory.event_id,
                    trajectory_id=trajectory.trajectory_id,
                    topic=position.topic,
                    label=position.label,
                    question=position.follow_up,
                )
                self.clarifications.append(request)
                existing.add(key)
                self._record_audit(
                    "gap_paused",
                    response.owner_id,
                    f"{request.request_id}：就「{position.label}」等待本人回答或保留未知",
                )

    def _get_clarification(self, request_id: str) -> tuple[int, ClarificationRequest]:
        for index, item in enumerate(self.clarifications):
            if item.request_id == request_id:
                return index, item
        raise ValueError("澄清请求不存在")

    def answer_clarification(
        self,
        control: HumanControl,
        request_id: str,
        answer: str,
        *,
        use_in_simulation: bool = True,
        propose_profile_update: bool = False,
    ) -> ClarificationRequest:
        self._require_active()
        actor = self._require_owner(control)
        index, request = self._get_clarification(request_id)
        if request.owner_id != actor:
            raise PermissionError("只有被追问的本人可以回答")
        if request.status is not ClarificationStatus.OPEN:
            raise ValueError("这条澄清已经处理")
        if not answer.strip():
            raise ValueError("回答不能为空；如果不想补充，应明确保留未知")
        reply = ClarificationReply(
            answer.strip(),
            use_in_simulation,
            propose_profile_update,
            _now(),
        )
        updated = replace(request, status=ClarificationStatus.ANSWERED, reply=reply)
        self.clarifications[index] = updated
        self._record_audit(
            "gap_answered",
            actor,
            (
                f"{request_id} 已由本人回答；"
                + ("仅在本机记录，不交给 Agent。" if not use_in_simulation else "允许自己的 Agent 在本轮模拟中使用。")
            ),
        )
        if propose_profile_update:
            self._candidate_sequence += 1
            candidate = ProfileCandidate(
                candidate_id=f"candidate-{self._candidate_sequence:03d}",
                owner_id=actor,
                source_request_id=request_id,
                text=answer.strip(),
                status=CandidateStatus.PENDING,
                created_at=_now(),
            )
            self.profile_candidates.append(candidate)
            self._record_audit(
                "profile_candidate_created",
                actor,
                f"{candidate.candidate_id} 等待本人审核；不会自动写入画像",
            )
        return updated

    def keep_unknown(
        self,
        control: HumanControl,
        request_id: str,
        note: str = "",
    ) -> ClarificationRequest:
        self._require_active()
        actor = self._require_owner(control)
        index, request = self._get_clarification(request_id)
        if request.owner_id != actor:
            raise PermissionError("只有被追问的本人可以处理")
        if request.status is not ClarificationStatus.OPEN:
            raise ValueError("这条澄清已经处理")
        updated = replace(request, status=ClarificationStatus.KEPT_UNKNOWN)
        self.clarifications[index] = updated
        self._record_audit(
            "gap_kept_unknown",
            actor,
            f"{request_id} 保留未知" + (f"：{note.strip()}" if note.strip() else ""),
        )
        return updated

    def list_profile_candidates(self, control: HumanControl) -> tuple[ProfileCandidate, ...]:
        actor = self._require_owner(control)
        return tuple(item for item in self.profile_candidates if item.owner_id == actor)

    def review_profile_candidate(
        self,
        control: HumanControl,
        candidate_id: str,
        decision: CandidateStatus,
    ) -> ProfileCandidate:
        self._require_active()
        actor = self._require_owner(control)
        if decision not in (
            CandidateStatus.APPROVED_FOR_PROFILE_WORKFLOW,
            CandidateStatus.REJECTED,
        ):
            raise ValueError("只能批准进入正式画像流程或驳回候选")
        for index, candidate in enumerate(self.profile_candidates):
            if candidate.candidate_id != candidate_id:
                continue
            if candidate.owner_id != actor:
                raise PermissionError("只有候选人所属本人可以审核")
            if candidate.status is not CandidateStatus.PENDING:
                return candidate
            updated = replace(
                candidate,
                status=decision,
                reviewed_by=actor,
                reviewed_at=_now(),
                applied_to_profile=False,
            )
            self.profile_candidates[index] = updated
            self._record_audit(
                "profile_candidate_reviewed",
                actor,
                f"{candidate_id} -> {decision.value}；仍需正式画像流程，本次不自动应用",
            )
            return updated
        raise ValueError("画像候选不存在")

    def _event_has_open_gaps(self, event_id: str) -> bool:
        return any(
            item.event_id == event_id and item.status is ClarificationStatus.OPEN
            for item in self.clarifications
        )

    def run_negotiation(self, event_id: str) -> tuple[PublicMessage, ...]:
        """Give each agent one public turn, in participant order, for one event."""
        self._require_active()
        self._authorized_initiative_for(event_id)
        if not any(item.event_id == event_id for item in self.trajectories):
            raise ValueError("先让双方分别表达，再进行协商")
        if self._event_has_open_gaps(event_id):
            raise PermissionError("仍有待本人处理的未知项；先回答或明确保留未知")
        trajectory = next(
            item for item in reversed(self.trajectories) if item.event_id == event_id
        )
        allowed_topics = {item.topic for item in trajectory.items}
        created: list[PublicMessage] = []
        for owner_id in self.participants:
            agent = self.agents[owner_id]
            negotiate = getattr(agent, "negotiate", None)
            if not callable(negotiate):
                continue
            context = AgentContext(
                owner_id=owner_id,
                profile=self.profiles[owner_id],
                event=self.events[event_id],
                confirmed_rules=self._confirmed_versions(),
                round_kind="negotiation",
                round_number=trajectory.round_number,
                public_history=self._event_summaries(),
                public_messages=tuple(
                    item for item in self.messages if item.event_id == event_id
                ),
                owner_clarifications=self._owner_clarifications(owner_id, event_id),
            )
            drafts = negotiate(context)
            if not isinstance(drafts, tuple):
                raise ValueError("Agent 协商回合必须返回消息元组")
            for draft in drafts:
                if not isinstance(draft, PublicMessageDraft):
                    raise ValueError("Agent 只能提交公开消息草稿")
                if draft.topic not in allowed_topics:
                    raise ValueError("公开消息必须对应已经公开的主题")
                if draft.reply_to and not any(
                    item.message_id == draft.reply_to and item.event_id == event_id
                    for item in self.messages
                ):
                    raise ValueError("回复只能引用当前事件中已经公开的消息")
                self._message_sequence += 1
                message = PublicMessage(
                    message_id=f"message-{self._message_sequence:03d}",
                    turn=self._message_sequence,
                    event_id=event_id,
                    sender_id=owner_id,
                    kind=draft.kind,
                    topic=draft.topic,
                    text=draft.text.strip(),
                    reply_to=draft.reply_to,
                    created_at=_now(),
                )
                self.messages.append(message)
                created.append(message)
        if not created:
            raise ValueError("当前没有 Agent 实现公开协商回合")
        self._record_audit(
            "public_negotiation",
            "agents",
            f"{event_id} 新增 {len(created)} 条公开消息；"
            "只含公开表达及本人明确允许用于模拟的补充",
        )
        return tuple(created)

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
            approval
            for actor in self.participants
            if (approval := self._current_decision(rule, actor)) is not None
        )
        if any(item.decision is ApprovalDecision.REJECT for item in current):
            return RuleStatus.REJECTED
        approved = {
            item.actor for item in current if item.decision is ApprovalDecision.APPROVE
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

    def propose_rule(
        self,
        proposal: RuleProposal,
        *,
        actor: str = "synthetic-coordinator",
    ) -> RuleDraft:
        self._require_active()
        if not self.trajectories:
            raise ValueError("需要先完成各自表达，再提出规则草案")
        available = {item.topic for item in self.latest_trajectory.items}
        if proposal.topic not in available:
            raise ValueError("规则草案必须对应最近一轮已公开的待讨论主题")
        self._rule_sequence += 1
        rule_id = f"rule-{self._rule_sequence:03d}"
        draft = RuleDraft(
            rule_id=rule_id,
            topic=proposal.topic,
            versions=(
                RuleVersion(
                    1,
                    proposal.title,
                    proposal.text,
                    proposal.rationale,
                    actor,
                    _now(),
                ),
            ),
        )
        self.rules[rule_id] = draft
        self._record_audit("rule_proposed", actor, f"{rule_id} v1 等待双方真人确认")
        return draft

    def propose_from(self, coordinator: CoordinatorPort) -> tuple[RuleDraft, ...]:
        self._require_active()
        if not self.trajectories:
            raise ValueError("需要先完成各自表达")
        trajectory = self.latest_trajectory
        messages = tuple(item for item in self.messages if item.event_id == trajectory.event_id)
        proposals = coordinator.propose(
            self.events[trajectory.event_id], trajectory.items, messages
        )
        return tuple(self.propose_rule(proposal) for proposal in proposals)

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
        approval = RuleApproval(actor, rule.current.version, decision, note.strip(), _now())
        updated = replace(rule, approvals=rule.approvals + (approval,))
        self.rules[rule_id] = updated
        self._record_audit(
            f"rule_{decision.value}",
            actor,
            f"{rule_id} v{rule.current.version} -> {self.rule_status(updated).value}",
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

    def re_enact(self, event_id: str) -> Trajectory:
        self._require_active()
        self._authorized_initiative_for(event_id)
        if not self.confirmed_rules():
            raise PermissionError("只有双方真人都已确认的规则才能用于重演")
        trajectory = self._speak(self.events[event_id], "reenactment")
        versions = ", ".join(
            f"{item.rule_id}@v{item.version}" for item in trajectory.applied_rules
        )
        self._record_audit("reenactment", "orchestrator", f"{event_id} 按确认规则重演：{versions}")
        return trajectory

    def compare_trajectories(
        self,
        before_id: str | None = None,
        after_id: str | None = None,
    ) -> TrajectoryDelta:
        if not self.trajectories:
            raise ValueError("尚未开始演练")
        if before_id is None and after_id is None:
            for event in reversed(self.events.values()):
                rounds = [item for item in self.trajectories if item.event_id == event.event_id]
                if len(rounds) >= 2:
                    before, after = rounds[-2:]
                    break
            else:
                raise ValueError("至少需要同一事件的两轮才能比较")
        else:
            lookup = {item.trajectory_id: item for item in self.trajectories}
            if before_id not in lookup or after_id not in lookup:
                raise ValueError("要比较的轨迹不存在")
            before, after = lookup[before_id], lookup[after_id]
        before_open = {item.topic for item in before.items if item.needs_conversation}
        after_open = {item.topic for item in after.items if item.needs_conversation}
        before_aligned = {item.topic for item in before.items if not item.needs_conversation}
        after_aligned = {item.topic for item in after.items if not item.needs_conversation}
        return TrajectoryDelta(
            before.trajectory_id,
            after.trajectory_id,
            len(before_open),
            len(after_open),
            len(before_aligned),
            len(after_aligned),
            tuple(sorted(after_open)),
            tuple(sorted(before_open & after_aligned)),
        )

    def relationship_manual(self) -> dict[str, object]:
        """Export the current human-approved relationship agreement and open work."""
        confirmed = []
        for rule in self.confirmed_rules():
            current = rule.current
            confirmed.append(
                {
                    "rule_id": rule.rule_id,
                    "topic": rule.topic,
                    "version": current.version,
                    "title": current.title,
                    "text": current.text,
                    "status": "simulation_only",
                }
            )
        pending_rules = [
            {
                "rule_id": rule.rule_id,
                "topic": rule.topic,
                "version": rule.current.version,
                "title": rule.current.title,
                "status": self.rule_status(rule).value,
            }
            for rule in sorted(self.rules.values(), key=lambda item: item.rule_id)
            if self.rule_status(rule) is not RuleStatus.CONFIRMED
        ]
        open_topics = (
            [
                {"topic": item.topic, "label": item.label, "prompt": item.prompt_to_owners}
                for item in self.latest_trajectory.items
                if item.needs_conversation
            ]
            if self.trajectories
            else []
        )
        return {
            "manual_schema": "relationship-manual-v1",
            "simulation_only": True,
            "participants": [
                self.profiles[owner].display_name for owner in self.participants
            ],
            "confirmed_rules": confirmed,
            "pending_rules": pending_rules,
            "open_topics": open_topics,
            "pending_clarifications": sum(
                item.status is ClarificationStatus.OPEN for item in self.clarifications
            ),
            "pending_profile_candidates": sum(
                item.status is CandidateStatus.PENDING for item in self.profile_candidates
            ),
            "reality_handoff": [
                "以上规则仅是双方真人确认过的模拟安排，不自动成为现实承诺。",
                "是否把任何条款带入现实沟通、何时开始以及如何退出，由两位真人另行决定。",
                "Agent 不发送消息、不代替本人答应，也不替本人建立现实关系。",
            ],
            "exit": "任意一方均可说明原因退出；退出后停止继续演练，但保留历史。",
        }

    def request_exit(self, control: HumanControl, reason: str) -> ExitRecord:
        self._require_active()
        actor = self._require_owner(control)
        if not reason.strip():
            raise ValueError("退出时请说明原因，便于留下清楚的记录")
        record = ExitRecord(actor, reason.strip(), _now())
        self.exit_record = record
        self._record_audit("session_exited", actor, record.reason)
        return record

    def snapshot(self) -> dict[str, object]:
        """Return an audit-safe snapshot: private replies and candidate text are omitted."""
        comparisons: list[dict[str, object]] = []
        for index in range(1, len(self.trajectories)):
            before, after = self.trajectories[index - 1 : index + 1]
            if before.event_id != after.event_id:
                continue
            delta = self.compare_trajectories(before.trajectory_id, after.trajectory_id)
            comparisons.append(
                {
                    "before_id": delta.before_id,
                    "after_id": delta.after_id,
                    "open_before": delta.open_before,
                    "open_after": delta.open_after,
                    "aligned_before": delta.aligned_before,
                    "aligned_after": delta.aligned_after,
                    "remaining_open_topics": list(delta.remaining_open_topics),
                    "newly_aligned_topics": list(delta.newly_aligned_topics),
                }
            )
        return {
            "schema": "relationship-fitting-room-v1",
            "synthetic_only": True,
            "external_model_calls": 0,
            "participants": list(self.participants),
            "status": "exited" if self.exited else "active",
            "events": [
                {
                    "event_id": event.event_id,
                    "title": event.title,
                    "description": event.description,
                    "participants": list(event.participants),
                }
                for event in self.events.values()
            ],
            "initiatives": [
                {
                    "initiative_id": item.initiative_id,
                    "proposer_id": item.proposer_id,
                    "title": item.title,
                    "reason": item.reason,
                    "event_ids": list(item.event_ids),
                    "status": self.initiative_status(item).value,
                    "votes": [
                        {
                            "actor": vote.actor,
                            "decision": vote.decision.value,
                            "note": vote.note,
                            "at": vote.at,
                        }
                        for vote in item.votes
                    ],
                }
                for item in self.initiatives
            ],
            "clarifications": [
                {
                    "request_id": item.request_id,
                    "owner_id": item.owner_id,
                    "event_id": item.event_id,
                    "topic": item.topic,
                    "label": item.label,
                    "question": item.question,
                    "status": item.status.value,
                    "answer_received": item.reply is not None,
                    "use_in_simulation": bool(item.reply and item.reply.use_in_simulation),
                    "profile_update_requested": bool(
                        item.reply and item.reply.propose_profile_update
                    ),
                }
                for item in self.clarifications
            ],
            "profile_candidates": [
                {
                    "candidate_id": item.candidate_id,
                    "owner_id": item.owner_id,
                    "source_request_id": item.source_request_id,
                    "status": item.status.value,
                    "applied_to_profile": item.applied_to_profile,
                }
                for item in self.profile_candidates
            ],
            "messages": [
                {
                    "message_id": item.message_id,
                    "turn": item.turn,
                    "event_id": item.event_id,
                    "sender_id": item.sender_id,
                    "kind": item.kind.value,
                    "topic": item.topic,
                    "text": item.text,
                    "reply_to": item.reply_to,
                    "created_at": item.created_at,
                }
                for item in self.messages
            ],
            "trajectories": [
                {
                    "trajectory_id": item.trajectory_id,
                    "round_number": item.round_number,
                    "kind": item.kind,
                    "event_id": item.event_id,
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
                            "topic": entry.topic,
                            "label": entry.label,
                            "classification": entry.classification,
                            "first_view": entry.first_view,
                            "second_view": entry.second_view,
                            "needs_conversation": entry.needs_conversation,
                            "prompt_to_owners": entry.prompt_to_owners,
                        }
                        for entry in item.items
                    ],
                }
                for item in self.trajectories
            ],
            "comparisons": comparisons,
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
            "manual": self.relationship_manual(),
            "exit": (
                {
                    "actor": self.exit_record.actor,
                    "reason": self.exit_record.reason,
                    "at": self.exit_record.at,
                }
                if self.exit_record
                else None
            ),
            "audit": [
                {
                    "sequence": item.sequence,
                    "event_type": item.event_type,
                    "actor": item.actor,
                    "detail": item.detail,
                    "at": item.at,
                }
                for item in self.audit
            ],
        }
