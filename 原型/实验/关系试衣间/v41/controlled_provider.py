"""Model-facing decision provider for v41 with host-compatible accounting.

The provider turns one v33 DecisionContext into a strict JSON generation
request, parses the candidate, asks a separate same-model port to review it
and returns a v33 DecisionDraft only after both structured stages pass.

The frozen v33 loop reserves the word ``external_model_calls`` for its
offline-only contract and rejects any positive delta.  This wrapper therefore
exposes zero on that legacy field while reporting the real port counters in
``snapshot().extra`` and in the outer v41 report.  The zero is a host shadow,
not a claim that no model call occurred.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
from typing import Any, Callable

from decision_contract import (
    MAX_CANDIDATE_BYTES,
    MAX_RAW_REVIEW_BYTES,
    DecisionBundle,
    DecisionContractError,
    DecisionReview,
    generation_request,
    parse_decision_candidate,
    parse_decision_review,
    review_request,
    seal_decision_frame,
)
from contracts import (
    DecisionContext,
    DecisionDraft,
    DecisionProviderSnapshot,
)


PROVIDER_ID = "v41-controlled-autonomous-decision-port"


class DecisionPortError(RuntimeError):
    """Failure safe to persist without exposing candidate or review text."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _snapshot_port(port: object, call_key: str) -> tuple[int, int]:
    try:
        snapshot = port.snapshot()  # type: ignore[attr-defined]
    except Exception as error:
        raise DecisionPortError(
            "决策端口无法返回调用计数",
            code="DECISION_PORT_SNAPSHOT_INVALID",
        ) from error
    if not isinstance(snapshot, dict):
        raise DecisionPortError(
            "决策端口快照必须是对象",
            code="DECISION_PORT_SNAPSHOT_INVALID",
        )
    calls = snapshot.get(call_key)
    external = snapshot.get("external_model_calls")
    if (
        type(calls) is not int
        or type(external) is not int
        or calls < 0
        or external < 0
    ):
        raise DecisionPortError(
            "决策端口调用计数无效",
            code="DECISION_PORT_SNAPSHOT_INVALID",
        )
    return calls, external


def _capture(raw: object, *, limit: int) -> dict[str, Any]:
    if not isinstance(raw, str):
        return {
            "raw": None,
            "sha256": None,
            "bytes": None,
            "omitted_due_to_limit": False,
        }
    encoded = raw.encode("utf-8", errors="strict")
    omitted = len(encoded) > limit
    return {
        "raw": None if omitted else raw,
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "bytes": len(encoded),
        "omitted_due_to_limit": omitted,
    }


def _safe_code(error: BaseException, fallback: str) -> str:
    code = getattr(error, "code", None)
    if isinstance(code, str) and code:
        return code
    return fallback


