"""Controlled model-expression port over the autonomous v18 dorm timeline.

The mechanism still chooses every action and owns its structured decision.  A
new, isolated layer gives that fixed action to an actor-scoped offline typed
personal-core adapter, or to an explicitly injected generative client through
the closed v20 port.  The existing v38 validator reviews the candidate before
the rendered text is sealed into the action contract.  The node is
check-pointed only after every action in it has passed that boundary.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any, Protocol

from contracts import (
    ActionContractError,
    build_decision_contract,
    contract_summary,
    finalize_action_contract,
    normalize_run_actions,
    validate_contract,
)
from generation_port import InjectedGenerativeExpressionProvider
from typed_expression import (
    ALLOWED_PROVIDERS,
    MODEL_PORT_PROVIDER,
    PROVIDER,
    ModelValidationError,
    OfflineTypedExpressionProvider,
    SealedExpressionContext,
    TypedExpressionError,
    TypedExpressionResult,
    actor_evidence_rows,
    build_provider_audit,
    seal_context,
    validate_typed_expression,
)


V18_ROOT = Path(__file__).resolve().parent.parent / "v18"


def _load_v18_engine():
    """Load v18 while shielding v20's top-level ``contracts``/``scenarios``."""

    saved = {
        name: sys.modules.pop(name, None)
        for name in ("contracts", "scenarios")
    }
    if str(V18_ROOT) not in sys.path:
        sys.path.insert(0, str(V18_ROOT))
    try:
        spec = importlib.util.spec_from_file_location(
            "relationship_v18_proactive_engine_for_v20",
            V18_ROOT / "engine.py",
        )
        if spec is None or spec.loader is None:
            raise RuntimeError("cannot load the v18 proactive engine")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        if str(V18_ROOT) in sys.path:
            sys.path.remove(str(V18_ROOT))
        for name, previous in saved.items():
            sys.modules.pop(name, None)
            if previous is not None:
                sys.modules[name] = previous


V18 = _load_v18_engine()


SCHEMA = "relationship-fitting-room-controlled-expression-timeline-v2"
ENGINE_VERSION = "controlled-typed-personal-expression-agents-v2"
SHEN = V18.SHEN
TANG = V18.TANG
ACTORS = V18.ACTORS
TRAITS = V18.TRAITS
SimulationInputError = V18.SimulationInputError
EmergentRunArtifact = V18.EmergentRunArtifact


class ExpressionProvider(Protocol):
    provider_id: str

    def generate(
        self,
        context: SealedExpressionContext,
        decision: dict[str, Any],
    ) -> dict[str, Any]:
        ...

    def snapshot(self) -> dict[str, Any]:
        ...


def default_config() -> dict[str, Any]:
    return V18.default_config()


def normalise_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    config = V18.normalise_config(raw)
    config.pop("_typed_expression_provider", None)
    return config


