"""v61 real-capable multi-day loop with a host negotiation progress guard.

The decision cap belongs to the whole case, not to one negotiation. Each event
therefore receives only the decisions still available to the case. Reaching the
cap ends the synthetic period with an explicit host record instead of raising
out of the life engine and discarding the already completed timeline.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field, replace
import heapq
import itertools
from pathlib import Path
import sys
from typing import Any, Protocol


HERE = Path(__file__).resolve().parent
V33_ROOT = HERE.parent / "v33"
V34_ROOT = HERE.parent / "v34"
for _path in (str(HERE), str(V33_ROOT), str(V34_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from contracts import (  # noqa: E402
    ActorState,
    DecisionLimits,
    DecisionProviderSnapshot,
    PrivateFact,
    canonical_sha256,
)
from v61.progress_engine import run_negotiation  # noqa: E402
from life_contracts import (  # noqa: E402
    Arrangement,
    SCHEMA,
    SimulationRunResult,
    TimelineEntry,
)
from offline_provider import OfflineDecisionProvider  # noqa: E402


END_OF_DAY_MINUTE = 23 * 60 + 59


class LifeEngineError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class LifeDecisionProvider(Protocol):
    provider_id: str
    model_id: str

    def snapshot(self) -> DecisionProviderSnapshot:
        ...

    def decide(self, context: Any) -> Any:
        ...


@dataclass(frozen=True)
class SimulationEvent:
    event_id: str
    day: int
    minute: int
    title: str
    scenario: Any
    states: dict[str, ActorState]


@dataclass(frozen=True)
class SimulationCase:
    case_id: str
    title: str
    planned_days: int
    participant_order: tuple[str, str]
    events: tuple[SimulationEvent, ...]


@dataclass
class PrivateMemory:
    memory_id: str
    actor_id: str
    day: int
    minute: int
    kind: str
    source_event_id: str | None
    source_id: str
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "memory_id": self.memory_id,
            "actor_id": self.actor_id,
            "day": self.day,
            "minute": self.minute,
            "kind": self.kind,
            "source_event_id": self.source_event_id,
            "source_id": self.source_id,
            "text": self.text,
        }


@dataclass
class LifeSimulationOutcome:
    result: SimulationRunResult
    private_memories: dict[str, list[dict[str, Any]]]

    def to_public_dict(self) -> dict[str, Any]:
        return self.result.to_dict()


@dataclass(order=True)
class _Task:
    day: int
    minute: int
    priority: int
    ordinal: int
    kind: str = field(compare=False)
    payload: Any = field(compare=False)


def _hhmm(minute: int) -> str:
    hour, remaining = divmod(minute, 60)
    return f"{hour:02d}:{remaining:02d}"


def _time_label(day: int, minute: int) -> str:
    return f"第{day}天 {_hhmm(minute)}"


def _validate_case(case: SimulationCase) -> None:
    if not isinstance(case.planned_days, int) or not 1 <= case.planned_days <= 30:
        raise LifeEngineError("PLANNED_DAYS_INVALID", "模拟天数必须在一至三十天之间")
    if case.planned_days <= 0:
        raise LifeEngineError("PLANNED_DAYS_INVALID", "模拟天数无效")
    if (
        len(case.participant_order) != 2
        or len(set(case.participant_order)) != 2
    ):
        raise LifeEngineError("PARTICIPANTS_INVALID", "本版需要两位不同参与者")
    if not case.case_id or not case.title:
        raise LifeEngineError("CASE_IDENTITY_INVALID", "案例编号或标题为空")
    event_ids: set[str] = set()
    for event in case.events:
        if event.event_id in event_ids:
            raise LifeEngineError("EVENT_ID_DUPLICATE", "模拟事件编号重复")
        event_ids.add(event.event_id)
        if not 1 <= event.day <= case.planned_days:
            raise LifeEngineError("EVENT_DAY_INVALID", "事件日期不在计划模拟期内")
        if not 0 <= event.minute <= END_OF_DAY_MINUTE:
            raise LifeEngineError("EVENT_TIME_INVALID", "事件时间无效")
        if event.scenario.scenario_id != event.event_id:
            raise LifeEngineError("EVENT_SCENARIO_MISMATCH", "事件编号与场景不一致")
        if tuple(event.scenario.participant_order) != case.participant_order:
            raise LifeEngineError("EVENT_PARTICIPANTS_INVALID", "事件参与者与案例不一致")
        if set(event.states) != set(case.participant_order):
            raise LifeEngineError("EVENT_STATE_INVALID", "事件缺少独立行动者状态")
        if not (
            0
            <= event.scenario.start_window_minute
            < event.scenario.end_window_minute
            <= END_OF_DAY_MINUTE
        ):
            raise LifeEngineError("EVENT_WINDOW_INVALID", "事件公开时间窗无效")
        if event.minute > event.scenario.start_window_minute:
            raise LifeEngineError(
                "EVENT_AFTER_WINDOW_START",
                "事件必须发生在公开条款时间窗开始之前",
            )
        for actor_id in case.participant_order:
            state = event.states[actor_id]
            if state.actor_id != actor_id or not state.facts:
                raise LifeEngineError(
                    "EVENT_STATE_INVALID",
                    "行动者状态与事件身份不一致",
                )


class _TimelineWriter:
    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []
        self._last_time = (-1, -1)

    def add(
        self,
        *,
        day: int,
        minute: int,
        kind: str,
        actor_id: str | None,
        actor_name: str,
        title: str,
        text: str,
        provenance: str,
        event_id: str | None = None,
        negotiation_id: str | None = None,
        decision_id: str | None = None,
        action: str | None = None,
        rule_id: str | None = None,
        labels: list[str] | None = None,
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        current = (day, minute)
        if current < self._last_time:
            raise LifeEngineError("SIMULATION_CLOCK_REVERSED", "模拟时钟发生倒退")
        self._last_time = current
        sequence = len(self.entries) + 1
        entry = TimelineEntry(
            entry_id=f"life-entry-{sequence:04d}",
            sequence=sequence,
            day=day,
            minute=minute,
            time_label=_time_label(day, minute),
            kind=kind,
            actor_id=actor_id,
            actor_name=actor_name,
            title=title,
            text=text,
            provenance=provenance,
            event_id=event_id,
            negotiation_id=negotiation_id,
            decision_id=decision_id,
            action=action,
            rule_id=rule_id,
            labels=list(labels or []),
            detail=deepcopy(detail or {}),
        ).to_dict()
        self.entries.append(entry)
        return entry


def _memory_fact(event: SimulationEvent, actor_id: str, memory_id: str, text: str) -> PrivateFact:
    return PrivateFact(
        fact_id=memory_id,
        topic=event.scenario.topic,
        text=text,
        epistemic_status="confirmed",
    )


def _state_with_private_memory(
    *,
    event: SimulationEvent,
    actor_id: str,
    memories: list[dict[str, Any]],
) -> ActorState:
    base = event.states[actor_id]
    facts = tuple(base.facts) + tuple(
        _memory_fact(
            event,
            actor_id,
            item["memory_id"],
            item["text"],
        )
        for item in memories
    )
    return replace(base, facts=facts)


def _arrangement_covers_event(
    arrangement: Arrangement,
    event: SimulationEvent,
) -> bool:
    if arrangement.status not in {
        "applied_in_simulation",
        "observed_in_simulation",
    }:
        return False
    if arrangement.source_day >= event.day:
        return False
    terms = arrangement.terms
    if (
        terms.get("scope") != "simulation_only"
        or terms.get("resource") != event.scenario.resource
    ):
        return False
    requested = set(event.scenario.requested_effects)
    arranged = set(terms.get("effects") or [])
    if not requested or not requested.issubset(arranged):
        return False
    return (
        terms["start_minute"] < event.scenario.end_window_minute
        and event.scenario.start_window_minute < terms["end_minute"]
    )


def run_bounded_life_simulation(
    case: SimulationCase,
    *,
    provider: LifeDecisionProvider | None = None,
    max_decisions: int = 8,
) -> LifeSimulationOutcome:
    _validate_case(case)
    if type(max_decisions) is not int or not 1 <= max_decisions <= 24:
        raise LifeEngineError(
            "CASE_DECISION_CAP_INVALID",
            "整案决定上限必须是 1 至 24 的整数",
        )
    provider = provider or OfflineDecisionProvider()
    provider_before = provider.snapshot()
    if provider_before.external_model_calls != 0:
        raise LifeEngineError(
            "EXTERNAL_MODEL_CALL_NOT_AUTHORIZED",
            "v61 生活循环只接受宿主影子计数为零的受控提供器",
        )

    timeline = _TimelineWriter()
    tasks: list[_Task] = []
    task_counter = itertools.count()

    def push(
        day: int,
        minute: int,
        priority: int,
        kind: str,
        payload: Any = None,
    ) -> None:
        heapq.heappush(
            tasks,
            _Task(
                day,
                minute,
                priority,
                next(task_counter),
                kind,
                payload,
            ),
        )

    for event in case.events:
        push(event.day, event.minute, 10, "event", event)
    push(case.planned_days, END_OF_DAY_MINUTE, 90, "closing", None)

    arrangements: list[Arrangement] = []
    negotiation_reports: list[dict[str, Any]] = []
    open_items: list[dict[str, Any]] = []
    pending_human: list[dict[str, Any]] = []
    private_memories: dict[str, list[dict[str, Any]]] = {
        actor_id: [] for actor_id in case.participant_order
    }
    actor_status = {
        actor_id: "active" for actor_id in case.participant_order
    }
    days_started = 0
    completed_planned_period = False
    stopped_by_explicit_exit = False
    stopped_at_entry_id: str | None = None
    events_seen = 0
    events_negotiated = 0
    events_resolved_by_arrangement = 0
    arrangements_observed = 0
    used_decisions = 0
    budget_stopped = False
    no_progress_stops = 0

    display_name = {
        actor_id: case.events[0].states[actor_id].display_name
        if case.events
        else actor_id
        for actor_id in case.participant_order
    }
    if case.events:
        display_name = {
            actor_id: case.events[0].states[actor_id].display_name
            for actor_id in case.participant_order
        }

    def add_memory(
        actor_id: str,
        *,
        day: int,
        minute: int,
        kind: str,
        event_id: str | None,
        source_id: str,
        body: str,
    ) -> None:
        number = len(private_memories[actor_id]) + 1
        memory_id = f"memory-{actor_id}-{number:04d}"
        private_memories[actor_id].append(
            PrivateMemory(
                memory_id=memory_id,
                actor_id=actor_id,
                day=day,
                minute=minute,
                kind=kind,
                source_event_id=event_id,
                source_id=source_id,
                # A memory is private until the actor chooses to cite it as
                # public basis in a later decision.
                text=f"我（{display_name[actor_id]}）记得：{body}",
            ).to_dict()
        )

    def provider_calls_remaining() -> int | None:
        value = getattr(provider, "remaining_calls", None)
        if value is None:
            return None
        if type(value) is not int or value < 0:
            raise LifeEngineError(
                "PROVIDER_CALL_BUDGET_INVALID",
                "提供器报告的剩余调用数无效",
            )
        return value

    def stop_for_case_budget(
        event: SimulationEvent,
        *,
        request_budget_reached: bool = False,
    ) -> dict[str, Any]:
        if request_budget_reached:
            title = "整案生成请求上限到达并提前结束模拟"
            text = (
                f"整案最多{max_decisions}次决策生成请求的程序预算已经用尽；"
                "主机保留此前完成的公开决定与模拟结果，不对后续生活"
                "事件继续调用模型，也不补造决定。计划模拟期提前结束。"
            )
            labels = ["整案请求上限", "模拟提前结束", "未触发现实动作"]
            provenance = "v61_host_generation_request_budget"
        else:
            title = "整案决定上限到达并提前结束模拟"
            text = (
                f"整案最多{max_decisions}个决定的程序预算已经用尽；"
                "主机保留此前完成的公开决定与模拟结果，不对后续生活"
                "事件继续调用模型，也不补造决定。计划模拟期提前结束。"
            )
            labels = ["整案决策上限", "模拟提前结束", "未触发现实动作"]
            provenance = "v46_host_case_decision_budget"
        stop_entry = timeline.add(
            day=event.day,
            minute=event.minute,
            kind="simulation_stopped_case_decision_budget",
            actor_id=None,
            actor_name="主机机制",
            title=title,
            text=text,
            provenance=provenance,
            event_id=event.event_id,
            negotiation_id=f"neg-{event.event_id}",
            labels=labels,
            detail={
                "termination_basis": (
                    "decision_generation_request_cap"
                    if request_budget_reached
                    else "accepted_decision_cap"
                ),
                "max_decisions": max_decisions,
                "used_decisions": used_decisions,
                "remaining_provider_calls": provider_calls_remaining(),
                "trigger_event_id": event.event_id,
            },
        )
        for arrangement in arrangements:
            if arrangement.status == "scheduled_in_simulation":
                arrangement.status = "cancelled_by_case_decision_budget"
        return stop_entry

    while tasks:
        task = heapq.heappop(tasks)
        days_started = max(days_started, min(task.day, case.planned_days))

        if task.kind == "closing":
            event = timeline.add(
                day=task.day,
                minute=task.minute,
                kind="simulation_period_complete",
                actor_id=None,
                actor_name="主机机制",
                title="计划模拟期结束",
                text=(
                    f"主机完成了原定{case.planned_days}天的模拟期；"
                    "运行后仅汇总模拟结果与待本人处理事项。"
                ),
                provenance="v34_host_clock",
                labels=["模拟期结束", "未触发现实动作"],
            )
            completed_planned_period = True
            # The closing entry is intentionally kept as the final marker.
            assert event["kind"] == "simulation_period_complete"
            break

        if task.kind == "arrangement_start":
            arrangement = task.payload
            if arrangement.status == "scheduled_in_simulation":
                terms = arrangement.terms
                effects = "、".join(terms["effects"])
                entry = timeline.add(
                    day=task.day,
                    minute=task.minute,
                    kind="arrangement_started",
                    actor_id=None,
                    actor_name="主机机制",
                    title="模拟内安排开始执行",
                    text=(
                        f"按双方已公开接受的模拟条款，在"
                        f"{_hhmm(terms['start_minute'])}至"
                        f"{_hhmm(terms['end_minute'])}执行{effects}；"
                        "仅写入本次模拟，不产生现实动作。"
                    ),
                    provenance="v34_host_arrangement_application",
                    event_id=arrangement.event_id,
                    rule_id=arrangement.arrangement_id,
                    labels=["仅本次模拟", "不是现实承诺"],
                    detail={"terms": deepcopy(terms)},
                )
                arrangement.status = "applied_in_simulation"
                arrangement.applied_entries.append(entry["entry_id"])
                for actor_id in case.participant_order:
                    add_memory(
                        actor_id,
                        day=task.day,
                        minute=task.minute,
                        kind="simulation_arrangement_started",
                        event_id=arrangement.event_id,
                        source_id=arrangement.arrangement_id,
                        body=(
                            f"第{task.day}天在模拟内开始试行"
                            f"{terms['resource']}的既定安排，时段"
                            f"{_hhmm(terms['start_minute'])}至"
                            f"{_hhmm(terms['end_minute'])}。"
                        ),
                    )
            continue

        if task.kind == "arrangement_end":
            arrangement = task.payload
            if arrangement.status == "applied_in_simulation":
                terms = arrangement.terms
                effects = "、".join(terms["effects"])
                entry = timeline.add(
                    day=task.day,
                    minute=task.minute,
                    kind="arrangement_observed",
                    actor_id=None,
                    actor_name="主机机制",
                    title="模拟内安排产生可观察结果",
                    text=(
                        f"安排时段结束；模拟内已记录{effects}的执行结果。"
                        "该记录只证明模拟内安排被执行过，不表示现实世界发生。"
                    ),
                    provenance="v34_host_arrangement_result",
                    event_id=arrangement.event_id,
                    rule_id=arrangement.arrangement_id,
                    labels=["模拟内结果", "非现实执行"],
                    detail={"terms": deepcopy(terms)},
                )
                arrangement.status = "observed_in_simulation"
                arrangement.applied_entries.append(entry["entry_id"])
                arrangements_observed += 1
                for actor_id in case.participant_order:
                    add_memory(
                        actor_id,
                        day=task.day,
                        minute=task.minute,
                        kind="simulation_result_observed",
                        event_id=arrangement.event_id,
                        source_id=arrangement.arrangement_id,
                        body=(
                            f"第{task.day}天在模拟内观察到既定安排的执行结果，"
                            "没有发生任何现实执行。"
                        ),
                    )
            continue

        event: SimulationEvent = task.payload
        events_seen += 1
        timeline.add(
            day=event.day,
            minute=event.minute,
            kind="simulation_event",
            actor_id=None,
            actor_name="主机机制",
            title=event.title,
            text=event.scenario.public_brief,
            provenance="v34_public_scenario",
            event_id=event.event_id,
            labels=["模拟生活事件"],
            detail={
                "resource": event.scenario.resource,
                "window_start": _hhmm(event.scenario.start_window_minute),
                "window_end": _hhmm(event.scenario.end_window_minute),
                "requested_effects": list(event.scenario.requested_effects),
            },
        )

        applicable = next(
            (
                item
                for item in reversed(arrangements)
                if _arrangement_covers_event(item, event)
            ),
            None,
        )
        if applicable is not None:
            terms = applicable.terms
            effects = "、".join(terms["effects"])
            entry = timeline.add(
                day=event.day,
                minute=event.minute,
                kind="standing_arrangement_applied",
                actor_id=None,
                actor_name="主机机制",
                title="沿用已形成的模拟内安排",
                text=(
                    f"这项生活事件落在既有模拟安排内："
                    f"{_hhmm(terms['start_minute'])}至"
                    f"{_hhmm(terms['end_minute'])}继续执行{effects}。"
                    "主机沿用已接受条款，不另造新决定。"
                ),
                provenance="v34_host_standing_arrangement",
                event_id=event.event_id,
                rule_id=applicable.arrangement_id,
                labels=["沿用模拟内安排", "不是现实规则"],
                detail={
                    "source_event_id": applicable.event_id,
                    "terms": deepcopy(terms),
                },
            )
            applicable.applied_entries.append(entry["entry_id"])
            events_resolved_by_arrangement += 1
            for actor_id in case.participant_order:
                add_memory(
                    actor_id,
                    day=event.day,
                    minute=event.minute,
                    kind="standing_arrangement_reused",
                    event_id=event.event_id,
                    source_id=applicable.arrangement_id,
                    body=(
                        f"第{event.day}天的生活事件沿用了模拟内既有安排，"
                        "没有新增现实规则。"
                    ),
                )
            continue

        states = {
            actor_id: _state_with_private_memory(
                event=event,
                actor_id=actor_id,
                memories=private_memories[actor_id],
            )
            for actor_id in case.participant_order
        }
        remaining_decisions = max_decisions - used_decisions
        calls_remaining = provider_calls_remaining()
        if calls_remaining is not None:
            remaining_decisions = min(
                remaining_decisions,
                calls_remaining,
            )
        if remaining_decisions <= 0:
            stopped_at_entry_id = stop_for_case_budget(
                event,
                request_budget_reached=calls_remaining == 0,
            )["entry_id"]
            budget_stopped = True
            completed_planned_period = False
            tasks.clear()
            break
        decision_result = run_negotiation(
            scenario=event.scenario,
            states=states,
            provider=provider,
            limits=DecisionLimits(
                max_rounds=6,
                max_decisions=remaining_decisions,
            ),
        )
        used_decisions += decision_result.decision_count
        events_negotiated += 1
        negotiation_id = f"neg-{event.event_id}"
        negotiation_report = decision_result.to_dict()
        negotiation_report.update({
            "event_id": event.event_id,
            "day": event.day,
            "minute": event.minute,
            "negotiation_id": negotiation_id,
            "private_memory_facts_supplied": {
                actor_id: len(private_memories[actor_id])
                for actor_id in case.participant_order
            },
        })
        negotiation_reports.append(negotiation_report)

        for decision in decision_result.decisions:
            actor_id = decision["actor_id"]
            global_decision_id = (
                f"{event.event_id}:{decision['decision_id']}"
            )
            timeline.add(
                day=event.day,
                minute=event.minute,
                kind="public_decision",
                actor_id=actor_id,
                actor_name=display_name[actor_id],
                title=f"公开行动：{decision['action']}",
                text=decision["public_summary"],
                provenance="v61_controlled_public_decision",
                event_id=event.event_id,
                negotiation_id=negotiation_id,
                decision_id=global_decision_id,
                action=decision["action"],
                labels=["公开决定", "受控结构化行动"],
                detail={
                    "reason_code": decision["reason_code"],
                    "reply_to": decision["reply_to"],
                    "terms": deepcopy(decision["terms"]),
                    "boundary": deepcopy(decision["boundary"]),
                },
            )
            add_memory(
                actor_id,
                day=event.day,
                minute=event.minute,
                kind="own_public_decision",
                event_id=event.event_id,
                source_id=global_decision_id,
                body=(
                    f"第{event.day}天在“{event.title}”中公开选择了"
                    f"{decision['action']}。"
                ),
            )

        if decision_result.stop_reason == "stalled_no_progress":
            detail = deepcopy(decision_result.stop_detail)
            no_progress_stops += 1
            rule = detail.get("rule", "unclassified")
            stop_copy = {
                "mutual_acceptability_reached_requires_explicit_response": (
                    "已有共同可接受方案，停止继续修改",
                    "已有方案落在双方各自声明的可接受范围内，但当前行动者"
                    "仍继续提出新方案。主机停止本事件内继续修改，不代替"
                    "任何人接受；当前行动者需要明确接受、暂缓、拒绝、说明"
                    "边界或退出，本事项保留为未决。",
                    ["已有可接受方案", "停止继续修改", "未视为接受"],
                ),
                "counterproposal_limit_reached": (
                    "反提议达到事件上限，停止继续修改",
                    "同一事件的两次反提议额度已经用完，主机不再接纳新的"
                    "修改方案，也不以整案预算代替协商收束。此前公开决定"
                    "全部保留，本事项作为未决问题保留。",
                    ["反提议额度用尽", "停止继续修改", "未视为接受"],
                ),
                "substantive_terms_repeated": (
                    "相同方案换了说法，停止重复决定",
                    "新决定重复了此前已经公开的实质条款，只是理由、摘要或"
                    "回复对象发生变化。主机不把这种改写计为新进展，本事项"
                    "保留为未决。",
                    ["实质条款重复", "不再写入", "未视为接受"],
                ),
                "actor_question_limit_reached": (
                    "同一行动者不能反复追问",
                    "当前行动者已经用过本事件的一次公开澄清机会，主机不再"
                    "接纳新的追问，避免用换个问题的方式无限延长协商。",
                    ["追问额度用尽", "停止继续澄清", "未视为接受"],
                ),
                "question_limit_reached": (
                    "澄清问题达到事件上限",
                    "同一事件的两次公开追问额度已经用完，接下来必须提出"
                    "方案或作明确答复；主机停止继续积累问题。",
                    ["追问额度用尽", "停止继续澄清", "未视为接受"],
                ),
                "question_repeated": (
                    "相同问题已经公开问过",
                    "新问题只是重复此前已经公开的追问，主机不把重复提问"
                    "计为新进展，也不继续消耗决定额度。",
                    ["问题重复", "不再写入", "未视为接受"],
                ),
                "boundary_already_stated": (
                    "同一边界已经公开说明",
                    "当前行动者再次声明相同的公开边界。主机不把重复声明"
                    "当作新的协商进展；若仍无法接受，应明确暂缓、拒绝或退出。",
                    ["边界已经说明", "停止重复声明", "未视为接受"],
                ),
            }.get(
                rule,
                (
                    "协商没有产生实质进展",
                    "主机停止本事件内继续修改并保留此前公开决定，不代替"
                    "任何人接受；本事项作为未决问题保留。",
                    ["协商无实质进展", "停止继续修改", "未视为接受"],
                ),
            )
            timeline.add(
                day=event.day,
                minute=event.minute,
                kind="negotiation_stopped_no_progress",
                actor_id=None,
                actor_name="主机机制",
                title=stop_copy[0],
                text=stop_copy[1],
                provenance="v61_host_progress_guard",
                event_id=event.event_id,
                negotiation_id=negotiation_id,
                labels=stop_copy[2],
                detail=detail,
            )

        for draft in decision_result.rule_drafts:
            arrangement_id = (
                f"arr-{event.event_id}-{len(arrangements) + 1:03d}"
            )
            terms = deepcopy(draft["terms"])
            arrangement = Arrangement(
                arrangement_id=arrangement_id,
                event_id=event.event_id,
                source_day=event.day,
                source_minute=event.minute,
                source_negotiation_id=negotiation_id,
                source_rule_draft_id=(
                    f"{event.event_id}:{draft['draft_id']}"
                ),
                source_decision_ids=[
                    f"{event.event_id}:{item}"
                    for item in draft["source_decision_ids"]
                ],
                terms=terms,
                terms_sha256=canonical_sha256(terms),
                status="scheduled_in_simulation",
                human_confirmed=False,
            )
            arrangements.append(arrangement)
            timeline.add(
                day=event.day,
                minute=event.minute,
                kind="arrangement_created",
                actor_id=None,
                actor_name="主机协调器",
                title="形成待执行的模拟内安排",
                text=(
                    f"逐字采用公开接受的条款，安排"
                    f"{_hhmm(terms['start_minute'])}至"
                    f"{_hhmm(terms['end_minute'])}试行"
                    f"{terms['resource']}。该安排只对本次模拟生效，"
                    "真实世界规则仍待本人确认。"
                ),
                provenance="v34_host_coordination",
                event_id=event.event_id,
                negotiation_id=negotiation_id,
                rule_id=arrangement_id,
                labels=["仅本次模拟", "真实规则待本人确认"],
                detail={
                    "source_decision_ids": list(
                        arrangement.source_decision_ids
                    ),
                    "terms": deepcopy(terms),
                    "terms_sha256": arrangement.terms_sha256,
                    "human_confirmed": False,
                },
            )
            push(
                event.day,
                terms["start_minute"],
                20,
                "arrangement_start",
                arrangement,
            )
            push(
                event.day,
                terms["end_minute"],
                30,
                "arrangement_end",
                arrangement,
            )

        for item in decision_result.open_items:
            copied = deepcopy(item)
            copied["item_id"] = f"{event.event_id}:{item['item_id']}"
            copied.update({
                "event_id": event.event_id,
                "day": event.day,
                "minute": event.minute,
                "event_title": event.title,
            })
            open_items.append(copied)
        for item in decision_result.pending_human:
            copied = deepcopy(item)
            copied["pending_id"] = f"{event.event_id}:{item['pending_id']}"
            copied.update({
                "event_id": event.event_id,
                "day": event.day,
                "minute": event.minute,
                "event_title": event.title,
            })
            pending_human.append(copied)

        if decision_result.stop_reason == "explicit_exit":
            exiting_actor = decision_result.decisions[-1]["actor_id"]
            actor_status[exiting_actor] = "exited_simulation"
            for actor_id in case.participant_order:
                if actor_status[actor_id] == "active":
                    actor_status[actor_id] = "active_when_exit_stopped_run"
            stop_entry = timeline.add(
                day=event.day,
                minute=event.minute,
                kind="simulation_stopped_explicit_exit",
                actor_id=None,
                actor_name="主机机制",
                title="行动者显式退出并立即停止模拟",
                text=(
                    f"{display_name[exiting_actor]}选择退出本轮模拟；"
                    "主机不再为该行动者或其余任务生成后续生活行动。"
                ),
                provenance="v34_host_exit_control",
                event_id=event.event_id,
                negotiation_id=negotiation_id,
                labels=["显式退出", "计划模拟期中止"],
            )
            stopped_by_explicit_exit = True
            stopped_at_entry_id = stop_entry["entry_id"]
            completed_planned_period = False
            for arrangement in arrangements:
                if arrangement.status == "scheduled_in_simulation":
                    arrangement.status = "cancelled_by_explicit_exit"
            tasks.clear()
            break
        if (
            decision_result.stop_reason == "decision_budget_reached"
            and (
                used_decisions >= max_decisions
                or provider_calls_remaining() == 0
            )
        ):
            stopped_at_entry_id = stop_for_case_budget(
                event,
                request_budget_reached=(
                    used_decisions < max_decisions
                    and provider_calls_remaining() == 0
                ),
            )["entry_id"]
            budget_stopped = True
            completed_planned_period = False
            tasks.clear()
            break

    provider_after = provider.snapshot()
    external_delta = (
        provider_after.external_model_calls
        - provider_before.external_model_calls
    )
    if external_delta != 0:
        raise LifeEngineError(
            "EXTERNAL_MODEL_CALL_NOT_AUTHORIZED",
            "v61 生活循环结束时发现宿主影子外部计数漂移",
        )

    final_agents = []
    for actor_id in case.participant_order:
        memories = private_memories[actor_id]
        final_agents.append({
            "actor_id": actor_id,
            "display_name": display_name[actor_id],
            "status": actor_status[actor_id],
            "private_memory_count": len(memories),
            "private_memory_sha256": canonical_sha256(memories),
            "simulation_only": True,
        })

    counts = {
        "timeline_entries": len(timeline.entries),
        "events_seen": events_seen,
        "events_negotiated": events_negotiated,
        "events_resolved_by_standing_arrangement": (
            events_resolved_by_arrangement
        ),
        "negotiations": len(negotiation_reports),
        "decisions": sum(
            item["decision_count"] for item in negotiation_reports
        ),
        "arrangements": len(arrangements),
        "arrangements_observed": arrangements_observed,
        "open_items": len(open_items),
        "pending_human": len(pending_human),
        "explicit_exits": int(stopped_by_explicit_exit),
        "private_memory_records": sum(
            len(items) for items in private_memories.values()
        ),
        "decision_cap": max_decisions,
        "budget_stopped": int(budget_stopped),
        "no_progress_stops": no_progress_stops,
    }
    result = SimulationRunResult(
        schema=SCHEMA,
        title=case.title,
        planned_days=case.planned_days,
        days_started=days_started,
        completed_planned_period=completed_planned_period,
        stopped_by_explicit_exit=stopped_by_explicit_exit,
        stopped_at_entry_id=stopped_at_entry_id,
        timeline=timeline.entries,
        negotiations=negotiation_reports,
        arrangements=[item.to_dict() for item in arrangements],
        open_items=open_items,
        pending_human=pending_human,
        final_agents=final_agents,
        counts=counts,
        external_model_calls=external_delta,
        api_key_access=False,
        real_profile_access=False,
    )
    result.seal()
    return LifeSimulationOutcome(
        result=result,
        private_memories=deepcopy(private_memories),
    )


__all__ = [
    "END_OF_DAY_MINUTE",
    "LifeEngineError",
    "LifeSimulationOutcome",
    "SimulationCase",
    "SimulationEvent",
    "run_bounded_life_simulation",
]
