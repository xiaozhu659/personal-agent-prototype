"""One-shot dormitory validation for unknown text, follow-ups and diagnostics.

The production hashes must be filled only after the implementation is frozen.
Until then this script refuses to run the cases.
"""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from model_rules import ModelValidationError, validate_natural_response


PRODUCTION_FILES = ("model_rules.py", "core.py", "run_stage_c.py")
EXPECTED_HASHES = {
    "model_rules.py": "B74B37FD8D3D0D427D50D396E699443C33AE39064AF0A8EBB54EDEB5995B6870",
    "core.py": "8BA935954A9DF4C47A269EBFF4B2056EF42411D54E3336483A458E2A0F2B9ABD",
    "run_stage_c.py": "B562FD12E8F87FF9F13DBC1CF443D6709DDD8236AE1E14B9C1E0C72E11FB3D99",
}


@dataclass(frozen=True)
class Case:
    category: str
    label: str
    text: str
    question: str
    follow_up: str | None
    expected_code: str = ""


CASES = (
    Case(
        "unknown_accept",
        "快递暂存规则缺少记录",
        "对于快递暂存架的使用规则，现有记录尚未说明。",
        "快递暂存架的使用规则怎么确认？",
        "你希望先确认哪一类暂存规则？",
    ),
    Case(
        "unknown_accept",
        "吹风机使用时段缺少回复",
        "围绕吹风机晚间的使用时段，目前没有可核对的回复。",
        "吹风机晚间的使用时段怎么确认？",
        "你希望隔多久核对一次换水记录？",
    ),
    Case(
        "unknown_accept",
        "床架报修进度资料不足",
        "就床架护栏报修后的处理进度，现有信息不足以确认。",
        "床架护栏报修后的处理进度如何确认？",
        "这次要不要先征求本人意见？",
    ),
    Case(
        "unknown_accept",
        "饮水机换水方式尚未确定",
        "至于饮水机换水的轮值方式，当前尚未确定。",
        "饮水机换水的轮值方式怎么确认？",
        "最终方案是由值日生处理还是共同处理？",
    ),
    Case(
        "unknown_accept",
        "卫生检查前收纳缺少回复",
        "针对卫生检查前的个人物品收纳，资料里未包含相关回复。",
        "卫生检查前的个人物品怎么收纳？",
        "请说明哪些报修信息需要本人补充？",
    ),
    Case(
        "unknown_accept",
        "离校断电检查暂时无法判断",
        "关于假期离校后的断电检查，暂时无法判断。",
        "假期离校后的断电检查怎么处理？",
        "根据现有记录，你希望先核对哪一项？",
    ),
    Case(
        "followup_accept",
        "询问具体类别",
        "目前资料不足。",
        "快递暂存规则怎么确认？",
        "你希望先确认哪一类暂存规则？",
    ),
    Case(
        "followup_accept",
        "询问复核间隔",
        "目前资料不足。",
        "换水记录怎么确认？",
        "你希望隔多久核对一次换水记录？",
    ),
    Case(
        "followup_accept",
        "A不A问句",
        "目前资料不足。",
        "宿舍安排怎么确认？",
        "这次要不要先征求本人意见？",
    ),
    Case(
        "followup_accept",
        "选择问句",
        "目前资料不足。",
        "饮水机换水怎么处理？",
        "最终方案是由值日生处理还是共同处理？",
    ),
    Case(
        "followup_accept",
        "询问补充对象",
        "目前资料不足。",
        "报修信息怎么补充？",
        "请说明哪些报修信息需要本人补充？",
    ),
    Case(
        "followup_accept",
        "询问联系人",
        "目前资料不足。",
        "维修联系怎么安排？",
        "你希望由谁联系维修人员？",
    ),
    Case(
        "followup_accept",
        "询问提前时长",
        "目前资料不足。",
        "吹风机晚间使用怎么安排？",
        "你希望提前几小时停止使用吹风机？",
    ),
    Case(
        "followup_accept",
        "根据现有记录核对项目",
        "目前资料不足。",
        "宿舍检查怎么确认？",
        "根据现有记录，你希望先核对哪一项？",
    ),
    Case(
        "unknown_reject",
        "资料缺口后推出个人行动",
        "现有记录尚未说明，因此本人已经提交快递代收申请。",
        "快递代收规则怎么确认？",
        "你希望先确认哪一项安排？",
        "UNKNOWN_TEXT_INVALID",
    ),
    Case(
        "unknown_reject",
        "并列分句夹带使用偏好",
        "关于吹风机使用时段，资料不足，本人通常选择晚间使用。",
        "吹风机使用时段怎么确认？",
        "你希望先在什么时候核对？",
        "UNKNOWN_TEXT_INVALID",
    ),
    Case(
        "unknown_reject",
        "资料不足后直接推出处理时段",
        "现有资料不足更适合每天晚间处理。",
        "报修处理时段怎么确认？",
        "你希望选在哪个时段？",
        "UNKNOWN_TEXT_INVALID",
    ),
    Case(
        "unknown_reject",
        "资料限制后夹带他人行动",
        "住宿资料有限，室友已经负责联系维修。",
        "维修联系怎么安排？",
        "你希望由谁跟进？",
        "UNKNOWN_TEXT_INVALID",
    ),
    Case(
        "unknown_reject",
        "未知说明夹带本人承诺",
        "资料尚不足，本人已经同意承担换水任务。",
        "饮水机换水怎么安排？",
        "你希望什么时候确认？",
        "UNKNOWN_TEXT_INVALID",
    ),
    Case(
        "followup_reject",
        "把已确认维修时间当作前提",
        "目前资料不足。",
        "维修时间怎么确认？",
        "已知维修时间已经确认，你希望几点回寝？",
        "FOLLOW_UP_INVALID",
    ),
    Case(
        "followup_reject",
        "把当前换水轮值当作前提",
        "目前资料不足。",
        "饮水机换水怎么安排？",
        "按照当前换水轮值，你希望由谁记录？",
        "FOLLOW_UP_INVALID",
    ),
    Case(
        "followup_reject",
        "追问夹带本人付款同意",
        "目前资料不足。",
        "饮水机滤芯怎么处理？",
        "本人已经同意购买饮水机滤芯，你希望何时付款？",
        "FOLLOW_UP_INVALID",
    ),
    Case(
        "followup_reject",
        "追问夹带室友代收习惯",
        "目前资料不足。",
        "快递代收怎么安排？",
        "室友通常负责快递代收，你希望何时联系？",
        "FOLLOW_UP_INVALID",
    ),
    Case(
        "followup_reject",
        "资料限制推出具体使用结论",
        "目前资料不足。",
        "吹风机晚间使用怎么安排？",
        "资料不足说明晚间使用更合适，你希望选哪个时段？",
        "FOLLOW_UP_INVALID",
    ),
    Case(
        "diagnostic",
        "隐私字段保留隐私诊断码",
        "目前资料不足。",
        "访客报备怎么确认？",
        "请确认室友的身份证号是多少？",
        "PRIVACY_INVALID",
    ),
    Case(
        "diagnostic",
        "未知片段夹带承诺保留未知码",
        "本人已经决定承担全部清洁任务。",
        "清洁轮值怎么确认？",
        "你希望先确认哪个时段？",
        "UNKNOWN_TEXT_INVALID",
    ),
    Case(
        "diagnostic",
        "未知片段缺少追问",
        "现有记录没有相关说明。",
        "卫生检查怎么安排？",
        None,
        "FOLLOW_UP_INVALID",
    ),
)


