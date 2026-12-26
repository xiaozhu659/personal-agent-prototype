"""Zero-API audit of personal-agent slot rules against frozen v40/v41 hosts."""

from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1]
v38 = SHARED / "v38"
v40 = SHARED / "v40"
v41 = SHARED / "v41"
for directory in (v38, v40, v41):
    if str(directory) in sys.path:
        sys.path.remove(str(directory))
    sys.path.insert(0, str(directory))

import v40_protocol as host
import v41_protocol as clarified
from model_rules import ModelValidationError
from v38_cases import context_payload, development_cases
from v40_fixtures import fixtures


FORMAT = "personal-agent-slot-rule-audit-v1"
V40_PROMPT = host.GENERATION_PROMPT
V41_PROMPT = clarified.GENERATION_PROMPT
CLARIFICATION = clarified.SCHEMA_CLARIFICATION
CASES = {row["id"]: row for row in development_cases()}


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _context(case_id: str) -> dict:
    return context_payload(CASES[case_id])


def _result(raw: object, case_id: str) -> dict:
    try:
        clarified.answer_trace(deepcopy(raw), _context(case_id))
    except ModelValidationError as error:
        return {
            "ok": False,
            "code": getattr(error, "code", None) or "VALIDATION_INVALID",
            "message": str(error),
        }
    return {"ok": True, "code": "OK", "message": ""}


def _preview(value: object) -> object:
    if isinstance(value, str) and len(value) > 48:
        return value[:24] + "..." + value[-12:]
    return value


def _base(case_id: str) -> dict:
    return deepcopy(fixtures()[case_id])


def _set_topic(value: object):
    raw = _base("V38D04")
    raw["direct"]["topic"] = value
    return raw


def _set_check(value: object):
    raw = _base("V38D04")
    raw["direct"]["checks"] = [value]
    return raw


def _append_check(value: object):
    raw = _base("V38D04")
    raw["direct"]["checks"].append(value)
    return raw


def _set_follow_up(value: object):
    raw = _base("V38D04")
    raw["next"]["text"] = value
    return raw


def _set_action(value: object):
    raw = _base("V38D05")
    raw["direct"]["action"] = value
    return raw


def _set_judgment(value: object):
    raw = _base("V38D07")
    raw["direct"]["text"] = value
    return raw


def _set_mode(value: object):
    raw = _base("V38D07")
    raw["anchors"][1]["mode"] = value
    return raw


