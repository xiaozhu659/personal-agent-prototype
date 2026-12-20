"""Host-controlled negotiation loop with v61 progress rules.

The host enforces turn ownership, action contracts, own-source citations,
public-only history, exact duplicate stalls, finite budgets, failure-closed
provider accounting and post-run rule coordination.  For the v61 real path the
v41 provider exposes its reviewed legacy ``external_model_calls`` field as a
host shadow; the outer runner reports the underlying transport counters.  This
engine never constructs a model client and never reads credentials.
"""

from __future__ import annotations

from copy import deepcopy
import re
from typing import Any, Iterable, Protocol

from contracts import (
    ACTION_KINDS,
    BOUNDARY_KINDS,
    EPISTEMIC_STATUSES,
    SCHEMA,
    STOP_REASONS,
    ActorState,
    BasisCitation,
    BoundaryClaim,
    ContractError,
    DecisionContext,
    DecisionDraft,
    DecisionLimits,
    DecisionProviderSnapshot,
    DecisionRecord,
    DecisionRunResult,
    RuleTerms,
    ScenarioPublic,
    canonical_json,
    canonical_sha256,
)
from v61.progress_guard import ProgressGuard, unanswered_other_question
from v61.counter_willingness import (
    CounterWillingnessError,
    check_counter_willingness_for_state,
)
from v61.consistency_kernel import (
    ActorConsistencyError,
    ConstraintProfileError,
    check_actor_consistency,
)
from v61.temporal_policy import (
    TemporalPolicyError,
    boundary_may_declare_without_proposal,
    validate_temporal_action,
)


REASON_CODE = re.compile(r"^[A-Z0-9_]{2,80}$")
STOP_REASON_VALUES = set(STOP_REASONS) | {"stalled_no_progress"}


class DecisionEngineError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class DecisionProvider(Protocol):
    provider_id: str
    model_id: str

    def snapshot(self) -> DecisionProviderSnapshot:
        ...

    def decide(self, context: DecisionContext) -> DecisionDraft:
        ...


def _validate_text(
    value: Any,
    *,
    field: str,
    maximum: int,
    allow_none: bool = False,
) -> str | None:
    if value is None and allow_none:
        return None
    if not isinstance(value, str):
        raise DecisionEngineError(
            "DECISION_TEXT_INVALID",
            f"{field} 必须是字符串",
        )
    text = value.strip()
    if not text or len(text) > maximum:
        raise DecisionEngineError(
            "DECISION_TEXT_INVALID",
            f"{field} 长度超出 {maximum} 或为空",
        )
    if any(ord(char) < 32 and char not in "\t" for char in text):
        raise DecisionEngineError(
            "DECISION_TEXT_INVALID",
            f"{field} 含控制字符",
        )
    return text


def _validate_terms(
    terms: RuleTerms | None,
    scenario: ScenarioPublic,
) -> RuleTerms:
    if not isinstance(terms, RuleTerms):
        raise DecisionEngineError(
            "TERMS_REQUIRED",
            "该行动必须带完整公开条款",
        )
    if terms.topic != scenario.topic:
        raise DecisionEngineError(
            "TERMS_TOPIC_INVALID",
            "条款主题与当前场景不一致",
        )
    if terms.resource != scenario.resource:
        raise DecisionEngineError(
            "TERMS_RESOURCE_INVALID",
            "条款资源与当前场景不一致",
        )
    if terms.scope != "simulation_only":
        raise DecisionEngineError(
            "TERMS_SCOPE_INVALID",
            "Agent 只能提出仅限本轮模拟的试行条款",
        )
    for value in (terms.start_minute, terms.end_minute):
        if type(value) is not int:
            raise DecisionEngineError(
                "TERMS_TIME_INVALID",
                "条款时间必须是整数分钟",
            )
    if (
        terms.start_minute < scenario.start_window_minute
        or terms.end_minute > scenario.end_window_minute
        or terms.end_minute <= terms.start_minute
        or terms.end_minute - terms.start_minute > 480
    ):
        raise DecisionEngineError(
            "TERMS_TIME_INVALID",
            "条款时段落在场景窗口之外或长度无效",
        )
    if not isinstance(terms.effects, tuple):
        raise DecisionEngineError(
            "TERMS_EFFECTS_INVALID",
            "effects 必须是不可变字符串列表",
        )
    allowed_effects = set(scenario.requested_effects)
    seen_effects: set[str] = set()
    for effect in terms.effects:
        if (
            not isinstance(effect, str)
            or effect not in allowed_effects
            or effect in seen_effects
        ):
            raise DecisionEngineError(
                "TERMS_EFFECTS_INVALID",
                "effects 重复、未知或不在场景公开范围内",
            )
        seen_effects.add(effect)
    if not isinstance(terms.conditions, tuple) or len(terms.conditions) > 6:
        raise DecisionEngineError(
            "TERMS_CONDITIONS_INVALID",
            "conditions 必须是有限不可变字符串列表",
        )
    seen_conditions: set[str] = set()
    for condition in terms.conditions:
        checked = _validate_text(
            condition,
            field="terms.conditions",
            maximum=240,
        )
        assert checked is not None
        if checked in seen_conditions:
            raise DecisionEngineError(
                "TERMS_CONDITIONS_INVALID",
                "conditions 不能重复",
            )
        seen_conditions.add(checked)
    if not terms.effects and not terms.conditions:
        raise DecisionEngineError(
            "TERMS_EMPTY",
            "条款至少需要一项模拟内效果或公开条件",
        )
    return terms


