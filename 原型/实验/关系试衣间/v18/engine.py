"""Proactive rescheduling and structured actions on the v17 dorm timeline.

This isolated prototype keeps v17's daily planning, memory and escalation
mechanisms. Its new capability is a pre-conflict decision: an external change
to Tang's evening online discussion arrives in the afternoon, and Tang
reconsiders his own plan using his profile, private memories and Shen's
already-public morning plan. He can change how he attends, offer a bounded
time-and-space alternative, move his own speaking task to a later session, or
keep the original plan.

The mechanism is offline and deterministic. It does not call a language model
or read real profiles, and every emitted action carries an explicit
simulation-only structured contract.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import random
import sys
from typing import Any

from contracts import normalize_run_actions, contract_summary
from scenarios import (
    DEFAULT_SCENARIO_ID,
    ScenarioInputError,
    get_scenario,
    priority_bonuses,
    scenario_end,
    scenario_ids,
)


V17_ENGINE_PATH = Path(__file__).resolve().parent.parent / "v17" / "engine.py"
SPEC = importlib.util.spec_from_file_location("relationship_v17_escalation_engine", V17_ENGINE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("cannot load the v17 escalation engine")
V17 = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = V17
SPEC.loader.exec_module(V17)


SCHEMA = "relationship-fitting-room-proactive-timeline-v1"
ENGINE_VERSION = "offline-synthetic-proactive-structured-agents-v1"
SHEN = V17.SHEN
TANG = V17.TANG
ACTORS = V17.ACTORS
TRAITS = V17.TRAITS
SimulationInputError = V17.SimulationInputError
EmergentRunArtifact = V17.EmergentRunArtifact


def default_config() -> dict[str, Any]:
    config = deepcopy(V17.default_config())
    # Seed 1 places the external schedule update after an early unresolved
    # conflict but before any third-repeat exit. Other seeds choose other days.
    config["seed"] = 1
    config["proactive_scenario"] = DEFAULT_SCENARIO_ID
    return config


def normalise_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Validate v18 config while leaving the inherited scenario fields intact."""

    config = default_config()
    if raw is None:
        return config
    if not isinstance(raw, dict):
        raise SimulationInputError("config must be an object")
    unknown = set(raw) - set(config)
    if unknown:
        raise SimulationInputError(f"unknown config fields: {sorted(unknown)}")
    scenario_id = raw.get("proactive_scenario", DEFAULT_SCENARIO_ID)
    if not isinstance(scenario_id, str) or scenario_id not in scenario_ids():
        raise SimulationInputError(
            f"proactive_scenario must be one of {scenario_ids()}"
        )
    inherited = {key: value for key, value in raw.items() if key != "proactive_scenario"}
    config = deepcopy(V17.V16.normalise_config(inherited))
    config["seed"] = 1 if "seed" not in raw else int(raw["seed"])
    config["proactive_scenario"] = scenario_id
    return config