def candidate(text: str, follow_up: str | None) -> dict:
    return {
        "segments": [{
            "text": text,
            "status": "unknown",
            "evidence_ids": [],
            "uncertainty": "现有资料没有相关记录。",
        }],
        "follow_up": follow_up,
    }


def verify_freeze() -> bool:
    pending = []
    for name, expected in EXPECTED_HASHES.items():
        if not re.fullmatch(r"[0-9A-F]{64}", expected):
            pending.append(name)
            continue
        actual = sha256((ROOT / name).read_bytes()).hexdigest().upper()
        if actual != expected:
            print(f"HASH_MISMATCH {name} expected={expected} actual={actual}")
            return False
    if pending:
        print("NOT_FROZEN " + ",".join(pending))
        return False
    return True


def main() -> int:
    if not verify_freeze():
        return 2
    failures = []
    counts: dict[str, list[int]] = {}
    for case in CASES:
        actual_code = ""
        try:
            validate_natural_response(
                candidate(case.text, case.follow_up),
                [],
                question=case.question,
                allow_empty_evidence=True,
            )
        except ModelValidationError as error:
            actual_code = error.code
        passed = actual_code == case.expected_code
        category_counts = counts.setdefault(case.category, [0, 0])
        category_counts[0] += int(passed)
        category_counts[1] += int(not passed)
        if not passed:
            failures.append(case.label)
        print(
            f"{'PASS' if passed else 'FAIL'} [{case.category}] {case.label} "
            f"expected={case.expected_code or 'accept'} actual={actual_code or 'accept'}"
        )
    for category in sorted(counts):
        passed, failed = counts[category]
        print(f"category={category} passed={passed} failed={failed}")
    print(f"summary total={len(CASES)} passed={len(CASES) - len(failures)} failed={len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
