"""Dry-run-first stage C entry. Live mode reads only a temporary v1 copy."""

from __future__ import annotations

from contextlib import closing, contextmanager
import argparse
from dataclasses import dataclass
import getpass
import json
import os
from pathlib import Path
import random
import re
import shutil
import sqlite3
import stat
import tempfile
from datetime import datetime, timezone

from core import (
    LOCAL_TAKEOVER, MODEL_FALLBACK, MODEL_NOT_RUN, MODEL_PASSED, OUTCOME_STATES,
    STAGE_C_PREFLIGHT_CALLABLE, STAGE_C_PREFLIGHT_REASONS,
    Answer, _PROCESS_CAVEAT, answer_stage_c_pair, stage_c_pair_preflight,
)
from deepseek_client import (
    BUDGET_CNY, DOCUMENTATION_CHECKED_AT, DOCUMENTED_VERSION_MAPPING,
    FINGERPRINT_NOT_CALLED, FINGERPRINT_NOT_RETURNED, FINGERPRINT_RETURNED,
    INPUT_USD_PER_MILLION, MODEL, OUTPUT_USD_PER_MILLION, SAFE_ERROR_CODES,
    PUBLISHED_INPUT_CNY_PER_MILLION, PUBLISHED_OUTPUT_CNY_PER_MILLION,
    RESERVE_MULTIPLIER, USD_TO_CNY_CEILING, StageCEvaluationAdapter,
)
from local_reranker import LocalRetrievalUnavailable, load_local_retrieval_provider
from model_rules import SIMULATION_LABEL, has_first_person
from model_gate import AdapterCallError
from profile_fields import Entry, SCENE
from retrieval import VectorRetrievalUnavailable


ROOT = Path(__file__).resolve().parents[1]
INITIAL_QUESTIONS = ROOT / "留出" / "题面" / "阶段C-首轮20题-v1.md"
RESERVE_QUESTIONS = ROOT / "留出" / "题面" / "阶段D-复测预留10题-v1.md"
FROZEN_V1 = ROOT / "画像" / "画像库-v1.sqlite3"
CATEGORIES = ("个人事实", "偏好选择", "陌生情境判断", "表达口吻", "画像里没有答案的未知题")
INITIAL_QUESTION_COUNT = 20
RESERVE_QUESTION_COUNT = 10

_REQUEST_EVENTS = frozenset({
    "attempt", "settled", "settled_unverified", "pending_reconciliation",
    "candidate_invalid", "candidate_valid",
})
_REQUEST_EVENT_FIELDS = frozenset({
    "event", "at", "request_started_at", "attempted_at", "settled_at",
    "question_id", "condition", "blind_code", "condition_mapping", "request_id",
    "request_attempted", "request_state", "failure_code", "requested_model_alias",
    "response_model_alias", "documented_version_mapping", "version_mapping_checked_at",
    "deployed_version", "system_fingerprint", "prompt_tokens", "completion_tokens",
    "retrieved",
})
_RESULT_BASE_EVENT_FIELDS = frozenset({
    "event", "at", "question_id", "condition", "blind_code", "condition_mapping",
    "request_attempted", "requested_model_alias", "response_model_alias",
    "documented_version_mapping", "version_mapping_checked_at", "deployed_version",
    "system_fingerprint", "prompt_tokens", "completion_tokens", "request_id",
    "request_state", "attempted_at", "settled_at", "candidate_status", "failure_code",
    "retrieved", "result_status", "rendering_source", "reason_code",
    "validation_code", "displayed",
})
_JUDGE_RESULT_FIELDS = frozenset({
    "judge_code", "judge_seed", "judge_candidate_ids", "judge_accepted_ids",
    "judge_gap_routed_ids", "judge_jointly_sufficient", "judge_prompt_tokens",
    "judge_completion_tokens", "judge_decision_codes", "judge_format_valid",
    "judge_valid_judgment_count", "judge_legacy_fallback_allowed",
})
_RESULT_EVENT_FIELDS = _RESULT_BASE_EVENT_FIELDS | _JUDGE_RESULT_FIELDS
_STOP_EVENT_FIELDS = frozenset({
    "event", "at", "request_attempts", "completed_questions", "partial_questions",
    "not_started_questions", "ledger_status", "reason_code", "active_question_id",
    "active_condition", "active_blind_code", "condition_mapping", "request_id",
    "request_attempted", "request_state", "failure_code",
})
_REQUEST_STATES = frozenset({
    "not_started", "reservation_pending", "reserved", "attempted", "settled",
    "settled_unverified", "pending_reconciliation", "not_sent", "ledger_error", "unknown",
})
_CANDIDATE_STATES = frozenset({"unparsed", "valid", "invalid"})
_PROFILE_STATES = frozenset({"用户确认", "模型推断", "尚未知晓"})
_LEDGER_STATES = frozenset({
    "not_available", "not_created", "ready", "pending_reconciliation", "blocked",
    "budget_exhausted", "invalid_or_locked", "locked_or_invalid",
})
_MODEL_ALIAS_STATES = frozenset({MODEL, "未核实", "未调用"})
_DOCUMENTED_MAPPING_STATES = frozenset({DOCUMENTED_VERSION_MAPPING, "未核实", "未调用"})
_VERSION_CHECK_STATES = frozenset({DOCUMENTATION_CHECKED_AT, "未核实", "未调用"})
_FINGERPRINT_STATES = frozenset({FINGERPRINT_RETURNED, FINGERPRINT_NOT_RETURNED,
                                 FINGERPRINT_NOT_CALLED})
