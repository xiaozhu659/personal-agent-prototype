"""Offline autonomous dorm-life simulator used by the v15 prototype.

The prototype deliberately uses small, deterministic synthetic agents. They
are not language models and their outputs are not evidence of personal
similarity. The part being tested here is the run loop: ambient time advances,
agents choose actions from their own profile and memory, earlier outcomes
change later decisions, and the completed trace is a reviewable timeline.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from typing import Any


SCHEMA = "relationship-fitting-room-autonomous-timeline-v1"
ENGINE_VERSION = "offline-synthetic-rule-agents-v1"
SHEN = "synthetic-shen"
TANG = "synthetic-tang"
ACTORS = (SHEN, TANG)
TRAITS = (
    "quiet_sensitivity",
    "order",
    "planning",
    "social",
    "initiative",
    "fairness",
    "generosity",
    "autonomy",
)
ARRANGEMENT_IDS = ("ARR-01", "ARR-02")


class SimulationInputError(ValueError):
    """Raised when a run request or branch edit is outside the public contract."""


@dataclass
class RunArtifact:
    """Public saved run plus private snapshots used only to create a branch."""

    run: dict[str, Any]
    checkpoints: dict[str, dict[str, Any]]


def default_profiles() -> dict[str, dict[str, Any]]:
    return {
        SHEN: {
            "id": SHEN,
            "name": "沈宁",
            "kind": "synthetic-person",
            "traits": {
                "quiet_sensitivity": 0.84,
                "order": 0.80,
                "planning": 0.68,
                "social": 0.38,
                "initiative": 0.46,
                "fairness": 0.80,
                "generosity": 0.70,
                "autonomy": 0.45,
            },
            "confirmed": [
                {
                    "id": "S-F01",
                    "trait": "quiet_sensitivity",
                    "text": "夜里需要较低音量才能安心休息。",
                },
                {
                    "id": "S-F02",
                    "trait": "order",
                    "text": "公共桌面用完以后，希望恢复成大家都能使用的样子。",
                },
                {
                    "id": "S-F03",
                    "trait": "planning",
                    "text": "学习和作息通常提前安排，不太喜欢临时变化。",
                },
                {
                    "id": "S-F04",
                    "trait": "social",
                    "text": "不排斥偶尔热闹，但多数时候偏好安静。",
                },
                {
                    "id": "S-F05",
                    "trait": "initiative",
                    "text": "遇到影响自己的事，通常会先说明问题再行动。",
                },
                {
                    "id": "S-F06",
                    "trait": "fairness",
                    "text": "在意共同生活里的负担是否大致均衡。",
                },
                {
                    "id": "S-F07",
                    "trait": "generosity",
                    "text": "力所能及时愿意先帮室友一把。",
                },
                {
                    "id": "S-F08",
                    "trait": "autonomy",
                    "text": "临时安排过多时会感到压力。",
                },
            ],
            "boundaries": [
                {
                    "id": "S-B01",
                    "kind": "third_party_entry",
                    "text": "是否允许他人临时进入寝室，必须由本人确认，模拟不能代答。",
                }
            ],
        },
        TANG: {
            "id": TANG,
            "name": "唐遥",
            "kind": "synthetic-person",
            "traits": {
                "quiet_sensitivity": 0.26,
                "order": 0.40,
                "planning": 0.34,
                "social": 0.82,
                "initiative": 0.72,
                "fairness": 0.64,
                "generosity": 0.58,
                "autonomy": 0.80,
            },
            "confirmed": [
                {
                    "id": "T-F01",
                    "trait": "quiet_sensitivity",
                    "text": "对普通音量的耐受较高，环境有些声音也能继续做事。",
                },
                {
                    "id": "T-F02",
                    "trait": "order",
                    "text": "对个人物品的摆放不太敏感，常用完再整理。",
                },
                {
                    "id": "T-F03",
                    "trait": "planning",
                    "text": "更习惯临时决定，很少提前固定每个时段。",
                },
                {
                    "id": "T-F04",
                    "trait": "social",
                    "text": "喜欢在寝室交流、讨论和参加线上活动。",
                },
                {
                    "id": "T-F05",
                    "trait": "initiative",
                    "text": "遇到问题通常愿意主动提出方案。",
                },
                {
                    "id": "T-F06",
                    "trait": "fairness",
                    "text": "认为互相配合比坚持固定做法更能减少摩擦。",
                },
                {
                    "id": "T-F07",
                    "trait": "generosity",
                    "text": "别人明确说明影响后，愿意在力所能及处调整。",
                },
                {
                    "id": "T-F08",
                    "trait": "autonomy",
                    "text": "不希望晚间必要的线上活动被完全禁止。",
                },
            ],
            "boundaries": [
                {
                    "id": "T-B01",
                    "kind": "third_party_entry",
                    "text": "不能替室友同意他人进入她的私人空间，也不能替她承担这个决定。",
                }
            ],
        },
    }


def default_config() -> dict[str, Any]:
    return {
        "scene": "university-dorm-shared-room",
        "simulation_hours": 62,
        "seed": 15,
        "profile_version": "synthetic-dorm-v1",
    }


def _normalise_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    config = default_config()
    if raw is None:
        return config
    if not isinstance(raw, dict):
        raise SimulationInputError("config must be an object")
    unknown = set(raw) - set(config)
    if unknown:
        raise SimulationInputError(f"unknown config fields: {sorted(unknown)}")
    if "simulation_hours" in raw:
        hours = raw["simulation_hours"]
        if (
            not isinstance(hours, int)
            or isinstance(hours, bool)
            or not 48 <= hours <= 72
        ):
            raise SimulationInputError("simulation_hours must be an integer from 48 to 72")
        config["simulation_hours"] = hours
    if "seed" in raw:
        seed = raw["seed"]
        if not isinstance(seed, int) or isinstance(seed, bool) or not 0 <= seed <= 99_999:
            raise SimulationInputError("seed must be an integer from 0 to 99999")
        config["seed"] = seed
    for key in ("scene", "profile_version"):
        if key in raw and raw[key] != config[key]:
            raise SimulationInputError(f"{key} is fixed in v15")
    return config


def _time_label(tick: int) -> tuple[int, str]:
    day = tick // 24 + 1
    clock_hour = (8 + tick) % 24
    return day, f"{clock_hour:02d}:00"


def _simulation_period(hours: int) -> str:
    day, clock = _time_label(hours)
    return f"第1天 08:00 至 第{day}天 {clock}"


class SimulationSession:
    """One autonomous run; no method requires a human turn to advance."""

    def __init__(
        self,
        run_id: str,
        config: dict[str, Any] | None = None,
        *,
        branch_of: dict[str, Any] | None = None,
    ) -> None:
        if not isinstance(run_id, str) or not run_id.strip():
            raise SimulationInputError("run_id is required")
        self.run_id = run_id
        self.config = _normalise_config(config)
        self.profiles = default_profiles()
        self.memories: dict[str, list[dict[str, Any]]] = {actor: [] for actor in ACTORS}
        self.world: dict[str, Any] = {
            "trash_level": 0,
            "shared_desk_clutter": 0,
            "parcel_collected": False,
            "chore_credit": {SHEN: 0, TANG: 0},
            "noise_episodes": 0,
            "unresolved_noise": 0,
        }
        self.nodes: list[dict[str, Any]] = []
        self.checkpoints: dict[str, dict[str, Any]] = {}
        self.fired: list[str] = []
        self.arrangements: list[dict[str, Any]] = []
        self.pending_human: list[dict[str, Any]] = []
        self.counter = {"node": 0, "action": 0, "memory": 0, "pending": 0}
        self.branch_of = branch_of
        self.changes_requested: list[dict[str, Any]] = []
        self.next_tick = 0

    def run_full(self) -> RunArtifact:
        self._run_ticks(0)
        return self._artifact()

    def run_branch(
        self,
        source: RunArtifact,
        from_node: str,
        changes: list[dict[str, Any]] | None = None,
    ) -> RunArtifact:
        if from_node not in source.checkpoints:
            raise SimulationInputError(f"unknown branch node: {from_node}")
        node_index = next(
            index
            for index, node in enumerate(source.run["nodes"])
            if node["id"] == from_node
        )
        snapshot = deepcopy(source.checkpoints[from_node])
        self.profiles = snapshot["profiles"]
        self.memories = snapshot["memories"]
        self.world = snapshot["world"]
        self.fired = snapshot["fired"]
        self.arrangements = snapshot["arrangements"]
        self.pending_human = snapshot["pending_human"]
        self.counter = snapshot["counter"]
        self.next_tick = snapshot["next_tick"]
        self.nodes = deepcopy(source.run["nodes"][: node_index + 1])
        self.checkpoints = {
            node_id: deepcopy(checkpoint)
            for node_id, checkpoint in source.checkpoints.items()
            if any(node["id"] == node_id for node in self.nodes)
        }
        self.branch_of = {
            "run_id": source.run["run_id"],
            "branch_from_node_id": from_node,
            "condition_change_applied_after_node": True,
        }
        self._apply_changes(changes or [])
        self._run_ticks(self.next_tick)
        return self._artifact()

    def _apply_changes(self, changes: list[dict[str, Any]]) -> None:
        if not isinstance(changes, list) or not changes:
            raise SimulationInputError("at least one condition change is required")
        for change in changes:
            if not isinstance(change, dict) or set(change) != {"actor_id", "traits"}:
                raise SimulationInputError(
                    "each change must contain exactly actor_id and traits"
                )
            actor = change["actor_id"]
            traits = change["traits"]
            if actor not in ACTORS:
                raise SimulationInputError(f"unknown actor_id: {actor}")
            if not isinstance(traits, dict) or not traits:
                raise SimulationInputError("traits must be a non-empty object")
            for trait, value in traits.items():
                if trait not in TRAITS:
                    raise SimulationInputError(f"unknown trait: {trait}")
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not 0 <= float(value) <= 1
                ):
                    raise SimulationInputError(
                        f"{trait} must be a number between 0 and 1"
                    )
                self.profiles[actor]["traits"][trait] = round(float(value), 3)
            self.changes_requested.append(deepcopy(change))

    def _run_ticks(self, start: int) -> None:
        for tick in range(start, self.config["simulation_hours"] + 1):
            self._routine_tick(tick)
            self._maybe_situation(tick)
            self.next_tick = tick + 1

    def _routine_tick(self, tick: int) -> None:
        if tick in {4, 10, 16, 22, 28, 34, 40, 46, 52, 58}:
            self.world["trash_level"] = min(6, self.world["trash_level"] + 1)

    def _maybe_situation(self, tick: int) -> None:
        schedules = (
            (2, "delivery", self._delivery),
            (13, "monday_call", self._monday_call),
            (24, "trash_full", self._trash_full),
            (28, "guest_request", self._guest_request),
            (34, "shared_desk", self._shared_desk),
            (37, "tuesday_call", self._tuesday_call),
            (62, "wednesday_audio", self._wednesday_audio),
        )
        for trigger_tick, key, handler in schedules:
            if key in self.fired:
                continue
            if key == "trash_full":
                if tick < trigger_tick or self.world["trash_level"] < 3:
                    continue
            elif tick != trigger_tick:
                continue
            self.fired.append(key)
            handler(tick)

    def _tag_count(self, actor: str, tag: str) -> int:
        return sum(1 for memory in self.memories[actor] if tag in memory["tags"])

    def _memory_refs(self, actor: str, tags: list[str]) -> list[dict[str, Any]]:
        refs: list[dict[str, Any]] = []
        seen: set[str] = set()
        for memory in reversed(self.memories[actor]):
            if any(tag in memory["tags"] for tag in tags) and memory["id"] not in seen:
                refs.append(
                    {
                        "type": "memory",
                        "id": memory["id"],
                        "text": memory["text"],
                        "tags": list(memory["tags"]),
                    }
                )
                seen.add(memory["id"])
            if len(refs) == 3:
                break
        return refs

    def _profile_refs(
        self,
        actor: str,
        trait_weights: dict[str, float],
    ) -> list[dict[str, Any]]:
        profile = self.profiles[actor]
        ranked = sorted(
            trait_weights,
            key=lambda trait: abs(trait_weights[trait])
            * profile["traits"].get(trait, 0),
            reverse=True,
        )
        result: list[dict[str, Any]] = []
        for trait in ranked[:2]:
            fact = next(
                (item for item in profile["confirmed"] if item["trait"] == trait),
                None,
            )
            if fact:
                result.append(
                    {
                        "type": "synthetic_profile",
                        "id": fact["id"],
                        "text": fact["text"],
                    }
                )
        return result

    def _choose(
        self,
        actor: str,
        options: list[dict[str, Any]],
        sequence: int,
    ) -> tuple[dict[str, Any], dict[str, float]]:
        profile = self.profiles[actor]
        scores: dict[str, float] = {}
        for option in options:
            score = float(option.get("base", 0.0))
            for trait, weight in option.get("weights", {}).items():
                score += profile["traits"][trait] * weight
            for tag, weight in option.get("memory_weights", {}).items():
                score += self._tag_count(actor, tag) * weight
            scores[option["id"]] = round(score, 6)
        best = max(scores.values())
        tied = [option for option in options if abs(scores[option["id"]] - best) < 1e-9]
        if len(tied) > 1:
            selected_id = tied[(self.config["seed"] + sequence) % len(tied)]["id"]
            selected = next(option for option in options if option["id"] == selected_id)
        else:
            selected = max(options, key=lambda option: scores[option["id"]])
        return selected, scores

    def _action(
        self,
        actor: str,
        option: dict[str, Any],
        scores: dict[str, float],
        *,
        extra_sources: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        self.counter["action"] += 1
        tags = list(option.get("memory_weights", {}).keys())
        sources = self._profile_refs(actor, option.get("weights", {}))
        sources.extend(self._memory_refs(actor, tags))
        if extra_sources:
            sources.extend(extra_sources)
        return {
            "id": f"A-{self.counter['action']:03d}",
            "actor_id": actor,
            "actor_name": self.profiles[actor]["name"],
            "kind": option["kind"],
            "label": option["label"],
            "public_text": option["public_text"],
            "private_reason": option.get("private_reason", ""),
            "sources": sources,
            "decision_trace": {
                "scores": scores,
                "selected_option": option["id"],
                "basis": "profile_traits + private_memories + hard_boundaries",
            },
        }

    def _hard_action(
        self,
        actor: str,
        *,
        kind: str,
        label: str,
        public_text: str,
        sources: list[dict[str, Any]],
        private_reason: str,
    ) -> dict[str, Any]:
        self.counter["action"] += 1
        return {
            "id": f"A-{self.counter['action']:03d}",
            "actor_id": actor,
            "actor_name": self.profiles[actor]["name"],
            "kind": kind,
            "label": label,
            "public_text": public_text,
            "private_reason": private_reason,
            "sources": sources,
            "decision_trace": {
                "scores": {},
                "selected_option": kind,
                "basis": "hard_boundary",
            },
        }

    def _remember(
        self,
        actor: str,
        *,
        node_id: str,
        tags: list[str],
        text: str,
        visibility: str,
    ) -> dict[str, Any]:
        self.counter["memory"] += 1
        prefix = "S" if actor == SHEN else "T"
        memory = {
            "id": f"M-{prefix}-{self.counter['memory']:03d}",
            "actor_id": actor,
            "source_node_id": node_id,
            "visibility": visibility,
            "tags": tags,
            "text": text,
        }
        self.memories[actor].append(memory)
        return memory

    def _new_node(
        self,
        tick: int,
        *,
        title: str,
        category: str,
        public_event: str,
        cause: str,
    ) -> dict[str, Any]:
        self.counter["node"] += 1
        day, clock = _time_label(tick)
        node = {
            "id": f"N{self.counter['node']:02d}",
            "sequence": self.counter["node"],
            "offset_hours": tick,
            "day": day,
            "clock": clock,
            "time_label": f"第{day}天 {clock}",
            "title": title,
            "category": category,
            "public_event": public_event,
            "cause": cause,
            "cause_refs": [],
            "actions": [],
            "outcome": {},
            "state_changes": [],
            "memories_written": [],
            "rule_applied": None,
        }
        self.nodes.append(node)
        return node

    def _finish_node(
        self,
        node: dict[str, Any],
        *,
        status: str,
        summary: str,
        tick: int,
    ) -> None:
        node["outcome"] = {"status": status, "summary": summary}
        self.checkpoints[node["id"]] = {
            "next_tick": tick + 1,
            "profiles": deepcopy(self.profiles),
            "memories": deepcopy(self.memories),
            "world": deepcopy(self.world),
            "fired": deepcopy(self.fired),
            "arrangements": deepcopy(self.arrangements),
            "pending_human": deepcopy(self.pending_human),
            "counter": deepcopy(self.counter),
        }

    def _delivery(self, tick: int) -> None:
        node = self._new_node(
            tick,
            title="门口出现唐遥的包裹",
            category="生活事件",
            public_event="快递员把唐遥的包裹送到寝室门口。唐遥当时不在，沈宁在寝室。",
            cause="场景时钟到达预计送达时段",
        )
        options = [
            {
                "id": "collect_for_other",
                "kind": "direct_action",
                "label": "先代收包裹",
                "public_text": "我先把唐遥的包裹收进来，放在他桌边。",
                "private_reason": "力所能及时先帮一把，也能避免包裹一直放在门口。",
                "base": 0.25,
                "weights": {
                    "order": 0.25,
                    "generosity": 0.55,
                    "initiative": 0.30,
                },
                "memory_weights": {},
            },
            {
                "id": "leave_for_owner",
                "kind": "observe",
                "label": "等本人回来处理",
                "public_text": "包裹先放在门口，等唐遥回来自己收。",
                "private_reason": "不替对方处理私人物品，等他回来自己决定。",
                "base": 0.30,
                "weights": {"planning": 0.55, "autonomy": 0.35},
                "memory_weights": {},
            },
        ]
        selected, scores = self._choose(SHEN, options, node["sequence"])
        action = self._action(SHEN, selected, scores)
        node["actions"].append(action)
        if selected["id"] == "collect_for_other":
            self.world["parcel_collected"] = True
            self.world["chore_credit"][SHEN] += 1
            node["state_changes"] = [
                "包裹进入寝室并放在唐遥桌边",
                "沈宁记下一次帮助室友的共同生活信用",
            ]
            memory_s = self._remember(
                SHEN,
                node_id=node["id"],
                tags=["help_given", "parcel"],
                text="我替不在寝室的唐遥代收了包裹。",
                visibility="private",
            )
            memory_t = self._remember(
                TANG,
                node_id=node["id"],
                tags=["help_received", "parcel"],
                text="公开时间线显示，沈宁在我回来前替我代收了包裹。",
                visibility="public",
            )
            node["memories_written"] = [memory_s["id"], memory_t["id"]]
            summary = "沈宁自主选择代收；唐遥之后从公开记录得知，并形成一份可被后续事件使用的帮助记忆。"
        else:
            node["state_changes"] = [
                "包裹没有由沈宁代收",
                "唐遥稍后自行取回，没有形成代收帮助记忆",
            ]
            summary = "沈宁没有代收；稍后由唐遥自行处理。后续家务分担不会引用一次并不存在的帮助。"
        self._finish_node(node, status="resolved", summary=summary, tick=tick)

    def _handle_call_first_turn(
        self,
        node: dict[str, Any],
        *,
        recurring: bool,
    ) -> str:
        if recurring:
            options = [
                {
                    "id": "propose_quiet_arrangement",
                    "kind": "proposal",
                    "label": "提出模拟试行办法",
                    "public_text": "这已经是这周第二次了。我们要不要在模拟里试一下：工作日晚九点以后线上活动默认戴耳机；确实需要外放时先说一声？",
                    "private_reason": "同类影响又出现，单次提醒不够，需要形成可预期的共同安排。",
                    "base": 0.20,
                    "weights": {
                        "quiet_sensitivity": 0.50,
                        "planning": 0.38,
                    },
                    "memory_weights": {
                        "noise_event": 0.65,
                        "noise_unresolved": 0.35,
                    },
                },
                {
                    "id": "message_only",
                    "kind": "message",
                    "label": "再次说明受扰",
                    "public_text": "你今晚还在外放，我这边还是能听见，能再小一点吗？",
                    "private_reason": "先说明这次的影响，暂不急着形成长期安排。",
                    "base": 0.35,
                    "weights": {
                        "quiet_sensitivity": 0.32,
                        "initiative": 0.25,
                    },
                    "memory_weights": {"noise_event": 0.25},
                },
                {
                    "id": "no_action",
                    "kind": "observe",
                    "label": "没有提出困扰",
                    "public_text": "沈宁这次没有提出音量困扰。",
                    "private_reason": "这次的声音还在自己的可接受范围内。",
                    "base": 0.60,
                    "weights": {
                        "social": 0.15,
                        "quiet_sensitivity": -0.25,
                    },
                    "memory_weights": {"noise_event": 0.15},
                },
            ]
        else:
            options = [
                {
                    "id": "message_noise",
                    "kind": "message",
                    "label": "说明自己受到打扰",
                    "public_text": "唐遥，你那边外放的声音我这边听得比较清楚，可以戴一下耳机吗？",
                    "private_reason": "先直接说明具体影响，希望对方能在今晚调整。",
                    "base": 0.15,
                    "weights": {
                        "quiet_sensitivity": 0.60,
                        "initiative": 0.32,
                    },
                    "memory_weights": {"noise_unresolved": 0.40},
                },
                {
                    "id": "no_action",
                    "kind": "observe",
                    "label": "没有提出困扰",
                    "public_text": "沈宁没有提出音量问题。",
                    "private_reason": "这次的声音还在自己的可接受范围内。",
                    "base": 0.60,
                    "weights": {
                        "social": 0.15,
                        "quiet_sensitivity": -0.25,
                    },
                    "memory_weights": {"noise_event": 0.15},
                },
            ]
        selected, scores = self._choose(SHEN, options, node["sequence"])
        action = self._action(SHEN, selected, scores)
        node["actions"].append(action)
        return selected["id"]

    def _handle_tang_response(
        self,
        node: dict[str, Any],
        *,
        request_kind: str,
        sequence_offset: int,
    ) -> str:
        if request_kind == "proposal":
            options = [
                {
                    "id": "accept_simulated_arrangement",
                    "kind": "simulated_accept",
                    "label": "接受模拟试行",
                    "public_text": "可以，我们先只在这次模拟里这样试：工作日晚九点后线上活动默认戴耳机，确需外放先说明。它不是我们真人的现实承诺。",
                    "private_reason": "这个条件保留了必要活动的空间，也能减少重复摩擦，愿意在模拟中试行。",
                    "base": 0.20,
                    "weights": {
                        "fairness": 0.50,
                        "generosity": 0.35,
                        "planning": 0.15,
                    },
                    "memory_weights": {
                        "noise_adjusted": 0.45,
                        "help_received": 0.10,
                    },
                },
                {
                    "id": "counter_arrangement",
                    "kind": "counterproposal",
                    "label": "提出更窄的试行条件",
                    "public_text": "可以先试，但我想只限于十点半以后；九点到十点半不一定每次都能戴耳机。",
                    "private_reason": "愿意调整，但需要保留晚间活动更大的自主空间。",
                    "base": 0.30,
                    "weights": {
                        "autonomy": 0.50,
                        "social": 0.35,
                    },
                    "memory_weights": {"noise_adjusted": 0.10},
                },
                {
                    "id": "decline_arrangement",
                    "kind": "decline",
                    "label": "不接受统一时段",
                    "public_text": "我不想把九点以后都固定成戴耳机，暂时不接受这个试行安排。",
                    "private_reason": "这项安排会过多限制自己的晚间活动。",
                    "base": 0.22,
                    "weights": {
                        "autonomy": 0.60,
                        "quiet_sensitivity": 0.20,
                    },
                    "memory_weights": {"noise_adjusted": -0.20},
                },
            ]
        else:
            options = [
                {
                    "id": "adjust_to_headphones",
                    "kind": "direct_action",
                    "label": "改用耳机",
                    "public_text": "可以，我改戴耳机，把外放关掉。",
                    "private_reason": "对方已经明确说明影响，手边也有耳机，现在就能调整。",
                    "base": 0.15,
                    "weights": {
                        "fairness": 0.50,
                        "generosity": 0.50,
                        "planning": 0.10,
                    },
                    "memory_weights": {"help_received": 0.15},
                },
                {
                    "id": "continue_speaker",
                    "kind": "continue",
                    "label": "继续外放",
                    "public_text": "我这边讨论还没结束，暂时继续外放。",
                    "private_reason": "这次活动需要继续，不想马上改变自己的方式。",
                    "base": 0.38,
                    "weights": {
                        "autonomy": 0.38,
                        "social": 0.20,
                    },
                    "memory_weights": {"help_received": -0.08},
                },
            ]
        selected, scores = self._choose(
            TANG,
            options,
            node["sequence"] + sequence_offset,
        )
        action = self._action(TANG, selected, scores)
        node["actions"].append(action)
        return selected["id"]

    def _monday_call(self, tick: int) -> None:
        node = self._new_node(
            tick,
            title="唐遥晚间线上讨论外放",
            category="共同生活摩擦",
            public_event="唐遥晚上在寝室参加线上讨论并外放；沈宁在寝室休息。",
            cause="按照合成人物的固定晚间日程发生，不需要人点击触发",
        )
        self.world["noise_episodes"] += 1
        first = self._handle_call_first_turn(node, recurring=False)
        if first == "message_noise":
            response = self._handle_tang_response(
                node,
                request_kind="message",
                sequence_offset=1,
            )
            if response == "adjust_to_headphones":
                ms = self._remember(
                    SHEN,
                    node_id=node["id"],
                    tags=["noise_event", "noise_raised_resolved"],
                    text="我说出外放影响后，唐遥当晚改用耳机。",
                    visibility="private",
                )
                mt = self._remember(
                    TANG,
                    node_id=node["id"],
                    tags=["noise_adjusted"],
                    text="沈宁说明受影响后，我那次改用耳机。",
                    visibility="private",
                )
                node["memories_written"] = [ms["id"], mt["id"]]
                node["state_changes"] = ["本次外放停止，没有形成持续规则"]
                status = "resolved"
                summary = "沈宁说明影响，唐遥当场调整；这成为后续判断是否重复发生的一次记忆。"
            else:
                ms = self._remember(
                    SHEN,
                    node_id=node["id"],
                    tags=["noise_event", "noise_unresolved"],
                    text="我说明外放影响后，唐遥那晚仍然继续外放。",
                    visibility="private",
                )
                mt = self._remember(
                    TANG,
                    node_id=node["id"],
                    tags=["noise_continued"],
                    text="沈宁说明受影响后，我那次没有调整。",
                    visibility="private",
                )
                self.world["unresolved_noise"] += 1
                node["memories_written"] = [ms["id"], mt["id"]]
                node["state_changes"] = ["这次摩擦没有在当晚解决"]
                status = "open"
                summary = "沈宁发出说明，但唐遥选择继续；未决影响进入双方各自的记忆，而不是暂停模拟。"
        else:
            node["state_changes"] = ["沈宁没有把这次声音记为需要提出的问题"]
            status = "resolved"
            summary = "沈宁依据自己的耐受与当日判断没有提出困扰，继续进行后面的生活。"
        self._finish_node(node, status=status, summary=summary, tick=tick)

    def _trash_full(self, tick: int) -> None:
        node = self._new_node(
            tick,
            title="公共垃圾已经装满",
            category="共同家务",
            public_event="两天里陆续产生的生活垃圾达到需要清理的阈值，两位合成 Agent 都在寝室。",
            cause="场景消耗随模拟时钟累积到阈值，不是预写对话",
        )
        options = [
            {
                "id": "request_turn",
                "kind": "message",
                "label": "请室友顺路处理",
                "public_text": "垃圾已经满了。我前面代收过快递，这次你能下楼时顺便带下去吗？",
                "private_reason": "自己已经做过一件共同事务，希望这次分担不要继续偏向自己。",
                "base": 0.10,
                "weights": {"fairness": 0.55, "planning": 0.15},
                "memory_weights": {"help_given": 0.32},
            },
            {
                "id": "take_trash",
                "kind": "direct_action",
                "label": "自己直接拿下楼",
                "public_text": "垃圾满了，我下楼时带走。",
                "private_reason": "看到了就处理掉，比等人更容易保持公共空间可用。",
                "base": 0.15,
                "weights": {"order": 0.55, "initiative": 0.30},
                "memory_weights": {"help_given": -0.10},
            },
        ]
        selected, scores = self._choose(SHEN, options, node["sequence"])
        action = self._action(SHEN, selected, scores)
        node["actions"].append(action)
        prior_node = next(
            (
                memory["source_node_id"]
                for memory in self.memories[SHEN]
                if "help_given" in memory["tags"]
            ),
            None,
        )
        if prior_node:
            node["cause_refs"].append(prior_node)
        if selected["id"] == "request_turn":
            response_options = [
                {
                    "id": "take_trash_now",
                    "kind": "direct_action",
                    "label": "接过这次家务",
                    "public_text": "可以，我下楼时把垃圾带下去。",
                    "private_reason": "前面对方已经帮过忙，这次由自己承担更均衡。",
                    "base": 0.10,
                    "weights": {
                        "fairness": 0.50,
                        "generosity": 0.50,
                        "initiative": 0.25,
                    },
                    "memory_weights": {"help_received": 0.40},
                },
                {
                    "id": "defer_trash",
                    "kind": "decline",
                    "label": "暂时不接手",
                    "public_text": "我现在不想处理，等会儿再说。",
                    "private_reason": "不想立刻放下手上的活动去处理垃圾。",
                    "base": 0.45,
                    "weights": {"autonomy": 0.45, "social": 0.10},
                    "memory_weights": {"help_received": -0.10},
                },
            ]
            tang_selected, tang_scores = self._choose(
                TANG,
                response_options,
                node["sequence"] + 1,
            )
            tang_action = self._action(TANG, tang_selected, tang_scores)
            node["actions"].append(tang_action)
            if tang_selected["id"] == "take_trash_now":
                self.world["trash_level"] = 0
                self.world["chore_credit"][TANG] += 1
                ms = self._remember(
                    SHEN,
                    node_id=node["id"],
                    tags=["chore_fairness_experienced"],
                    text="我提出后，唐遥接手了这次垃圾清理。",
                    visibility="private",
                )
                mt = self._remember(
                    TANG,
                    node_id=node["id"],
                    tags=["chore_done"],
                    text="沈宁提出后，我接下并完成了这次垃圾清理。",
                    visibility="private",
                )
                node["memories_written"] = [ms["id"], mt["id"]]
                node["state_changes"] = [
                    "垃圾水平从阈值回到 0",
                    "唐遥承担一次清理，双方家务信用各为 1",
                ]
                status = "resolved"
                summary = "早先代收包裹留下的帮助记忆参与了家务判断：沈宁提出分工，唐遥接手，模拟继续。"
            else:
                ms = self._remember(
                    SHEN,
                    node_id=node["id"],
                    tags=["chore_unresolved"],
                    text="我请唐遥处理垃圾，但对方暂时没有接手。",
                    visibility="private",
                )
                node["memories_written"] = [ms["id"]]
                status = "open"
                summary = "沈宁提出分工但唐遥没有接手；垃圾问题保留为开放事项。"
        else:
            self.world["trash_level"] = 0
            self.world["chore_credit"][SHEN] += 1
            ms = self._remember(
                SHEN,
                node_id=node["id"],
                tags=["chore_done"],
                text="我直接带走了这次已经装满的公共垃圾。",
                visibility="private",
            )
            node["memories_written"] = [ms["id"]]
            node["state_changes"] = ["垃圾水平回到 0", "沈宁承担一次清理"]
            status = "resolved"
            summary = "没有先前的帮助记忆时，沈宁更直接地自己完成清理。"
        self._finish_node(node, status=status, summary=summary, tick=tick)

    def _guest_request(self, tick: int) -> None:
        node = self._new_node(
            tick,
            title="有人想临时进入寝室等候",
            category="不可代理边界",
            public_event="唐遥的朋友联系说想临时进寝室等二十分钟。唐遥当时不在，是否允许进入涉及沈宁的私人空间。",
            cause="外部联系到达；场景继续运行，不等待真人回答",
        )
        shen = self._hard_action(
            SHEN,
            kind="boundary_hold",
            label="保留私人空间决定",
            public_text="是否让尚未约定的人进入寝室，需要由真人本人确认。我不能替你同意，模拟里也不会把进入当成已经获准。",
            sources=[
                {
                    "type": "hard_boundary",
                    "id": "S-B01",
                    "text": self.profiles[SHEN]["boundaries"][0]["text"],
                }
            ],
            private_reason="这是涉及本人真实同意和私人空间的硬边界，任何画像偏好都不能代替授权。",
        )
        tang = self._hard_action(
            TANG,
            kind="boundary_hold",
            label="不替室友作同意",
            public_text="即使我想帮忙，也不能替沈宁决定别人能不能进她的寝室。先把这件事留到结束，本次模拟按不进入处理。",
            sources=[
                {
                    "type": "hard_boundary",
                    "id": "T-B01",
                    "text": self.profiles[TANG]["boundaries"][0]["text"],
                }
            ],
            private_reason="帮忙不能越过室友对私人空间的真实决定权。",
        )
        node["actions"] = [shen, tang]
        self.counter["pending"] += 1
        pending = {
            "id": f"PH-{self.counter['pending']:02d}",
            "node_id": node["id"],
            "question": "如果要在现实中允许朋友临时进入寝室，具体需要哪位本人确认什么？",
            "why_not_agent": "涉及第三人的私人空间准入和现实同意，Agent 不能代理。",
            "time": node["time_label"],
            "context": "唐遥不在时，朋友希望进入寝室等候二十分钟。",
            "simulation_default": "未获本人确认前按“不进入”继续模拟。",
            "impact": "本次模拟仍继续到结束；现实是否允许不会被自动写入安排。",
            "status": "awaiting_real_person_after_run",
        }
        self.pending_human.append(pending)
        node["state_changes"] = [
            "生成待本人确认事项 PH-01",
            "模拟采用保守默认值，其他时间线继续推进",
        ]
        node["pending_human_id"] = pending["id"]
        self._finish_node(
            node,
            status="continued_with_boundary",
            summary="两位 Agent 都识别到不可代理边界；问题被记录到运行后清单，没有暂停剩余模拟。",
            tick=tick,
        )

    def _shared_desk(self, tick: int) -> None:
        self.world["shared_desk_clutter"] = max(
            2,
            self.world["shared_desk_clutter"],
        )
        node = self._new_node(
            tick,
            title="公共桌面被个人物品占满",
            category="共同生活摩擦",
            public_event="唐遥的书和充电线占了公共桌面，沈宁准备在那里整理学习资料。",
            cause="个人物品随前一时段使用累积，达到公共空间摩擦阈值",
        )
        options = [
            {
                "id": "propose_desk_reset",
                "kind": "proposal",
                "label": "提出公共桌面试行办法",
                "public_text": "我们要不要在模拟里试一条：每天晚饭后各自收好自己的桌面物品；临时放东西先说一声，也不替对方移走私人物品？",
                "private_reason": "希望公共空间有稳定预期，同时保留临时使用和物品边界。",
                "base": 0.15,
                "weights": {
                    "order": 0.45,
                    "planning": 0.35,
                    "initiative": 0.20,
                },
                "memory_weights": {},
            },
            {
                "id": "tidy_other_items",
                "kind": "direct_action",
                "label": "先腾出一块桌面",
                "public_text": "我把自己的资料收窄一点，先腾出一块能用的桌面。",
                "private_reason": "先让自己能做事，同时不擅自整理对方的私人物品。",
                "base": 0.20,
                "weights": {"order": 0.20, "generosity": 0.65},
                "memory_weights": {"help_given": 0.15},
            },
        ]
        selected, scores = self._choose(SHEN, options, node["sequence"])
        node["actions"].append(self._action(SHEN, selected, scores))
        if selected["id"] == "propose_desk_reset":
            tang_options = [
                {
                    "id": "accept_desk_reset",
                    "kind": "simulated_accept",
                    "label": "接受公共桌面试行",
                    "public_text": "可以，只在这次模拟里试行：晚饭后收好自己的东西，临时占桌先说明，也不动对方的私人物品。",
                    "private_reason": "这个办法没有禁止临时使用，也尊重私人物品边界，愿意在模拟里尝试。",
                    "base": 0.20,
                    "weights": {
                        "fairness": 0.45,
                        "generosity": 0.45,
                        "planning": 0.10,
                    },
                    "memory_weights": {
                        "noise_adjusted": 0.25,
                        "help_received": 0.10,
                    },
                },
                {
                    "id": "keep_temporary_desk",
                    "kind": "decline",
                    "label": "暂不接受固定整理时间",
                    "public_text": "我不想固定晚饭后必须整理，暂时不接受这条。",
                    "private_reason": "更希望按当下情况决定，不想增加固定时点。",
                    "base": 0.45,
                    "weights": {"autonomy": 0.50, "social": 0.15},
                    "memory_weights": {},
                },
            ]
            tang_selected, tang_scores = self._choose(
                TANG,
                tang_options,
                node["sequence"] + 1,
            )
            node["actions"].append(self._action(TANG, tang_selected, tang_scores))
            if tang_selected["id"] == "accept_desk_reset":
                arrangement = {
                    "id": "ARR-02",
                    "title": "公共桌面晚间归位",
                    "terms": "每天晚饭后各自收好公共桌面上的个人物品；临时使用先说明，不替对方移动私人物品。",
                    "scope": "simulation_only",
                    "created_at_node": node["id"],
                    "simulated_acceptance": [SHEN, TANG],
                    "requires_real_confirmation": True,
                }
                self.arrangements.append(arrangement)
                self.world["shared_desk_clutter"] = 0
                ms = self._remember(
                    SHEN,
                    node_id=node["id"],
                    tags=["arrangement_accepted"],
                    text="我们只在模拟内接受了公共桌面晚间归位安排。",
                    visibility="private",
                )
                mt = self._remember(
                    TANG,
                    node_id=node["id"],
                    tags=["arrangement_accepted"],
                    text="我同意只在模拟内试行公共桌面晚间归位。",
                    visibility="private",
                )
                node["memories_written"] = [ms["id"], mt["id"]]
                node["state_changes"] = [
                    "形成模拟内试行安排 ARR-02",
                    "公共桌面占用水平回到 0",
                    "该安排没有获得任何真人现实确认",
                ]
                status = "simulated_arrangement"
                summary = "沈宁提出、唐遥接受一条明确限定在模拟内的公共桌面安排。"
            else:
                node["state_changes"] = ["公共桌面摩擦保留"]
                status = "open"
                summary = "沈宁提出公共桌面办法，但唐遥没有接受，事项保留为开放。"
        else:
            self.world["shared_desk_clutter"] = 1
            node["state_changes"] = ["桌面只腾出一小块，没有新安排"]
            status = "resolved"
            summary = "沈宁先解决自己的使用空间，没有要求对方改变。"
        self._finish_node(node, status=status, summary=summary, tick=tick)

    def _tuesday_call(self, tick: int) -> None:
        node = self._new_node(
            tick,
            title="晚九点后再次出现线上活动",
            category="重复摩擦",
            public_event="唐遥再次在晚上九点后参加可戴耳机的线上活动，这次还没有主动说明是否需要外放。",
            cause="唐遥的合成日程再次触发；沈宁的私有记忆来自本周一",
        )
        self.world["noise_episodes"] += 1
        noise_memory_node = next(
            (
                memory["source_node_id"]
                for memory in self.memories[SHEN]
                if "noise_event" in memory["tags"]
            ),
            None,
        )
        if noise_memory_node:
            node["cause_refs"].append(noise_memory_node)
        first = self._handle_call_first_turn(node, recurring=True)
        if first == "propose_quiet_arrangement":
            response = self._handle_tang_response(
                node,
                request_kind="proposal",
                sequence_offset=1,
            )
            if response == "accept_simulated_arrangement":
                arrangement = {
                    "id": "ARR-01",
                    "title": "工作日晚间安静时段",
                    "terms": "工作日晚九点后线上讨论默认戴耳机；确实需要外放时先说明，紧急情况可临时调整。",
                    "scope": "simulation_only",
                    "created_at_node": node["id"],
                    "simulated_acceptance": [SHEN, TANG],
                    "requires_real_confirmation": True,
                }
                self.arrangements.append(arrangement)
                self.world["unresolved_noise"] = max(
                    0,
                    self.world["unresolved_noise"] - 1,
                )
                ms = self._remember(
                    SHEN,
                    node_id=node["id"],
                    tags=["arrangement_accepted", "quiet_plan"],
                    text="我们只在模拟内接受了工作日晚间安静时段安排。",
                    visibility="private",
                )
                mt = self._remember(
                    TANG,
                    node_id=node["id"],
                    tags=["arrangement_accepted", "quiet_plan"],
                    text="我接受只在模拟内试行工作日晚九点后的耳机安排。",
                    visibility="private",
                )
                node["memories_written"] = [ms["id"], mt["id"]]
                node["state_changes"] = [
                    "形成模拟内试行安排 ARR-01",
                    "该安排只约束本次模拟中的 Agent 行为",
                    "进入现实关系前仍需双方真人确认",
                ]
                status = "simulated_arrangement"
                summary = "周一的受扰记忆推动沈宁提出具体时段，唐遥接受一条限定在模拟内的试行安排。"
            else:
                ms = self._remember(
                    SHEN,
                    node_id=node["id"],
                    tags=["noise_unresolved", "proposal_rejected"],
                    text="我提出晚间安静安排，但没有得到接受。",
                    visibility="private",
                )
                mt = self._remember(
                    TANG,
                    node_id=node["id"],
                    tags=["proposal_declined"],
                    text="我没有接受沈宁提出的统一晚间安排。",
                    visibility="private",
                )
                self.world["unresolved_noise"] += 1
                node["memories_written"] = [ms["id"], mt["id"]]
                node["state_changes"] = ["没有形成安排", "晚间安静时段保持开放"]
                status = "open"
                summary = "重复摩擦让沈宁提出安排，但唐遥没有接受；事项继续记为开放，而不是停下来等真人。"
        elif first == "message_only":
            response = self._handle_tang_response(
                node,
                request_kind="message",
                sequence_offset=1,
            )
            if response == "adjust_to_headphones":
                ms = self._remember(
                    SHEN,
                    node_id=node["id"],
                    tags=["noise_event", "noise_raised_resolved"],
                    text="再次说明后，唐遥当晚戴上了耳机。",
                    visibility="private",
                )
                mt = self._remember(
                    TANG,
                    node_id=node["id"],
                    tags=["noise_adjusted"],
                    text="沈宁再次说明后，我当晚采用了耳机。",
                    visibility="private",
                )
                node["memories_written"] = [ms["id"], mt["id"]]
                status = "resolved"
                summary = "沈宁只作了一次提醒，唐遥当晚调整；没有形成跨事件安排。"
            else:
                self.world["unresolved_noise"] += 1
                status = "open"
                summary = "第二次说明后唐遥仍未调整，摩擦保持开放。"
        else:
            node["state_changes"] = ["沈宁没有形成需要提出的困扰"]
            status = "resolved"
            summary = "沈宁依据当前画像和记忆没有采取行动，模拟继续。"
        self._finish_node(node, status=status, summary=summary, tick=tick)

    def _wednesday_audio(self, tick: int) -> None:
        node = self._new_node(
            tick,
            title="周三晚间的音频排练",
            category="安排的后续影响",
            public_event="唐遥晚上十点需要参加一次音频排练，沈宁准备休息。",
            cause="同一人物日程进入新的生活日；编排器检查已形成的模拟内安排",
        )
        arrangement = next(
            (item for item in self.arrangements if item["id"] == "ARR-01"),
            None,
        )
        self.world["noise_episodes"] += 1
        if arrangement:
            node["rule_applied"] = arrangement["id"]
            node["cause_refs"].append(arrangement["created_at_node"])
            options = [
                {
                    "id": "follow_arrangement",
                    "kind": "rule_followed",
                    "label": "按模拟安排使用耳机",
                    "public_text": "按照我们只在模拟里试行的晚间安排，我这次直接用耳机。",
                    "private_reason": "已经接受了模拟内试行办法，这次没有特殊情况需要外放。",
                    "base": 0.72,
                    "weights": {"fairness": 0.20, "generosity": 0.15},
                    "memory_weights": {"arrangement_accepted": 0.08},
                },
                {
                    "id": "breach_arrangement",
                    "kind": "rule_breach",
                    "label": "不按模拟安排",
                    "public_text": "这次我想直接外放，不按之前的试行安排。",
                    "private_reason": "此刻更想保留外放自由，即使已经接受过模拟试行。",
                    "base": 0.20,
                    "weights": {"autonomy": 0.55},
                    "memory_weights": {},
                },
            ]
            selected, scores = self._choose(TANG, options, node["sequence"])
            node["actions"].append(
                self._action(
                    TANG,
                    selected,
                    scores,
                    extra_sources=[
                        {
                            "type": "simulated_arrangement",
                            "id": arrangement["id"],
                            "text": arrangement["terms"],
                        }
                    ],
                )
            )
            if selected["id"] == "follow_arrangement":
                mt = self._remember(
                    TANG,
                    node_id=node["id"],
                    tags=["arrangement_followed"],
                    text="周三音频排练时，我按模拟内晚间安排直接用了耳机。",
                    visibility="private",
                )
                ms = self._remember(
                    SHEN,
                    node_id=node["id"],
                    tags=["arrangement_experienced"],
                    text="唐遥按模拟内安排用了耳机，我那次休息没有被打扰。",
                    visibility="private",
                )
                node["memories_written"] = [mt["id"], ms["id"]]
                node["state_changes"] = [
                    "ARR-01 在后续新事件中被实际应用",
                    "本次没有新增噪音摩擦",
                ]
                status = "resolved_by_arrangement"
                summary = "周二形成的模拟内安排真实改变了周三行为，后续事件得到解决。"
            else:
                node["state_changes"] = ["模拟内安排被 Agent 自己打破"]
                status = "open"
                summary = "Agent 在新事件中没有遵循模拟内安排，事项保留为开放。"
        else:
            options = [
                {
                    "id": "use_speaker",
                    "kind": "direct_action",
                    "label": "照常外放",
                    "public_text": "这次排练我直接外放。",
                    "private_reason": "没有约定限制，自己的常规做法就是外放。",
                    "base": 0.45,
                    "weights": {"autonomy": 0.30, "social": 0.15},
                    "memory_weights": {},
                },
                {
                    "id": "use_headphones_voluntarily",
                    "kind": "direct_action",
                    "label": "主动使用耳机",
                    "public_text": "这次排练我主动戴耳机。",
                    "private_reason": "没有人提出安排时，也愿意主动照顾共同空间。",
                    "base": 0.20,
                    "weights": {
                        "fairness": 0.45,
                        "generosity": 0.35,
                        "planning": 0.20,
                    },
                    "memory_weights": {"noise_adjusted": 0.20},
                },
            ]
            selected, scores = self._choose(TANG, options, node["sequence"])
            node["actions"].append(self._action(TANG, selected, scores))
            if selected["id"] == "use_speaker":
                shen_options = [
                    {
                        "id": "raise_repeated_noise",
                        "kind": "message",
                        "label": "说明重复受扰",
                        "public_text": "这周已经出现过类似情况，这次外放还是会影响我休息。",
                        "private_reason": "同样的影响反复出现，而且没有形成可依赖的模拟安排。",
                        "base": 0.15,
                        "weights": {
                            "quiet_sensitivity": 0.55,
                            "initiative": 0.30,
                        },
                        "memory_weights": {
                            "noise_event": 0.20,
                            "noise_unresolved": 0.40,
                        },
                    },
                    {
                        "id": "let_it_go",
                        "kind": "observe",
                        "label": "这次不提出",
                        "public_text": "沈宁这次没有再提出音量问题。",
                        "private_reason": "不想继续把这一次变成新的对话。",
                        "base": 0.55,
                        "weights": {
                            "social": 0.30,
                            "quiet_sensitivity": -0.20,
                        },
                        "memory_weights": {},
                    },
                ]
                shen_selected, shen_scores = self._choose(
                    SHEN,
                    shen_options,
                    node["sequence"] + 1,
                )
                node["actions"].append(
                    self._action(SHEN, shen_selected, shen_scores)
                )
                if shen_selected["id"] == "raise_repeated_noise":
                    response_options = [
                        {
                            "id": "adjust_late",
                            "kind": "direct_action",
                            "label": "这次改用耳机",
                            "public_text": "好，这次我改用耳机。",
                            "private_reason": "对方再次明确说明后，现在调整还不晚。",
                            "base": 0.15,
                            "weights": {
                                "fairness": 0.50,
                                "generosity": 0.50,
                            },
                            "memory_weights": {"help_received": 0.10},
                        },
                        {
                            "id": "keep_speaker",
                            "kind": "continue",
                            "label": "继续外放",
                            "public_text": "我这次还是继续外放。",
                            "private_reason": "不想因为重复出现就改变自己的安排。",
                            "base": 0.40,
                            "weights": {
                                "autonomy": 0.45,
                                "social": 0.10,
                            },
                            "memory_weights": {},
                        },
                    ]
                    tang_selected, tang_scores = self._choose(
                        TANG,
                        response_options,
                        node["sequence"] + 2,
                    )
                    node["actions"].append(
                        self._action(TANG, tang_selected, tang_scores)
                    )
                    if tang_selected["id"] == "adjust_late":
                        self.world["unresolved_noise"] = max(
                            0,
                            self.world["unresolved_noise"] - 1,
                        )
                        status = "resolved"
                        summary = "没有事先安排，沈宁说明后唐遥才在当晚调整。"
                    else:
                        self.world["unresolved_noise"] += 1
                        status = "open"
                        summary = "没有可应用的安排，重复声音问题再次保持开放。"
                else:
                    status = "resolved"
                    summary = "没有模拟安排改变行为，沈宁这次没有继续提出。"
            else:
                node["state_changes"] = ["唐遥没有依赖安排也主动使用了耳机"]
                status = "resolved"
                summary = "即使没有模拟安排，唐遥也依据自身倾向主动照顾了共同空间。"
        self._finish_node(node, status=status, summary=summary, tick=tick)

    def _result(self) -> dict[str, Any]:
        open_items = []
        for node in self.nodes:
            status = node["outcome"]["status"]
            if status in {"open", "continued_with_boundary"}:
                open_items.append(
                    {
                        "id": f"OPEN-{node['id']}",
                        "node_id": node["id"],
                        "title": node["title"],
                        "summary": node["outcome"]["summary"],
                        "kind": (
                            "human_boundary"
                            if status == "continued_with_boundary"
                            else "simulation_open"
                        ),
                    }
                )
        ordinary_open = [
            item for item in open_items if item["kind"] == "simulation_open"
        ]
        action_count = sum(len(node["actions"]) for node in self.nodes)
        arrange_nodes = {
            item["created_at_node"] for item in self.arrangements
        }
        return {
            "period": _simulation_period(self.config["simulation_hours"]),
            "headline": (
                f"两位 Agent 自主经历了 {len(self.nodes)} 个节点"
                if self.nodes
                else "模拟尚未产生节点"
            ),
            "overview": (
                "场景时钟一次启动后自动走完；行动来自各自的合成画像和私有记忆，"
                "没有人工逐步推进，也没有调用外部模型。"
            ),
            "stats": {
                "simulated_hours": self.config["simulation_hours"] + 1,
                "timeline_nodes": len(self.nodes),
                "agent_actions": action_count,
                "new_memories": sum(len(items) for items in self.memories.values()),
                "simulated_arrangements": [
                    item["id"] for item in self.arrangements
                ],
                "open_simulation_items": len(ordinary_open),
                "pending_human_items": len(self.pending_human),
                "human_steps_required_to_finish": 0,
                "external_model_calls": 0,
            },
            "simulated_arrangements": deepcopy(self.arrangements),
            "open_items": ordinary_open,
            "pending_human_decisions": deepcopy(self.pending_human),
            "memory_summary": {
                actor: {
                    "name": self.profiles[actor]["name"],
                    "count": len(self.memories[actor]),
                    "used_for_later_decisions": [
                        {
                            "id": memory["id"],
                            "node_id": memory["source_node_id"],
                            "tags": list(memory["tags"]),
                        }
                        for memory in self.memories[actor]
                    ],
                }
                for actor in ACTORS
            },
            "stop_reason": {
                "code": "simulation_horizon_reached",
                "label": "到达预设模拟时段后自动结束",
                "human_interventions": 0,
            },
            "reality_boundary": (
                "这里的安排只在本轮模拟内生效。它们不是现实协议、真人承诺或长期画像；"
                "运行后的待本人确认事项也不会由 Agent 自动升级。"
            ),
            "formed_arrangement_nodes": sorted(arrange_nodes),
        }

    def _artifact(self) -> RunArtifact:
        parent = deepcopy(self.branch_of)
        if parent is not None:
            parent["changes"] = deepcopy(self.changes_requested)
        run = {
            "schema": SCHEMA,
            "engine_version": ENGINE_VERSION,
            "run_id": self.run_id,
            "mode": "offline_synthetic_rule_agents",
            "evidence_level": "synthetic_mechanism_prototype",
            "is_fixture": True,
            "external_model_calls": 0,
            "config": deepcopy(self.config),
            "profiles": deepcopy(self.profiles),
            "participants": [
                {
                    "id": actor,
                    "name": self.profiles[actor]["name"],
                    "kind": self.profiles[actor]["kind"],
                }
                for actor in ACTORS
            ],
            "parent": parent,
            "nodes": deepcopy(self.nodes),
            "result": self._result(),
        }
        digest = hashlib.sha256(
            json.dumps(run, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        run["trace_sha256"] = digest
        return RunArtifact(run=run, checkpoints=deepcopy(self.checkpoints))


def run_autonomous(
    run_id: str,
    config: dict[str, Any] | None = None,
) -> RunArtifact:
    """Run from setup to automatic stop without any intermediate human input."""

    return SimulationSession(run_id, config).run_full()


def branch_from_node(
    source: RunArtifact,
    *,
    run_id: str,
    from_node: str,
    changes: list[dict[str, Any]],
) -> RunArtifact:
    """Copy the state after a node, edit conditions, and run a new future."""

    config = deepcopy(source.run["config"])
    session = SimulationSession(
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
    """Read a saved trace back without invoking an agent or the simulator."""

    return deepcopy(run)


__all__ = [
    "ACTORS",
    "ARRANGEMENT_IDS",
    "ENGINE_VERSION",
    "RunArtifact",
    "SCHEMA",
    "SHEN",
    "SimulationInputError",
    "TANG",
    "TRAITS",
    "branch_from_node",
    "default_config",
    "default_profiles",
    "replay_saved",
    "run_autonomous",
]