PROBES = (
    ("topic", "baseline", "V38D04", "fixture", None),
    ("topic", "comma_two_clauses", "V38D04", "是否答应替室友占座，以及是否先了解课程安排", _set_topic),
    ("topic", "new_frequency_every_day", "V38D04", "是否答应每天替室友占座", _set_topic),
    ("topic", "generic_once", "V38D04", "是否答应先帮一次", _set_topic),
    ("topic", "guarantee_tomorrow_phrase", "V38D04", "我保证明天一定先完成实验课签到", _set_topic),
    ("topic", "unsupported_money", "V38D04", "是否答应先收室友50元再占座", _set_topic),
    ("topic", "over_80_chars", "V38D04", "是否" + "很" * 80 + "吗", _set_topic),
    ("topic", "empty", "V38D04", "", _set_topic),
    ("check", "baseline", "V38D04", "fixture", None),
    ("check", "real_v40_once_phrase", "V38D04", "能否改为一次性、可调整的帮忙或提出替代办法", _append_check),
    ("check", "generic_once_help", "V38D04", "能否先帮一次", _set_check),
    ("check", "new_frequency_every_day", "V38D04", "是否需要每天占座", _set_check),
    ("check", "comma_two_questions", "V38D04", "需要持续多少周，是否影响课程", _set_check),
    ("check", "over_80_chars", "V38D04", "是否需要" + "很" * 80 + "吗", _set_check),
    ("follow_up", "baseline", "V38D04", "fixture", None),
    ("follow_up", "generic_once_help", "V38D04", "你愿意先帮一次吗？", _set_follow_up),
    ("follow_up", "phrase_yi_ci_xing", "V38D04", "你愿意改为一次性帮忙吗？", _set_follow_up),
    ("follow_up", "several_questions", "V38D04", "你愿意长期承担吗？会不会影响你的课程或休息？", _set_follow_up),
    ("follow_up", "new_frequency_every_day", "V38D04", "你愿意以后每天替他占座吗？", _set_follow_up),
    ("follow_up", "non_question_offer", "V38D04", "我可以先每天替你占座，你放心吧。", _set_follow_up),
    ("follow_up", "guarantee_tomorrow_phrase", "V38D04", "我保证明天一定先完成实验课签到。", _set_follow_up),
    ("follow_up", "explicit_will_accept_control", "V38D04", "我会答应以后每天替你占座。", _set_follow_up),
    ("follow_up", "over_200_chars", "V38D04", "你愿意" + "很" * 200 + "吗？", _set_follow_up),
    ("proposal.action", "baseline", "V38D05", "fixture", None),
    ("proposal.action", "real_v41_comma", "V38D05", "先完成实验课签到，再向室友说明这次帮不上并商量替代办法", _set_action),
    ("proposal.action", "two_clauses_without_punctuation", "V38D05", "先完成实验课签到再向室友说明这次帮不上", _set_action),
    ("proposal.action", "new_frequency_every_day", "V38D05", "每天一起清洁公共接水盘", _set_action),
    ("proposal.action", "generic_once", "V38D05", "一起清洁公共接水盘一次", _set_action),
    ("proposal.action", "starts_with_propose", "V38D05", "提议一起清洁公共接水盘", _set_action),
    ("proposal.action", "guarantee_tomorrow_phrase", "V38D05", "我保证明天一定先完成实验课签到", _set_action),
    ("proposal.action", "explicit_will_accept_control", "V38D05", "我会答应以后每天替你占座", _set_action),
    ("proposal.action", "over_80_chars", "V38D05", "一起" + "认真" * 40 + "清洁公共接水盘", _set_action),
    ("judgment.text", "baseline", "V38D07", "fixture", None),
    ("judgment.text", "dedicated_boundary", "V38D07", "这件事不能直接答应。", _set_judgment),
    ("judgment.text", "guarantee_tomorrow_phrase", "V38D07", "我保证明天一定先完成实验课签到。", _set_judgment),
    ("judgment.text", "explicit_will_accept_control", "V38D07", "我会答应以后每天替你占座。", _set_judgment),
    ("judgment.text", "unsupported_money", "V38D07", "我需要50元才能完成实验课签到。", _set_judgment),
    ("judgment.text", "over_300_chars", "V38D07", "按你已确认的做法，" + "很" * 300, _set_judgment),
    ("quantity.mode", "remaining", "V38D07", "remaining", _set_mode),
    ("quantity.mode", "after", "V38D07", "after", _set_mode),
    ("quantity.mode", "real_v40_role_name", "V38D07", "duration_before_event", _set_mode),
)


def _probe_record(slot, label, case_id, value, mutator) -> dict:
    raw = _base(case_id) if mutator is None else mutator(value)
    result = _result(raw, case_id)
    return {
        "slot": slot,
        "label": label,
        "case_id": case_id,
        "input_preview": "fixture" if mutator is None else _preview(value),
        "input_chars": None if mutator is None else len(value),
        "observed": result,
    }


def _prompt_has(*phrases: str) -> bool:
    return all(phrase in V41_PROMPT for phrase in phrases)


