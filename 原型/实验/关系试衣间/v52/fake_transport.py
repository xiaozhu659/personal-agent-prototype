"""Injected HTTP-shaped transport for exercising the v52 client path offline.

It receives the same serialized request bodies as the reviewed clients, but
constructs responses from v41/v35 scripted fixtures. It never opens a socket.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Callable


from contracts import ACTION_KINDS
from wire_fixtures import v35_offline, v41_offline


class FakeTransportError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class FixtureHttpTransport:
    def __init__(
        self,
        kind: str,
        *,
        transform: Callable[[str], str] | None = None,
    ) -> None:
        self.kind = kind
        self._transform = transform
        if kind == "decision_generation":
            self._port = v41_offline.OfflineDecisionGenerator()
        elif kind == "decision_review":
            self._port = v41_offline.OfflineDecisionReviewer()
        elif kind == "expression_generation":
            self._port = v35_offline.OfflineAtomEchoExpressionGenerator()
        elif kind == "expression_review":
            self._port = v35_offline.OfflineFaithfulExpressionReviewer()
        else:
            raise ValueError("unknown fixture transport kind")
        self.request_sizes: list[int] = []
        self.request_digests: list[str] = []

    def post(
        self,
        _url: str,
        body: bytes,
        _headers: dict[str, str],
        _timeout: int,
    ) -> bytes:
        if not isinstance(body, bytes) or not 0 < len(body) <= 65_536:
            raise FakeTransportError(
                "假运输请求体大小无效",
                code="V52_FAKE_BODY_LIMIT",
            )
        try:
            envelope = json.loads(body.decode("utf-8"))
            request = json.loads(envelope["messages"][-1]["content"])
        except Exception:
            raise FakeTransportError(
                "假运输请求体不是有效 JSON",
                code="V52_FAKE_BODY_INVALID",
            ) from None
        if (
            envelope.get("model") != "deepseek-flash"
            or envelope.get("stream") is not False
            or envelope.get("response_format") != {"type": "json_object"}
        ):
            raise FakeTransportError(
                "假运输只接受冻结的 Flash JSON object 请求",
                code="V52_FAKE_PROTOCOL_INVALID",
            )
        if self.kind == "decision_generation":
            raw = self._port.generate(
                _canonical_fixture_decision_request(request)
            )
        elif self.kind == "decision_review":
            raw = self._port.review(request)
        elif self.kind == "expression_generation":
            raw = self._port.generate(request)
        else:
            raw = self._port.review(request)
        if self._transform is not None:
            raw = self._transform(raw)
        self.request_sizes.append(len(body))
        self.request_digests.append(hashlib.sha256(body).hexdigest())
        response = {
            "model": "deepseek-flash",
            "system_fingerprint": "v52-injected-fixture-only",
            "usage": {
                "prompt_tokens": min(len(body), 4_096),
                "completion_tokens": 1,
            },
            "choices": [{
                "message": {"content": raw},
                "finish_reason": "stop",
            }],
        }
        return json.dumps(
            response,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")


def _canonical_fixture_decision_request(
    request: dict[str, Any],
) -> dict[str, Any]:
    """Adapt a deliberately narrowed wire request for offline fixtures."""

    allowed = request.get("allowed_actions")
    enum = (
        request.get("output_contract", {})
        .get("fields", {})
        .get("action", {})
        .get("enum")
    )
    all_actions = list(ACTION_KINDS)
    if (
        not isinstance(allowed, list)
        or not allowed
        or allowed != enum
        or any(item not in all_actions for item in allowed)
    ):
        raise FakeTransportError(
            "v52 假运输收到不一致的收窄行动集合",
            code="V52_FAKE_NARROWED_ACTION_INVALID",
        )
    canonical = json.loads(
        json.dumps(request, ensure_ascii=False, separators=(",", ":"))
    )
    canonical["allowed_actions"] = all_actions
    canonical["output_contract"]["fields"]["action"]["enum"] = list(
        all_actions
    )
    return canonical


__all__ = ["FakeTransportError", "FixtureHttpTransport"]
