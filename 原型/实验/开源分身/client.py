"""Optional live HTTP adapter with the separate 800-token pilot ledger."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import uuid

from deepseek_client import (
    API_URL, DOCUMENTATION_CHECKED_AT, DOCUMENTED_VERSION_MAPPING,
    INPUT_USD_PER_MILLION, MODEL, OUTPUT_USD_PER_MILLION,
    RESERVE_MULTIPLIER, TIMEOUT_SECONDS, USD_TO_CNY_CEILING,
    ClientError, UrllibTransport, _money, _response_envelope,
)
from pilot_ledger import (
    MAX_REQUEST_BYTES, OUTPUT_TOKEN_LIMIT, PilotBudgetLedger,
    default_ledger_path, read_legacy_spent,
)


class PilotDeepSeekClient:
    def __init__(self, api_key: str, ledger_path: str | Path, *,
                 legacy_ledger_path: str | Path, transport=None, live_enabled: bool = False):
        if not api_key or (transport is None and not live_enabled):
            raise ClientError("新路径默认 dry-run；真实调用须由负责人在本机授权", code="DRY_RUN")
        self.base_spent = read_legacy_spent(legacy_ledger_path)
        self.ledger = PilotBudgetLedger(ledger_path, self.base_spent)
        self.transport = transport or UrllibTransport()
        self._api_key = api_key
        self.last_request_id = ""
        self.requests_started = 0
        self.last_metadata = {"request_started":False,"request_state":"not_started"}

    def generate(self, messages: list[dict[str, str]], *, max_tokens: int = OUTPUT_TOKEN_LIMIT) -> str:
        if max_tokens != OUTPUT_TOKEN_LIMIT:
            raise ClientError("新路径输出上限固定为 800 token", code="REQUEST_LIMIT")
        request = {"model":MODEL,"messages":messages,"thinking":{"type":"disabled"},
                   "response_format":{"type":"json_object"},"max_tokens":OUTPUT_TOKEN_LIMIT,
                   "temperature":1.0,"stream":False}
        body = json.dumps(request,ensure_ascii=False,separators=(",",":")).encode("utf-8")
        if len(body) > MAX_REQUEST_BYTES:
            raise ClientError("请求超过本机字节上限；已阻止调用", code="REQUEST_LIMIT")
        input_upper = len(body)
        reservation = _money((Decimal(input_upper)*INPUT_USD_PER_MILLION
                              + Decimal(OUTPUT_TOKEN_LIMIT)*OUTPUT_USD_PER_MILLION)
                             / Decimal(1_000_000)*USD_TO_CNY_CEILING*RESERVE_MULTIPLIER)
        request_id = uuid.uuid4().hex
        self.last_request_id = request_id
        self.ledger.reserve(reservation, request_id)
        self.ledger.mark_attempt(request_id)
        self.requests_started += 1
        self.last_metadata = {"request_started":True,"request_state":"attempted",
                              "request_id":request_id,"model":MODEL,"output_limit":OUTPUT_TOKEN_LIMIT}
        try:
            raw = self.transport.post(API_URL, body, {
                "Authorization":f"Bearer {self._api_key}","Content-Type":"application/json",
            }, TIMEOUT_SECONDS)
        except BaseException:
            self.ledger.mark_pending(request_id,"TRANSPORT_UNCERTAIN")
            raise ClientError("传输结果不确定；新路径停止且不自动重试",code="TRANSPORT_UNCERTAIN") from None
        try:
            envelope = _response_envelope(raw)
        except ClientError:
            self.ledger.mark_pending(request_id,"RESPONSE_UNVERIFIED")
            raise ClientError("模型响应无法核实；已停止且不自动重试",code="RESPONSE_UNVERIFIED") from None
        usage = envelope["usage"]
        verified = (envelope["model_matches"] and envelope["finish"] == "stop"
                    and usage["prompt_tokens"] <= input_upper
                    and usage["completion_tokens"] <= OUTPUT_TOKEN_LIMIT)
        self.ledger._last_response_alias = MODEL if envelope["model_matches"] else "未核实"
        self.ledger._last_version_mapping = DOCUMENTED_VERSION_MAPPING if envelope["model_matches"] else "未核实"
        self.ledger._last_version_checked_at = DOCUMENTATION_CHECKED_AT if envelope["model_matches"] else "未核实"
        self.ledger.settle(request_id,usage,model_ok=verified,
                           error_code="MODEL_USAGE_UNVERIFIED" if not verified else "")
        self.last_metadata["request_state"] = "settled" if verified else "settled_unverified"
        if not verified:
            raise ClientError("模型、结束状态或用量无法核实；已停止",code="MODEL_USAGE_UNVERIFIED")
        return envelope["content"]

    def mark_candidate(self, valid: bool) -> None:
        if self.last_request_id:
            status = "valid" if valid else "invalid"
            code = "" if valid else "CANDIDATE_STRUCTURE_INVALID"
            self.ledger.mark_candidate(self.last_request_id,status,code)


__all__ = ["PilotDeepSeekClient", "default_ledger_path", "read_legacy_spent"]
