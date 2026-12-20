"""Fake transports for the v44 one-case dry run.

These adapters serialize the exact v41/v35 wire request bodies and return
scripted fixture responses.  They never instantiate a real client, read a
credential, open a socket or report an external model call.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any, Callable


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
V41 = RELATIONSHIP / "v41"
V35 = RELATIONSHIP / "v35"
V42 = RELATIONSHIP / "v42"
V23 = RELATIONSHIP / "v23"
V25 = RELATIONSHIP / "v25"
V33 = RELATIONSHIP / "v33"
for directory in (HERE, V41, V35, V42, V23, V25, V33):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))


def _load_alias(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


v41_adapters = _load_alias(
    "v44_v41_natural_adapters",
    V41 / "natural_adapters.py",
)
v41_offline = _load_alias(
    "v44_v41_offline_ports",
    V41 / "offline_ports.py",
)
v35_adapters = _load_alias(
    "v44_v35_natural_adapters",
    V35 / "natural_adapters.py",
)
v35_offline = _load_alias(
    "v44_v35_offline_ports",
    V35 / "offline_ports.py",
)
v42_tooling = _load_alias(
    "v44_v42_contract_tooling",
    V42 / "contract_tooling.py",
)

from schema_preflight import (  # noqa: E402
    SchemaIssue,
    SchemaPreflightError,
    parse_and_validate_candidate,
)


class WireFixtureError(RuntimeError):
    def __init__(self, message: str, *, code: str, detail: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.detail = detail


class _WireCapture:
    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self.last_body: bytes | None = None

    def capture(self, kind: str, body: bytes) -> None:
        if not body or len(body) > 65_536:
            raise WireFixtureError(
                "假运输请求体大小无效",
                code="WIRE_FIXTURE_BODY_LIMIT",
            )
        try:
            parsed = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            raise WireFixtureError(
                "假运输请求体不是 JSON",
                code="WIRE_FIXTURE_BODY_INVALID",
            ) from error
        response_format = parsed.get("response_format")
        if response_format != {"type": "json_object"}:
            raise WireFixtureError(
                "假服务端只接受 JSON object 模式",
                code="WIRE_RESPONSE_FORMAT_UNSUPPORTED",
            )
        if (
            parsed.get("model") != "deepseek-flash"
            or parsed.get("stream") is not False
        ):
            raise WireFixtureError(
                "假运输只冻结 Flash 非流式请求",
                code="WIRE_FIXTURE_MODEL_INVALID",
            )
        self.last_body = body
        self.records.append({
            "kind": kind,
            "request_bytes": len(body),
            "request_sha256": hashlib.sha256(body).hexdigest(),
            "response_format": "json_object",
            "transport_is_fake": True,
            "external_model_call": False,
        })

    def summary(self, *, calls_key: str) -> dict[str, Any]:
        sizes = [item["request_bytes"] for item in self.records]
        return {
            calls_key: len(self.records),
            "external_model_calls": 0,
            "fake_transport_requests": len(self.records),
            "actual_request_bytes": sizes,
            "max_actual_request_bytes": max(sizes, default=0),
            "request_sha256": [item["request_sha256"] for item in self.records],
            "response_format_used": "json_object",
            "native_json_schema_sent": False,
        }


def _response_digest(raw: str) -> dict[str, Any]:
    encoded = raw.encode("utf-8")
    return {
        "response_bytes": len(encoded),
        "response_sha256": hashlib.sha256(encoded).hexdigest(),
    }


class SchemaPreflightDecisionGenerator:
    provider_id = "v44-fake-transport-schema-preflight-decision-generator"
    model_id = "deepseek-flash"

    def __init__(
        self,
        *,
        candidate_transform: Callable[[str], str] | None = None,
    ) -> None:
        self._fixture = v41_offline.OfflineDecisionGenerator()
        self._capture = _WireCapture()
        self._candidate_transform = candidate_transform
        self.last_schema: dict[str, Any] | None = None
        self.last_preflight: dict[str, Any] | None = None

    def snapshot(self) -> dict[str, int]:
        return {
            "generation_calls": len(self._capture.records),
            "external_model_calls": 0,
        }

    def generate(self, request: dict[str, Any]) -> str:
        body = v41_adapters.generator_request_body(deepcopy(request))
        self._capture.capture("decision_generation", body)
        raw = self._fixture.generate(deepcopy(request))
        if self._candidate_transform is not None:
            raw = self._candidate_transform(raw)
        schema = v42_tooling.decision_candidate_json_schema(request)
        self.last_schema = schema
        try:
            parse_and_validate_candidate(raw, schema)
        except SchemaPreflightError:
            raise
        diagnostic = v42_tooling.diagnose_decision_candidate(request, raw)
        self.last_preflight = diagnostic
        if not diagnostic["accepted"]:
            raise WireFixtureError(
                "候选通过结构 schema 后仍被冻结解析器拒绝",
                code=diagnostic["code"] or "DECISION_CANDIDATE_INVALID",
                detail={
                    "stage": diagnostic["stage"],
                    "path": diagnostic["path"],
                    "issue_count": len(diagnostic["issues"]),
                },
            )
        self._capture.records[-1].update(_response_digest(raw))
        return raw

    def summary(self) -> dict[str, Any]:
        result = self._capture.summary(calls_key="generation_calls")
        result.update({
            "provider_id": self.provider_id,
            "model_id": self.model_id,
            "schema_exported": self.last_schema is not None,
            "local_schema_preflight_calls": len(self._capture.records),
            "frozen_parser_checked_calls": len(self._capture.records),
            "native_json_schema_sent": False,
        })
        return result


class DecisionReviewWireFixture:
    reviewer_id = "v44-fake-transport-decision-reviewer"
    model_id = "deepseek-flash"

    def __init__(self) -> None:
        self._fixture = v41_offline.OfflineDecisionReviewer()
        self._capture = _WireCapture()

    def snapshot(self) -> dict[str, int]:
        return {
            "review_calls": len(self._capture.records),
            "external_model_calls": 0,
        }

    def review(self, request: dict[str, Any]) -> str:
        body = v41_adapters.reviewer_request_body(deepcopy(request))
        self._capture.capture("decision_review", body)
        raw = self._fixture.review(deepcopy(request))
        self._capture.records[-1].update(_response_digest(raw))
        return raw

    def summary(self) -> dict[str, Any]:
        result = self._capture.summary(calls_key="review_calls")
        result.update({
            "reviewer_id": self.reviewer_id,
            "model_id": self.model_id,
            "same_model_two_call_review": True,
            "review_model_independence": False,
        })
        return result


class ExpressionGenerationWireFixture:
    provider_id = "v44-fake-transport-expression-generator"
    model_id = "deepseek-flash"

    def __init__(self) -> None:
        self._fixture = v35_offline.OfflineAtomEchoExpressionGenerator()
        self._capture = _WireCapture()

    def snapshot(self) -> dict[str, int]:
        return {
            "generation_calls": len(self._capture.records),
            "external_model_calls": 0,
        }

    def generate(self, request: dict[str, Any]) -> str:
        body = v35_adapters.generator_request_body(deepcopy(request))
        self._capture.capture("expression_generation", body)
        raw = self._fixture.generate(deepcopy(request))
        self._capture.records[-1].update(_response_digest(raw))
        return raw

    def summary(self) -> dict[str, Any]:
        result = self._capture.summary(calls_key="generation_calls")
        result.update({
            "provider_id": self.provider_id,
            "model_id": self.model_id,
        })
        return result


class ExpressionReviewWireFixture:
    reviewer_id = "v44-fake-transport-expression-reviewer"
    model_id = "deepseek-flash"

    def __init__(self) -> None:
        self._fixture = v35_offline.OfflineFaithfulExpressionReviewer()
        self._capture = _WireCapture()

    def snapshot(self) -> dict[str, int]:
        return {
            "review_calls": len(self._capture.records),
            "external_model_calls": 0,
        }

    def review(self, request: dict[str, Any]) -> str:
        body = v35_adapters.reviewer_request_body(deepcopy(request))
        self._capture.capture("expression_review", body)
        raw = self._fixture.review(deepcopy(request))
        self._capture.records[-1].update(_response_digest(raw))
        return raw

    def summary(self) -> dict[str, Any]:
        result = self._capture.summary(calls_key="review_calls")
        result.update({
            "reviewer_id": self.reviewer_id,
            "model_id": self.model_id,
            "same_model_two_call_review": True,
            "review_model_independence": False,
        })
        return result


__all__ = [
    "DecisionReviewWireFixture",
    "ExpressionGenerationWireFixture",
    "ExpressionReviewWireFixture",
    "SchemaPreflightDecisionGenerator",
    "WireFixtureError",
    "v35_adapters",
    "v41_adapters",
]