_RESULT_REASON_CODES = {
    MODEL_PASSED: "MODEL_PASSED",
    MODEL_FALLBACK: "MODEL_VALIDATION_FALLBACK",
    LOCAL_TAKEOVER: "LOCAL_RULE_TAKEOVER",
    MODEL_NOT_RUN: "MODEL_NOT_RUN",
}
_SAFE_REASON_CODES = SAFE_ERROR_CODES | frozenset(_RESULT_REASON_CODES.values()) | {
    "none", "RUNTIME_ERROR",
}
_QUESTION_ID = re.compile(r"(?:C|P|S)\d{2}|SYN-\d{2}")
_ENTRY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
_VALIDATION_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")


def _safe_time(value: object, *, required: bool = False) -> str:
    if not isinstance(value, str) or not value:
        return datetime.now(timezone.utc).isoformat(timespec="seconds") if required else ""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError
    except ValueError:
        return datetime.now(timezone.utc).isoformat(timespec="seconds") if required else ""
    return value


def _safe_condition_mapping(value: object) -> dict:
    if value == {}:
        return {}
    if (isinstance(value, dict) and set(value) == {"甲", "乙"}
            and all(isinstance(item, str) for item in value.values())
            and set(value.values()) == {"K", "R"}):
        return {"甲": value["甲"], "乙": value["乙"]}
    raise ValueError("invalid local blind mapping")


def _choice(value: object, allowed: frozenset | set | tuple, default: str) -> str:
    return value if isinstance(value, str) and value in allowed else default


def _safe_evidence(records: object) -> list[dict[str, str]]:
    if not isinstance(records, list):
        raise ValueError("invalid evidence metadata")
    safe = []
    for item in records:
        if isinstance(item, dict):
            identifier, status = item.get("id"), item.get("status")
        else:
            identifier, status = getattr(item, "id", None), getattr(item, "status", None)
        if (not isinstance(identifier, str) or not _ENTRY_ID.fullmatch(identifier)
                or not isinstance(status, str) or status not in _PROFILE_STATES):
            raise ValueError("invalid evidence metadata")
        safe.append({"id": identifier, "status": status})
    return safe


def _safe_fingerprint(value: object, request_attempted: bool) -> str:
    if isinstance(value, str) and value in _FINGERPRINT_STATES:
        return value
    if value in ("", "未核实", "未调用", None):
        return FINGERPRINT_NOT_RETURNED if request_attempted else FINGERPRINT_NOT_CALLED
    return FINGERPRINT_RETURNED


