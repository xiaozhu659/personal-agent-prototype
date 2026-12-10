"""Independent 800-token ledger, reusing the legacy BudgetLedger lifecycle."""

from __future__ import annotations

from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path

from deepseek_client import (
    BUDGET_CNY, DOCUMENTATION_CHECKED_AT, DOCUMENTED_VERSION_MAPPING,
    INPUT_USD_PER_MILLION, MODEL, OUTPUT_USD_PER_MILLION, RESERVE_MULTIPLIER,
    USD_TO_CNY_CEILING, BudgetLedger, ClientError,
)


OUTPUT_TOKEN_LIMIT = 800
MAX_REQUEST_BYTES = 1_000_000
PILOT_POLICY = hashlib.sha256("|".join(map(str, (
    "open-dorm-agent-pilot-v1", MODEL, DOCUMENTED_VERSION_MAPPING,
    DOCUMENTATION_CHECKED_AT, INPUT_USD_PER_MILLION, OUTPUT_USD_PER_MILLION,
    USD_TO_CNY_CEILING, RESERVE_MULTIPLIER, BUDGET_CNY,
    OUTPUT_TOKEN_LIMIT, MAX_REQUEST_BYTES,
))).encode("ascii")).hexdigest()
LEGACY_FLASH_PILOT_POLICY = hashlib.sha256("|".join(map(str, (
    "open-dorm-agent-pilot-v1", "deepseek-flash",
    "DeepSeek-V4.1-Flash-1017", "2026-12-02",
    Decimal("0.30"), Decimal("1.20"), USD_TO_CNY_CEILING,
    RESERVE_MULTIPLIER, BUDGET_CNY, OUTPUT_TOKEN_LIMIT, MAX_REQUEST_BYTES,
))).encode("ascii")).hexdigest()
ACCEPTED_PILOT_POLICIES = frozenset({PILOT_POLICY, LEGACY_FLASH_PILOT_POLICY})


def default_ledger_path() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return root / "DormAgent" / "open_agent_pilot_budget_ledger.json"


def read_legacy_spent(path: str | Path) -> Decimal:
    summary = BudgetLedger(path).summary()
    try:
        reserved, spent = Decimal(summary["reserved_cny"]), Decimal(summary["spent_cny"])
    except Exception:
        raise ClientError("旧费用台账不可安全读取；已阻止新路径调用", code="LEDGER_INVALID") from None
    if summary.get("status") != "ready" or reserved != 0 or not spent.is_finite() or not 0 <= spent <= BUDGET_CNY:
        raise ClientError("旧费用台账不可安全读取；已阻止新路径调用", code="LEDGER_INVALID")
    return spent


class PilotBudgetLedger(BudgetLedger):
    """Use the old reserve/send/settle operations with a distinct policy fingerprint."""

    _FIELDS = frozenset({"policy", "budget_cny", "base_spent_cny", "spent_cny",
                         "reserved_cny", "blocked", "calls"})

    def __init__(self, path: str | Path, base_spent_cny: Decimal):
        super().__init__(path)
        self.base_spent_cny = base_spent_cny

    def _load(self) -> dict:
        if self.path.with_suffix(self.path.suffix + ".tmp").exists():
            raise ClientError("新台账存在未完成写入；已阻止调用", code="LEDGER_INCOMPLETE")
        if not self.path.exists():
            return {"policy": PILOT_POLICY, "budget_cny": str(BUDGET_CNY),
                    "base_spent_cny": str(self.base_spent_cny), "spent_cny": "0",
                    "reserved_cny": "0", "blocked": "", "calls": []}
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"),
                               object_pairs_hook=self._unique_object)
            if (not isinstance(state, dict) or set(state) != self._FIELDS
                    or state["policy"] not in ACCEPTED_PILOT_POLICIES
                    or self._state_money(state["budget_cny"]) != BUDGET_CNY
                    or self._state_money(state["base_spent_cny"]) != self.base_spent_cny
                    or not isinstance(state["blocked"], str) or not isinstance(state["calls"], list)):
                raise ValueError
            spent, reserved = self._state_money(state["spent_cny"]), self._state_money(state["reserved_cny"])
            call_spent = call_reserved = Decimal(0)
            ids = set()
            for call in state["calls"]:
                if self._validate_call(call) != "request" or call["request_id"] in ids:
                    raise ValueError
                ids.add(call["request_id"])
                if call["status"] in self._SETTLED_STATES:
                    call_spent += self._state_money(call["estimated_cny_at_ceiling"])
                elif call["status"] in self._OPEN_STATES:
                    call_reserved += self._state_money(call["reserved_cny"])
            if (call_spent != spent or call_reserved != reserved
                    or (self.base_spent_cny + spent + reserved > BUDGET_CNY and not state["blocked"])):
                raise ValueError
            return state
        except ClientError:
            raise
        except Exception:
            raise ClientError("新台账策略或记录无效；已阻止调用", code="LEDGER_INVALID") from None

    def reserve(self, amount: Decimal, request_id: str) -> None:
        if not isinstance(amount, Decimal) or not amount.is_finite() or amount < 0 or not request_id:
            raise ClientError("预留费用或请求编号无效", code="BUDGET_INVALID")
        with self._lock():
            state = self._load()
            if state["blocked"] or any(call["status"] in self._OPEN_STATES for call in state["calls"]):
                raise ClientError("新台账存在锁定或待核对请求；已阻止调用", code="LEDGER_PENDING")
            total = (self.base_spent_cny + self._state_money(state["spent_cny"])
                     + self._state_money(state["reserved_cny"]) + amount)
            if total > BUDGET_CNY:
                raise ClientError("旧台账已花费加本次预留将超过人民币 100 元", code="BUDGET_LIMIT")
            state["reserved_cny"] = str(self._state_money(state["reserved_cny"]) + amount)
            state["calls"].append({
                "request_id":request_id,"status":"reserved","at":self._now(),
                "attempted_at":"","settled_at":"","requested_model_alias":MODEL,
                "response_model_alias":"未调用","documented_version_mapping":"未核实",
                "version_mapping_checked_at":"未核实","deployed_version":"未核实",
                "system_fingerprint":"未调用","prompt_tokens":None,"completion_tokens":None,
                "reserved_cny":str(amount),"estimated_cny_at_ceiling":"0",
                "candidate_status":"unparsed","error_code":"",
            })
            self._save(state)

    @staticmethod
    def _now() -> str:
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def summary(self) -> dict:
        try:
            state = self._load()
        except ClientError:
            return {"status":"invalid_or_locked"}
        pending = sum(call["status"] in self._OPEN_STATES for call in state["calls"])
        spent, reserved = self._state_money(state["spent_cny"]), self._state_money(state["reserved_cny"])
        status = "pending_reconciliation" if pending else "blocked" if state["blocked"] else "ready"
        return {"status":status,"base_spent_cny":str(self.base_spent_cny),
                "spent_cny":str(spent),"reserved_cny":str(reserved),
                "remaining_cny":str(BUDGET_CNY-self.base_spent_cny-spent-reserved)}