class ProactiveLifeSession(V17.EscalationLifeSession):
    """v17 plus a pre-conflict proactive schedule decision and action contracts."""

    def __init__(
        self,
        run_id: str,
        config: dict[str, Any] | None = None,
        *,
        branch_of: dict[str, Any] | None = None,
    ) -> None:
        normalised = normalise_config(config)
        try:
            self.scenario = get_scenario(normalised["proactive_scenario"])
        except ScenarioInputError as error:
            raise SimulationInputError(str(error)) from error
        inherited = {
            key: value
            for key, value in normalised.items()
            if key != "proactive_scenario"
        }
        super().__init__(run_id, inherited, branch_of=branch_of)
        self.config = normalised
        self._ensure_proactive_state()

    def _ensure_proactive_state(self) -> None:
        self.world.setdefault("proactive_decisions", [])
        self.world.setdefault("proactive_changes", {})
        self.world.setdefault("alternative_offers", [])
        self.counter.setdefault("proactive", 0)
        self.counter.setdefault("alternative", 0)

    def _make_calendar(self) -> dict[str, Any]:
        calendar = super()._make_calendar()
        # A separate deterministic stream chooses only when the external
        # schedule notice arrives. It never chooses the Agent's response.
        update_rng = random.Random(self.config["seed"] * 104729 + 18018)
        calendar["schedule_update_day"] = update_rng.choice([1, 2])
        calendar["schedule_update_kind"] = self.scenario["event_type"]
        calendar["schedule_update_scenario_id"] = self.scenario["id"]
        schedule_start = self.scenario["updated_start"]
        schedule_end = scenario_end(self.scenario)
        calendar["schedule_update_notice"] = {
            "display_name": self.scenario["display_name"],
            "event_type": self.scenario["event_type"],
            "task_name": self.scenario["task_name"],
            "original_start": self.scenario["original_start"],
            "updated_start": schedule_start,
            "expected_minutes": self.scenario["duration_minutes"],
            "updated_end": schedule_end,
            "severity": deepcopy(self.scenario["severity"]),
            "notice_detail": self.scenario["notice_detail"],
            "resources": deepcopy(self.scenario["resources"]),
            "priorities": deepcopy(self.scenario["priorities"]),
            "organizer_options": [
                "按改期时间戴耳机参加",
                self.scenario["defer_task_label"],
            ],
        }
        return calendar

    def _routine_tick(self, tick: int) -> None:
        super()._routine_tick(tick)
        if tick % 24 == 6:
            self._maybe_proactive_schedule_update(tick // 24, tick)

    def _maybe_proactive_schedule_update(self, day: int, tick: int) -> None:
        """Let Tang proactively revise his own plan before the evening meeting."""

        if day != self.calendar["schedule_update_day"]:
            return
        plans = self.world["plans"].get(str(day))
        if not plans or plans[TANG] != "tang_noisy_online":
            # If Tang already chose a quiet method in the morning, no new
            # public impact exists and there is nothing to reschedule.
            return
        morning_node = next(
            (
                node
                for node in self.nodes
                if node["offset_hours"] // 24 == day
                and node["category"] == "自主计划"
            ),
            None,
        )
        if morning_node is None:
            return
        public_other_plan = next(
            (
                action
                for action in morning_node["actions"]
                if action["actor_id"] == SHEN
            ),
            None,
        )
        public_source = (
            [
                {
                    "type": "public_plan",
                    "id": public_other_plan["id"],
                    "text": public_other_plan["public_text"],
                }
            ]
            if public_other_plan
            else []
        )
        public_plan_text = (
            f"沈宁上午公开的计划是「{public_other_plan['public_text']}」。"
            if public_other_plan
            else ""
        )
        scenario = self.scenario
        preferred = scenario["preferred_window"]
        fallback = scenario["fallback_window"]
        bonuses = priority_bonuses(scenario)
        task_name = scenario["task_name"]
        fallback_location = scenario["fallback_location"]
        node = self._node(
            tick,
            title=f"{scenario['display_name']}，唐遥主动评估自己的晚间计划",
            category="日程变化与主动调整",
            public_event=(
                f"外部通知显示，{task_name}由 {scenario['original_start']} 改到 "
                f"{scenario['updated_start']}，预计需要 {scenario['duration_minutes']} 分钟；"
                + scenario["notice_detail"]
                + public_plan_text
                + "这时还没有发生晚间噪音冲突，唐遥先自行决定怎样调整。"
            ),
            cause=(
                "外部日程临时变化在下午到达；Agent 结合自己的画像、私有记忆和室友已公开的上午计划"
                "重新评估，而不是等待晚间冲突发生后被动回应"
            ),
        )
        node["cause_refs"] = [morning_node["id"]]
        options = [
            {
                "id": "reschedule_self_headphones",
                "kind": "reschedule",
                "label": f"按新时段参加{task_name}，主动改用耳机",
                "public_text": (
                    f"{task_name}改到 {scenario['updated_start']}。我会按改期后的时间参加，"
                    "但今晚在寝室直接戴耳机，不外放。"
                ),
                "private_reason": (
                    "活动时间已经改变，但自己仍能完成参加任务；"
                    "改用耳机既保留自己的安排，也不需要室友再提出一次要求。"
                ),
                "base": 0.50,
                "context_bonus": bonuses["reschedule_self_headphones"],
                "weights": {"fairness": 0.42, "planning": 0.25, "social": 0.08},
                "memory_weights": {
                    "noise_continued": 0.08,
                    "quiet_plan": 0.20,
                    "proactive_reschedule": 0.25,
                },
            },
            {
                "id": "offer_bounded_alternative",
                "kind": "offer_alternative",
                "label": f"提出耳机时段与{fallback_location}备选",
                "public_text": (
                    f"我想给今晚一个具体备选：{preferred['start']} 到 {preferred['end']} "
                    f"我在寝室戴耳机参加；如果 {fallback['after']} 还没结束，"
                    f"我就去{fallback_location}收尾，{fallback['ends_by']} 前结束，不在寝室外放。"
                    "你可以按原计划休息，不需要迁就我。"
                ),
                "private_reason": (
                    "希望保留这次临时改期的活动，也愿意主动缩小可能的影响时间；"
                    "先给出明确时段、备选空间和结束边界，比等噪音出现后再争谁让步更容易维持公平。"
                ),
                "base": 0.20,
                "context_bonus": bonuses["offer_bounded_alternative"],
                "weights": {
                    "fairness": 0.50,
                    "planning": 0.40,
                    "autonomy": 0.15,
                    "initiative": 0.18,
                },
                "memory_weights": {
                    "noise_continued": 0.06,
                    "proactive_alternative": 0.25,
                    "proactive_coordination": 0.10,
                },
            },
            {
                "id": "move_own_speaking_task",
                "kind": "reschedule",
                "label": scenario["defer_task_label"],
                "public_text": scenario["defer_sentence"],
                "private_reason": (
                    "临时变化与今晚的休息环境有张力；愿意把自己可移动的任务改约，"
                    "保留今晚的安静，也不把自己的任务变成对方的负担。"
                ),
                "base": 0.16,
                "context_bonus": bonuses["move_own_speaking_task"],
                "weights": {"order": 0.65, "planning": 0.65, "autonomy": 0.05},
                "memory_weights": {
                    "noise_continued": 0.04,
                    "quiet_plan": 0.15,
                    "deferred_task": 0.20,
                },
            },
            {
                "id": "keep_original_noisy",
                "kind": "continue",
                "label": f"仍按外放参加{scenario['event_short']}",
                "public_text": (
                    f"我知道{scenario['event_short']}改到了 {scenario['updated_start']}。"
                    "今晚我仍想按外放参加，"
                    "我会在开始前告诉沈宁。"
                ),
                "private_reason": (
                    "这次讨论对自己很重要，也不希望必要活动被完全限制；"
                    "选择保留原来的参与方式，并接受之后可能需要和室友协商后果。"
                ),
                "base": 0.25,
                "context_bonus": bonuses["keep_original_noisy"],
                "weights": {"autonomy": 0.50, "social": 0.35},
                "memory_weights": {
                    "noise_continued": 0.02,
                    "proactive_reschedule": -0.05,
                },
            },
        ]
        selected, scores = self._choose(TANG, options, node["sequence"])
        action = self._action(
            TANG,
            selected,
            scores,
            extra_sources=public_source,
        )
        action["decision_trace"]["basis"] = (
            "profile_traits + retrieved_private_memories + other_agent_public_morning_plan"
        )
        node["actions"] = [action]
        self._ensure_proactive_state()
        self.counter["proactive"] += 1
        record_id = f"PLAN-{self.counter['proactive']:02d}"
        decision: dict[str, Any] = {
            "id": record_id,
            "node_id": node["id"],
            "day": day,
            "actor_id": TANG,
            "decision": selected["id"],
            "source_action_id": action["id"],
            "scope": "simulation_only",
            "applied": False,
        }

        if selected["id"] == "reschedule_self_headphones":
            node["state_changes"] = [
                f"外部日程：{task_name}由 {scenario['original_start']} 改到 {scenario['updated_start']}",
                "唐遥主动把自己的参与方式从寝室外放改为耳机",
                "当日最终计划由外放线上活动改为耳机线上活动",
            ]
            node["public_event"] = node["public_event"] + " 唐遥评估后选择主动改用耳机。"
            action["_structured_details"] = {
                "operation": "reschedule_own_attendance_method_before_conflict",
                "scenario_id": scenario["id"],
                "affected_resources": ["own_evening_schedule", "shared_room_quiet"],
                "from": {
                    "plan": "tang_noisy_online",
                    "start": scenario["original_start"],
                    "mode": "speaker",
                },
                "to": {
                    "plan": "tang_headphones",
                    "start": scenario["updated_start"],
                    "mode": "headphones",
                },
                "effective": "same_simulation_evening",
                "priority_context_bonus": bonuses["reschedule_self_headphones"],
            }
            self._apply_proactive_change(
                day=day,
                node=node,
                decision=decision,
                to_plan="tang_headphones",
                change_kind="proactive_method_change",
                public_outcome=f"按改期后的 {scenario['updated_start']} 戴耳机参加{task_name}，不在寝室外放",
                record_id=record_id,
                tang_tags=["proactive_reschedule", "quiet_plan", "schedule_shift_handled"],
                tang_memory=(
                    f"{task_name}临时改期后，我在下午主动把自己的参与方式从外放改为耳机。"
                ),
                shen_tags=["proactive_coordination", "public_proactive_adjustment"],
                shen_memory=(
                    f"公开时间线显示，唐遥在{scenario['event_short']}改期后主动把当晚参与方式改成耳机，"
                    "没有等我再次提出。"
                ),
            )
            summary = (
                "唐遥在冲突发生前根据自己的安排与室友公开计划主动改用耳机；"
                "改期后的晚间将按这份自己修订的计划兑现。"
            )
            status = "plan_adjusted"
        elif selected["id"] == "offer_bounded_alternative":
            self.counter["alternative"] += 1
            alternative_id = f"ALT-{self.counter['alternative']:02d}"
            node["state_changes"] = [
                f"外部日程：{task_name}由 {scenario['original_start']} 改到 {scenario['updated_start']}",
                f"唐遥主动提出 {preferred['start']}-{preferred['end']} 寝室耳机时段",
                (
                    f"唐遥自行设定 {fallback['after']} 后转往{fallback_location}、"
                    f"{fallback['ends_by']} 前结束的备选边界"
                ),
                "当日最终计划由外放线上活动改为耳机线上活动",
            ]
            node["public_event"] = (
                node["public_event"] + " 唐遥先提出一个有明确时间、备选空间和结束边界的方案。"
            )
            action["_structured_details"] = {
                "operation": "offer_bounded_time_and_space_alternative",
                "alternative_id": alternative_id,
                "scenario_id": scenario["id"],
                "affected_resources": [
                    "own_evening_schedule",
                    "shared_room_quiet",
                    scenario["resources"][1]["id"],
                ],
                "preferred": {
                    "window": f"{preferred['start']}-{preferred['end']}",
                    "location": "dorm_room",
                    "mode": "headphones",
                },
                "fallback": {
                    "after": fallback["after"],
                    "location": fallback_location,
                    "mode": "no_room_speaker",
                    "ends_by": fallback["ends_by"],
                },
                "requires_counterparty_permission": False,
                "priority_context_bonus": bonuses["offer_bounded_alternative"],
            }
            alternative = {
                "id": alternative_id,
                "type": "bounded_time_and_space_alternative",
                "actor_id": TANG,
                "node_id": node["id"],
                "day": day,
                "scope": "simulation_only",
                "status": "announced_and_acknowledged_not_binding",
                "scenario_id": scenario["id"],
                "preferred_window": {
                    "start": preferred["start"],
                    "end": preferred["end"],
                    "location": "寝室",
                    "mode": "耳机",
                },
                "fallback_window": {
                    "after": fallback["after"],
                    "ends_by": fallback["ends_by"],
                    "location": fallback_location,
                    "room_speaker": False,
                },
                "requires_counterparty_permission": False,
                "source_action_id": action["id"],
                "acknowledgment_action_id": None,
                "requires_real_confirmation": True,
            }
            ack_option = {
                "id": "acknowledge_bounded_alternative",
                "kind": "acknowledge_alternative",
                "label": "确认收到有时段和空间的备选",
                "public_text": (
                    f"我收到这个备选：{preferred['start']} 到 {preferred['end']} 你在寝室戴耳机；"
                    f"{fallback['after']} 后如果还没结束，你去{fallback_location}收尾，"
                    f"{fallback['ends_by']} 前结束。今晚我仍按原计划休息；"
                    "这是本次模拟里的安排，不是现实承诺。"
                ),
                "private_reason": (
                    "对方已经把可能的影响时段、备选空间和结束边界说清楚，并保留了自己的活动；"
                    "自己不需要临时改变晚间计划，只需确认收到并保留模拟边界。"
                ),
                "base": 0.50,
                "weights": {"planning": 0.20, "fairness": 0.20},
                "memory_weights": {"proactive_coordination": 0.10},
            }
            ack_selected, ack_scores = self._choose(SHEN, [ack_option], node["sequence"] + 1)
            ack_action = self._action(SHEN, ack_selected, ack_scores)
            ack_action["decision_trace"]["basis"] = (
                "acknowledgment_of_public_bounded_alternative"
            )
            ack_action["_structured_details"] = {
                "operation": "acknowledge_received_alternative",
                "alternative_id": alternative_id,
                "meaning": "receipt_acknowledged_not_real_commitment",
                "requires_own_plan_change": False,
            }
            node["actions"].append(ack_action)
            alternative["acknowledgment_action_id"] = ack_action["id"]
            self.world["alternative_offers"].append(alternative)
            self._apply_proactive_change(
                day=day,
                node=node,
                decision=decision,
                to_plan="tang_headphones",
                change_kind="bounded_alternative_announced",
                public_outcome=(
                    f"{preferred['start']}-{preferred['end']} 在寝室戴耳机参加；"
                    f"{fallback['after']} 后如未结束，去{fallback_location}收尾，"
                    f"{fallback['ends_by']} 前结束"
                ),
                record_id=alternative_id,
                tang_tags=["proactive_alternative", "quiet_plan", "bounded_fallback"],
                tang_memory=(
                    f"{task_name}改期后，我主动提出 {preferred['start']}-{preferred['end']} 戴耳机、"
                    f"{fallback['after']} 后去{fallback_location}收尾的备选方案。"
                ),
                shen_tags=["proactive_coordination", "alternative_acknowledged"],
                shen_memory=(
                    "唐遥主动提出有明确时段、空间和结束边界的备选方案，我确认收到并保持自己的计划。"
                ),
            )
            decision["alternative_id"] = alternative_id
            decision["acknowledgment_action_id"] = ack_action["id"]
            summary = (
                "唐遥在冲突发生前提出具体备选时段与空间，沈宁确认收到且无需改变原计划；"
                "该方案只在本次模拟生效，不是现实承诺。"
            )
            status = "alternative_announced"
        elif selected["id"] == "move_own_speaking_task":
            node["state_changes"] = [
                (
                    f"外部日程：{task_name}改到 {scenario['updated_start']}；"
                    + scenario["notice_detail"]
                ),
                f"唐遥主动选择：{scenario['defer_task_label']}",
                "当日最终计划由外放线上活动改为安静自习",
            ]
            node["public_event"] = (
                node["public_event"] + " " + scenario["defer_public_event"]
            )
            action["_structured_details"] = {
                "operation": "move_own_speaking_task_to_later_session",
                "scenario_id": scenario["id"],
                "affected_resources": ["own_evening_schedule", scenario["resources"][1]["id"]],
                "from": {
                    "task": scenario["task_kind"],
                    "plan": "tang_noisy_online",
                    "window": "same_evening",
                },
                "to": {
                    "task": scenario["defer_task_label"],
                    "plan": "tang_quiet_study",
                    "window": "same_evening",
                },
                "deferred_task": {
                    "task": scenario["defer_task_label"],
                    "moved_to": "outside_the_recorded_evening_plan",
                    "outside_current_run_replay": True,
                },
                "priority_context_bonus": bonuses["move_own_speaking_task"],
            }
            self._apply_proactive_change(
                day=day,
                node=node,
                decision=decision,
                to_plan="tang_quiet_study",
                change_kind="own_task_deferred",
                public_outcome=scenario["defer_outcome"],
                record_id=record_id,
                tang_tags=["proactive_reschedule", "quiet_plan", "deferred_task"],
                tang_memory=scenario["defer_memory"],
                shen_tags=["proactive_coordination", "public_proactive_adjustment"],
                shen_memory=(
                    f"公开时间线显示，唐遥在{scenario['event_short']}变化后选择"
                    f"「{scenario['defer_task_label']}」，没有把我再次提出要求当成前提。"
                ),
            )
            summary = (
                "唐遥在冲突发生前主动调整了自己的可移动任务；"
                "被改到本轮模拟范围之外的部分没有被算作已经兑现。"
            )
            status = "plan_adjusted"
        else:
            node["state_changes"] = [
                f"外部日程：{task_name}由 {scenario['original_start']} 改到 {scenario['updated_start']}",
                "唐遥查看公开计划后仍选择保留原外放方式",
                "没有改写当日计划；晚间仍可能触发原有的冲突升级机制",
            ]
            node["public_event"] = (
                node["public_event"] + " 唐遥知道会影响室友，但仍选择保留原外放计划。"
            )
            action["_structured_details"] = {
                "operation": "evaluate_external_change_and_keep_own_plan",
                "scenario_id": scenario["id"],
                "considered_resources": [item["id"] for item in scenario["resources"]],
                "selected_plan": "tang_noisy_online",
                "effective": "same_simulation_evening",
                "priority_context_bonus": bonuses["keep_original_noisy"],
            }
            decision["decision"] = "keep_original_noisy"
            summary = (
                "唐遥做出了主动选择，但这次没有修改自己的计划；"
                "是否产生实际影响仍由晚间规则判断，不能把这次评估写成已经调整或已经达成共识。"
            )
            status = "plan_kept"
        self.world["proactive_decisions"].append(deepcopy(decision))
        node["proactive_decision_id"] = record_id
        self._finish(node, tick, status, summary)

    def _apply_proactive_change(
        self,
        *,
        day: int,
        node: dict[str, Any],
        decision: dict[str, Any],
        to_plan: str,
        change_kind: str,
        public_outcome: str,
        record_id: str,
        tang_tags: list[str],
        tang_memory: str,
        shen_tags: list[str],
        shen_memory: str,
    ) -> None:
        from_plan = self.world["plans"][str(day)][TANG]
        self.world["plans"][str(day)][TANG] = to_plan
        change = {
            "id": record_id,
            "node_id": node["id"],
            "day": day,
            "actor_id": TANG,
            "change_kind": change_kind,
            "from_plan": from_plan,
            "to_plan": to_plan,
            "public_outcome": public_outcome,
            "scope": "simulation_only",
            "reversible": True,
            "source_action_id": decision["source_action_id"],
        }
        self.world["proactive_changes"][str(day)] = change
        decision["applied"] = True
        decision["change_id"] = record_id
        decision["from_plan"] = from_plan
        decision["to_plan"] = to_plan
        source = next(
            action
            for action in node["actions"]
            if action["id"] == decision["source_action_id"]
        )
        memory_s = self._remember(
            TANG,
            node_id=node["id"],
            tags=tang_tags,
            text=tang_memory,
            visibility="private",
            strength=1.2,
        )
        memory_t = self._remember(
            SHEN,
            node_id=node["id"],
            tags=shen_tags,
            text=shen_memory,
            visibility="public",
            strength=1.0,
        )
        node["memories_written"] = [memory_s["id"], memory_t["id"]]
        node["rule_applied"] = record_id
        change["source_action_kind"] = source["kind"]

    def _evening_outcome(self, day: int, tick: int) -> None:
        change = self.world.get("proactive_changes", {}).get(str(day))
        if change and self.world["plans"].get(str(day), {}).get(TANG) == change["to_plan"]:
            self._observe_proactive_change(day, tick, change)
            return
        super()._evening_outcome(day, tick)

    def _observe_proactive_change(
        self,
        day: int,
        tick: int,
        change: dict[str, Any],
    ) -> None:
        """Observe the evening consequence without inventing another decision."""

        if change["to_plan"] == "tang_quiet_study":
            event = (
                "唐遥按下午自己修订的计划，今晚只在寝室整理书面记录并安静自习，"
                "没有外放讨论；沈宁按上午计划安静休息。"
            )
            label = "按主动改约后的安排安静完成书面记录"
        else:
            event = (
                "唐遥按下午自己修订或提出的备选方案使用耳机，"
                "没有在寝室外放；沈宁按上午计划安静休息。"
            )
            label = "按主动调整后的备选安排使用耳机"
        node = self._node(
            tick,
            title="主动改期后的晚间按新方案兑现",
            category="主动改期的后续",
            public_event=event,
            cause="下午的主动改期已经写回当日计划；晚间只记录既有决定兑现，不重新替 Agent 决策",
        )
        node["rule_applied"] = change["id"]
        self.counter["action"] += 1
        node["actions"].append(
            {
                "id": f"A-{self.counter['action']:03d}",
                "actor_id": TANG,
                "actor_name": self.profiles[TANG]["name"],
                "kind": "plan_observation",
                "label": label,
                "public_text": event,
                "private_reason": (
                    "晚间没有重新构造一次临时让步；这里只确认下午结合自身安排、既往记忆"
                    "和室友公开计划作出的主动调整已经兑现。"
                ),
                "sources": [
                    {
                        "type": "proactive_adjustment",
                        "id": change["id"],
                        "text": change["public_outcome"],
                    }
                ],
                "retrieved_memories": [],
                "decision_trace": {
                    "scores": {},
                    "selected_option": change["to_plan"],
                    "basis": "observation_of_proactive_reschedule",
                    "source_action_id": change["source_action_id"],
                    "applied_change_id": change["id"],
                },
                "_structured_details": {
                    "operation": "observe_consequence_of_own_proactive_change",
                    "change_id": change["id"],
                    "basis": "observation_of_proactive_reschedule",
                    "source_action_id": change["source_action_id"],
                },
            }
        )
        node["state_changes"] = [
            f"主动调整 {change['id']} 已进入当晚执行",
            f"当日最终计划：{change['to_plan']}",
            "没有生成新的重复噪音协商或现实承诺",
        ]
        self._finish(
            node,
            tick,
            "resolved_by_reschedule",
            "下午的主动调整按原决定兑现；晚间观察没有重新决策，原轨迹保留这次改期及其后续。",
        )

    def _proactive_result(self) -> dict[str, Any]:
        decisions = deepcopy(self.world.get("proactive_decisions", []))
        applied = [item for item in decisions if item.get("applied")]
        offers = deepcopy(self.world.get("alternative_offers", []))
        if not decisions:
            summary = "这条路径没有出现需要唐遥重新评估的临时日程变化。"
        elif applied:
            summary = (
                f"唐遥在 {len(decisions)} 次日程变化评估中主动调整或提出备选 {len(applied)} 次；"
                "调整发生在晚间冲突之前，后续晚间只观察新计划兑现。"
            )
        else:
            summary = (
                f"唐遥评估了 {len(decisions)} 次日程变化，但选择保留原计划；"
                "之后的实际影响仍交给原有晚间规则和冲突升级机制。"
            )
        return {
            "policy": (
                "下午外部日程变化到达 -> Agent 结合自身画像、私有记忆与室友已公开计划评估 -> "
                "主动改期、提出有时段与空间的备选、改约自己的任务，或保留原计划；"
                "决定写回当日计划，晚间只观察其兑现"
            ),
            "schedule_update": {
                "kind": self.calendar["schedule_update_kind"],
                "scenario_id": self.scenario["id"],
                "display_name": self.scenario["display_name"],
                "event_type": self.scenario["event_type"],
                "severity": deepcopy(self.scenario["severity"]),
                "resources": deepcopy(self.scenario["resources"]),
                "priorities": deepcopy(self.scenario["priorities"]),
                "day_index": self.calendar["schedule_update_day"],
                "notice": deepcopy(self.calendar["schedule_update_notice"]),
            },
            "decisions": decisions,
            "applied_changes": deepcopy(applied),
            "alternative_offers": offers,
            "summary": summary,
            "boundary": (
                "主动改期、备选时段、备选空间和收到确认都只在本次模拟生效；"
                "它们是可逆的模拟安排，不是现实改约、真人承诺或长期规则。"
            ),
        }

    def _result(self) -> dict[str, Any]:
        result = super()._result()
        proactive = self._proactive_result()
        result["proactive"] = proactive
        result["stats"]["proactive_decisions"] = len(proactive["decisions"])
        result["stats"]["proactive_plan_changes"] = len(proactive["applied_changes"])
        result["stats"]["alternative_offers"] = len(proactive["alternative_offers"])
        result["reality_boundary"] = result["reality_boundary"] + " " + proactive["boundary"]
        applied_count = len(proactive["applied_changes"])
        exit_count = len(result["escalation"]["exit_actions"])
        if applied_count and exit_count:
            result["headline"] = (
                f"两位 Agent 自己安排了 {result['stats']['planned_days']} 天，"
                f"主动调整 {applied_count} 次计划，并在重复冲突中触发 {exit_count} 次保护性退出"
            )
        elif applied_count:
            result["headline"] = (
                f"两位 Agent 自己安排了 {result['stats']['planned_days']} 天，"
                f"在日程变化后主动调整或提出备选 {applied_count} 次"
            )
        result["overview"] = (
            "每天晚间计划仍由各自画像、需求和记忆选出。下午遇到临时日程变化时，"
            "唐遥会先结合自己的安排和室友已经公开的计划，选择主动改期、提出有边界的备选或保留原计划；"
            "晚间只记录最终计划的后果，若未调整并形成重复冲突，仍进入公平检查和可逆模拟退出机制。"
        )
        return result

    def _artifact(self) -> EmergentRunArtifact:
        artifact = super()._artifact()
        run = artifact.run
        run["schema"] = SCHEMA
        run["engine_version"] = ENGINE_VERSION
        run["mode"] = "offline_synthetic_proactive_structured_agents"
        run["evidence_level"] = "synthetic_proactive_structured_mechanism_prototype"
        run["proactive_boundary"] = (
            "主动改期与备选提议是有限合成机制，全部行动只在本轮模拟生效；"
            "不读取现实日程，不替真人改约、承诺或决定。"
        )
        normalize_run_actions(run)
        run["action_contract_summary"] = contract_summary(run)
        run.pop("trace_sha256", None)
        run["trace_sha256"] = hashlib.sha256(
            json.dumps(run, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return artifact


def run_autonomous(
    run_id: str,
    config: dict[str, Any] | None = None,
) -> EmergentRunArtifact:
    return ProactiveLifeSession(run_id, config).run_full()


def branch_from_node(
    source: EmergentRunArtifact,
    *,
    run_id: str,
    from_node: str,
    changes: list[dict[str, Any]],
) -> EmergentRunArtifact:
    config = deepcopy(source.run["config"])
    session = ProactiveLifeSession(
        run_id,
        config,
        branch_of={
            "run_id": source.run["run_id"],
            "branch_from_node_id": from_node,
            "condition_change_applied_after_node": True,
        },
    )
    return session.run_branch(source, from_node, changes)


def replay_saved(run: dict[str, Any]) -> dict[str, Any]:
    return deepcopy(run)


__all__ = [
    "ACTORS",
    "ENGINE_VERSION",
    "EmergentLifeSession",
    "EmergentRunArtifact",
    "ProactiveLifeSession",
    "SCHEMA",
    "SHEN",
    "TANG",
    "TRAITS",
    "branch_from_node",
    "default_config",
    "replay_saved",
    "run_autonomous",
]