def _public_corpus(history: Iterable[dict[str, Any]]) -> str:
    return "\n".join(canonical_json(item) for item in history)


def _validate_basis(
    draft: DecisionDraft,
    *,
    state: ActorState,
    history: list[dict[str, Any]],
) -> None:
    if not isinstance(draft.basis, tuple) or not 1 <= len(draft.basis) <= 4:
        raise DecisionEngineError(
            "BASIS_REQUIRED",
            "每个行动必须带一至四条行动者自己的公开依据",
        )
    facts = {item.fact_id: item for item in state.facts}
    records = {item["decision_id"]: item for item in history}
    seen: set[tuple[str, str]] = set()
    for citation in draft.basis:
        if not isinstance(citation, BasisCitation):
            raise DecisionEngineError(
                "BASIS_INVALID",
                "依据引用结构无效",
            )
        key = (citation.source_kind, citation.source_id)
        if key in seen:
            raise DecisionEngineError(
                "BASIS_DUPLICATE",
                "同一依据不能重复引用",
            )
        seen.add(key)
        if citation.source_kind == "own":
            fact = facts.get(citation.source_id)
            if fact is None:
                raise DecisionEngineError(
                    "BASIS_OWN_SOURCE_UNKNOWN",
                    "不能引用不存在或属于对方的私人依据",
                )
            if citation.epistemic_status not in EPISTEMIC_STATUSES:
                raise DecisionEngineError(
                    "BASIS_STATUS_INVALID",
                    "认识状态不在封闭集合内",
                )
            if (
                citation.epistemic_status != fact.epistemic_status
                or citation.statement != fact.text
            ):
                raise DecisionEngineError(
                    "BASIS_OWN_SOURCE_REWRITTEN",
                    "引用本人依据时不能重写成另一状态或正文",
                )
        elif citation.source_kind == "public":
            target = records.get(citation.source_id)
            if target is None:
                raise DecisionEngineError(
                    "BASIS_PUBLIC_SOURCE_UNKNOWN",
                    "公开依据必须指向本轮既有公开行动",
                )
            if citation.epistemic_status != "public_record":
                raise DecisionEngineError(
                    "BASIS_STATUS_INVALID",
                    "公开依据必须明确标为 public_record",
                )
            public_texts = {
                target.get("public_summary"),
                target.get("question"),
                (target.get("boundary") or {}).get("text"),
            }
            if citation.statement not in public_texts:
                raise DecisionEngineError(
                    "BASIS_PUBLIC_SOURCE_REWRITTEN",
                    "公开依据必须逐字引用既有公开文字",
                )
        else:
            raise DecisionEngineError(
                "BASIS_SOURCE_KIND_INVALID",
                "依据来源只能是 own 或 public",
            )


def _target(
    history: list[dict[str, Any]],
    reply_to: str | None,
) -> dict[str, Any] | None:
    if reply_to is None:
        return None
    return next(
        (item for item in history if item["decision_id"] == reply_to),
        None,
    )


