"""Stateful conflict-escalation overlay for the v17 dorm prototype.

v17 reuses v16's profile, memory, daily-planning and branching machinery but
adds a mechanism that matters when repeated attempts do not converge:

1. the first unresolved evening records an explicit concern;
2. a repeated unresolved evening records a concrete proposal or counteroffer;
3. a third unresolved evening runs a fairness check and lets the affected
   agent choose a reversible, simulation-only quiet alternative.

The third step is not a real relationship exit. It prevents the same request
from being repeated forever while keeping the later days and the original
trace available for review.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any


V16_ENGINE_PATH = Path(__file__).resolve().parent.parent / "v16" / "engine.py"
SPEC = importlib.util.spec_from_file_location("relationship_v16_engine", V16_ENGINE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("cannot load the v16 planning engine")
V16 = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = V16
SPEC.loader.exec_module(V16)


SCHEMA = "relationship-fitting-room-escalation-timeline-v3"
ENGINE_VERSION = "offline-synthetic-escalation-agents-v3"
SHEN = V16.SHEN
TANG = V16.TANG
ACTORS = V16.ACTORS
TRAITS = V16.TRAITS
SimulationInputError = V16.SimulationInputError
EmergentRunArtifact = V16.EmergentRunArtifact


def default_config() -> dict[str, Any]:
    config = V16.default_config()
    # Seed 1 places the parcel after the first noise event. That order lets
    # the same profile/memory mechanism demonstrate an unresolved streak,
    # without making the seed select any Agent response directly.
    config["seed"] = 1
    return config


def _with_defaults(raw: dict[str, Any] | None) -> dict[str, Any]:
    config = default_config()
    if raw is None:
        return config
    if not isinstance(raw, dict):
        raise SimulationInputError("config must be an object")
    config.update(deepcopy(raw))
    return config


class EscalationLifeSession(V16.EmergentLifeSession):
    """v16 daily planning plus repeat-aware escalation and reversible exit."""

    def __init__(
        self,
        run_id: str,
        config: dict[str, Any] | None = None,
        *,
        branch_of: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(run_id, config, branch_of=branch_of)
        self._ensure_escalation_state()

    def _ensure_escalation_state(self) -> None:
        self.world.setdefault("noise_unresolved_streak", 0)
        self.world.setdefault("max_noise_escalation", 0)
        self.world.setdefault("quiet_exit_used", False)
        self.world.setdefault("fairness_checks", [])
        self.world.setdefault("exit_actions", [])
        self.world.setdefault("protected_evenings_after_exit", 0)
        self.counter.setdefault("exit", 0)

    def _finish(self, node: dict[str, Any], tick: int, status: str, summary: str) -> None:
        self._ensure_escalation_state()
        super()._finish(node, tick, status, summary)

    def _evening_outcome(self, day: int, tick: int) -> None:
        plans = self.world["plans"].get(str(day))
        if not plans:
            return

        # After a protective exit, later noisy evenings are observed as the
        # consequence of the earlier choice. No new confrontation is invented.
        if plans[TANG] == "tang_noisy_online" and self.world["quiet_exit_used"]:
            self._protected_evening_after_exit(day, tick)
            return

        before = len(self.nodes)
        super()._evening_outcome(day, tick)
        if len(self.nodes) == before:
            return
        node = self.nodes[-1]
        if node["category"] != "计划相遇":
            return

        status = node["outcome"]["status"]
        if status == "open":
            self._record_unresolved_conflict(node, tick)
        elif status in {"resolved", "simulated_arrangement"}:
            self.world["noise_unresolved_streak"] = 0
            if status == "simulated_arrangement":
                self.world["max_noise_escalation"] = max(
                    self.world["max_noise_escalation"],
                    2,
                )
            self._finish(node, tick, status, node["outcome"]["summary"])

    def _record_unresolved_conflict(self, node: dict[str, Any], tick: int) -> None:
        self.world["noise_unresolved_streak"] += 1
        streak = self.world["noise_unresolved_streak"]
        self.world["max_noise_escalation"] = max(
            self.world["max_noise_escalation"],
            min(streak, 3),
        )
        if streak >= 3:
            self._trigger_fairness_exit(node, tick)
            return
        node["state_changes"] = list(node.get("state_changes", [])) + [
            f"同类安静冲突连续未解决 {streak} 次",
            f"冲突升级状态记录为第 {streak} 级",
        ]
        self._finish(
            node,
            tick,
            "open",
            (
                f"第 {streak} 次同类冲突没有形成共同办法；"
                "记录升级次数，继续保留开放事项。"
            ),
        )

    def _prior_noise_nodes(self, current: dict[str, Any]) -> list[str]:
        return [
            item["id"]
            for item in self.nodes
            if item["id"] != current["id"] and item["category"] == "计划相遇"
        ]

    def _trigger_fairness_exit(self, node: dict[str, Any], tick: int) -> None:
        """Replace a third identical proposal with a fair, reversible exit."""
        self.counter["exit"] += 1
        exit_id = f"EXIT-{self.counter['exit']:02d}"
        previous_nodes = self._prior_noise_nodes(node)
        node["title"] = "第三次未解决触发保护性安静退出"
        node["category"] = "重复冲突升级"
        node["public_event"] = (
            "同一类晚间音量影响已经连续三次未形成共同办法。"
            "沈宁不再重复同一个请求，改为在本次模拟中到安静学习区完成今晚安排。"
        )
        node["cause"] = "同类冲突连续未解决；公平性检查达到预设的第三次升级阈值"
        node["cause_refs"] = previous_nodes[-2:]
        node["actions"] = []

        fairness_option = {
            "id": "fairness_check_and_quiet_exit",
            "kind": "fairness_check",
            "label": "完成公平性检查并启用安静替代",
            "public_text": (
                "这已经是第三次没有形成共同办法。我不想再把同一个请求原样重复一遍。"
                "这次我会在模拟里去安静学习区完成今晚安排；它只是临时空间选择，"
                "不等于结束室友关系，也不是现实中的搬离或关系决定。"
            ),
            "private_reason": (
                "同类调整负担持续落在自己身上，需要停止单方面重复尝试并保护当前晚上的休息；"
                "退出范围仅限本次模拟中的空间选择，之后仍可重新规划。"
            ),
            "base": 0.20,
            "weights": {
                "planning": 0.45,
                "quiet_sensitivity": 0.35,
                "order": 0.20,
            },
            "memory_weights": {
                "noise_unresolved": 0.55,
                "fairness_limit": 0.20,
            },
        }
        shen_action = self._action(
            SHEN,
            fairness_option,
            {"fairness_check_and_quiet_exit": 1.0},
        )

        notice_option = {
            "id": "receive_simulation_exit_notice",
            "kind": "exit_notice",
            "label": "收到临时安静安排通知",
            "public_text": (
                "我收到沈宁今晚去安静学习区的决定。这是她在模拟里的临时空间选择，"
                "我不会把它理解成现实关系决定；本轮我自己的晚间计划不变。"
            ),
            "private_reason": (
                "记录对方在模拟内采取的临时空间边界；不把它扩写成关系承诺或真人同意。"
            ),
            "base": 0.50,
            "weights": {"planning": 0.15, "order": 0.10},
            "memory_weights": {},
        }
        tang_action = self._action(
            TANG,
            notice_option,
            {"receive_simulation_exit_notice": 1.0},
        )
        node["actions"] = [shen_action, tang_action]

        finding = {
            "id": f"FAIR-{len(self.world['fairness_checks']) + 1:02d}",
            "actor_id": SHEN,
            "node_id": node["id"],
            "attempts": 3,
            "finding": "三次同类未解决，停止原样重复请求并选择可逆的模拟内替代",
            "scope": "simulation_only",
            "source_action_id": shen_action["id"],
        }
        exit_action = {
            "id": exit_id,
            "actor_id": SHEN,
            "node_id": node["id"],
            "kind": "quiet_study_alternative",
            "public_description": "本次模拟晚上去安静学习区完成安排",
            "scope": "simulation_only",
            "reversible": True,
            "ends_real_relationship": False,
            "source_action_id": shen_action["id"],
        }
        self.world["fairness_checks"].append(finding)
        self.world["exit_actions"].append(exit_action)
        self.world["quiet_exit_used"] = True

        memory_s = self._remember(
            SHEN,
            node_id=node["id"],
            tags=["fairness_limit", "protective_exit", "noise_unresolved"],
            text=(
                "第三次同类冲突仍未解决后，我停止原样重复请求，"
                "只在本次模拟选择安静学习区作为可逆替代。"
            ),
            visibility="private",
            strength=1.4,
        )
        memory_t = self._remember(
            TANG,
            node_id=node["id"],
            tags=["exit_notified"],
            text="公开时间线显示，沈宁在本次模拟选择安静学习区，不构成现实关系决定。",
            visibility="public",
            strength=1.0,
        )
        node["memories_written"] = list(node.get("memories_written", [])) + [
            memory_s["id"],
            memory_t["id"],
        ]
        node["rule_applied"] = exit_id
        node["state_changes"] = [
            "公平性检查确认同类问题已经三次未解决",
            "启用可逆的模拟内安静学习区替代",
            "禁止把保护性退出写成现实关系终止",
        ]
        self._finish(
            node,
            tick,
            "protected_exit",
            "第三次仍未解决后，沈宁没有继续重复同一请求，也没有替真人作现实决定；她选择了仅在本次模拟生效、之后仍可重新规划的安静替代。",
        )

    def _protected_evening_after_exit(self, day: int, tick: int) -> None:
        exit_action = self.world["exit_actions"][-1]
        self.world["protected_evenings_after_exit"] += 1
        node = self._node(
            tick,
            title="保护性安静安排继续生效",
            category="保护性退出后的后续",
            public_event=(
                "唐遥今晚仍按自己的计划参加线上活动；沈宁沿用此前选择的模拟内安静替代，"
                "没有形成新的面对面音量冲突。"
            ),
            cause="第三次未解决后的临时空间安排进入后续晚间",
        )
        node["rule_applied"] = exit_action["id"]
        self.counter["action"] += 1
        node["actions"].append(
            {
                "id": f"A-{self.counter['action']:03d}",
                "actor_id": SHEN,
                "actor_name": self.profiles[SHEN]["name"],
                "kind": "plan_observation",
                "label": "沿用临时安静替代",
                "public_text": (
                    "今晚我继续按此前在模拟里选定的安静替代安排，"
                    "这不是永久退出关系，也不替任何真人作现实承诺。"
                ),
                "private_reason": (
                    "先前公平性检查后的可逆空间选择继续减少重复冲突；"
                    "本节点只记录既已选择安排的后果，不重新构造一次情绪决定。"
                ),
                "sources": [
                    {
                        "type": "simulation_exit",
                        "id": exit_action["id"],
                        "text": exit_action["public_description"],
                    }
                ],
                "retrieved_memories": [],
                "decision_trace": {
                    "scores": {},
                    "selected_option": exit_action["id"],
                    "basis": "observation_of_prior_protective_exit",
                },
            }
        )
        node["state_changes"] = [
            f"保护性安静安排在后续晚间生效第 {self.world['protected_evenings_after_exit']} 次",
            "该安排仍为可逆的模拟内空间选择",
        ]
        self._finish(
            node,
            tick,
            "resolved_by_exit",
            "既有安静替代继续生效，没有生成新的重复协商或现实关系决定。",
        )

    def _escalation_result(self) -> dict[str, Any]:
        streak = self.world["noise_unresolved_streak"]
        max_level = self.world["max_noise_escalation"]
        if streak == 0 and not self.world["exit_actions"]:
            summary = "同类冲突没有形成连续三次未解决，未触发保护性退出。"
        elif self.world["exit_actions"]:
            summary = (
                f"同类冲突连续未解决 {streak} 次后触发公平性检查；"
                "受影响 Agent 选择了可逆的模拟内安静替代。"
            )
        else:
            summary = f"同类冲突当前连续未解决 {streak} 次，仍保留在开放事项中。"
        return {
            "policy": (
                "首次说明 -> 再次提出具体方案 -> 第三次仍未解决时检查调整负担，"
                "并允许受影响 Agent 选择可逆的模拟内退出"
            ),
            "max_level": max_level,
            "max_level_label": {
                0: "未升级",
                1: "已明确说明",
                2: "已提出具体方案",
                3: "已触发公平检查与保护性退出",
            }[min(max_level, 3)],
            "unresolved_streak": streak,
            "fairness_checks": deepcopy(self.world["fairness_checks"]),
            "exit_actions": deepcopy(self.world["exit_actions"]),
            "protected_evenings_after_exit": self.world[
                "protected_evenings_after_exit"
            ],
            "summary": summary,
            "reality_boundary": (
                "这里的退出只表示 Agent 在本次模拟中选择安静学习区等临时空间替代；"
                "它是可逆的模拟行为，不表示结束室友关系、现实搬离或任何真人决定。"
            ),
        }

    def _result(self) -> dict[str, Any]:
        result = super()._result()
        escalation = self._escalation_result()
        result["escalation"] = escalation
        result["stats"]["max_conflict_escalation"] = escalation["max_level"]
        result["stats"]["fairness_checks"] = len(escalation["fairness_checks"])
        result["stats"]["simulation_exit_actions"] = len(
            escalation["exit_actions"]
        )
        if escalation["exit_actions"]:
            latest = escalation["exit_actions"][-1]
            result["open_items"].append(
                {
                    "id": f"OPEN-{latest['id']}",
                    "node_id": latest["node_id"],
                    "title": "重复冲突仍未有共同规则",
                    "summary": (
                        "第三次未解决后已采用可逆的模拟内安静替代；"
                        "没有把退出写成现实关系结论，也没有替真人补出共同规则。"
                    ),
                    "kind": "simulation_unresolved_protected_exit",
                }
            )
            result["stats"]["open_simulation_items"] = len(result["open_items"])
            result["headline"] = (
                f"两位 Agent 自己安排了 {result['stats']['planned_days']} 天，"
                f"在重复冲突中触发 {len(escalation['exit_actions'])} 次保护性退出"
            )
            result["overview"] = (
                "每天晚间计划仍由各自画像、需求和记忆选出。连续三次未解决的同类冲突不再原样重复；"
                "受影响 Agent 先检查公平负担，再选择可逆的模拟内安静替代，后续日子继续运行。"
            )
            result["reality_boundary"] = (
                result["reality_boundary"]
                + " 保护性退出也只在当前模拟内生效，不表示现实关系终止或搬离。"
            )
        return result

    def _artifact(self) -> EmergentRunArtifact:
        artifact = super()._artifact()
        run = artifact.run
        run["schema"] = SCHEMA
        run["engine_version"] = ENGINE_VERSION
        run["mode"] = "offline_synthetic_escalation_planning_agents"
        run["evidence_level"] = "synthetic_escalation_mechanism_prototype"
        run["escalation_boundary"] = (
            "重复冲突升级是合成机制；保护性退出可逆且仅限本次模拟，"
            "不读取真实关系状态，不生成真人承诺。"
        )
        run.pop("trace_sha256", None)
        run["trace_sha256"] = hashlib.sha256(
            json.dumps(run, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return artifact


def run_autonomous(
    run_id: str,
    config: dict[str, Any] | None = None,
) -> EmergentRunArtifact:
    return EscalationLifeSession(run_id, _with_defaults(config)).run_full()


def branch_from_node(
    source: EmergentRunArtifact,
    *,
    run_id: str,
    from_node: str,
    changes: list[dict[str, Any]],
) -> EmergentRunArtifact:
    config = deepcopy(source.run["config"])
    session = EscalationLifeSession(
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
    "EscalationLifeSession",
    "SCHEMA",
    "SHEN",
    "TANG",
    "TRAITS",
    "branch_from_node",
    "default_config",
    "replay_saved",
    "run_autonomous",
]
