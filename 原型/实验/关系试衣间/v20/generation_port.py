"""Injected generative-model client port for mechanism-fixed expressions.

This module contains no model client, credential loading or network code.  A
caller may explicitly inject a client for a separately authorized, offline
fixture or future integration.  The host constructs the minimal owner-scoped
request, calls the client at most once per action, parses raw JSON with strict
limits, and keeps v38 review plus exact-decision binding unchanged.
"""

from __future__ import annotations

from copy import deepcopy
import json
import math
from typing import Any, Protocol

from typed_expression import (
    MODEL_ID_PATTERN,
    MODEL_PORT_PROVIDER,
    SealedExpressionContext,
    TypedExpressionError,
    expression_request,
)


MAX_RESPONSE_BYTES = 16_384
MAX_JSON_DEPTH = 8
MAX_JSON_NODES = 128
MAX_CONTAINER_ITEMS = 32
MAX_STRING_CHARS = 4_096


class ExpressionModelClient(Protocol):
    """A caller-supplied generative client with explicit call accounting."""

    model_id: str
    external_model_calls: int

    def generate(self, request: dict[str, Any]) -> str:
        ...


class _DuplicateJSONKey(ValueError):
    pass


def _reject_constant(value: str) -> None:
    raise ValueError(f"unsupported JSON constant: {value}")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateJSONKey(key)
        result[key] = value
    return result


def _validate_json_shape(value: object) -> None:
    nodes = 0

    def visit(item: object, depth: int) -> None:
        nonlocal nodes
        nodes += 1
        if nodes > MAX_JSON_NODES or depth > MAX_JSON_DEPTH:
            raise ValueError("JSON response is too complex")
        if item is None or isinstance(item, (bool, int)):
            return
        if isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError("JSON number must be finite")
            return
        if isinstance(item, str):
            if len(item) > MAX_STRING_CHARS:
                raise ValueError("JSON string is too long")
            try:
                item.encode("utf-8")
            except UnicodeEncodeError as error:
                raise ValueError("JSON string is not valid Unicode") from error
            return
        if isinstance(item, list):
            if len(item) > MAX_CONTAINER_ITEMS:
                raise ValueError("JSON array is too large")
            for child in item:
                visit(child, depth + 1)
            return
        if isinstance(item, dict):
            if len(item) > MAX_CONTAINER_ITEMS:
                raise ValueError("JSON object is too large")
            for key, child in item.items():
                if not isinstance(key, str) or len(key) > 128:
                    raise ValueError("JSON key is invalid")
                try:
                    key.encode("utf-8")
                except UnicodeEncodeError as error:
                    raise ValueError("JSON key is not valid Unicode") from error
                visit(child, depth + 1)
            return
        raise ValueError("JSON value is invalid")

    visit(value, 0)


def parse_model_candidate(
    raw: object,
    *,
    max_response_bytes: int = MAX_RESPONSE_BYTES,
) -> dict[str, Any]:
    """Parse one raw model response without repairing or retrying it."""

    if not isinstance(raw, str) or not raw.strip():
        raise TypedExpressionError(
            "模型必须返回一个非空 JSON 文本",
            code="MODEL_RESPONSE_TYPE_INVALID",
        )
    try:
        encoded = raw.encode("utf-8")
    except UnicodeEncodeError as error:
        raise TypedExpressionError(
            "模型响应不是合法文本",
            code="MODEL_RESPONSE_ENCODING_INVALID",
        ) from error
    if len(encoded) > max_response_bytes:
        raise TypedExpressionError(
            "模型响应超过大小上限",
            code="MODEL_RESPONSE_TOO_LARGE",
        )
    try:
        candidate = json.loads(
            raw,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
        _validate_json_shape(candidate)
    except (json.JSONDecodeError, UnicodeError, ValueError, TypeError) as error:
        raise TypedExpressionError(
            "模型响应不是受限的单个 JSON 对象",
            code="MODEL_RESPONSE_JSON_INVALID",
        ) from error
    if not isinstance(candidate, dict):
        raise TypedExpressionError(
            "模型响应顶层必须是 JSON 对象",
            code="MODEL_RESPONSE_SHAPE_INVALID",
        )
    return candidate


class InjectedGenerativeExpressionProvider:
    """Host-controlled adapter around one explicitly supplied client."""

    provider_id = MODEL_PORT_PROVIDER

    def __init__(
        self,
        client: ExpressionModelClient,
        *,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
    ) -> None:
        if not callable(getattr(client, "generate", None)):
            raise TypedExpressionError(
                "注入客户端必须提供 generate(request)",
                code="MODEL_CLIENT_INVALID",
            )
        model_id = getattr(client, "model_id", None)
        if not isinstance(model_id, str) or not MODEL_ID_PATTERN.fullmatch(model_id):
            raise TypedExpressionError(
                "注入客户端缺少合法模型编号",
                code="MODEL_CLIENT_INVALID",
            )
        if (
            not isinstance(max_response_bytes, int)
            or isinstance(max_response_bytes, bool)
            or not 256 <= max_response_bytes <= MAX_RESPONSE_BYTES
        ):
            raise TypedExpressionError(
                "模型响应上限必须是 256 至 16384 字节",
                code="MODEL_CLIENT_INVALID",
            )
        self.client = client
        self.model_id = model_id
        self.max_response_bytes = max_response_bytes
        self._generation_calls = 0
        self._read_external_calls()

    def _read_external_calls(self) -> int:
        value = getattr(self.client, "external_model_calls", None)
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value < 0
        ):
            raise TypedExpressionError(
                "注入客户端必须报告非负整数外部调用次数",
                code="MODEL_CALL_ACCOUNTING_INVALID",
            )
        return value

    def snapshot(self) -> dict[str, Any]:
        return {
            "generation_calls": self._generation_calls,
            "external_model_calls": self._read_external_calls(),
            "model_id": self.model_id,
        }

    def generate(
        self,
        context: SealedExpressionContext,
        decision: dict[str, Any],
    ) -> dict[str, Any]:
        request = expression_request(context, decision)
        self._generation_calls += 1
        try:
            raw = self.client.generate(deepcopy(request))
        except Exception as error:
            raise TypedExpressionError(
                "注入客户端生成失败，不自动重试",
                code="MODEL_GENERATION_FAILED",
            ) from error
        return parse_model_candidate(
            raw,
            max_response_bytes=self.max_response_bytes,
        )


__all__ = [
    "ExpressionModelClient",
    "InjectedGenerativeExpressionProvider",
    "MAX_RESPONSE_BYTES",
    "parse_model_candidate",
]