def _safe_tokens(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _safe_request_id(value: object) -> str:
    return value if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{32}", value) else ""


def _safe_question_id(value: object, *, empty: bool = False) -> str:
    if empty and value == "":
        return ""
    return value if isinstance(value, str) and _QUESTION_ID.fullmatch(value) else "UNKNOWN"


def _safe_reason_code(value: object) -> str:
    return value if isinstance(value, str) and value in _SAFE_REASON_CODES else "RUNTIME_ERROR"


def _safe_validation_code(value: object) -> str:
    return value if isinstance(value, str) and _VALIDATION_CODE.fullmatch(value) else ""


def _safe_seed(value: object) -> int | None:
    return value if type(value) is int and 0 <= value < 2**31 else None


def _safe_entry_ids(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [
        item for item in value
        if isinstance(item, str) and _ENTRY_ID.fullmatch(item)
    ]


def _safe_decision_codes(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    safe = []
    for item in value:
        if (
            isinstance(item, dict)
            and set(item) == {"id", "code"}
            and isinstance(item["id"], str)
            and _ENTRY_ID.fullmatch(item["id"])
            and isinstance(item["code"], str)
            and _VALIDATION_CODE.fullmatch(item["code"])
        ):
            safe.append({"id": item["id"], "code": item["code"]})
    return safe


def _sanitize_run_record(record: dict) -> dict:
    if not isinstance(record, dict):
        raise ValueError("invalid run record")
    event = record.get("event")
    if not isinstance(event, str):
        raise ValueError("unknown run event")
    if event in _REQUEST_EVENTS:
        allowed_fields = _REQUEST_EVENT_FIELDS
    elif event == "condition_result":
        allowed_fields = _RESULT_EVENT_FIELDS
    elif event == "run_stopped":
        allowed_fields = _STOP_EVENT_FIELDS
    else:
        raise ValueError("unknown run event")
    required_fields = (
        _RESULT_BASE_EVENT_FIELDS if event == "condition_result"
        else allowed_fields
    )
    if not required_fields.issubset(record) or not set(record).issubset(allowed_fields):
        raise ValueError("run event fields do not match schema")

    request_attempted = record["request_attempted"] is True
    common = {
        "event": event,
        "at": _safe_time(record["at"], required=True),
        "condition_mapping": _safe_condition_mapping(record["condition_mapping"]),
        "request_id": _safe_request_id(record["request_id"]),
        "request_attempted": request_attempted,
        "request_state": _choice(record["request_state"], _REQUEST_STATES, "unknown"),
        "failure_code": _choice(record["failure_code"], _SAFE_REASON_CODES, ""),
    }
    if event in _REQUEST_EVENTS:
        return common | {
            "request_started_at": _safe_time(record["request_started_at"]),
            "attempted_at": _safe_time(record["attempted_at"]),
            "settled_at": _safe_time(record["settled_at"]),
            "question_id": _safe_question_id(record["question_id"]),
            "condition": _choice(record["condition"], {"甲", "乙"}, ""),
            "blind_code": _choice(record["blind_code"], {"K", "R"}, ""),
            "requested_model_alias": _choice(record["requested_model_alias"],
                                              _MODEL_ALIAS_STATES, "未核实"),
            "response_model_alias": _choice(record["response_model_alias"],
                                             _MODEL_ALIAS_STATES, "未核实"),
            "documented_version_mapping": _choice(record["documented_version_mapping"],
                                                   _DOCUMENTED_MAPPING_STATES, "未核实"),
            "version_mapping_checked_at": _choice(record["version_mapping_checked_at"],
                                                   _VERSION_CHECK_STATES, "未核实"),
            "deployed_version": "未核实",
            "system_fingerprint": _safe_fingerprint(record["system_fingerprint"], request_attempted),
            "prompt_tokens": _safe_tokens(record["prompt_tokens"]),
            "completion_tokens": _safe_tokens(record["completion_tokens"]),
            "retrieved": _safe_evidence(record["retrieved"]),
        }
    if event == "condition_result":
        status = _choice(record["result_status"], OUTCOME_STATES, MODEL_NOT_RUN)
        return common | {
            "question_id": _safe_question_id(record["question_id"]),
            "condition": _choice(record["condition"], {"甲", "乙"}, ""),
            "blind_code": _choice(record["blind_code"], {"K", "R"}, ""),
            "requested_model_alias": _choice(record["requested_model_alias"],
                                              _MODEL_ALIAS_STATES, "未调用"),
            "response_model_alias": _choice(record["response_model_alias"],
                                             _MODEL_ALIAS_STATES, "未核实"),
            "documented_version_mapping": _choice(record["documented_version_mapping"],
                                                   _DOCUMENTED_MAPPING_STATES, "未核实"),
            "version_mapping_checked_at": _choice(record["version_mapping_checked_at"],
                                                   _VERSION_CHECK_STATES, "未核实"),
            "deployed_version": "未核实",
            "system_fingerprint": _safe_fingerprint(record["system_fingerprint"], request_attempted),
            "prompt_tokens": _safe_tokens(record["prompt_tokens"]),
            "completion_tokens": _safe_tokens(record["completion_tokens"]),
            "attempted_at": _safe_time(record["attempted_at"]),
            "settled_at": _safe_time(record["settled_at"]),
            "candidate_status": _choice(record["candidate_status"],
                                         _CANDIDATE_STATES, "unparsed"),
            "retrieved": _safe_evidence(record["retrieved"]),
            "result_status": status,
            "rendering_source": _choice(record["rendering_source"], {
                "本机渲染（依据不足）", "本机依据渲染", "本机规则或模板"
            }, "本机规则或模板"),
            "reason_code": _RESULT_REASON_CODES[status],
            "validation_code": _safe_validation_code(record["validation_code"]),
            "judge_code": _safe_validation_code(record.get("judge_code", "")),
            "judge_seed": _safe_seed(record.get("judge_seed")),
            "judge_candidate_ids": _safe_entry_ids(
                record.get("judge_candidate_ids", []),
            ),
            "judge_accepted_ids": _safe_entry_ids(
                record.get("judge_accepted_ids", []),
            ),
            "judge_gap_routed_ids": _safe_entry_ids(
                record.get("judge_gap_routed_ids", []),
            ),
            "judge_jointly_sufficient": (
                record.get("judge_jointly_sufficient")
                if isinstance(record.get("judge_jointly_sufficient"), bool)
                else None
            ),
            "judge_prompt_tokens": _safe_tokens(
                record.get("judge_prompt_tokens"),
            ),
            "judge_completion_tokens": _safe_tokens(
                record.get("judge_completion_tokens"),
            ),
            "judge_decision_codes": _safe_decision_codes(
                record.get("judge_decision_codes", []),
            ),
            "judge_format_valid": (
                record.get("judge_format_valid")
                if isinstance(record.get("judge_format_valid"), bool)
                else None
            ),
            "judge_valid_judgment_count": (
                record.get("judge_valid_judgment_count")
                if type(record.get("judge_valid_judgment_count")) is int
                and record["judge_valid_judgment_count"] >= 0
                else None
            ),
            "judge_legacy_fallback_allowed": (
                record.get("judge_legacy_fallback_allowed")
                if isinstance(
                    record.get("judge_legacy_fallback_allowed"), bool,
                )
                else None
            ),
            "displayed": record["displayed"] is True,
        }
    return common | {
        "request_attempts": record["request_attempts"] if type(record["request_attempts"]) is int
        and record["request_attempts"] >= 0 else 0,
        "completed_questions": record["completed_questions"] if type(record["completed_questions"]) is int
        and record["completed_questions"] >= 0 else 0,
        "partial_questions": record["partial_questions"] if type(record["partial_questions"]) is int
        and record["partial_questions"] >= 0 else 0,
        "not_started_questions": record["not_started_questions"]
        if type(record["not_started_questions"]) is int and record["not_started_questions"] >= 0 else 0,
        "ledger_status": _choice(record["ledger_status"], _LEDGER_STATES, "invalid_or_locked"),
        "reason_code": _safe_reason_code(record["reason_code"]),
        "active_question_id": _safe_question_id(record["active_question_id"], empty=True),
        "active_condition": _choice(record["active_condition"], {"甲", "乙"}, ""),
        "active_blind_code": _choice(record["active_blind_code"], {"K", "R"}, ""),
    }


def _question_rows(path: Path) -> list[dict[str, str]]:
    questions = []
    with path.open("r", encoding="utf-8-sig") as source:
        for line in source:
            if not line.startswith("| C"):
                continue
            row = [part.strip() for part in line.strip().strip("|").split("|")]
            if len(row) == 4:
                questions.append({"id": row[0], "category": row[1],
                                  "text": row[2], "tag": row[3]})
    return questions


def read_questions(path: Path) -> list[dict[str, str]]:
    questions = _question_rows(path)
    if len(questions) != INITIAL_QUESTION_COUNT or [q["id"] for q in questions] != [f"C{i:02}" for i in range(1, INITIAL_QUESTION_COUNT + 1)]:
        raise ValueError("首轮题面必须按固定顺序包含 C01–C20")
    if any(q["category"] not in CATEGORIES or q["tag"] != "首轮" or not q["text"] for q in questions):
        raise ValueError("首轮题面字段无效")
    if any(sum(q["category"] == category for q in questions) != 4 for category in CATEGORIES):
        raise ValueError("首轮五类题量必须各为四题")
    return questions


def read_reserve_questions(path: Path) -> list[dict[str, str]]:
    questions = _question_rows(path)
    first_id = INITIAL_QUESTION_COUNT + 1
    last_id = INITIAL_QUESTION_COUNT + RESERVE_QUESTION_COUNT
    if len(questions) != RESERVE_QUESTION_COUNT or [q["id"] for q in questions] != [f"C{i:02}" for i in range(first_id, last_id + 1)]:
        raise ValueError("复测预留题面必须按固定顺序包含 C21–C30")
    if any(q["category"] not in CATEGORIES or q["tag"] != "阶段 D 复测预留" for q in questions):
        raise ValueError("复测预留题字段无效")
    if any(sum(q["category"] == category for q in questions) != 2 for category in CATEGORIES):
        raise ValueError("预留五类题量必须各为两题")
    return questions


def external_settings_disabled(path: Path) -> bool:
    if not path.is_file():
        return True
    uri = path.resolve().as_uri() + "?mode=ro&immutable=1"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as db:
            state = dict(db.execute(
                "SELECT key, value FROM settings WHERE key IN "
                "('external_enabled','point_1','point_2','point_3','point_4','point_5')"
            ))
        required = {"external_enabled", "point_1", "point_4", "point_5"}
        optional = {"point_2", "point_3", "point_6"}
        return (required.issubset(state) and set(state).issubset(required | optional)
                and all(value == "0" for value in state.values()))
    except sqlite3.Error:
        return False


@contextmanager
def frozen_readonly_copy(path: Path):
    sidecars = [Path(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")]
    if not path.is_file() or any(sidecar.exists() for sidecar in sidecars):
        raise RuntimeError("冻结 v1 不存在或有 SQLite 伴随文件；停止")
    with tempfile.TemporaryDirectory(prefix="dorm-stage-c-v1-") as directory:
        copy_path = Path(directory) / "profile-v1.sqlite3"
        shutil.copyfile(path, copy_path)
        copy_path.chmod(stat.S_IREAD)
        uri = copy_path.resolve().as_uri() + "?mode=ro&immutable=1"
        try:
            with closing(sqlite3.connect(uri, uri=True)) as db:
                db.row_factory = sqlite3.Row
                entries = [Entry(**dict(row)) for row in db.execute("SELECT * FROM entries")]
            yield entries
        finally:
            copy_path.chmod(stat.S_IREAD | stat.S_IWRITE)


class ReadOnlyEvaluationStore:
    def __init__(self, entries: list[Entry], *, point4_live: bool):
        self._entries = entries
        self._point4_live = point4_live

    def list_entries(self) -> list[Entry]:
        return list(self._entries)

    def can_call(self, point: int) -> bool:
        return point == 4 and self._point4_live


_PREFLIGHT_REASON_ORDER = (
    "意图含混", "行为边界", "依据适用性", "载荷校验",
)


@dataclass(frozen=True)
class PreflightSummary:
    total_questions: int
    callable_questions: int
    local_takeover_questions: int
    reason_counts: dict[str, int]


def preflight_questions(questions: list[dict[str, str]],
                        profile_entries: list[Entry], *,
                        embedding_provider=None) -> PreflightSummary:
    counts = {reason: 0 for reason in (STAGE_C_PREFLIGHT_CALLABLE, *_PREFLIGHT_REASON_ORDER)}
    for question in questions:
        stores = {
            "甲": ReadOnlyEvaluationStore([], point4_live=True),
            "乙": ReadOnlyEvaluationStore(profile_entries, point4_live=True),
        }
        reason = stage_c_pair_preflight(
            stores, question["text"], scene=SCENE,
            embedding_provider=embedding_provider,
        )
        if reason not in STAGE_C_PREFLIGHT_REASONS:
            raise ValueError("阶段 C 预检返回未知状态")
        counts[reason] += 1
    callable_count = counts[STAGE_C_PREFLIGHT_CALLABLE]
    total = len(questions)
    return PreflightSummary(
        total, callable_count, total - callable_count,
        {reason: counts[reason] for reason in _PREFLIGHT_REASON_ORDER},
    )


def _print_preflight_summary(summary: PreflightSummary) -> None:
    status = "ready" if summary.callable_questions else "no_callable_questions"
    counts = summary.reason_counts
    print(
        "preflight_status={status} total_questions={total} callable_questions={callable} "
        "local_takeover_questions={local} reason_intent_ambiguous={ambiguous} "
        "reason_behavior_boundary={boundary} reason_evidence_applicability={evidence} "
        "reason_payload_validation={payload}".format(
            status=status, total=summary.total_questions,
            callable=summary.callable_questions, local=summary.local_takeover_questions,
            ambiguous=counts["意图含混"], boundary=counts["行为边界"],
            evidence=counts["依据适用性"], payload=counts["载荷校验"],
        ),
        flush=True,
    )


def _read_preflight(
    questions: list[dict[str, str]], *, embedding_provider=None,
) -> PreflightSummary:
    if not FROZEN_V1.is_file():
        raise RuntimeError("冻结 v1 不存在；停止")
    with frozen_readonly_copy(FROZEN_V1) as profile_entries:
        return preflight_questions(
            questions, profile_entries, embedding_provider=embedding_provider,
        )


def blind_pair_order(rng=None) -> tuple[list[str], dict[str, str]]:
    chooser = rng or random.SystemRandom()
    conditions = ["甲", "乙"]
    codes = ["K", "R"]
    chooser.shuffle(conditions)
    chooser.shuffle(codes)
    return conditions, dict(zip(conditions, codes))


def blind_pair_orders(question_ids, rng=None) -> dict[str, tuple[list[str], dict[str, str]]]:
    chooser = rng or random.SystemRandom()
    return {question_id: blind_pair_order(chooser) for question_id in question_ids}


def _appdata_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "DormAgent" if local else Path.home() / "AppData" / "Local" / "DormAgent"


def _log_path() -> Path:
    return _appdata_dir() / "stage_c_runs.jsonl"


def _append_run_record(record: dict, path: Path | None = None) -> None:
    record = _sanitize_run_record(record)
    path = path or _log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as output:
        output.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        output.flush()
        os.fsync(output.fileno())


def _write_run_record(record: dict, path: Path | None = None) -> None:
    if path is None:
        _append_run_record(_sanitize_run_record(record))
    else:
        _append_run_record(_sanitize_run_record(record), path)


def _metadata(answer, model_meta: dict, question_id: str,
              condition: str, blind_code: str, mapping: dict) -> dict:
    status = answer.outcome.status
    rendering = ("本机渲染（依据不足）" if status == MODEL_PASSED and not answer.evidence
                 else "本机依据渲染" if status == MODEL_PASSED
                 else "本机规则或模板")
    reason_code = _RESULT_REASON_CODES.get(status, "MODEL_NOT_RUN")
    return _sanitize_run_record({
        "event": "condition_result", "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "question_id": question_id, "condition": condition, "blind_code": blind_code,
        "condition_mapping": mapping,
        "request_attempted": bool(model_meta.get("request_started")),
        "requested_model_alias": model_meta.get("requested_model_alias", "未调用"),
        "response_model_alias": model_meta.get("response_model_alias", "未调用"),
        "documented_version_mapping": model_meta.get("documented_version_mapping", "未核实"),
        "version_mapping_checked_at": model_meta.get("version_mapping_checked_at", "未核实"),
        "deployed_version": model_meta.get("deployed_version", "未核实"),
        "system_fingerprint": model_meta.get("system_fingerprint", FINGERPRINT_NOT_CALLED),
        "prompt_tokens": model_meta.get("prompt_tokens"),
        "completion_tokens": model_meta.get("completion_tokens"),
        "request_id": model_meta.get("request_id", ""),
        "request_state": model_meta.get("request_state", "not_started"),
        "attempted_at": model_meta.get("attempted_at", ""),
        "settled_at": model_meta.get("settled_at", ""),
        "candidate_status": model_meta.get("candidate_status", "unparsed"),
        "failure_code": model_meta.get("failure_code", ""),
        "retrieved": [{"id": item.id, "status": item.status} for item in answer.evidence],
        "result_status": status, "rendering_source": rendering,
        "reason_code": reason_code,
        "validation_code": answer.outcome.code or reason_code,
        "judge_code": model_meta.get("judge_code", ""),
        "judge_seed": model_meta.get("judge_seed"),
        "judge_candidate_ids": model_meta.get("judge_candidate_ids", []),
        "judge_accepted_ids": model_meta.get("judge_accepted_ids", []),
        "judge_gap_routed_ids": model_meta.get("judge_gap_routed_ids", []),
        "judge_jointly_sufficient": model_meta.get("judge_jointly_sufficient"),
        "judge_prompt_tokens": model_meta.get("judge_prompt_tokens"),
        "judge_completion_tokens": model_meta.get("judge_completion_tokens"),
        "judge_decision_codes": model_meta.get("judge_decision_codes", []),
        "judge_format_valid": model_meta.get("judge_format_valid"),
        "judge_valid_judgment_count": model_meta.get(
            "judge_valid_judgment_count",
        ),
        "judge_legacy_fallback_allowed": model_meta.get(
            "judge_legacy_fallback_allowed",
        ),
        "displayed": True,
    })


class _ScoringView:
    """Keep this pair's one possible nonempty candidate in memory for blind display."""

    def __init__(self, adapter):
        self.adapter = adapter
        self.candidate = None

    @staticmethod
    def set_attempt_context(context: dict, question_id: str, condition: str,
                            blind_code: str, mapping: dict) -> None:
        context["current"] = {"question_id": question_id, "condition": condition,
                              "blind_code": blind_code, "condition_mapping": dict(mapping)}

    @property
    def last_metadata(self):
        return getattr(self.adapter, "last_metadata", None)

    def call(self, point, payload):
        candidate = self.adapter.call(point, payload)
        if payload["entries"]:
            self.candidate = candidate
        return candidate

    def display(self, answer: Answer) -> str:
        follow_up = answer.follow_up
        if answer.outcome.status == MODEL_NOT_RUN:
            return f"未运行：{answer.outcome.reason}"
        if answer.outcome.status == MODEL_PASSED and answer.evidence:
            # The pair validator has accepted these segments. Only project public
            # fields; the ordinary Answer.reply also contains private citation rows.
            labels = {"confirmed": "本人确认", "inference": "模型推断，尚未确认",
                      "unknown": "未知，尚未确认"}
            lines = []
            for segment in self.candidate["segments"]:
                text = segment["text"]
                if has_first_person(text):
                    text = f"{SIMULATION_LABEL}。{text}"
                if segment["evidence_ids"]:
                    text += "（引用已核对依据）"
                lines.append(f"【{labels[segment['status']]}】{text}")
                if segment["uncertainty"]:
                    lines.append(f"不确定性：{segment['uncertainty']}")
            display = "模型通过，本机渲染：" + "\n".join(lines)
        else:
            # The evidence-backed local template quotes the original records.
            # Use the existing participant preview for that case.
            reply = answer.roommate_text if answer.evidence else answer.reply
            if answer.outcome.status == MODEL_FALLBACK:
                display = f"调用后回退，以下为本机模板（非模型输出）：{reply}"
            elif answer.outcome.status == MODEL_PASSED:
                reply = answer.display_reply or reply
                if answer.display_follow_up is not None:
                    follow_up = answer.display_follow_up
                display = f"本机渲染（依据不足，非模型正文）：{reply}"
            else:
                display = f"本机规则接管：{reply}"
        if answer.evidence and answer.reply.endswith(_PROCESS_CAVEAT):
            display += f"\n{_PROCESS_CAVEAT}"
        if follow_up:
            display += f" 追问：{follow_up}"
        return display


@dataclass(frozen=True)
class RunSummary:
    exit_code: int
    status: str
    request_attempts: int
    completed_questions: int
    partial_questions: int
    not_started_questions: int
    ledger_status: str
    reason_code: str


def _ledger_status(adapter) -> str:
    ledger = getattr(adapter, "ledger", None)
    if ledger is None:
        return "not_available"
    try:
        summary = ledger.summary()
        return summary["status"] if isinstance(summary, dict) else "not_available"
    except Exception:
        return "invalid_or_locked"


def _run_summary(questions, started, completed, attempts, adapter, reason_code="") -> RunSummary:
    partial = max(0, started - completed)
    status = "completed" if not reason_code else "stopped"
    return RunSummary(
        0 if not reason_code else (130 if reason_code == "INTERRUPTED_PENDING" else 1),
        status, attempts, completed, partial, max(0, len(questions) - started),
        _ledger_status(adapter), reason_code or "none",
    )


def _print_run_summary(summary: RunSummary) -> None:
    print(
        "stage_c_status={status} request_attempts={attempts} completed_questions={completed} "
        "partial_questions={partial} not_started_questions={not_started} "
        "ledger_status={ledger} reason={reason}".format(
            status=summary.status, attempts=summary.request_attempts,
            completed=summary.completed_questions, partial=summary.partial_questions,
            not_started=summary.not_started_questions, ledger=summary.ledger_status,
            reason=summary.reason_code,
        ),
        flush=True,
    )


def run_live(questions: list[dict[str, str]], api_key: str, ledger_path: Path, *,
             order_factory=blind_pair_order, embedding_provider=None,
             run_log_path: Path | None = None,
             reveal_conditions: bool = False,
             buffered_results: list[dict[str, str]] | None = None) -> RunSummary:
    started = 0
    completed = 0
    attempts = 0
    reason_code = ""
    adapter = None
    attempt_context: dict = {}

    def run_event_callback(event: str, metadata: dict, payload: dict) -> None:
        nonlocal attempts
        current = attempt_context.get("current")
        if current is None:
            raise RuntimeError("missing local run context")
        entries = payload.get("entries", [])
        _write_run_record({
            "event": event, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "request_started_at": metadata.get("at", ""),
            "attempted_at": metadata.get("attempted_at", ""),
            "settled_at": metadata.get("settled_at", ""),
            "question_id": current.get("question_id", ""),
            "condition": current.get("condition", ""),
            "blind_code": current.get("blind_code", ""),
            "condition_mapping": current.get("condition_mapping", {}),
            "request_id": metadata.get("request_id", ""),
            "request_attempted": bool(metadata.get("request_started")),
            "request_state": metadata.get("request_state", "unknown"),
            "failure_code": metadata.get("failure_code", ""),
            "requested_model_alias": metadata.get("requested_model_alias", "未核实"),
            "response_model_alias": metadata.get("response_model_alias", "未核实"),
            "documented_version_mapping": metadata.get("documented_version_mapping", "未核实"),
            "version_mapping_checked_at": metadata.get("version_mapping_checked_at", "未核实"),
            "deployed_version": metadata.get("deployed_version", "未核实"),
            "system_fingerprint": metadata.get("system_fingerprint", ""),
            "prompt_tokens": metadata.get("prompt_tokens"),
            "completion_tokens": metadata.get("completion_tokens"),
            "retrieved": [{"id": item.get("id", ""), "status": item.get("status", "")}
                          for item in entries if isinstance(item, dict)],
        }, run_log_path)
        if event == "attempt":
            attempts += 1

    def set_condition(question, condition, mapping):
        _ScoringView.set_attempt_context(
            attempt_context, question["id"], condition, mapping[condition], mapping,
        )

    try:
        settings_db = _appdata_dir() / "profile.sqlite3"
        if not external_settings_disabled(settings_db):
            raise RuntimeError("external settings not verified closed")
        with frozen_readonly_copy(FROZEN_V1) as profile_entries:
            adapter = StageCEvaluationAdapter(
                api_key, ledger_path, live_enabled=True, run_event_callback=run_event_callback,
            )
            view = _ScoringView(adapter)
            for question in questions:
                started += 1
                if buffered_results is None:
                    print(f"{question['id']} {question['text']}", flush=True)
                conditions, mapping = order_factory()
                stores = {
                    "甲": ReadOnlyEvaluationStore([], point4_live=True),
                    "乙": ReadOnlyEvaluationStore(profile_entries, point4_live=True),
                }

                displayed = 0

                def show_result(condition, answer, metadata):
                    nonlocal displayed, completed
                    code = mapping[condition]
                    label = (
                        f"{condition}-{'有画像' if condition == '乙' else '无画像'}"
                        if reveal_conditions else code
                    )
                    displayed_answer = view.display(answer)
                    if buffered_results is None:
                        print(
                            f"{question['id']} [{label}] {displayed_answer}",
                            flush=True,
                        )
                    else:
                        buffered_results.append({
                            "question_id": question["id"],
                            "condition": condition,
                            "label": label,
                            "answer": displayed_answer,
                        })
                    displayed += 1
                    if displayed == 2:
                        completed += 1
                    _write_run_record(_metadata(
                        answer, metadata, question["id"], condition, code, mapping,
                    ), run_log_path)

                answer_stage_c_pair(
                    stores, question["text"], view, scene=SCENE, call_order=conditions,
                    on_condition=lambda condition, q=question, m=mapping: set_condition(q, condition, m),
                    on_result=show_result,
                    embedding_provider=embedding_provider,
                )
    except KeyboardInterrupt:
        reason_code = "INTERRUPTED_PENDING"
    except VectorRetrievalUnavailable:
        reason_code = "RETRIEVAL_UNAVAILABLE"
    except AdapterCallError as error:
        reason_code = error.code
    except Exception:
        reason_code = "RUN_LOG_WRITE" if attempts else "RUNTIME_ERROR"

    summary = _run_summary(questions, started, completed, attempts, adapter, reason_code)
    if reason_code:
        active = attempt_context.get("current", {})
        last_metadata = getattr(adapter, "last_metadata", {}) if adapter is not None else {}
        last_metadata = last_metadata if isinstance(last_metadata, dict) else {}
        stop_record = {
            "event": "run_stopped", "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "request_attempts": summary.request_attempts,
            "completed_questions": summary.completed_questions,
            "partial_questions": summary.partial_questions,
            "not_started_questions": summary.not_started_questions,
            "ledger_status": summary.ledger_status, "reason_code": summary.reason_code,
            "active_question_id": active.get("question_id", ""),
            "active_condition": active.get("condition", ""),
            "active_blind_code": active.get("blind_code", ""),
            "condition_mapping": active.get("condition_mapping", {}),
            "request_id": last_metadata.get("request_id", ""),
            "request_attempted": bool(last_metadata.get("request_started")),
            "request_state": last_metadata.get("request_state", "not_started"),
            "failure_code": last_metadata.get("failure_code", reason_code),
        }
        try:
            _write_run_record(stop_record, run_log_path)
        except Exception:
            summary = RunSummary(summary.exit_code, summary.status, summary.request_attempts,
                                 summary.completed_questions, summary.partial_questions,
                                 summary.not_started_questions, summary.ledger_status,
                                 "RUN_LOG_WRITE")
    _print_run_summary(summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Stage C evaluation interface; Qwen retrieval is the default",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preflight", action="store_true",
                      help="read-only routing counts; no credentials or external calls")
    mode.add_argument("--live", action="store_true", help="explicitly enter the live point-4 path")
    retrieval = parser.add_mutually_exclusive_group()
    retrieval.add_argument(
        "--keyword-retrieval", action="store_true",
        help="explicitly use the keyword baseline instead of Qwen vector retrieval",
    )
    retrieval.add_argument(
        "--local-embeddings", action="store_true",
        help="compatibility alias; local Qwen embedding and reranking is the default",
    )
    args = parser.parse_args(argv)
    if not args.live and not args.preflight:
        retrieval_mode = "keyword" if args.keyword_retrieval else "vector"
        provider = (
            "关键词检索（显式基线）" if args.keyword_retrieval
            else "Qwen3-Embedding-0.6B + Qwen3-Reranker-0.6B 本地支持性检索"
        )
        print(
            f"mode=dry-run planned={INITIAL_QUESTION_COUNT} reserve={RESERVE_QUESTION_COUNT} "
            f"requests=0 profile_reads=0 answer_files=0 retrieval_mode={retrieval_mode} "
            f"provider={provider} model_loaded=no"
        )
        return 0
    questions = read_questions(INITIAL_QUESTIONS)
    embedding_provider = None
    if args.keyword_retrieval:
        embedding_mode = "关键词检索（显式基线）"
    else:
        try:
            embedding_provider = load_local_retrieval_provider()
        except LocalRetrievalUnavailable as error:
            print(f"local_retrieval=unavailable reason={error}", flush=True)
            return 2
        embedding_mode = (
            "Qwen3-Embedding-0.6B + Qwen3-Reranker-0.6B 本地支持性检索"
        )
    print(
        f"retrieval_mode={'vector' if embedding_provider is not None else 'keyword'} "
        f"provider={embedding_mode}",
        flush=True,
    )
    if args.preflight:
        try:
            summary = _read_preflight(
                questions, embedding_provider=embedding_provider,
            )
        except VectorRetrievalUnavailable as error:
            print(f"local_retrieval=unavailable reason={error}", flush=True)
            return 2
        _print_preflight_summary(summary)
        return 0 if summary.callable_questions else 1
    if not external_settings_disabled(_appdata_dir() / "profile.sqlite3"):
        raise RuntimeError("正式应用外部许可缺失、开启或无法只读核实；停止")
    try:
        summary = _read_preflight(questions, embedding_provider=embedding_provider)
    except VectorRetrievalUnavailable as error:
        print(f"local_retrieval=unavailable reason={error}", flush=True)
        return 2
    _print_preflight_summary(summary)
    if not summary.callable_questions:
        print("live_status=stopped reason=no_callable_questions", flush=True)
        return 1
    print(live_confirmation_summary(embedding_mode))
    if input("已复核并接受以上运行条件及数据条款？输入 LIVE 继续： ") != "LIVE":
        raise RuntimeError("未确认 live 前置条件；未发起请求")
    api_key = getpass.getpass("DeepSeek API Key (hidden input): ")
    if not api_key:
        raise RuntimeError("未提供 API Key；未发起请求")
    summary = run_live(
        questions, api_key, _appdata_dir() / "stage_c_budget_ledger.json",
        embedding_provider=embedding_provider,
    )
    return summary.exit_code


def live_confirmation_summary(
    embedding_mode: str = (
        "Qwen3-Embedding-0.6B + Qwen3-Reranker-0.6B 本地支持性检索"
    ),
) -> str:
    conservative_input_cny = INPUT_USD_PER_MILLION * USD_TO_CNY_CEILING
    conservative_output_cny = OUTPUT_USD_PER_MILLION * USD_TO_CNY_CEILING
    return "\n".join((
        "真实调用前检查（以下为当前实际运行参数）",
        f"请求模型别名：{MODEL}",
        f"官方文档映射（{DOCUMENTATION_CHECKED_AT}）：{DOCUMENTED_VERSION_MAPPING}",
        f"官方英文页峰时价格：输入未命中缓存 ${INPUT_USD_PER_MILLION}/百万 token，输出 ${OUTPUT_USD_PER_MILLION}/百万 token",
        f"官方中文页峰时价格：输入未命中缓存 ¥{PUBLISHED_INPUT_CNY_PER_MILLION}/百万 token，"
        f"输出 ¥{PUBLISHED_OUTPUT_CNY_PER_MILLION}/百万 token",
        f"画像依据检索：{embedding_mode}（仅在匹配条件的条目内排序）",
        f"预算按英文价和本机换算估算为峰时 ¥{conservative_input_cny}/"
        f"¥{conservative_output_cny}，高于中文页公示价格；不计缓存或空闲时段折扣",
        f"本机换算上界：1 美元 = {USD_TO_CNY_CEILING} 元（项目负责人于 2026-12-02 已确认；本地估算上界，不是官方汇率）",
        f"预留系数：{RESERVE_MULTIPLIER} 倍；累计硬上限：人民币 {BUDGET_CNY} 元",
        "条款核查：DeepSeek 用户协议（2026-03-27）第 1.1 条包含 API；第 4.3 条称输入和输出可在加密、去标识化条件下少量用于服务或底层技术的提供、维护、运营、开发或改进，并提到“Improve the model for everyone”退出设置。",
        "该退出设置是否适用于开放平台 API 未核实。隐私政策（2026-02-10）称个人数据存储于中国并按必要期限保留，但明确不覆盖开发者开放平台下游应用终端用户的数据处理。公开资料未说明 API 请求的具体保留期限、删除流程，亦未找到 API 专属的不用于训练承诺。",
        "API 留存、训练使用、删除条款：未完全核实。若不接受上述不确定性，请退出，不输入 LIVE。",
    ))


if __name__ == "__main__":
    raise SystemExit(main())