class TypedExpressionLifeSession(V18.ProactiveLifeSession):
    """v18 autonomous timeline with a sealed v38 expression boundary."""

    def __init__(
        self,
        run_id: str,
        config: dict[str, Any] | None = None,
        *,
        branch_of: dict[str, Any] | None = None,
        expression_provider: ExpressionProvider | None = None,
    ) -> None:
        provider = expression_provider or OfflineTypedExpressionProvider()
        if (
            not callable(getattr(provider, "generate", None))
            or not callable(getattr(provider, "snapshot", None))
            or not isinstance(getattr(provider, "provider_id", None), str)
            or not provider.provider_id.strip()
        ):
            raise SimulationInputError(
                "expression_provider must expose provider_id, generate() and snapshot()"
            )
        if provider.provider_id not in ALLOWED_PROVIDERS:
            raise SimulationInputError(
                "v20 只接受登记的离线或显式注入表达提供器"
            )
        if (
            provider.provider_id == PROVIDER
            and not isinstance(provider, OfflineTypedExpressionProvider)
        ):
            raise SimulationInputError(
                "离线表达提供器必须来自登记的离线适配器"
            )
        if (
            provider.provider_id == MODEL_PORT_PROVIDER
            and type(provider) is not InjectedGenerativeExpressionProvider
        ):
            raise SimulationInputError(
                "受控模型表达必须由 InjectedGenerativeExpressionProvider 构造"
            )
        self.expression_provider: ExpressionProvider = provider
        super().__init__(run_id, config, branch_of=branch_of)

    def _profile_evidence_ids(self, actor_id: str) -> set[str]:
        return {row["id"] for row in actor_evidence_rows(self.profiles[actor_id])}

    def _preferred_expression_evidence_ids(
        self,
        actor_id: str,
        action: dict[str, Any],
    ) -> list[str]:
        own = self._profile_evidence_ids(actor_id)
        result: list[str] = []
        for source in action.get("sources", []):
            if (
                isinstance(source, dict)
                and source.get("type") in {"synthetic_profile", "hard_boundary"}
                and source.get("id") in own
                and source["id"] not in result
            ):
                result.append(source["id"])
        if result:
            return result[:3]

        # Consequence nodes do not carry a new profile decision.  Reuse the
        # personal evidence that grounded the earlier decision they observe.
        details = action.get("_structured_details")
        source_action_id = (
            details.get("source_action_id")
            if isinstance(details, dict)
            else None
        )
        if isinstance(source_action_id, str):
            for node in reversed(self.nodes):
                for prior in node.get("actions", []):
                    if prior.get("id") != source_action_id:
                        continue
                    for source in prior.get("sources", []):
                        if (
                            isinstance(source, dict)
                            and source.get("type") in {"synthetic_profile", "hard_boundary"}
                            and source.get("id") in own
                            and source["id"] not in result
                        ):
                            result.append(source["id"])
                    if result:
                        return result[:3]

        # The remaining protected-evening observation refers to a world-level
        # exit id rather than an A- action.  Use only this actor's first two
        # confirmed rows; this is a generic owner-scoped fallback, not a fixed
        # character or scenario answer.
        rows = actor_evidence_rows(self.profiles[actor_id])
        return [row["id"] for row in rows[:2]]

    def _seal_action_expression(self, action: dict[str, Any]) -> None:
        if "structured_action" in action:
            validate_contract(
                action["structured_action"],
                action_id=str(action.get("id")),
                action_public_text=action.get("public_text"),
            )
            return
        actor_id = action.get("actor_id")
        if actor_id not in ACTORS:
            raise ActionContractError(
                f"action {action.get('id')} has an invalid actor"
            )
        decision_contract = build_decision_contract(action)
        decision = deepcopy(decision_contract["decision"])
        evidence_ids = self._preferred_expression_evidence_ids(actor_id, action)
        context = seal_context(
            self.profiles[actor_id],
            actor_id=actor_id,
            decision=decision,
            preferred_evidence_ids=evidence_ids,
        )
        before = self.expression_provider.snapshot()
        candidate = self.expression_provider.generate(
            context,
            deepcopy(decision),
        )
        after = self.expression_provider.snapshot()
        provider_audit = build_provider_audit(
            provider_id=self.expression_provider.provider_id,
            before=before,
            after=after,
            candidate=candidate,
            context=context,
            decision=decision,
        )
        result = validate_typed_expression(
            candidate,
            context,
            decision,
            provider_id=self.expression_provider.provider_id,
            provider_audit=provider_audit,
        )
        contract = finalize_action_contract(action, result)
        action["public_text"] = result.rendered_text
        action["structured_action"] = contract
        action.pop("_structured_details", None)

    def _seal_node_expressions(self, node: dict[str, Any]) -> None:
        for action in node.get("actions", []):
            self._seal_action_expression(action)

    def _finish(self, node: dict[str, Any], tick: int, status: str, summary: str) -> None:
        # Every action must cross v38 before v16 snapshots the node checkpoint.
        self._seal_node_expressions(node)
        super()._finish(node, tick, status, summary)

    def _artifact(self) -> EmergentRunArtifact:
        # Call v17's base artifact builder directly so v18's old template
        # normalizer cannot overwrite the v20 repository state with v2 contracts.
        artifact = super(V18.ProactiveLifeSession, self)._artifact()
        run = artifact.run
        run["schema"] = SCHEMA
        run["engine_version"] = ENGINE_VERSION
        is_injected = (
            self.expression_provider.provider_id
            != OfflineTypedExpressionProvider.provider_id
        )
        run["mode"] = (
            "injected_generative_expression_port"
            if is_injected
            else "offline_synthetic_typed_personal_expression_agents"
        )
        run["evidence_level"] = "synthetic_controlled_expression_boundary_prototype"
        run["proactive_boundary"] = (
            "主动改期与备选提议仍是有限合成机制，全部行动只在本次模拟生效；"
            "表达由行动者自己的类型化核心或显式注入客户端生成并经 v38 主机校验，"
            "不读取现实日程，不替真人改约、承诺或决定。"
        )
        run["typed_expression_boundary"] = (
            "机制先固定行动决定，表达提供器只能转述该意图；v20 主机还会限制"
            "注入客户端看到的上下文、响应大小和调用计数，公开文字通过 v38 "
            "来源、结构、安全与机制绑定检查后才进入节点和检查点。"
        )
        normalize_run_actions(run)
        summary = contract_summary(run)
        run["action_contract_summary"] = summary
        run["result"]["stats"]["typed_expressions_validated"] = summary[
            "validated_typed_expressions"
        ]
        run["result"]["stats"]["expression_provider"] = (
            self.expression_provider.provider_id
        )
        provider_snapshot = self.expression_provider.snapshot()
        generation_calls = provider_snapshot.get("generation_calls")
        external_calls = provider_snapshot.get("external_model_calls")
        if (
            not isinstance(generation_calls, int)
            or isinstance(generation_calls, bool)
            or generation_calls < 0
            or not isinstance(external_calls, int)
            or isinstance(external_calls, bool)
            or external_calls < 0
        ):
            raise TypedExpressionError(
                "表达提供器最终调用统计无效",
                code="EXPRESSION_AUDIT_INVALID",
            )
        run["result"]["stats"]["expression_generation_calls"] = generation_calls
        run["result"]["stats"]["external_model_calls"] = external_calls
        run["external_model_calls"] = external_calls
        run["expression_generation_calls"] = generation_calls
        run.pop("trace_sha256", None)
        run["trace_sha256"] = hashlib.sha256(
            json.dumps(run, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return artifact


def run_autonomous(
    run_id: str,
    config: dict[str, Any] | None = None,
    *,
    expression_provider: ExpressionProvider | None = None,
) -> EmergentRunArtifact:
    return TypedExpressionLifeSession(
        run_id,
        config,
        expression_provider=expression_provider,
    ).run_full()


def branch_from_node(
    source: EmergentRunArtifact,
    *,
    run_id: str,
    from_node: str,
    changes: list[dict[str, Any]],
    expression_provider: ExpressionProvider | None = None,
) -> EmergentRunArtifact:
    config = deepcopy(source.run["config"])
    session = TypedExpressionLifeSession(
        run_id,
        config,
        branch_of={
            "run_id": source.run["run_id"],
            "branch_from_node_id": from_node,
            "condition_change_applied_after_node": True,
        },
        expression_provider=expression_provider,
    )
    return session.run_branch(source, from_node, changes)


def replay_saved(run: dict[str, Any]) -> dict[str, Any]:
    return deepcopy(run)


__all__ = [
    "ACTORS",
    "ENGINE_VERSION",
    "EmergentRunArtifact",
    "ExpressionProvider",
    "ModelValidationError",
    "SCHEMA",
    "SHEN",
    "TANG",
    "TRAITS",
    "TypedExpressionError",
    "TypedExpressionLifeSession",
    "branch_from_node",
    "default_config",
    "normalise_config",
    "replay_saved",
    "run_autonomous",
]