def check_candidate_progress_policy(
    context: DecisionContext,
    draft: DecisionDraft,
) -> None:
    """Host policy checks that can fail before a paid model review."""

    try:
        validate_temporal_action(context.scenario, draft)
    except TemporalPolicyError as error:
        raise DecisionEngineError(error.code, str(error)) from None
    if draft.action != "ask":
        return
    unanswered = unanswered_other_question(
        list(context.public_history),
        actor_id=context.actor_id,
        topic=context.scenario.topic,
    )
    if unanswered is not None:
        raise DecisionEngineError(
            "QUESTION_ANSWERED_WITH_QUESTION",
            "对方的问题尚未得到实质答复，不能用另一个问题代替回答",
        )


def validate_decision(
    draft: DecisionDraft,
    *,
    expected_actor_id: str,
    scenario: ScenarioPublic,
    state: ActorState,
    all_states: dict[str, ActorState],
    history: list[dict[str, Any]],
) -> None:
    if not isinstance(draft, DecisionDraft):
        raise DecisionEngineError(
            "DECISION_DRAFT_INVALID",
            "决策提供器必须返回 DecisionDraft",
        )
    if draft.actor_id != expected_actor_id:
        raise DecisionEngineError(
            "DECISION_ACTOR_INVALID",
            "Agent 不能替另一位行动者发言或决定",
        )
    if draft.action not in ACTION_KINDS:
        raise DecisionEngineError(
            "DECISION_ACTION_INVALID",
            "行动类型不在九类封闭集合内",
        )
    if draft.topic != scenario.topic:
        raise DecisionEngineError(
            "DECISION_TOPIC_INVALID",
            "行动主题与当前公开场景不一致",
        )
    consistency_context = DecisionContext(
        actor_id=expected_actor_id,
        round_index=1,
        scenario=scenario,
        private_state=state,
        public_history=tuple(deepcopy(history)),
        limits=DecisionLimits(),
    )
    try:
        check_actor_consistency(
            consistency_context,
            draft,
        )
    except ConstraintProfileError as error:
        raise DecisionEngineError(error.code, str(error)) from None
    except ActorConsistencyError as error:
        raise DecisionEngineError(error.code, str(error)) from None
    try:
        check_counter_willingness_for_state(
            expected_actor_id,
            state,
            draft,
        )
    except CounterWillingnessError as error:
        raise DecisionEngineError(error.code, str(error)) from None
    if not isinstance(draft.reason_code, str) or not REASON_CODE.fullmatch(
        draft.reason_code
    ):
        raise DecisionEngineError(
            "DECISION_REASON_CODE_INVALID",
            "reason_code 必须是大写机器码",
        )
    _validate_text(
        draft.public_summary,
        field="public_summary",
        maximum=600,
    )
    if draft.question is not None:
        _validate_text(draft.question, field="question", maximum=300)
    _validate_basis(draft, state=state, history=history)

    target = _target(history, draft.reply_to)
    if draft.reply_to is not None and target is None:
        raise DecisionEngineError(
            "DECISION_REPLY_TARGET_UNKNOWN",
            "回应必须指向本轮已经公开的行动",
        )
    if target is not None and target["actor_id"] == draft.actor_id:
        raise DecisionEngineError(
            "DECISION_SELF_REPLY_INVALID",
            "当前行动必须回应另一行动者的公开行动，不能自问自答",
        )
    progress_context = DecisionContext(
        actor_id=expected_actor_id,
        round_index=1,
        scenario=scenario,
        private_state=state,
        public_history=tuple(deepcopy(history)),
        limits=DecisionLimits(),
    )
    check_candidate_progress_policy(progress_context, draft)

    proposal_actions = {"propose", "counterpropose"}
    if draft.action in proposal_actions:
        _validate_terms(draft.terms, scenario)
        if draft.question is not None or draft.boundary is not None:
            raise DecisionEngineError(
                "DECISION_FIELDS_INVALID",
                "提议或反提议不能夹带追问或边界声明字段",
            )
        if draft.action == "counterpropose":
            if target is None or target["action"] not in {
                "propose",
                "counterpropose",
                "hold_boundary",
            }:
                raise DecisionEngineError(
                    "DECISION_COUNTER_TARGET_INVALID",
                    "反提议必须回应对方公开的提案、反提议或边界",
                )
            if (
                target["action"] in proposal_actions
                and draft.terms.to_dict() == target.get("terms")
            ):
                raise DecisionEngineError(
                    "DECISION_COUNTER_UNCHANGED",
                    "反提议必须实际调整公开条款",
                )
        elif target is not None and target["action"] not in {
            "ask",
            "initiate",
            "hold_boundary",
        }:
            raise DecisionEngineError(
                "DECISION_PROPOSAL_TARGET_INVALID",
                "提议只能首次提出或公开回应追问、发起与边界",
            )
        return

    if draft.terms is not None:
        raise DecisionEngineError(
            "DECISION_FIELDS_INVALID",
            "只有提议或反提议可以携带完整条款",
        )
    if draft.action == "accept_trial":
        if (
            not isinstance(draft.reply_to, str)
            or target is None
            or target["action"] not in proposal_actions
        ):
            raise DecisionEngineError(
                "DECISION_ACCEPT_TARGET_INVALID",
                "接受试行必须指向另一方当前公开的提案或反提议",
            )
        if draft.trial_ready or draft.question or draft.boundary:
            raise DecisionEngineError(
                "DECISION_FIELDS_INVALID",
                "接受试行不能夹带提案条款、追问或边界字段",
            )
        return
    if draft.action == "ask":
        if draft.question is None:
            raise DecisionEngineError(
                "DECISION_QUESTION_REQUIRED",
                "追问必须带真实公开问题",
            )
        if draft.trial_ready or draft.boundary:
            raise DecisionEngineError(
                "DECISION_FIELDS_INVALID",
                "追问不能标为可试行或携带边界声明",
            )
        if target is not None and target["action"] not in {
            "propose",
            "counterpropose",
            "initiate",
            "ask",
            "hold_boundary",
        }:
            raise DecisionEngineError(
                "DECISION_ASK_TARGET_INVALID",
                "追问不能指向接纳、拒绝、暂缓或退出行动",
            )
        return
    if draft.action == "hold_boundary":
        if (
            target is not None
            and target["action"] not in proposal_actions | {"ask"}
        ):
            raise DecisionEngineError(
                "DECISION_BOUNDARY_TARGET_INVALID",
                "保留边界必须回应另一方实际提出的条款或追问",
            )
        if not isinstance(draft.boundary, BoundaryClaim):
            raise DecisionEngineError(
                "DECISION_BOUNDARY_REQUIRED",
                "保留边界必须公开具体边界声明",
            )
        if draft.boundary.kind not in BOUNDARY_KINDS:
            raise DecisionEngineError(
                "DECISION_BOUNDARY_KIND_INVALID",
                "边界类别不在封闭集合内",
            )
        for value, maximum, name in (
            (draft.boundary.code, 80, "boundary.code"),
            (draft.boundary.blocked_effect, 80, "boundary.blocked_effect"),
            (draft.boundary.text, 300, "boundary.text"),
        ):
            _validate_text(value, field=name, maximum=maximum)
        if draft.trial_ready or draft.question is not None:
            raise DecisionEngineError(
                "DECISION_FIELDS_INVALID",
                "保留边界不能同时标为可试行或携带追问",
            )
        if draft.boundary.blocked_effect not in scenario.requested_effects:
            raise DecisionEngineError(
                "DECISION_BOUNDARY_EFFECT_INVALID",
                "边界必须说明触及场景中的哪项公开效果",
            )
        if (
            target is None
            and not boundary_may_declare_without_proposal(
                scenario,
                draft.boundary.blocked_effect,
            )
        ):
            raise DecisionEngineError(
                "DECISION_BOUNDARY_TARGET_INVALID",
                "只有不可排期的隐私许可或现实决定可以不依附提案直接保留边界",
            )
        return
    if draft.action == "initiate":
        if draft.reply_to is not None or draft.trial_ready or draft.boundary or draft.question:
            raise DecisionEngineError(
                "DECISION_FIELDS_INVALID",
                "主动发起不能夹带条款、追问、边界或既有回应目标",
            )
        return
    if draft.action in {"defer", "refuse", "exit"}:
        if draft.trial_ready or draft.question is not None:
            raise DecisionEngineError(
                "DECISION_FIELDS_INVALID",
                "暂缓、拒绝和退出不能伪装成可试行或追问",
            )
        if draft.action in {"defer", "refuse"} and draft.boundary is not None:
            raise DecisionEngineError(
                "DECISION_FIELDS_INVALID",
                "只有保留边界或说明退出原因时可携带边界声明",
            )
        if draft.boundary is not None:
            if (
                not isinstance(draft.boundary, BoundaryClaim)
                or draft.boundary.kind not in BOUNDARY_KINDS
                or draft.boundary.blocked_effect not in scenario.requested_effects
            ):
                raise DecisionEngineError(
                    "DECISION_BOUNDARY_INVALID",
                    "退出携带的边界声明无效",
                )
        return
    raise DecisionEngineError(
        "DECISION_ACTION_INVALID",
        "未知行动类型",
    )