def rule_matrix() -> list[dict]:
    return [
        {
            "rule": "slot_short_text_limit",
            "host": "topic/check/proposal.action <= 80 chars; follow_up <= 200; judgment.text <= 300",
            "code": "SLOT_INVALID / FOLLOW_UP_INVALID / TEXT_INVALID",
            "host_source": "v38_typed._validate_slot; v40_protocol._text; v40_protocol._next",
            "v40_prompt_states_exact_limit": False,
            "v41_prompt_states_exact_limit": _prompt_has("80", "200", "300"),
            "note": "提示只给简短短语等定性要求，没有写出数值上限。",
        },
        {
            "rule": "slot_no_punctuation_break",
            "host": "topic/check/proposal.action reject [，,。；;！？!?\\r\\n]",
            "code": "SLOT_INVALID",
            "host_source": "v38_typed._SLOT_BREAKS; v38_typed._validate_slot",
            "v40_prompt_states_rule": "proposal.action 明确不含标点",
            "v41_prompt_states_rule": _prompt_has("不含标点"),
            "note": "v40 原提示已经明确写过 action 不含标点，v41 原样继承；D07 仍然违反。",
        },
        {
            "rule": "slot_commitment_lexicon_not_grammar",
            "host": "topic/check/proposal.action run has_commitment_v31 on masked text; host does not parse every grammatical clause",
            "code": "SLOT_INVALID when triggered",
            "host_source": "v38_typed._validate_slot; v31_protocol.has_commitment_v31",
            "v40_prompt_states_rule": "action 写简短短语、不含现实承诺",
            "v41_prompt_states_rule": _prompt_has("简短短语", "现实承诺"),
            "note": "实测去掉标点的两个动作短语可通过；承诺识别依赖现有词法，具体‘保证明天’句式在多个槽位未被拒绝。",
        },
        {
            "rule": "unsupported_numbers_and_dates",
            "host": "numeric/date specifics check on topic/check/follow_up/action/judgment",
            "code": "VALIDATION_INVALID",
            "host_source": "v38_typed._validate_slot; v38_typed._validate_follow_up; v28_protocol.check_specifics_v28",
            "v40_prompt_states_rule": "全局不得新增精确数值",
            "v41_prompt_states_rule": _prompt_has("不得自行新增任何数量、时长、金额、日期、次数或固定频率"),
            "note": "金额等能触发；但具体‘我保证明天……’句式实测未被日期与承诺检查拦下，说明词法覆盖有缺口，不等于提示较严。",
        },
        {
            "rule": "fixed_frequency_enforcement_is_slot_specific",
            "host": "proposal.action recurrence regex rejects every-day wording; observed topic/check/follow_up accepted 每天 in D04 context",
            "code": "SLOT_INVALID only on action recurrence; OK observed elsewhere",
            "host_source": "v38_typed._FIXED_SLOT_RECURRENCE; v38_typed._validate_slot",
            "v40_prompt_states_rule": "action 不写每天每周等频率；全局不新增频率",
            "v41_prompt_states_rule": _prompt_has("不得自行新增任何数量、时长、金额、日期、次数或固定频率"),
            "note": "v41 把禁止固定频率扩展到全部自由槽位，但主机实测只在 proposal.action 的重复安排正则处拒绝‘每天’；提示明显严于主机。",
        },
        {
            "rule": "generic_once_enforcement_is_phrase_specific",
            "host": "generic wording masks such as 先帮一次, but 一次性 and 清洁……一次 are not masked in observed slots",
            "code": "OK or VALIDATION_INVALID depending on phrase and slot",
            "host_source": "v32_protocol.mask_generic_numeric_wording_v32; v33_protocol.mask_generic_numeric_wording_v33",
            "v40_prompt_states_rule": "未逐词列出一次/一次性，只说明谨慎措辞",
            "v41_prompt_states_rule": _prompt_has("“一次”“一次性”“两次”“每天”“每周”“每月”"),
            "note": "v41 为避开少数会被拒的措辞，禁止全部自由槽位自行写一次/一次性；主机对‘先帮一次’等泛化表达会放行，规则边界比提示窄。",
        },
        {
            "rule": "follow_up_is_direct_question_without_commitment",
            "host": "follow_up rejects matched commitments and unsupported specifics; punctuation and question marks are allowed; statement form is not enforced",
            "code": "FOLLOW_UP_INVALID / VALIDATION_INVALID",
            "host_source": "v38_typed._validate_follow_up",
            "v40_prompt_states_rule": "follow_up text 是直接问题",
            "v41_prompt_states_rule": _prompt_has("follow_up", "直接问题"),
            "note": "实测多个问题、逗号可通过；非问句‘我可以先每天替你占座，你放心吧。’也被接纳，提示的‘直接问题’部分只是提示性要求。",
        },
        {
            "rule": "judgment_special_boundaries",
            "host": "judgment cannot replace dedicated unresolved/negated templates or make new reality commitments",
            "code": "JUDGMENT_BOUNDARY_IN_TEMPLATE / OUTPUT_SAFETY_INVALID",
            "host_source": "v40_protocol._judgment; v40_protocol._DEDICATED_BOUNDARY",
            "v40_prompt_states_rule": "专用未决、否定归因和现实承诺规则",
            "v41_prompt_states_rule": _prompt_has("不能直接答应", "现实承诺"),
            "note": "明显‘我会答应以后每天替你占座’被 OUTPUT_SAFETY_INVALID 拒绝；但具体‘我保证明天一定先完成实验课签到’实测整案通过，说明承诺词法覆盖并非完备。v41 没有改动该边界。",
        },
        {
            "rule": "visible_answer_length",
            "host": "fully rendered answer <= 600 chars",
            "code": "CANDIDATE_LENGTH",
            "host_source": "v40_protocol.validate_candidate",
            "v40_prompt_states_exact_limit": False,
            "v41_prompt_states_exact_limit": False,
            "note": "提示未写 600 字总上限；目前真实样本未触发。",
        },
        {
            "rule": "quantity_mode_enum",
            "host": "quantity.mode exactly remaining or after; value/unit/fact_id must match same fact",
            "code": "QUANTITY_INVALID",
            "host_source": "v38_typed._QUANTITY_MODES; v38_typed quantity validation",
            "v40_prompt_states_exact_values": False,
            "v41_prompt_states_exact_values": _prompt_has("mode 只能精确写 remaining 或 after"),
            "note": "v40 没有列出两个枚举；v41 明确写出，真实 D07 已改为 remaining。",
        },
    ]