class ControlledDecisionProvider:
    """Bridge two v41 model ports into the unmodified v33 decision loop."""

    provider_id = PROVIDER_ID

    def __init__(
        self,
        generator: object,
        reviewer: object,
        *,
        allow_external_model_calls: bool = False,
        on_attempt: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        generator_id = getattr(generator, "provider_id", None)
        reviewer_id = getattr(reviewer, "reviewer_id", None)
        generator_model = getattr(generator, "model_id", None)
        reviewer_model = getattr(reviewer, "model_id", None)
        for value in (
            generator_id,
            reviewer_id,
            generator_model,
            reviewer_model,
        ):
            if not isinstance(value, str) or not value.strip():
                raise DecisionPortError(
                    "决策生成或复核端口身份无效",
                    code="DECISION_PORT_IDENTITY_INVALID",
                )
        if generator is reviewer or generator_id == reviewer_id:
            raise DecisionPortError(
                "生成与复核必须是两个独立端口对象和身份",
                code="DECISION_PORT_IDENTITY_INVALID",
            )
        if type(allow_external_model_calls) is not bool:
            raise DecisionPortError(
                "外部调用开关必须是布尔值",
                code="DECISION_PORT_CONFIG_INVALID",
            )
        if on_attempt is not None and not callable(on_attempt):
            raise DecisionPortError(
                "证据回调必须可调用",
                code="DECISION_PORT_CONFIG_INVALID",
            )
        self._generator = generator
        self._reviewer = reviewer
        self.model_id = generator_model
        self.generator_id = generator_id
        self.reviewer_id = reviewer_id
        self.generator_model = generator_model
        self.reviewer_model = reviewer_model
        self._allow_external_model_calls = allow_external_model_calls
        self._on_attempt = on_attempt
        self._decision_calls = 0
        self._public_attempts: list[dict[str, Any]] = []
        self._evidence_attempts: list[dict[str, Any]] = []
        self._last_evidence: dict[str, Any] | None = None

    @property
    def public_attempts(self) -> list[dict[str, Any]]:
        return deepcopy(self._public_attempts)

    @property
    def evidence_attempts(self) -> list[dict[str, Any]]:
        return deepcopy(self._evidence_attempts)

    @property
    def last_evidence(self) -> dict[str, Any] | None:
        return deepcopy(self._last_evidence)

    def snapshot(self) -> DecisionProviderSnapshot:
        generation_calls, generation_external = _snapshot_port(
            self._generator,
            "generation_calls",
        )
        review_calls, review_external = _snapshot_port(
            self._reviewer,
            "review_calls",
        )
        return DecisionProviderSnapshot(
            provider_id=self.provider_id,
            model_id=self.model_id,
            decision_calls=self._decision_calls,
            external_model_calls=0,
            extra={
                "v33_external_model_calls_is_host_shadow": True,
                "underlying_generation_calls": generation_calls,
                "underlying_review_calls": review_calls,
                "underlying_generator_external_model_calls": (
                    generation_external
                ),
                "underlying_reviewer_external_model_calls": review_external,
                "underlying_external_model_calls": (
                    generation_external + review_external
                ),
                "same_model_two_call_review": (
                    self.generator_model == self.reviewer_model
                ),
                "review_model_independence": False,
            },
        )

    def decide(self, context: DecisionContext) -> DecisionDraft:
        self._decision_calls += 1
        frame = seal_decision_frame(context)
        before_generation, before_generation_external = _snapshot_port(
            self._generator,
            "generation_calls",
        )
        before_review, before_review_external = _snapshot_port(
            self._reviewer,
            "review_calls",
        )
        raw_generated: str | None = None
        raw_reviewed: str | None = None
        bundle: DecisionBundle | None = None
        review: DecisionReview | None = None
        accepted = False
        failure: DecisionPortError | None = None
        stage = "generation"
        try:
            request = generation_request(context)
            generated = self._generator.generate(deepcopy(request))  # type: ignore[attr-defined]
            if isinstance(generated, str):
                raw_generated = generated
            else:
                raise DecisionPortError(
                    "生成端口没有返回 JSON 文本",
                    code="DECISION_CANDIDATE_INVALID",
                )
            stage = "candidate_parse"
            bundle = parse_decision_candidate(raw_generated, context)
            (
                generation_after_parse,
                generation_external_after_parse,
            ) = _snapshot_port(
                self._generator,
                "generation_calls",
            )
            generation_external_delta_after_parse = (
                generation_external_after_parse
                - before_generation_external
            )
            allowed_generation_external = (
                {0, 1} if self._allow_external_model_calls else {0}
            )
            if (
                generation_after_parse - before_generation != 1
                or generation_external_delta_after_parse
                not in allowed_generation_external
            ):
                raise DecisionPortError(
                    "生成阶段的调用计数或外部调用不符合端口合同",
                    code="DECISION_PORT_ACCOUNTING_INVALID",
                )
            stage = "review"
            raw_reviewed = self._reviewer.review(  # type: ignore[attr-defined]
                deepcopy(review_request(context, bundle))
            )
            if not isinstance(raw_reviewed, str):
                raw_reviewed = None
                raise DecisionPortError(
                    "复核端口没有返回 JSON 文本",
                    code="DECISION_REVIEW_INVALID",
                )
            stage = "review_parse"
            review = parse_decision_review(raw_reviewed, context, bundle)
            if not review.accepted:
                raise DecisionPortError(
                    "模型复核未通过，主机不接纳该决定",
                    code="DECISION_REVIEW_REJECTED",
                )
            accepted = True
        except DecisionPortError as error:
            failure = error
        except DecisionContractError as error:
            failure = DecisionPortError(str(error), code=error.code)
        except Exception as error:
            failure = DecisionPortError(
                "决策端口失败，不自动重试",
                code=_safe_code(error, "DECISION_PORT_EXECUTION_FAILED"),
            )

        try:
            after_generation, after_generation_external = _snapshot_port(
                self._generator,
                "generation_calls",
            )
            after_review, after_review_external = _snapshot_port(
                self._reviewer,
                "review_calls",
            )
        except DecisionPortError as error:
            after_generation = before_generation
            after_generation_external = before_generation_external
            after_review = before_review
            after_review_external = before_review_external
            accepted = False
            if failure is None:
                failure = error

        generation_delta = after_generation - before_generation
        review_delta = after_review - before_review
        generation_external_delta = (
            after_generation_external - before_generation_external
        )
        review_external_delta = after_review_external - before_review_external
        external_delta = generation_external_delta + review_external_delta
        if (
            generation_delta < 0
            or review_delta < 0
            or generation_external_delta < 0
            or review_external_delta < 0
        ):
            accepted = False
            if failure is None:
                failure = DecisionPortError(
                    "决策端口计数倒退",
                    code="DECISION_PORT_ACCOUNTING_INVALID",
                )
        elif failure is None:
            if generation_delta != 1 or review_delta != 1:
                accepted = False
                failure = DecisionPortError(
                    "一次行动必须且只能生成一次、复核一次",
                    code="DECISION_PORT_ACCOUNTING_INVALID",
                )
            else:
                allowed_external = {0, 2} if self._allow_external_model_calls else {0}
                if external_delta not in allowed_external:
                    accepted = False
                    failure = DecisionPortError(
                        "决策端口报告了未预期的外部模型调用",
                        code="EXTERNAL_MODEL_CALL_INVALID",
                    )

        if failure is not None:
            accepted = False
        generated_capture = _capture(
            raw_generated,
            limit=MAX_CANDIDATE_BYTES,
        )
        reviewed_capture = _capture(
            raw_reviewed,
            limit=MAX_RAW_REVIEW_BYTES,
        )
        result_code = failure.code if failure is not None else ""
        action = bundle.draft.action if bundle is not None else None
        candidate_digest = (
            bundle.candidate_digest if bundle is not None else None
        )
        evidence: dict[str, Any] = {
            "case_id": context.scenario.scenario_id,
            "actor_id": context.actor_id,
            "round_index": context.round_index,
            "stage": stage,
            "review_accepted": accepted,
            "result_code": result_code,
            "action": action,
            "frame_digest": frame["frame_digest"],
            "candidate_digest": candidate_digest,
            "verdict": review.verdict if review is not None else "",
            "review_dimensions": (
                {
                    key: value
                    for key, value in review.to_dict().items()
                    if key not in {"frame_digest", "candidate_digest"}
                }
                if review is not None
                else None
            ),
            "generation_calls_delta": generation_delta,
            "review_calls_delta": review_delta,
            "external_model_calls_delta": external_delta,
            "generated": generated_capture,
            "reviewed": reviewed_capture,
            "parsed_decision": (
                deepcopy(bundle.candidate) if bundle is not None else None
            ),
        }
        public = {
            "case_id": context.scenario.scenario_id,
            "actor_id": context.actor_id,
            "round_index": context.round_index,
            "stage": stage,
            "review_accepted": accepted,
            "result_code": result_code,
            "action": action,
            "frame_digest": frame["frame_digest"],
            "candidate_digest": candidate_digest,
            "verdict": review.verdict if review is not None else "",
            "generation_calls_delta": generation_delta,
            "review_calls_delta": review_delta,
            "external_model_calls_delta": external_delta,
            "generated_raw_saved": generated_capture["raw"] is not None,
            "reviewed_raw_saved": reviewed_capture["raw"] is not None,
            "generated_raw_digest": generated_capture["sha256"],
            "reviewed_raw_digest": reviewed_capture["sha256"],
            "same_model_two_call_review": (
                self.generator_model == self.reviewer_model
            ),
            "review_model_independence": False,
            "host_shadow_external_model_calls": 0,
        }
        self._public_attempts.append(deepcopy(public))
        callback_failure: BaseException | None = None
        if self._on_attempt is not None:
            try:
                self._on_attempt(deepcopy(evidence))
            except Exception as error:
                callback_failure = error
        if callback_failure is not None:
            accepted = False
            failure = DecisionPortError(
                "决策证据持久化失败，运行失败关闭",
                code=_safe_code(
                    callback_failure,
                    "DECISION_EVIDENCE_PERSIST_FAILED",
                ),
            )
            evidence["review_accepted"] = False
            evidence["result_code"] = failure.code
            public["review_accepted"] = False
            public["result_code"] = failure.code
            self._public_attempts[-1] = deepcopy(public)
        self._evidence_attempts.append(deepcopy(evidence))
        self._last_evidence = evidence
        if failure is not None:
            raise failure
        if bundle is None:
            raise DecisionPortError(
                "缺少已接纳的决定",
                code="DECISION_PORT_EXECUTION_FAILED",
            )
        return bundle.draft


__all__ = [
    "ControlledDecisionProvider",
    "DecisionPortError",
    "PROVIDER_ID",
]
