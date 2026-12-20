"""Observe client calls and persist encrypted response evidence immediately."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from typing import Any, Callable


from v52.evidence_vault import capture_response, utc_now


class WitnessError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _digest(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class ObservedPort:
    """Proxy one reviewed port while retaining only an encrypted raw response."""

    def __init__(
        self,
        inner: Any,
        *,
        stage: str,
        on_record: Callable[[dict[str, Any]], None],
        validator: Callable[[dict[str, Any], str], None] | None = None,
    ) -> None:
        self._inner = inner
        self._stage = stage
        self._on_record = on_record
        self._validator = validator
        self._sequence = 0
        for name in ("provider_id", "reviewer_id", "model_id"):
            if hasattr(inner, name):
                setattr(self, name, getattr(inner, name))

    def snapshot(self) -> dict[str, int]:
        return self._inner.snapshot()

    @property
    def credential_source(self) -> str:
        return self._inner.credential_source

    @property
    def external_model_calls(self) -> int:
        return self._inner.external_model_calls

    @property
    def audits(self) -> list[dict[str, Any]]:
        return self._inner.audits

    @property
    def ledger(self) -> Any:
        return self._inner.ledger

    def _record(
        self,
        request: dict[str, Any],
        raw: str | None,
        error_code: str,
    ) -> None:
        self._sequence += 1
        record = {
            "sequence": self._sequence,
            "stage": self._stage,
            "request_sha256": _digest(request),
            "request_bytes": len(json.dumps(
                request,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")),
            "response": capture_response(raw),
            "error_code": error_code,
            "captured_at": utc_now(),
        }
        try:
            self._on_record(record)
        except Exception as error:
            raise WitnessError(
                "模型证据持久化失败，运行失败关闭",
                code=str(
                    getattr(error, "code", "V52_EVIDENCE_PERSIST_FAILED")
                ),
            ) from None

    def _call(self, method_name: str, request: dict[str, Any]) -> str:
        copied = deepcopy(request)
        try:
            raw = getattr(self._inner, method_name)(copied)
        except BaseException as error:
            if not isinstance(error, Exception):
                raise
            self._record(
                request,
                None,
                str(getattr(error, "code", "V52_CLIENT_CALL_FAILED")),
            )
            raise
        if self._validator is not None:
            try:
                self._validator(copied, raw)
            except Exception as error:
                code = str(
                    getattr(error, "code", "V52_CANDIDATE_PREFLIGHT_FAILED")
                )
                self._record(request, raw, code)
                raise
        self._record(request, raw, "")
        return raw

    def generate(self, request: dict[str, Any]) -> str:
        return self._call("generate", request)

    def review(self, request: dict[str, Any]) -> str:
        return self._call("review", request)


__all__ = ["ObservedPort", "WitnessError"]