def _assert_no_other_private_leak(
    draft: DecisionDraft,
    *,
    current_actor_id: str,
    all_states: dict[str, ActorState],
    history: list[dict[str, Any]],
) -> None:
    payload = canonical_json(draft.public_payload())
    already_public = _public_corpus(history)
    for actor_id, state in all_states.items():
        if actor_id == current_actor_id:
            continue
        private_texts = [item.text for item in state.facts]
        private_texts.extend(item.text for item in state.boundaries)
        for text in private_texts:
            if len(text) < 8 or text in already_public:
                continue
            if text in payload:
                raise DecisionEngineError(
                    "PRIVATE_OTHER_ACTOR_TEXT_LEAK",
                    "公开行动包含尚未公开的对方私人原文",
                )


def _make_record(
    draft: DecisionDraft,
    *,
    decision_id: str,
    round_index: int,
) -> DecisionRecord:
    payload = draft.public_payload()
    signature = canonical_sha256(payload)
    record = DecisionRecord(
        decision_id=decision_id,
        round_index=round_index,
        actor_id=draft.actor_id,
        action=draft.action,
        topic=draft.topic,
        reply_to=draft.reply_to,
        terms=payload["terms"],
        question=payload["question"],
        reason_code=draft.reason_code,
        boundary=payload["boundary"],
        trial_ready=draft.trial_ready,
        basis=payload["basis"],
        public_summary=draft.public_summary,
        signature_sha256=signature,
    )
    material = record.public_view()
    record.record_sha256 = canonical_sha256(material)
    return record


