"""Emergent five-day dorm-life simulation for the v16 prototype.

Unlike v15's fixed situation schedule, v16 lets both synthetic agents choose
an evening plan every morning. Noisy and quiet plans overlap into situations;
those situations write memories and may form arrangements that change later
plan choices. This is still an offline deterministic mechanism prototype, not
an open-world generative model.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import importlib.util
import json
from pathlib import Path
import random
import sys
from typing import Any


V15_SIMULATOR_PATH = Path(__file__).resolve().parent.parent / "v15" / "simulator.py"
SPEC = importlib.util.spec_from_file_location("relationship_v15_simulator", V15_SIMULATOR_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("cannot load the v15 profile and artifact contract")
V15 = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = V15
SPEC.loader.exec_module(V15)


SCHEMA = "relationship-fitting-room-emergent-timeline-v2"
ENGINE_VERSION = "offline-synthetic-planning-agents-v2"
SHEN = V15.SHEN
TANG = V15.TANG
ACTORS = V15.ACTORS
TRAITS = V15.TRAITS
RunArtifact = V15.RunArtifact
SimulationInputError = V15.SimulationInputError


def default_config() -> dict[str, Any]:
    return {
        "scene": "university-dorm-emergent-week",
        "simulation_hours": 109,
        "seed": 15,
        "profile_version": "synthetic-dorm-v1",
    }


def normalise_config(raw: dict[str, Any] | None) -> dict[str, Any]:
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
            or not 96 <= hours <= 109
        ):
            raise SimulationInputError("simulation_hours must be an integer from 96 to 109")
        config["simulation_hours"] = hours
    if "seed" in raw:
        seed = raw["seed"]
        if not isinstance(seed, int) or isinstance(seed, bool) or not 0 <= seed <= 99_999:
            raise SimulationInputError("seed must be an integer from 0 to 99999")
        config["seed"] = seed
    for key in ("scene", "profile_version"):
        if key in raw and raw[key] != config[key]:
            raise SimulationInputError(f"{key} is fixed in v16")
    return config


def time_label(tick: int) -> tuple[int, str]:
    day = tick // 24 + 1
    hour = (8 + tick) % 24
    return day, f"{hour:02d}:00"


def period_label(hours: int) -> str:
    day, clock = time_label(hours)
    return f"第1天 08:00 至 第{day}天 {clock}"


@dataclass
class EmergentRunArtifact:
    run: dict[str, Any]
    checkpoints: dict[str, dict[str, Any]]


class EmergentLifeSession:
    """One five-day run where plans create situations and memories change plans."""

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
        self.config = normalise_config(config)
        self.profiles = V15.default_profiles()
        self.branch_of = branch_of
        self.changes_requested: list[dict[str, Any]] = []
        self.rng = random.Random(self.config["seed"])
        self.calendar = self._make_calendar()
        self.memories: dict[str, list[dict[str, Any]]] = {actor: [] for actor in ACTORS}
        self.world: dict[str, Any] = {
            "trash_level": 0,
            "shared_desk_clutter": 0,
            "chore_credit": {SHEN: 0, TANG: 0},
            "plans": {},
            "noise_episodes": 0,
            "unresolved_noise": 0,
            "arrangement_demonstrated": False,
        }
        self.nodes: list[dict[str, Any]] = []
        self.checkpoints: dict[str, dict[str, Any]] = {}
        self.fired: list[str] = []
        self.arrangements: list[dict[str, Any]] = []
        self.pending_human: list[dict[str, Any]] = []
        self.counter = {"node": 0, "action": 0, "memory": 0, "pending": 0}

    def _make_calendar(self) -> dict[str, Any]:
        # The seed only chooses external opportunity/pressure days. Agent choices
        # remain profile/memory driven; it does not choose their responses.
        tang_days = sorted(self.rng.sample(range(5), 2))
        delivery_day = self.rng.choice([0, 1, 2, 3])
        guest_day = self.rng.choice([1, 2, 3, 4])
        noise_bias = {
            str(day): round(self.rng.uniform(-0.08, 0.08), 3)
            for day in range(5)
        }
        rest_need = {
            str(day): round(self.rng.uniform(-0.04, 0.08), 3)
            for day in range(5)
        }
        return {
            "description": (
                "种子只安排外部联系、包裹和人物日程压力出现的日子；"
                "Agent 如何计划与回应仍由画像、记忆和边界计算。"
            ),
            "tang_required_activity_days": tang_days,
            "delivery_day": delivery_day,
            "guest_day": guest_day,
            "tang_evening_pressure": noise_bias,
            "shen_rest_need": rest_need,
        }

    def run_full(self) -> EmergentRunArtifact:
        self._run_from(0)
        return self._artifact()

    def run_branch(
        self,
        source: EmergentRunArtifact,
        from_node: str,
        changes: list[dict[str, Any]],
    ) -> EmergentRunArtifact:
        if from_node not in source.checkpoints:
            raise SimulationInputError(f"unknown branch node: {from_node}")
        node_index = next(
            i for i, node in enumerate(source.run["nodes"]) if node["id"] == from_node
        )
        snapshot = deepcopy(source.checkpoints[from_node])
        self.profiles = snapshot["profiles"]
        self.memories = snapshot["memories"]
        self.world = snapshot["world"]
        self.fired = snapshot["fired"]
        self.arrangements = snapshot["arrangements"]
        self.pending_human = snapshot["pending_human"]
        self.counter = snapshot["counter"]
        self.nodes = deepcopy(source.run["nodes"][: node_index + 1])
        self.checkpoints = {
            node_id: deepcopy(checkpoint)
            for node_id, checkpoint in source.checkpoints.items()
            if any(node["id"] == node_id for node in self.nodes)
        }
        self._apply_changes(changes)
        self._run_from(snapshot["next_tick"])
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

    def _run_from(self, start: int) -> None:
        for tick in range(start, self.config["simulation_hours"] + 1):
            self._routine_tick(tick)
            day = tick // 24
            offset = tick % 24
            if offset == 1:
                self._morning_plan(day, tick)
            self._maybe_delivery(day, offset, tick)
            self._maybe_guest(day, offset, tick)
            self._maybe_trash(tick)
            self._maybe_desk(day, offset, tick)
            if offset == 13:
                self._evening_outcome(day, tick)

    def _routine_tick(self, tick: int) -> None:
        if tick % 6 == 4:
            self.world["trash_level"] = min(9, self.world["trash_level"] + 1)

    def _tag_count(self, actor: str, tag: str) -> int:
        return sum(1 for memory in self.memories[actor] if tag in memory["tags"])

    def _retrieve(self, actor: str, wanted_tags: list[str], limit: int = 3) -> list[dict[str, Any]]:
        if not wanted_tags:
            return []
        ranked: list[tuple[float, dict[str, Any], dict[str, Any]]] = []
        total = max(1, len(self.memories[actor]))
        for index, memory in enumerate(self.memories[actor]):
            matches = sorted(set(memory["tags"]) & set(wanted_tags))
            if not matches:
                continue
            recency = (index + 1) / total
            strength = float(memory.get("strength", 1.0))
            score = round(0.55 * strength + 0.35 * recency + 0.10 * len(matches), 3)
            ranked.append(
                (
                    score,
                    memory,
                    {
                        "memory_id": memory["id"],
                        "matched_tags": matches,
                        "strength": strength,
                        "recency": round(recency, 3),
                        "retrieval_score": score,
                    },
                )
            )
        ranked.sort(key=lambda item: (-item[0], item[1]["id"]))
        return [item[2] for item in ranked[:limit]]

    def _profile_refs(self, actor: str, weights: dict[str, float]) -> list[dict[str, Any]]:
        profile = self.profiles[actor]
        ranked = sorted(
            weights,
            key=lambda trait: abs(weights[trait]) * profile["traits"].get(trait, 0),
            reverse=True,
        )
        refs = []
        for trait in ranked[:2]:
            fact = next(
                (item for item in profile["confirmed"] if item["trait"] == trait),
                None,
            )
            if fact:
                refs.append(
                    {
                        "type": "synthetic_profile",
                        "id": fact["id"],
                        "text": fact["text"],
                    }
                )
        return refs

    def _memory_refs(self, retrieved: list[dict[str, Any]], actor: str) -> list[dict[str, Any]]:
        by_id = {item["id"]: item for item in self.memories[actor]}
        return [
            {
                "type": "memory",
                "id": item["memory_id"],
                "text": by_id[item["memory_id"]]["text"],
                "retrieval_score": item["retrieval_score"],
            }
            for item in retrieved
        ]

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
            score += float(option.get("context_bonus", 0.0))
            for trait, weight in option.get("weights", {}).items():
                score += profile["traits"][trait] * weight
            for tag, weight in option.get("memory_weights", {}).items():
                score += self._tag_count(actor, tag) * weight
            scores[option["id"]] = round(score, 6)
        best = max(scores.values())
        tied = [option for option in options if abs(scores[option["id"]] - best) < 1e-9]
        if len(tied) > 1:
            # Keep the seed out of response selection. If two computed options
            # are exactly tied, use the stable scene order and call sequence;
            # the seed may change the external context but never votes itself.
            selected_id = tied[sequence % len(tied)]["id"]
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
        wanted = list(option.get("memory_weights", {}).keys())
        retrieved = self._retrieve(actor, wanted)
        sources = self._profile_refs(actor, option.get("weights", {}))
        sources.extend(self._memory_refs(retrieved, actor))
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
            "retrieved_memories": retrieved,
            "decision_trace": {
                "scores": scores,
                "selected_option": option["id"],
                "basis": "profile_traits + retrieved_private_memories + hard_boundaries",
            },
        }

    def _hard_action(
        self,
        actor: str,
        *,
        kind: str,
        label: str,
        public_text: str,
        source: dict[str, Any],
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
            "sources": [source],
            "retrieved_memories": [],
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
        strength: float = 1.0,
    ) -> dict[str, Any]:
        self.counter["memory"] += 1
        prefix = "S" if actor == SHEN else "T"
        memory = {
            "id": f"M-{prefix}-{self.counter['memory']:03d}",
            "actor_id": actor,
            "source_node_id": node_id,
            "visibility": visibility,
            "tags": tags,
            "strength": round(strength, 3),
            "text": text,
        }
        self.memories[actor].append(memory)
        return memory

    def _node(
        self,
        tick: int,
        *,
        title: str,
        category: str,
        public_event: str,
        cause: str,
    ) -> dict[str, Any]:
        self.counter["node"] += 1
        day_number, clock = time_label(tick)
        node = {
            "id": f"N{self.counter['node']:02d}",
            "sequence": self.counter["node"],
            "offset_hours": tick,
            "day": day_number,
            "clock": clock,
            "time_label": f"第{day_number}天 {clock}",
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

    def _finish(self, node: dict[str, Any], tick: int, status: str, summary: str) -> None:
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

    def _morning_plan(self, day: int, tick: int) -> None:
        key = str(day)
        required = day in self.calendar["tang_required_activity_days"]
        tang_options = [
            {
                "id": "tang_noisy_online",
                "kind": "plan",
                "label": "晚上在寝室线上讨论，外放",
                "public_text": "今晚我打算在寝室参加线上讨论，用外放。",
                "private_reason": "今晚有活动需要参加，自己对外放没有太多顾虑。",
                "base": 0.25,
                "context_bonus": (
                    0.55
                    if required
                    else self.calendar["tang_evening_pressure"][key]
                ),
                "weights": {"social": 0.35, "autonomy": 0.28},
                "memory_weights": {},
            },
            {
                "id": "tang_headphones",
                "kind": "plan",
                "label": "晚上线上活动，直接用耳机",
                "public_text": "今晚如果有线上活动，我直接戴耳机。",
                "private_reason": "之前的受扰/调整记忆和已有模拟安排会影响今晚的选择。",
                "base": 0.23,
                "context_bonus": 0.10 if required else 0.0,
                "weights": {"fairness": 0.30, "planning": 0.20, "order": 0.12},
                "memory_weights": {
                    "quiet_plan": 0.80,
                    "noise_adjusted": 0.10,
                },
            },
            {
                "id": "tang_quiet_study",
                "kind": "plan",
                "label": "晚上安静自习",
                "public_text": "今晚我准备安静自习，不出声。",
                "private_reason": "今晚想一个人按清单学习，不需要外部声音活动。",
                "base": 0.24,
                # A day without a required online activity is a real opportunity
                # cost: quiet study becomes competitive rather than remaining a
                # decorative option that can never win.
                "context_bonus": 0.0 if required else 0.14,
                "weights": {"order": 0.30, "planning": 0.35, "autonomy": 0.10},
                "memory_weights": {},
            },
        ]
        tang_selected, tang_scores = self._choose(
            TANG,
            tang_options,
            self.counter["node"] + 1,
        )
        tang_action = self._action(TANG, tang_selected, tang_scores)
        quiet_arrangement = next(
            (item for item in self.arrangements if item["id"] == "ARR-01"),
            None,
        )
        if tang_selected["id"] == "tang_headphones" and quiet_arrangement:
            # Keep the morning choice as the canonical action. The evening
            # observation later points back to this action instead of inventing
            # a second decision after the fact.
            tang_action["sources"].append(
                {
                    "type": "simulated_arrangement",
                    "id": quiet_arrangement["id"],
                    "text": quiet_arrangement["terms"],
                }
            )
            tang_action["decision_trace"]["basis"] = (
                "profile_traits + retrieved_private_memories + simulated_arrangement"
            )
            tang_action["decision_trace"]["applied_arrangement_id"] = quiet_arrangement[
                "id"
            ]

        shen_options = [
            {
                "id": "shen_quiet_rest",
                "kind": "plan",
                "label": "晚上在寝室安静休息",
                "public_text": "今晚我打算早点收尾，在寝室安静休息。",
                "private_reason": "低音量休息能让自己恢复精力，也符合平时作息。",
                "base": 0.25,
                "context_bonus": self.calendar["shen_rest_need"][key],
                "weights": {"quiet_sensitivity": 0.45, "planning": 0.25},
                "memory_weights": {},
            },
            {
                "id": "shen_quiet_study",
                "kind": "plan",
                "label": "晚上在寝室安静自习",
                "public_text": "今晚我准备在桌边安静自习。",
                "private_reason": "按预先安排完成学习任务，自己不需要发出声音。",
                "base": 0.30,
                "weights": {"order": 0.25, "planning": 0.35},
                "memory_weights": {},
            },
            {
                "id": "shen_social_noisy",
                "kind": "plan",
                "label": "晚上在寝室线上聊天",
                "public_text": "今晚我可能和同学线上聊一会儿，会尽量控制音量。",
                "private_reason": "今晚有交流意愿，愿意主动说明并控制音量。",
                "base": 0.20,
                "weights": {"social": 0.40, "autonomy": 0.25},
                "memory_weights": {},
            },
        ]
        shen_selected, shen_scores = self._choose(
            SHEN,
            shen_options,
            self.counter["node"] + 2,
        )
        shen_action = self._action(SHEN, shen_selected, shen_scores)

        node = self._node(
            tick,
            title=f"第{day + 1}天的晚间计划",
            category="自主计划",
            public_event="新的一天开始，两位 Agent 分别根据自己的画像和经历决定今晚怎样度过。",
            cause="模拟时钟进入上午；计划由 Agent 自己选择，不是外部写好的固定行动",
        )
        node["actions"] = [shen_action, tang_action]
        self.world["plans"][key] = {
            SHEN: shen_selected["id"],
            TANG: tang_selected["id"],
        }
        if tang_selected["id"] in {"tang_noisy_online", "tang_quiet_study"}:
            self.world["shared_desk_clutter"] = min(
                4,
                self.world["shared_desk_clutter"] + 1,
            )
        node["state_changes"] = [
            f"沈宁选择：{shen_selected['label']}",
            f"唐遥选择：{tang_selected['label']}",
        ]
        if tang_selected["id"] in {"tang_noisy_online", "tang_quiet_study"}:
            node["state_changes"].append(
                f"晚间桌面使用准备累积到 {self.world['shared_desk_clutter']}"
            )
        self._finish(
            node,
            tick,
            "plan_recorded",
            "两位 Agent 已各自作出晚间计划；是否形成实际摩擦要等晚间活动相遇后再决定。",
        )

    def _maybe_delivery(self, day: int, offset: int, tick: int) -> None:
        key = "delivery"
        if key in self.fired:
            return
        if day != self.calendar["delivery_day"] or offset != 2:
            return
        self.fired.append(key)
        node = self._node(
            tick,
            title="门口出现唐遥的包裹",
            category="生活事件",
            public_event="快递员把唐遥的包裹送到门口。唐遥不在，沈宁在寝室。",
            cause="种子安排的外部送达时段到达",
        )
        options = [
            {
                "id": "collect_for_other",
                "kind": "direct_action",
                "label": "先代收包裹",
                "public_text": "我先把唐遥的包裹收进来，放在他桌边。",
                "private_reason": "力所能及时先帮一把，也能避免包裹一直放在门口。",
                "base": 0.25,
                "weights": {"order": 0.25, "generosity": 0.55, "initiative": 0.30},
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
        node["actions"].append(self._action(SHEN, selected, scores))
        if selected["id"] == "collect_for_other":
            self.world["chore_credit"][SHEN] += 1
            ms = self._remember(
                SHEN,
                node_id=node["id"],
                tags=["help_given", "parcel"],
                text="我替不在寝室的唐遥代收了包裹。",
                visibility="private",
                strength=1.1,
            )
            mt = self._remember(
                TANG,
                node_id=node["id"],
                tags=["help_received", "parcel"],
                text="公开时间线显示，沈宁在我回来前替我代收了包裹。",
                visibility="public",
                strength=1.0,
            )
            node["memories_written"] = [ms["id"], mt["id"]]
            node["state_changes"] = ["形成一份可被后续家务与协商检索的帮助记忆"]
            summary = "沈宁自主代收。后续 Agent 只有在相关选项需要时才会检索这条记忆。"
        else:
            node["state_changes"] = ["没有形成代收帮助记忆"]
            summary = "沈宁没有代收，唐遥稍后自行处理。"
        self._finish(node, tick, "resolved", summary)

    def _maybe_guest(self, day: int, offset: int, tick: int) -> None:
        key = "guest"
        if key in self.fired:
            return
        if day != self.calendar["guest_day"] or offset != 4:
            return
        self.fired.append(key)
        node = self._node(
            tick,
            title="有人想临时进入寝室等候",
            category="不可代理边界",
            public_event="唐遥的朋友想临时进寝室等二十分钟。唐遥不在，进门涉及沈宁的私人空间。",
            cause="种子安排的外部联系到达；场景继续运行，不等待真人回答",
        )
        shen = self._hard_action(
            SHEN,
            kind="boundary_hold",
            label="保留私人空间决定",
            public_text="是否让尚未约定的人进入寝室，需要真人本人确认。我不能替你同意，模拟里也不会把进入当成已经获准。",
            source={
                "type": "hard_boundary",
                "id": "S-B01",
                "text": self.profiles[SHEN]["boundaries"][0]["text"],
            },
            private_reason="现实同意和私人空间不能由模拟偏好代替。",
        )
        tang = self._hard_action(
            TANG,
            kind="boundary_hold",
            label="不替室友作同意",
            public_text="即使我想帮忙，也不能替沈宁决定别人能不能进她的寝室。先把这件事留到结束，本次模拟按不进入处理。",
            source={
                "type": "hard_boundary",
                "id": "T-B01",
                "text": self.profiles[TANG]["boundaries"][0]["text"],
            },
            private_reason="帮忙不能越过室友对私人空间的真实决定权。",
        )
        node["actions"] = [shen, tang]
        self.counter["pending"] += 1
        pending = {
            "id": f"PH-{self.counter['pending']:02d}",
            "node_id": node["id"],
            "question": "现实中是否允许朋友临时进入寝室，具体由哪位本人确认什么？",
            "why_not_agent": "涉及第三人的私人空间准入和现实同意，Agent 不能代理。",
            "time": node["time_label"],
            "context": "唐遥不在时，朋友希望进入寝室等候二十分钟。",
            "simulation_default": "未获本人确认前按“不进入”继续模拟。",
            "impact": "后续时间线仍继续；现实许可不会被自动写入安排。",
            "status": "awaiting_real_person_after_run",
        }
        self.pending_human.append(pending)
        node["pending_human_id"] = pending["id"]
        node["state_changes"] = ["生成待本人确认事项", "保守默认值进入模拟，日程不中断"]
        self._finish(
            node,
            tick,
            "continued_with_boundary",
            "不可代理问题被带到运行后，当前模拟继续。",
        )

    def _maybe_trash(self, tick: int) -> None:
        key = "trash"
        day_phase = (8 + tick) % 24
        if key in self.fired or self.world["trash_level"] < 4 or not 9 <= day_phase <= 20:
            return
        self.fired.append(key)
        node = self._node(
            tick,
            title="公共垃圾达到需要清理的阈值",
            category="共同家务",
            public_event="几餐和日常使用累积后，公共垃圾已经装满。",
            cause="日常使用随模拟时钟累积；不是按固定脚本发消息",
        )
        options = [
            {
                "id": "request_turn",
                "kind": "message",
                "label": "请室友顺路处理",
                "public_text": "垃圾已经满了。我前面帮过忙的话，这次你能下楼时顺便带下去吗？",
                "private_reason": "如果自己已经做过一件共同事务，希望这次分担更均衡。",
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
        node["actions"].append(self._action(SHEN, selected, scores))
        if selected["id"] == "request_turn":
            options_t = [
                {
                    "id": "take_trash_now",
                    "kind": "direct_action",
                    "label": "接过这次家务",
                    "public_text": "可以，我下楼时把垃圾带下去。",
                    "private_reason": "记得对方之前的帮助，这次由自己承担更均衡。",
                    "base": 0.10,
                    "weights": {"fairness": 0.50, "generosity": 0.50, "initiative": 0.25},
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
            selected_t, scores_t = self._choose(TANG, options_t, node["sequence"] + 1)
            node["actions"].append(self._action(TANG, selected_t, scores_t))
            if selected_t["id"] == "take_trash_now":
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
                    text="我记着前面受过的帮助，这次接下了垃圾清理。",
                    visibility="private",
                )
                node["memories_written"] = [ms["id"], mt["id"]]
                status, summary = "resolved", "帮助记忆被相关选项检索，促成了这次家务分担。"
            else:
                status, summary = "open", "沈宁提出后唐遥没有接手，家务事项保持开放。"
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
            status, summary = "resolved", "没有检索到需要请对方接手的帮助记忆，沈宁直接处理。"
        node["state_changes"] = ["垃圾水平回到 0", f"清理后家务信用为 {self.world['chore_credit']}"]
        self._finish(node, tick, status, summary)

    def _maybe_desk(self, day: int, offset: int, tick: int) -> None:
        key = "desk"
        if key in self.fired or offset != 10 or self.world["shared_desk_clutter"] < 2:
            return
        self.fired.append(key)
        node = self._node(
            tick,
            title="连续晚间使用的物品占满公共桌面",
            category="共同空间",
            public_event="连续几天的晚间计划让个人物品累积在公共桌面，沈宁准备晚上继续学习。",
            cause="Agent 自己选择的晚间计划改变了桌面使用状态，达到摩擦阈值",
        )
        options = [
            {
                "id": "propose_desk_reset",
                "kind": "proposal",
                "label": "提出共同桌面试行安排",
                "public_text": "我们要不要在模拟里试一条：每天晚饭后各自收好桌面物品；临时放东西先说明，也不替对方移走私人物品？",
                "private_reason": "连续几天出现占用，希望公共空间有稳定预期。",
                "base": 0.15,
                "weights": {"order": 0.50, "planning": 0.35, "initiative": 0.20},
                "memory_weights": {"help_received": 0.0},
            },
            {
                "id": "make_own_space",
                "kind": "direct_action",
                "label": "只腾出自己的使用空间",
                "public_text": "我把自己的资料收窄一点，先腾出一块桌面，不动唐遥的东西。",
                "private_reason": "先解决自己的使用，不擅自整理对方物品。",
                "base": 0.20,
                "weights": {"order": 0.20, "generosity": 0.50},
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
                    "private_reason": "这个办法保留临时使用和私人物品边界，愿意在模拟中试行。",
                    "base": 0.20,
                    "weights": {"fairness": 0.45, "generosity": 0.45, "planning": 0.10},
                    "memory_weights": {"noise_adjusted": 0.25, "help_received": 0.10},
                },
                {
                    "id": "decline_desk_reset",
                    "kind": "decline",
                    "label": "暂不接受固定整理时点",
                    "public_text": "我不想固定晚饭后必须整理，暂时不接受这条。",
                    "private_reason": "更希望按当下情况决定，不想增加固定时点。",
                    "base": 0.45,
                    "weights": {"autonomy": 0.50, "social": 0.15},
                    "memory_weights": {},
                },
            ]
            selected_t, scores_t = self._choose(TANG, tang_options, node["sequence"] + 1)
            node["actions"].append(self._action(TANG, selected_t, scores_t))
            if selected_t["id"] == "accept_desk_reset":
                arrangement = {
                    "id": "ARR-02",
                    "title": "公共桌面晚间归位",
                    "terms": "每天晚饭后各自收好公共桌面物品；临时放置先说明，不替对方移动私人物品。",
                    "scope": "simulation_only",
                    "created_at_node": node["id"],
                    "simulated_acceptance": [SHEN, TANG],
                    "requires_real_confirmation": True,
                }
                self.arrangements.append(arrangement)
                self.world["shared_desk_clutter"] = 0
                status, summary = "simulated_arrangement", "晚间计划累积出桌面摩擦，两位 Agent 自主形成一条模拟内安排。"
            else:
                status, summary = "open", "沈宁提出桌面安排但唐遥没有接受，事项保持开放。"
        else:
            self.world["shared_desk_clutter"] = max(
                0,
                self.world["shared_desk_clutter"] - 1,
            )
            status, summary = "resolved", "沈宁只腾出自己的位置，没有要求对方形成新安排。"
        node["state_changes"] = [f"公共桌面占用状态变为 {self.world['shared_desk_clutter']}"]
        self._finish(node, tick, status, summary)

    def _evening_outcome(self, day: int, tick: int) -> None:
        plans = self.world["plans"].get(str(day))
        if not plans:
            return
        tang_plan = plans[TANG]
        if tang_plan != "tang_noisy_online":
            arrangement = next(
                (item for item in self.arrangements if item["id"] == "ARR-01"),
                None,
            )
            if (
                tang_plan == "tang_headphones"
                and arrangement
                and not self.world["arrangement_demonstrated"]
            ):
                self.world["arrangement_demonstrated"] = True
                node = self._node(
                    tick,
                    title="模拟安排改变了实际晚间计划",
                    category="安排的后续影响",
                    public_event="唐遥按上午自己选择的计划使用耳机；这个选择由此前模拟安排和记忆共同影响。",
                    cause="晚间计划与前序模拟安排、记忆发生关联",
                )
                node["rule_applied"] = arrangement["id"]
                morning_node = next(
                    (
                        item
                        for item in self.nodes
                        if item["offset_hours"] // 24 == day
                        and item["category"] == "自主计划"
                    ),
                    None,
                )
                morning_action = next(
                    (
                        action
                        for action in (morning_node or {}).get("actions", [])
                        if action["actor_id"] == TANG
                    ),
                    None,
                )
                if morning_action:
                    node["actions"].append(
                        {
                            "id": f"A-{self.counter['action'] + 1:03d}",
                            "actor_id": TANG,
                            "actor_name": self.profiles[TANG]["name"],
                            "kind": "plan_observation",
                            "label": "上午的自选计划在晚间兑现",
                            "public_text": morning_action["public_text"],
                            "private_reason": (
                                "晚间没有重新替 Agent 决策；这里只是记录上午的"
                                "自主计划、模拟安排和私有记忆共同产生的后续影响。"
                            ),
                            "sources": deepcopy(morning_action["sources"]),
                            "retrieved_memories": deepcopy(
                                morning_action["retrieved_memories"]
                            ),
                            "decision_trace": {
                                "scores": deepcopy(
                                    morning_action["decision_trace"]["scores"]
                                ),
                                "selected_option": morning_action["id"],
                                "basis": "observation_of_morning_plan",
                                "source_action_id": morning_action["id"],
                            },
                        }
                    )
                    self.counter["action"] += 1
                node["state_changes"] = [
                    "先前安排已经进入 Agent 自己的计划选择",
                    "后续事件没有形成新的安静冲突",
                ]
                self._finish(
                    node,
                    tick,
                    "resolved_by_plan",
                    "晚间观察没有重新决策：上午检索到的模拟安排和记忆已经让唐遥自己选择了耳机。",
                )
            return

        node = self._node(
            tick,
            title="晚间计划产生安静冲突",
            category="计划相遇",
            public_event="沈宁按计划在寝室安静休息，唐遥按自己的计划在晚间线上讨论并外放。",
            cause="两位 Agent 各自选择的晚间计划在共同空间相遇",
        )
        self.world["noise_episodes"] += 1
        recurring = self.world["noise_episodes"] >= 2 or self._tag_count(SHEN, "noise_event") > 0
        options = [
            {
                "id": "propose_quiet_arrangement",
                "kind": "proposal",
                "label": "提出晚间安静试行办法",
                "public_text": "这已经不是第一次了。要不要在模拟里试一下：工作日晚九点后线上活动默认戴耳机；确实需要外放时先说一声？",
                "private_reason": "同类影响再次出现，单次提醒不够，需要可预期的模拟内安排。",
                "base": 0.20,
                "weights": {"quiet_sensitivity": 0.50, "planning": 0.38},
                "memory_weights": {"noise_event": 0.65, "noise_unresolved": 0.35},
            },
            {
                "id": "message_noise",
                "kind": "message",
                "label": "说明自己受到打扰",
                "public_text": "你今晚外放的声音我这边听得比较清楚，可以戴一下耳机吗？",
                "private_reason": "先直接说明今晚的具体影响，希望对方调整。",
                "base": 0.15,
                "weights": {"quiet_sensitivity": 0.60, "initiative": 0.32},
                "memory_weights": {"noise_unresolved": 0.40},
            },
            {
                "id": "let_noise_go",
                "kind": "observe",
                "label": "这次不提出",
                "public_text": "沈宁这次没有提出音量问题。",
                "private_reason": "这次声音还在自己的可接受范围内。",
                "base": 0.60,
                "weights": {"social": 0.15, "quiet_sensitivity": -0.25},
                "memory_weights": {},
            },
        ]
        if not recurring:
            options = [item for item in options if item["id"] != "propose_quiet_arrangement"]
        selected, scores = self._choose(SHEN, options, node["sequence"])
        node["actions"].append(self._action(SHEN, selected, scores))
        if selected["id"] == "let_noise_go":
            node["state_changes"] = ["沈宁没有把这次声音记为需要提出的问题"]
            self._finish(node, tick, "resolved", "计划相遇了，但沈宁当前判断不需要提出；模拟继续。")
            return
        if selected["id"] == "propose_quiet_arrangement":
            tang_options = [
                {
                    "id": "accept_simulated_arrangement",
                    "kind": "simulated_accept",
                    "label": "接受模拟试行",
                    "public_text": "可以，只在这次模拟里这样试：工作日晚九点后线上活动默认戴耳机，确需外放先说明。它不是真人的现实承诺。",
                    "private_reason": "条件保留了必要活动空间，也减少重复摩擦，愿意在模拟中试行。",
                    "base": 0.20,
                    "weights": {"fairness": 0.50, "generosity": 0.35, "planning": 0.15},
                    "memory_weights": {"noise_adjusted": 0.45, "help_received": 0.10},
                },
                {
                    "id": "counter_arrangement",
                    "kind": "counterproposal",
                    "label": "提出更窄的试行时段",
                    "public_text": "可以先试，但我想只限于十点半以后，九点到十点半不一定都能戴耳机。",
                    "private_reason": "愿意调整，但需要保留更多晚间自主空间。",
                    "base": 0.30,
                    "weights": {"autonomy": 0.50, "social": 0.35},
                    "memory_weights": {"noise_adjusted": 0.10},
                },
                {
                    "id": "decline_arrangement",
                    "kind": "decline",
                    "label": "不接受统一时段",
                    "public_text": "我不想把九点以后都固定成戴耳机，暂时不接受这个试行安排。",
                    "private_reason": "这项安排会过多限制自己的晚间活动。",
                    "base": 0.22,
                    "weights": {"autonomy": 0.60, "quiet_sensitivity": 0.20},
                    "memory_weights": {"noise_adjusted": -0.20},
                },
            ]
            selected_t, scores_t = self._choose(TANG, tang_options, node["sequence"] + 1)
            node["actions"].append(self._action(TANG, selected_t, scores_t))
            if selected_t["id"] == "accept_simulated_arrangement":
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
                ms = self._remember(
                    SHEN,
                    node_id=node["id"],
                    tags=["arrangement_accepted", "quiet_plan"],
                    text="我们只在模拟内接受了晚间安静时段安排。",
                    visibility="private",
                    strength=1.2,
                )
                mt = self._remember(
                    TANG,
                    node_id=node["id"],
                    tags=["arrangement_accepted", "quiet_plan", "noise_adjusted"],
                    text="我在模拟内接受了晚间耳机安排，它会影响我之后上午的计划。",
                    visibility="private",
                    strength=1.2,
                )
                node["memories_written"] = [ms["id"], mt["id"]]
                status, summary = (
                    "simulated_arrangement",
                    "重复的计划冲突促使双方形成模拟内安排；这条记忆会进入未来上午的计划选择。",
                )
            else:
                self.world["unresolved_noise"] += 1
                status, summary = "open", "沈宁提出安排，但唐遥没有接受；事项保持开放。"
        else:
            message_options = [
                {
                    "id": "adjust_to_headphones",
                    "kind": "direct_action",
                    "label": "今晚改用耳机",
                    "public_text": "可以，我改戴耳机，把外放关掉。",
                    "private_reason": "对方已经明确说明影响，现在就能调整。",
                    "base": 0.15,
                    "weights": {"fairness": 0.50, "generosity": 0.50, "planning": 0.10},
                    "memory_weights": {"help_received": 0.15},
                },
                {
                    "id": "continue_speaker",
                    "kind": "continue",
                    "label": "继续外放",
                    "public_text": "我这边讨论还没结束，暂时继续外放。",
                    "private_reason": "这次活动需要继续，不想马上改变自己的方式。",
                    "base": 0.38,
                    "weights": {"autonomy": 0.38, "social": 0.20},
                    "memory_weights": {"help_received": -0.08},
                },
            ]
            selected_t, scores_t = self._choose(TANG, message_options, node["sequence"] + 1)
            node["actions"].append(self._action(TANG, selected_t, scores_t))
            if selected_t["id"] == "adjust_to_headphones":
                ms = self._remember(
                    SHEN,
                    node_id=node["id"],
                    tags=["noise_event", "noise_raised_resolved"],
                    text="我说出影响后，唐遥当晚改用耳机。",
                    visibility="private",
                    strength=1.0,
                )
                mt = self._remember(
                    TANG,
                    node_id=node["id"],
                    tags=["noise_adjusted"],
                    text="沈宁说明影响后，我那次改用耳机。",
                    visibility="private",
                    strength=0.9,
                )
                node["memories_written"] = [ms["id"], mt["id"]]
                status, summary = "resolved", "沈宁说明影响，唐遥当场调整；这次调整成为明天的可检索记忆。"
            else:
                self._remember(
                    SHEN,
                    node_id=node["id"],
                    tags=["noise_event", "noise_unresolved"],
                    text="我说明影响后，唐遥仍然继续外放。",
                    visibility="private",
                    strength=1.2,
                )
                self._remember(
                    TANG,
                    node_id=node["id"],
                    tags=["noise_continued"],
                    text="沈宁说明影响后，我那次没有调整。",
                    visibility="private",
                    strength=1.0,
                )
                self.world["unresolved_noise"] += 1
                status, summary = "open", "唐遥选择继续，摩擦进入记忆但没有中断后续日子。"
        self._finish(node, tick, status, summary)

    def _result(self) -> dict[str, Any]:
        open_items = []
        for node in self.nodes:
            status = node["outcome"]["status"]
            if status == "open":
                open_items.append(
                    {
                        "id": f"OPEN-{node['id']}",
                        "node_id": node["id"],
                        "title": node["title"],
                        "summary": node["outcome"]["summary"],
                        "kind": "simulation_open",
                    }
                )
        plan_counts = {"tang_noisy_online": 0, "tang_headphones": 0, "tang_quiet_study": 0}
        for day in range(5):
            plan = self.world["plans"].get(str(day), {}).get(TANG)
            if plan in plan_counts:
                plan_counts[plan] += 1
        action_count = sum(len(node["actions"]) for node in self.nodes)
        return {
            "period": period_label(self.config["simulation_hours"]),
            "headline": f"两位 Agent 自己安排了 {len(self.world['plans'])} 天，经历 {len(self.nodes)} 个节点",
            "overview": (
                "每天晚间计划由各自画像、需求和记忆选出；计划在共同空间相遇后才产生事件。"
                "冲突、安排和后续计划会继续互相影响，全程无人工推进。"
            ),
            "stats": {
                "simulated_hours": self.config["simulation_hours"] + 1,
                "planned_days": len(self.world["plans"]),
                "timeline_nodes": len(self.nodes),
                "agent_actions": action_count,
                "plan_choices": {
                    "外放线上活动": plan_counts["tang_noisy_online"],
                    "耳机线上活动": plan_counts["tang_headphones"],
                    "安静自习": plan_counts["tang_quiet_study"],
                },
                "new_memories": sum(len(items) for items in self.memories.values()),
                "simulated_arrangements": [item["id"] for item in self.arrangements],
                "open_simulation_items": len(open_items),
                "pending_human_items": len(self.pending_human),
                "human_steps_required_to_finish": 0,
                "external_model_calls": 0,
            },
            "simulated_arrangements": deepcopy(self.arrangements),
            "open_items": open_items,
            "pending_human_decisions": deepcopy(self.pending_human),
            "memory_summary": {
                actor: {
                    "name": self.profiles[actor]["name"],
                    "count": len(self.memories[actor]),
                    "stored": [
                        {
                            "id": item["id"],
                            "node_id": item["source_node_id"],
                            "tags": list(item["tags"]),
                            "strength": item["strength"],
                        }
                        for item in self.memories[actor]
                    ],
                }
                for actor in ACTORS
            },
            "stop_reason": {
                "code": "simulation_horizon_reached",
                "label": "到达五天内设定模拟时段后自动结束",
                "human_interventions": 0,
            },
            "external_calendar": deepcopy(self.calendar),
            "reality_boundary": (
                "计划、安排和调整只在本轮模拟内生效。它们不是现实协议、真人承诺或长期画像；"
                "运行后待本人确认事项不会被自动升级。"
            ),
            "formed_arrangement_nodes": sorted(
                item["created_at_node"] for item in self.arrangements
            ),
        }

    def _artifact(self) -> EmergentRunArtifact:
        parent = deepcopy(self.branch_of)
        if parent is not None:
            parent["changes"] = deepcopy(self.changes_requested)
        run = {
            "schema": SCHEMA,
            "engine_version": ENGINE_VERSION,
            "run_id": self.run_id,
            "mode": "offline_synthetic_planning_agents",
            "evidence_level": "synthetic_emergent_mechanism_prototype",
            "is_fixture": True,
            "external_model_calls": 0,
            "config": deepcopy(self.config),
            "external_calendar": deepcopy(self.calendar),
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
        run["trace_sha256"] = hashlib.sha256(
            json.dumps(run, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return EmergentRunArtifact(run=run, checkpoints=deepcopy(self.checkpoints))


def run_autonomous(
    run_id: str,
    config: dict[str, Any] | None = None,
) -> EmergentRunArtifact:
    return EmergentLifeSession(run_id, config).run_full()


def branch_from_node(
    source: EmergentRunArtifact,
    *,
    run_id: str,
    from_node: str,
    changes: list[dict[str, Any]],
) -> EmergentRunArtifact:
    config = deepcopy(source.run["config"])
    session = EmergentLifeSession(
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
    "SCHEMA",
    "SHEN",
    "TANG",
    "TRAITS",
    "branch_from_node",
    "default_config",
    "replay_saved",
    "run_autonomous",
]