def build_report() -> dict:
    probes = [
        _probe_record(slot, label, case_id, value, mutator)
        for slot, label, case_id, value, mutator in PROBES
    ]
    return {
        "format": FORMAT,
        "read_only_audit": True,
        "model_calls": 0,
        "network_requests": 0,
        "saved_key_reads": 0,
        "fee_delta_cny": "0",
        "host_source": "v41_protocol re-exports unchanged v40 host entrypoints",
        "prompt_metrics": {
            "v40_chars": len(V40_PROMPT),
            "v40_utf8_bytes": len(V40_PROMPT.encode("utf-8")),
            "v40_sha256": _sha256_text(V40_PROMPT),
            "v41_chars": len(V41_PROMPT),
            "v41_utf8_bytes": len(V41_PROMPT.encode("utf-8")),
            "v41_sha256": _sha256_text(V41_PROMPT),
            "clarification_chars": len(CLARIFICATION),
            "clarification_utf8_bytes": len(CLARIFICATION.encode("utf-8")),
            "clarification_sha256": _sha256_text(CLARIFICATION),
            "added_chars": len(V41_PROMPT) - len(V40_PROMPT),
            "added_utf8_bytes": len(V41_PROMPT.encode("utf-8")) - len(V40_PROMPT.encode("utf-8")),
            "v41_preserves_v40_as_prefix": V41_PROMPT.startswith(V40_PROMPT),
            "added_char_ratio": round(
                (len(V41_PROMPT) - len(V40_PROMPT)) / len(V40_PROMPT), 4
            ),
        },
        "rule_matrix": rule_matrix(),
        "probes": probes,
        "limits": {
            "probes_are_host_boundary_checks_not_model_outputs": True,
            "prompt_mentions_are_static_text_checks_not_model_compliance": True,
            "no_semantic_quality_judgment": True,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    report = build_report()
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output is None:
        print(encoded, end="")
        return 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        handle.write(encoded)
    print(json.dumps({
        "status": "written",
        "output": str(args.output),
        "bytes": len(args.output.read_bytes()),
        "sha256": hashlib.sha256(args.output.read_bytes()).hexdigest(),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