def _unresolved_asks(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unresolved: list[dict[str, Any]] = []
    for index, item in enumerate(history):
        if item["action"] != "ask":
            continue
        answered = any(
            later["actor_id"] != item["actor_id"]
            and later.get("reply_to") == item["decision_id"]
            for later in history[index + 1:]
        )
        if not answered:
            unresolved.append(item)
    return unresolved


def _topic_convergence(
    history: list[dict[str, Any]],
    topic: str,
) -> tuple[bool, dict[str, Any] | None, dict[str, Any] | None, str]:
    records = [item for item in history if item["topic"] == topic]
    offers = [
        item for item in records
        if item["action"] in {"propose", "counterpropose"}
    ]
    if not offers:
        return False, None, None, "no_public_proposal"
    offer = offers[-1]
    if offer["trial_ready"] is not True:
        return False, offer, None, "proposer_not_trial_ready"
    offer_position = records.index(offer)
    after = records[offer_position + 1:]
    blocking = next(
        (
            item for item in after
            if item["action"] in {
                "ask",
                "defer",
                "refuse",
                "hold_boundary",
                "exit",
            }
        ),
        None,
    )
    if blocking is not None:
        return False, offer, None, f"blocked_by_{blocking['action']}"
    acceptance = next(
        (
            item for item in after
            if item["action"] == "accept_trial"
            and item["reply_to"] == offer["decision_id"]
            and item["actor_id"] != offer["actor_id"]
        ),
        None,
    )
    if acceptance is None:
        return False, offer, None, "other_actor_has_not_accepted"
    if _unresolved_asks(records):
        return False, offer, acceptance, "unanswered_public_question"
    return True, offer, acceptance, "unique_proposal_explicitly_accepted"


def _coordinate(
    history: list[dict[str, Any]],
    *,
    topic_order: tuple[str, ...],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    rule_drafts: list[dict[str, Any]] = []
    open_items: list[dict[str, Any]] = []
    pending_human: list[dict[str, Any]] = []
    pending_ids: set[str] = set()

    for topic in topic_order:
        converged, offer, acceptance, reason = _topic_convergence(
            history,
            topic,
        )
        records = [item for item in history if item["topic"] == topic]
        if converged:
            assert offer is not None and acceptance is not None
            terms = deepcopy(offer["terms"])
            rule_drafts.append({
                "draft_id": f"rule-draft-{len(rule_drafts) + 1:03d}",
                "topic": topic,
                "status": "pending_human_confirmation",
                "scope": "simulation_only",
                "terms": terms,
                "terms_sha256": canonical_sha256(terms),
                "source_decision_ids": [
                    offer["decision_id"],
                    acceptance["decision_id"],
                ],
                "proposer_actor_id": offer["actor_id"],
                "accepting_actor_id": acceptance["actor_id"],
                "coordinator_copied_public_terms_verbatim": True,
                "human_confirmed": False,
            })
        else:
            last = records[-1] if records else None
            action = last["action"] if last else "none"
            kind = {
                "exit": "agent_exited_simulation",
                "defer": "deferred_topic",
                "refuse": "unaccepted_proposal",
                "hold_boundary": "human_only_boundary",
            }.get(action, "unresolved_topic")
            open_items.append({
                "item_id": f"open-{len(open_items) + 1:03d}",
                "kind": kind,
                "topic": topic,
                "reason": reason,
                "last_decision_id": last["decision_id"] if last else None,
                "summary": last["public_summary"] if last else "尚无公开行动",
                "decided_by_agent": False,
                "reality_action_taken": False,
            })

    for item in history:
        if item["action"] == "hold_boundary":
            boundary = item.get("boundary") or {}
            if item["decision_id"] in pending_ids:
                continue
            pending_ids.add(item["decision_id"])
            pending_human.append({
                "pending_id": f"human-{len(pending_human) + 1:03d}",
                "decision_id": item["decision_id"],
                "actor_id": item["actor_id"],
                "kind": boundary.get("kind", "non_delegable"),
                "code": boundary.get("code", "UNKNOWN_BOUNDARY"),
                "topic": item["topic"],
                "question_for_human": boundary.get("text", ""),
                "simulation_rule": (
                    "Agent 未替本人同意该事项；运行继续，但只把公开边界"
                    "留到结果页集中呈现。"
                ),
                "agent_can_decide": False,
                "human_confirmation_required": True,
                "reality_action_taken": False,
            })

    unresolved = _unresolved_asks(history)
    for item in unresolved:
        if any(
            entry.get("last_decision_id") == item["decision_id"]
            and entry.get("kind") == "unresolved_topic"
            for entry in open_items
        ):
            continue
        open_items.append({
            "item_id": f"open-{len(open_items) + 1:03d}",
            "kind": "unanswered_question",
            "topic": item["topic"],
            "reason": "public_question_has_no_later_reply",
            "last_decision_id": item["decision_id"],
            "summary": item.get("question") or "",
            "decided_by_agent": False,
            "reality_action_taken": False,
        })
    return rule_drafts, open_items, pending_human


def _snapshot_number(snapshot: DecisionProviderSnapshot, key: str) -> int:
    if not isinstance(snapshot, DecisionProviderSnapshot):
        raise DecisionEngineError(
            "PROVIDER_SNAPSHOT_INVALID",
            "决策提供器必须返回受控快照",
        )
    value = getattr(snapshot, key)
    if type(value) is not int or value < 0:
        raise DecisionEngineError(
            "PROVIDER_SNAPSHOT_INVALID",
            f"提供器快照 {key} 无效",
        )
    return value


def run_negotiation(
    *,
    scenario: ScenarioPublic,
    states: dict[str, ActorState],
    provider: DecisionProvider,
    limits: DecisionLimits | None = None,
) -> DecisionRunResult:
    limits = limits or DecisionLimits()
    if (
        not isinstance(limits.max_rounds, int)
        or not isinstance(limits.max_decisions, int)
        or isinstance(limits.max_rounds, bool)
        or isinstance(limits.max_decisions, bool)
        or not 1 <= limits.max_rounds <= 12
        or not 1 <= limits.max_decisions <= 24
    ):
        raise DecisionEngineError(
            "DECISION_LIMIT_INVALID",
            "轮次或决策次数上限无效",
        )
    if (
        len(scenario.participant_order) != 2
        or len(set(scenario.participant_order)) != 2
        or set(scenario.participant_order) != set(states)
    ):
        raise DecisionEngineError(
            "PARTICIPANT_STATE_INVALID",
            "本版只接受两位各有独立私人状态的参与者",
        )
    for actor_id in scenario.participant_order:
        state = states[actor_id]
        if state.actor_id != actor_id:
            raise DecisionEngineError(
                "PARTICIPANT_STATE_INVALID",
                "参与者编号与私人状态不一致",
            )
        if not state.facts:
            raise DecisionEngineError(
                "PARTICIPANT_FACTS_REQUIRED",
                "每位合成 Agent 至少需要一条自己的事实",
            )
        if not (
            scenario.start_window_minute
            <= state.preferred_start_minute
            < state.preferred_end_minute
            <= scenario.end_window_minute
        ):
            raise DecisionEngineError(
                "PARTICIPANT_WINDOW_INVALID",
                "合成 Agent 偏好时段落在场景窗口之外",
            )
        if not (
            state.acceptable_start_minute
            <= state.preferred_start_minute
            and state.preferred_end_minute <= state.acceptable_end_minute
        ):
            raise DecisionEngineError(
                "PARTICIPANT_WINDOW_INVALID",
                "合成 Agent 可接受范围没有覆盖其偏好时段",
            )

    before = provider.snapshot()
    _snapshot_number(before, "decision_calls")
    _snapshot_number(before, "external_model_calls")
    if not provider.provider_id or not provider.model_id:
        raise DecisionEngineError(
            "PROVIDER_IDENTITY_INVALID",
            "提供器与策略身份必须非空",
        )

    history: list[dict[str, Any]] = []
    records: list[DecisionRecord] = []
    seen_signatures: dict[str, str] = {}
    progress_guard = ProgressGuard(states)
    stop_reason: str | None = None
    stop_detail: dict[str, Any] = {}
    rounds_started = 0

    for round_index in range(1, limits.max_rounds + 1):
        rounds_started = round_index
        for actor_id in scenario.participant_order:
            if len(records) >= limits.max_decisions:
                stop_reason = "decision_budget_reached"
                stop_detail = {"max_decisions": limits.max_decisions}
                break
            context = DecisionContext(
                actor_id=actor_id,
                round_index=round_index,
                scenario=scenario,
                private_state=states[actor_id],
                public_history=tuple(deepcopy(history)),
                limits=limits,
            )
            snapshot_before = provider.snapshot()
            try:
                draft = provider.decide(context)
            except ContractError as error:
                raise DecisionEngineError(error.code, str(error)) from error
            except Exception as error:
                raise DecisionEngineError(
                    "PROVIDER_DECISION_FAILED",
                    "决策提供器失败，运行失败关闭且不自动重试",
                ) from error
            snapshot_after = provider.snapshot()
            decision_delta = (
                _snapshot_number(snapshot_after, "decision_calls")
                - _snapshot_number(snapshot_before, "decision_calls")
            )
            external_delta = (
                _snapshot_number(snapshot_after, "external_model_calls")
                - _snapshot_number(snapshot_before, "external_model_calls")
            )
            if decision_delta != 1:
                raise DecisionEngineError(
                    "PROVIDER_CALL_COUNT_INVALID",
                    "一次行动机会必须且只能产生一次决策调用",
                )
            if external_delta != 0:
                raise DecisionEngineError(
                    "EXTERNAL_MODEL_CALL_NOT_AUTHORIZED",
                    "v61 提供器的宿主影子外部计数必须为零，底层调用由外层报告",
                )

            validate_decision(
                draft,
                expected_actor_id=actor_id,
                scenario=scenario,
                state=states[actor_id],
                all_states=states,
                history=history,
            )
            _assert_no_other_private_leak(
                draft,
                current_actor_id=actor_id,
                all_states=states,
                history=history,
            )
            record = _make_record(
                draft,
                decision_id=f"D-{len(records) + 1:04d}",
                round_index=round_index,
            )
            prior_id = seen_signatures.get(record.signature_sha256)
            if prior_id is not None:
                stop_reason = "stalled_duplicate"
                stop_detail = {
                    "actor_id": actor_id,
                    "attempted_signature_sha256": record.signature_sha256,
                    "prior_decision_id": prior_id,
                    "duplicate_not_appended": True,
                }
                break
            progress_stop = progress_guard.evaluate(history, draft)
            if progress_stop is not None:
                stop_reason = "stalled_no_progress"
                stop_detail = {
                    **progress_stop,
                    "attempted_signature_sha256": record.signature_sha256,
                }
                break
            seen_signatures[record.signature_sha256] = record.decision_id
            records.append(record)
            history.append(record.to_dict())

            if draft.action == "exit":
                stop_reason = "explicit_exit"
                stop_detail = {"decision_id": record.decision_id}
                break
            if draft.action == "defer":
                stop_reason = "explicit_defer"
                stop_detail = {"decision_id": record.decision_id}
                break
            if draft.action == "refuse":
                stop_reason = "explicit_refuse"
                stop_detail = {"decision_id": record.decision_id}
                break
            if draft.action == "accept_trial":
                converged, offer, acceptance, _ = _topic_convergence(
                    history,
                    scenario.topic,
                )
                if converged and offer is not None and acceptance is not None:
                    stop_reason = "converged"
                    stop_detail = {
                        "offer_decision_id": offer["decision_id"],
                        "acceptance_decision_id": acceptance["decision_id"],
                    }
                    break
            if len(records) >= limits.max_decisions:
                stop_reason = "decision_budget_reached"
                stop_detail = {"max_decisions": limits.max_decisions}
                break
        if stop_reason is not None:
            break

    if stop_reason is None:
        stop_reason = "round_budget_reached"
        stop_detail = {"max_rounds": limits.max_rounds}
    if stop_reason not in STOP_REASON_VALUES:
        raise DecisionEngineError(
            "STOP_REASON_INVALID",
            "未登记的停止原因",
        )

    final_snapshot = provider.snapshot()
    external_delta = (
        _snapshot_number(final_snapshot, "external_model_calls")
        - _snapshot_number(before, "external_model_calls")
    )
    if external_delta != 0:
        raise DecisionEngineError(
            "EXTERNAL_MODEL_CALL_NOT_AUTHORIZED",
            "v61 运行结束后发现宿主影子外部计数漂移",
        )
    rule_drafts, open_items, pending_human = _coordinate(
        history,
        topic_order=(scenario.topic,),
    )
    provider_report = {
        **final_snapshot.to_dict(),
        "decision_calls_this_run": (
            final_snapshot.decision_calls - before.decision_calls
        ),
        "external_model_calls_this_run": external_delta,
        "failure_retry_enabled": False,
        "network_or_key_accessed_by_engine": False,
    }
    participants = [
        {
            "actor_id": actor_id,
            "display_name": states[actor_id].display_name,
            "private_state_sha256": canonical_sha256(
                states[actor_id].to_dict()
            ),
        }
        for actor_id in scenario.participant_order
    ]
    result = DecisionRunResult(
        schema=SCHEMA,
        scenario=scenario.to_dict(),
        participants=participants,
        decisions=[record.to_dict() for record in records],
        rounds_started=rounds_started,
        decision_count=len(records),
        provider=provider_report,
        limits=limits.to_dict(),
        stop_reason=stop_reason,
        stop_detail=stop_detail,
        rule_drafts=rule_drafts,
        open_items=open_items,
        pending_human=pending_human,
        external_model_calls=external_delta,
        api_key_access=False,
        real_profile_access=False,
    )
    material = result.to_dict()
    material.pop("report_sha256", None)
    result.report_sha256 = canonical_sha256(material)
    return result


__all__ = [
    "check_candidate_progress_policy",
    "DecisionEngineError",
    "DecisionProvider",
    "run_negotiation",
    "validate_decision",
]
