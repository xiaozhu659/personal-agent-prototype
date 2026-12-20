"""Budgeted JSON transport for the isolated v22 development experiment."""

from decimal import Decimal
import json
from pathlib import Path
import uuid

from v22_natural import ModelValidationError, invalid, parse_json
from deepseek_client import (
    API_URL, BUDGET_CNY, BudgetLedger, ClientError, INPUT_USD_PER_MILLION,
    OUTPUT_USD_PER_MILLION, MAX_REQUEST_BYTES, MODEL, RESERVE_MULTIPLIER,
    TIMEOUT_SECONDS, USD_TO_CNY_CEILING, UrllibTransport, _money, _response_envelope,
)

MAX_OUTPUT_TOKENS = 1800
MAX_CALLS = 32


def request_body(system: str, payload: dict) -> bytes:
    body = json.dumps({
        "model": MODEL, "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, separators=(",", ":"))},
        ], "thinking": {"type": "disabled"}, "response_format": {"type": "json_object"},
        "max_tokens": MAX_OUTPUT_TOKENS, "temperature": 0, "stream": False,
    }, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_REQUEST_BYTES:
        raise ClientError("v22 请求超过字节限制", code="REQUEST_LIMIT")
    return body


def reservation(byte_count: int) -> Decimal:
    return _money((Decimal(byte_count) * INPUT_USD_PER_MILLION
                   + Decimal(MAX_OUTPUT_TOKENS) * OUTPUT_USD_PER_MILLION)
                  / Decimal(1_000_000) * USD_TO_CNY_CEILING * RESERVE_MULTIPLIER)


def budget_inventory(root: Path) -> dict:
    """Read only cost metadata. Sum overlapping historical ledgers conservatively.

    Old model-policy fingerprints are not rebound or modified. Historical pending
    requests remain fully reserved. This client's own ledger blocks uncertain calls.
    """
    total = Decimal(0)
    count = 0
    pending = 0
    if list(root.glob("*ledger*.json.lock")) or list(root.glob("*ledger*.json.tmp")):
        raise ClientError("历史费用台账有未完成写入", code="LEDGER_INCOMPLETE")
    try:
        for path in sorted(root.glob("*ledger*.json")):
            state = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=BudgetLedger._unique_object)
            if path.name == "open_agent_pilot_budget_ledger.json":
                amounts = [BudgetLedger._state_money(state[k]) for k in
                           ("base_spent_cny", "spent_cny", "reserved_cny")]
                total += sum(amounts, Decimal(0))
                pending += int(bool(amounts[2]))
            else:
                if set(state) != {"policy", "budget_cny", "spent_cny", "reserved_cny", "blocked", "calls"}:
                    raise ValueError
                if BudgetLedger._state_money(state["budget_cny"]) != BUDGET_CNY:
                    raise ValueError
                spent = Decimal(0)
                reserved = Decimal(0)
                seen = set()
                for row in state["calls"]:
                    kind = BudgetLedger._validate_call(row)
                    if kind != "legacy":
                        if row["request_id"] in seen:
                            raise ValueError
                        seen.add(row["request_id"])
                        if row["status"] in BudgetLedger._OPEN_STATES:
                            reserved += BudgetLedger._state_money(row["reserved_cny"])
                            pending += 1
                            continue
                    spent += BudgetLedger._state_money(row["estimated_cny_at_ceiling"])
                if (spent != BudgetLedger._state_money(state["spent_cny"])
                        or reserved != BudgetLedger._state_money(state["reserved_cny"])):
                    raise ValueError
                total += spent + reserved
            count += 1
    except (ValueError, TypeError, KeyError, OSError, ClientError):
        raise ClientError("历史费用状态无法核对，停止外部调用", code="LEDGER_INVALID") from None
    return {"ledger_count": count, "conservative_used_cny": str(total),
            "remaining_cny": str(max(Decimal(0), BUDGET_CNY - total)),
            "overlapping_history_summed": True, "historical_open_requests": pending}


class JsonClient:
    def __init__(self, api_key: str, ledger_path: Path, *, transport=None,
                 live_enabled=False, max_calls=MAX_CALLS, run_cap=Decimal("5")):
        if not api_key or type(max_calls) is not int or not 1 <= max_calls <= MAX_CALLS:
            raise ValueError("v22 client configuration invalid")
        if not run_cap.is_finite() or not Decimal(0) < run_cap <= Decimal("5"):
            raise ValueError("v22 run cap invalid")
        self.api_key = api_key
        self.ledger = BudgetLedger(ledger_path)
        self.transport = transport or UrllibTransport()
        self.live_enabled = live_enabled
        self.max_calls = max_calls
        self.run_cap = run_cap
        self.reserved_total = Decimal(0)
        self.audits = []

    def __call__(self, stage: str, system: str, payload: dict) -> dict:
        body = request_body(system, payload)
        held = reservation(len(body))
        if not self.live_enabled:
            raise ClientError("v22 外部调用未开启", code="DRY_RUN")
        if len(self.audits) >= self.max_calls:
            raise ClientError("v22 请求数达到上限", code="REQUEST_LIMIT")
        if self.reserved_total + held > self.run_cap:
            raise ClientError("v22 达到本轮保守预留上限", code="BUDGET_LIMIT")
        # Fake transports use temporary ledgers and never inspect the user's costs.
        if isinstance(self.transport, UrllibTransport):
            inventory = budget_inventory(self.ledger.path.parent)
            if held > Decimal(inventory["remaining_cny"]):
                raise ClientError("v22 累计预算不足", code="BUDGET_LIMIT")
        request_id = uuid.uuid4().hex
        self.ledger.reserve(held, request_id)
        self.ledger.mark_attempt(request_id)
        self.reserved_total += held
        audit = {"stage": stage, "request_id": request_id, "state": "attempted"}
        self.audits.append(audit)
        try:
            raw = self.transport.post(API_URL, body, {
                "Authorization": "Bearer " + self.api_key, "Content-Type": "application/json",
            }, TIMEOUT_SECONDS)
            envelope = _response_envelope(raw)
        except BaseException as error:
            self.ledger.mark_pending(request_id, "TRANSPORT_UNCERTAIN")
            audit["state"] = "pending"
            if not isinstance(error, Exception):
                raise
            raise ClientError("v22 运输或用量不确定，停止且不重试", code="TRANSPORT_UNCERTAIN") from None
        usage = envelope["usage"]
        valid = (envelope["model_matches"] and usage["prompt_tokens"] <= len(body)
                 and usage["completion_tokens"] <= MAX_OUTPUT_TOKENS)
        self.ledger._last_response_alias = envelope["response_model_alias"]
        self.ledger._last_system_fingerprint = envelope["fingerprint_status"]
        self.ledger.settle(request_id, usage, model_ok=valid,
                           error_code="" if valid else "MODEL_USAGE_UNVERIFIED")
        audit.update(state="settled" if valid else "settled_unverified",
                     prompt_tokens=usage["prompt_tokens"], completion_tokens=usage["completion_tokens"])
        if not valid:
            raise ClientError("v22 模型或用量无法核验", code="MODEL_USAGE_UNVERIFIED")
        try:
            if envelope["finish"] != "stop":
                invalid("OUTPUT_INCOMPLETE")
            candidate = parse_json(envelope["content"])
        except ModelValidationError:
            self.ledger.mark_candidate(request_id, "invalid", "CANDIDATE_STRUCTURE_INVALID")
            raise
        # "valid" here means a JSON object, not an accepted natural answer.
        self.ledger.mark_candidate(request_id, "valid")
        return candidate
